#pragma once

#include <array>
#include <cstdint>

#include "dexmimic_protocol.h"

namespace dexmimic::hand {

/**
 * Deterministic MF-3 numerical baseline & BR-A-02 safe fallback translator.
 * Exact parity with backend/app/services/ml/baseline.py:
 *   - normalizeAdc: clamp((adc - flat) / (bent - flat), 0, 1)
 *   - EMA: s[t] = alpha * x[t] + (1 - alpha) * s[t - 1]
 *   - Mapping: min + (max - min) * u^gamma, clamped to [0, hand_max_angle_deg]
 */
class BaselineTranslator {
public:
    BaselineTranslator();

    void configure(
        const std::array<float, kDofCount>& min_angles_deg,
        const std::array<float, kDofCount>& max_angles_deg,
        const std::array<float, kDofCount>& gammas,
        const std::array<float, kDofCount>& smoothing_alphas,
        float hand_max_angle_deg = MAX_ANGLE_DEG
    );

    void resetEma();

    static float normalizeAdc(uint16_t adc_raw, uint16_t flat_adc_raw, uint16_t bent_adc_raw);

    std::array<float, kDofCount> updateEma(const std::array<float, kDofCount>& raw_norm);

    std::array<float, kDofCount> predictAngles(
        const std::array<float, kDofCount>& norm_pose,
        bool apply_ema = false
    );

private:
    std::array<float, kDofCount> min_angles_{};
    std::array<float, kDofCount> max_angles_{};
    std::array<float, kDofCount> gammas_{};
    std::array<float, kDofCount> alphas_{};
    std::array<float, kDofCount> ema_state_{};
    bool ema_initialized_ = false;
    float hand_max_angle_deg_ = MAX_ANGLE_DEG;
};

}  // namespace dexmimic::hand
