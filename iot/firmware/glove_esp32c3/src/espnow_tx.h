#pragma once

#include <array>
#include <cstdint>

#include "dexmimic_protocol.h"

namespace dexmimic::glove {

/**
 * Low-latency 50 Hz ESP-NOW unicast transmitter targeting HAND-S3-01.
 * Sends CRC-16/CCITT-FALSE protected 24-byte GlovePacketV1 frames.
 */
class EspNowTransmitter {
public:
    bool begin(const std::array<uint8_t, 6>& peer_mac, uint8_t channel);
    bool updatePeer(const std::array<uint8_t, 6>& peer_mac, uint8_t channel);
    bool sendPacket(const GlovePacketV1& pkt);

    uint32_t txSuccessCount() const { return tx_ok_count_; }
    uint32_t txFailCount() const { return tx_fail_count_; }
    bool isReady() const { return ready_; }

    // Invoked from ESP-NOW Wi-Fi TX callback.
    static void recordSendResult(bool success);

private:
    std::array<uint8_t, 6> peer_mac_{};
    uint8_t channel_ = kEspNowChannel;
    bool ready_ = false;
    static volatile uint32_t tx_ok_count_;
    static volatile uint32_t tx_fail_count_;
};

}  // namespace dexmimic::glove
