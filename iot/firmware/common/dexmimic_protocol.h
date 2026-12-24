#pragma once

/**
 * DexMimic Shared Embedded Protocol & Hardware Constants
 *
 * Parity targets:
 *   - backend/app/core/electrical.py
 *   - backend/scripts/seed_db.py
 *   - backend/app/services/ml/baseline.py
 *   - backend/app/services/ml/trainer.py (`dexmimic.weights.v1`)
 *   - Vision & Scope v1.1 (BR-A-01, BR-A-02, BR-C-01, BR-COMP-01, SC-4)
 */

#include <cstddef>
#include <cstdint>

namespace dexmimic {

// ---------------------------------------------------------------------------
// Firmware / Schema Identifiers
// ---------------------------------------------------------------------------
inline constexpr const char* kFirmwareVersion = "1.2.0";
inline constexpr const char* kWeightsSchemaVersion = "dexmimic.weights.v1";
inline constexpr const char* kGloveDeviceCode = "GLOVE-XIAO-01";
inline constexpr const char* kHandDeviceCode = "HAND-S3-01";

// ---------------------------------------------------------------------------
// Channel & Electrical Constants (exact parity with backend/app/core/electrical.py)
// ---------------------------------------------------------------------------
inline constexpr std::size_t kDofCount = 6U;
inline constexpr std::size_t kTemporalFeatureCount = kDofCount * 2U;  // [u(t), u(t)-u(t-1)]
inline constexpr std::size_t kPoly2BasisCount =
    1U + kTemporalFeatureCount + kTemporalFeatureCount +
    (kTemporalFeatureCount * (kTemporalFeatureCount - 1U)) / 2U;  // 91

inline constexpr float VDD_V = 3.300f;
inline constexpr float R_PULLUP_OHM = 22000.0f;
inline constexpr float ADS1115_FS_V = 4.096f;       // GAIN_ONE (+/-4.096 V)
inline constexpr float ADS1115_POS_FS = 32768.0f;   // 1 LSB = 0.125 mV
inline constexpr float OPEN_FAULT_V = 3.150f;
inline constexpr float SHORT_FAULT_V = 0.200f;
inline constexpr uint16_t ADC_SAMPLE_RATE_SPS = 860U;

// Dual ADS1115 I2C addresses (3 channels used per chip: A0..A2; A3 GND ref)
inline constexpr uint8_t I2C_ADDR_ADS1115_1 = 0x48U;  // ADDR -> GND (thumb_opp, thumb_curl, index)
inline constexpr uint8_t I2C_ADDR_ADS1115_2 = 0x49U;  // ADDR -> VDD (middle, ring, pinky)

// Default sampling & smoothing
inline constexpr uint16_t DEFAULT_SAMPLE_RATE_HZ = 50U;
inline constexpr uint32_t DEFAULT_LOOP_PERIOD_US = 20000U;  // 50 Hz = 20 ms
inline constexpr float DEFAULT_EMA_ALPHA = 0.220f;

// ---------------------------------------------------------------------------
// Safety & Real-Time Control Limits (BR-C-01, BR-A-01, BR-A-02)
// ---------------------------------------------------------------------------
inline constexpr float MIN_ANGLE_DEG = 0.0f;
inline constexpr float MAX_ANGLE_DEG = 80.0f;
inline constexpr float MAX_SPEED_DEG_S = 120.0f;
inline constexpr float CONTACT_CURRENT_MA = 500.0f;
inline constexpr float MAX_CURRENT_MA = 800.0f;
inline constexpr uint32_t LINK_TIMEOUT_MS = 150U;
inline constexpr float LATENCY_BUDGET_MS = 20.0f;
inline constexpr float MODEL_RAW_MAX_ANGLE_DEG = 180.0f;  // Pre-safety clip matching trainer.py

// ---------------------------------------------------------------------------
// Default Calibration Bounds (seed_db.py cold-sensor reference)
// ---------------------------------------------------------------------------
inline constexpr uint16_t DEFAULT_FLAT_ADC[kDofCount] = {
    14162U, 14184U, 14206U, 14228U, 14250U, 14272U
};
inline constexpr uint16_t DEFAULT_BENT_ADC[kDofCount] = {
    20525U, 20570U, 20615U, 20660U, 20705U, 20750U
};

// ---------------------------------------------------------------------------
// Glove -> Hand Power Modes
// ---------------------------------------------------------------------------
enum class PowerMode : uint8_t {
    OptionAUsbC = 0,  // Continuous USB-C 5V rail, radio always-on
    OptionBLiPo = 1,  // 1S LiPo (500-800 mAh) light-sleep & TX duty cycling (SC-4: 10-15 h)
};

// ---------------------------------------------------------------------------
// Glove Fault Bitmask Semantics (GlovePacketV1::fault_mask)
//   Bits 0..5: per-channel fault (1 = channel has open-circuit or short fault)
//   Bit 6:     at least one active channel is open-circuit (V >= 3.150 V)
//   Bit 7:     at least one active channel is short-fault (V <= 0.200 V)
// ---------------------------------------------------------------------------
inline constexpr uint8_t FAULT_MASK_OPEN_ANY = 0x40U;
inline constexpr uint8_t FAULT_MASK_SHORT_ANY = 0x80U;
inline constexpr uint8_t BATTERY_USB_EXTERNAL = 255U;

// ---------------------------------------------------------------------------
// Packed Binary ESP-NOW Frame (Little-Endian, 24 bytes total)
// ---------------------------------------------------------------------------
inline constexpr uint16_t kGlovePacketMagic = 0x4D44U;  // ASCII "DM" in LE bytes {0x44, 0x4D}
inline constexpr uint8_t kEspNowChannel = 1U;

struct __attribute__((packed)) GlovePacketV1 {
    uint16_t magic;                  // [0..1]   kGlovePacketMagic (0x4D44)
    uint16_t seq;                    // [2..3]   Rolling sequence number
    uint32_t timestamp_us;           // [4..7]   Sampling instant from micros()
    uint16_t adc_raw[kDofCount];     // [8..19]  Raw 16-bit ADS1115 readings (ch 1..6)
    uint8_t fault_mask;              // [20]     Per-channel + open/short fault flags
    uint8_t battery_pct;             // [21]     0..100 % (255 = USB-C external power)
    uint16_t crc16;                  // [22..23] CRC-16/CCITT-FALSE over bytes [0..21]
};

static_assert(sizeof(GlovePacketV1) == 24U, "GlovePacketV1 must be exactly 24 bytes");
static_assert(offsetof(GlovePacketV1, magic) == 0U, "magic offset mismatch");
static_assert(offsetof(GlovePacketV1, seq) == 2U, "seq offset mismatch");
static_assert(offsetof(GlovePacketV1, timestamp_us) == 4U, "timestamp_us offset mismatch");
static_assert(offsetof(GlovePacketV1, adc_raw) == 8U, "adc_raw offset mismatch");
static_assert(offsetof(GlovePacketV1, fault_mask) == 20U, "fault_mask offset mismatch");
static_assert(offsetof(GlovePacketV1, battery_pct) == 21U, "battery_pct offset mismatch");
static_assert(offsetof(GlovePacketV1, crc16) == 22U, "crc16 offset mismatch");

// ---------------------------------------------------------------------------
// CRC-16/CCITT-FALSE (poly=0x1021, init=0xFFFF, refin=false, refout=false, xorout=0x0000)
// ---------------------------------------------------------------------------
inline uint16_t crc16Ccitt(const uint8_t* data, std::size_t length) {
    uint16_t crc = 0xFFFFU;
    if (data == nullptr) {
        return crc;
    }
    for (std::size_t i = 0; i < length; ++i) {
        crc ^= static_cast<uint16_t>(data[i]) << 8U;
        for (uint8_t bit = 0; bit < 8U; ++bit) {
            if ((crc & 0x8000U) != 0U) {
                crc = static_cast<uint16_t>((crc << 1U) ^ 0x1021U);
            } else {
                crc = static_cast<uint16_t>(crc << 1U);
            }
        }
    }
    return crc;
}

inline uint16_t computeGlovePacketCrc(const GlovePacketV1& pkt) {
    return crc16Ccitt(reinterpret_cast<const uint8_t*>(&pkt), offsetof(GlovePacketV1, crc16));
}

inline void finalizeGlovePacket(GlovePacketV1& pkt) {
    pkt.magic = kGlovePacketMagic;
    pkt.crc16 = computeGlovePacketCrc(pkt);
}

inline bool verifyGlovePacket(const GlovePacketV1& pkt) {
    if (pkt.magic != kGlovePacketMagic) {
        return false;
    }
    return computeGlovePacketCrc(pkt) == pkt.crc16;
}

// ---------------------------------------------------------------------------
// Electrical Conversion Helpers (exact parity with backend/app/core/electrical.py)
// ---------------------------------------------------------------------------
inline float adcRawToVolts(int16_t adc_raw, float gain_fs_volts = ADS1115_FS_V) {
    return static_cast<float>(adc_raw) * (gain_fs_volts / ADS1115_POS_FS);
}

enum class SensorFaultStatus : uint8_t {
    Ok = 0,
    OpenCircuit = 1,
    ShortFault = 2,
};

inline SensorFaultStatus voltsToFlexResistanceOhms(
    float volts,
    float& out_ohms,
    float vdd_volts = VDD_V,
    float pullup_ohms = R_PULLUP_OHM,
    float open_fault_volts = OPEN_FAULT_V,
    float short_fault_volts = SHORT_FAULT_V
) {
    if (volts >= open_fault_volts || volts >= vdd_volts) {
        out_ohms = -1.0f;
        return SensorFaultStatus::OpenCircuit;
    }
    if (volts <= short_fault_volts) {
        out_ohms = 0.0f;
        return SensorFaultStatus::ShortFault;
    }
    out_ohms = pullup_ohms * (volts / (vdd_volts - volts));
    return SensorFaultStatus::Ok;
}

inline float clampFloat(float value, float min_val, float max_val) {
    if (value < min_val) {
        return min_val;
    }
    if (value > max_val) {
        return max_val;
    }
    return value;
}

// ---------------------------------------------------------------------------
// BLE GATT Service & Characteristic UUIDs (Android / PC Companion Contract)
// ---------------------------------------------------------------------------
inline constexpr const char* kBleDeviceName = "DexMimic-Glove-C3";
inline constexpr const char* kBleServiceUuid =
    "d3a10001-5b4f-4d1c-9e2a-8f0b1c2d3e00";
// 6-DoF telemetry notify: binary GlovePacketV1 (24 bytes) at configured rate
inline constexpr const char* kBleCharTelemetryNotifyUuid =
    "d3a10002-5b4f-4d1c-9e2a-8f0b1c2d3e00";
// Calibration profile read/write (JSON: {"flat":[6], "bent":[6], "alpha":float})
inline constexpr const char* kBleCharCalibrationUuid =
    "d3a10003-5b4f-4d1c-9e2a-8f0b1c2d3e00";
// Runtime configuration JSON read/write (rate Hz, EMA alpha, power mode, peer MAC)
inline constexpr const char* kBleCharConfigJsonUuid =
    "d3a10004-5b4f-4d1c-9e2a-8f0b1c2d3e00";
// Device maintenance command write (JSON: {"cmd":"reboot"|"factory_reset"})
// Strictly rejects any servo/motor movement command per BR-C-01.
inline constexpr const char* kBleCharCommandUuid =
    "d3a10005-5b4f-4d1c-9e2a-8f0b1c2d3e00";

}  // namespace dexmimic
