/**
 * DexMimic 6-DoF Sensor Glove Firmware — Standalone Arduino IDE Sketch
 * Target Board: Seeed Studio XIAO ESP32C3
 *
 * Arduino IDE Settings:
 *   - Board:            XIAO_ESP32C3  (esp32 package by Espressif Systems)
 *   - USB CDC On Boot:  Enabled       (required for Serial Monitor over USB-C)
 *   - Serial Baud Rate: 115200
 *   - Libraries needed: Adafruit ADS1X15 (by Adafruit) — no ArduinoJson required!
 *
 * Hardware Wiring:
 *   - I2C Bus: SDA = GPIO6 (D4), SCL = GPIO7 (D5) @ 400 kHz
 *   - ADC1 (0x48, ADDR -> GND): A0 = ThumbOpp, A1 = Index, A2 = ThumbCurl  (A3 spare)
 *   - ADC2 (0x49, ADDR -> 3V3): A0 = Middle,   A1 = Ring,  A2 = Pinky      (A3 spare)
 *   - Low-side divider: 22.0 kOhm 1% pull-up to 3.3V, 100 nF X7R cap to GND
 *   - PGA Gain: GAIN_ONE (+/-4.096 V, 1 LSB = 0.125 mV), Rate: 860 SPS
 *
 * Channel Mapping (Thumb Curl <-> Index swap fixed to match assembled glove):
 *   - DoF 1 (idx 0): ThumbOpp  -> ADC1 (0x48) A0
 *   - DoF 2 (idx 1): ThumbCurl -> ADC1 (0x48) A2  [swapped from A1]
 *   - DoF 3 (idx 2): Index     -> ADC1 (0x48) A1  [swapped from A2]
 *   - DoF 4 (idx 3): Middle    -> ADC2 (0x49) A0
 *   - DoF 5 (idx 4): Ring      -> ADC2 (0x49) A1
 *   - DoF 6 (idx 5): Pinky     -> ADC2 (0x49) A2
 *
 * NOTE: Always snap on the external U.FL FPC antenna before powering BLE!
 *
 * Protocol Parity (exact match with iot/firmware/common/dexmimic_protocol.h):
 *   - BLE Device Name:     DexMimic-Glove-C3
 *   - Service UUID:        d3a10001-5b4f-4d1c-9e2a-8f0b1c2d3e00
 *   - Telemetry Notify:    d3a10002-5b4f-4d1c-9e2a-8f0b1c2d3e00 (24B LE GlovePacketV1)
 *   - Calibration R/W:     d3a10003-5b4f-4d1c-9e2a-8f0b1c2d3e00 (JSON)
 *   - Config R/W:          d3a10004-5b4f-4d1c-9e2a-8f0b1c2d3e00 (JSON)
 *   - Command Write:       d3a10005-5b4f-4d1c-9e2a-8f0b1c2d3e00 (reboot/factory_reset; BR-C-01)
 */

#include <Arduino.h>
#include <Wire.h>
#include <Preferences.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>
#include <Adafruit_ADS1X15.h>

#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>

// ---------------------------------------------------------------------------
// Hardware, Electrical & Protocol Constants
// ---------------------------------------------------------------------------
static constexpr const char* kFirmwareVersion = "1.2.0";
static constexpr const char* kGloveDeviceCode = "GLOVE-XIAO-01";
static constexpr const char* kBleDeviceName   = "DexMimic-Glove-C3";

static constexpr const char* kBleServiceUuid             = "d3a10001-5b4f-4d1c-9e2a-8f0b1c2d3e00";
static constexpr const char* kBleCharTelemetryNotifyUuid = "d3a10002-5b4f-4d1c-9e2a-8f0b1c2d3e00";
static constexpr const char* kBleCharCalibrationUuid     = "d3a10003-5b4f-4d1c-9e2a-8f0b1c2d3e00";
static constexpr const char* kBleCharConfigJsonUuid      = "d3a10004-5b4f-4d1c-9e2a-8f0b1c2d3e00";
static constexpr const char* kBleCharCommandUuid         = "d3a10005-5b4f-4d1c-9e2a-8f0b1c2d3e00";

