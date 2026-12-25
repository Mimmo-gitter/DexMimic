"""Real 6-DoF ML training pipeline with 12-input temporal features and session-grouped CV.

Implements `ModelTrainerProtocol` using pure NumPy:
- Synchronizes complete 6-DoF frames (channels 1..6) from TimescaleDB `telemetry_samples`.
- Builds 12-input temporal/velocity features `[u(t), u(t) - u(t-1)]` with `du = 0` at each
  session start so tendon hysteresis and servo lag are modeled without cross-session leakage.
- Supports `ridge_poly2_6dof` (degree-2 cross-DoF polynomial Ridge regression) and
  `mlp_6x32x6` (2-layer tanh MLP trained via deterministic seeded Adam + L2 decay).
- Selects optimal L2 regularization `lambda` via session-grouped k-fold cross-validation.
- Persists JSON weight artifacts with authentic SHA-256 integrity digests.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.session import TelemetrySample
from app.services.adapters import TrainingArtifactResult

RIDGE_LAMBDA_GRID = (1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0)
RIDGE_QUAD_REG_MULT = 25.0
RIDGE_HUBER_DELTA = 1.5
MLP_LAMBDA_GRID = (1e-4, 1e-3, 1e-2)
DEFAULT_LAMBDA = 1e-2


def build_temporal_features(
    poses: np.ndarray,
    session_ids: list[str] | np.ndarray | None = None,
) -> np.ndarray:
    """Build 12-input temporal vector [u(t), u(t) - u(t-1)] resetting delta at session starts."""
    u = np.asarray(poses, dtype=np.float64)
    if u.ndim != 2 or u.shape[1] != 6:
        raise ValueError(f"Expected (N, 6) pose array, got {u.shape}.")
    if len(u) == 0:
        return np.empty((0, 12), dtype=np.float64)

    delta = np.zeros_like(u)
    if len(u) > 1:
        delta[1:] = u[1:] - u[:-1]
        if session_ids is not None:
            ids_arr = np.asarray(session_ids)
            boundary_mask = ids_arr[1:] != ids_arr[:-1]
            delta[1:][boundary_mask] = 0.0
    return np.hstack([u, delta])


def _expand_poly2(x_scaled: np.ndarray) -> np.ndarray:
    """Expand standardized D-dim features into [1, x_i, x_i^2, x_i*x_j (i<j)] basis."""
    n_samples, dim = x_scaled.shape
    cols: list[np.ndarray] = [np.ones((n_samples, 1), dtype=np.float64), x_scaled]
    cols.append(x_scaled * x_scaled)
    for i in range(dim):
        for j in range(i + 1, dim):
            cols.append((x_scaled[:, i] * x_scaled[:, j])[:, None])
    return np.hstack(cols)


def _fit_standardizer(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mean = np.mean(x, axis=0)
    std = np.std(x, axis=0)
    std = np.where(std < 1e-6, 1.0, std)
    return mean, std


def _apply_standardizer(x: np.ndarray, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    return (x - mean) / std


def _fit_ridge_poly2(
    x_train: np.ndarray,
    y_train: np.ndarray,
    reg_lambda: float,
    *,
    quad_mult: float = RIDGE_QUAD_REG_MULT,
    huber_delta: float = RIDGE_HUBER_DELTA,
    irls_iters: int = 6,
) -> dict[str, Any]:
    mean, std = _fit_standardizer(x_train)
    phi = _expand_poly2(_apply_standardizer(x_train, mean, std))
    reg_vec = np.ones(phi.shape[1], dtype=np.float64)
    reg_vec[0] = 0.0  # Do not regularize intercept
    linear_end = 1 + x_train.shape[1]
    reg_vec[linear_end:] = quad_mult  # Shrink quadratic/cross-terms stronger than linear terms
    reg_mat = np.diag(reg_lambda * reg_vec)

    # Initial closed-form L2 Ridge solution
    weights = np.linalg.solve(phi.T @ phi + reg_mat, phi.T @ y_train)

    # Huber-IRLS refinement aligns Ridge with L1/MAE (BR-I-02) using the same artifact schema
    for _ in range(irls_iters):
        res = y_train - phi @ weights
        new_weights = np.empty_like(weights)
        for col in range(y_train.shape[1]):
            abs_err = np.abs(res[:, col])
            sw = np.where(
                abs_err <= huber_delta,
                1.0,
                huber_delta / np.maximum(abs_err, 1e-6),
            )
            phw = phi * sw[:, None]
            new_weights[:, col] = np.linalg.solve(
                phw.T @ phi + reg_mat,
                phw.T @ y_train[:, col],
            )
        weights = new_weights

    return {
        "model_family": "ridge_poly2",
        "scaler_mean": mean,
        "scaler_std": std,
        "weights": weights,
    }


def _predict_ridge_poly2(params: dict[str, Any], x: np.ndarray) -> np.ndarray:
    x_scaled = _apply_standardizer(x, params["scaler_mean"], params["scaler_std"])
    phi = _expand_poly2(x_scaled)
    preds = phi @ params["weights"]
    return np.clip(preds, 0.0, 180.0)


def _fit_mlp(
    x_train: np.ndarray,
    y_train: np.ndarray,
    reg_lambda: float,
    *,
    hidden_dim: int = 32,
    epochs: int = 180,
    lr: float = 0.02,
    batch_size: int = 64,
    seed: int = 42,
) -> dict[str, Any]:
    mean, std = _fit_standardizer(x_train)
    xs = _apply_standardizer(x_train, mean, std)
    n_samples, in_dim = xs.shape
    out_dim = y_train.shape[1]

    rng = np.random.default_rng(seed)
    w1 = rng.normal(0.0, np.sqrt(1.0 / in_dim), size=(in_dim, hidden_dim))
    b1 = np.zeros(hidden_dim, dtype=np.float64)
    w2 = rng.normal(0.0, np.sqrt(1.0 / hidden_dim), size=(hidden_dim, out_dim))
    b2 = np.mean(y_train, axis=0)

    # Adam moment buffers for [w1, b1, w2, b2]
    params_list = [w1, b1, w2, b2]
    m_buf = [np.zeros_like(p) for p in params_list]
    v_buf = [np.zeros_like(p) for p in params_list]
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    step = 0

    effective_batch = min(batch_size, n_samples)
    for _ in range(epochs):
        perm = rng.permutation(n_samples)
        for start in range(0, n_samples, effective_batch):
            idx = perm[start : start + effective_batch]
            xb = xs[idx]
            yb = y_train[idx]
            bs = float(len(idx))

            z1 = xb @ w1 + b1
            h1 = np.tanh(z1)
            yhat = h1 @ w2 + b2
            diff = (yhat - yb) / bs

            gw2 = h1.T @ diff + reg_lambda * w2
            gb2 = np.sum(diff, axis=0)
            dh1 = diff @ w2.T
            dz1 = dh1 * (1.0 - h1 * h1)
            gw1 = xb.T @ dz1 + reg_lambda * w1
            gb1 = np.sum(dz1, axis=0)

            step += 1
            for param, grad, m, v in zip(
                params_list, [gw1, gb1, gw2, gb2], m_buf, v_buf, strict=True
            ):
                m[:] = beta1 * m + (1.0 - beta1) * grad
                v[:] = beta2 * v + (1.0 - beta2) * (grad * grad)
                m_hat = m / (1.0 - beta1**step)
                v_hat = v / (1.0 - beta2**step)
                param -= lr * m_hat / (np.sqrt(v_hat) + eps)

    return {
        "model_family": "mlp",
        "hidden_dim": hidden_dim,
        "scaler_mean": mean,
        "scaler_std": std,
        "w1": w1,
        "b1": b1,
        "w2": w2,
        "b2": b2,
    }


def _predict_mlp(params: dict[str, Any], x: np.ndarray) -> np.ndarray:
    xs = _apply_standardizer(x, params["scaler_mean"], params["scaler_std"])
    h1 = np.tanh(xs @ params["w1"] + params["b1"])
    preds = h1 @ params["w2"] + params["b2"]
    return np.clip(preds, 0.0, 180.0)


def _regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> tuple[float, float, float]:
    err = y_true - y_pred
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err * err)))
    ss_res = float(np.sum(err * err))
    centered = y_true - np.mean(y_true, axis=0)
    ss_tot = float(np.sum(centered * centered))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-9 else 1.0
    return round(mae, 4), round(rmse, 4), round(r2, 4)


def _select_best_lambda_cv(
    x: np.ndarray,
    y: np.ndarray,
    session_ids: np.ndarray,
    *,
    is_mlp: bool,
) -> tuple[float, float | None]:
    """Run session-grouped k-fold cross-validation to select optimal L2 lambda."""
    unique_sessions = list(dict.fromkeys(session_ids.tolist()))
    if len(unique_sessions) < 2:
        return DEFAULT_LAMBDA, None

    k_folds = min(5, len(unique_sessions))
    folds = [set(unique_sessions[i::k_folds]) for i in range(k_folds)]
    grid = MLP_LAMBDA_GRID if is_mlp else RIDGE_LAMBDA_GRID

    best_lambda = DEFAULT_LAMBDA
    best_cv_mae = float("inf")

    for cand_lambda in grid:
        fold_maes: list[float] = []
        for val_sessions in folds:
            val_mask = np.isin(session_ids, list(val_sessions))
            train_mask = ~val_mask
            if not np.any(train_mask) or not np.any(val_mask):
                continue

            if is_mlp:
                params = _fit_mlp(x[train_mask], y[train_mask], cand_lambda, epochs=75)
                preds = _predict_mlp(params, x[val_mask])
            else:
                params = _fit_ridge_poly2(x[train_mask], y[train_mask], cand_lambda, irls_iters=3)
                preds = _predict_ridge_poly2(params, x[val_mask])
            fold_maes.append(float(np.mean(np.abs(y[val_mask] - preds))))

        if fold_maes:
            mean_cv_mae = sum(fold_maes) / len(fold_maes)
            if mean_cv_mae < best_cv_mae:
                best_cv_mae = mean_cv_mae
                best_lambda = float(cand_lambda)

    return best_lambda, (round(best_cv_mae, 4) if best_cv_mae < float("inf") else None)


def train_model_in_memory(
    x: np.ndarray,
    y: np.ndarray,
    session_ids: np.ndarray,
    *,
    architecture: str,
) -> dict[str, Any]:
    """Train either Ridge Poly-2 or 2-layer MLP with automatic session-grouped CV."""
    is_mlp = "mlp" in architecture.lower()
    best_lambda, cv_mae = _select_best_lambda_cv(x, y, session_ids, is_mlp=is_mlp)

    if is_mlp:
        params = _fit_mlp(x, y, best_lambda, epochs=180)
        preds = _predict_mlp(params, x)
    else:
        params = _fit_ridge_poly2(x, y, best_lambda)
        preds = _predict_ridge_poly2(params, x)

    train_mae, train_rmse, train_r2 = _regression_metrics(y, preds)

    # Benchmark mean single-frame inference latency across 100 iterations
    probe = x[:1]
    t0 = time.perf_counter()
    for _ in range(100):
        if is_mlp:
            _predict_mlp(params, probe)
        else:
            _predict_ridge_poly2(params, probe)
    latency_ms = round(((time.perf_counter() - t0) / 100.0) * 1000.0, 4)

    serialized_weights = (
        {
            "hidden_dim": int(params["hidden_dim"]),
            "w1": params["w1"].tolist(),
            "b1": params["b1"].tolist(),
            "w2": params["w2"].tolist(),
            "b2": params["b2"].tolist(),
        }
        if is_mlp
        else {"weights": params["weights"].tolist()}
    )

    return {
        "schema_version": "dexmimic.weights.v1",
        "architecture": architecture,
        "model_family": params["model_family"],
        "feature_mode": "temporal_12f",
        "input_dim": 12,
        "output_dim": 6,
        "scaler_mean": params["scaler_mean"].tolist(),
        "scaler_std": params["scaler_std"].tolist(),
        "best_lambda": best_lambda,
        "cv_mae_deg": cv_mae,
        "train_mae_deg": train_mae,
        "train_rmse_deg": train_rmse,
        "train_r2": train_r2,
        "train_frame_count": int(len(x)),
        "inference_latency_ms": latency_ms,
        "trained_at": datetime.now(UTC).isoformat(),
        "parameters": serialized_weights,
    }


def resolve_artifact_path(artifact_uri: str, base_dir: Path | None = None) -> Path:
    """Resolve `local://...` or filesystem artifact URI to a concrete Path."""
    root = base_dir or Path(settings.model_artifacts_dir)
    if artifact_uri.startswith("local://"):
        rel = artifact_uri[len("local://") :]
        # If stored as local://artifacts/models/<name>.json, resolve under configured dir
        filename = Path(rel).name
        return root / filename
    return Path(artifact_uri)


def save_model_artifact(
    payload: dict[str, Any],
    *,
    version_tag: str,
    artifacts_dir: Path | None = None,
) -> tuple[str, str]:
    """Persist artifact JSON weights to disk and return (artifact_uri, sha256_hex)."""
    target_dir = artifacts_dir or Path(settings.model_artifacts_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_tag = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in version_tag)
    file_path = target_dir / f"{safe_tag}.json"
    raw_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    file_path.write_bytes(raw_bytes)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    return f"local://artifacts/models/{file_path.name}", sha256_hex


def load_and_verify_artifact(
    artifact_uri: str,
    expected_sha256: str | None,
    *,
    artifacts_dir: Path | None = None,
) -> dict[str, Any]:
    """Load JSON model weights and verify SHA-256 integrity before inference."""
    path = resolve_artifact_path(artifact_uri, artifacts_dir)
    if not path.is_file():
        raise FileNotFoundError(f"Model artifact file not found at '{path}'.")

    raw_bytes = path.read_bytes()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    if expected_sha256 is not None and actual_sha != expected_sha256:
        raise ValueError(
            f"Artifact SHA-256 check failed: expected {expected_sha256}, got {actual_sha}."
        )
    return json.loads(raw_bytes.decode("utf-8"))


def predict_with_artifact(
    artifact: dict[str, Any],
    poses: np.ndarray,
    session_ids: list[str] | np.ndarray | None = None,
) -> np.ndarray:
    """Run deterministic offline 6-DoF inference using a verified weight artifact."""
    x = build_temporal_features(poses, session_ids)
    mean = np.asarray(artifact["scaler_mean"], dtype=np.float64)
    std = np.asarray(artifact["scaler_std"], dtype=np.float64)
    family = artifact["model_family"]
    p = artifact["parameters"]

    if family == "mlp":
        params = {
            "scaler_mean": mean,
            "scaler_std": std,
            "w1": np.asarray(p["w1"], dtype=np.float64),
            "b1": np.asarray(p["b1"], dtype=np.float64),
            "w2": np.asarray(p["w2"], dtype=np.float64),
            "b2": np.asarray(p["b2"], dtype=np.float64),
        }
        return _predict_mlp(params, x)

    if family == "ridge_poly2":
        params = {
            "scaler_mean": mean,
            "scaler_std": std,
            "weights": np.asarray(p["weights"], dtype=np.float64),
        }
        return _predict_ridge_poly2(params, x)

    raise ValueError(f"Unsupported model_family in artifact: '{family}'.")


async def load_synchronized_6dof_frames(
    db: AsyncSession,
    session_ids: list[UUID],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Load complete synchronized 6-DoF frames (channels 1..6) ordered chronologically."""
    if not session_ids:
        return (
            np.empty((0, 6), dtype=np.float64),
            np.empty((0, 6), dtype=np.float64),
            np.empty((0,), dtype=str),
        )

    stmt = (
        select(
            TelemetrySample.session_id,
            TelemetrySample.recorded_at,
            TelemetrySample.channel_id,
            TelemetrySample.glove_calibrated_norm,
            TelemetrySample.actual_angle_deg,
        )
        .where(
            TelemetrySample.session_id.in_(session_ids),
            TelemetrySample.channel_id.between(1, 6),
        )
        .order_by(
            TelemetrySample.session_id.asc(),
            TelemetrySample.recorded_at.asc(),
            TelemetrySample.channel_id.asc(),
        )
    )
    rows = (await db.execute(stmt)).all()

    grouped: dict[tuple[UUID, datetime], dict[int, tuple[float, float]]] = defaultdict(dict)
    for sess_id, recorded_at, cid, norm_val, actual_deg in rows:
        grouped[(sess_id, recorded_at)][int(cid)] = (float(norm_val), float(actual_deg))

    poses: list[list[float]] = []
    targets: list[list[float]] = []
    frame_sessions: list[str] = []

    for (sess_id, _ts), ch_map in grouped.items():
        if len(ch_map) == 6:
            poses.append([ch_map[c][0] for c in range(1, 7)])
            targets.append([ch_map[c][1] for c in range(1, 7)])
            frame_sessions.append(str(sess_id))

    if not poses:
        return (
            np.empty((0, 6), dtype=np.float64),
            np.empty((0, 6), dtype=np.float64),
            np.empty((0,), dtype=str),
        )

    return (
        np.asarray(poses, dtype=np.float64),
        np.asarray(targets, dtype=np.float64),
        np.asarray(frame_sessions),
    )


