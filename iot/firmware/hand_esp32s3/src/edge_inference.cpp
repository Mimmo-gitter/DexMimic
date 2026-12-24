#include "edge_inference.h"

#include <ArduinoJson.h>
#include <cmath>
#include <cstring>

namespace dexmimic::hand {

EdgeInferenceEngine::EdgeInferenceEngine(float latency_budget_ms)
    : latency_budget_ms_(clampFloat(latency_budget_ms, 1.0f, LATENCY_BUDGET_MS)) {
    scaler_std_.fill(1.0f);
}

void EdgeInferenceEngine::setLatencyBudgetMs(float budget_ms) {
    latency_budget_ms_ = clampFloat(budget_ms, 1.0f, LATENCY_BUDGET_MS);
}

void EdgeInferenceEngine::unloadModel() {
    family_ = ModelFamily::None;
    mlp_hidden_dim_ = 0U;
    resetTemporalState();
}

void EdgeInferenceEngine::resetTemporalState() {
    has_prev_u_ = false;
    prev_u_.fill(0.0f);
}

bool EdgeInferenceEngine::loadWeightsFromJson(const String& json_payload, String& out_error) {
    JsonDocument doc;
    const DeserializationError err = deserializeJson(doc, json_payload);
    if (err) {
        out_error = String("invalid_json: ") + err.c_str();
        return false;
    }

    const char* schema = doc["schema_version"] | "";
    if (std::strcmp(schema, kWeightsSchemaVersion) != 0) {
        out_error = "unsupported schema_version (expected dexmimic.weights.v1)";
        return false;
    }

    const int in_dim = doc["input_dim"] | 0;
    const int out_dim = doc["output_dim"] | 0;
    if (in_dim != static_cast<int>(kTemporalFeatureCount) ||
        out_dim != static_cast<int>(kDofCount)) {
        out_error = "expected input_dim=12 and output_dim=6";
        return false;
    }

    JsonArray mean_arr = doc["scaler_mean"].as<JsonArray>();
    JsonArray std_arr = doc["scaler_std"].as<JsonArray>();
    if (mean_arr.size() != kTemporalFeatureCount || std_arr.size() != kTemporalFeatureCount) {
        out_error = "scaler_mean/scaler_std must have length 12";
        return false;
    }

    std::array<float, kTemporalFeatureCount> next_mean{};
    std::array<float, kTemporalFeatureCount> next_std{};
    for (std::size_t i = 0; i < kTemporalFeatureCount; ++i) {
        next_mean[i] = mean_arr[i].as<float>();
        const float s = std_arr[i].as<float>();
        next_std[i] = (std::fabs(s) < 1e-6f) ? 1.0f : s;
    }

    const char* model_family = doc["model_family"] | "";
    JsonObject params = doc["parameters"].as<JsonObject>();
    if (params.isNull()) {
        out_error = "missing parameters object";
        return false;
    }

    if (std::strcmp(model_family, "ridge_poly2") == 0) {
        JsonArray weights = params["weights"].as<JsonArray>();
        if (weights.size() != kPoly2BasisCount) {
            out_error = "ridge_poly2 weights must have 91 rows";
            return false;
        }
        for (std::size_t r = 0; r < kPoly2BasisCount; ++r) {
            JsonArray row = weights[r].as<JsonArray>();
            if (row.size() != kDofCount) {
                out_error = "ridge_poly2 weight row must have 6 columns";
                return false;
            }
            for (std::size_t c = 0; c < kDofCount; ++c) {
                ridge_weights_[r][c] = row[c].as<float>();
            }
        }
        scaler_mean_ = next_mean;
        scaler_std_ = next_std;
        family_ = ModelFamily::RidgePoly2;
        resetTemporalState();
        return true;
    }

    if (std::strcmp(model_family, "mlp") == 0) {
        const std::size_t hidden = static_cast<std::size_t>(params["hidden_dim"] | 0);
        if (hidden == 0U || hidden > kMaxHiddenDim) {
            out_error = "mlp hidden_dim must be in [1, 32]";
            return false;
        }
        JsonArray w1 = params["w1"].as<JsonArray>();
        JsonArray b1 = params["b1"].as<JsonArray>();
        JsonArray w2 = params["w2"].as<JsonArray>();
        JsonArray b2 = params["b2"].as<JsonArray>();
        if (w1.size() != kTemporalFeatureCount || b1.size() != hidden ||
            w2.size() != hidden || b2.size() != kDofCount) {
            out_error = "mlp parameter tensor shapes mismatch";
            return false;
        }

        for (std::size_t i = 0; i < kTemporalFeatureCount; ++i) {
            JsonArray row = w1[i].as<JsonArray>();
            if (row.size() != hidden) {
                out_error = "mlp w1 row length mismatch";
                return false;
            }
            for (std::size_t h = 0; h < hidden; ++h) {
                mlp_w1_[i][h] = row[h].as<float>();
            }
        }
        for (std::size_t h = 0; h < hidden; ++h) {
            mlp_b1_[h] = b1[h].as<float>();
            JsonArray row = w2[h].as<JsonArray>();
            if (row.size() != kDofCount) {
                out_error = "mlp w2 row length mismatch";
                return false;
            }
            for (std::size_t c = 0; c < kDofCount; ++c) {
                mlp_w2_[h][c] = row[c].as<float>();
            }
        }
        for (std::size_t c = 0; c < kDofCount; ++c) {
            mlp_b2_[c] = b2[c].as<float>();
        }

        mlp_hidden_dim_ = hidden;
        scaler_mean_ = next_mean;
        scaler_std_ = next_std;
        family_ = ModelFamily::MlpTanh;
        resetTemporalState();
        return true;
    }

    out_error = "unsupported model_family (expected ridge_poly2 or mlp)";
    return false;
}

void EdgeInferenceEngine::buildFeatures(
    const std::array<float, kDofCount>& norm_pose,
    std::array<float, kTemporalFeatureCount>& out_x_scaled
) {
    for (std::size_t i = 0; i < kDofCount; ++i) {
        const float u = clampFloat(norm_pose[i], 0.0f, 1.0f);
        const float du = has_prev_u_ ? (u - prev_u_[i]) : 0.0f;
        prev_u_[i] = u;

        out_x_scaled[i] = (u - scaler_mean_[i]) / scaler_std_[i];
        out_x_scaled[kDofCount + i] =
            (du - scaler_mean_[kDofCount + i]) / scaler_std_[kDofCount + i];
    }
    has_prev_u_ = true;
}

std::array<float, kDofCount> EdgeInferenceEngine::evalRidgePoly2(
    const std::array<float, kTemporalFeatureCount>& x_scaled
) const {
    // Basis ordering matches backend/app/services/ml/trainer.py::_expand_poly2:
    //   [1, x_0..x_11, x_0^2..x_11^2, x_i*x_j for 0 <= i < j < 12] -> 91 terms
    std::array<float, kPoly2BasisCount> phi{};
    std::size_t idx = 0U;
    phi[idx++] = 1.0f;
    for (std::size_t i = 0; i < kTemporalFeatureCount; ++i) {
        phi[idx++] = x_scaled[i];
    }
    for (std::size_t i = 0; i < kTemporalFeatureCount; ++i) {
        phi[idx++] = x_scaled[i] * x_scaled[i];
    }
    for (std::size_t i = 0; i < kTemporalFeatureCount; ++i) {
        for (std::size_t j = i + 1U; j < kTemporalFeatureCount; ++j) {
            phi[idx++] = x_scaled[i] * x_scaled[j];
        }
    }

    std::array<float, kDofCount> preds{};
    for (std::size_t c = 0; c < kDofCount; ++c) {
        float acc = 0.0f;
        for (std::size_t b = 0; b < kPoly2BasisCount; ++b) {
            acc += phi[b] * ridge_weights_[b][c];
        }
        preds[c] = clampFloat(acc, MIN_ANGLE_DEG, MODEL_RAW_MAX_ANGLE_DEG);
    }
    return preds;
}

std::array<float, kDofCount> EdgeInferenceEngine::evalMlp(
    const std::array<float, kTemporalFeatureCount>& x_scaled
) const {
    std::array<float, kMaxHiddenDim> h1{};
    for (std::size_t h = 0; h < mlp_hidden_dim_; ++h) {
        float z = mlp_b1_[h];
        for (std::size_t i = 0; i < kTemporalFeatureCount; ++i) {
            z += x_scaled[i] * mlp_w1_[i][h];
        }
        h1[h] = std::tanh(z);
    }

    std::array<float, kDofCount> preds{};
    for (std::size_t c = 0; c < kDofCount; ++c) {
        float y = mlp_b2_[c];
        for (std::size_t h = 0; h < mlp_hidden_dim_; ++h) {
            y += h1[h] * mlp_w2_[h][c];
        }
        preds[c] = clampFloat(y, MIN_ANGLE_DEG, MODEL_RAW_MAX_ANGLE_DEG);
    }
    return preds;
}

InferenceResult EdgeInferenceEngine::predict(
    const std::array<float, kDofCount>& norm_pose,
    BaselineTranslator& baseline
) {
    InferenceResult res{};

    if (family_ == ModelFamily::None) {
        res.angles_deg = baseline.predictAngles(norm_pose, false);
        res.used_fallback = true;
        res.latency_ms = 0.0f;
        last_latency_ms_ = 0.0f;
        return res;
    }

    const uint32_t t0_us = micros();

    if (simulated_stall_ms_ > 0U) {
        delay(simulated_stall_ms_);
    }

    std::array<float, kTemporalFeatureCount> x_scaled{};
    buildFeatures(norm_pose, x_scaled);

    const std::array<float, kDofCount> model_angles =
        (family_ == ModelFamily::RidgePoly2) ? evalRidgePoly2(x_scaled) : evalMlp(x_scaled);

    const uint32_t elapsed_us = micros() - t0_us;
    const float elapsed_ms = static_cast<float>(elapsed_us) / 1000.0f;
    last_latency_ms_ = elapsed_ms;
    res.latency_ms = elapsed_ms;

    // Strict BR-A-02 latency-budget watchdog (20 ms)
    bool finite_ok = true;
    for (float a : model_angles) {
        if (!std::isfinite(a)) {
            finite_ok = false;
            break;
        }
    }

    if (!finite_ok || elapsed_ms > latency_budget_ms_) {
        res.angles_deg = baseline.predictAngles(norm_pose, false);
        res.used_fallback = true;
        res.budget_exceeded = elapsed_ms > latency_budget_ms_;
        ++fallback_count_;
        return res;
    }

    res.angles_deg = model_angles;
    res.used_fallback = false;
    res.budget_exceeded = false;
    return res;
}

}  // namespace dexmimic::hand
