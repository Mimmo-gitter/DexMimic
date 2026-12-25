#pragma once

#include <Adafruit_ADS1X15.h>
#include <array>
#include <cstdint>

#include "dexmimic_protocol.h"

namespace dexmimic::glove {

struct GloveChannelReading {
    uint16_t adc_raw = 0U;          // Clamped non-negative raw ADS1115 count
    float volts = 0.0f;             // V_AIN = adc_raw * (4.096 / 32768)
    float resistance_ohms = 0.0f;   // R_flex = R_pullup * V_AIN / (V_DD - V_AIN), -1 on open
    float norm_raw = 0.0f;          // Calibrated [0, 1] before EMA
    float norm_ema = 0.0f;          // Calibrated [0, 1] after per-channel EMA
    SensorFaultStatus status = SensorFaultStatus::Ok;
};

struct GloveFrame {
    std::array<GloveChannelReading, kDofCount> channels{};
    uint8_t fault_mask = 0U;
    uint32_t timestamp_us = 0U;
};

/**
 * Dual ADS1115 acquisition driver for Seeed XIAO ESP32C3:
 *   - U1 (0x48, ADDR=GND): A0=thumb_opposition, A1=index_curl, A2=thumb_curl (A3 GND ref)
 *   - U2 (0x49, ADDR=VDD): A0=middle_curl,      A1=ring_curl,  A2=pinky_curl (A3 GND ref)
 * Configured for GAIN_ONE (+/-4.096 V) and RATE_ADS1115_860SPS.
 * (DoF 2 thumb_curl and DoF 3 index_curl swapped to match assembled glove wiring.)
 */
class DualAds1115Reader {
public:
    // Seeed XIAO ESP32C3 default hardware I2C pins
    static constexpr int kDefaultSdaPin = 6;  // D4
    static constexpr int kDefaultSclPin = 7;  // D5
    static constexpr uint32_t kI2cClockHz = 400000U;

    bool begin(int sda_pin = kDefaultSdaPin, int scl_pin = kDefaultSclPin);
    bool isHealthy() const { return ads1_ok_ && ads2_ok_; }

    // Samples all 6 channels, applies Ohm's law + fault checks + EMA smoothing.
    GloveFrame readFrame(
        const std::array<uint16_t, kDofCount>& flat_adc,
        const std::array<uint16_t, kDofCount>& bent_adc,
        float ema_alpha
    );

    void resetEma();

private:
    Adafruit_ADS1115 ads1_{};
    Adafruit_ADS1115 ads2_{};
    bool ads1_ok_ = false;
    bool ads2_ok_ = false;
    bool ema_initialized_ = false;
    std::array<float, kDofCount> ema_state_{};
};

}  // namespace dexmimic::glove