class TelemetryMLModelTrainer:
    """Real ML trainer reading synchronized 6-DoF TimescaleDB telemetry (MF-8, BR-I-01)."""

    adapter_name = "numpy_temporal_6dof_trainer_v1"

    def __init__(self, db: AsyncSession, artifacts_dir: Path | None = None) -> None:
        self.db = db
        self.artifacts_dir = artifacts_dir

    async def train_candidate(
        self,
        *,
        version_tag: str,
        train_session_ids: list[UUID],
        architecture: str,
    ) -> TrainingArtifactResult:
        poses, targets, session_groups = await load_synchronized_6dof_frames(
            self.db, train_session_ids
        )
        if len(poses) == 0:
            raise ValueError(
                "Valid training sessions contain zero complete 6-DoF synchronized frames."
            )

        features = build_temporal_features(poses, session_groups)
        artifact_payload = train_model_in_memory(
            features,
            targets,
            session_groups,
            architecture=architecture,
        )
        artifact_uri, sha256_hex = save_model_artifact(
            artifact_payload,
            version_tag=version_tag,
            artifacts_dir=self.artifacts_dir,
        )
        return TrainingArtifactResult(
            artifact_format="json_weights",
            artifact_uri=artifact_uri,
            artifact_sha256=sha256_hex,
            adapter_name=self.adapter_name,
            train_frame_count=artifact_payload["train_frame_count"],
            train_mae_deg=artifact_payload["train_mae_deg"],
            train_rmse_deg=artifact_payload["train_rmse_deg"],
            train_r2=artifact_payload["train_r2"],
            best_lambda=artifact_payload["best_lambda"],
            cv_mae_deg=artifact_payload["cv_mae_deg"],
            inference_latency_ms=artifact_payload["inference_latency_ms"],
        )
