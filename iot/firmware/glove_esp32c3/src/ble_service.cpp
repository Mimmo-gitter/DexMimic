#include "ble_service.h"

#include <ArduinoJson.h>
#include <BLE2902.h>
#include <BLEDevice.h>
#include <BLEUtils.h>
#include <cstring>

namespace dexmimic::glove {

class ServerCallbacks : public BLEServerCallbacks {
public:
    explicit ServerCallbacks(GloveBleService& owner) : owner_(owner) {}

    void onConnect(BLEServer* /*server*/) override { owner_.client_connected_ = true; }

    void onDisconnect(BLEServer* server) override {
        owner_.client_connected_ = false;
        server->startAdvertising();
    }

private:
    GloveBleService& owner_;
};

class CalibrationCallbacks : public BLECharacteristicCallbacks {
public:
    explicit CalibrationCallbacks(GloveBleService& owner) : owner_(owner) {}

    void onRead(BLECharacteristic* ch) override {
        if (owner_.config_store_ != nullptr) {
            const String payload = owner_.config_store_->calibrationToJson();
            ch->setValue(payload.c_str());
        }
    }

    void onWrite(BLECharacteristic* ch) override {
        if (owner_.config_store_ == nullptr) {
            return;
        }
        const String raw = String(ch->getValue().c_str());
        String err;
        if (owner_.config_store_->updateCalibrationFromJson(raw, err)) {
            ch->setValue(owner_.config_store_->calibrationToJson().c_str());
            owner_.pending_config_apply_ = true;
        } else {
            Serial.printf("[BLE][CAL] rejected: %s\n", err.c_str());
        }
    }

private:
    GloveBleService& owner_;
};

class ConfigCallbacks : public BLECharacteristicCallbacks {
public:
    explicit ConfigCallbacks(GloveBleService& owner) : owner_(owner) {}

    void onRead(BLECharacteristic* ch) override {
        if (owner_.config_store_ != nullptr) {
            const String payload = owner_.config_store_->configToJson();
            ch->setValue(payload.c_str());
        }
    }

    void onWrite(BLECharacteristic* ch) override {
        if (owner_.config_store_ == nullptr) {
            return;
        }
        const String raw = String(ch->getValue().c_str());
        String err;
        if (owner_.config_store_->updateFromJson(raw, err)) {
            ch->setValue(owner_.config_store_->configToJson().c_str());
            owner_.pending_config_apply_ = true;
        } else {
            Serial.printf("[BLE][CFG] rejected: %s\n", err.c_str());
        }
    }

private:
    GloveBleService& owner_;
};

class CommandCallbacks : public BLECharacteristicCallbacks {
public:
    explicit CommandCallbacks(GloveBleService& owner) : owner_(owner) {}

    void onWrite(BLECharacteristic* ch) override {
        const String raw = String(ch->getValue().c_str());
        JsonDocument doc;
        if (deserializeJson(doc, raw)) {
            Serial.println("[BLE][CMD] rejected: invalid JSON");
            return;
        }
        const char* cmd = doc["cmd"] | "";
        if (std::strcmp(cmd, "reboot") == 0) {
            owner_.pending_reboot_ = true;
        } else if (std::strcmp(cmd, "factory_reset") == 0) {
            owner_.pending_factory_reset_ = true;
        } else {
            // BR-C-01: never execute servo/motor commands sent over BLE
            Serial.printf("[BLE][CMD] BR-C-01 rejected unsupported command '%s'\n", cmd);
        }
    }

private:
    GloveBleService& owner_;
};

void GloveBleService::begin(GloveConfigStore& config_store, ConfigChangedCallback on_config_changed) {
    config_store_ = &config_store;
    on_config_changed_ = std::move(on_config_changed);

    BLEDevice::init(kBleDeviceName);
    BLEDevice::setMTU(128);  // Ensure 24-byte GlovePacketV1 notifications fit without truncation
    BLEServer* server = BLEDevice::createServer();
    server->setCallbacks(new ServerCallbacks(*this));

    BLEService* service = server->createService(kBleServiceUuid);

    telemetry_char_ = service->createCharacteristic(
        kBleCharTelemetryNotifyUuid,
        BLECharacteristic::PROPERTY_NOTIFY | BLECharacteristic::PROPERTY_READ
    );
    telemetry_char_->addDescriptor(new BLE2902());

    calibration_char_ = service->createCharacteristic(
        kBleCharCalibrationUuid,
        BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_WRITE
    );
    calibration_char_->setCallbacks(new CalibrationCallbacks(*this));
    calibration_char_->setValue(config_store_->calibrationToJson().c_str());

    config_char_ = service->createCharacteristic(
        kBleCharConfigJsonUuid,
        BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_WRITE
    );
    config_char_->setCallbacks(new ConfigCallbacks(*this));
    config_char_->setValue(config_store_->configToJson().c_str());

    command_char_ = service->createCharacteristic(
        kBleCharCommandUuid,
        BLECharacteristic::PROPERTY_WRITE
    );
    command_char_->setCallbacks(new CommandCallbacks(*this));

    service->start();

    BLEAdvertising* advertising = BLEDevice::getAdvertising();
    advertising->addServiceUUID(kBleServiceUuid);
    advertising->setScanResponse(true);
    advertising->setMinPreferred(0x06);  // Low-latency Android/iOS BLE negotiation
    BLEDevice::startAdvertising();
}

void GloveBleService::notifyTelemetry(const GlovePacketV1& pkt) {
    if (!client_connected_ || telemetry_char_ == nullptr) {
        return;
    }
    telemetry_char_->setValue(
        const_cast<uint8_t*>(reinterpret_cast<const uint8_t*>(&pkt)),
        sizeof(GlovePacketV1)
    );
    telemetry_char_->notify();
}

void GloveBleService::processPendingCommands() {
    if (config_store_ == nullptr) {
        return;
    }
    if (pending_factory_reset_) {
        pending_factory_reset_ = false;
        Serial.println("[GLOVE] Executing factory reset & reboot...");
        config_store_->factoryReset();
        config_store_->reboot();
    }
    if (pending_reboot_) {
        pending_reboot_ = false;
        Serial.println("[GLOVE] Executing maintenance reboot...");
        config_store_->reboot();
    }
    if (pending_config_apply_) {
        pending_config_apply_ = false;
        if (on_config_changed_) {
            on_config_changed_(config_store_->get());
        }
    }
}

}  // namespace dexmimic::glove
