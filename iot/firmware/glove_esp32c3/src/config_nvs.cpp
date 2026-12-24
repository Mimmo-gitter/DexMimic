#include "config_nvs.h"

#include <ArduinoJson.h>
#include <Preferences.h>
#include <cstdio>
#include <cstring>

namespace dexmimic::glove {

bool GloveConfigStore::begin() {
    Preferences prefs;
    if (!prefs.begin(kNamespace, false)) {
        return false;
    }

    config_ = GloveConfig{};
    config_.sample_rate_hz = prefs.getUShort("rate_hz", DEFAULT_SAMPLE_RATE_HZ);
    config_.ema_alpha = clampFloat(prefs.getFloat("ema_alpha", DEFAULT_EMA_ALPHA), 0.05f, 1.0f);
    const uint8_t pm = prefs.getUChar("power_mode", static_cast<uint8_t>(PowerMode::OptionAUsbC));
    config_.power_mode =
        (pm == static_cast<uint8_t>(PowerMode::OptionBLiPo)) ? PowerMode::OptionBLiPo
                                                             : PowerMode::OptionAUsbC;
    config_.lipo_capacity_mah = prefs.getUShort("lipo_mah", 650U);
    config_.espnow_channel = prefs.getUChar("channel", kEspNowChannel);

    if (prefs.getBytesLength("peer_mac") == config_.peer_mac.size()) {
        prefs.getBytes("peer_mac", config_.peer_mac.data(), config_.peer_mac.size());
    }

    const String saved_ssid = prefs.getString("wifi_ssid", "DexMimic-Lab");
    std::strncpy(config_.wifi_ssid, saved_ssid.c_str(), sizeof(config_.wifi_ssid) - 1U);
    config_.wifi_ssid[sizeof(config_.wifi_ssid) - 1U] = '\0';

    if (prefs.getBytesLength("flat_adc") == sizeof(uint16_t) * kDofCount) {
        prefs.getBytes("flat_adc", config_.flat_adc.data(), sizeof(uint16_t) * kDofCount);
    }
    if (prefs.getBytesLength("bent_adc") == sizeof(uint16_t) * kDofCount) {
        prefs.getBytes("bent_adc", config_.bent_adc.data(), sizeof(uint16_t) * kDofCount);
    }

    config_.boot_count = prefs.getUInt("boot_cnt", 0U) + 1U;
    prefs.putUInt("boot_cnt", config_.boot_count);
    prefs.end();

    initialized_ = true;
    return true;
}

bool GloveConfigStore::saveConfig() {
    Preferences prefs;
    if (!prefs.begin(kNamespace, false)) {
        return false;
    }

    prefs.putUShort("rate_hz", config_.sample_rate_hz);
    prefs.putFloat("ema_alpha", config_.ema_alpha);
    prefs.putUChar("power_mode", static_cast<uint8_t>(config_.power_mode));
    prefs.putUShort("lipo_mah", config_.lipo_capacity_mah);
    prefs.putUChar("channel", config_.espnow_channel);
    prefs.putBytes("peer_mac", config_.peer_mac.data(), config_.peer_mac.size());
    prefs.putString("wifi_ssid", config_.wifi_ssid);
    prefs.putBytes("flat_adc", config_.flat_adc.data(), sizeof(uint16_t) * kDofCount);
    prefs.putBytes("bent_adc", config_.bent_adc.data(), sizeof(uint16_t) * kDofCount);
    prefs.putUInt("boot_cnt", config_.boot_count);
    prefs.end();
    return true;
}

bool GloveConfigStore::saveCalibration(
    const std::array<uint16_t, kDofCount>& flat_adc,
    const std::array<uint16_t, kDofCount>& bent_adc,
    float ema_alpha
) {
    for (std::size_t i = 0; i < kDofCount; ++i) {
        if (bent_adc[i] <= flat_adc[i]) {
            return false;
        }
    }
    config_.flat_adc = flat_adc;
    config_.bent_adc = bent_adc;
    config_.ema_alpha = clampFloat(ema_alpha, 0.05f, 1.0f);
    return saveConfig();
}

bool GloveConfigStore::parseMacString(const char* mac_str, std::array<uint8_t, 6>& out_mac) {
    if (mac_str == nullptr) {
        return false;
    }
    unsigned int b[6] = {0};
    const int matched = std::sscanf(
        mac_str, "%2x:%2x:%2x:%2x:%2x:%2x",
        &b[0], &b[1], &b[2], &b[3], &b[4], &b[5]
    );
    if (matched != 6) {
        return false;
    }
    for (std::size_t i = 0; i < 6; ++i) {
        out_mac[i] = static_cast<uint8_t>(b[i]);
    }
    return true;
}

String GloveConfigStore::formatMacString(const std::array<uint8_t, 6>& mac) {
    char buf[18];
    std::snprintf(
        buf, sizeof(buf), "%02X:%02X:%02X:%02X:%02X:%02X",
        mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]
    );
    return String(buf);
}

