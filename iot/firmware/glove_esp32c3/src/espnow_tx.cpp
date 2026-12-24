#include "espnow_tx.h"

#include <Arduino.h>
#include <WiFi.h>
#include <cstring>
#include <esp_arduino_version.h>
#include <esp_idf_version.h>
#include <esp_now.h>
#include <esp_wifi.h>

namespace dexmimic::glove {

volatile uint32_t EspNowTransmitter::tx_ok_count_ = 0U;
volatile uint32_t EspNowTransmitter::tx_fail_count_ = 0U;

void EspNowTransmitter::recordSendResult(bool success) {
    if (success) {
        ++tx_ok_count_;
    } else {
        ++tx_fail_count_;
    }
}

bool EspNowTransmitter::begin(const std::array<uint8_t, 6>& peer_mac, uint8_t channel) {
    peer_mac_ = peer_mac;
    channel_ = channel;

    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    esp_wifi_set_channel(channel_, WIFI_SECOND_CHAN_NONE);

    if (esp_now_init() != ESP_OK) {
        ready_ = false;
        return false;
    }

#if defined(ESP_IDF_VERSION) && (ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0))
    esp_now_register_send_cb(
        [](const wifi_tx_info_t* /*info*/, esp_now_send_status_t status) {
            EspNowTransmitter::recordSendResult(status == ESP_NOW_SEND_SUCCESS);
        }
    );
#else
    esp_now_register_send_cb(
        [](const uint8_t* /*mac*/, esp_now_send_status_t status) {
            EspNowTransmitter::recordSendResult(status == ESP_NOW_SEND_SUCCESS);
        }
    );
#endif

    ready_ = updatePeer(peer_mac_, channel_);
    return ready_;
}

bool EspNowTransmitter::updatePeer(const std::array<uint8_t, 6>& peer_mac, uint8_t channel) {
    if (esp_now_is_peer_exist(peer_mac_.data())) {
        esp_now_del_peer(peer_mac_.data());
    }

    peer_mac_ = peer_mac;
    channel_ = channel;
    esp_wifi_set_channel(channel_, WIFI_SECOND_CHAN_NONE);

    esp_now_peer_info_t peer_info{};
    std::memcpy(peer_info.peer_addr, peer_mac_.data(), 6);
    peer_info.channel = channel_;
    peer_info.encrypt = false;  // Low-latency lab link; enable PMK/LMK for field deployment

    return esp_now_add_peer(&peer_info) == ESP_OK;
}

bool EspNowTransmitter::sendPacket(const GlovePacketV1& pkt) {
    if (!ready_) {
        return false;
    }
    const esp_err_t res = esp_now_send(
        peer_mac_.data(),
        reinterpret_cast<const uint8_t*>(&pkt),
        sizeof(GlovePacketV1)
    );
    return res == ESP_OK;
}

}  // namespace dexmimic::glove
