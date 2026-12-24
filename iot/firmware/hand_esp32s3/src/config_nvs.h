#pragma once

#include <Arduino.h>
#include <array>
#include <cstdint>

#include "dexmimic_protocol.h"

namespace dexmimic::hand {

struct HandConfig {
    uint8_t espnow_channel = kEspNowChannel;
    float latency_budget_ms = LATENCY_BUDGET_MS;
    // Calibration mirrored from active CalibrationProfile
    std::array<uint16_t, kDofCount> flat_adc = {
        DEFAULT_FLAT_ADC[0], DEFAULT_FLAT_ADC[1], DEFAULT_FLAT_ADC[2],
        DEFAULT_FLAT_ADC[3], DEFAULT_FLAT_ADC[4], DEFAULT_FLAT_ADC[5],
    };
    std::array<uint16_t, kDofCount> bent_adc = {
        DEFAULT_BENT_ADC[0], DEFAULT_BENT_ADC[1], DEFAULT_BENT_ADC[2],
        DEFAULT_BENT_ADC[3], DEFAULT_BENT_ADC[4], DEFAULT_BENT_ADC[5],
    };
    std::array<float, kDofCount> smoothing_alpha = {
        DEFAULT_EMA_ALPHA, DEFAULT_EMA_ALPHA, DEFAULT_EMA_ALPHA,
        DEFAULT_EMA_ALPHA, DEFAULT_EMA_ALPHA, DEFAULT_EMA_ALPHA,
    };
    std::array<float, kDofCount> baseline_gamma = {
        1.0f, 1.0f, 1.0f, 1.0f, 1.0f, 1.0f
    };
    // Active model metadata (weights loaded from dexmimic.weights.v1 JSON)
    char active_model_tag[32] = "baseline-v1.0";
    char active_model_family[24] = "numerical_baseline";
    char active_model_sha256[65] = "";
    uint32_t boot_count = 0U;
};

class HandConfigStore {
public:
    static constexpr const char* kNamespace = "dexmimic_hnd";

    bool begin();
    const HandConfig& get() const { return config_; }

    bool save();
    bool saveCalibration(
        const std::array<uint16_t, kDofCount>& flat_adc,
        const std::array<uint16_t, kDofCount>& bent_adc,
        const std::array<float, kDofCount>& smoothing_alpha
    );
    bool setActiveModelMetadata(const char* version_tag, const char* model_family, const char* sha256);

    bool factoryReset();
    [[noreturn]] void reboot() const;
    String toJson() const;

private:
    HandConfig config_{};
};

}  // namespace dexmimic::hand
