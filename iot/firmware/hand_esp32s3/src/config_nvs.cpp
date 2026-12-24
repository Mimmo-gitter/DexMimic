#include "config_nvs.h"

#include <ArduinoJson.h>
#include <Preferences.h>
#include <cstring>

namespace dexmimic::hand {

bool HandConfigStore::begin() {
    Preferences prefs;
    if (!prefs.begin(kNamespace, false)) {
        return false;
    }

    config_ = HandConfig{};
    config_.espnow_channel = prefs.getUChar("channel", kEspNowChannel);
    config_.latency_budget_ms = clampFloat(
        prefs.getFloat("lat_ms", LATENCY_BUDGET_MS), 1.0f, LATENCY_BUDGET_MS
    );

    if (prefs.getBytesLength("flat_adc") == sizeof(uint16_t) * kDofCount) {
        prefs.getBytes("flat_adc", config_.flat_adc.data(), sizeof(uint16_t) * kDofCount);
    }
    if (prefs.getBytesLength("bent_adc") == sizeof(uint16_t) * kDofCount) {
        prefs.getBytes("bent_adc", config_.bent_adc.data(), sizeof(uint16_t) * kDofCount);
    }
    if (prefs.getBytesLength("ema_alpha") == sizeof(float) * kDofCount) {
        prefs.getBytes("ema_alpha", config_.smoothing_alpha.data(), sizeof(float) * kDofCount);
    }
    if (prefs.getBytesLength("gamma") == sizeof(float) * kDofCount) {
        prefs.getBytes("gamma", config_.baseline_gamma.data(), sizeof(float) * kDofCount);
    }

    const String tag = prefs.getString("mdl_tag", "baseline-v1.0");
    std::strncpy(config_.active_model_tag, tag.c_str(), sizeof(config_.active_model_tag) - 1U);
    config_.active_model_tag[sizeof(config_.active_model_tag) - 1U] = '\0';

    const String fam = prefs.getString("mdl_fam", "numerical_baseline");
    std::strncpy(config_.active_model_family, fam.c_str(), sizeof(config_.active_model_family) - 1U);
    config_.active_model_family[sizeof(config_.active_model_family) - 1U] = '\0';

    const String sha = prefs.getString("mdl_sha", "");
    std::strncpy(config_.active_model_sha256, sha.c_str(), sizeof(config_.active_model_sha256) - 1U);
    config_.active_model_sha256[sizeof(config_.active_model_sha256) - 1U] = '\0';

    config_.boot_count = prefs.getUInt("boot_cnt", 0U) + 1U;
    prefs.putUInt("boot_cnt", config_.boot_count);
    prefs.end();
    return true;
}

bool HandConfigStore::save() {
    Preferences prefs;
    if (!prefs.begin(kNamespace, false)) {
        return false;
    }

    prefs.putUChar("channel", config_.espnow_channel);
    prefs.putFloat("lat_ms", config_.latency_budget_ms);
    prefs.putBytes("flat_adc", config_.flat_adc.data(), sizeof(uint16_t) * kDofCount);
    prefs.putBytes("bent_adc", config_.bent_adc.data(), sizeof(uint16_t) * kDofCount);
    prefs.putBytes("ema_alpha", config_.smoothing_alpha.data(), sizeof(float) * kDofCount);
    prefs.putBytes("gamma", config_.baseline_gamma.data(), sizeof(float) * kDofCount);
    prefs.putString("mdl_tag", config_.active_model_tag);
    prefs.putString("mdl_fam", config_.active_model_family);
    prefs.putString("mdl_sha", config_.active_model_sha256);
    prefs.putUInt("boot_cnt", config_.boot_count);
    prefs.end();
    return true;
}

bool HandConfigStore::saveCalibration(
    const std::array<uint16_t, kDofCount>& flat_adc,
    const std::array<uint16_t, kDofCount>& bent_adc,
    const std::array<float, kDofCount>& smoothing_alpha
) {
    for (std::size_t i = 0; i < kDofCount; ++i) {
        if (bent_adc[i] <= flat_adc[i]) {
            return false;
        }
    }
    config_.flat_adc = flat_adc;
    config_.bent_adc = bent_adc;
    for (std::size_t i = 0; i < kDofCount; ++i) {
        config_.smoothing_alpha[i] = clampFloat(smoothing_alpha[i], 0.05f, 1.0f);
    }
    return save();
}

bool HandConfigStore::setActiveModelMetadata(
    const char* version_tag,
    const char* model_family,
    const char* sha256
) {
    if (version_tag != nullptr) {
        std::strncpy(config_.active_model_tag, version_tag, sizeof(config_.active_model_tag) - 1U);
        config_.active_model_tag[sizeof(config_.active_model_tag) - 1U] = '\0';
    }
    if (model_family != nullptr) {
        std::strncpy(
            config_.active_model_family, model_family, sizeof(config_.active_model_family) - 1U
        );
        config_.active_model_family[sizeof(config_.active_model_family) - 1U] = '\0';
    }
    if (sha256 != nullptr) {
        std::strncpy(
            config_.active_model_sha256, sha256, sizeof(config_.active_model_sha256) - 1U
        );
        config_.active_model_sha256[sizeof(config_.active_model_sha256) - 1U] = '\0';
    }
    return save();
}

bool HandConfigStore::factoryReset() {
    Preferences prefs;
    if (!prefs.begin(kNamespace, false)) {
        return false;
    }
    prefs.clear();
    prefs.end();
    config_ = HandConfig{};
    return save();
}

[[noreturn]] void HandConfigStore::reboot() const {
    delay(50);
    ESP.restart();
    while (true) {
        delay(100);
    }
}

String HandConfigStore::toJson() const {
    JsonDocument doc;
    doc["device_code"] = kHandDeviceCode;
    doc["firmware_version"] = kFirmwareVersion;
    doc["espnow_channel"] = config_.espnow_channel;
    doc["latency_budget_ms"] = config_.latency_budget_ms;
    doc["active_model_tag"] = config_.active_model_tag;
    doc["active_model_family"] = config_.active_model_family;
    doc["active_model_sha256"] = config_.active_model_sha256;
    doc["boot_count"] = config_.boot_count;
    String out;
    serializeJson(doc, out);
    return out;
}

}  // namespace dexmimic::hand
