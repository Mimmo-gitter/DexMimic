#include "ads1115_reader.h"

#include <Wire.h>

namespace dexmimic::glove {

bool DualAds1115Reader::begin(int sda_pin, int scl_pin) {
    Wire.begin(sda_pin, scl_pin, kI2cClockHz);

    ads1_ok_ = ads1_.begin(I2C_ADDR_ADS1115_1, &Wire);
    if (ads1_ok_) {
        ads1_.setGain(GAIN_ONE);
        ads1_.setDataRate(RATE_ADS1115_860SPS);
    }

    ads2_ok_ = ads2_.begin(I2C_ADDR_ADS1115_2, &Wire);
    if (ads2_ok_) {
        ads2_.setGain(GAIN_ONE);
        ads2_.setDataRate(RATE_ADS1115_860SPS);
    }

    resetEma();
    return ads1_ok_ && ads2_ok_;
}

void DualAds1115Reader::resetEma() {
    ema_initialized_ = false;
    ema_state_.fill(0.0f);
}

GloveFrame DualAds1115Reader::readFrame(
    const std::array<uint16_t, kDofCount>& flat_adc,
    const std::array<uint16_t, kDofCount>& bent_adc,
    float ema_alpha
) {
    GloveFrame frame{};
    frame.timestamp_us = micros();
    frame.fault_mask = 0U;

    const float alpha = clampFloat(ema_alpha, 0.05f, 1.0f);
    const float one_minus_alpha = 1.0f - alpha;

    // Channel-to-(chip, pin) map (DoF 2 thumb_curl <-> DoF 3 index_curl swapped to match glove)
    static constexpr uint8_t kChipMap[kDofCount] = {1U, 1U, 1U, 2U, 2U, 2U};
    static constexpr uint8_t kPinMap[kDofCount] = {0U, 2U, 1U, 0U, 1U, 2U};

    for (std::size_t ch = 0; ch < kDofCount; ++ch) {
        int16_t signed_raw = 0;
        const bool is_chip1 = (kChipMap[ch] == 1U);
        const uint8_t pin = kPinMap[ch];

        if (is_chip1) {
            signed_raw = ads1_ok_ ? ads1_.readADC_SingleEnded(pin) : static_cast<int16_t>(32767);
        } else {
            signed_raw = ads2_ok_ ? ads2_.readADC_SingleEnded(pin) : static_cast<int16_t>(32767);
        }

        // Clamp negative zero-crossing noise before packing into uint16_t wire field
        const uint16_t adc_u16 = (signed_raw < 0) ? 0U : static_cast<uint16_t>(signed_raw);
        const float volts = adcRawToVolts(static_cast<int16_t>(adc_u16));

        float r_ohms = 0.0f;
        const SensorFaultStatus status = voltsToFlexResistanceOhms(volts, r_ohms);

        GloveChannelReading& reading = frame.channels[ch];
        reading.adc_raw = adc_u16;
        reading.volts = volts;
        reading.resistance_ohms = r_ohms;
        reading.status = status;

        if (status == SensorFaultStatus::OpenCircuit) {
            frame.fault_mask |= static_cast<uint8_t>(1U << ch);
            frame.fault_mask |= FAULT_MASK_OPEN_ANY;
        } else if (status == SensorFaultStatus::ShortFault) {
            frame.fault_mask |= static_cast<uint8_t>(1U << ch);
            frame.fault_mask |= FAULT_MASK_SHORT_ANY;
        }

        const float span = static_cast<float>(bent_adc[ch]) - static_cast<float>(flat_adc[ch]);
        const float norm = (span > 1.0f)
                               ? clampFloat(
                                     (static_cast<float>(adc_u16) - static_cast<float>(flat_adc[ch])) /
                                         span,
                                     0.0f, 1.0f
                                 )
                               : 0.0f;
        reading.norm_raw = norm;

        if (!ema_initialized_) {
            ema_state_[ch] = norm;
        } else {
            ema_state_[ch] = alpha * norm + one_minus_alpha * ema_state_[ch];
        }
        reading.norm_ema = ema_state_[ch];
    }

    ema_initialized_ = true;
    return frame;
}

}  // namespace dexmimic::glove
