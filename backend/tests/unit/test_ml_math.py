from pathlib import Path

import numpy as np
import pytest

from app.services.ml.baseline import NumericalBaselineTranslator
from app.services.ml.trainer import (
    build_temporal_features,
    load_and_verify_artifact,
    predict_with_artifact,
    save_model_artifact,
    train_model_in_memory,
)


def _synthetic_coupled_sessions(n_sessions: int = 4, frames_per_sess: int = 35):
    poses_all: list[np.ndarray] = []
    targets_all: list[np.ndarray] = []
    sess_ids: list[str] = []

    for s_idx in range(n_sessions):
        t = np.linspace(0.0, 2.0 * np.pi, frames_per_sess)
        u = np.column_stack([0.5 * (1.0 - np.cos(t + 0.15 * c + 0.3 * s_idx)) for c in range(6)])
        du = np.zeros_like(u)
        du[1:] = u[1:] - u[:-1]
        y = np.zeros_like(u)
        for c in range(6):
            nbr = u[:, min(5, c + 1)]
            y[:, c] = np.clip(
                68.0 * (u[:, c] ** 1.28) + 9.5 * u[:, c] * nbr - 14.0 * du[:, c],
                0.0,
                80.0,
            )
        poses_all.append(u)
        targets_all.append(y)
        sess_ids.extend([f"s-{s_idx}"] * frames_per_sess)

    return np.vstack(poses_all), np.vstack(targets_all), np.asarray(sess_ids)


def test_numerical_baseline_normalization_ema_and_clamp() -> None:
    base = NumericalBaselineTranslator(hand_max_angle_deg=80.0)
    assert base.normalize_adc(14042, 14042, 20412) == 0.0
    assert base.normalize_adc(20412, 14042, 20412) == 1.0
    assert base.normalize_adc(25000, 14042, 20412) == 1.0
    assert 0.45 < base.normalize_adc(17227, 14042, 20412) < 0.55

    seq = np.array([[0.0] * 6, [1.0] * 6, [1.0] * 6])
    ema = base.apply_ema_sequence(seq)
    assert np.allclose(ema[0], 0.0)
    assert np.allclose(ema[1], 0.25)

    preds = base.predict_angles(np.array([[0.5] * 6, [1.5] * 6]))
    assert np.allclose(preds[0], 40.0)
    assert np.allclose(preds[1], 80.0)


def test_temporal_features_reset_delta_at_session_boundaries() -> None:
    poses = np.array(
        [
            [0.2] * 6,
            [0.5] * 6,
            [0.9] * 6,
            [0.1] * 6,
        ]
    )
    sess = ["s1", "s1", "s2", "s2"]
    feat = build_temporal_features(poses, sess)
    assert feat.shape == (4, 12)
    # s1[0]: du = 0
    assert np.allclose(feat[0, 6:], 0.0)
    # s1[1]: du = 0.5 - 0.2 = 0.3
    assert np.allclose(feat[1, 6:], 0.3)
    # s2[0]: du MUST be 0.0 (no bleed from s1)
    assert np.allclose(feat[2, 6:], 0.0)
    # s2[1]: du = 0.1 - 0.9 = -0.8
    assert np.allclose(feat[3, 6:], -0.8)


def test_ridge_and_mlp_cv_beat_baseline_and_verify_sha256(tmp_path: Path) -> None:
    u_train, y_train, s_train = _synthetic_coupled_sessions(n_sessions=4, frames_per_sess=30)
    u_test, y_test, s_test = _synthetic_coupled_sessions(n_sessions=2, frames_per_sess=30)

    x_train = build_temporal_features(u_train, s_train)
    baseline_mae = float(
        np.mean(np.abs(y_test - NumericalBaselineTranslator().predict_angles(u_test)))
    )

    for arch in ("ridge_poly2_6dof", "mlp_6x32x6"):
        artifact = train_model_in_memory(x_train, y_train, s_train, architecture=arch)
        assert artifact["best_lambda"] is not None
        assert artifact["cv_mae_deg"] is not None
        assert artifact["train_frame_count"] == len(u_train)
        assert artifact["inference_latency_ms"] >= 0.0

        uri, sha = save_model_artifact(artifact, version_tag=f"test-{arch}", artifacts_dir=tmp_path)
        loaded = load_and_verify_artifact(uri, sha, artifacts_dir=tmp_path)
        preds = predict_with_artifact(loaded, u_test, s_test)
        cand_mae = float(np.mean(np.abs(y_test - preds)))
        assert cand_mae < baseline_mae

        # Tamper detection
        with pytest.raises(ValueError, match="SHA-256"):
            load_and_verify_artifact(uri, "0" * 64, artifacts_dir=tmp_path)
