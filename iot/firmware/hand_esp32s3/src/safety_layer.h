#pragma once

#include <array>
#include <cstdint>

#include "dexmimic_protocol.h"

namespace dexmimic::hand {

/**
 * Origin tag enforced at both compile-time and runtime to guarantee BR-C-01:
 * NO live servo/motor command from Web API, MQTT, or LLM may actuate the hand.
 */
enum class CommandOrigin : uint8_t {
    LocalGloveEspNow = 0,
    RemoteWebApi = 1,
    RemoteMqtt = 2,
    RemoteLlm = 3,
};

struct SafetyReport {
    std::array<float, kDofCount> safe_angles_deg{};
    std::array<bool, kDofCount> angle_clamped{};
    std::array<bool, kDofCount> slew_limited{};
    std::array<bool, kDofCount> contact_halted{};
    std::array<bool, kDofCount> torque_cutoff{};
    bool link_loss_hold = false;
    bool remote_cmd_rejected = false;
};

/**
 * Immutable embedded safety layer enforcing:
 *   - BR-C-01: [0, 80°] clamp, 120°/s slew limit, 800 mA hard cutoff, remote cmd rejection
 *   - BR-A-01: 150 ms link-loss safe hold & 500 mA contact flexion halt
 */
class SafetyLayer {
public:
    SafetyLayer();

    void reset(const std::array<float, kDofCount>& initial_angles_deg);

    // Strictly rejects non-local command origins per BR-C-01.
    bool isCommandOriginAllowed(CommandOrigin origin) const;

    SafetyReport apply(
        CommandOrigin origin,
        const std::array<float, kDofCount>& requested_angles_deg,
        const std::array<float, kDofCount>& measured_currents_ma,
        uint32_t now_ms,
        uint32_t last_valid_packet_ms,
        bool has_received_packet
    );

    uint32_t remoteRejectionCount() const { return remote_reject_count_; }
    uint32_t angleClampCount() const { return angle_clamp_count_; }
    uint32_t contactHaltCount() const { return contact_halt_count_; }
    uint32_t overcurrentCutoffCount() const { return overcurrent_cutoff_count_; }
    uint32_t linkLossEventCount() const { return link_loss_count_; }

    const std::array<float, kDofCount>& lastSafeAngles() const { return last_safe_angles_; }

private:
    std::array<float, kDofCount> last_safe_angles_{};
    uint32_t last_update_ms_ = 0U;
    bool initialized_ = false;
    bool prev_link_loss_ = false;

    uint32_t remote_reject_count_ = 0U;
    uint32_t angle_clamp_count_ = 0U;
    uint32_t contact_halt_count_ = 0U;
    uint32_t overcurrent_cutoff_count_ = 0U;
    uint32_t link_loss_count_ = 0U;
};

}  // namespace dexmimic::hand
