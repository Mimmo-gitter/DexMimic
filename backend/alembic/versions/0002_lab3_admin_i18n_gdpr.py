"""Lab 3 administration, localization/i18n, GDPR, and X.509 PKI tables.

Revision ID: 0002_lab3_admin_i18n_gdpr
Revises: 0001_initial_schema
Create Date: 2026-12-04 23:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002_lab3_admin_i18n_gdpr"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_SETTINGS = [
    (
        "replay_error_tolerance_deg",
        "10.0",
        "float",
        "BR-I-01 maximum allowable mean replay error (deg) before auto-exclusion.",
    ),
    (
        "hardware_fault_exclusion_threshold",
        "5",
        "int",
        "Critical electrical fault sample threshold per session for hardware_fault exclusion.",
    ),
    (
        "drift_warning_pct",
        "5.0",
        "float",
        "Relative flex resistance drift (%) threshold triggering recalibration warning.",
    ),
    (
        "drift_critical_pct",
        "15.0",
        "float",
        "Relative flex resistance drift (%) threshold indicating sensor degradation.",
    ),
    (
        "default_train_split_ratio",
        "0.80",
        "float",
        "Fraction of unassigned valid sessions routed to train split during auto-split.",
    ),
    (
        "default_locale",
        "uk-UA",
        "str",
        "Default UI/API localization tag (uk-UA or en-US).",
    ),
    (
        "default_timezone",
        "Europe/Kyiv",
        "str",
        "Default IANA timezone used alongside UTC timestamps.",
    ),
    (
        "default_unit_system",
        "metric",
        "str",
        "Default physical measurement unit system (metric or imperial).",
    ),
    (
        "backup_retention_count",
        "10",
        "int",
        "Target number of recent compressed backup snapshots to retain.",
    ),
]


def upgrade() -> None:
    # 1. Extend users with i18n preferences and GDPR consent/anonymization metadata
    op.add_column(
        "users",
        sa.Column(
            "preferred_locale",
            sa.String(length=10),
            server_default=sa.text("'uk-UA'"),
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "preferred_timezone",
            sa.String(length=64),
            server_default=sa.text("'Europe/Kyiv'"),
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "preferred_unit_system",
            sa.String(length=16),
            server_default=sa.text("'metric'"),
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column("gdpr_consent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("gdpr_consent_version", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("anonymized_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "valid_user_locale",
        "users",
        "preferred_locale IN ('uk-UA', 'en-US')",
    )
    op.create_check_constraint(
        "valid_user_unit_system",
        "users",
        "preferred_unit_system IN ('metric', 'imperial')",
    )

    # 2. system_settings
    op.create_table(
        "system_settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.String(length=256), nullable=False),
        sa.Column("value_type", sa.String(length=16), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "value_type IN ('float', 'int', 'bool', 'str')",
            name="valid_setting_value_type",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name="fk_system_settings_updated_by_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("key", name="pk_system_settings"),
    )

    settings_table = sa.table(
        "system_settings",
        sa.column("key", sa.String),
        sa.column("value", sa.String),
        sa.column("value_type", sa.String),
        sa.column("description", sa.Text),
    )
    op.bulk_insert(
        settings_table,
        [
            {"key": k, "value": v, "value_type": vt, "description": d}
            for k, v, vt, d in DEFAULT_SETTINGS
        ],
    )

    # 3. audit_logs
    op.create_table(
        "audit_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'success'"),
            nullable=False,
        ),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("status IN ('success', 'failure')", name="valid_audit_status"),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name="fk_audit_logs_actor_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])
    op.create_index("ix_audit_logs_actor_action", "audit_logs", ["actor_id", "action"])

    # 4. backup_records
    op.create_table(
        "backup_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
        sa.Column("table_count", sa.SmallInteger(), nullable=False),
        sa.Column("total_rows", sa.Integer(), nullable=False),
        sa.Column("schema_revision", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'created'"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sha256_checksum ~ '^[0-9a-f]{64}$'", name="valid_backup_sha256"),
        sa.CheckConstraint("size_bytes >= 0", name="valid_backup_size"),
        sa.CheckConstraint(
            "status IN ('created', 'verified', 'corrupted', 'restored')",
            name="valid_backup_status",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_backup_records_created_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_backup_records"),
        sa.UniqueConstraint("filename", name="uq_backup_records_filename"),
    )

    # 5. managed_certificates
    op.create_table(
        "managed_certificates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("serial_number", sa.String(length=64), nullable=False),
        sa.Column("common_name", sa.String(length=128), nullable=False),
        sa.Column("cert_type", sa.String(length=24), nullable=False),
        sa.Column("device_code", sa.String(length=64), nullable=True),
        sa.Column("subject_dn", sa.String(length=255), nullable=False),
        sa.Column("issuer_dn", sa.String(length=255), nullable=False),
        sa.Column("fingerprint_sha256", sa.String(length=64), nullable=False),
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=False),
        sa.Column("not_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.String(length=128), nullable=True),
        sa.Column("pem_certificate", sa.Text(), nullable=False),
        sa.Column("issued_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cert_type IN ('ca', 'server_tls', 'edge_device')",
            name="valid_cert_type",
        ),
        sa.CheckConstraint(
            "fingerprint_sha256 ~ '^[0-9a-f]{64}$'",
            name="valid_cert_fingerprint",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'revoked', 'expired', 'rotated')",
            name="valid_cert_status",
        ),
        sa.CheckConstraint("not_after > not_before", name="valid_cert_validity_window"),
        sa.ForeignKeyConstraint(
            ["issued_by"],
            ["users.id"],
            name="fk_managed_certificates_issued_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_managed_certificates"),
        sa.UniqueConstraint("serial_number", name="uq_managed_certificates_serial_number"),
        sa.UniqueConstraint(
            "fingerprint_sha256", name="uq_managed_certificates_fingerprint_sha256"
        ),
    )

    # 6. gdpr_requests
    op.create_table(
        "gdpr_requests",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_type", sa.String(length=32), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'completed'"),
            nullable=False,
        ),
        sa.Column("policy_version", sa.String(length=16), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "request_type IN "
            "('consent_grant', 'consent_withdraw', 'data_export', 'erasure_anonymize')",
            name="valid_gdpr_request_type",
        ),
        sa.CheckConstraint("status IN ('completed', 'rejected')", name="valid_gdpr_status"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_gdpr_requests_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name="fk_gdpr_requests_requested_by_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_gdpr_requests"),
    )
    op.create_index("ix_gdpr_requests_user_id", "gdpr_requests", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_gdpr_requests_user_id", table_name="gdpr_requests")
    op.drop_table("gdpr_requests")
    op.drop_table("managed_certificates")
    op.drop_table("backup_records")
    op.drop_index("ix_audit_logs_actor_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_table("system_settings")

    op.drop_constraint("valid_user_unit_system", "users", type_="check")
    op.drop_constraint("valid_user_locale", "users", type_="check")
    op.drop_column("users", "anonymized_at")
    op.drop_column("users", "gdpr_consent_version")
    op.drop_column("users", "gdpr_consent_at")
    op.drop_column("users", "preferred_unit_system")
    op.drop_column("users", "preferred_timezone")
    op.drop_column("users", "preferred_locale")