bool GloveConfigStore::updateFromJson(const String& json_payload, String& out_error) {
    JsonDocument doc;
    const DeserializationError err = deserializeJson(doc, json_payload);
    if (err) {
        out_error = String("invalid_json: ") + err.c_str();
        return false;
    }

    GloveConfig next = config_;

    if (doc["sample_rate_hz"].is<int>()) {
        const int hz = doc["sample_rate_hz"].as<int>();
        if (hz < 10 || hz > 200) {
            out_error = "sample_rate_hz must be in [10, 200]";
            return false;
        }
        next.sample_rate_hz = static_cast<uint16_t>(hz);
    }

    if (doc["ema_alpha"].is<float>() || doc["ema_alpha"].is<double>()) {
        const float alpha = doc["ema_alpha"].as<float>();
        if (alpha < 0.05f || alpha > 1.0f) {
            out_error = "ema_alpha must be in [0.05, 1.0]";
            return false;
        }
        next.ema_alpha = alpha;
    }

    if (doc["power_mode"].is<const char*>()) {
        const char* pm = doc["power_mode"].as<const char*>();
        if (std::strcmp(pm, "option_a_usbc") == 0) {
            next.power_mode = PowerMode::OptionAUsbC;
        } else if (std::strcmp(pm, "option_b_lipo") == 0) {
            next.power_mode = PowerMode::OptionBLiPo;
        } else {
            out_error = "power_mode must be option_a_usbc or option_b_lipo";
            return false;
        }
    }

    if (doc["lipo_capacity_mah"].is<int>()) {
        const int mah = doc["lipo_capacity_mah"].as<int>();
        if (mah < 250 || mah > 3000) {
            out_error = "lipo_capacity_mah must be in [250, 3000]";
            return false;
        }
        next.lipo_capacity_mah = static_cast<uint16_t>(mah);
    }

    if (doc["espnow_channel"].is<int>()) {
        const int ch = doc["espnow_channel"].as<int>();
        if (ch < 1 || ch > 14) {
            out_error = "espnow_channel must be in [1, 14]";
            return false;
        }
        next.espnow_channel = static_cast<uint8_t>(ch);
    }

    if (doc["peer_mac"].is<const char*>()) {
        if (!parseMacString(doc["peer_mac"].as<const char*>(), next.peer_mac)) {
            out_error = "peer_mac must be AA:BB:CC:DD:EE:FF";
            return false;
        }
    }

    if (doc["wifi_ssid"].is<const char*>()) {
        const char* ssid = doc["wifi_ssid"].as<const char*>();
        std::strncpy(next.wifi_ssid, ssid, sizeof(next.wifi_ssid) - 1U);
        next.wifi_ssid[sizeof(next.wifi_ssid) - 1U] = '\0';
    }

    config_ = next;
    if (!saveConfig()) {
        out_error = "nvs_write_failed";
        return false;
    }
    return true;
}

String GloveConfigStore::configToJson() const {
    JsonDocument doc;
    doc["device_code"] = kGloveDeviceCode;
    doc["firmware_version"] = kFirmwareVersion;
    doc["sample_rate_hz"] = config_.sample_rate_hz;
    doc["ema_alpha"] = config_.ema_alpha;
    doc["power_mode"] =
        (config_.power_mode == PowerMode::OptionBLiPo) ? "option_b_lipo" : "option_a_usbc";
    doc["lipo_capacity_mah"] = config_.lipo_capacity_mah;
    doc["espnow_channel"] = config_.espnow_channel;
    doc["peer_mac"] = formatMacString(config_.peer_mac);
    doc["wifi_ssid"] = config_.wifi_ssid;
    doc["boot_count"] = config_.boot_count;
    String out;
    serializeJson(doc, out);
    return out;
}

bool GloveConfigStore::updateCalibrationFromJson(const String& json_payload, String& out_error) {
    JsonDocument doc;
    const DeserializationError err = deserializeJson(doc, json_payload);
    if (err) {
        out_error = String("invalid_json: ") + err.c_str();
        return false;
    }

    if (!doc["flat"].is<JsonArray>() || !doc["bent"].is<JsonArray>()) {
        out_error = "calibration requires 'flat' and 'bent' 6-element arrays";
        return false;
    }

    JsonArray flat_arr = doc["flat"].as<JsonArray>();
    JsonArray bent_arr = doc["bent"].as<JsonArray>();
    if (flat_arr.size() != kDofCount || bent_arr.size() != kDofCount) {
        out_error = "flat and bent arrays must have exactly 6 elements";
        return false;
    }

    std::array<uint16_t, kDofCount> flat_next{};
    std::array<uint16_t, kDofCount> bent_next{};
    for (std::size_t i = 0; i < kDofCount; ++i) {
        const int f = flat_arr[i].as<int>();
        const int b = bent_arr[i].as<int>();
        if (f < 0 || f > 32767 || b < 0 || b > 32767 || b <= f) {
            out_error = "calibration requires 0 <= flat[i] < bent[i] <= 32767";
            return false;
        }
        flat_next[i] = static_cast<uint16_t>(f);
        bent_next[i] = static_cast<uint16_t>(b);
    }

    const float alpha = doc["alpha"].is<float>() || doc["alpha"].is<double>()
                            ? doc["alpha"].as<float>()
                            : config_.ema_alpha;

    if (!saveCalibration(flat_next, bent_next, alpha)) {
        out_error = "calibration_save_failed";
        return false;
    }
    return true;
}

String GloveConfigStore::calibrationToJson() const {
    JsonDocument doc;
    JsonArray flat_arr = doc["flat"].to<JsonArray>();
    JsonArray bent_arr = doc["bent"].to<JsonArray>();
    for (std::size_t i = 0; i < kDofCount; ++i) {
        flat_arr.add(config_.flat_adc[i]);
        bent_arr.add(config_.bent_adc[i]);
    }
    doc["alpha"] = config_.ema_alpha;
    String out;
    serializeJson(doc, out);
    return out;
}

bool GloveConfigStore::factoryReset() {
    Preferences prefs;
    if (!prefs.begin(kNamespace, false)) {
        return false;
    }
    prefs.clear();
    prefs.end();
    config_ = GloveConfig{};
    return saveConfig();
}

[[noreturn]] void GloveConfigStore::reboot() const {
    delay(50);
    ESP.restart();
    while (true) {
        delay(100);
    }
}

}  // namespace dexmimic::glove
