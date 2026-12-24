#include "baseline_translator.h"

#include <cmath>

namespace dexmimic::hand {

BaselineTranslator::BaselineTranslator() {
    min_angles_.fill(MIN_ANGLE_DEG);
    max_angles_.fill(MAX_ANGLE_DEG);
    gammas_.fill(1.0f);
    alphas_.fill(DEFAULT_EMA_ALPHA);
    ema_state_.fill(0.0f);
}

void BaselineTranslator::configure(
    const std::array<float, kDofCount>& min_angles_deg,
    const std::array<float, kDofCount>& max_angles_deg,
    const std::array<float, kDofCount>& gammas,
    const std::array<float, kDofCount>& smoothing_alphas,
    float hand_max_angle_deg
) {
    min_angles_ = min_angles_deg;
    max_angles_ = max_angles_deg;
    gammas_ = gammas;
    for (std::size_t i = 0; i < kDofCount; ++i) {
        alphas_[i] = clampFloat(smoothing_alphas[i], 0.05f, 1.0f);
    }
    hand_max_angle_deg_ = hand_max_angle_deg;
}

void BaselineTranslator::resetEma() {
    ema_initialized_ = false;
    ema_state_.fill(0.0f);
}

float BaselineTranslator::normalizeAdc(
    uint16_t adc_raw,
    uint16_t flat_adc_raw,
    uint16_t bent_adc_raw
) {
    const int32_t span = static_cast<int32_t>(bent_adc_raw) - static_cast<int32_t>(flat_adc_raw);
    if (span <= 0) {
        return 0.0f;
    }
    const float ratio =
        static_cast<float>(static_cast<int32_t>(adc_raw) - static_cast<int32_t>(flat_adc_raw)) /
        static_cast<float>(span);
    return clampFloat(ratio, 0.0f, 1.0f);
}

std::array<float, kDofCount> BaselineTranslator::updateEma(
    const std::array<float, kDofCount>& raw_norm
) {
    if (!ema_initialized_) {
        for (std::size_t i = 0; i < kDofCount; ++i) {
            ema_state_[i] = clampFloat(raw_norm[i], 0.0f, 1.0f);
        }
        ema_initialized_ = true;
        return ema_state_;
    }

    for (std::size_t i = 0; i < kDofCount; ++i) {
        const float u = clampFloat(raw_norm[i], 0.0f, 1.0f);
        ema_state_[i] = alphas_[i] * u + (1.0f - alphas_[i]) * ema_state_[i];
    }
    return ema_state_;
}

std::array<float, kDofCount> BaselineTranslator::predictAngles(
    const std::array<float, kDofCount>& norm_pose,
    bool apply_ema
) {
    const std::array<float, kDofCount> u = apply_ema ? updateEma(norm_pose) : norm_pose;
    std::array<float, kDofCount> out{};
    for (std::size_t i = 0; i < kDofCount; ++i) {
        const float clamped_u = clampFloat(u[i], 0.0f, 1.0f);
        const float curved = std::pow(clamped_u, gammas_[i]);
        const float target = min_angles_[i] + (max_angles_[i] - min_angles_[i]) * curved;
        out[i] = clampFloat(target, MIN_ANGLE_DEG, hand_max_angle_deg_);
    }
    return out;
}

}  // namespace dexmimic::hand
