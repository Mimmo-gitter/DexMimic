from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Role(Base):
    """Stakeholder role lookup table matching VNS Section 4.1."""

    __tablename__ = "roles"
    __table_args__ = (
        CheckConstraint(
            "name IN ('operator', 'researcher', 'maintainer')",
            name="valid_role_name",
        ),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    users: Mapped[list[User]] = relationship(back_populates="role")


class User(Base):
    """Authenticated platform user (operator, researcher, or maintainer)."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "preferred_locale IN ('uk-UA', 'en-US')",
            name="valid_user_locale",
        ),
        CheckConstraint(
            "preferred_unit_system IN ('metric', 'imperial')",
            name="valid_user_unit_system",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    role_id: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    preferred_locale: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="uk-UA",
        server_default=text("'uk-UA'"),
    )
    preferred_timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Europe/Kyiv",
        server_default=text("'Europe/Kyiv'"),
    )
    preferred_unit_system: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="metric",
        server_default=text("'metric'"),
    )
    gdpr_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    gdpr_consent_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    role: Mapped[Role] = relationship(back_populates="users")
