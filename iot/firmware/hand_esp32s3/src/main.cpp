/**
 * DexMimic Robotic Hand Controller Firmware (Waveshare ESP32-S3 16MB)
 *
 * Deterministic 50 Hz control pipeline:
 *   1. Receive CRC-16/CCITT-FALSE protected GlovePacketV1 via ESP-NOW RX callback
 *   2. Normalize 6-DoF ADS1115 counts -> [0, 1] with EMA smoothing
 *   3. Run offline `dexmimic.weights.v1` inference (ridge_poly2 / mlp) with
 *      strict 20 ms latency watchdog triggering BR-A-02 fallback to BaselineTranslator
 *   4. Pass target angles through immutable SafetyLayer (BR-C-01 + BR-A-01)
 *   5. Command 6x Feetech STS3215 servos over 1 Mbps half-duplex UART & read telemetry
 *   6. Emit 5 Hz diagnostic JSON over USB-CDC Serial (maintenance commands only)
 */

#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <array>
#include <cstring>
#include <esp_arduino_version.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/portmacro.h>

#include "baseline_translator.h"
#include "config_nvs.h"
#include "dexmimic_protocol.h"
#include "edge_inference.h"
#include "safety_layer.h"
#include "servo_bus.h"

namespace {
dexmimic::hand::HandConfigStore g_config_store;
dexmimic::hand::BaselineTranslator g_baseline;
dexmimic::hand::EdgeInferenceEngine g_inference;
dexmimic::hand::SafetyLayer g_safety;
dexmimic::hand::FeetechServoBus g_servo_bus(Serial1);

// Synchronized mailbox between ESP-NOW RX callback and control loop
portMUX_TYPE g_rx_mux = portMUX_INITIALIZER_UNLOCKED;
dexmimic::GlovePacketV1 g_latest_pkt{};
bool g_has_packet = false;
uint32_t g_last_valid_pkt_ms = 0U;
volatile uint32_t g_rx_ok_count = 0U;
volatile uint32_t g_rx_crc_fail_count = 0U;

std::array<float, dexmimic::kDofCount> g_last_currents_ma{};
std::array<float, dexmimic::kDofCount> g_last_actual_deg{};
std::array<float, dexmimic::kDofCount> g_last_load_pct{};

uint32_t g_next_tick_us = 0U;
uint32_t g_last_diag_ms = 0U;

void handleEspNowPayload(const uint8_t* data, int len) {
    if (data == nullptr || len != static_cast<int>(sizeof(dexmimic::GlovePacketV1))) {
        ++g_rx_crc_fail_count;
        return;
    }
    dexmimic::GlovePacketV1 incoming{};
    std::memcpy(&incoming, data, sizeof(dexmimic::GlovePacketV1));
    if (!dexmimic::verifyGlovePacket(incoming)) {
        ++g_rx_crc_fail_count;
        return;
    }

    const uint32_t now_ms = millis();
    portENTER_CRITICAL_ISR(&g_rx_mux);
    g_latest_pkt = incoming;
    g_has_packet = true;
    g_last_valid_pkt_ms = now_ms;
    portEXIT_CRITICAL_ISR(&g_rx_mux);
    ++g_rx_ok_count;
}

#if defined(ESP_ARDUINO_VERSION) && (ESP_ARDUINO_VERSION >= ESP_ARDUINO_VERSION_VAL(3, 0, 0))
void onEspNowRecv(const esp_now_recv_info_t* /*info*/, const uint8_t* data, int len) {
    handleEspNowPayload(data, len);
}
#else
void onEspNowRecv(const uint8_t* /*mac_addr*/, const uint8_t* data, int len) {
    handleEspNowPayload(data, len);
}
#endif

// Maintenance-only serial JSON interface (strictly rejects remote motor commands per BR-C-01)
void processSerialCommands() {
    if (Serial.available() == 0) {
        return;
    }
    const String line = Serial.readStringUntil('\n');
    if (line.isEmpty()) {
        return;
    }
    JsonDocument doc;
    if (deserializeJson(doc, line)) {
        Serial.println("{\"event\":\"error\",\"reason\":\"invalid_json\"}");
        return;
    }
    const char* cmd = doc["cmd"] | "";
    if (std::strcmp(cmd, "reboot") == 0) {
        g_config_store.reboot();
    } else if (std::strcmp(cmd, "factory_reset") == 0) {
        g_config_store.factoryReset();
        g_config_store.reboot();
    } else if (std::strcmp(cmd, "status") == 0) {
        Serial.println(g_config_store.toJson());
    } else if (std::strcmp(cmd, "load_weights") == 0) {
        String err;
        if (g_inference.loadWeightsFromJson(line, err)) {
            const char* fam = doc["model_family"] | "unknown";
            const char* tag = doc["version_tag"] | "custom";
            const char* sha = doc["sha256"] | "";
            g_config_store.setActiveModelMetadata(tag, fam, sha);
            Serial.printf("{\"event\":\"model_loaded\",\"family\":\"%s\"}\n", fam);
        } else {
            Serial.printf("{\"event\":\"model_rejected\",\"reason\":\"%s\"}\n", err.c_str());
        }
    } else if (std::strcmp(cmd, "move_servo") == 0 || std::strcmp(cmd, "set_angle") == 0) {
        // Explicit BR-C-01 audit: run through SafetyLayer so remoteRejectCount increments
        const std::array<float, dexmimic::kDofCount> dummy{};
        g_safety.apply(
            dexmimic::hand::CommandOrigin::RemoteWebApi,
            dummy,
            g_last_currents_ma,
            millis(),
            g_last_valid_pkt_ms,
            g_has_packet
        );
        Serial.println("{\"event\":\"br_c_01_rejected\",\"cmd\":\"remote_servo_forbidden\"}");
    } else {
        Serial.printf("{\"event\":\"unknown_cmd\",\"cmd\":\"%s\"}\n", cmd);
    }
}
}  // namespace

