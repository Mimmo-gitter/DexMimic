#pragma once

#include <Arduino.h>
#include <array>
#include <cstddef>
#include <cstdint>

#include "dexmimic_protocol.h"

namespace dexmimic::hand {

struct ServoTelemetry {
    float position_deg = 0.0f;
    float load_pct = 0.0f;
    float current_ma = 0.0f;
    float voltage_v = 0.0f;
    uint8_t temp_c = 0U;
    bool valid = false;
};

/**
 * Feetech STS3215 half-duplex TTL UART bus driver (1 Mbps, 8N1).
 *
 * Frame format: [0xFF, 0xFF, ID, LEN, INST, PARAM..., CHECKSUM]
 * Checksum:     ~(ID + LEN + INST + sum(PARAM)) & 0xFF
 */
class FeetechServoBus {
public:
    // Waveshare ESP32-S3 UART1 pins to FE-URT-1 / half-duplex TTL transceiver
    static constexpr int kDefaultTxPin = 17;
    static constexpr int kDefaultRxPin = 18;
    static constexpr int kDefaultDirPin = -1;  // Set >=0 if external TX/RX direction gate is used
    static constexpr uint32_t kBaudRate = 1000000U;

    // STS3215 Control Table Registers
    static constexpr uint8_t kInstRead = 0x02U;
    static constexpr uint8_t kInstWrite = 0x03U;
    static constexpr uint8_t kRegTorqueEnable = 0x28U;
    static constexpr uint8_t kRegGoalPositionL = 0x2AU;
    static constexpr uint8_t kRegPresentPositionL = 0x38U;
    static constexpr uint8_t kTelemetryReadLen = 15U;  // 0x38..0x46 inclusive
    static constexpr float kTicksPerDegree = 4096.0f / 360.0f;
    static constexpr float kCurrentMaPerLsb = 6.5f;

    explicit FeetechServoBus(HardwareSerial& serial);

    void begin(
        int tx_pin = kDefaultTxPin,
        int rx_pin = kDefaultRxPin,
        int dir_pin = kDefaultDirPin,
        uint32_t baud = kBaudRate
    );

    bool setTorqueEnable(uint8_t servo_id, bool enabled);
    bool writeGoalAngle(uint8_t servo_id, float angle_deg, uint16_t speed_steps_s = 1365U);
    ServoTelemetry readTelemetry(uint8_t servo_id, uint32_t timeout_us = 2500U);

    // Pure protocol helpers (unit-testable without hardware UART)
    static uint8_t computeChecksum(const uint8_t* frame_from_id, std::size_t length);
    static uint16_t angleDegToTicks(float angle_deg);
    static float ticksToAngleDeg(uint16_t ticks);
    static std::size_t buildTorqueEnableFrame(uint8_t servo_id, bool enabled, uint8_t* out_buf);
    static std::size_t buildWriteGoalFrame(
        uint8_t servo_id,
        uint16_t goal_ticks,
        uint16_t goal_time_ms,
        uint16_t speed_steps_s,
        uint8_t* out_buf
    );
    static std::size_t buildReadTelemetryFrame(uint8_t servo_id, uint8_t* out_buf);
    static bool parseTelemetryResponse(
        const uint8_t* rx_buf,
        std::size_t rx_len,
        uint8_t expected_id,
        ServoTelemetry& out_telemetry
    );

private:
    void setTxMode(bool tx_enable) const;
    void transmitFrame(const uint8_t* buf, std::size_t len);

    HardwareSerial& serial_;
    int dir_pin_ = kDefaultDirPin;
};

}  // namespace dexmimic::hand
