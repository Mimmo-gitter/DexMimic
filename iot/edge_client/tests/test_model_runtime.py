"""Tests for pure-NumPy `dexmimic.weights.v1` inference and BR-A-02 fallback watchdog."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from dexmimic_iot.model_runtime import EdgeModelRuntime, expand_poly2


def _make_ridge_artifact() -> tuple[bytes, str]:
    weights = np.zeros((91, 6), dtype=np.float64)
    # Intercept = 10 deg, linear slope on u_i = 20 deg
    weights[0, :] = 10.0
    for i in range(6):
        weights[1 + i, i] = 20.0
    payload = {
        "schema_version": "dexmimic.weights.v1",
        "architecture": "ridge_poly2_6dof",
        "model_family": "ridge_poly2",
        "input_dim": 12,
        "output_dim": 6,
        "scaler_mean": [0.0] * 12,
        "scaler_std": [1.0] * 12,
        "parameters": {"weights": weights.tolist()},
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return raw, hashlib.sha256(raw).hexdigest()


def _make_mlp_artifact() -> tuple[bytes, str]:
    rng = np.random.default_rng(123)
    w1 = rng.normal(0.0, 0.1, size=(12, 32))
    b1 = np.zeros(32, dtype=np.float64)
    w2 = rng.normal(0.0, 0.1, size=(32, 6))
    b2 = np.full(6, 30.0, dtype=np.float64)
    payload = {
        "schema_version": "dexmimic.weights.v1",
        "architecture": "mlp_6x32x6",
        "model_family": "mlp",
        "input_dim": 12,
        "output_dim": 6,
        "scaler_mean": [0.0] * 12,
        "scaler_std": [1.0] * 12,
        "parameters": {
            "hidden_dim": 32,
            "w1": w1.tolist(),
            "b1": b1.tolist(),
            "w2": w2.tolist(),
            "b2": b2.tolist(),
        },
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return raw, hashlib.sha256(raw).hexdigest()


def test_expand_poly2_outputs_91_features() -> None:
    x = np.ones((2, 12), dtype=np.float64)
    phi = expand_poly2(x)
    assert phi.shape == (2, 91)


def test_ridge_poly2_parity_and_sha256_verification(tmp_path: Path) -> None:
    raw, sha = _make_ridge_artifact()
    runtime = EdgeModelRuntime(data_dir=tmp_path, latency_budget_ms=20.0)

    # Tampered digest must be rejected
    with pytest.raises(ValueError, match="SHA-256"):
        runtime.load_artifact_bytes(raw, expected_sha256="0" * 64, version_tag="bad")
    assert not runtime.has_learned_model

    # Valid load & cached persistence
    runtime.load_artifact_bytes(
        raw, expected_sha256=sha, version_tag="v0.5-ridge-prod", persist_filename="v0.5.json"
    )
    assert runtime.has_learned_model
    assert runtime.active_version_tag == "v0.5-ridge-prod"

    pose = np.array([0.5, 0.25, 1.0, 0.0, 0.75, 0.5])
    res = runtime.predict_frame(pose)
    assert res.source == "learned"
    assert not res.fallback_triggered
    expected = np.clip(10.0 + 20.0 * pose, 0.0, 180.0)
    np.testing.assert_allclose(res.target_angles_deg, expected, atol=1e-6)

    # Reload from disk cache with SHA-256 verification
    reloaded = EdgeModelRuntime(data_dir=tmp_path, latency_budget_ms=20.0)
    assert reloaded.try_load_cached_model() is True
    assert reloaded.active_sha256 == sha


def test_mlp_inference_and_br_a_02_fallback_recovery() -> None:
    raw, sha = _make_mlp_artifact()
    runtime = EdgeModelRuntime(latency_budget_ms=20.0)
    runtime.load_artifact_bytes(raw, expected_sha256=sha, version_tag="v0.6-mlp")

    pose = np.full(6, 0.5, dtype=np.float64)
    normal = runtime.predict_frame(pose)
    assert normal.source == "learned"
    assert not normal.fallback_triggered
    assert normal.latency_ms < 20.0

    # Inject 80 ms stall -> immediate fallback to deterministic baseline (BR-A-02)
    runtime.inject_stall(80.0)
    stalled = runtime.predict_frame(pose)
    assert stalled.source == "baseline_fallback"
    assert stalled.fallback_triggered is True
    assert stalled.latency_ms >= 80.0
    np.testing.assert_allclose(stalled.target_angles_deg, np.full(6, 40.0), atol=1e-6)
    assert runtime.fallback_count == 1

    # Clear stall -> clean recovery back to learned model
    runtime.clear_faults()
    recovered = runtime.predict_frame(pose)
    assert recovered.source == "learned"
    assert not recovered.fallback_triggered

    # Runtime exception -> immediate fallback
    runtime.inject_runtime_error(True)
    errored = runtime.predict_frame(pose)
    assert errored.source == "baseline_fallback"
    assert errored.fallback_triggered is True
    assert runtime.fallback_count == 2

    stats = runtime.get_latency_stats()
    assert stats["count"] == 4
    assert stats["max_ms"] >= 80.0
