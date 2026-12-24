#pragma once

#include <Arduino.h>
#include <array>
#include <cstdint>

#include "baseline_translator.h"
#include "dexmimic_protocol.h"

namespace dexmimic::hand {

enum class ModelFamily : uint8_t {
    None = 0,
    RidgePoly2 = 1,  // 12-feature -> 91-basis degree-2 polynomial -> 6 DoF
    MlpTanh = 2,     // 12 -> 32 (tanh) -> 6 DoF
};

struct InferenceResult {
    std::array<float, kDofCount> angles_deg{};
    float latency_ms = 0.0f;
    bool used_fallback = false;
    bool budget_exceeded = false;
};

/**
 * Offline edge inference runtime for `dexmimic.weights.v1` JSON artifacts.
 *
 * Parity with backend/app/services/ml/trainer.py:
 *   - 12-element temporal input vector: [u(t), u(t) - u(t-1)]
 *   - Standardizer: x_scaled = (x - scaler_mean) / scaler_std
 *   - `ridge_poly2`: [1, x_i, x_i^2, x_i*x_j (i<j)] (91 basis terms) * W(91x6)
 *   - `mlp`: tanh(x_scaled * W1(12xH) + b1(H)) * W2(Hx6) + b2(6)
 *   - Output clipped to [0, 180] before immutable SafetyLayer BR-C-01 clamp [0, 80]
 *   - Strict 20 ms latency watchdog triggering BR-A-02 fallback to BaselineTranslator
 */
class EdgeInferenceEngine {
public:
    static constexpr std::size_t kMaxHiddenDim = 32U;

    explicit EdgeInferenceEngine(float latency_budget_ms = LATENCY_BUDGET_MS);

    bool loadWeightsFromJson(const String& json_payload, String& out_error);
    void unloadModel();
    void resetTemporalState();

    void setLatencyBudgetMs(float budget_ms);
    // Test hook to simulate runtime stall (>20 ms) and prove BR-A-02 fallback.
    void setSimulatedStallMs(uint32_t stall_ms) { simulated_stall_ms_ = stall_ms; }

    InferenceResult predict(
        const std::array<float, kDofCount>& norm_pose,
        BaselineTranslator& baseline
    );

    ModelFamily modelFamily() const { return family_; }
    bool hasLoadedModel() const { return family_ != ModelFamily::None; }
    uint32_t fallbackCount() const { return fallback_count_; }
    float lastLatencyMs() const { return last_latency_ms_; }

private:
    void buildFeatures(
        const std::array<float, kDofCount>& norm_pose,
        std::array<float, kTemporalFeatureCount>& out_x_scaled
    );

    std::array<float, kDofCount> evalRidgePoly2(
        const std::array<float, kTemporalFeatureCount>& x_scaled
    ) const;

    std::array<float, kDofCount> evalMlp(
        const std::array<float, kTemporalFeatureCount>& x_scaled
    ) const;

    ModelFamily family_ = ModelFamily::None;
    float latency_budget_ms_ = LATENCY_BUDGET_MS;
    uint32_t simulated_stall_ms_ = 0U;
    uint32_t fallback_count_ = 0U;
    float last_latency_ms_ = 0.0f;

    bool has_prev_u_ = false;
    std::array<float, kDofCount> prev_u_{};

    // Standardizer parameters
    std::array<float, kTemporalFeatureCount> scaler_mean_{};
    std::array<float, kTemporalFeatureCount> scaler_std_{};

    // Ridge Poly-2 parameters (91 x 6)
    std::array<std::array<float, kDofCount>, kPoly2BasisCount> ridge_weights_{};

    // MLP parameters (12 -> H -> 6, tanh activation)
    std::size_t mlp_hidden_dim_ = 0U;
    std::array<std::array<float, kMaxHiddenDim>, kTemporalFeatureCount> mlp_w1_{};
    std::array<float, kMaxHiddenDim> mlp_b1_{};
    std::array<std::array<float, kDofCount>, kMaxHiddenDim> mlp_w2_{};
    std::array<float, kDofCount> mlp_b2_{};
};

}  // namespace dexmimic::hand