void setup() {
    Serial.begin(115200);
    delay(250);

    Serial.printf(
        "\n[HAND] %s booting (fw=%s, protocol=%uB)\n",
        dexmimic::kHandDeviceCode,
        dexmimic::kFirmwareVersion,
        static_cast<unsigned>(sizeof(dexmimic::GlovePacketV1))
    );

    if (!g_config_store.begin()) {
        Serial.println("[HAND][ERR] NVS initialization failed; using defaults");
    }
    const dexmimic::hand::HandConfig& cfg = g_config_store.get();

    std::array<float, dexmimic::kDofCount> min_ang{};
    std::array<float, dexmimic::kDofCount> max_ang{};
    min_ang.fill(dexmimic::MIN_ANGLE_DEG);
    max_ang.fill(dexmimic::MAX_ANGLE_DEG);
    g_baseline.configure(min_ang, max_ang, cfg.baseline_gamma, cfg.smoothing_alpha);
    g_inference.setLatencyBudgetMs(cfg.latency_budget_ms);

    g_servo_bus.begin();
    for (uint8_t id = 1U; id <= dexmimic::kDofCount; ++id) {
        g_servo_bus.setTorqueEnable(id, true);
    }

    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    esp_wifi_set_channel(cfg.espnow_channel, WIFI_SECOND_CHAN_NONE);
    if (esp_now_init() != ESP_OK) {
        Serial.println("[HAND][ERR] ESP-NOW init failed");
    } else {
        esp_now_register_recv_cb(onEspNowRecv);
        Serial.printf(
            "[HAND] Local MAC=%s | ESP-NOW RX ready on ch=%u\n",
            WiFi.macAddress().c_str(),
            static_cast<unsigned>(cfg.espnow_channel)
        );
    }

    g_next_tick_us = micros();
    g_last_diag_ms = millis();
}

