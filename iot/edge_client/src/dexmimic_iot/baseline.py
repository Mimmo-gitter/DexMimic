"""Verified deterministic numerical baseline translator (MF-3, BR-A-02).

Matches backend/app/services/ml/baseline.py exactly.
"""

from __future__ import annotations

import numpy as np


class NumericalBaselineTranslator:
    """Deterministic piecewise-linear/power baseline and safe fallback translator."""

    def __init__(
        self,
        *,
        min_angles_deg: list[float] | None = None,
        max_angles_deg: list[float] | None = None,
        gammas: list[float] | None = None,
        smoothing_alphas: list[float] | None = None,
        hand_max_angle_deg: float = 80.0,
    ) -> None:
        self.min_angles = np.asarray(min_angles_deg or [0.0] * 6, dtype=np.float64)
        self.max_angles = np.asarray(max_angles_deg or [hand_max_angle_deg] * 6, dtype=np.float64)
        self.gammas = np.asarray(gammas or [1.0] * 6, dtype=np.float64)
        self.smoothing_alphas = np.asarray(smoothing_alphas or [0.25] * 6, dtype=np.float64)
        self.hand_max_angle_deg = float(hand_max_angle_deg)

    @staticmethod
    def normalize_adc(adc_raw: int, flat_adc_raw: int, bent_adc_raw: int) -> float:
        """Map raw 16-bit ADS1115 reading into calibrated [0.0, 1.0] bend ratio."""
        span = bent_adc_raw - flat_adc_raw
        if span <= 0:
            raise ValueError("bent_adc_raw must exceed flat_adc_raw for monotonic calibration.")
        ratio = (adc_raw - flat_adc_raw) / float(span)
        return float(np.clip(ratio, 0.0, 1.0))

    def apply_ema_sequence(self, norm_matrix: np.ndarray) -> np.ndarray:
        """Apply causal per-channel EMA smoothing along time axis (N, 6)."""
        arr = np.asarray(norm_matrix, dtype=np.float64)
        if arr.ndim != 2 or arr.shape[1] != 6:
            raise ValueError(f"Expected (N, 6) matrix for EMA smoothing, got {arr.shape}.")
        if len(arr) == 0:
            return arr.copy()

        smoothed = np.empty_like(arr)
        smoothed[0] = arr[0]
        one_minus_alpha = 1.0 - self.smoothing_alphas
        for t in range(1, len(arr)):
            smoothed[t] = self.smoothing_alphas * arr[t] + one_minus_alpha * smoothed[t - 1]
        return smoothed

    def predict_angles(
        self,
        norm_matrix: np.ndarray,
        *,
        apply_ema: bool = False,
    ) -> np.ndarray:
        """Translate calibrated 6-DoF bend ratios [0, 1] into clamped servo target angles."""
        arr = np.clip(np.asarray(norm_matrix, dtype=np.float64), 0.0, 1.0)
        if arr.ndim != 2 or arr.shape[1] != 6:
            raise ValueError(f"Expected (N, 6) normalized matrix, got {arr.shape}.")

        u = self.apply_ema_sequence(arr) if apply_ema else arr
        curved = np.power(u, self.gammas)
        targets = self.min_angles + (self.max_angles - self.min_angles) * curved
        return np.clip(targets, 0.0, self.hand_max_angle_deg)

    def predict_frame(self, norm_pose: np.ndarray) -> np.ndarray:
        """Predict a single 6-DoF frame (shape (6,)) cleanly."""
        vec = np.asarray(norm_pose, dtype=np.float64).reshape(1, 6)
        return self.predict_angles(vec, apply_ema=False)[0]
