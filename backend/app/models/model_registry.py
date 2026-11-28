from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TranslationModel(Base):
    """Numerical baseline or learned glove-to-hand translation model (MF-3, MF-4, MF-8)."""

    __tablename__ = "translation_models"
    __table_args__ = (
        CheckConstraint(
            "model_kind IN ('numerical_baseline', 'learned_model')",
            name="valid_model_kind",
        ),
        CheckConstraint("input_dof_count BETWEEN 1 AND 8", name="valid_input_dof_count"),
        CheckConstraint(
            "artifact_format IN ('builtin', 'onnx', 'tflite', 'json_weights')",
            name="valid_artifact_format",
        ),
        CheckConstraint(
            "artifact_sha256 IS NULL OR artifact_sha256 ~ '^[0-9a-f]{64}$'",
            name="valid_artifact_sha256",
        ),
        CheckConstraint("latency_budget_ms > 0", name="valid_latency_budget_ms"),
        CheckConstraint(
            "status IN ('candidate', 'approved', 'released', 'rejected', 'archived')",
            name="valid_model_status",
        ),
        CheckConstraint(
            "status <> 'released' OR released_at IS NOT NULL",
            name="released_requires_timestamp",
        ),
        CheckConstraint(
            "NOT is_active OR status = 'released'",
            name="active_must_be_released",
        ),
        Index(
            "uq_single_active_model",
            "is_active",
            unique=True,
            postgresql_where=text("is_active IS TRUE"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    version_tag: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    model_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    architecture: Mapped[str] = mapped_column(String(64), nullable=False)
    input_dof_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=6)
    artifact_format: Mapped[str] = mapped_column(String(24), nullable=False)
    artifact_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    artifact_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latency_budget_ms: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("20.00")
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="candidate")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    training_session_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ModelEvaluation(Base):
    """Held-out evaluation comparing a candidate model against the numerical baseline (BR-I-02)."""

    __tablename__ = "model_evaluations"
    __table_args__ = (
        CheckConstraint(
            "candidate_model_id <> baseline_model_id",
            name="distinct_candidate_and_baseline",
        ),
        CheckConstraint("held_out_session_count >= 1", name="valid_held_out_count"),
        CheckConstraint("candidate_mean_error_deg >= 0", name="valid_candidate_error"),
        CheckConstraint("baseline_mean_error_deg >= 0", name="valid_baseline_error"),
        CheckConstraint(
            "passed_gate = (candidate_mean_error_deg <= baseline_mean_error_deg)",
            name="br_i_02_release_gate_consistency",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    candidate_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("translation_models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    baseline_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("translation_models.id", ondelete="RESTRICT"),
        nullable=False,
    )
    evaluated_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    held_out_session_count: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_mean_error_deg: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    baseline_mean_error_deg: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    passed_gate: Mapped[bool] = mapped_column(Boolean, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
