/**
 * DexMimic 6-DoF Sensor Glove Firmware (Seeed XIAO ESP32C3)
 *
 * Deterministic 50 Hz loop:
 *   1. Sample dual ADS1115 (0x48 A0-A2, 0x49 A0-A2) at 860 SPS, GAIN_ONE (+/-4.096 V)
 *   2. Recover V_AIN & R_flex via Ohm's law, check open/short faults, apply EMA
 *   3. Pack 24-byte CRC-16/CCITT-FALSE protected GlovePacketV1
 *   4. Transmit via ESP-NOW directly to HAND-S3-01 & notify BLE GATT companion
 *   5. Sleep remaining period (Option B light-sleep targeting SC-4 10-15 h)
 */

#include <Arduino.h>
#include <WiFi.h>

#include "ads1115_reader.h"
#include "ble_service.h"
#include "config_nvs.h"
#include "dexmimic_protocol.h"
#include "espnow_tx.h"
#include "power_manager.h"

namespace {
dexmimic::glove::GloveConfigStore g_config_store;
dexmimic::glove::DualAds1115Reader g_ads;
dexmimic::glove::EspNowTransmitter g_espnow;
dexmimic::glove::GloveBleService g_ble;
dexmimic::glove::PowerManager g_power;

uint16_t g_seq = 0U;
uint32_t g_next_tick_us = 0U;
uint32_t g_last_diag_ms = 0U;
}  // namespace

void setup() {
    Serial.begin(115200);
    delay(250);

    Serial.printf(
        "\n[GLOVE] %s booting (fw=%s, protocol=%uB)\n",
        dexmimic::kGloveDeviceCode,
        dexmimic::kFirmwareVersion,
        static_cast<unsigned>(sizeof(dexmimic::GlovePacketV1))
    );

    if (!g_config_store.begin()) {
        Serial.println("[GLOVE][ERR] NVS initialization failed; continuing with defaults");
    }
    const dexmimic::glove::GloveConfig& cfg = g_config_store.get();

    const int vbat_pin =
        (cfg.power_mode == dexmimic::PowerMode::OptionBLiPo)
            ? dexmimic::glove::PowerManager::kDefaultVbatAdcPin
            : -1;
    g_power.begin(cfg.power_mode, cfg.lipo_capacity_mah, vbat_pin);

    const bool adc_ok = g_ads.begin();
    Serial.printf(
        "[GLOVE] Dual ADS1115 (0x%02X, 0x%02X) init: %s\n",
        dexmimic::I2C_ADDR_ADS1115_1,
        dexmimic::I2C_ADDR_ADS1115_2,
        adc_ok ? "OK" : "DEGRADED"
    );

    const bool now_ok = g_espnow.begin(cfg.peer_mac, cfg.espnow_channel);
    Serial.printf(
        "[GLOVE] Local MAC=%s | Peer=%s (ch=%u) | ESP-NOW=%s\n",
        WiFi.macAddress().c_str(),
        dexmimic::glove::GloveConfigStore::formatMacString(cfg.peer_mac).c_str(),
        static_cast<unsigned>(cfg.espnow_channel),
        now_ok ? "OK" : "FAILED"
    );

    g_ble.begin(g_config_store, [](const dexmimic::glove::GloveConfig& updated) {
        g_espnow.updatePeer(updated.peer_mac, updated.espnow_channel);
        const int next_vbat_pin =
            (updated.power_mode == dexmimic::PowerMode::OptionBLiPo)
                ? dexmimic::glove::PowerManager::kDefaultVbatAdcPin
                : -1;
        g_power.begin(updated.power_mode, updated.lipo_capacity_mah, next_vbat_pin);
        g_ads.resetEma();
        Serial.println("[GLOVE] Runtime config updated via BLE GATT");
    });

    const auto pwr_est = dexmimic::glove::PowerManager::estimateRuntime(
        cfg.power_mode, cfg.lipo_capacity_mah, cfg.sample_rate_hz
    );
    Serial.printf(
        "[GLOVE] Power mode=%s | est_avg=%.1f mA | est_runtime=%.1f h | SC-4=%s\n",
        (cfg.power_mode == dexmimic::PowerMode::OptionBLiPo) ? "option_b_lipo" : "option_a_usbc",
        pwr_est.avg_current_ma,
        pwr_est.est_runtime_hours,
        pwr_est.meets_sc4_target ? "PASS" : "CHECK"
    );

    g_next_tick_us = micros();
    g_last_diag_ms = millis();
}

void loop() {
    const dexmimic::glove::GloveConfig& cfg = g_config_store.get();
    const uint32_t period_us =
        (cfg.sample_rate_hz > 0U) ? (1000000U / cfg.sample_rate_hz) : dexmimic::DEFAULT_LOOP_PERIOD_US;
    g_next_tick_us += period_us;

    // Handle maintenance commands (reboot / factory reset / config apply)
    g_ble.processPendingCommands();

    // 1. Acquire 6-DoF raw ADC readings + Ohm's law resistance + fault detection + EMA
    const dexmimic::glove::GloveFrame frame =
        g_ads.readFrame(cfg.flat_adc, cfg.bent_adc, cfg.ema_alpha);

    // 2. Pack CRC-16/CCITT-FALSE protected binary GlovePacketV1
    dexmimic::GlovePacketV1 pkt{};
    pkt.seq = g_seq++;
    pkt.timestamp_us = frame.timestamp_us;
    for (std::size_t ch = 0; ch < dexmimic::kDofCount; ++ch) {
        pkt.adc_raw[ch] = frame.channels[ch].adc_raw;
    }
    pkt.fault_mask = frame.fault_mask;
    pkt.battery_pct = g_power.readBatteryPercent();
    dexmimic::finalizeGlovePacket(pkt);

    // 3. Real-time unicast ESP-NOW -> ESP32-S3 + optional BLE GATT notify
    g_espnow.sendPacket(pkt);
    g_ble.notifyTelemetry(pkt);

    // 4. Periodic 1 Hz diagnostic JSON on USB-CDC serial
    const uint32_t now_ms = millis();
    if (now_ms - g_last_diag_ms >= 1000U) {
        g_last_diag_ms = now_ms;
        Serial.printf(
            "{\"dev\":\"%s\",\"seq\":%u,\"fault\":%u,\"bat\":%u,\"tx_ok\":%lu,\"tx_fail\":%lu,"
            "\"adc\":[%u,%u,%u,%u,%u,%u]}\n",
            dexmimic::kGloveDeviceCode,
            static_cast<unsigned>(pkt.seq),
            static_cast<unsigned>(pkt.fault_mask),
            static_cast<unsigned>(pkt.battery_pct),
            static_cast<unsigned long>(g_espnow.txSuccessCount()),
            static_cast<unsigned long>(g_espnow.txFailCount()),
            pkt.adc_raw[0], pkt.adc_raw[1], pkt.adc_raw[2],
            pkt.adc_raw[3], pkt.adc_raw[4], pkt.adc_raw[5]
        );
    }

    // 5. Wait until next deterministic tick
    g_power.sleepUntilNextTick(g_next_tick_us);
}
