#include "power_manager.h"

#include <Arduino.h>
#include <esp_sleep.h>
#include <esp_wifi.h>

namespace dexmimic::glove {

namespace {
// Measured/datasheet typical current budget for Seeed XIAO ESP32C3 + dual ADS1115
// + 6x Spectra Symbol 22k/25k-75k low-side dividers at 3.3 V (BLE + ESP-NOW @ 50 Hz):
//   - Flex dividers (6 x ~0.07 mA):                     ~0.42 mA continuous
//   - Dual ADS1115 @ 860 SPS single-shot:               ~0.30 mA active, ~0.01 mA power-down
//   - XIAO ESP32C3 RF TX burst (+11 dBm, 80 MHz):      ~130.0 mA
//   - XIAO ESP32C3 light sleep w/ BLE link maintained:  ~18.0 mA
//   - Option A continuous USB-C (160 MHz, +19.5 dBm):  ~115.0 mA average
constexpr float kActiveBurstMaOptionA = 115.0f;
constexpr float kActiveBurstMaOptionB = 130.0f;
constexpr float kLightSleepMa = 18.0f;
constexpr float kFlexDividersMa = 0.42f;
constexpr float kDualAdsActiveMa = 0.30f;
constexpr float kDualAdsSleepMa = 0.01f;
constexpr float kUsableLipoEfficiency = 0.85f;  // 85% usable capacity above 3.3 V LDO dropout
constexpr float kSc4MinHours = 10.0f;
}  // namespace

void PowerManager::begin(PowerMode mode, uint16_t lipo_capacity_mah, int vbat_adc_pin) {
    mode_ = mode;
    lipo_capacity_mah_ = lipo_capacity_mah;
    vbat_adc_pin_ = vbat_adc_pin;

    if (vbat_adc_pin_ >= 0) {
        pinMode(vbat_adc_pin_, INPUT);
        analogSetPinAttenuation(vbat_adc_pin_, ADC_11db);
    }

    if (mode_ == PowerMode::OptionBLiPo) {
        // Reduce CPU clock to 80 MHz to save active current while keeping 50 Hz loop deterministic
        setCpuFrequencyMhz(80);
    } else {
        setCpuFrequencyMhz(160);
    }

    applyRadioPowerPolicy();
}

void PowerManager::applyRadioPowerPolicy() const {
    if (mode_ == PowerMode::OptionBLiPo) {
        // +11 dBm (44 in 0.25 dBm units) is ample for <=5 m desk-range ESP-NOW link
        esp_wifi_set_max_tx_power(44);
        esp_wifi_set_ps(WIFI_PS_MIN_MODEM);
    } else {
        // +19.5 dBm (78 in 0.25 dBm units) for maximum link margin on USB-C power
        esp_wifi_set_max_tx_power(78);
        esp_wifi_set_ps(WIFI_PS_NONE);
    }
}

void PowerManager::sleepUntilNextTick(uint32_t next_tick_us) const {
    const int32_t remaining_us = static_cast<int32_t>(next_tick_us - micros());
    if (remaining_us <= 0) {
        return;
    }

    if (mode_ == PowerMode::OptionBLiPo && remaining_us > 3500) {
        // Guardband of 1.5 ms for oscillator/BLE wakeup latency
        const uint64_t sleep_us = static_cast<uint64_t>(remaining_us - 1500);
        esp_sleep_enable_timer_wakeup(sleep_us);
        esp_light_sleep_start();
    }

    // Fine-grain settle to deterministic sample instant
    const int32_t tail_us = static_cast<int32_t>(next_tick_us - micros());
    if (tail_us > 1000) {
        delay(static_cast<uint32_t>(tail_us / 1000));
    }
    const int32_t spin_us = static_cast<int32_t>(next_tick_us - micros());
    if (spin_us > 0) {
        delayMicroseconds(static_cast<uint32_t>(spin_us));
    }
}

uint8_t PowerManager::readBatteryPercent() const {
    if (mode_ == PowerMode::OptionAUsbC) {
        return BATTERY_USB_EXTERNAL;
    }
    if (vbat_adc_pin_ < 0) {
        // Nominal estimate reported when external divider resistor pair is unpopulated
        return 100U;
    }
    const uint32_t mv = analogReadMilliVolts(vbat_adc_pin_);
    const float vbat = (static_cast<float>(mv) * 2.0f) / 1000.0f;  // 100k/100k divider
    const float pct = ((vbat - 3.30f) / (4.20f - 3.30f)) * 100.0f;
    return static_cast<uint8_t>(clampFloat(pct, 0.0f, 100.0f));
}

PowerBudgetEstimate PowerManager::estimateRuntime(
    PowerMode mode,
    uint16_t lipo_capacity_mah,
    uint16_t sample_rate_hz,
    uint32_t active_window_us
) {
    PowerBudgetEstimate est{};
    const float period_us = 1000000.0f / static_cast<float>(sample_rate_hz > 0U ? sample_rate_hz : 50U);

    if (mode == PowerMode::OptionAUsbC) {
        est.duty_cycle_active = 1.0f;
        est.avg_current_ma = kActiveBurstMaOptionA + kFlexDividersMa + kDualAdsActiveMa;
        est.est_runtime_hours = 0.0f;  // Mains / USB-C powered indefinitely
        est.meets_sc4_target = true;
        return est;
    }

    const float duty = clampFloat(static_cast<float>(active_window_us) / period_us, 0.05f, 1.0f);
    const float avg_mcu_ma = duty * kActiveBurstMaOptionB + (1.0f - duty) * kLightSleepMa;
    const float avg_adc_ma = duty * kDualAdsActiveMa + (1.0f - duty) * kDualAdsSleepMa;

    est.duty_cycle_active = duty;
    est.avg_current_ma = avg_mcu_ma + avg_adc_ma + kFlexDividersMa;
    est.est_runtime_hours =
        (static_cast<float>(lipo_capacity_mah) * kUsableLipoEfficiency) / est.avg_current_ma;
    est.meets_sc4_target = est.est_runtime_hours >= kSc4MinHours;
    return est;
}

}  // namespace dexmimic::glove
