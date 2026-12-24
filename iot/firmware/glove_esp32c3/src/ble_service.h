#pragma once

#include <Arduino.h>
#include <BLECharacteristic.h>
#include <BLEServer.h>
#include <functional>

#include "config_nvs.h"
#include "dexmimic_protocol.h"

namespace dexmimic::glove {

/**
 * BLE GATT peripheral for DexMimic Android / Desktop companion apps.
 *
 * Service UUID: kBleServiceUuid
 *   - Telemetry Notify (24B binary GlovePacketV1)
 *   - Calibration Read/Write (JSON)
 *   - Config Read/Write (JSON)
 *   - Command Write (reboot / factory_reset only; BR-C-01 rejects motor commands)
 */
class GloveBleService {
public:
    using ConfigChangedCallback = std::function<void(const GloveConfig&)>;

    void begin(GloveConfigStore& config_store, ConfigChangedCallback on_config_changed = nullptr);
    void notifyTelemetry(const GlovePacketV1& pkt);
    bool isClientConnected() const { return client_connected_; }

    // Called from main loop when a BLE maintenance command arrived in ISR/BLE task context.
    void processPendingCommands();

private:
    friend class ServerCallbacks;
    friend class CalibrationCallbacks;
    friend class ConfigCallbacks;
    friend class CommandCallbacks;

    GloveConfigStore* config_store_ = nullptr;
    ConfigChangedCallback on_config_changed_{};
    BLECharacteristic* telemetry_char_ = nullptr;
    BLECharacteristic* calibration_char_ = nullptr;
    BLECharacteristic* config_char_ = nullptr;
    BLECharacteristic* command_char_ = nullptr;

    volatile bool client_connected_ = false;
    volatile bool pending_reboot_ = false;
    volatile bool pending_factory_reset_ = false;
    volatile bool pending_config_apply_ = false;
};

}  // namespace dexmimic::glove
