#include "safety_layer.h"

#include <cmath>

namespace dexmimic::hand {

SafetyLayer::SafetyLayer() {
    last_safe_angles_.fill(MIN_ANGLE_DEG);
}

void SafetyLayer::reset(const std::array<float, kDofCount>& initial_angles_deg) {
    for (std::size_t ch = 0; ch < kDofCount; ++ch) {
        last_safe_angles_[ch] = clampFloat(initial_angles_deg[ch], MIN_ANGLE_DEG, MAX_ANGLE_DEG);
    }
    initialized_ = false;
    prev_link_loss_ = false;
}

bool SafetyLayer::isCommandOriginAllowed(CommandOrigin origin) const {
    return origin == CommandOrigin::LocalGloveEspNow;
}

SafetyReport SafetyLayer::apply(
    CommandOrigin origin,
    const std::array<float, kDofCount>& requested_angles_deg,
    const std::array<float, kDofCount>& measured_currents_ma,
    uint32_t now_ms,
    uint32_t last_valid_packet_ms,
    bool has_received_packet
) {
    SafetyReport report{};

    // BR-C-01: Immutable rejection of Web/MQTT/LLM live servo commands
    if (!isCommandOriginAllowed(origin)) {
        report.remote_cmd_rejected = true;
        report.safe_angles_deg = last_safe_angles_;
        ++remote_reject_count_;
        return report;
    }

    float dt_s = DEFAULT_LOOP_PERIOD_US / 1000000.0f;
    if (initialized_) {
        const uint32_t dt_ms = now_ms - last_update_ms_;
        dt_s = clampFloat(static_cast<float>(dt_ms) / 1000.0f, 0.001f, 0.250f);
    }
    last_update_ms_ = now_ms;
    initialized_ = true;

    // BR-A-01: Wireless link-loss watchdog (150 ms)
    const bool link_expired =
        !has_received_packet || ((now_ms - last_valid_packet_ms) > LINK_TIMEOUT_MS);
    if (link_expired) {
        report.link_loss_hold = true;
        report.safe_angles_deg = last_safe_angles_;
        if (!prev_link_loss_) {
            ++link_loss_count_;
            prev_link_loss_ = true;
        }
        return report;
    }
    prev_link_loss_ = false;

    const float max_delta_deg = MAX_SPEED_DEG_S * dt_s;

    for (std::size_t ch = 0; ch < kDofCount; ++ch) {
        const float current_ma = measured_currents_ma[ch];

        // BR-C-01: Hard overcurrent torque cutoff (800 mA)
        if (current_ma >= MAX_CURRENT_MA) {
            report.torque_cutoff[ch] = true;
            report.safe_angles_deg[ch] = last_safe_angles_[ch];
            ++overcurrent_cutoff_count_;
            continue;
        }

        float req = requested_angles_deg[ch];
        if (!std::isfinite(req)) {
            req = last_safe_angles_[ch];
        }

        // BR-C-01: Hard joint angle clamp [0°, 80°]
        if (req < MIN_ANGLE_DEG || req > MAX_ANGLE_DEG) {
            report.angle_clamped[ch] = true;
            ++angle_clamp_count_;
            req = clampFloat(req, MIN_ANGLE_DEG, MAX_ANGLE_DEG);
        }

        // BR-A-01: Contact flexion halt (500 mA) — prevent further flexion, allow opening
        if (current_ma >= CONTACT_CURRENT_MA && req > last_safe_angles_[ch]) {
            report.contact_halted[ch] = true;
            ++contact_halt_count_;
            req = last_safe_angles_[ch];
        }

        // BR-C-01: Slew-rate limiter (120°/s)
        const float delta = req - last_safe_angles_[ch];
        if (delta > max_delta_deg) {
            req = last_safe_angles_[ch] + max_delta_deg;
            report.slew_limited[ch] = true;
        } else if (delta < -max_delta_deg) {
            req = last_safe_angles_[ch] - max_delta_deg;
            report.slew_limited[ch] = true;
        }

        last_safe_angles_[ch] = req;
        report.safe_angles_deg[ch] = req;
    }

    return report;
}

}  // namespace dexmimic::hand
