import numpy as np

from app.services.analytics_service import _estimate_phase_lag_ms, _ols_slope, _pearson_corr


def test_ols_slope_and_pearson_and_phase_lag() -> None:
    # Exact linear resistance drift: 25000 + 250 * day
    days = [0.0, 4.0, 10.0]
    res = [25000.0, 26000.0, 27500.0]
    assert _ols_slope(days, res) == 250.0
    assert _ols_slope([0.0], [25000.0]) is None

    # Pearson r
    a = np.linspace(0.0, 80.0, 20)
    b = 0.95 * a + 1.5
    assert _pearson_corr(a, b) == 1.0

    # Shifted sine wave lag detection (2 steps * 100 ms = 200 ms)
    t = np.linspace(0.0, 2.0 * np.pi, 32)
    target = np.sin(t)
    actual = np.roll(target, 2)
    lag_ms = _estimate_phase_lag_ms(target, actual, dt_ms=100.0)
    assert lag_ms == 200.0
