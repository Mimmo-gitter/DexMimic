#pragma once

#include <Arduino.h>
#include <array>
#include <cstdint>

#include "dexmimic_protocol.h"

namespace dexmimic::glove {

struct GloveConfig {
    uint16_t sample_rate_hz = DEFAULT_SAMPLE_RATE_HZ;
    float ema_alpha = DEFAULT_EMA_ALPHA;
    PowerMode power_mode = PowerMode::OptionAUsbC;
    uint16_t lipo_capacity_mah = 650U;
    uint8_t espnow_channel = kEspNowChannel;
    // Default target MAC matches backend/scripts/seed_db.py HAND-S3-01
    std::array<uint8_t, 6> peer_mac = {0xAA, 0xBB, 0xCC, 0x11, 0x33, 0x01};
    char wifi_ssid[33] = "DexMimic-Lab";
    std::array<uint16_t, kDofCount> flat_adc = {
        DEFAULT_FLAT_ADC[0], DEFAULT_FLAT_ADC[1], DEFAULT_FLAT_ADC[2],
        DEFAULT_FLAT_ADC[3], DEFAULT_FLAT_ADC[4], DEFAULT_FLAT_ADC[5],
    };
    std::array<uint16_t, kDofCount> bent_adc = {
        DEFAULT_BENT_ADC[0], DEFAULT_BENT_ADC[1], DEFAULT_BENT_ADC[2],
        DEFAULT_BENT_ADC[3], DEFAULT_BENT_ADC[4], DEFAULT_BENT_ADC[5],
    };
    uint32_t boot_count = 0U;
};

class GloveConfigStore {
public:
    static constexpr const char* kNamespace = "dexmimic_glv";

    bool begin();
    const GloveConfig& get() const { return config_; }

    bool saveConfig();
    bool saveCalibration(
        const std::array<uint16_t, kDofCount>& flat_adc,
        const std::array<uint16_t, kDofCount>& bent_adc,
        float ema_alpha
    );

    bool updateFromJson(const String& json_payload, String& out_error);
    String configToJson() const;

    bool updateCalibrationFromJson(const String& json_payload, String& out_error);
    String calibrationToJson() const;

    bool factoryReset();
    [[noreturn]] void reboot() const;

    static bool parseMacString(const char* mac_str, std::array<uint8_t, 6>& out_mac);
    static String formatMacString(const std::array<uint8_t, 6>& mac);

private:
    GloveConfig config_{};
    bool initialized_ = false;
};

}  // namespace dexmimic::glove
