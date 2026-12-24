#pragma once

#include <cstdint>

#include "dexmimic_protocol.h"

namespace dexmimic::glove {

struct PowerBudgetEstimate {
    float avg_current_ma = 0.0f;
    float est_runtime_hours = 0.0f;
    float duty_cycle_active = 0.0f;
    bool meets_sc4_target = false;  // VNS SC-4: 10-15 h continuous streaming
};

/**
 * Manages Option A (USB-C rail) vs Option B (1S LiPo 500-800 mAh) power policy,
 * light-sleep duty cycling between 50 Hz samples, and RF TX power tuning.
 */
class PowerManager {
public:
    // Optional 100k/100k resistor divider on XIAO ESP32C3 A0 (GPIO2) for VBAT sensing.
    // Set to -1 when powered strictly via Option A USB-C without battery divider.
    static constexpr int kDefaultVbatAdcPin = 2;

    void begin(PowerMode mode, uint16_t lipo_capacity_mah, int vbat_adc_pin = -1);
    void applyRadioPowerPolicy() const;

    // Sleeps cleanly for remaining budget within the 50 Hz frame (light-sleep in Option B).
    void sleepUntilNextTick(uint32_t next_tick_us) const;

    // Returns 0..100 % in Option B when divider pin configured; BATTERY_USB_EXTERNAL in Option A.
    uint8_t readBatteryPercent() const;

    PowerMode mode() const { return mode_; }
    uint16_t lipoCapacityMah() const { return lipo_capacity_mah_; }

    // SC-4 runtime budget estimator using ESP32-C3 + dual ADS1115 + 6 flex divider currents.
    static PowerBudgetEstimate estimateRuntime(
        PowerMode mode,
        uint16_t lipo_capacity_mah,
        uint16_t sample_rate_hz,
        uint32_t active_window_us = 3500U
    );

private:
    PowerMode mode_ = PowerMode::OptionAUsbC;
    uint16_t lipo_capacity_mah_ = 650U;
    int vbat_adc_pin_ = -1;
};

}  // namespace dexmimic::glove