static constexpr int      PIN_I2C_SDA       = 6;       // XIAO D4 (GPIO6)
static constexpr int      PIN_I2C_SCL       = 7;       // XIAO D5 (GPIO7)
static constexpr uint32_t I2C_CLOCK_HZ      = 400000U; // 400 kHz Fast-Mode I2C
static constexpr uint8_t  I2C_ADDR_ADS1     = 0x48U;   // ADDR -> GND
static constexpr uint8_t  I2C_ADDR_ADS2     = 0x49U;   // ADDR -> 3.3V

static constexpr std::size_t kDofCount      = 6U;
static constexpr float    VDD_V             = 3.300f;
static constexpr float    R_PULLUP_OHM      = 22000.0f;
static constexpr float    ADS1115_FS_V      = 4.096f;   // GAIN_ONE (+/-4.096 V)
static constexpr float    ADS1115_POS_FS    = 32768.0f; // 1 LSB = 0.125 mV
static constexpr float    OPEN_FAULT_V      = 3.150f;
static constexpr float    SHORT_FAULT_V     = 0.200f;

static constexpr uint16_t kDefaultSampleRateHz = 50U;
static constexpr float    kDefaultEmaAlpha     = 0.220f;
static constexpr uint16_t kDefaultFlatAdc[kDofCount] = {
    14162U, 14184U, 14206U, 14228U, 14250U, 14272U
};
static constexpr uint16_t kDefaultBentAdc[kDofCount] = {
    20525U, 20570U, 20615U, 20660U, 20705U, 20750U
};

static constexpr uint8_t  FAULT_MASK_OPEN_ANY  = 0x40U;
static constexpr uint8_t  FAULT_MASK_SHORT_ANY = 0x80U;
static constexpr uint8_t  BATTERY_USB_EXTERNAL = 255U;
static constexpr uint16_t kGlovePacketMagic    = 0x4D44U; // "DM" LE

static constexpr const char* kNvsNamespace = "dexmimic_glv";

