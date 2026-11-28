"""Initial DexMimic 3NF PostgreSQL + TimescaleDB schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-27 18:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb;")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")

    # 1. roles
    op.create_table(
        "roles",
        sa.Column("id", sa.SmallInteger(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "name IN ('operator', 'researcher', 'maintainer')",
            name="ck_roles_valid_role_name",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_roles"),
        sa.UniqueConstraint("name", name="uq_roles_name"),
    )

    # 2. users
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("role_id", sa.SmallInteger(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name="fk_users_role_id_roles", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_role_id", "users", ["role_id"])
    op.create_index("ix_users_email", "users", ["email"])

    # 3. glove_devices
    op.create_table(
        "glove_devices",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("device_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "mcu_model",
            sa.String(length=64),
            server_default=sa.text("'Seeed XIAO ESP32C3'"),
            nullable=False,
        ),
        sa.Column(
            "hand_side",
            sa.String(length=8),
            server_default=sa.text("'right'"),
            nullable=False,
        ),
        sa.Column("mac_address", sa.String(length=17), nullable=True),
        sa.Column(
            "firmware_version",
            sa.String(length=32),
            server_default=sa.text("'0.1.0'"),
            nullable=False,
        ),
        sa.Column(
            "power_mode",
            sa.String(length=24),
            server_default=sa.text("'option_a_usbc'"),
            nullable=False,
        ),
        sa.Column(
            "vdd_volts",
            sa.Numeric(precision=5, scale=3),
            server_default=sa.text("3.300"),
            nullable=False,
        ),
        sa.Column(
            "pullup_ohms",
            sa.Numeric(precision=8, scale=1),
            server_default=sa.text("22000.0"),
            nullable=False,
        ),
        sa.Column(
            "adc_gain_fs_volts",
            sa.Numeric(precision=5, scale=3),
            server_default=sa.text("4.096"),
            nullable=False,
        ),
        sa.Column(
            "adc_sample_rate_sps",
            sa.SmallInteger(),
            server_default=sa.text("860"),
            nullable=False,
        ),
        sa.Column(
            "open_fault_volts",
            sa.Numeric(precision=5, scale=3),
            server_default=sa.text("3.150"),
            nullable=False,
        ),
        sa.Column(
            "short_fault_volts",
            sa.Numeric(precision=5, scale=3),
            server_default=sa.text("0.200"),
            nullable=False,
        ),
        sa.Column(
            "rc_filter_cap_nf",
            sa.Numeric(precision=6, scale=1),
            server_default=sa.text("100.0"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("registered_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "hand_side IN ('right', 'left')", name="ck_glove_devices_valid_hand_side"
        ),
        sa.CheckConstraint(
            "power_mode IN ('option_a_usbc', 'option_b_lipo')",
            name="ck_glove_devices_valid_power_mode",
        ),
        sa.CheckConstraint(
            "vdd_volts > 0 AND vdd_volts <= 5.500", name="ck_glove_devices_valid_vdd_volts"
        ),
        sa.CheckConstraint("pullup_ohms > 0", name="ck_glove_devices_valid_pullup_ohms"),
        sa.CheckConstraint(
            "adc_gain_fs_volts IN (6.144, 4.096, 2.048, 1.024, 0.512, 0.256)",
            name="ck_glove_devices_valid_ads1115_gain",
        ),
        sa.CheckConstraint(
            "adc_sample_rate_sps IN (8, 16, 32, 64, 128, 250, 475, 860)",
            name="ck_glove_devices_valid_ads1115_sps",
        ),
        sa.CheckConstraint(
            "open_fault_volts > 0 AND open_fault_volts <= vdd_volts",
            name="ck_glove_devices_valid_open_fault_volts",
        ),
        sa.CheckConstraint(
            "short_fault_volts >= 0 AND short_fault_volts < open_fault_volts",
            name="ck_glove_devices_valid_short_fault_volts",
        ),
        sa.CheckConstraint("rc_filter_cap_nf > 0", name="ck_glove_devices_valid_rc_filter_cap"),
        sa.CheckConstraint(
            "mac_address IS NULL OR mac_address ~ '^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$'",
            name="ck_glove_devices_valid_glove_mac",
        ),
        sa.ForeignKeyConstraint(
            ["registered_by"],
            ["users.id"],
            name="fk_glove_devices_registered_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_glove_devices"),
        sa.UniqueConstraint("device_code", name="uq_glove_devices_device_code"),
        sa.UniqueConstraint("mac_address", name="uq_glove_devices_mac_address"),
    )

    # 4. hand_devices
    op.create_table(
        "hand_devices",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("device_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "mcu_model",
            sa.String(length=64),
            server_default=sa.text("'Waveshare ESP32-S3 16MB'"),
            nullable=False,
        ),
        sa.Column("servo_brand", sa.String(length=24), nullable=False),
        sa.Column("servo_model", sa.String(length=64), nullable=False),
        sa.Column("mac_address", sa.String(length=17), nullable=True),
        sa.Column(
            "firmware_version",
            sa.String(length=32),
            server_default=sa.text("'0.1.0'"),
            nullable=False,
        ),
        sa.Column(
            "wireless_protocol",
            sa.String(length=16),
            server_default=sa.text("'esp_now'"),
            nullable=False,
        ),
        sa.Column(
            "max_angle_deg",
            sa.Numeric(precision=5, scale=2),
            server_default=sa.text("80.00"),
            nullable=False,
        ),
        sa.Column(
            "max_speed_deg_s",
            sa.Numeric(precision=6, scale=2),
            server_default=sa.text("120.00"),
            nullable=False,
        ),
        sa.Column(
            "max_current_ma",
            sa.Numeric(precision=7, scale=2),
            server_default=sa.text("800.00"),
            nullable=False,
        ),
        sa.Column(
            "contact_current_threshold_ma",
            sa.Numeric(precision=7, scale=2),
            server_default=sa.text("500.00"),
            nullable=False,
        ),
        sa.Column(
            "link_loss_timeout_ms",
            sa.Integer(),
            server_default=sa.text("150"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("registered_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "servo_brand IN ('feetech', 'dynamixel')", name="ck_hand_devices_valid_servo_brand"
        ),
        sa.CheckConstraint(
            "wireless_protocol IN ('esp_now', 'ble')",
            name="ck_hand_devices_valid_wireless_protocol",
        ),
        sa.CheckConstraint(
            "max_angle_deg > 0 AND max_angle_deg <= 180.00",
            name="ck_hand_devices_valid_max_angle_deg",
        ),
        sa.CheckConstraint("max_speed_deg_s > 0", name="ck_hand_devices_valid_max_speed_deg_s"),
        sa.CheckConstraint("max_current_ma > 0", name="ck_hand_devices_valid_max_current_ma"),
        sa.CheckConstraint(
            "contact_current_threshold_ma > 0 AND contact_current_threshold_ma <= max_current_ma",
            name="ck_hand_devices_valid_contact_current",
        ),
        sa.CheckConstraint(
            "link_loss_timeout_ms > 0", name="ck_hand_devices_valid_link_loss_timeout"
        ),
        sa.CheckConstraint(
            "mac_address IS NULL OR mac_address ~ '^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$'",
            name="ck_hand_devices_valid_hand_mac",
        ),
        sa.ForeignKeyConstraint(
            ["registered_by"],
            ["users.id"],
            name="fk_hand_devices_registered_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_hand_devices"),
        sa.UniqueConstraint("device_code", name="uq_hand_devices_device_code"),
        sa.UniqueConstraint("mac_address", name="uq_hand_devices_mac_address"),
    )

    # 5. dof_channels
    op.create_table(
        "dof_channels",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("display_name", sa.String(length=64), nullable=False),
        sa.Column("anatomical_joint", sa.String(length=64), nullable=False),
        sa.Column("adc_i2c_address", sa.String(length=4), nullable=False),
        sa.Column("adc_pin", sa.SmallInteger(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint("id BETWEEN 1 AND 8", name="ck_dof_channels_valid_channel_id"),
        sa.CheckConstraint(
            "adc_i2c_address IN ('0x48', '0x49')", name="ck_dof_channels_valid_i2c_address"
        ),
        sa.CheckConstraint("adc_pin BETWEEN 0 AND 3", name="ck_dof_channels_valid_adc_pin"),
        sa.PrimaryKeyConstraint("id", name="pk_dof_channels"),
        sa.UniqueConstraint("code", name="uq_dof_channels_code"),
        sa.UniqueConstraint("adc_i2c_address", "adc_pin", name="uq_dof_adc_address_pin"),
    )

    # 6. calibration_profiles
    op.create_table(
        "calibration_profiles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("operator_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("glove_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("profile_name", sa.String(length=120), nullable=False),
        sa.Column("calibration_version", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "calibrated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "calibration_version >= 1", name="ck_calibration_profiles_valid_calibration_version"
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["users.id"],
            name="fk_calibration_profiles_operator_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["glove_id"],
            ["glove_devices.id"],
            name="fk_calibration_profiles_glove_id_glove_devices",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_calibration_profiles"),
        sa.UniqueConstraint(
            "operator_id",
            "glove_id",
            "calibration_version",
            name="uq_calibration_operator_glove_version",
        ),
    )
    op.create_index("ix_calibration_profiles_operator_id", "calibration_profiles", ["operator_id"])
    op.create_index("ix_calibration_profiles_glove_id", "calibration_profiles", ["glove_id"])

    # 7. calibration_channel_params
    op.create_table(
        "calibration_channel_params",
        sa.Column("calibration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel_id", sa.SmallInteger(), nullable=False),
        sa.Column("flat_adc_raw", sa.SmallInteger(), nullable=False),
        sa.Column("bent_adc_raw", sa.SmallInteger(), nullable=False),
        sa.Column(
            "min_angle_deg",
            sa.Numeric(precision=5, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "max_angle_deg",
            sa.Numeric(precision=5, scale=2),
            server_default=sa.text("80.00"),
            nullable=False,
        ),
        sa.Column(
            "smoothing_alpha",
            sa.Numeric(precision=4, scale=3),
            server_default=sa.text("0.250"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "flat_adc_raw > 0 AND flat_adc_raw < 32767",
            name="ck_calibration_channel_params_valid_flat_adc_raw",
        ),
        sa.CheckConstraint(
            "bent_adc_raw > flat_adc_raw AND bent_adc_raw < 32767",
            name="ck_calibration_channel_params_valid_monotonic_bent_adc_raw",
        ),
        sa.CheckConstraint(
            "min_angle_deg >= 0.00", name="ck_calibration_channel_params_valid_min_angle_deg"
        ),
        sa.CheckConstraint(
            "max_angle_deg > min_angle_deg AND max_angle_deg <= 180.00",
            name="ck_calibration_channel_params_valid_max_angle_range",
        ),
        sa.CheckConstraint(
            "smoothing_alpha > 0 AND smoothing_alpha <= 1.000",
            name="ck_calibration_channel_params_valid_smoothing_alpha",
        ),
        sa.ForeignKeyConstraint(
            ["calibration_id"],
            ["calibration_profiles.id"],
            name="fk_cal_channel_params_calibration_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id"],
            ["dof_channels.id"],
            name="fk_cal_channel_params_channel_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "calibration_id", "channel_id", name="pk_calibration_channel_params"
        ),
    )

    # 8. translation_models
    op.create_table(
        "translation_models",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("version_tag", sa.String(length=32), nullable=False),
        sa.Column("model_kind", sa.String(length=24), nullable=False),
        sa.Column("architecture", sa.String(length=64), nullable=False),
        sa.Column(
            "input_dof_count",
            sa.SmallInteger(),
            server_default=sa.text("6"),
            nullable=False,
        ),
        sa.Column("artifact_format", sa.String(length=24), nullable=False),
        sa.Column("artifact_uri", sa.String(length=512), nullable=True),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=True),
        sa.Column(
            "latency_budget_ms",
            sa.Numeric(precision=6, scale=2),
            server_default=sa.text("20.00"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'candidate'"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("training_session_count", sa.Integer(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "model_kind IN ('numerical_baseline', 'learned_model')",
            name="ck_translation_models_valid_model_kind",
        ),
        sa.CheckConstraint(
            "input_dof_count BETWEEN 1 AND 8",
            name="ck_translation_models_valid_input_dof_count",
        ),
        sa.CheckConstraint(
            "artifact_format IN ('builtin', 'onnx', 'tflite', 'json_weights')",
            name="ck_translation_models_valid_artifact_format",
        ),
        sa.CheckConstraint(
            "artifact_sha256 IS NULL OR artifact_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_translation_models_valid_artifact_sha256",
        ),
        sa.CheckConstraint(
            "latency_budget_ms > 0", name="ck_translation_models_valid_latency_budget_ms"
        ),
        sa.CheckConstraint(
            "status IN ('candidate', 'approved', 'released', 'rejected', 'archived')",
            name="ck_translation_models_valid_model_status",
        ),
        sa.CheckConstraint(
            "status <> 'released' OR released_at IS NOT NULL",
            name="ck_translation_models_released_requires_timestamp",
        ),
        sa.CheckConstraint(
            "NOT is_active OR status = 'released'",
            name="ck_translation_models_active_must_be_released",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_translation_models_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_translation_models"),
        sa.UniqueConstraint("version_tag", name="uq_translation_models_version_tag"),
    )
    op.create_index(
        "uq_single_active_model",
        "translation_models",
        ["is_active"],
        unique=True,
        postgresql_where=sa.text("is_active IS TRUE"),
    )

    # 9. demonstration_sessions
    op.create_table(
        "demonstration_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("operator_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("glove_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("hand_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("calibration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("model_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column(
            "sampling_rate_hz",
            sa.SmallInteger(),
            server_default=sa.text("50"),
            nullable=False,
        ),
        sa.Column(
            "dataset_split",
            sa.String(length=16),
            server_default=sa.text("'unassigned'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'valid'"),
            nullable=False,
        ),
        sa.Column("exclusion_reason", sa.String(length=32), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sampling_rate_hz BETWEEN 1 AND 860",
            name="ck_demonstration_sessions_valid_sampling_rate_hz",
        ),
        sa.CheckConstraint(
            "dataset_split IN ('unassigned', 'train', 'held_out')",
            name="ck_demonstration_sessions_valid_dataset_split",
        ),
        sa.CheckConstraint(
            "status IN ('valid', 'failed_excluded')",
            name="ck_demonstration_sessions_valid_session_status",
        ),
        sa.CheckConstraint(
            "(status = 'valid' AND exclusion_reason IS NULL) OR "
            "(status = 'failed_excluded' AND exclusion_reason IN "
            "('operator_flagged', 'replay_error_exceeded', 'hardware_fault'))",
            name="ck_demonstration_sessions_br_i_01_exclusion_consistency",
        ),
        sa.CheckConstraint(
            "ended_at > started_at",
            name="ck_demonstration_sessions_valid_session_time_window",
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["users.id"],
            name="fk_demonstration_sessions_operator_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["glove_id"],
            ["glove_devices.id"],
            name="fk_demonstration_sessions_glove_id_glove_devices",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["hand_id"],
            ["hand_devices.id"],
            name="fk_demonstration_sessions_hand_id_hand_devices",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["calibration_id"],
            ["calibration_profiles.id"],
            name="fk_demonstration_sessions_calibration_id_calibration_profiles",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["translation_models.id"],
            name="fk_demonstration_sessions_model_id_translation_models",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_demonstration_sessions"),
    )
    op.create_index(
        "ix_demonstration_sessions_operator_id", "demonstration_sessions", ["operator_id"]
    )
    op.create_index("ix_demonstration_sessions_model_id", "demonstration_sessions", ["model_id"])
    op.create_index("ix_demonstration_sessions_status", "demonstration_sessions", ["status"])

    # 10. telemetry_samples (TimescaleDB Hypertable)
    op.create_table(
        "telemetry_samples",
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel_id", sa.SmallInteger(), nullable=False),
        sa.Column("glove_adc_raw", sa.SmallInteger(), nullable=False),
        sa.Column("glove_calibrated_norm", sa.Float(), nullable=False),
        sa.Column("target_angle_deg", sa.Float(), nullable=False),
        sa.Column("actual_angle_deg", sa.Float(), nullable=False),
        sa.Column("servo_current_ma", sa.Float(), nullable=False),
        sa.Column("servo_load_pct", sa.Float(), nullable=False),
        sa.CheckConstraint(
            "glove_adc_raw BETWEEN 0 AND 32767",
            name="ck_telemetry_samples_valid_glove_adc_raw",
        ),
        sa.CheckConstraint(
            "glove_calibrated_norm >= 0.0 AND glove_calibrated_norm <= 1.0",
            name="ck_telemetry_samples_valid_glove_calibrated_norm",
        ),
        sa.CheckConstraint(
            "target_angle_deg >= 0.0 AND target_angle_deg <= 180.0",
            name="ck_telemetry_samples_valid_target_angle_deg",
        ),
        sa.CheckConstraint(
            "actual_angle_deg >= 0.0 AND actual_angle_deg <= 180.0",
            name="ck_telemetry_samples_valid_actual_angle_deg",
        ),
        sa.CheckConstraint(
            "servo_current_ma >= 0.0", name="ck_telemetry_samples_valid_servo_current_ma"
        ),
        sa.CheckConstraint(
            "servo_load_pct >= -100.0 AND servo_load_pct <= 100.0",
            name="ck_telemetry_samples_valid_servo_load_pct",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["demonstration_sessions.id"],
            name="fk_telemetry_samples_session_id_demonstration_sessions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id"],
            ["dof_channels.id"],
            name="fk_telemetry_samples_channel_id_dof_channels",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "recorded_at", "session_id", "channel_id", name="pk_telemetry_samples"
        ),
    )
    op.execute(
        "SELECT create_hypertable("
        "'telemetry_samples', "
        "by_range('recorded_at', INTERVAL '7 days'), "
        "if_not_exists => TRUE);"
    )
    op.create_index(
        "ix_telemetry_session_channel_time",
        "telemetry_samples",
        ["session_id", "channel_id", "recorded_at"],
    )

    # 11. session_events
    op.create_table(
        "session_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel_id", sa.SmallInteger(), nullable=True),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("measured_value", sa.Float(), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "event_type IN ('fallback_interval', 'wireless_drop', 'contact_halt', "
            "'angle_clamped', 'sensor_open_circuit', 'sensor_short_fault')",
            name="ck_session_events_valid_event_type",
        ),
        sa.CheckConstraint(
            "resolved_at IS NULL OR resolved_at >= occurred_at",
            name="ck_session_events_valid_event_resolution_time",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["demonstration_sessions.id"],
            name="fk_session_events_session_id_demonstration_sessions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id"],
            ["dof_channels.id"],
            name="fk_session_events_channel_id_dof_channels",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_session_events"),
    )
    op.create_index(
        "ix_session_events_session_time",
        "session_events",
        ["session_id", "occurred_at"],
    )

    # 12. model_evaluations
    op.create_table(
        "model_evaluations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("candidate_model_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("baseline_model_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evaluated_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("held_out_session_count", sa.Integer(), nullable=False),
        sa.Column("candidate_mean_error_deg", sa.Numeric(precision=6, scale=3), nullable=False),
        sa.Column("baseline_mean_error_deg", sa.Numeric(precision=6, scale=3), nullable=False),
        sa.Column("passed_gate", sa.Boolean(), nullable=False),
        sa.Column(
            "evaluated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "candidate_model_id <> baseline_model_id",
            name="ck_model_evaluations_distinct_candidate_and_baseline",
        ),
        sa.CheckConstraint(
            "held_out_session_count >= 1", name="ck_model_evaluations_valid_held_out_count"
        ),
        sa.CheckConstraint(
            "candidate_mean_error_deg >= 0", name="ck_model_evaluations_valid_candidate_error"
        ),
        sa.CheckConstraint(
            "baseline_mean_error_deg >= 0", name="ck_model_evaluations_valid_baseline_error"
        ),
        sa.CheckConstraint(
            "passed_gate = (candidate_mean_error_deg <= baseline_mean_error_deg)",
            name="ck_model_evaluations_br_i_02_release_gate_consistency",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_model_id"],
            ["translation_models.id"],
            name="fk_model_evaluations_candidate_model_id_translation_models",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["baseline_model_id"],
            ["translation_models.id"],
            name="fk_model_evaluations_baseline_model_id_translation_models",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["evaluated_by"],
            ["users.id"],
            name="fk_model_evaluations_evaluated_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_model_evaluations"),
    )
    op.create_index(
        "ix_model_evaluations_candidate_model_id",
        "model_evaluations",
        ["candidate_model_id"],
    )

    # 13. episode_summaries
    op.create_table(
        "episode_summaries",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("llm_provider", sa.String(length=64), nullable=False),
        sa.Column("llm_model_name", sa.String(length=64), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("generated_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["demonstration_sessions.id"],
            name="fk_episode_summaries_session_id_demonstration_sessions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["generated_by"],
            ["users.id"],
            name="fk_episode_summaries_generated_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_episode_summaries"),
        sa.UniqueConstraint("session_id", name="uq_episode_summaries_session_id"),
    )

    # Read-only SQL view preserving 3NF (zero derived metrics stored in base tables)
    op.execute(
        """
        CREATE VIEW session_replay_metrics AS
        SELECT
            session_id,
            COUNT(*)::BIGINT AS sample_count,
            ROUND(AVG(ABS(target_angle_deg - actual_angle_deg))::NUMERIC, 4)
                AS mean_replay_error_deg,
            ROUND(MAX(ABS(target_angle_deg - actual_angle_deg))::NUMERIC, 4)
                AS max_replay_error_deg,
            ROUND(AVG(servo_current_ma)::NUMERIC, 2) AS mean_servo_current_ma
        FROM telemetry_samples
        GROUP BY session_id;
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS session_replay_metrics;")
    op.drop_table("episode_summaries")
    op.drop_table("model_evaluations")
    op.drop_table("session_events")
    op.drop_table("telemetry_samples")
    op.drop_table("demonstration_sessions")
    op.drop_index("uq_single_active_model", table_name="translation_models")
    op.drop_table("translation_models")
    op.drop_table("calibration_channel_params")
    op.drop_table("calibration_profiles")
    op.drop_table("dof_channels")
    op.drop_table("hand_devices")
    op.drop_table("glove_devices")
    op.drop_table("users")
    op.drop_table("roles")
