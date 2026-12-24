#include "servo_bus.h"

#include <cmath>

namespace dexmimic::hand {

FeetechServoBus::FeetechServoBus(HardwareSerial& serial) : serial_(serial) {}

void FeetechServoBus::begin(int tx_pin, int rx_pin, int dir_pin, uint32_t baud) {
    dir_pin_ = dir_pin;
    if (dir_pin_ >= 0) {
        pinMode(dir_pin_, OUTPUT);
        digitalWrite(dir_pin_, LOW);  // Default RX listen
    }
    serial_.begin(baud, SERIAL_8N1, rx_pin, tx_pin);
}

void FeetechServoBus::setTxMode(bool tx_enable) const {
    if (dir_pin_ >= 0) {
        digitalWrite(dir_pin_, tx_enable ? HIGH : LOW);
    }
}

uint8_t FeetechServoBus::computeChecksum(const uint8_t* frame_from_id, std::size_t length) {
    uint32_t sum = 0U;
    for (std::size_t i = 0; i < length; ++i) {
        sum += frame_from_id[i];
    }
    return static_cast<uint8_t>((~sum) & 0xFFU);
}

uint16_t FeetechServoBus::angleDegToTicks(float angle_deg) {
    const float clamped = clampFloat(angle_deg, MIN_ANGLE_DEG, MAX_ANGLE_DEG);
    const float ticks = clamped * kTicksPerDegree;
    return static_cast<uint16_t>(std::lround(ticks));
}

float FeetechServoBus::ticksToAngleDeg(uint16_t ticks) {
    return static_cast<float>(ticks & 0x0FFFU) / kTicksPerDegree;
}

std::size_t FeetechServoBus::buildTorqueEnableFrame(
    uint8_t servo_id,
    bool enabled,
    uint8_t* out_buf
) {
    // [FF, FF, ID, LEN=4, INST=WRITE, REG=0x28, VAL, CHECKSUM]
    out_buf[0] = 0xFFU;
    out_buf[1] = 0xFFU;
    out_buf[2] = servo_id;
    out_buf[3] = 4U;
    out_buf[4] = kInstWrite;
    out_buf[5] = kRegTorqueEnable;
    out_buf[6] = enabled ? 1U : 0U;
    out_buf[7] = computeChecksum(&out_buf[2], 5U);
    return 8U;
}

std::size_t FeetechServoBus::buildWriteGoalFrame(
    uint8_t servo_id,
    uint16_t goal_ticks,
    uint16_t goal_time_ms,
    uint16_t speed_steps_s,
    uint8_t* out_buf
) {
    // Writes 6 bytes starting at 0x2A: pos_L, pos_H, time_L, time_H, spd_L, spd_H
    // [FF, FF, ID, LEN=9, INST=WRITE, REG=0x2A, 6 params, CHECKSUM] -> 13 bytes total
    out_buf[0] = 0xFFU;
    out_buf[1] = 0xFFU;
    out_buf[2] = servo_id;
    out_buf[3] = 9U;
    out_buf[4] = kInstWrite;
    out_buf[5] = kRegGoalPositionL;
    out_buf[6] = static_cast<uint8_t>(goal_ticks & 0xFFU);
    out_buf[7] = static_cast<uint8_t>((goal_ticks >> 8U) & 0xFFU);
    out_buf[8] = static_cast<uint8_t>(goal_time_ms & 0xFFU);
    out_buf[9] = static_cast<uint8_t>((goal_time_ms >> 8U) & 0xFFU);
    out_buf[10] = static_cast<uint8_t>(speed_steps_s & 0xFFU);
    out_buf[11] = static_cast<uint8_t>((speed_steps_s >> 8U) & 0xFFU);
    out_buf[12] = computeChecksum(&out_buf[2], 10U);
    return 13U;
}

std::size_t FeetechServoBus::buildReadTelemetryFrame(uint8_t servo_id, uint8_t* out_buf) {
    // [FF, FF, ID, LEN=4, INST=READ, REG=0x38, COUNT=15, CHECKSUM] -> 8 bytes total
    out_buf[0] = 0xFFU;
    out_buf[1] = 0xFFU;
    out_buf[2] = servo_id;
    out_buf[3] = 4U;
    out_buf[4] = kInstRead;
    out_buf[5] = kRegPresentPositionL;
    out_buf[6] = kTelemetryReadLen;
    out_buf[7] = computeChecksum(&out_buf[2], 5U);
    return 8U;
}

bool FeetechServoBus::parseTelemetryResponse(
    const uint8_t* rx_buf,
    std::size_t rx_len,
    uint8_t expected_id,
    ServoTelemetry& out_telemetry
) {
    // Expected status packet: [FF, FF, ID, LEN=17, ERR, 15 payload bytes, CHECKSUM] = 21 bytes
    constexpr std::size_t kExpectedLen = 6U + kTelemetryReadLen;
    if (rx_buf == nullptr || rx_len < kExpectedLen) {
        return false;
    }

    // Locate header sync
    std::size_t start = 0U;
    while (start + kExpectedLen <= rx_len) {
        if (rx_buf[start] == 0xFFU && rx_buf[start + 1U] == 0xFFU) {
            break;
        }
        ++start;
    }
    if (start + kExpectedLen > rx_len) {
        return false;
    }

    const uint8_t* frame = &rx_buf[start];
    if (frame[2] != expected_id || frame[3] != (kTelemetryReadLen + 2U)) {
        return false;
    }
    const uint8_t expected_cs = computeChecksum(&frame[2], kTelemetryReadLen + 3U);
    if (frame[kExpectedLen - 1U] != expected_cs) {
        return false;
    }

    const uint8_t* p = &frame[5];  // Register 0x38 base
    const uint16_t raw_pos = static_cast<uint16_t>(p[0]) | (static_cast<uint16_t>(p[1]) << 8U);
    const uint16_t raw_load = static_cast<uint16_t>(p[4]) | (static_cast<uint16_t>(p[5]) << 8U);
    const uint16_t raw_curr = static_cast<uint16_t>(p[13]) | (static_cast<uint16_t>(p[14]) << 8U);

    out_telemetry.position_deg = ticksToAngleDeg(raw_pos);
    out_telemetry.load_pct = static_cast<float>(raw_load & 0x03FFU) * 0.1f;  // 0..100.0 %
    out_telemetry.voltage_v = static_cast<float>(p[6]) * 0.1f;
    out_telemetry.temp_c = p[7];
    out_telemetry.current_ma = static_cast<float>(raw_curr & 0x7FFFU) * kCurrentMaPerLsb;
    out_telemetry.valid = true;
    return true;
}

void FeetechServoBus::transmitFrame(const uint8_t* buf, std::size_t len) {
    while (serial_.available() > 0) {
        (void)serial_.read();
    }
    setTxMode(true);
    serial_.write(buf, len);
    serial_.flush();
    setTxMode(false);
}

bool FeetechServoBus::setTorqueEnable(uint8_t servo_id, bool enabled) {
    uint8_t tx[8];
    const std::size_t n = buildTorqueEnableFrame(servo_id, enabled, tx);
    transmitFrame(tx, n);
    return true;
}

bool FeetechServoBus::writeGoalAngle(
    uint8_t servo_id,
    float angle_deg,
    uint16_t speed_steps_s
) {
    // Defense-in-depth: clamp again inside bus driver even after SafetyLayer
    const uint16_t ticks = angleDegToTicks(angle_deg);
    uint8_t tx[13];
    const std::size_t n = buildWriteGoalFrame(servo_id, ticks, 0U, speed_steps_s, tx);
    transmitFrame(tx, n);
    return true;
}

ServoTelemetry FeetechServoBus::readTelemetry(uint8_t servo_id, uint32_t timeout_us) {
    ServoTelemetry tel{};
    uint8_t tx[8];
    const std::size_t n = buildReadTelemetryFrame(servo_id, tx);
    transmitFrame(tx, n);

    constexpr std::size_t kExpectedLen = 6U + kTelemetryReadLen;
    uint8_t rx[32];
    std::size_t rx_len = 0U;
    const uint32_t t0 = micros();
    while ((micros() - t0) < timeout_us && rx_len < sizeof(rx)) {
        if (serial_.available() > 0) {
            rx[rx_len++] = static_cast<uint8_t>(serial_.read());
            if (rx_len >= kExpectedLen) {
                if (parseTelemetryResponse(rx, rx_len, servo_id, tel)) {
                    return tel;
                }
            }
        }
    }
    return tel;
}

}  // namespace dexmimic::hand