void loop() {
    g_next_tick_us += dexmimic::DEFAULT_LOOP_PERIOD_US;  // 50 Hz deterministic loop
    processSerialCommands();

    // Snapshot latest validated ESP-NOW frame
    dexmimic::GlovePacketV1 pkt{};
    bool has_pkt = false;
    uint32_t last_pkt_ms = 0U;
    portENTER_CRITICAL(&g_rx_mux);
    pkt = g_latest_pkt;
    has_pkt = g_has_packet;
    last_pkt_ms = g_last_valid_pkt_ms;
    portEXIT_CRITICAL(&g_rx_mux);

    const dexmimic::hand::HandConfig& cfg = g_config_store.get();

    // 1. Normalize 6-DoF raw ADS1115 readings + EMA smoothing
    std::array<float, dexmimic::kDofCount> raw_norm{};
    for (std::size_t ch = 0; ch < dexmimic::kDofCount; ++ch) {
        raw_norm[ch] = dexmimic::hand::BaselineTranslator::normalizeAdc(
            pkt.adc_raw[ch], cfg.flat_adc[ch], cfg.bent_adc[ch]
        );
    }
    const std::array<float, dexmimic::kDofCount> u_smooth =
        has_pkt ? g_baseline.updateEma(raw_norm) : raw_norm;

    // 2. Offline inference with strict 20 ms BR-A-02 fallback to MF-3 baseline
    const dexmimic::hand::InferenceResult inf = g_inference.predict(u_smooth, g_baseline);

    // 3. Immutable BR-C-01 + BR-A-01 SafetyLayer
    const uint32_t now_ms = millis();
    const dexmimic::hand::SafetyReport safety = g_safety.apply(
        dexmimic::hand::CommandOrigin::LocalGloveEspNow,
        inf.angles_deg,
        g_last_currents_ma,
        now_ms,
        last_pkt_ms,
        has_pkt
    );

    // 4. Command Feetech STS3215 servos & collect feedback telemetry
    for (std::size_t ch = 0; ch < dexmimic::kDofCount; ++ch) {
        const uint8_t servo_id = static_cast<uint8_t>(ch + 1U);
        if (safety.torque_cutoff[ch]) {
            g_servo_bus.setTorqueEnable(servo_id, false);
        } else {
            g_servo_bus.writeGoalAngle(servo_id, safety.safe_angles_deg[ch]);
        }

        const dexmimic::hand::ServoTelemetry tel = g_servo_bus.readTelemetry(servo_id);
        if (tel.valid) {
            g_last_actual_deg[ch] = tel.position_deg;
            g_last_currents_ma[ch] = tel.current_ma;
            g_last_load_pct[ch] = tel.load_pct;
        }
    }

    // 5. Diagnostic JSON stream at 5 Hz for USB serial logger / Lab debugging
    if (now_ms - g_last_diag_ms >= 200U) {
        g_last_diag_ms = now_ms;
        Serial.printf(
            "{\"dev\":\"%s\",\"seq\":%u,\"rx_ok\":%lu,\"rx_bad\":%lu,\"lat_ms\":%.3f,"
            "\"fb\":%u,\"link_hold\":%u,\"rej_brc01\":%lu,"
            "\"tgt\":[%.1f,%.1f,%.1f,%.1f,%.1f,%.1f],"
            "\"act\":[%.1f,%.1f,%.1f,%.1f,%.1f,%.1f],"
            "\"ma\":[%.0f,%.0f,%.0f,%.0f,%.0f,%.0f]}\n",
            dexmimic::kHandDeviceCode,
            static_cast<unsigned>(pkt.seq),
            static_cast<unsigned long>(g_rx_ok_count),
            static_cast<unsigned long>(g_rx_crc_fail_count),
            inf.latency_ms,
            inf.used_fallback ? 1U : 0U,
            safety.link_loss_hold ? 1U : 0U,
            static_cast<unsigned long>(g_safety.remoteRejectionCount()),
            safety.safe_angles_deg[0], safety.safe_angles_deg[1], safety.safe_angles_deg[2],
            safety.safe_angles_deg[3], safety.safe_angles_deg[4], safety.safe_angles_deg[5],
            g_last_actual_deg[0], g_last_actual_deg[1], g_last_actual_deg[2],
            g_last_actual_deg[3], g_last_actual_deg[4], g_last_actual_deg[5],
            g_last_currents_ma[0], g_last_currents_ma[1], g_last_currents_ma[2],
            g_last_currents_ma[3], g_last_currents_ma[4], g_last_currents_ma[5]
        );
    }

    // Wait for remaining 50 Hz cycle budget
    const int32_t remaining_us = static_cast<int32_t>(g_next_tick_us - micros());
    if (remaining_us > 1000) {
        delay(static_cast<uint32_t>(remaining_us / 1000));
    }
    const int32_t tail_us = static_cast<int32_t>(g_next_tick_us - micros());
    if (tail_us > 0) {
        delayMicroseconds(static_cast<uint32_t>(tail_us));
    }
}
