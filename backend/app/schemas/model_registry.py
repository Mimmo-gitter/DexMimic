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
    architecture: str = Field(default="mlp_6x32x6_onnx", min_length=2, max_length=64)
    latency_budget_ms: Decimal = Field(default=Decimal("20.00"), gt=0)
    description: str | None = None


class ModelTrainResponse(BaseModel):
    model: ModelRead
    training_sessions_used: int
    adapter_name: str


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
