from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

ModelKind = Literal["numerical_baseline", "learned_model"]
ArtifactFormat = Literal["builtin", "onnx", "tflite", "json_weights"]
ModelStatus = Literal["candidate", "approved", "released", "rejected", "archived"]
SHA256_REGEX = r"^[0-9a-f]{64}$"


class ModelCreate(BaseModel):
    version_tag: str = Field(..., min_length=2, max_length=32, examples=["v0.5"])
    model_kind: ModelKind = "learned_model"
    architecture: str = Field(..., min_length=2, max_length=64, examples=["mlp_6x32x6_onnx"])
    input_dof_count: int = Field(default=6, ge=1, le=8)
    artifact_format: ArtifactFormat = "onnx"
    artifact_uri: str | None = Field(default=None, max_length=512)
    artifact_sha256: str | None = Field(default=None, pattern=SHA256_REGEX)
    latency_budget_ms: Decimal = Field(default=Decimal("20.00"), gt=0)
    status: ModelStatus = "candidate"
    is_active: bool = False
    training_session_count: int | None = Field(default=None, ge=0)
    description: str | None = None

    @model_validator(mode="after")
    def validate_active_rule(self) -> "ModelCreate":
        if self.is_active and self.status != "released":
            raise ValueError("Only a model with status 'released' can be set as active (BR-I-02)")
        return self


class ModelUpdate(BaseModel):
    architecture: str | None = Field(default=None, min_length=2, max_length=64)
    artifact_uri: str | None = Field(default=None, max_length=512)
    artifact_sha256: str | None = Field(default=None, pattern=SHA256_REGEX)
    latency_budget_ms: Decimal | None = Field(default=None, gt=0)
    status: ModelStatus | None = None
    is_active: bool | None = None
    description: str | None = None


class ModelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_tag: str
    model_kind: str
    architecture: str
    input_dof_count: int
    artifact_format: str
    artifact_uri: str | None
    artifact_sha256: str | None
    latency_budget_ms: Decimal
    status: str
    is_active: bool
    training_session_count: int | None
    description: str | None
    created_by: UUID
    created_at: datetime
    released_at: datetime | None


class ModelTrainRequest(BaseModel):
    version_tag: str = Field(..., min_length=2, max_length=32, examples=["v0.5-candidate"])
    architecture: str = Field(default="ridge_poly2_6dof", min_length=2, max_length=64)
    latency_budget_ms: Decimal = Field(default=Decimal("20.00"), gt=0)
    description: str | None = None


class ModelTrainResponse(BaseModel):
    model: ModelRead
    training_sessions_used: int
    adapter_name: str
    train_frame_count: int | None = None
    train_mae_deg: float | None = None
    train_rmse_deg: float | None = None
    train_r2: float | None = None
    best_lambda: float | None = None
    cv_mae_deg: float | None = None
    inference_latency_ms: float | None = None


class EvaluationCreate(BaseModel):
    candidate_model_id: UUID
    baseline_model_id: UUID
    held_out_session_count: int = Field(..., ge=1)
    candidate_mean_error_deg: Decimal = Field(..., ge=0)
    baseline_mean_error_deg: Decimal = Field(..., ge=0)
    notes: str | None = None

    @model_validator(mode="after")
    def validate_distinct_models(self) -> "EvaluationCreate":
        if self.candidate_model_id == self.baseline_model_id:
            raise ValueError("candidate_model_id and baseline_model_id must be distinct")
        return self


class EvaluationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    candidate_model_id: UUID
    baseline_model_id: UUID
    evaluated_by: UUID
    held_out_session_count: int
    candidate_mean_error_deg: Decimal
    baseline_mean_error_deg: Decimal
    passed_gate: bool
    evaluated_at: datetime
    notes: str | None


class EvaluationRunRequest(BaseModel):
    candidate_model_id: UUID
    baseline_model_id: UUID | None = None
    notes: str | None = None


class ChannelComparisonMetric(BaseModel):
    channel_id: int
    channel_code: str
    candidate_mae_deg: float
    baseline_mae_deg: float
    candidate_rmse_deg: float
    baseline_rmse_deg: float
    candidate_p95_deg: float
    baseline_p95_deg: float


class AutomatedEvaluationResponse(BaseModel):
    evaluation: EvaluationRead
    candidate_status: str
    held_out_frame_count: int
    candidate_rmse_deg: float
    baseline_rmse_deg: float
    candidate_p95_deg: float
    baseline_p95_deg: float
    improvement_deg: float
    paired_t_stat: float
    per_channel: list[ChannelComparisonMetric]


class ModelRollbackRequest(BaseModel):
    target_model_id: UUID | None = None


class OfflinePredictFrame(BaseModel):
    glove_calibrated_norm: list[float] = Field(..., min_length=6, max_length=6)


class OfflinePredictRequest(BaseModel):
    frames: list[OfflinePredictFrame] = Field(..., min_length=1, max_length=500)


class OfflinePredictResultFrame(BaseModel):
    frame_index: int
    candidate_angles_deg: list[float]
    baseline_angles_deg: list[float]
    delta_deg: list[float]


class OfflinePredictResponse(BaseModel):
    model_id: UUID
    version_tag: str
    offline_control_boundary: str = "BR-C-01 (read-only offline simulation; no servo commands)"
    predictions: list[OfflinePredictResultFrame]
