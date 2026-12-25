"""Pure-NumPy offline inference runtime for `dexmimic.weights.v1` with BR-A-02 fallback."""

from __future__ import annotations

import hashlib
import json
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from dexmimic_iot.baseline import NumericalBaselineTranslator

TranslatorSource = Literal["learned", "baseline_default", "baseline_fallback"]


def expand_poly2(x_scaled: np.ndarray) -> np.ndarray:
    """Expand standardized 12-dim temporal features into 91-dim degree-2 basis.

    Order matches backend/app/services/ml/trainer.py exactly:
    [1, x_i (12), x_i^2 (12), x_i * x_j for i < j (66)] -> 91 columns.
    """
    n_samples, dim = x_scaled.shape
    cols: list[np.ndarray] = [np.ones((n_samples, 1), dtype=np.float64), x_scaled]
    cols.append(x_scaled * x_scaled)
    for i in range(dim):
        for j in range(i + 1, dim):
            cols.append((x_scaled[:, i] * x_scaled[:, j])[:, None])
    return np.hstack(cols)


@dataclass(frozen=True)
class InferenceResult:
    target_angles_deg: np.ndarray
    source: TranslatorSource
    latency_ms: float
    fallback_triggered: bool
    reason: str | None = None


class EdgeModelRuntime:
    """Loads SHA-256 verified `dexmimic.weights.v1` artifacts and enforces BR-A-02 watchdog."""

    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        latency_budget_ms: float = 20.0,
        baseline: NumericalBaselineTranslator | None = None,
        translator_mode: str = "auto",
    ) -> None:
        self.data_dir = data_dir
        self.models_dir = (data_dir / "models") if data_dir is not None else None
        if self.models_dir is not None:
            self.models_dir.mkdir(parents=True, exist_ok=True)
        self.latency_budget_ms = float(latency_budget_ms)
        self.translator_mode = translator_mode
        self.baseline = baseline or NumericalBaselineTranslator()

        self._artifact: dict[str, Any] | None = None
        self._version_tag: str | None = None
        self._sha256: str | None = None
        self._prev_pose: np.ndarray | None = None

        self._injected_stall_ms: float = 0.0
        self._inject_runtime_error: bool = False
        self._latency_history_ms: deque[float] = deque(maxlen=1000)
        self._fallback_count: int = 0
        self._last_source: TranslatorSource = "baseline_default"

    @property
    def active_version_tag(self) -> str | None:
        return self._version_tag

    @property
    def active_sha256(self) -> str | None:
        return self._sha256

    @property
    def has_learned_model(self) -> bool:
        return self._artifact is not None

    @property
    def last_source(self) -> TranslatorSource:
        return self._last_source

    @property
    def fallback_count(self) -> int:
        return self._fallback_count

    def reset_temporal_state(self) -> None:
        self._prev_pose = None

    def set_latency_budget_ms(self, budget_ms: float) -> None:
        self.latency_budget_ms = max(0.5, float(budget_ms))

    def set_translator_mode(self, mode: str) -> None:
        if mode not in ("auto", "baseline", "learned"):
            raise ValueError(f"Unsupported translator_mode: {mode!r}")
        self.translator_mode = mode
        if mode != "learned":
            self._prev_pose = None

    def inject_stall(self, stall_ms: float) -> None:
        self._injected_stall_ms = max(0.0, float(stall_ms))

    def inject_runtime_error(self, enabled: bool) -> None:
        self._inject_runtime_error = bool(enabled)

    def clear_faults(self) -> None:
        self._injected_stall_ms = 0.0
        self._inject_runtime_error = False

    def load_artifact_bytes(
        self,
        raw_bytes: bytes,
        *,
        expected_sha256: str | None = None,
        version_tag: str | None = None,
        persist_filename: str | None = None,
    ) -> dict[str, Any]:
        """Verify SHA-256 digest and schema before activating model weights."""
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if expected_sha256 is not None and actual_sha.lower() != expected_sha256.lower():
            raise ValueError(
                f"Model artifact SHA-256 mismatch: expected {expected_sha256}, got {actual_sha}."
            )
        payload = json.loads(raw_bytes.decode("utf-8"))
        if payload.get("schema_version") != "dexmimic.weights.v1":
            raise ValueError(
                f"Unsupported model schema_version: {payload.get('schema_version')!r}."
            )
        family = payload.get("model_family")
        if family not in ("ridge_poly2", "mlp"):
            raise ValueError(f"Unsupported model_family: {family!r}.")
        if int(payload.get("input_dim", 0)) != 12 or int(payload.get("output_dim", 0)) != 6:
            raise ValueError("Model artifact must have input_dim=12 and output_dim=6.")

        # Validate array shapes strictly before swapping active artifact
        scaler_mean = np.asarray(payload["scaler_mean"], dtype=np.float64)
        scaler_std = np.asarray(payload["scaler_std"], dtype=np.float64)
        if scaler_mean.shape != (12,) or scaler_std.shape != (12,):
            raise ValueError("scaler_mean and scaler_std must have shape (12,).")
        params = payload["parameters"]
        if family == "ridge_poly2":
            weights = np.asarray(params["weights"], dtype=np.float64)
            if weights.shape != (91, 6):
                raise ValueError(
                    f"ridge_poly2 weights must have shape (91, 6), got {weights.shape}."
                )
        else:
            w1 = np.asarray(params["w1"], dtype=np.float64)
            b1 = np.asarray(params["b1"], dtype=np.float64)
            w2 = np.asarray(params["w2"], dtype=np.float64)
            b2 = np.asarray(params["b2"], dtype=np.float64)
            if w1.shape[0] != 12 or b1.shape[0] != w1.shape[1] or w2.shape != (w1.shape[1], 6):
                raise ValueError("MLP weight matrices have incompatible shapes.")
            if b2.shape != (6,):
                raise ValueError("MLP output bias b2 must have shape (6,).")

        if self.models_dir is not None and persist_filename is not None:
            safe_name = "".join(
                ch if ch.isalnum() or ch in "-._" else "_" for ch in persist_filename
            )
            out_path = self.models_dir / safe_name
            out_path.write_bytes(raw_bytes)
            meta_path = self.models_dir / "active_manifest.json"
            meta_path.write_text(
                json.dumps(
                    {
                        "version_tag": version_tag or payload.get("architecture", "learned"),
                        "sha256": actual_sha,
                        "filename": safe_name,
                        "architecture": payload.get("architecture"),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

        self._artifact = payload
        self._version_tag = version_tag or str(payload.get("architecture", "learned"))
        self._sha256 = actual_sha
        self._prev_pose = None
        return payload

    def load_artifact_file(
        self,
        path: str | Path,
        *,
        expected_sha256: str | None = None,
        version_tag: str | None = None,
    ) -> dict[str, Any]:
        raw = Path(path).read_bytes()
        return self.load_artifact_bytes(
            raw, expected_sha256=expected_sha256, version_tag=version_tag
        )

    def try_load_cached_model(self) -> bool:
        """Load previously synced model from EDGE_DATA_DIR/models if integrity passes."""
        if self.models_dir is None:
            return False
        meta_path = self.models_dir / "active_manifest.json"
        if not meta_path.is_file():
            return False
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        model_path = self.models_dir / meta["filename"]
        if not model_path.is_file():
            return False
        self.load_artifact_file(
            model_path,
            expected_sha256=meta.get("sha256"),
            version_tag=meta.get("version_tag"),
        )
        return True

    def _run_learned_inference(self, norm_pose: np.ndarray) -> np.ndarray:
        assert self._artifact is not None
        if self._inject_runtime_error:
            raise RuntimeError("Injected model runtime inference fault.")

        if self._prev_pose is None:
            delta = np.zeros(6, dtype=np.float64)
        else:
            delta = norm_pose - self._prev_pose
        self._prev_pose = norm_pose.copy()

        x = np.concatenate([norm_pose, delta]).reshape(1, 12)
        mean = np.asarray(self._artifact["scaler_mean"], dtype=np.float64)
        std = np.asarray(self._artifact["scaler_std"], dtype=np.float64)
        xs = (x - mean) / std
        params = self._artifact["parameters"]
        family = self._artifact["model_family"]

        if family == "ridge_poly2":
            phi = expand_poly2(xs)
            preds = phi @ np.asarray(params["weights"], dtype=np.float64)
        else:
            w1 = np.asarray(params["w1"], dtype=np.float64)
            b1 = np.asarray(params["b1"], dtype=np.float64)
            w2 = np.asarray(params["w2"], dtype=np.float64)
            b2 = np.asarray(params["b2"], dtype=np.float64)
            h1 = np.tanh(xs @ w1 + b1)
            preds = h1 @ w2 + b2
        return np.clip(preds[0], 0.0, 180.0)

    def predict_frame(self, norm_pose: np.ndarray) -> InferenceResult:
        """Predict 6-DoF target angles with strict BR-A-02 latency watchdog and fallback."""
        pose = np.clip(np.asarray(norm_pose, dtype=np.float64).reshape(6), 0.0, 1.0)
        if self.translator_mode == "baseline" or self._artifact is None:
            t0 = time.perf_counter()
            angles = self.baseline.predict_frame(pose)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self._latency_history_ms.append(elapsed_ms)
            self._prev_pose = pose.copy()
            self._last_source = "baseline_default"
            return InferenceResult(
                target_angles_deg=angles,
                source="baseline_default",
                latency_ms=round(elapsed_ms, 4),
                fallback_triggered=False,
            )

        t0 = time.perf_counter()
        try:
            angles = self._run_learned_inference(pose)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0 + self._injected_stall_ms
            self._latency_history_ms.append(elapsed_ms)
            if elapsed_ms > self.latency_budget_ms:
                fallback_angles = self.baseline.predict_frame(pose)
                self._fallback_count += 1
                self._last_source = "baseline_fallback"
                return InferenceResult(
                    target_angles_deg=fallback_angles,
                    source="baseline_fallback",
                    latency_ms=round(elapsed_ms, 4),
                    fallback_triggered=True,
                    reason=(
                        f"Inference latency {elapsed_ms:.2f} ms exceeded "
                        f"budget {self.latency_budget_ms:.2f} ms (BR-A-02)."
                    ),
                )
            self._last_source = "learned"
            return InferenceResult(
                target_angles_deg=angles,
                source="learned",
                latency_ms=round(elapsed_ms, 4),
                fallback_triggered=False,
            )
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0 + self._injected_stall_ms
            self._latency_history_ms.append(elapsed_ms)
            fallback_angles = self.baseline.predict_frame(pose)
            self._fallback_count += 1
            self._last_source = "baseline_fallback"
            return InferenceResult(
                target_angles_deg=fallback_angles,
                source="baseline_fallback",
                latency_ms=round(elapsed_ms, 4),
                fallback_triggered=True,
                reason=f"Learned model error ({exc}); switched to baseline (BR-A-02).",
            )

    def get_latency_stats(self) -> dict[str, float | int]:
        if not self._latency_history_ms:
            return {"count": 0, "mean_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
        arr = np.asarray(self._latency_history_ms, dtype=np.float64)
        return {
            "count": int(len(arr)),
            "mean_ms": round(float(np.mean(arr)), 4),
            "p50_ms": round(float(np.percentile(arr, 50)), 4),
            "p95_ms": round(float(np.percentile(arr, 95)), 4),
            "max_ms": round(float(np.max(arr)), 4),
        }

    def get_manifest_summary(self) -> dict[str, Any]:
        return {
            "loaded": self._artifact is not None,
            "version_tag": self._version_tag,
            "architecture": self._artifact.get("architecture") if self._artifact else None,
            "model_family": self._artifact.get("model_family") if self._artifact else None,
            "schema_version": self._artifact.get("schema_version") if self._artifact else None,
            "sha256": self._sha256,
            "latency_budget_ms": self.latency_budget_ms,
            "translator_mode": self.translator_mode,
            "active_source": self._last_source,
            "fallback_count": self._fallback_count,
            "latency_stats": self.get_latency_stats(),
        }