// ---------------------------------------------------------------------------
// Packed Binary Wire Frame (24 bytes Little-Endian — exact parity w/ edge)
// ---------------------------------------------------------------------------
struct __attribute__((packed)) GlovePacketV1 {
    uint16_t magic;              // [0..1]   0x4D44
    uint16_t seq;                // [2..3]   Rolling sequence number
    uint32_t timestamp_us;       // [4..7]   micros()
    uint16_t adc_raw[kDofCount]; // [8..19]  DoF 1..6 raw counts (0..32767)
    uint8_t  fault_mask;         // [20]     bits 0..5 ch fault, 0x40 open, 0x80 short
    uint8_t  battery_pct;        // [21]     0..100 (255 = USB-C external)
    uint16_t crc16;              // [22..23] CRC-16/CCITT-FALSE over bytes [0..21]
    void finalize() {
        magic = kGlovePacketMagic;
        crc16 = 0U;
        uint16_t c = 0xFFFFU;
        const uint8_t* bytes = reinterpret_cast<const uint8_t*>(this);
        for (std::size_t i = 0; i < 22U; ++i) {
            c ^= static_cast<uint16_t>(bytes[i]) << 8U;
            for (uint8_t bit = 0; bit < 8U; ++bit) {
                if ((c & 0x8000U) != 0U) {
                    c = static_cast<uint16_t>((c << 1U) ^ 0x1021U);
                } else {
                    c = static_cast<uint16_t>(c << 1U);
                }
            }
        }
        crc16 = c;
    }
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
// Electrical & Helper Functions
// ---------------------------------------------------------------------------
static float clampFloat(float v, float lo, float hi) {
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

static float adcRawToVolts(uint16_t adc_raw) {
    return static_cast<float>(adc_raw) * (ADS1115_FS_V / ADS1115_POS_FS);
}

static constexpr uint8_t FAULT_OK    = 0U;
static constexpr uint8_t FAULT_OPEN  = 1U;
static constexpr uint8_t FAULT_SHORT = 2U;

static uint8_t voltsToFlexOhms(float volts, float& out_ohms) {
    if (volts >= OPEN_FAULT_V || volts >= VDD_V) {
        out_ohms = -1.0f;
        return FAULT_OPEN;
    }
    if (volts <= SHORT_FAULT_V) {
        out_ohms = 0.0f;
        return FAULT_SHORT;
    }
    out_ohms = R_PULLUP_OHM * (volts / (VDD_V - volts));
    return FAULT_OK;
}

// ---------------------------------------------------------------------------
// Persistent Configuration (NVS via Preferences)
// ---------------------------------------------------------------------------
struct GloveSettings {
    uint16_t sample_rate_hz = kDefaultSampleRateHz;
    float    ema_alpha      = kDefaultEmaAlpha;
    bool     lipo_mode      = false; // false = option_a_usbc, true = option_b_lipo
    uint16_t flat_adc[kDofCount];
    uint16_t bent_adc[kDofCount];

    GloveSettings() { resetDefaults(); }

    void resetDefaults() {
        sample_rate_hz = kDefaultSampleRateHz;
        ema_alpha      = kDefaultEmaAlpha;
        lipo_mode      = false;
        for (std::size_t i = 0; i < kDofCount; ++i) {
            flat_adc[i] = kDefaultFlatAdc[i];
            bent_adc[i] = kDefaultBentAdc[i];
        }
    }
};

static GloveSettings g_cfg;
static Preferences   g_prefs;

static void loadSettingsFromNvs() {
    if (!g_prefs.begin(kNvsNamespace, true)) {
        Serial.println("[NVS][WARN] Could not open NVS read-only; using defaults.");
        return;
    }
    g_cfg.sample_rate_hz = g_prefs.getUShort("rate_hz", kDefaultSampleRateHz);
    if (g_cfg.sample_rate_hz < 10U || g_cfg.sample_rate_hz > 200U) {
        g_cfg.sample_rate_hz = kDefaultSampleRateHz;
    }
    g_cfg.ema_alpha = clampFloat(g_prefs.getFloat("alpha", kDefaultEmaAlpha), 0.05f, 1.0f);
    g_cfg.lipo_mode = g_prefs.getBool("lipo", false);

    if (g_prefs.getBytesLength("flat") == sizeof(g_cfg.flat_adc)) {
        g_prefs.getBytes("flat", g_cfg.flat_adc, sizeof(g_cfg.flat_adc));
    }
    if (g_prefs.getBytesLength("bent") == sizeof(g_cfg.bent_adc)) {
        g_prefs.getBytes("bent", g_cfg.bent_adc, sizeof(g_cfg.bent_adc));
    }
    g_prefs.end();
}

static void saveSettingsToNvs() {
    if (!g_prefs.begin(kNvsNamespace, false)) {
        Serial.println("[NVS][ERR] Could not open NVS read-write.");
        return;
    }
    g_prefs.putUShort("rate_hz", g_cfg.sample_rate_hz);
    g_prefs.putFloat("alpha", g_cfg.ema_alpha);
    g_prefs.putBool("lipo", g_cfg.lipo_mode);
    g_prefs.putBytes("flat", g_cfg.flat_adc, sizeof(g_cfg.flat_adc));
    g_prefs.putBytes("bent", g_cfg.bent_adc, sizeof(g_cfg.bent_adc));
    g_prefs.end();
}

static void factoryResetNvs() {
    g_cfg.resetDefaults();
    if (g_prefs.begin(kNvsNamespace, false)) {
        g_prefs.clear();
        g_prefs.end();
    }
    saveSettingsToNvs();
}

// ---------------------------------------------------------------------------
// Minimal Dependency-Free JSON Serializers / Parsers
// ---------------------------------------------------------------------------
static String calibrationToJson() {
    String s = "{\"flat\":[";
    for (std::size_t i = 0; i < kDofCount; ++i) {
        if (i > 0) s += ",";
        s += String(g_cfg.flat_adc[i]);
    }
    s += "],\"bent\":[";
    for (std::size_t i = 0; i < kDofCount; ++i) {
        if (i > 0) s += ",";
        s += String(g_cfg.bent_adc[i]);
    }
    s += "],\"alpha\":";
    s += String(g_cfg.ema_alpha, 3);
    s += "}";
    return s;
}

static String configToJson() {
    String s = "{\"device_code\":\"";
    s += kGloveDeviceCode;
    s += "\",\"fw\":\"";
    s += kFirmwareVersion;
    s += "\",\"sample_rate_hz\":";
    s += String(g_cfg.sample_rate_hz);
    s += ",\"ema_alpha\":";
    s += String(g_cfg.ema_alpha, 3);
    s += ",\"power_mode\":\"";
    s += g_cfg.lipo_mode ? "option_b_lipo" : "option_a_usbc";
    s += "\"}";
    return s;
}

static bool parseJsonFloatKey(const String& json, const char* key, float& out_val) {
    String pattern = String("\"") + key + "\"";
    int idx = json.indexOf(pattern);
    if (idx < 0) return false;
    int colon = json.indexOf(':', idx + pattern.length());
    if (colon < 0) return false;
    const char* start = json.c_str() + colon + 1;
    while (*start == ' ' || *start == '\t' || *start == '\n' || *start == '\r') ++start;
    char* endptr = nullptr;
    float parsed = strtof(start, &endptr);
    if (endptr == start) return false;
    out_val = parsed;
    return true;
}

static bool parseJsonUint16ArrayKey(const String& json, const char* key, uint16_t* out_arr) {
    String pattern = String("\"") + key + "\"";
    int idx = json.indexOf(pattern);
    if (idx < 0) return false;
    int colon = json.indexOf(':', idx + pattern.length());
    if (colon < 0) return false;
    int lb = json.indexOf('[', colon + 1);
    int rb = (lb >= 0) ? json.indexOf(']', lb + 1) : -1;
    if (lb < 0 || rb < 0) return false;

    const char* p = json.c_str() + lb + 1;
    const char* limit = json.c_str() + rb;
    uint16_t tmp[kDofCount]{};
    for (std::size_t i = 0; i < kDofCount; ++i) {
        while (p < limit && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r' || *p == ',')) {
            ++p;
        }
        if (p >= limit) return false;
        char* endptr = nullptr;
        long val = strtol(p, &endptr, 10);
        if (endptr == p || val < 0 || val > 32767) return false;
        tmp[i] = static_cast<uint16_t>(val);
        p = endptr;
    }
    for (std::size_t i = 0; i < kDofCount; ++i) {
        out_arr[i] = tmp[i];
    }
    return true;
}

// ---------------------------------------------------------------------------
// Hardware Channels (Thumb Curl <-> Index Swap Fixed!)
// ---------------------------------------------------------------------------
Adafruit_ADS1115 g_adc1; // 0x48
Adafruit_ADS1115 g_adc2; // 0x49
bool g_adc1_ok = false;
bool g_adc2_ok = false;

struct SensorChannel {
    const char*       label;
    Adafruit_ADS1115* adc;
    bool*             healthy;
    uint8_t           addr;
    uint8_t           pin;
};

static SensorChannel kChannels[kDofCount] = {
    { "ThumbOpp ", &g_adc1, &g_adc1_ok, I2C_ADDR_ADS1, 0U }, // DoF 1: ADC1 A0
    { "ThumbCurl", &g_adc1, &g_adc1_ok, I2C_ADDR_ADS1, 2U }, // DoF 2: ADC1 A2 (swapped from A1)
    { "Index    ", &g_adc1, &g_adc1_ok, I2C_ADDR_ADS1, 1U }, // DoF 3: ADC1 A1 (swapped from A2)
    { "Middle   ", &g_adc2, &g_adc2_ok, I2C_ADDR_ADS2, 0U }, // DoF 4: ADC2 A0
    { "Ring     ", &g_adc2, &g_adc2_ok, I2C_ADDR_ADS2, 1U }, // DoF 5: ADC2 A1
    { "Pinky    ", &g_adc2, &g_adc2_ok, I2C_ADDR_ADS2, 2U }, // DoF 6: ADC2 A2
};

// EMA state (maintained in normalized [0, 1] space)
static bool  g_ema_init = false;
static float g_ema_norm[kDofCount]{};

static void resetEma() {
    g_ema_init = false;
    for (std::size_t i = 0; i < kDofCount; ++i) g_ema_norm[i] = 0.0f;
}

// ---------------------------------------------------------------------------
// BLE GATT State & Callbacks
// ---------------------------------------------------------------------------
static BLEServer*         g_ble_server    = nullptr;
static BLECharacteristic* g_char_telem    = nullptr;
static BLECharacteristic* g_char_cal      = nullptr;
static BLECharacteristic* g_char_cfg      = nullptr;
static BLECharacteristic* g_char_cmd      = nullptr;

static volatile bool g_ble_connected     = false;
static volatile bool g_pending_reboot    = false;
static volatile bool g_pending_reset     = false;
static volatile bool g_pending_ema_reset = false;

class GloveServerCallbacks : public BLEServerCallbacks {
    void onConnect(BLEServer* /*server*/) override {
        g_ble_connected = true;
        Serial.println("[BLE] Client connected.");
    }
    void onDisconnect(BLEServer* server) override {
        g_ble_connected = false;
        Serial.println("[BLE] Client disconnected — restarting advertising.");
        server->startAdvertising();
    }
};

class CalibrationCallbacks : public BLECharacteristicCallbacks {
    void onRead(BLECharacteristic* ch) override {
        String out = calibrationToJson();
        ch->setValue(out.c_str());
    }
    void onWrite(BLECharacteristic* ch) override {
        auto rawVal = ch->getValue();
        String raw(rawVal.c_str());
        bool changed = false;

        uint16_t tmp_flat[kDofCount]{};
        uint16_t tmp_bent[kDofCount]{};
        if (parseJsonUint16ArrayKey(raw, "flat", tmp_flat)) {
            for (std::size_t i = 0; i < kDofCount; ++i) g_cfg.flat_adc[i] = tmp_flat[i];
            changed = true;
        }
        if (parseJsonUint16ArrayKey(raw, "bent", tmp_bent)) {
            for (std::size_t i = 0; i < kDofCount; ++i) g_cfg.bent_adc[i] = tmp_bent[i];
            changed = true;
        }
        float alpha = 0.0f;
        if (parseJsonFloatKey(raw, "alpha", alpha)) {
            g_cfg.ema_alpha = clampFloat(alpha, 0.05f, 1.0f);
            changed = true;
        }

        if (changed) {
            saveSettingsToNvs();
            g_pending_ema_reset = true;
            String out = calibrationToJson();
            ch->setValue(out.c_str());
            Serial.printf("[BLE][CAL] Updated: %s\n", out.c_str());
        } else {
            Serial.println("[BLE][CAL] Ignored invalid calibration payload.");
        }
    }
};

class ConfigCallbacks : public BLECharacteristicCallbacks {
    void onRead(BLECharacteristic* ch) override {
        String out = configToJson();
        ch->setValue(out.c_str());
    }
    void onWrite(BLECharacteristic* ch) override {
        auto rawVal = ch->getValue();
        String raw(rawVal.c_str());
        bool changed = false;

        float rate = 0.0f;
        if (parseJsonFloatKey(raw, "sample_rate_hz", rate)) {
            if (rate >= 10.0f && rate <= 200.0f) {
                g_cfg.sample_rate_hz = static_cast<uint16_t>(rate);
                changed = true;
            }
        }
        float alpha = 0.0f;
        if (parseJsonFloatKey(raw, "ema_alpha", alpha)) {
            g_cfg.ema_alpha = clampFloat(alpha, 0.05f, 1.0f);
            changed = true;
        }
        if (raw.indexOf("\"option_b_lipo\"") >= 0) {
            g_cfg.lipo_mode = true;
            changed = true;
        } else if (raw.indexOf("\"option_a_usbc\"") >= 0) {
            g_cfg.lipo_mode = false;
            changed = true;
        }

        if (changed) {
            saveSettingsToNvs();
            g_pending_ema_reset = true;
            String out = configToJson();
            ch->setValue(out.c_str());
            Serial.printf("[BLE][CFG] Updated: %s\n", out.c_str());
        } else {
            Serial.println("[BLE][CFG] Ignored invalid config payload.");
        }
    }
};

class CommandCallbacks : public BLECharacteristicCallbacks {
    void onWrite(BLECharacteristic* ch) override {
        auto rawVal = ch->getValue();
        String raw(rawVal.c_str());
        raw.trim();
        raw.toLowerCase();

        // BR-C-01: strictly reject any remote servo/motor actuation commands
        if (raw.indexOf("move_servo") >= 0 || raw.indexOf("set_angle") >= 0 ||
            raw.indexOf("servo") >= 0 || raw.indexOf("angle") >= 0) {
            Serial.printf("[BLE][CMD] BR-C-01 REJECTED remote control command: %s\n", raw.c_str());
            return;
        }

        if (raw == "factory_reset" || raw.indexOf("\"factory_reset\"") >= 0) {
            g_pending_reset = true;
        } else if (raw == "reboot" || raw.indexOf("\"reboot\"") >= 0) {
            g_pending_reboot = true;
        } else {
            Serial.printf("[BLE][CMD] BR-C-01 REJECTED unknown command: %s\n", raw.c_str());
        }
    }
};

static void setupBle() {
    BLEDevice::init(kBleDeviceName);
    BLEDevice::setMTU(128); // Fit 24-byte GlovePacketV1 + JSON payloads cleanly

    g_ble_server = BLEDevice::createServer();
    g_ble_server->setCallbacks(new GloveServerCallbacks());

    BLEService* service = g_ble_server->createService(kBleServiceUuid);

    g_char_telem = service->createCharacteristic(
        kBleCharTelemetryNotifyUuid,
        BLECharacteristic::PROPERTY_NOTIFY | BLECharacteristic::PROPERTY_READ
    );
    g_char_telem->addDescriptor(new BLE2902());

    g_char_cal = service->createCharacteristic(
        kBleCharCalibrationUuid,
        BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_WRITE
    );
    g_char_cal->setCallbacks(new CalibrationCallbacks());
    String calJson = calibrationToJson();
    g_char_cal->setValue(calJson.c_str());

    g_char_cfg = service->createCharacteristic(
        kBleCharConfigJsonUuid,
        BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_WRITE
    );
    g_char_cfg->setCallbacks(new ConfigCallbacks());
    String cfgJson = configToJson();
    g_char_cfg->setValue(cfgJson.c_str());

    g_char_cmd = service->createCharacteristic(
        kBleCharCommandUuid,
        BLECharacteristic::PROPERTY_WRITE
    );
    g_char_cmd->setCallbacks(new CommandCallbacks());

    service->start();

    BLEAdvertising* adv = BLEDevice::getAdvertising();
    adv->addServiceUUID(kBleServiceUuid);
    adv->setScanResponse(true);
    adv->setMinPreferred(0x06);
    BLEDevice::startAdvertising();
}

// ---------------------------------------------------------------------------
// I2C Diagnostic Scan
// ---------------------------------------------------------------------------
static void scanI2CBus() {
    Serial.println("\n--- Scanning I2C Bus (SDA=GPIO6/D4, SCL=GPIO7/D5, 400 kHz) ---");
    uint8_t found = 0U;
    for (uint8_t addr = 0x08U; addr < 0x78U; ++addr) {
        Wire.beginTransmission(addr);
        if (Wire.endTransmission() == 0) {
            Serial.printf("  [OK] Found I2C device at 0x%02X\n", addr);
            ++found;
        }
    }
    if (found == 0U) {
        Serial.println("  [ERROR] No I2C devices found! Check SDA/SCL jumpers.");
    }
}

// ---------------------------------------------------------------------------
// Runtime State
// ---------------------------------------------------------------------------
static uint16_t g_seq           = 0U;
static uint32_t g_last_tick_us  = 0U;
static uint32_t g_last_print_ms = 0U;

void setup() {
    Serial.begin(115200);
    const uint32_t t0 = millis();
    while (!Serial && (millis() - t0 < 3000U)) {
        delay(10);
    }

    Serial.printf(
        "\n============================================================\n"
        "  DexMimic 6-DoF Sensor Glove (%s)\n"
        "  Firmware v%s | Packet: %u B LE | BLE Name: %s\n"
        "============================================================\n",
        kGloveDeviceCode,
        kFirmwareVersion,
        static_cast<unsigned>(sizeof(GlovePacketV1)),
        kBleDeviceName
    );

    loadSettingsFromNvs();
    Serial.printf(
        "[NVS] rate=%u Hz | ema_alpha=%.3f | power=%s\n",
        static_cast<unsigned>(g_cfg.sample_rate_hz),
        g_cfg.ema_alpha,
        g_cfg.lipo_mode ? "option_b_lipo" : "option_a_usbc"
    );

    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
    Wire.setClock(I2C_CLOCK_HZ);
    scanI2CBus();

    g_adc1.setGain(GAIN_ONE);
    g_adc1.setDataRate(RATE_ADS1115_860SPS);
    g_adc2.setGain(GAIN_ONE);
    g_adc2.setDataRate(RATE_ADS1115_860SPS);

    g_adc1_ok = g_adc1.begin(I2C_ADDR_ADS1, &Wire);
    g_adc2_ok = g_adc2.begin(I2C_ADDR_ADS2, &Wire);

    Serial.printf(
        "[ADC] ADS1(0x48)=%s | ADS2(0x49)=%s (GAIN_ONE +/-4.096V, 860 SPS)\n",
        g_adc1_ok ? "OK" : "FAIL",
        g_adc2_ok ? "OK" : "FAIL"
    );

    Serial.println("[MAP] Active Channel -> ADS1115 Pin Mapping:");
    for (std::size_t i = 0; i < kDofCount; ++i) {
        Serial.printf(
            "  DoF %u: %s -> 0x%02X A%u\n",
            static_cast<unsigned>(i + 1U),
            kChannels[i].label,
            kChannels[i].addr,
            kChannels[i].pin
        );
    }

    setupBle();
    Serial.printf("[BLE] Advertising service %s as '%s'\n", kBleServiceUuid, kBleDeviceName);
    Serial.println("[READY] Streaming 24B GlovePacketV1 over BLE (1 Hz diagnostics below).\n");

    g_last_tick_us  = micros();
    g_last_print_ms = millis();
}

void loop() {
    // Handle deferred maintenance commands safely in main loop context
    if (g_pending_reset) {
        g_pending_reset = false;
        Serial.println("[CMD] Factory reset requested — clearing NVS and rebooting...");
        factoryResetNvs();
        delay(100);
        ESP.restart();
    }
    if (g_pending_reboot) {
        g_pending_reboot = false;
        Serial.println("[CMD] Reboot requested — restarting...");
        delay(100);
        ESP.restart();
    }
    if (g_pending_ema_reset) {
        g_pending_ema_reset = false;
        resetEma();
    }

    // Deterministic loop pacing (wraparound-safe unsigned micros math)
    const uint32_t period_us = 1000000U / (g_cfg.sample_rate_hz > 0U ? g_cfg.sample_rate_hz : kDefaultSampleRateHz);
    const uint32_t now_us    = micros();
    if (now_us - g_last_tick_us < period_us) {
        delay(1);
        return;
    }
    g_last_tick_us = now_us;

    // 1. Sample all 6 channels & compute voltage, resistance, fault mask, EMA
    GlovePacketV1 pkt{};
    pkt.seq          = g_seq++;
    pkt.timestamp_us = now_us;
    pkt.fault_mask   = 0U;
    pkt.battery_pct  = BATTERY_USB_EXTERNAL; // Option A USB-C external power

    float   volts[kDofCount]{};
    float   ohms[kDofCount]{};
    uint8_t faults[kDofCount]{};

    const float alpha           = clampFloat(g_cfg.ema_alpha, 0.05f, 1.0f);
    const float one_minus_alpha = 1.0f - alpha;

    for (std::size_t i = 0; i < kDofCount; ++i) {
        int16_t raw_signed = (*kChannels[i].healthy)
                                 ? kChannels[i].adc->readADC_SingleEnded(kChannels[i].pin)
                                 : static_cast<int16_t>(32767);
        const uint16_t raw_u16 = (raw_signed < 0) ? 0U : static_cast<uint16_t>(raw_signed);
        pkt.adc_raw[i] = raw_u16;

        volts[i]  = adcRawToVolts(raw_u16);
        faults[i] = voltsToFlexOhms(volts[i], ohms[i]);

        if (faults[i] == FAULT_OPEN) {
            pkt.fault_mask |= static_cast<uint8_t>(1U << i) | FAULT_MASK_OPEN_ANY;
        } else if (faults[i] == FAULT_SHORT) {
            pkt.fault_mask |= static_cast<uint8_t>(1U << i) | FAULT_MASK_SHORT_ANY;
        }

        const float span = static_cast<float>(g_cfg.bent_adc[i]) - static_cast<float>(g_cfg.flat_adc[i]);
        const float norm = (span > 1.0f)
                               ? clampFloat((static_cast<float>(raw_u16) - static_cast<float>(g_cfg.flat_adc[i])) / span, 0.0f, 1.0f)
                               : 0.0f;
        g_ema_norm[i] = g_ema_init ? (alpha * norm + one_minus_alpha * g_ema_norm[i]) : norm;
    }
    g_ema_init = true;

    // 2. Finalize CRC-16/CCITT-FALSE & publish over BLE GATT
    pkt.finalize();
    if (g_char_telem != nullptr) {
        g_char_telem->setValue(reinterpret_cast<uint8_t*>(&pkt), sizeof(GlovePacketV1));
        if (g_ble_connected) {
            g_char_telem->notify();
        }
    }

    // 3. 1 Hz human-readable diagnostic log on USB-CDC Serial Monitor
    const uint32_t now_ms = millis();
    if (now_ms - g_last_print_ms >= 1000U) {
        g_last_print_ms = now_ms;
        Serial.printf("BLE=%s seq=%u fault=0x%02X | ", g_ble_connected ? "CONN" : "ADV ", pkt.seq, pkt.fault_mask);
        for (std::size_t i = 0; i < kDofCount; ++i) {
            if (faults[i] == FAULT_OPEN) {
                Serial.printf("%s:OPEN(%.2fV) ", kChannels[i].label, volts[i]);
            } else if (faults[i] == FAULT_SHORT) {
                Serial.printf("%s:SHORT(%.2fV) ", kChannels[i].label, volts[i]);
            } else {
                Serial.printf("%s:%.3fV(%.1fk) ", kChannels[i].label, volts[i], ohms[i] / 1000.0f);
            }
        }
        Serial.println();
    }
}
