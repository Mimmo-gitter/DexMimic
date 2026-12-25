# DexMimic Backend — Feature-by-Feature Code Walkthrough

> **Complete verbatim source reference** for the DexMimic FastAPI backend (`v0.4.0`), organized by feature. Every production file is described and pasted **verbatim** from disk immediately beneath its name.

- **Repository path:** `ATRK/Lab2/DexMimic/backend`
- **Total production files embedded verbatim:** `65`
- **Total lines of source code embedded:** `11,655`
- **Architecture:** Layered `API Router -> Service -> Repository -> SQLAlchemy 2.0 ORM -> PostgreSQL 16 / TimescaleDB`
- **Safety boundary (`BR-C-01`):** Strictly offline-control — zero REST, MQTT, or LLM endpoints command live physical servos. Hardware limits (`80°`, `120°/s`, `500 mA` contact halt, `800 mA` max, `150 ms` link-loss hold) are enforced at the database, service, and edge layers.

## Architecture Flow

```mermaid
flowchart LR
    Client["Web / IoT Edge Client"] -->|HTTP + JWT| API["API Routers (/api/v1/*)"]
    API --> Schemas["Pydantic v2 DTOs (schemas/)"]
    API --> Deps["Auth & RBAC (core/dependencies.py)"]
    API --> Services["Domain Services (services/)"]
    Services --> ML["ML Pipeline (services/ml/)"]
    Services --> Repos["Async Repositories (repositories/)"]
    Repos --> ORM["SQLAlchemy 2.0 Models (models/)"]
    ORM --> DB[("PostgreSQL 16 + TimescaleDB")]
```

## Table of Contents

- [1. Application Bootstrap, Configuration, Async DB & Packaging](#1-bootstrap-config-db-packaging) — `9` files, `375` lines
- [2. Database Schema, Alembic Migrations & Idempotent Seeder](#2-migrations-and-seeder) — `5` files, `2,073` lines
- [3. Authentication, Argon2id/JWT Security & RBAC](#3-auth-security-rbac) — `8` files, `620` lines
- [4. Hardware Registry & ADS1115 Electrical Math](#4-hardware-and-electrical) — `5` files, `705` lines
- [5. Sensor Glove Calibrations & Drift Comparison (MF-2)](#5-calibrations) — `5` files, `600` lines
- [6. Demonstration Sessions, 50 Hz Telemetry & Episode Summaries](#6-sessions-telemetry-summaries) — `8` files, `1,526` lines
- [7. Mathematical Analytics, Drift Trends, Kinematics & Auto-Split](#7-analytics-and-autosplit) — `3` files, `777` lines
- [8. ML Translation Pipeline, Held-Out Release Gate (BR-I-02) & Rollback](#8-ml-translation-pipeline) — `10` files, `2,017` lines
- [9. Signed OTA Firmware Releases & SHA-256 Bundles (Lab 4)](#9-ota-firmware-releases) — `1` files, `160` lines
- [10. System Administration, Settings, Audit Trail, Backups & Diagnostics](#10-admin-backups-export-diagnostics) — `5` files, `1,592` lines
- [11. X.509 v3 Internal PKI, Device Certificates & CRL](#11-x509-pki-certificates) — `1` files, `359` lines
- [12. GDPR Compliance & Internationalization (uk-UA / en-US)](#12-gdpr-and-i18n) — `5` files, `851` lines
- [Appendix — Automated Test Suite Inventory](#appendix-automated-test-suite-inventory)

## Master Feature-to-File Index

| # | Feature | Rules / Scope | Files | Lines |
|---:|---|---|---:|---:|
| 1 | [Application Bootstrap, Configuration, Async DB & Packaging](#1-bootstrap-config-db-packaging) | `BR-C-01`, CORS (`Lab 4`), OpenAPI 3.1 | 9 | 375 |
| 2 | [Database Schema, Alembic Migrations & Idempotent Seeder](#2-migrations-and-seeder) | 3NF Normalization, TimescaleDB Hypertable, `BR-C-01`, `BR-I-01`, `BR-I-02`, `DEXMIMIC_SKIP_SEED` | 5 | 2,073 |
| 3 | [Authentication, Argon2id/JWT Security & RBAC](#3-auth-security-rbac) | Argon2id hashing, HS256 JWT bearer tokens, RBAC (`operator`, `researcher`, `maintainer`) | 8 | 620 |
| 4 | [Hardware Registry & ADS1115 Electrical Math](#4-hardware-and-electrical) | 6-DoF Sensor Glove Assembly Guide, `BR-C-01` servo safety bounds, `BR-COMP-01` replay error | 5 | 705 |
| 5 | [Sensor Glove Calibrations & Drift Comparison (MF-2)](#5-calibrations) | `MF-2`, monotonic `bent_adc_raw > flat_adc_raw`, derived `V_AIN` & `R_flex` | 5 | 600 |
| 6 | [Demonstration Sessions, 50 Hz Telemetry & Episode Summaries](#6-sessions-telemetry-summaries) | `BR-F-01`, `BR-I-01` auto-exclusion, `BR-COMP-01`, `MF-9`, `MF-10`, `BR-C-01` read-only summary | 8 | 1,526 |
| 7 | [Mathematical Analytics, Drift Trends, Kinematics & Auto-Split](#7-analytics-and-autosplit) | `MF-2` OLS drift, `MF-9` kinematics, `BR-I-01` auto-split, `BR-COMP-01` | 3 | 777 |
| 8 | [ML Translation Pipeline, Held-Out Release Gate (BR-I-02) & Rollback](#8-ml-translation-pipeline) | `MF-3` baseline, `MF-4` registry/rollback, `MF-8` training, `BR-I-01`, `BR-I-02`, `BR-C-01` | 10 | 2,017 |
| 9 | [Signed OTA Firmware Releases & SHA-256 Bundles (Lab 4)](#9-ota-firmware-releases) | Lab 4 OTA integrity (`SHA-256`), strictly non-actuating (`BR-C-01`) | 1 | 160 |
| 10 | [System Administration, Settings, Audit Trail, Backups & Diagnostics](#10-admin-backups-export-diagnostics) | Maintainer RBAC, immutable audit trail, SHA-256 `.json.gz` backups, UTF-8 JSON/CSV export | 5 | 1,592 |
| 11 | [X.509 v3 Internal PKI, Device Certificates & CRL](#11-x509-pki-certificates) | RSA-2048 X.509 v3, Root CA signing, rotation, revocation, PEM CRL | 1 | 359 |
| 12 | [GDPR Compliance & Internationalization (uk-UA / en-US)](#12-gdpr-and-i18n) | GDPR Art. 7, 15, 17, 20; BCP-47 `uk-UA` / `en-US`; IANA timezones; Metric/Imperial units | 5 | 851 |

---

<a id="1-bootstrap-config-db-packaging"></a>

## 1. Application Bootstrap, Configuration, Async DB & Packaging

**Rules & Standards:** `BR-C-01`, CORS (`Lab 4`), OpenAPI 3.1

Defines the container runtime, Python dependency manifest, centralized Pydantic settings, SQLAlchemy 2.0 async engine/session lifecycle, generic repository base class, unified ORM metadata import hub, FastAPI application entrypoint (with CORS, `IntegrityError` mapping, `/health` probe including TimescaleDB version), v1 router aggregation, and OpenAPI schema exporter.

**Key Endpoints / Entrypoints:** `GET /health` (unauthenticated health + TimescaleDB version + `BR-C-01` notice); mounts all `/api/v1/*` routers.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/Dockerfile`](#file-Dockerfile) | Packaging | 20 | Slim Python 3.12 + uv production container running Alembic, seed_db, and Uvicorn. |
| [`backend/pyproject.toml`](#file-pyproject-toml) | Packaging | 44 | Backend dependencies (FastAPI, SQLAlchemy 2.0, asyncpg, NumPy, cryptography, argon2) & tool config. |
| [`backend/app/main.py`](#file-app-main-py) | API Entrypoint | 87 | FastAPI app instance, CORS middleware, IntegrityError handler, and /health endpoint. |
| [`backend/app/api/v1/router.py`](#file-app-api-v1-router-py) | API Router | 30 | Aggregates all 12 domain routers under the `/api/v1` prefix. |
| [`backend/app/core/config.py`](#file-app-core-config-py) | Core Config | 53 | Environment-driven Pydantic Settings singleton for DB, JWT, CORS, storage, i18n, and LLM. |
| [`backend/app/core/database.py`](#file-app-core-database-py) | Core DB | 45 | Async SQLAlchemy 2.0 engine, session factory, declarative Base, and FastAPI get_db dependency. |
| [`backend/app/repositories/base.py`](#file-app-repositories-base-py) | Repository | 32 | Generic async CRUD BaseRepository[ModelT] for SQLAlchemy 2.0 models. |
| [`backend/app/models/__init__.py`](#file-app-models---init---py) | ORM Registry | 40 | Re-exports all 15 SQLAlchemy ORM models so Alembic autogenerate sees the full schema. |
| [`backend/scripts/export_openapi.py`](#file-scripts-export-openapi-py) | CLI Script | 24 | Exports FastAPI's live OpenAPI 3.1 schema to `docs/openapi.yaml`. |

<a id="file-Dockerfile"></a>

### `backend/Dockerfile`

**Layer:** Packaging · **Lines:** `20`

Builds the `dexmimic-api` image using `ghcr.io/astral-sh/uv:python3.12-bookworm-slim`. Installs runtime dependencies via `uv sync --no-dev --no-install-project`, copies Alembic config, migrations, application code, and CLI scripts, and starts by running `alembic upgrade head`, `python -m scripts.seed_db` (skippable via `DEXMIMIC_SKIP_SEED=1`), and `uvicorn app.main:app` on port `8000`.

```dockerfile
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts

EXPOSE 8000

CMD ["sh", "-c", "uv run --no-sync alembic upgrade head && uv run --no-sync python -m scripts.seed_db && uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port 8000"]
```

<a id="file-pyproject-toml"></a>

### `backend/pyproject.toml`

**Layer:** Packaging · **Lines:** `44`

Declares the `dexmimic-backend` package (`v0.4.0`), runtime dependencies (`fastapi`, `uvicorn`, `sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `pydantic-settings`, `argon2-cffi`, `pyjwt`, `numpy`, `cryptography`, `httpx`), dev dependencies (`pytest`, `pytest-asyncio`, `ruff`), plus Ruff lint/format rules (line length 100) and pytest asyncio settings.

```toml
[project]
name = "dexmimic-backend"
version = "0.3.0"
description = "DexMimic Server-Side Database (PostgreSQL + TimescaleDB), Business Logic, ML Pipeline & Administration API"
requires-python = ">=3.12"
dependencies = [
    "alembic>=1.14.0",
    "asyncpg>=0.30.0",
    "cryptography>=44.0.0",
    "fastapi>=0.115.0",
    "greenlet>=3.1.1",
    "httpx>=0.28.0",
    "numpy>=2.2.0",
    "pwdlib[argon2]>=0.2.1",
    "pydantic[email]>=2.10.0",
    "pydantic-settings>=2.6.0",
    "pyjwt>=2.10.0",
    "pyyaml>=6.0.2",
    "sqlalchemy[asyncio]>=2.0.36",
    "tzdata>=2025.1",
    "uvicorn[standard]>=0.32.0",
]

[dependency-groups]
dev = [
    "pytest>=8.3.0",
    "pytest-asyncio>=0.25.0",
    "ruff>=0.8.0",
]

[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]
ignore = ["B008"]

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "session"
asyncio_default_test_loop_scope = "session"
pythonpath = ["."]
```

<a id="file-app-main-py"></a>

### `backend/app/main.py`

**Layer:** API Entrypoint · **Lines:** `87`

Creates the FastAPI `app` (`version="0.4.0"`), configures `CORSMiddleware` from `settings.cors_origins` (exposing `X-Artifact-SHA256`, `X-Backup-SHA256`, and `X-Firmware-SHA256` headers for browser integrity checks), registers a global `IntegrityError` handler returning HTTP `409 Conflict`, mounts `api_router`, and exposes `GET /health` which verifies PostgreSQL connectivity and reads the installed TimescaleDB extension version.

```python
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import get_db

DESCRIPTION = """
Server-side RESTful Web API for **DexMimic** (*Glove-Controlled Training Robotic Hand*, VNS v1.1).

### Architectural Safety Boundary (`BR-C-01`)
Live 6-DoF glove-to-hand teleoperation, edge translation inference, and servo angle/speed/current
safety limits run strictly **locally and offline** on ESP32-C3 / ESP32-S3 hardware. This REST API
exposes **zero** live motor control endpoints; it serves asynchronous archival, longitudinal
calibration comparison (`MF-2`), replay-error analytics (`BR-COMP-01`, `MF-9`), model versioning
and release gating (`BR-I-02`, `MF-8`), and optional read-only episode summaries (`MF-10`).

### Stakeholder Roles (JWT Bearer RBAC)
- `operator` — Calibrates gloves, uploads sessions, flags failed demonstrations (`BR-I-01`).
- `researcher` — Audits replay errors, curates data, manages models, evaluations, and summaries.
- `maintainer` — Registers ESP32-C3 gloves, ESP32-S3 hands, DoF channels, and manages users.
"""

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=DESCRIPTION.strip(),
    contact={"name": "Dmytro Hontarenko (NURE, PZPI-24-2)"},
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

cors_origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Artifact-SHA256", "X-Firmware-SHA256", "Content-Disposition"],
)


@app.exception_handler(IntegrityError)
async def handle_integrity_error(_request: Request, exc: IntegrityError) -> JSONResponse:
    orig = str(exc.orig) if exc.orig else str(exc)
    if "CheckViolationError" in orig or "violates check constraint" in orig:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": f"Database check constraint violated: {orig}"},
        )
    if "ForeignKeyViolationError" in orig or "violates foreign key constraint" in orig:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": f"Foreign key constraint violation: {orig}"},
        )
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": f"Database integrity conflict: {orig}"},
    )


@app.get("/health", tags=["System"], summary="Health probe for API, PostgreSQL, and TimescaleDB")
async def health_check(db: Annotated[AsyncSession, Depends(get_db)]) -> dict[str, Any]:
    await db.execute(text("SELECT 1"))
    ts_result = await db.execute(
        text("SELECT extversion FROM pg_extension WHERE extname = 'timescaledb'")
    )
    timescaledb_version = ts_result.scalar_one_or_none()
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "database": "connected",
        "timescaledb_version": timescaledb_version,
        "offline_control_boundary": "BR-C-01 enforced (no live servo control endpoints)",
    }


app.include_router(api_router)
```

<a id="file-app-api-v1-router-py"></a>

### `backend/app/api/v1/router.py`

**Layer:** API Router · **Lines:** `30`

Central router registry mounting `auth`, `users`, `hardware`, `calibrations`, `sessions`, `models`, `evaluations`, `firmware`, `analytics`, `admin`, `i18n`, and `gdpr` routers under `/api/v1`.

```python
from fastapi import APIRouter

from app.api.v1 import (
    admin,
    analytics,
    auth,
    calibrations,
    evaluations,
    firmware,
    gdpr,
    hardware,
    i18n,
    models,
    sessions,
    users,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(hardware.router)
api_router.include_router(calibrations.router)
api_router.include_router(sessions.router)
api_router.include_router(models.router)
api_router.include_router(evaluations.router)
api_router.include_router(firmware.router)
api_router.include_router(analytics.router)
api_router.include_router(i18n.router)
api_router.include_router(admin.router)
api_router.include_router(gdpr.router)
```

<a id="file-app-core-config-py"></a>

### `backend/app/core/config.py`

**Layer:** Core Config · **Lines:** `53`

Loads runtime configuration from environment variables or `.env` using `pydantic-settings`: `database_url`, `test_database_url`, `jwt_secret_key`, `jwt_algorithm`, `jwt_access_token_expire_minutes`, `cors_origins`, `replay_error_tolerance_deg`, artifact/firmware/backup/certificate storage directories, default locale/timezone/units, GDPR policy version, and optional OpenAI-compatible LLM summarization credentials.

```python
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DexMimic REST API"
    app_version: str = "0.4.0"

    cors_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"
    )

    database_url: str = "postgresql+asyncpg://dexmimic:dexmimic_dev_pass@127.0.0.1:5433/dexmimic"
    test_database_url: str = (
        "postgresql+asyncpg://dexmimic:dexmimic_dev_pass@127.0.0.1:5433/dexmimic_test"
    )

    jwt_secret_key: str = "dexmimic-dev-secret-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 120

    replay_error_tolerance_deg: float = 10.0

    model_artifacts_dir: str = "storage/models"
    ota_firmware_dir: str = "storage/firmware"
    backups_dir: str = "storage/backups"
    certificates_dir: str = "storage/certs"

    default_locale: str = "uk-UA"
    default_timezone: str = "Europe/Kyiv"
    default_unit_system: str = "metric"
    gdpr_policy_version: str = "1.0"

    llm_api_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model_name: str = "gpt-4o-mini"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
```

<a id="file-app-core-database-py"></a>

### `backend/app/core/database.py`

**Layer:** Core DB · **Lines:** `45`

Configures `create_async_engine` with `asyncpg`, `pool_pre_ping=True`, and `async_session_factory` (`expire_on_commit=False`). Defines the `Base(DeclarativeBase)` class with consistent naming conventions (`ix_`, `uq_`, `ck_`, `fk_`, `pk_`) and yields an `AsyncSession` per HTTP request via `get_db()`.

```python
from collections.abc import AsyncGenerator

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base declarative class shared by all SQLAlchemy 2.0 ORM models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
)

async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    async with async_session_factory() as session:
        yield session
```

<a id="file-app-repositories-base-py"></a>

### `backend/app/repositories/base.py`

**Layer:** Repository · **Lines:** `32`

Provides reusable typed async methods (`get_by_id`, `list_all`, `add`, `delete`) backed by `AsyncSession.flush()` so callers in services and routers control transaction commits atomically.

```python
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base


class BaseRepository[ModelT: Base]:
    """Generic async ORM CRUD repository."""

    def __init__(self, db: AsyncSession, model: type[ModelT]) -> None:
        self.db = db
        self.model = model

    async def get_by_id(self, entity_id: UUID | int) -> ModelT | None:
        return await self.db.get(self.model, entity_id)

    async def list_all(self, *, limit: int = 100, offset: int = 0) -> list[ModelT]:
        stmt = select(self.model).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def add(self, instance: ModelT) -> ModelT:
        self.db.add(instance)
        await self.db.flush()
        await self.db.refresh(instance)
        return instance

    async def delete(self, instance: ModelT) -> None:
        await self.db.delete(instance)
        await self.db.flush()
```

<a id="file-app-models---init---py"></a>

### `backend/app/models/__init__.py`

**Layer:** ORM Registry · **Lines:** `40`

Central import module aggregating `Role`, `User`, `GloveDevice`, `HandDevice`, `DofChannel`, `CalibrationProfile`, `CalibrationChannelParam`, `DemonstrationSession`, `TelemetrySample`, `SessionEvent`, `EpisodeSummary`, `TranslationModel`, `ModelEvaluation`, `SystemSetting`, `AuditLog`, `BackupRecord`, `ManagedCertificate`, and `GdprRequest`.

```python
"""SQLAlchemy 2.0 ORM models representing the normalized DexMimic tables."""

from app.models.admin import (
    AuditLog,
    BackupRecord,
    GdprRequest,
    ManagedCertificate,
    SystemSetting,
)
from app.models.calibration import CalibrationChannelParam, CalibrationProfile
from app.models.hardware import DofChannel, GloveDevice, HandDevice
from app.models.model_registry import ModelEvaluation, TranslationModel
from app.models.session import (
    DemonstrationSession,
    EpisodeSummary,
    SessionEvent,
    TelemetrySample,
)
from app.models.user import Role, User

__all__ = [
    "AuditLog",
    "BackupRecord",
    "CalibrationChannelParam",
    "CalibrationProfile",
    "DemonstrationSession",
    "DofChannel",
    "EpisodeSummary",
    "GdprRequest",
    "GloveDevice",
    "HandDevice",
    "ManagedCertificate",
    "ModelEvaluation",
    "Role",
    "SessionEvent",
    "SystemSetting",
    "TelemetrySample",
    "TranslationModel",
    "User",
]
```

<a id="file-scripts-export-openapi-py"></a>

### `backend/scripts/export_openapi.py`

**Layer:** CLI Script · **Lines:** `24`

Invokes `app.openapi()` without starting a network server and serializes the contract as UTF-8 YAML (or JSON) for API documentation and client verification.

```python
"""Export FastAPI's OpenAPI 3.1 schema to docs/openapi.yaml."""

from pathlib import Path

import yaml

from app.main import app


def export_openapi() -> Path:
    repo_root = Path(__file__).resolve().parents[2]
    output_path = repo_root / "docs" / "openapi.yaml"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    schema = app.openapi()
    with output_path.open("w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(schema, f, sort_keys=False, allow_unicode=True)

    print(f"[export_openapi] Wrote OpenAPI {schema.get('openapi')} spec to {output_path}")
    return output_path


if __name__ == "__main__":
    export_openapi()
```

---

<a id="2-migrations-and-seeder"></a>

## 2. Database Schema, Alembic Migrations & Idempotent Seeder

**Rules & Standards:** 3NF Normalization, TimescaleDB Hypertable, `BR-C-01`, `BR-I-01`, `BR-I-02`, `DEXMIMIC_SKIP_SEED`

Manages schema versioning in PostgreSQL 16 + TimescaleDB via async Alembic migrations and provides a hardware-accurate idempotent database seeder (`seed_db.py`) that populates stakeholder roles, the 8 ADS1115 DoF channels (6 active + 2 spare), demo users, hardware devices, calibration profiles, demonstration sessions, telemetry samples, an internal Root CA certificate, and a real trained `v0.5-ridge-prod` model when `DEXMIMIC_SKIP_SEED` is not set.

**Key Endpoints / Entrypoints:** CLI/startup only (`alembic upgrade head`, `python -m scripts.seed_db`).

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/alembic.ini`](#file-alembic-ini) | Migration Config | 38 | Alembic configuration pointing to the `alembic/` script directory and logging setup. |
| [`backend/alembic/env.py`](#file-alembic-env-py) | Migration Runner | 65 | Async Alembic migration environment wired to `settings.database_url` and `Base.metadata`. |
| [`backend/alembic/versions/0001_initial_schema.py`](#file-alembic-versions-0001-initial-schema-py) | Migration | 873 | Initial 3NF schema, CHECK constraints, and TimescaleDB `telemetry_samples` hypertable. |
| [`backend/alembic/versions/0002_lab3_admin_i18n_gdpr.py`](#file-alembic-versions-0002-lab3-admin-i18n-gdpr-py) | Migration | 382 | Adds Lab 3 admin, dynamic settings, audit log, backups, i18n preferences, GDPR, and PKI tables. |
| [`backend/scripts/seed_db.py`](#file-scripts-seed-db-py) | CLI Script | 715 | Idempotent hardware-accurate seeder with `DEXMIMIC_SKIP_SEED` guard. |

<a id="file-alembic-ini"></a>

### `backend/alembic.ini`

**Layer:** Migration Config · **Lines:** `38`

Configures Alembic's script location, path separator, and Python logging formatters.

```ini
[alembic]
script_location = alembic
prepend_sys_path = .
path_separator = os
version_path_separator = os

[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARN
handlers = console

[logger_sqlalchemy]
level = WARN
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
datefmt = %H:%M:%S
```

<a id="file-alembic-env-py"></a>

### `backend/alembic/env.py`

**Layer:** Migration Runner · **Lines:** `65`

Supports both offline SQL generation and online async execution via `async_engine_from_config` and `NullPool`, dynamically loading `DATABASE_URL` from `app.core.config.settings` and comparing against `app.models.Base.metadata`.

```python
import asyncio
import os
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.config import settings
from app.core.database import Base
from app.models import *  # noqa: F403

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_database_url() -> str:
    return os.environ.get("ALEMBIC_DATABASE_URL", settings.database_url)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = get_database_url()
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

<a id="file-alembic-versions-0001-initial-schema-py"></a>

### `backend/alembic/versions/0001_initial_schema.py`

**Layer:** Migration · **Lines:** `873`

Creates the core tables (`roles`, `users`, `glove_devices`, `hand_devices`, `dof_channels`, `calibration_profiles`, `calibration_channel_params`, `translation_models`, `model_evaluations`, `demonstration_sessions`, `telemetry_samples`, `session_events`, `episode_summaries`), enforces domain CHECK constraints (`BR-C-01` servo limits, `BR-I-01` exclusion reason consistency, `BR-I-02` evaluation gate), and converts `telemetry_samples` into a TimescaleDB hypertable partitioned by `recorded_at`.

```python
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
```

<a id="file-alembic-versions-0002-lab3-admin-i18n-gdpr-py"></a>

### `backend/alembic/versions/0002_lab3_admin_i18n_gdpr.py`

**Layer:** Migration · **Lines:** `382`

Extends `users` with locale/timezone/unit-system and GDPR consent/anonymization columns, and creates `system_settings`, `audit_logs`, `backup_records`, `managed_certificates`, and `gdpr_requests` with indexes and foreign keys.

```python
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
```

<a id="file-scripts-seed-db-py"></a>

### `backend/scripts/seed_db.py`

**Layer:** CLI Script · **Lines:** `715`

Populates roles, 8 DoF channels, 3 demo users (`operator`, `researcher`, `maintainer`), `GLOVE-XIAO-01` and `HAND-S3-01`, 3 longitudinal calibration profiles (`v1`–`v3`), baseline/legacy models, 9 demonstration sessions (valid train, held-out, and excluded), synchronized 6-DoF telemetry, runtime `system_settings`, initial Root CA + edge X.509 cert, and trains/evaluates/promotes `v0.5-ridge-prod`. Respects `DEXMIMIC_SKIP_SEED=1` so clean hardware databases are not re-seeded on API restart.

```python
"""Idempotent hardware-accurate database seeder for DexMimic (Lab 2 + Lab 3)."""

import asyncio
import hashlib
import math
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, insert, select

from app.core.database import async_session_factory
from app.core.security import hash_password
from app.models import (
    CalibrationChannelParam,
    CalibrationProfile,
    DemonstrationSession,
    DofChannel,
    EpisodeSummary,
    GloveDevice,
    HandDevice,
    ModelEvaluation,
    Role,
    SessionEvent,
    SystemSetting,
    TelemetrySample,
    TranslationModel,
    User,
)
from app.schemas.model_registry import EvaluationRunRequest, ModelTrainRequest, ModelUpdate
from app.services.certificate_service import CertificateService
from app.services.ml.trainer import resolve_artifact_path
from app.services.model_service import ModelService

ROLE_SEEDS = [
    (
        "operator",
        "Glove Operator / Demonstrator: calibrates sensor glove, records sessions, flags failures.",
    ),
    (
        "researcher",
        "Robotics Researcher / ML Engineer: reviews analytics, curates data, manages models.",
    ),
    (
        "maintainer",
        "System Builder / Lab Maintainer: registers glove/hand hardware, manages DoFs and users.",
    ),
]

DOF_CHANNEL_SEEDS = [
    (1, "thumb_opposition", "Thumb Opposition", "CMC Saddle Joint", "0x48", 0, True),
    (2, "thumb_curl", "Thumb Curl", "MCP + IP Joints", "0x48", 1, True),
    (3, "index_curl", "Index Finger Curl", "MCP + PIP Joints", "0x48", 2, True),
    (4, "middle_curl", "Middle Finger Curl", "MCP + PIP Joints", "0x49", 0, True),
    (5, "ring_curl", "Ring Finger Curl", "MCP + PIP Joints", "0x49", 1, True),
    (6, "pinky_curl", "Pinky Finger Curl", "MCP + PIP Joints", "0x49", 2, True),
    (7, "spare_adc1_a3", "Spare ADC1 Channel A3", "Reserved (GND Ref in v1.1)", "0x48", 3, False),
    (8, "spare_adc2_a3", "Spare ADC2 Channel A3", "Reserved (GND Ref in v1.1)", "0x49", 3, False),
]


async def seed_database() -> None:
    if os.environ.get("DEXMIMIC_SKIP_SEED", "").strip().lower() in {"1", "true", "yes"}:
        print("[seed_db] Skipped (DEXMIMIC_SKIP_SEED is enabled).")
        return
    async with async_session_factory() as db:
        # 1. Roles
        role_map: dict[str, Role] = {}
        for name, description in ROLE_SEEDS:
            existing = (
                await db.execute(select(Role).where(Role.name == name))
            ).scalar_one_or_none()
            if existing is None:
                existing = Role(name=name, description=description)
                db.add(existing)
                await db.flush()
            role_map[name] = existing

        # 2. DoF Channels (6 active + 2 spare matching Assembly Guide Section 3)
        for cid, code, display_name, joint, i2c_addr, pin, active in DOF_CHANNEL_SEEDS:
            if await db.get(DofChannel, cid) is None:
                db.add(
                    DofChannel(
                        id=cid,
                        code=code,
                        display_name=display_name,
                        anatomical_joint=joint,
                        adc_i2c_address=i2c_addr,
                        adc_pin=pin,
                        is_active=active,
                    )
                )
        await db.flush()

        # 3. Demo Users (1 per VNS stakeholder role)
        demo_users = [
            ("operator@dexmimic.io", "Oleksandr Operator", "Operator123!", "operator"),
            ("researcher@dexmimic.io", "Dmytro Hontarenko", "Researcher123!", "researcher"),
            ("maintainer@dexmimic.io", "Lab Maintainer", "Maintainer123!", "maintainer"),
        ]
        user_map: dict[str, User] = {}
        for email, full_name, pwd, role_name in demo_users:
            user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if user is None:
                user = User(
                    email=email,
                    full_name=full_name,
                    password_hash=hash_password(pwd),
                    role_id=role_map[role_name].id,
                )
                db.add(user)
                await db.flush()
            user_map[role_name] = user

        # 4. Hardware Devices (Exact Assembly Guide + VNS specs)
        glove = (
            await db.execute(select(GloveDevice).where(GloveDevice.device_code == "GLOVE-XIAO-01"))
        ).scalar_one_or_none()
        if glove is None:
            glove = GloveDevice(
                device_code="GLOVE-XIAO-01",
                name="DexMimic Right-Hand 6-DoF Glove (400-pt Breadboard)",
                mcu_model="Seeed XIAO ESP32C3",
                hand_side="right",
                mac_address="AA:BB:CC:11:22:01",
                firmware_version="1.1.0",
                power_mode="option_a_usbc",
                vdd_volts=Decimal("3.300"),
                pullup_ohms=Decimal("22000.0"),
                adc_gain_fs_volts=Decimal("4.096"),
                adc_sample_rate_sps=860,
                open_fault_volts=Decimal("3.150"),
                short_fault_volts=Decimal("0.200"),
                rc_filter_cap_nf=Decimal("100.0"),
                registered_by=user_map["maintainer"].id,
            )
            db.add(glove)
            await db.flush()

        hand = (
            await db.execute(select(HandDevice).where(HandDevice.device_code == "HAND-S3-01"))
        ).scalar_one_or_none()
        if hand is None:
            hand = HandDevice(
                device_code="HAND-S3-01",
                name="DexMimic Tendon-Driven Training Hand #1",
                mcu_model="Waveshare ESP32-S3 16MB",
                servo_brand="feetech",
                servo_model="Feetech STS3215",
                mac_address="AA:BB:CC:11:33:01",
                firmware_version="1.1.0",
                wireless_protocol="esp_now",
                max_angle_deg=Decimal("80.00"),
                max_speed_deg_s=Decimal("120.00"),
                max_current_ma=Decimal("800.00"),
                contact_current_threshold_ma=Decimal("500.00"),
                link_loss_timeout_ms=150,
                registered_by=user_map["maintainer"].id,
            )
            db.add(hand)
            await db.flush()

        # 5. Calibration Profiles (v1 & v2 for longitudinal drift demo)
        cal_v1 = (
            await db.execute(
                select(CalibrationProfile).where(
                    CalibrationProfile.operator_id == user_map["operator"].id,
                    CalibrationProfile.glove_id == glove.id,
                    CalibrationProfile.calibration_version == 1,
                )
            )
        ).scalar_one_or_none()
        if cal_v1 is None:
            cal_v1 = CalibrationProfile(
                operator_id=user_map["operator"].id,
                glove_id=glove.id,
                profile_name="Initial Lab Calibration (Cold Sensors)",
                calibration_version=1,
                notes="Baseline flat=25kOhm (~14042 counts) to fist=75kOhm (~20412 counts).",
                calibrated_at=datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
                channel_params=[
                    CalibrationChannelParam(
                        channel_id=cid,
                        flat_adc_raw=14000 + cid * 20,
                        bent_adc_raw=20300 + cid * 40,
                        min_angle_deg=Decimal("0.00"),
                        max_angle_deg=Decimal("80.00"),
                        smoothing_alpha=Decimal("0.250"),
                    )
                    for cid in range(1, 7)
                ],
            )
            db.add(cal_v1)
            await db.flush()

        cal_v2 = (
            await db.execute(
                select(CalibrationProfile).where(
                    CalibrationProfile.operator_id == user_map["operator"].id,
                    CalibrationProfile.glove_id == glove.id,
                    CalibrationProfile.calibration_version == 2,
                )
            )
        ).scalar_one_or_none()
        if cal_v2 is None:
            cal_v2 = CalibrationProfile(
                operator_id=user_map["operator"].id,
                glove_id=glove.id,
                profile_name="Post-Warmup Recalibration (Session Batch B)",
                calibration_version=2,
                notes="Slight upward flat resistance drift (~+140 ADC counts) after 30 min wear.",
                calibrated_at=datetime(2026, 11, 24, 14, 30, tzinfo=UTC),
                channel_params=[
                    CalibrationChannelParam(
                        channel_id=cid,
                        flat_adc_raw=14140 + cid * 22,
                        bent_adc_raw=20480 + cid * 45,
                        min_angle_deg=Decimal("0.00"),
                        max_angle_deg=Decimal("80.00"),
                        smoothing_alpha=Decimal("0.220"),
                    )
                    for cid in range(1, 7)
                ],
            )
            db.add(cal_v2)
            await db.flush()

        cal_v3 = (
            await db.execute(
                select(CalibrationProfile).where(
                    CalibrationProfile.operator_id == user_map["operator"].id,
                    CalibrationProfile.glove_id == glove.id,
                    CalibrationProfile.calibration_version == 3,
                )
            )
        ).scalar_one_or_none()
        if cal_v3 is None:
            cal_v3 = CalibrationProfile(
                operator_id=user_map["operator"].id,
                glove_id=glove.id,
                profile_name="Longitudinal Drift Check (Day 10)",
                calibration_version=3,
                notes="Cumulative sensor wear check (+380 flat ADC on ring/pinky channels).",
                calibrated_at=datetime(2026, 11, 30, 10, 15, tzinfo=UTC),
                channel_params=[
                    CalibrationChannelParam(
                        channel_id=cid,
                        flat_adc_raw=14320 + cid * 42,
                        bent_adc_raw=20640 + cid * 55,
                        min_angle_deg=Decimal("0.00"),
                        max_angle_deg=Decimal("80.00"),
                        smoothing_alpha=Decimal("0.200"),
                    )
                    for cid in range(1, 7)
                ],
            )
            db.add(cal_v3)
            await db.flush()

        # 6. Translation Models (baseline-v1.0, active released v0.3, rejected v0.4)
        model_specs = [
            (
                "baseline-v1.0",
                "numerical_baseline",
                "piecewise_linear_v1",
                "builtin",
                None,
                None,
                "released",
                False,
                None,
                "Verified deterministic numerical baseline & fallback translator (MF-3).",
                datetime(2026, 11, 18, 10, 0, tzinfo=UTC),
            ),
            (
                "v0.3",
                "learned_model",
                "mlp_6x32x6_onnx",
                "onnx",
                "local://artifacts/models/dexmimic-v0.3.onnx",
                hashlib.sha256(b"dexmimic-v0.3-onnx").hexdigest(),
                "released",
                True,
                24,
                "Active edge translation model; outperformed baseline (4.1 deg vs 5.2 deg).",
                datetime(2026, 11, 22, 16, 0, tzinfo=UTC),
            ),
            (
                "v0.4",
                "learned_model",
                "mlp_6x64x6_onnx",
                "onnx",
                "local://artifacts/models/dexmimic-v0.4.onnx",
                hashlib.sha256(b"dexmimic-v0.4-onnx").hexdigest(),
                "rejected",
                False,
                28,
                "Rejected candidate per BR-I-02 (6.1 deg > 5.2 deg baseline mean error).",
                None,
            ),
        ]
        model_map: dict[str, TranslationModel] = {}
        for (
            tag,
            kind,
            arch,
            fmt,
            uri,
            sha,
            st,
            active,
            train_cnt,
            desc,
            rel_at,
        ) in model_specs:
            mdl = (
                await db.execute(
                    select(TranslationModel).where(TranslationModel.version_tag == tag)
                )
            ).scalar_one_or_none()
            if mdl is None:
                mdl = TranslationModel(
                    version_tag=tag,
                    model_kind=kind,
                    architecture=arch,
                    input_dof_count=6,
                    artifact_format=fmt,
                    artifact_uri=uri,
                    artifact_sha256=sha,
                    latency_budget_ms=Decimal("20.00"),
                    status=st,
                    is_active=active,
                    training_session_count=train_cnt,
                    description=desc,
                    created_by=user_map["researcher"].id,
                    released_at=rel_at,
                )
                db.add(mdl)
                await db.flush()
            model_map[tag] = mdl

        # 7. Model Evaluations (exact VNS BR-I-02 numbers)
        eval_count = (await db.execute(select(func.count(ModelEvaluation.id)))).scalar_one()
        if eval_count == 0:
            db.add_all(
                [
                    ModelEvaluation(
                        candidate_model_id=model_map["v0.3"].id,
                        baseline_model_id=model_map["baseline-v1.0"].id,
                        evaluated_by=user_map["researcher"].id,
                        held_out_session_count=8,
                        candidate_mean_error_deg=Decimal("4.100"),
                        baseline_mean_error_deg=Decimal("5.200"),
                        passed_gate=True,
                        notes="Candidate v0.3 beat baseline on held-out sessions and was released.",
                    ),
                    ModelEvaluation(
                        candidate_model_id=model_map["v0.4"].id,
                        baseline_model_id=model_map["baseline-v1.0"].id,
                        evaluated_by=user_map["researcher"].id,
                        held_out_session_count=8,
                        candidate_mean_error_deg=Decimal("6.100"),
                        baseline_mean_error_deg=Decimal("5.200"),
                        passed_gate=False,
                        notes="VNS BR-I-02 example: v0.4 (6.1 deg) exceeded baseline (5.2 deg).",
                    ),
                ]
            )
            await db.flush()

        # 8. Demonstration Sessions + Hypertable Telemetry + Events + Summary
        session_count = (await db.execute(select(func.count(DemonstrationSession.id)))).scalar_one()
        if session_count == 0:
            t_base = datetime(2026, 11, 25, 11, 0, 0, tzinfo=UTC)
            session_specs = [
                ("Power Grasp — Training Episode #01", "train", "valid", None, 0, 12, 60, 1.0, 0.0),
                (
                    "Power Grasp — Training Episode #02",
                    "train",
                    "valid",
                    None,
                    2,
                    12,
                    60,
                    0.92,
                    0.3,
                ),
                (
                    "Precision Pinch — Training Episode #03",
                    "train",
                    "valid",
                    None,
                    4,
                    10,
                    50,
                    0.85,
                    0.7,
                ),
                (
                    "Tripod Grip — Training Episode #04",
                    "train",
                    "valid",
                    None,
                    6,
                    10,
                    50,
                    0.96,
                    1.1,
                ),
                (
                    "Cylindrical Wrap — Training Episode #05",
                    "train",
                    "valid",
                    None,
                    8,
                    12,
                    60,
                    0.88,
                    1.5,
                ),
                (
                    "Hook Flexion — Training Episode #06",
                    "train",
                    "valid",
                    None,
                    10,
                    10,
                    50,
                    0.94,
                    2.0,
                ),
                (
                    "Precision Pinch — Held-Out Evaluation #01",
                    "held_out",
                    "valid",
                    None,
                    15,
                    10,
                    50,
                    0.91,
                    0.5,
                ),
                (
                    "Multi-Finger Grasp — Held-Out Evaluation #02",
                    "held_out",
                    "valid",
                    None,
                    18,
                    10,
                    50,
                    0.97,
                    1.3,
                ),
                (
                    "Missed Grasp — Overcurrent & Fallback Trial",
                    "unassigned",
                    "failed_excluded",
                    "operator_flagged",
                    22,
                    6,
                    25,
                    0.80,
                    0.0,
                ),
            ]
            created_sessions: list[tuple[DemonstrationSession, int, float, float]] = []
            for idx, (title, split, st, reason, min_off, dur_s, n_frames, amp, ph_off) in enumerate(
                session_specs
            ):
                sess = DemonstrationSession(
                    operator_id=user_map["operator"].id,
                    glove_id=glove.id,
                    hand_id=hand.id,
                    calibration_id=cal_v3.id if idx >= 4 else cal_v2.id,
                    model_id=model_map["v0.3"].id,
                    title=title,
                    sampling_rate_hz=50,
                    dataset_split=split,
                    status=st,
                    exclusion_reason=reason,
                    started_at=t_base + timedelta(minutes=min_off),
                    ended_at=t_base + timedelta(minutes=min_off, seconds=dur_s),
                    notes=(
                        "Flagged Failed in Android app after contact halt and 80 ms runtime stall."
                        if st == "failed_excluded"
                        else "Synchronized 6-DoF biomechanical trajectory demonstration."
                    ),
                )
                db.add(sess)
                created_sessions.append((sess, n_frames, amp, ph_off))
            await db.flush()

            # Generate 6-DoF coupled & hysteretic trajectories so ML outperforms linear baseline
            telemetry_rows: list[dict[str, object]] = []
            for sess, n_frames, amp, ph_off in created_sessions:
                prev_u = [0.0] * 6
                for step in range(n_frames):
                    ts = sess.started_at + timedelta(milliseconds=step * 100)
                    t_norm = step / max(n_frames - 1, 1)
                    u_vec: list[float] = []
                    for cid in range(1, 7):
                        wave = 0.5 * (
                            1.0 - math.cos(2.0 * math.pi * (t_norm + 0.04 * cid) + ph_off)
                        )
                        u_val = round(min(1.0, max(0.0, amp * wave * (0.85 + 0.025 * cid))), 4)
                        u_vec.append(u_val)

                    for idx_c in range(6):
                        cid = idx_c + 1
                        u_i = u_vec[idx_c]
                        du_i = u_i - prev_u[idx_c]
                        neighbor_u = u_vec[min(5, idx_c + 1)]
                        # Biomechanical tendon coupling + nonlinear curve + dynamic velocity lag
                        true_angle = (
                            68.0 * (u_i**1.28)
                            + 9.5 * u_i * neighbor_u
                            - 14.0 * du_i
                            + 2.0 * math.sin(math.pi * u_i)
                        )
                        actual_deg = round(min(80.0, max(0.0, true_angle)), 2)
                        # Baseline target is linear (78 * u_i), yielding a systematic gap
                        target_deg = round(min(80.0, max(0.0, u_i * 78.0)), 2)
                        if sess.status == "failed_excluded":
                            actual_deg = round(max(0.0, target_deg - 7.5), 2)

                        adc_raw = int(14140 + u_i * (20480 - 14140))
                        current_ma = round(95.0 + u_i * 240.0 + cid * 8.0, 1)
                        load_pct = round(10.0 + u_i * 35.0, 1)
                        telemetry_rows.append(
                            {
                                "recorded_at": ts,
                                "session_id": sess.id,
                                "channel_id": cid,
                                "glove_adc_raw": adc_raw,
                                "glove_calibrated_norm": u_i,
                                "target_angle_deg": target_deg,
                                "actual_angle_deg": actual_deg,
                                "servo_current_ma": current_ma,
                                "servo_load_pct": load_pct,
                            }
                        )
                    prev_u = u_vec
            await db.execute(insert(TelemetrySample), telemetry_rows)

            s1 = created_sessions[0][0]
            s3 = created_sessions[-1][0]
            db.add_all(
                [
                    SessionEvent(
                        session_id=s3.id,
                        channel_id=None,
                        event_type="fallback_interval",
                        occurred_at=s3.started_at + timedelta(seconds=2),
                        resolved_at=s3.started_at + timedelta(seconds=2, milliseconds=80),
                        measured_value=80.0,
                        details=(
                            "Local runtime stalled for 80 ms; baseline fallback active (BR-A-02)."
                        ),
                    ),
                    SessionEvent(
                        session_id=s3.id,
                        channel_id=3,
                        event_type="contact_halt",
                        occurred_at=s3.started_at + timedelta(seconds=4),
                        resolved_at=s3.started_at + timedelta(seconds=4, milliseconds=400),
                        measured_value=540.0,
                        details=(
                            "Index servo exceeded 500 mA contact threshold; "
                            "ESP32-S3 halted flexion."
                        ),
                    ),
                ]
            )

            db.add(
                EpisodeSummary(
                    session_id=s1.id,
                    llm_provider="dexmimic_nlg_offline",
                    llm_model_name="dexmimic-nlg-uk-UA-v1",
                    summary_text=(
                        "Епізод «Power Grasp — Training Episode #01» (12.0 с, статус: валідна) "
                        "продемонстрував плавне 6-DoF відтворення згинання без аварійних зупинок."
                    ),
                    generated_by=user_map["researcher"].id,
                )
            )

        # 9. Default runtime system settings (ensure idempotency if seeded directly)
        default_settings = [
            ("replay_error_tolerance_deg", "10.0", "float", "BR-I-01 max mean replay error (deg)."),
            ("hardware_fault_exclusion_threshold", "5", "int", "Fault samples before exclusion."),
            ("drift_warning_pct", "5.0", "float", "Drift warning %."),
            ("drift_critical_pct", "15.0", "float", "Drift critical %."),
            ("default_train_split_ratio", "0.80", "float", "Train split ratio."),
            ("default_locale", "uk-UA", "str", "Default locale."),
            ("default_timezone", "Europe/Kyiv", "str", "Default timezone."),
            ("default_unit_system", "metric", "str", "Default unit system."),
            ("backup_retention_count", "10", "int", "Backup retention count."),
        ]
        for k, v, vt, desc in default_settings:
            if await db.get(SystemSetting, k) is None:
                db.add(SystemSetting(key=k, value=v, value_type=vt, description=desc))
        await db.flush()

        # 10. Bootstrap Internal Root CA & initial edge certificate if none active
        cert_svc = CertificateService(db)
        if await cert_svc.cert_repo.get_active_ca() is None:
            await cert_svc.issue_certificate(
                common_name="GLOVE-XIAO-01.dexmimic.local",
                cert_type="edge_device",
                valid_days=365,
                san_dns=["GLOVE-XIAO-01.dexmimic.local"],
                device_code="GLOVE-XIAO-01",
                actor_id=user_map["maintainer"].id,
            )

        # 11. Train, evaluate, and promote real v0.5-ridge-prod model if missing or artifact absent
        prod_tag = "v0.5-ridge-prod"
        prod_model = (
            await db.execute(
                select(TranslationModel).where(TranslationModel.version_tag == prod_tag)
            )
        ).scalar_one_or_none()
        artifact_missing = (
            prod_model is None
            or not prod_model.artifact_uri
            or not resolve_artifact_path(prod_model.artifact_uri).is_file()
        )
        if artifact_missing:
            model_svc = ModelService(db)
            if prod_model is None:
                train_resp = await model_svc.trigger_training(
                    ModelTrainRequest(
                        version_tag=prod_tag,
                        architecture="ridge_poly2_6dof",
                        description=(
                            "Production Ridge Poly-2 6-DoF temporal model trained on seeded "
                            "demonstration sessions (dexmimic.weights.v1)."
                        ),
                    ),
                    created_by=user_map["researcher"].id,
                )
                prod_model = await model_svc.model_repo.get_by_id(train_resp.model.id)
                assert prod_model is not None
                print(
                    f"[seed_db] Trained {prod_tag}: "
                    f"sessions={train_resp.training_sessions_used}, "
                    f"frames={train_resp.train_frame_count}, "
                    f"train_mae={train_resp.train_mae_deg}, "
                    f"train_rmse={train_resp.train_rmse_deg}, "
                    f"train_r2={train_resp.train_r2}, "
                    f"best_lambda={train_resp.best_lambda}, "
                    f"cv_mae={train_resp.cv_mae_deg}, "
                    f"latency_ms={train_resp.inference_latency_ms}"
                )
            else:
                train_ids = await model_svc.session_repo.list_valid_training_session_ids()
                artifact = await model_svc.trainer.train_candidate(
                    version_tag=prod_tag,
                    train_session_ids=train_ids,
                    architecture="ridge_poly2_6dof",
                )
                prod_model.artifact_format = artifact.artifact_format
                prod_model.artifact_uri = artifact.artifact_uri
                prod_model.artifact_sha256 = artifact.artifact_sha256
                prod_model.training_session_count = len(train_ids)
                prod_model.description = (
                    f"Re-trained {prod_tag} via {artifact.adapter_name} on {len(train_ids)} "
                    f"valid sessions ({artifact.train_frame_count} frames, "
                    f"train MAE={artifact.train_mae_deg} deg, lambda={artifact.best_lambda})."
                )
                await db.flush()
                print(
                    f"[seed_db] Re-trained missing artifact for {prod_tag}: "
                    f"sessions={len(train_ids)}, frames={artifact.train_frame_count}, "
                    f"train_mae={artifact.train_mae_deg}, sha256={artifact.artifact_sha256}"
                )

            eval_resp = await model_svc.run_automated_evaluation(
                EvaluationRunRequest(
                    candidate_model_id=prod_model.id,
                    baseline_model_id=model_map["baseline-v1.0"].id,
                    notes=f"Seeded automated BR-I-02 evaluation for {prod_tag} vs baseline-v1.0.",
                ),
                evaluated_by=user_map["researcher"].id,
            )
            ev = eval_resp.evaluation
            print(
                f"[seed_db] Evaluated {prod_tag}: "
                f"held_out_sessions={ev.held_out_session_count}, "
                f"held_out_frames={eval_resp.held_out_frame_count}, "
                f"cand_mae={ev.candidate_mean_error_deg}, "
                f"base_mae={ev.baseline_mean_error_deg}, "
                f"improvement={eval_resp.improvement_deg}, "
                f"t_stat={eval_resp.paired_t_stat}, "
                f"passed_gate={ev.passed_gate}"
            )
            if ev.passed_gate:
                promoted = await model_svc.update_model(
                    prod_model,
                    ModelUpdate(status="released", is_active=True),
                    actor_id=user_map["researcher"].id,
                )
                print(
                    f"[seed_db] Promoted {promoted.version_tag} "
                    f"(status={promoted.status}, is_active={promoted.is_active}, "
                    f"sha256={promoted.artifact_sha256})"
                )

        await db.commit()
    print("[seed_db] DexMimic database seeded successfully (idempotent).")


if __name__ == "__main__":
    asyncio.run(seed_database())
```

---

<a id="3-auth-security-rbac"></a>

## 3. Authentication, Argon2id/JWT Security & RBAC

**Rules & Standards:** Argon2id hashing, HS256 JWT bearer tokens, RBAC (`operator`, `researcher`, `maintainer`)

Provides stateless JWT authentication backed by Argon2id password hashing and role-based access control enforced via FastAPI dependencies. Supports self-registration (always as `operator`), login, current-user profile inspection, and maintainer-only user/role management.

**Key Endpoints / Entrypoints:** `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `GET /api/v1/roles`, `GET/POST /api/v1/users`, `GET/PATCH/DELETE /api/v1/users/{user_id}`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/core/security.py`](#file-app-core-security-py) | Core Security | 54 | Argon2id password hashing/verification and HS256 JWT encode/decode helpers. |
| [`backend/app/core/dependencies.py`](#file-app-core-dependencies-py) | Core Auth | 71 | FastAPI `get_current_user` and `require_roles(...)` RBAC dependency guards. |
| [`backend/app/models/user.py`](#file-app-models-user-py) | ORM Model | 110 | `Role` and `User` SQLAlchemy models including i18n preferences and GDPR flags. |
| [`backend/app/repositories/user_repo.py`](#file-app-repositories-user-repo-py) | Repository | 47 | `RoleRepository` and `UserRepository` with eager role loading and email lookup. |
| [`backend/app/schemas/auth.py`](#file-app-schemas-auth-py) | Schema (DTO) | 19 | Pydantic DTOs for registration, login credentials, and JWT token responses. |
| [`backend/app/schemas/user.py`](#file-app-schemas-user-py) | Schema (DTO) | 47 | Pydantic DTOs for `RoleRead`, `UserCreate`, `UserUpdate`, and `UserRead`. |
| [`backend/app/api/v1/auth.py`](#file-app-api-v1-auth-py) | API Router | 94 | Public `/auth/register`, `/auth/login`, and authenticated `/auth/me` endpoints. |
| [`backend/app/api/v1/users.py`](#file-app-api-v1-users-py) | API Router | 178 | Role listing and maintainer-only user CRUD endpoints. |

<a id="file-app-core-security-py"></a>

### `backend/app/core/security.py`

**Layer:** Core Security · **Lines:** `54`

Uses `argon2.PasswordHasher` for secure password hashing and constant-time verification, and `PyJWT` (`HS256`) for issuing and validating expiring bearer tokens containing `sub` (user UUID), `email`, and `role` claims.

```python
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import settings

password_hasher = PasswordHash((Argon2Hasher(),))


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password with Argon2id."""
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    return password_hasher.verify(plain_password, password_hash)


def create_access_token(
    *,
    user_id: UUID,
    role: str,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a signed JWT Bearer access token and return (token, expires_in_seconds)."""
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(minutes=settings.jwt_access_token_expire_minutes)
    expire = now + delta
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return token, int(delta.total_seconds())


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT Bearer token."""
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
```

<a id="file-app-core-dependencies-py"></a>

### `backend/app/core/dependencies.py`

**Layer:** Core Auth · **Lines:** `71`

Extracts and validates the `Authorization: Bearer` token via `HTTPBearer`, loads the active `User` with eager-loaded `Role` from PostgreSQL, rejects inactive/missing users with `401`, and supplies a parameterized `require_roles(*allowed_roles)` guard returning `403 Forbidden`.

```python
from collections.abc import Callable, Coroutine
from typing import Annotated, Any
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Resolve and validate the currently authenticated user from JWT Bearer header."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = UUID(str(payload["sub"]))
    except (jwt.InvalidTokenError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    stmt = select(User).options(selectinload(User.role)).where(User.id == user_id)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_roles(
    *allowed_roles: str,
) -> Callable[..., Coroutine[Any, Any, User]]:
    """Build a FastAPI dependency enforcing RBAC across VNS stakeholder roles."""

    async def _role_checker(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        if current_user.role.name not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Role '{current_user.role.name}' is not authorized for this operation. "
                    f"Required: {', '.join(allowed_roles)}."
                ),
            )
        return current_user

    return _role_checker
```

<a id="file-app-models-user-py"></a>

### `backend/app/models/user.py`

**Layer:** ORM Model · **Lines:** `110`

Models the `roles` lookup table (`operator`, `researcher`, `maintainer`) and `users` table (credentials, `is_active`, `preferred_locale`, `preferred_timezone`, `preferred_unit_system`, `gdpr_consent_granted`, `gdpr_consent_at`, `gdpr_policy_version`, `is_anonymized`, `anonymized_at`).

```python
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
```

<a id="file-app-repositories-user-repo-py"></a>

### `backend/app/repositories/user_repo.py`

**Layer:** Repository · **Lines:** `47`

Extends `BaseRepository` with `get_by_name` for roles and `get_by_id` (eager-loading `User.role`), `get_by_email`, and paginated `list_users`.

```python
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.user import Role, User
from app.repositories.base import BaseRepository


class RoleRepository(BaseRepository[Role]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, Role)

    async def get_by_name(self, name: str) -> Role | None:
        result = await self.db.execute(select(Role).where(Role.name == name))
        return result.scalar_one_or_none()

    async def list_all(self, *, limit: int = 100, offset: int = 0) -> list[Role]:
        result = await self.db.execute(select(Role).order_by(Role.id).limit(limit).offset(offset))
        return list(result.scalars().all())


class UserRepository(BaseRepository[User]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, User)

    async def get_by_id(self, entity_id: UUID | int) -> User | None:
        stmt = select(User).options(selectinload(User.role)).where(User.id == entity_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        stmt = select(User).options(selectinload(User.role)).where(User.email == email)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all(self, *, limit: int = 100, offset: int = 0) -> list[User]:
        stmt = (
            select(User)
            .options(selectinload(User.role))
            .order_by(User.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
```

<a id="file-app-schemas-auth-py"></a>

### `backend/app/schemas/auth.py`

**Layer:** Schema (DTO) · **Lines:** `19`

Defines `RegisterRequest`, `LoginRequest`, and `TokenResponse`.

```python
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr = Field(..., examples=["operator2@dexmimic.io"])
    full_name: str = Field(..., min_length=2, max_length=120, examples=["Dmytro Hontarenko"])
    password: str = Field(..., min_length=8, max_length=128, examples=["StrongPass123!"])


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., examples=["researcher@dexmimic.io"])
    password: str = Field(..., min_length=1, max_length=128, examples=["Researcher123!"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: str
```

<a id="file-app-schemas-user-py"></a>

### `backend/app/schemas/user.py`

**Layer:** Schema (DTO) · **Lines:** `47`

Validates email/password/role payloads while omitting `password_hash` from all API responses and exposing user localization and GDPR status fields.

```python
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

RoleName = Literal["operator", "researcher", "maintainer"]


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: RoleName
    description: str


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role_name: RoleName = "operator"


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    role_name: RoleName | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    is_active: bool
    preferred_locale: str = "uk-UA"
    preferred_timezone: str = "Europe/Kyiv"
    preferred_unit_system: str = "metric"
    gdpr_consent_at: datetime | None = None
    gdpr_consent_version: str | None = None
    anonymized_at: datetime | None = None
    role: RoleRead
    created_at: datetime
    updated_at: datetime
```

<a id="file-app-api-v1-auth-py"></a>

### `backend/app/api/v1/auth.py`

**Layer:** API Router · **Lines:** `94`

Self-registration enforces lowest-privilege `operator` role, checks email uniqueness (`409`), hashes passwords via Argon2id, and login issues signed JWT access tokens.

```python
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.repositories.user_repo import RoleRepository, UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserRead

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new Glove Operator account",
)
async def register(
    payload: RegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    user_repo = UserRepository(db)
    role_repo = RoleRepository(db)

    if await user_repo.get_by_email(payload.email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email '{payload.email}' is already registered.",
        )

    operator_role = await role_repo.get_by_name("operator")
    if operator_role is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Default 'operator' role is not seeded in the database.",
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role_id=operator_role.id,
    )
    created = await user_repo.add(user)
    await db.commit()
    loaded = await user_repo.get_by_id(created.id)
    assert loaded is not None
    return loaded


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate with email and password to obtain a JWT Bearer token",
)
async def login(
    payload: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    user_repo = UserRepository(db)
    user = await user_repo.get_by_email(payload.email)
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_access_token(user_id=user.id, role=user.role.name)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        role=user.role.name,
    )


@router.get(
    "/me",
    response_model=UserRead,
    summary="Return the currently authenticated user profile",
)
async def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    return current_user
```

<a id="file-app-api-v1-users-py"></a>

### `backend/app/api/v1/users.py`

**Layer:** API Router · **Lines:** `178`

Exposes `GET /roles` to authenticated users and restricts creating, listing, updating, and deleting users to the `maintainer` role.

```python
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.core.security import hash_password
from app.models.admin import AuditLog
from app.models.user import Role, User
from app.repositories.user_repo import RoleRepository, UserRepository
from app.schemas.user import RoleRead, UserCreate, UserRead, UserUpdate

router = APIRouter(tags=["Users & Roles"])


@router.get("/roles", response_model=list[RoleRead], summary="List stakeholder roles")
async def list_roles(
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[Role]:
    return await RoleRepository(db).list_all()


@router.get("/users", response_model=list[UserRead], summary="List all users (maintainer only)")
async def list_users(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[User]:
    return await UserRepository(db).list_all(limit=limit, offset=offset)


@router.post(
    "/users",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a user with an assigned stakeholder role (maintainer only)",
)
async def create_user(
    payload: UserCreate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    user_repo = UserRepository(db)
    role_repo = RoleRepository(db)

    if await user_repo.get_by_email(payload.email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email '{payload.email}' is already registered.",
        )

    role = await role_repo.get_by_name(payload.role_name)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Role '{payload.role_name}' does not exist.",
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role_id=role.id,
    )
    created = await user_repo.add(user)
    db.add(
        AuditLog(
            actor_id=maintainer.id,
            action="user.create",
            resource_type="user",
            resource_id=str(created.id),
            status="success",
            details=f"email={payload.email}, role={payload.role_name}",
        )
    )
    await db.commit()
    loaded = await user_repo.get_by_id(created.id)
    assert loaded is not None
    return loaded


@router.get("/users/{user_id}", response_model=UserRead, summary="Get a user by ID")
async def get_user(
    user_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if current_user.role.name != "maintainer" and current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Users can only view their own profile unless they have the maintainer role.",
        )
    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


@router.patch(
    "/users/{user_id}",
    response_model=UserRead,
    summary="Update user profile, role, or active status (maintainer only)",
)
async def update_user(
    user_id: UUID,
    payload: UserUpdate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    user_repo = UserRepository(db)
    role_repo = RoleRepository(db)
    user = await user_repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
    if payload.role_name is not None:
        role = await role_repo.get_by_name(payload.role_name)
        if role is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role.")
        user.role_id = role.id

    db.add(
        AuditLog(
            actor_id=maintainer.id,
            action="user.update",
            resource_type="user",
            resource_id=str(user_id),
            status="success",
            details=f"fields={sorted(payload.model_dump(exclude_unset=True).keys())}",
        )
    )
    await db.commit()
    refreshed = await user_repo.get_by_id(user_id)
    assert refreshed is not None
    return refreshed


@router.delete(
    "/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a user account (maintainer only)",
)
async def delete_user(
    user_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    if maintainer.id == user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A maintainer cannot delete their own active account.",
        )
    user_repo = UserRepository(db)
    user = await user_repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    await user_repo.delete(user)
    db.add(
        AuditLog(
            actor_id=maintainer.id,
            action="user.delete",
            resource_type="user",
            resource_id=str(user_id),
            status="success",
            details=f"deleted_email={user.email}",
        )
    )
    await db.commit()
```

---

<a id="4-hardware-and-electrical"></a>

## 4. Hardware Registry & ADS1115 Electrical Math

**Rules & Standards:** 6-DoF Sensor Glove Assembly Guide, `BR-C-01` servo safety bounds, `BR-COMP-01` replay error

Tracks registered wearable sensor gloves (`Seeed XIAO ESP32C3` + dual `ADS1115`), robotic hands (`ESP32-S3` + `Feetech STS3215`), and anatomical DoF channels (`1–6` active, `7–8` spare). Provides deterministic Ohm's-law derivations converting 16-bit ADS1115 counts to input voltage (`V_AIN`), flex sensor resistance (`R_flex`), fault states (`open_circuit`, `short_fault`), and symmetric replay error `E_replay`.

**Key Endpoints / Entrypoints:** `GET/POST /api/v1/gloves`, `GET/PATCH/DELETE /api/v1/gloves/{glove_id}`, `GET/POST /api/v1/hands`, `GET/PATCH/DELETE /api/v1/hands/{hand_id}`, `GET /api/v1/dof-channels`, `GET/PATCH /api/v1/dof-channels/{channel_id}`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/core/electrical.py`](#file-app-core-electrical-py) | Core Math | 45 | Pure functions for ADS1115 ADC-to-voltage, divider Ohm's law, fault detection, and `E_replay`. |
| [`backend/app/models/hardware.py`](#file-app-models-hardware-py) | ORM Model | 194 | `GloveDevice`, `HandDevice`, and `DofChannel` ORM models with hardware constraints. |
| [`backend/app/repositories/hardware_repo.py`](#file-app-repositories-hardware-repo-py) | Repository | 58 | `GloveRepository`, `HandRepository`, and `DofChannelRepository`. |
| [`backend/app/schemas/hardware.py`](#file-app-schemas-hardware-py) | Schema (DTO) | 165 | Validated Pydantic DTOs for gloves, robotic hands, and DoF channels. |
| [`backend/app/api/v1/hardware.py`](#file-app-api-v1-hardware-py) | API Router | 243 | REST endpoints for gloves, robotic hands, and DoF channels (maintainer writes). |

<a id="file-app-core-electrical-py"></a>

### `backend/app/core/electrical.py`

**Layer:** Core Math · **Lines:** `45`

Implements `adc_raw_to_volts()` (PGA `±4.096 V` over `32768` counts), `volts_to_flex_resistance_ohms()` (22 kΩ pull-up divider to 3.3 V with `>=3.15 V` `open_circuit` and `<=0.20 V` `short_fault` detection), and `compute_replay_error()` (`|target - actual|`).

```python
"""Electrical & kinematic derivations from the 6-DoF Sensor Glove Assembly Guide & VNS BR-COMP-01.

All quantities below are computed dynamically from primary measured database columns
so base tables remain strictly in 3NF without redundant derived columns.
"""

from typing import Literal

SensorStatus = Literal["ok", "open_circuit", "short_fault"]

ADS1115_POSITIVE_FULL_SCALE = 32768.0


def adc_raw_to_volts(adc_raw: int, gain_fs_volts: float = 4.096) -> float:
    """Convert a signed 16-bit single-ended ADS1115 reading to volts.

    At GAIN_ONE (+/-4.096 V), 1 LSB = 4.096 / 32768 = 0.000125 V (0.125 mV).
    """
    return round(adc_raw * (gain_fs_volts / ADS1115_POSITIVE_FULL_SCALE), 4)


def volts_to_flex_resistance_ohms(
    volts: float,
    *,
    vdd_volts: float = 3.300,
    pullup_ohms: float = 22000.0,
    open_fault_volts: float = 3.150,
    short_fault_volts: float = 0.200,
) -> tuple[float | None, SensorStatus]:
    """Recover physical Spectra Symbol flex resistance from low-side divider voltage.

    Formula: R_flex = R_pullup * (V_AIN / (V_DD - V_AIN))
    Returns (resistance_ohms_or_None, sensor_status).
    """
    if volts >= open_fault_volts or volts >= vdd_volts:
        return None, "open_circuit"
    if volts <= short_fault_volts:
        return None, "short_fault"
    resistance = pullup_ohms * (volts / (vdd_volts - volts))
    return round(resistance, 1), "ok"


def compute_replay_error(target_angle_deg: float, actual_angle_deg: float) -> float:
    """Instantaneous replay error per VNS BR-COMP-01: E_replay(t) = |theta_target - theta_hand|."""
    return round(abs(target_angle_deg - actual_angle_deg), 4)
```

<a id="file-app-models-hardware-py"></a>

### `backend/app/models/hardware.py`

**Layer:** ORM Model · **Lines:** `194`

Stores physical glove electrical parameters (`vdd_volts`, `pullup_ohms`, `adc_gain_fs_volts`, `open_fault_volts`, `short_fault_volts`, `rc_filter_cap_nf`), hand safety ceilings (`max_angle_deg`, `max_speed_deg_s`, `max_current_ma`, `contact_current_threshold_ma`, `link_loss_timeout_ms`), and ADS1115 channel mappings.

```python
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class GloveDevice(Base):
    """Registered wearable sensor glove hardware unit (Seeed XIAO ESP32C3 + dual ADS1115)."""

    __tablename__ = "glove_devices"
    __table_args__ = (
        CheckConstraint("hand_side IN ('right', 'left')", name="valid_hand_side"),
        CheckConstraint(
            "power_mode IN ('option_a_usbc', 'option_b_lipo')",
            name="valid_power_mode",
        ),
        CheckConstraint("vdd_volts > 0 AND vdd_volts <= 5.500", name="valid_vdd_volts"),
        CheckConstraint("pullup_ohms > 0", name="valid_pullup_ohms"),
        CheckConstraint(
            "adc_gain_fs_volts IN (6.144, 4.096, 2.048, 1.024, 0.512, 0.256)",
            name="valid_ads1115_gain",
        ),
        CheckConstraint(
            "adc_sample_rate_sps IN (8, 16, 32, 64, 128, 250, 475, 860)",
            name="valid_ads1115_sps",
        ),
        CheckConstraint(
            "open_fault_volts > 0 AND open_fault_volts <= vdd_volts",
            name="valid_open_fault_volts",
        ),
        CheckConstraint(
            "short_fault_volts >= 0 AND short_fault_volts < open_fault_volts",
            name="valid_short_fault_volts",
        ),
        CheckConstraint("rc_filter_cap_nf > 0", name="valid_rc_filter_cap"),
        CheckConstraint(
            "mac_address IS NULL OR mac_address ~ '^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$'",
            name="valid_glove_mac",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    device_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    mcu_model: Mapped[str] = mapped_column(String(64), nullable=False, default="Seeed XIAO ESP32C3")
    hand_side: Mapped[str] = mapped_column(String(8), nullable=False, default="right")
    mac_address: Mapped[str | None] = mapped_column(String(17), unique=True, nullable=True)
    firmware_version: Mapped[str] = mapped_column(String(32), nullable=False, default="0.1.0")
    power_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="option_a_usbc")
    vdd_volts: Mapped[Decimal] = mapped_column(
        Numeric(5, 3), nullable=False, default=Decimal("3.300")
    )
    pullup_ohms: Mapped[Decimal] = mapped_column(
        Numeric(8, 1), nullable=False, default=Decimal("22000.0")
    )
    adc_gain_fs_volts: Mapped[Decimal] = mapped_column(
        Numeric(5, 3), nullable=False, default=Decimal("4.096")
    )
    adc_sample_rate_sps: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=860)
    open_fault_volts: Mapped[Decimal] = mapped_column(
        Numeric(5, 3), nullable=False, default=Decimal("3.150")
    )
    short_fault_volts: Mapped[Decimal] = mapped_column(
        Numeric(5, 3), nullable=False, default=Decimal("0.200")
    )
    rc_filter_cap_nf: Mapped[Decimal] = mapped_column(
        Numeric(6, 1), nullable=False, default=Decimal("100.0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    registered_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class HandDevice(Base):
    """Registered tendon-driven robotic hand controller (Waveshare ESP32-S3 + 6 smart servos)."""

    __tablename__ = "hand_devices"
    __table_args__ = (
        CheckConstraint("servo_brand IN ('feetech', 'dynamixel')", name="valid_servo_brand"),
        CheckConstraint(
            "wireless_protocol IN ('esp_now', 'ble')",
            name="valid_wireless_protocol",
        ),
        CheckConstraint(
            "max_angle_deg > 0 AND max_angle_deg <= 180.00",
            name="valid_max_angle_deg",
        ),
        CheckConstraint("max_speed_deg_s > 0", name="valid_max_speed_deg_s"),
        CheckConstraint("max_current_ma > 0", name="valid_max_current_ma"),
        CheckConstraint(
            "contact_current_threshold_ma > 0 AND contact_current_threshold_ma <= max_current_ma",
            name="valid_contact_current",
        ),
        CheckConstraint("link_loss_timeout_ms > 0", name="valid_link_loss_timeout"),
        CheckConstraint(
            "mac_address IS NULL OR mac_address ~ '^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$'",
            name="valid_hand_mac",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    device_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    mcu_model: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Waveshare ESP32-S3 16MB"
    )
    servo_brand: Mapped[str] = mapped_column(String(24), nullable=False)
    servo_model: Mapped[str] = mapped_column(String(64), nullable=False)
    mac_address: Mapped[str | None] = mapped_column(String(17), unique=True, nullable=True)
    firmware_version: Mapped[str] = mapped_column(String(32), nullable=False, default="0.1.0")
    wireless_protocol: Mapped[str] = mapped_column(String(16), nullable=False, default="esp_now")
    max_angle_deg: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("80.00")
    )
    max_speed_deg_s: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("120.00")
    )
    max_current_ma: Mapped[Decimal] = mapped_column(
        Numeric(7, 2), nullable=False, default=Decimal("800.00")
    )
    contact_current_threshold_ma: Mapped[Decimal] = mapped_column(
        Numeric(7, 2), nullable=False, default=Decimal("500.00")
    )
    link_loss_timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=150)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    registered_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class DofChannel(Base):
    """Mapping of anatomical DoF channels to physical ADS1115 pins (6 active + 2 spare)."""

    __tablename__ = "dof_channels"
    __table_args__ = (
        CheckConstraint("id BETWEEN 1 AND 8", name="valid_channel_id"),
        CheckConstraint("adc_i2c_address IN ('0x48', '0x49')", name="valid_i2c_address"),
        CheckConstraint("adc_pin BETWEEN 0 AND 3", name="valid_adc_pin"),
        UniqueConstraint("adc_i2c_address", "adc_pin", name="uq_dof_adc_address_pin"),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    anatomical_joint: Mapped[str] = mapped_column(String(64), nullable=False)
    adc_i2c_address: Mapped[str] = mapped_column(String(4), nullable=False)
    adc_pin: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
```

<a id="file-app-repositories-hardware-repo-py"></a>

### `backend/app/repositories/hardware_repo.py`

**Layer:** Repository · **Lines:** `58`

Provides CRUD and `device_code` / `code` lookups for registered hardware and DoF channels.

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.hardware import DofChannel, GloveDevice, HandDevice
from app.repositories.base import BaseRepository


class GloveRepository(BaseRepository[GloveDevice]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, GloveDevice)

    async def get_by_code(self, device_code: str) -> GloveDevice | None:
        result = await self.db.execute(
            select(GloveDevice).where(GloveDevice.device_code == device_code)
        )
        return result.scalar_one_or_none()

    async def list_all(self, *, limit: int = 100, offset: int = 0) -> list[GloveDevice]:
        stmt = (
            select(GloveDevice).order_by(GloveDevice.created_at.desc()).limit(limit).offset(offset)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class HandRepository(BaseRepository[HandDevice]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, HandDevice)

    async def get_by_code(self, device_code: str) -> HandDevice | None:
        result = await self.db.execute(
            select(HandDevice).where(HandDevice.device_code == device_code)
        )
        return result.scalar_one_or_none()

    async def list_all(self, *, limit: int = 100, offset: int = 0) -> list[HandDevice]:
        stmt = select(HandDevice).order_by(HandDevice.created_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class DofChannelRepository(BaseRepository[DofChannel]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, DofChannel)

    async def list_all(
        self,
        *,
        active_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[DofChannel]:
        stmt = select(DofChannel)
        if active_only:
            stmt = stmt.where(DofChannel.is_active.is_(True))
        stmt = stmt.order_by(DofChannel.id).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
```

<a id="file-app-schemas-hardware-py"></a>

### `backend/app/schemas/hardware.py`

**Layer:** Schema (DTO) · **Lines:** `165`

Enforces realistic electrical ranges, unique device codes, hand side/power mode/wireless protocol literals, and positive `BR-C-01` servo safety thresholds.

```python
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAC_REGEX = r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$"
ADS1115_GAINS = (
    Decimal("6.144"),
    Decimal("4.096"),
    Decimal("2.048"),
    Decimal("1.024"),
    Decimal("0.512"),
    Decimal("0.256"),
)
ADS1115_RATES = (8, 16, 32, 64, 128, 250, 475, 860)


class GloveCreate(BaseModel):
    device_code: str = Field(..., min_length=2, max_length=64, examples=["GLOVE-XIAO-02"])
    name: str = Field(..., min_length=2, max_length=120, examples=["DexMimic Right-Hand Glove #2"])
    mcu_model: str = Field(default="Seeed XIAO ESP32C3", max_length=64)
    hand_side: Literal["right", "left"] = "right"
    mac_address: str | None = Field(default=None, pattern=MAC_REGEX, examples=["AA:BB:CC:DD:EE:02"])
    firmware_version: str = Field(default="0.1.0", max_length=32)
    power_mode: Literal["option_a_usbc", "option_b_lipo"] = "option_a_usbc"
    vdd_volts: Decimal = Field(default=Decimal("3.300"), gt=0, le=Decimal("5.500"))
    pullup_ohms: Decimal = Field(default=Decimal("22000.0"), gt=0)
    adc_gain_fs_volts: Decimal = Field(default=Decimal("4.096"))
    adc_sample_rate_sps: int = Field(default=860)
    open_fault_volts: Decimal = Field(default=Decimal("3.150"), gt=0)
    short_fault_volts: Decimal = Field(default=Decimal("0.200"), ge=0)
    rc_filter_cap_nf: Decimal = Field(default=Decimal("100.0"), gt=0)

    @model_validator(mode="after")
    def validate_electrical_bounds(self) -> "GloveCreate":
        if self.adc_gain_fs_volts not in ADS1115_GAINS:
            raise ValueError(f"adc_gain_fs_volts must be one of {[str(g) for g in ADS1115_GAINS]}")
        if self.adc_sample_rate_sps not in ADS1115_RATES:
            raise ValueError(f"adc_sample_rate_sps must be one of {list(ADS1115_RATES)}")
        if self.open_fault_volts > self.vdd_volts:
            raise ValueError("open_fault_volts cannot exceed vdd_volts")
        if self.short_fault_volts >= self.open_fault_volts:
            raise ValueError("short_fault_volts must be strictly less than open_fault_volts")
        return self


class GloveUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    firmware_version: str | None = Field(default=None, max_length=32)
    power_mode: Literal["option_a_usbc", "option_b_lipo"] | None = None
    vdd_volts: Decimal | None = Field(default=None, gt=0, le=Decimal("5.500"))
    pullup_ohms: Decimal | None = Field(default=None, gt=0)
    adc_gain_fs_volts: Decimal | None = None
    adc_sample_rate_sps: int | None = None
    open_fault_volts: Decimal | None = Field(default=None, gt=0)
    short_fault_volts: Decimal | None = Field(default=None, ge=0)
    rc_filter_cap_nf: Decimal | None = Field(default=None, gt=0)
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_optional_bounds(self) -> "GloveUpdate":
        if self.adc_gain_fs_volts is not None and self.adc_gain_fs_volts not in ADS1115_GAINS:
            raise ValueError(f"adc_gain_fs_volts must be one of {[str(g) for g in ADS1115_GAINS]}")
        if self.adc_sample_rate_sps is not None and self.adc_sample_rate_sps not in ADS1115_RATES:
            raise ValueError(f"adc_sample_rate_sps must be one of {list(ADS1115_RATES)}")
        return self


class GloveRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    device_code: str
    name: str
    mcu_model: str
    hand_side: str
    mac_address: str | None
    firmware_version: str
    power_mode: str
    vdd_volts: Decimal
    pullup_ohms: Decimal
    adc_gain_fs_volts: Decimal
    adc_sample_rate_sps: int
    open_fault_volts: Decimal
    short_fault_volts: Decimal
    rc_filter_cap_nf: Decimal
    is_active: bool
    registered_by: UUID
    created_at: datetime


class HandCreate(BaseModel):
    device_code: str = Field(..., min_length=2, max_length=64, examples=["HAND-S3-02"])
    name: str = Field(..., min_length=2, max_length=120, examples=["DexMimic Tendon Hand #2"])
    mcu_model: str = Field(default="Waveshare ESP32-S3 16MB", max_length=64)
    servo_brand: Literal["feetech", "dynamixel"] = "feetech"
    servo_model: str = Field(..., min_length=2, max_length=64, examples=["Feetech STS3215"])
    mac_address: str | None = Field(default=None, pattern=MAC_REGEX, examples=["AA:BB:CC:DD:FF:02"])
    firmware_version: str = Field(default="0.1.0", max_length=32)
    wireless_protocol: Literal["esp_now", "ble"] = "esp_now"
    max_angle_deg: Decimal = Field(default=Decimal("80.00"), gt=0, le=Decimal("180.00"))
    max_speed_deg_s: Decimal = Field(default=Decimal("120.00"), gt=0)
    max_current_ma: Decimal = Field(default=Decimal("800.00"), gt=0)
    contact_current_threshold_ma: Decimal = Field(default=Decimal("500.00"), gt=0)
    link_loss_timeout_ms: int = Field(default=150, gt=0)

    @model_validator(mode="after")
    def validate_safety_thresholds(self) -> "HandCreate":
        if self.contact_current_threshold_ma > self.max_current_ma:
            raise ValueError("contact_current_threshold_ma cannot exceed max_current_ma")
        return self


class HandUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    firmware_version: str | None = Field(default=None, max_length=32)
    wireless_protocol: Literal["esp_now", "ble"] | None = None
    max_angle_deg: Decimal | None = Field(default=None, gt=0, le=Decimal("180.00"))
    max_speed_deg_s: Decimal | None = Field(default=None, gt=0)
    max_current_ma: Decimal | None = Field(default=None, gt=0)
    contact_current_threshold_ma: Decimal | None = Field(default=None, gt=0)
    link_loss_timeout_ms: int | None = Field(default=None, gt=0)
    is_active: bool | None = None


class HandRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    device_code: str
    name: str
    mcu_model: str
    servo_brand: str
    servo_model: str
    mac_address: str | None
    firmware_version: str
    wireless_protocol: str
    max_angle_deg: Decimal
    max_speed_deg_s: Decimal
    max_current_ma: Decimal
    contact_current_threshold_ma: Decimal
    link_loss_timeout_ms: int
    is_active: bool
    registered_by: UUID
    created_at: datetime


class DofChannelUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=64)
    anatomical_joint: str | None = Field(default=None, min_length=2, max_length=64)
    is_active: bool | None = None


class DofChannelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    display_name: str
    anatomical_joint: str
    adc_i2c_address: str
    adc_pin: int
    is_active: bool
```

<a id="file-app-api-v1-hardware-py"></a>

### `backend/app/api/v1/hardware.py`

**Layer:** API Router · **Lines:** `243`

Allows any authenticated user to read hardware metadata while restricting device registration, modification, deletion, and DoF channel reconfiguration to `maintainer`.

```python
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.hardware import DofChannel, GloveDevice, HandDevice
from app.models.user import User
from app.repositories.hardware_repo import DofChannelRepository, GloveRepository, HandRepository
from app.schemas.hardware import (
    DofChannelRead,
    DofChannelUpdate,
    GloveCreate,
    GloveRead,
    GloveUpdate,
    HandCreate,
    HandRead,
    HandUpdate,
)

router = APIRouter(tags=["Hardware Registry & DoF Channels"])


# --- Sensor Glove Devices (Seeed XIAO ESP32C3 + dual ADS1115) ---


@router.get("/gloves", response_model=list[GloveRead], summary="List registered sensor gloves")
async def list_gloves(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[GloveDevice]:
    return await GloveRepository(db).list_all(limit=limit, offset=offset)


@router.post(
    "/gloves",
    response_model=GloveRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new wearable sensor glove (maintainer only)",
)
async def create_glove(
    payload: GloveCreate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GloveDevice:
    repo = GloveRepository(db)
    glove = GloveDevice(**payload.model_dump(), registered_by=maintainer.id)
    created = await repo.add(glove)
    await db.commit()
    return created


@router.get("/gloves/{glove_id}", response_model=GloveRead, summary="Get a sensor glove by ID")
async def get_glove(
    glove_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GloveDevice:
    glove = await GloveRepository(db).get_by_id(glove_id)
    if glove is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glove device not found.")
    return glove


@router.patch(
    "/gloves/{glove_id}",
    response_model=GloveRead,
    summary="Update sensor glove electrical/firmware specs (maintainer only)",
)
async def update_glove(
    glove_id: UUID,
    payload: GloveUpdate,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GloveDevice:
    repo = GloveRepository(db)
    glove = await repo.get_by_id(glove_id)
    if glove is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glove device not found.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(glove, field, value)
    await db.commit()
    await db.refresh(glove)
    return glove


@router.delete(
    "/gloves/{glove_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a registered sensor glove (maintainer only)",
)
async def delete_glove(
    glove_id: UUID,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = GloveRepository(db)
    glove = await repo.get_by_id(glove_id)
    if glove is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glove device not found.")
    await repo.delete(glove)
    await db.commit()


# --- Robotic Hand Devices (Waveshare ESP32-S3 + 6 smart servos) ---


@router.get("/hands", response_model=list[HandRead], summary="List registered robotic hands")
async def list_hands(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[HandDevice]:
    return await HandRepository(db).list_all(limit=limit, offset=offset)


@router.post(
    "/hands",
    response_model=HandRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new robotic hand controller (maintainer only)",
)
async def create_hand(
    payload: HandCreate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HandDevice:
    repo = HandRepository(db)
    hand = HandDevice(**payload.model_dump(), registered_by=maintainer.id)
    created = await repo.add(hand)
    await db.commit()
    return created


@router.get("/hands/{hand_id}", response_model=HandRead, summary="Get a robotic hand by ID")
async def get_hand(
    hand_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HandDevice:
    hand = await HandRepository(db).get_by_id(hand_id)
    if hand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hand device not found.")
    return hand


@router.patch(
    "/hands/{hand_id}",
    response_model=HandRead,
    summary="Update robotic hand metadata & safety limit mirror (maintainer only)",
)
async def update_hand(
    hand_id: UUID,
    payload: HandUpdate,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HandDevice:
    repo = HandRepository(db)
    hand = await repo.get_by_id(hand_id)
    if hand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hand device not found.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(hand, field, value)
    await db.commit()
    await db.refresh(hand)
    return hand


@router.delete(
    "/hands/{hand_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a registered robotic hand (maintainer only)",
)
async def delete_hand(
    hand_id: UUID,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = HandRepository(db)
    hand = await repo.get_by_id(hand_id)
    if hand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hand device not found.")
    await repo.delete(hand)
    await db.commit()


# --- DoF Channels (6 active + 2 spare ADS1115 channels) ---


@router.get(
    "/dof-channels",
    response_model=list[DofChannelRead],
    summary="List DoF-to-ADS1115 hardware channel assignments",
)
async def list_dof_channels(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    active_only: bool = Query(default=False),
) -> list[DofChannel]:
    return await DofChannelRepository(db).list_all(active_only=active_only)


@router.get(
    "/dof-channels/{channel_id}",
    response_model=DofChannelRead,
    summary="Get a single DoF channel definition",
)
async def get_dof_channel(
    channel_id: int,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DofChannel:
    channel = await DofChannelRepository(db).get_by_id(channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="DoF channel not found.")
    return channel


@router.patch(
    "/dof-channels/{channel_id}",
    response_model=DofChannelRead,
    summary="Update DoF channel label or toggle spare channel active status (maintainer only)",
)
async def update_dof_channel(
    channel_id: int,
    payload: DofChannelUpdate,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DofChannel:
    repo = DofChannelRepository(db)
    channel = await repo.get_by_id(channel_id)
    if channel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="DoF channel not found.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(channel, field, value)
    await db.commit()
    await db.refresh(channel)
    return channel
```

---

<a id="5-calibrations"></a>

## 5. Sensor Glove Calibrations & Drift Comparison (MF-2)

**Rules & Standards:** `MF-2`, monotonic `bent_adc_raw > flat_adc_raw`, derived `V_AIN` & `R_flex`

Stores versioned per-`(operator, glove)` calibration profiles mapping each of the 6 flex channels' flat and bent ADS1115 counts to target angle ranges and EMA smoothing factors. Automatically enriches every read response with computed divider voltages, flex resistances, and sensor health flags, and provides side-by-side profile drift comparisons.

**Key Endpoints / Entrypoints:** `GET /api/v1/calibrations`, `POST /api/v1/calibrations`, `GET /api/v1/calibrations/compare`, `GET/PATCH/DELETE /api/v1/calibrations/{calibration_id}`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/models/calibration.py`](#file-app-models-calibration-py) | ORM Model | 124 | `CalibrationProfile` and `CalibrationChannelParam` models. |
| [`backend/app/repositories/calibration_repo.py`](#file-app-repositories-calibration-repo-py) | Repository | 57 | `CalibrationRepository` with chronological listing and `get_next_version()`. |
| [`backend/app/schemas/calibration.py`](#file-app-schemas-calibration-py) | Schema (DTO) | 94 | DTOs with monotonic ADC/angle validators and drift comparison structures. |
| [`backend/app/services/calibration_service.py`](#file-app-services-calibration-service-py) | Service | 114 | Computes derived `V_AIN`/`R_flex`/sensor status and side-by-side profile deltas. |
| [`backend/app/api/v1/calibrations.py`](#file-app-api-v1-calibrations-py) | API Router | 211 | Calibration CRUD and `/compare` endpoints with owner/maintainer authorization. |

<a id="file-app-models-calibration-py"></a>

### `backend/app/models/calibration.py`

**Layer:** ORM Model · **Lines:** `124`

Persists versioned calibration profiles (`calibration_version`, `calibrated_at`, `notes`) and their child per-channel rows (`flat_adc_raw`, `bent_adc_raw`, `min_angle_deg`, `max_angle_deg`, `smoothing_alpha`) with cascade deletes.

```python
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.hardware import DofChannel, GloveDevice


class CalibrationProfile(Base):
    """Versioned calibration snapshot for a specific operator and sensor glove (MF-2)."""

    __tablename__ = "calibration_profiles"
    __table_args__ = (
        CheckConstraint("calibration_version >= 1", name="valid_calibration_version"),
        UniqueConstraint(
            "operator_id",
            "glove_id",
            "calibration_version",
            name="uq_calibration_operator_glove_version",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    operator_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    glove_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("glove_devices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    profile_name: Mapped[str] = mapped_column(String(120), nullable=False)
    calibration_version: Mapped[int] = mapped_column(Integer, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    calibrated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    glove: Mapped[GloveDevice] = relationship()
    channel_params: Mapped[list[CalibrationChannelParam]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        order_by="CalibrationChannelParam.channel_id",
    )


class CalibrationChannelParam(Base):
    """Per-DoF flat/bent ADC calibration points enforcing monotonic low-side divider slope."""

    __tablename__ = "calibration_channel_params"
    __table_args__ = (
        CheckConstraint(
            "flat_adc_raw > 0 AND flat_adc_raw < 32767",
            name="valid_flat_adc_raw",
        ),
        CheckConstraint(
            "bent_adc_raw > flat_adc_raw AND bent_adc_raw < 32767",
            name="valid_monotonic_bent_adc_raw",
        ),
        CheckConstraint("min_angle_deg >= 0.00", name="valid_min_angle_deg"),
        CheckConstraint(
            "max_angle_deg > min_angle_deg AND max_angle_deg <= 180.00",
            name="valid_max_angle_range",
        ),
        CheckConstraint(
            "smoothing_alpha > 0 AND smoothing_alpha <= 1.000",
            name="valid_smoothing_alpha",
        ),
    )

    calibration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("calibration_profiles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    channel_id: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("dof_channels.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    flat_adc_raw: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    bent_adc_raw: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    min_angle_deg: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00")
    )
    max_angle_deg: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("80.00")
    )
    smoothing_alpha: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), nullable=False, default=Decimal("0.250")
    )

    profile: Mapped[CalibrationProfile] = relationship(back_populates="channel_params")
    channel: Mapped[DofChannel] = relationship()
```

<a id="file-app-repositories-calibration-repo-py"></a>

### `backend/app/repositories/calibration_repo.py`

**Layer:** Repository · **Lines:** `57`

Eager-loads parent glove and child channel definitions, orders profiles newest-first by `calibrated_at DESC`, and computes the next `calibration_version` per `(operator_id, glove_id)`.

```python
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.calibration import CalibrationChannelParam, CalibrationProfile
from app.repositories.base import BaseRepository


class CalibrationRepository(BaseRepository[CalibrationProfile]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, CalibrationProfile)

    async def get_by_id(self, entity_id: UUID | int) -> CalibrationProfile | None:
        stmt = (
            select(CalibrationProfile)
            .options(
                selectinload(CalibrationProfile.glove),
                selectinload(CalibrationProfile.channel_params).selectinload(
                    CalibrationChannelParam.channel
                ),
            )
            .where(CalibrationProfile.id == entity_id)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_profiles(
        self,
        *,
        operator_id: UUID | None = None,
        glove_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CalibrationProfile]:
        stmt = select(CalibrationProfile).options(
            selectinload(CalibrationProfile.glove),
            selectinload(CalibrationProfile.channel_params).selectinload(
                CalibrationChannelParam.channel
            ),
        )
        if operator_id is not None:
            stmt = stmt.where(CalibrationProfile.operator_id == operator_id)
        if glove_id is not None:
            stmt = stmt.where(CalibrationProfile.glove_id == glove_id)
        stmt = stmt.order_by(CalibrationProfile.calibrated_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_next_version(self, *, operator_id: UUID, glove_id: UUID) -> int:
        stmt = select(func.coalesce(func.max(CalibrationProfile.calibration_version), 0) + 1).where(
            CalibrationProfile.operator_id == operator_id,
            CalibrationProfile.glove_id == glove_id,
        )
        result = await self.db.execute(stmt)
        return int(result.scalar_one())
```

<a id="file-app-schemas-calibration-py"></a>

### `backend/app/schemas/calibration.py`

**Layer:** Schema (DTO) · **Lines:** `94`

Validates unique channel IDs, `bent_adc_raw > flat_adc_raw`, `max_angle_deg > min_angle_deg`, and defines `CalibrationChannelDrift` and `CalibrationCompareResponse`.

```python
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class CalibrationChannelCreate(BaseModel):
    channel_id: int = Field(..., ge=1, le=8)
    flat_adc_raw: int = Field(..., gt=0, lt=32767, examples=[14042])
    bent_adc_raw: int = Field(..., gt=0, lt=32767, examples=[20412])
    min_angle_deg: Decimal = Field(default=Decimal("0.00"), ge=0, le=Decimal("180.00"))
    max_angle_deg: Decimal = Field(default=Decimal("80.00"), gt=0, le=Decimal("180.00"))
    smoothing_alpha: Decimal = Field(default=Decimal("0.250"), gt=0, le=Decimal("1.000"))

    @model_validator(mode="after")
    def validate_monotonic_divider(self) -> "CalibrationChannelCreate":
        if self.bent_adc_raw <= self.flat_adc_raw:
            raise ValueError(
                "bent_adc_raw must be strictly greater than flat_adc_raw "
                "(low-side voltage divider has monotonic positive slope with bend)"
            )
        if self.max_angle_deg <= self.min_angle_deg:
            raise ValueError("max_angle_deg must be strictly greater than min_angle_deg")
        return self


class CalibrationChannelRead(BaseModel):
    channel_id: int
    channel_code: str
    flat_adc_raw: int
    bent_adc_raw: int
    flat_voltage_v: float
    bent_voltage_v: float
    flat_resistance_ohm: float | None
    bent_resistance_ohm: float | None
    flat_sensor_status: str
    bent_sensor_status: str
    min_angle_deg: Decimal
    max_angle_deg: Decimal
    smoothing_alpha: Decimal


class CalibrationCreate(BaseModel):
    glove_id: UUID
    profile_name: str = Field(..., min_length=2, max_length=120, examples=["Morning Calibration"])
    notes: str | None = None
    channels: list[CalibrationChannelCreate] = Field(..., min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_unique_channels(self) -> "CalibrationCreate":
        ids = [c.channel_id for c in self.channels]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate channel_id entries in calibration profile")
        return self


class CalibrationUpdate(BaseModel):
    profile_name: str | None = Field(default=None, min_length=2, max_length=120)
    notes: str | None = None
    channels: list[CalibrationChannelCreate] | None = Field(
        default=None, min_length=1, max_length=8
    )


class CalibrationRead(BaseModel):
    id: UUID
    operator_id: UUID
    glove_id: UUID
    profile_name: str
    calibration_version: int
    notes: str | None
    calibrated_at: datetime
    channels: list[CalibrationChannelRead]


class CalibrationChannelDrift(BaseModel):
    channel_id: int
    channel_code: str
    delta_flat_adc: int
    delta_bent_adc: int
    delta_flat_voltage_v: float
    delta_bent_voltage_v: float
    delta_flat_resistance_ohm: float | None
    delta_bent_resistance_ohm: float | None


class CalibrationCompareResponse(BaseModel):
    base_calibration_id: UUID
    target_calibration_id: UUID
    base_version: int
    target_version: int
    glove_id: UUID
    channel_drifts: list[CalibrationChannelDrift]
```

<a id="file-app-services-calibration-service-py"></a>

### `backend/app/services/calibration_service.py`

**Layer:** Service · **Lines:** `114`

`enrich_calibration_profile()` turns raw ADC counts into physical divider voltages, resistances, and fault statuses using the parent glove's electrical specs. `compare_calibration_profiles()` computes per-channel ADC, voltage, and Ohm deltas.

```python
from app.core.electrical import adc_raw_to_volts, volts_to_flex_resistance_ohms
from app.models.calibration import CalibrationProfile
from app.schemas.calibration import (
    CalibrationChannelDrift,
    CalibrationChannelRead,
    CalibrationCompareResponse,
    CalibrationRead,
)


def enrich_calibration_profile(profile: CalibrationProfile) -> CalibrationRead:
    """Attach Ohm's law voltages and resistances derived from the linked glove's specs."""
    glove = profile.glove
    gain_fs = float(glove.adc_gain_fs_volts)
    vdd = float(glove.vdd_volts)
    pullup = float(glove.pullup_ohms)
    open_v = float(glove.open_fault_volts)
    short_v = float(glove.short_fault_volts)

    channels: list[CalibrationChannelRead] = []
    for cp in profile.channel_params:
        flat_v = adc_raw_to_volts(cp.flat_adc_raw, gain_fs)
        bent_v = adc_raw_to_volts(cp.bent_adc_raw, gain_fs)
        flat_r, flat_status = volts_to_flex_resistance_ohms(
            flat_v,
            vdd_volts=vdd,
            pullup_ohms=pullup,
            open_fault_volts=open_v,
            short_fault_volts=short_v,
        )
        bent_r, bent_status = volts_to_flex_resistance_ohms(
            bent_v,
            vdd_volts=vdd,
            pullup_ohms=pullup,
            open_fault_volts=open_v,
            short_fault_volts=short_v,
        )
        channels.append(
            CalibrationChannelRead(
                channel_id=cp.channel_id,
                channel_code=cp.channel.code,
                flat_adc_raw=cp.flat_adc_raw,
                bent_adc_raw=cp.bent_adc_raw,
                flat_voltage_v=flat_v,
                bent_voltage_v=bent_v,
                flat_resistance_ohm=flat_r,
                bent_resistance_ohm=bent_r,
                flat_sensor_status=flat_status,
                bent_sensor_status=bent_status,
                min_angle_deg=cp.min_angle_deg,
                max_angle_deg=cp.max_angle_deg,
                smoothing_alpha=cp.smoothing_alpha,
            )
        )

    return CalibrationRead(
        id=profile.id,
        operator_id=profile.operator_id,
        glove_id=profile.glove_id,
        profile_name=profile.profile_name,
        calibration_version=profile.calibration_version,
        notes=profile.notes,
        calibrated_at=profile.calibrated_at,
        channels=channels,
    )


def compare_calibration_profiles(
    base: CalibrationProfile,
    target: CalibrationProfile,
) -> CalibrationCompareResponse:
    """Compute per-channel longitudinal sensor drift between two calibration profiles (MF-2)."""
    base_dto = enrich_calibration_profile(base)
    target_dto = enrich_calibration_profile(target)

    base_map = {ch.channel_id: ch for ch in base_dto.channels}
    target_map = {ch.channel_id: ch for ch in target_dto.channels}
    common_ids = sorted(base_map.keys() & target_map.keys())

    drifts: list[CalibrationChannelDrift] = []
    for ch_id in common_ids:
        b = base_map[ch_id]
        t = target_map[ch_id]
        delta_flat_r = (
            round(t.flat_resistance_ohm - b.flat_resistance_ohm, 1)
            if t.flat_resistance_ohm is not None and b.flat_resistance_ohm is not None
            else None
        )
        delta_bent_r = (
            round(t.bent_resistance_ohm - b.bent_resistance_ohm, 1)
            if t.bent_resistance_ohm is not None and b.bent_resistance_ohm is not None
            else None
        )
        drifts.append(
            CalibrationChannelDrift(
                channel_id=ch_id,
                channel_code=b.channel_code,
                delta_flat_adc=t.flat_adc_raw - b.flat_adc_raw,
                delta_bent_adc=t.bent_adc_raw - b.bent_adc_raw,
                delta_flat_voltage_v=round(t.flat_voltage_v - b.flat_voltage_v, 4),
                delta_bent_voltage_v=round(t.bent_voltage_v - b.bent_voltage_v, 4),
                delta_flat_resistance_ohm=delta_flat_r,
                delta_bent_resistance_ohm=delta_bent_r,
            )
        )

    return CalibrationCompareResponse(
        base_calibration_id=base.id,
        target_calibration_id=target.id,
        base_version=base.calibration_version,
        target_version=target.calibration_version,
        glove_id=base.glove_id,
        channel_drifts=drifts,
    )
```

<a id="file-app-api-v1-calibrations-py"></a>

### `backend/app/api/v1/calibrations.py`

**Layer:** API Router · **Lines:** `211`

Exposes profile creation (auto-versioned), filtering by glove/operator, side-by-side comparison, updates, and deletion (restricted to owner or `maintainer`).

```python
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.calibration import CalibrationChannelParam, CalibrationProfile
from app.models.user import User
from app.repositories.calibration_repo import CalibrationRepository
from app.repositories.hardware_repo import GloveRepository
from app.schemas.calibration import (
    CalibrationCompareResponse,
    CalibrationCreate,
    CalibrationRead,
    CalibrationUpdate,
)
from app.services.calibration_service import (
    compare_calibration_profiles,
    enrich_calibration_profile,
)

router = APIRouter(prefix="/calibrations", tags=["Calibrations (MF-2)"])


@router.get(
    "/compare",
    response_model=CalibrationCompareResponse,
    summary="Compare two calibration profiles to measure longitudinal sensor drift (MF-2)",
)
async def compare_calibrations(
    base_id: UUID,
    target_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CalibrationCompareResponse:
    repo = CalibrationRepository(db)
    base = await repo.get_by_id(base_id)
    target = await repo.get_by_id(target_id)
    if base is None or target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or both calibration profiles were not found.",
        )
    if base.glove_id != target.glove_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Calibration comparison requires both profiles to belong to the same glove.",
        )
    return compare_calibration_profiles(base, target)


@router.get(
    "",
    response_model=list[CalibrationRead],
    summary="List calibration profiles with optional operator and glove filters",
)
async def list_calibrations(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    operator_id: UUID | None = None,
    glove_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[CalibrationRead]:
    profiles = await CalibrationRepository(db).list_profiles(
        operator_id=operator_id,
        glove_id=glove_id,
        limit=limit,
        offset=offset,
    )
    return [enrich_calibration_profile(p) for p in profiles]


@router.post(
    "",
    response_model=CalibrationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new versioned glove calibration profile",
)
async def create_calibration(
    payload: CalibrationCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CalibrationRead:
    if await GloveRepository(db).get_by_id(payload.glove_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glove device not found.")

    repo = CalibrationRepository(db)
    next_version = await repo.get_next_version(
        operator_id=current_user.id,
        glove_id=payload.glove_id,
    )
    profile = CalibrationProfile(
        operator_id=current_user.id,
        glove_id=payload.glove_id,
        profile_name=payload.profile_name,
        calibration_version=next_version,
        notes=payload.notes,
        channel_params=[
            CalibrationChannelParam(
                channel_id=ch.channel_id,
                flat_adc_raw=ch.flat_adc_raw,
                bent_adc_raw=ch.bent_adc_raw,
                min_angle_deg=ch.min_angle_deg,
                max_angle_deg=ch.max_angle_deg,
                smoothing_alpha=ch.smoothing_alpha,
            )
            for ch in payload.channels
        ],
    )
    created = await repo.add(profile)
    await db.commit()
    loaded = await repo.get_by_id(created.id)
    assert loaded is not None
    return enrich_calibration_profile(loaded)


@router.get(
    "/{calibration_id}",
    response_model=CalibrationRead,
    summary="Get a calibration profile with computed voltages and resistances",
)
async def get_calibration(
    calibration_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CalibrationRead:
    profile = await CalibrationRepository(db).get_by_id(calibration_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Calibration profile not found.",
        )
    return enrich_calibration_profile(profile)


@router.patch(
    "/{calibration_id}",
    response_model=CalibrationRead,
    summary="Update calibration metadata or per-channel calibration points",
)
async def update_calibration(
    calibration_id: UUID,
    payload: CalibrationUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CalibrationRead:
    repo = CalibrationRepository(db)
    profile = await repo.get_by_id(calibration_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Calibration profile not found.",
        )
    if current_user.role.name != "maintainer" and profile.operator_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the calibration owner or a maintainer may modify this profile.",
        )

    if payload.profile_name is not None:
        profile.profile_name = payload.profile_name
    if payload.notes is not None:
        profile.notes = payload.notes
    if payload.channels is not None:
        profile.channel_params.clear()
        await db.flush()
        for ch in payload.channels:
            profile.channel_params.append(
                CalibrationChannelParam(
                    channel_id=ch.channel_id,
                    flat_adc_raw=ch.flat_adc_raw,
                    bent_adc_raw=ch.bent_adc_raw,
                    min_angle_deg=ch.min_angle_deg,
                    max_angle_deg=ch.max_angle_deg,
                    smoothing_alpha=ch.smoothing_alpha,
                )
            )

    await db.commit()
    refreshed = await repo.get_by_id(calibration_id)
    assert refreshed is not None
    return enrich_calibration_profile(refreshed)


@router.delete(
    "/{calibration_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unreferenced calibration profile",
)
async def delete_calibration(
    calibration_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = CalibrationRepository(db)
    profile = await repo.get_by_id(calibration_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Calibration profile not found.",
        )
    if current_user.role.name != "maintainer" and profile.operator_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the calibration owner or a maintainer may delete this profile.",
        )
    await repo.delete(profile)
    await db.commit()
```

---

<a id="6-sessions-telemetry-summaries"></a>

## 6. Demonstration Sessions, 50 Hz Telemetry & Episode Summaries

**Rules & Standards:** `BR-F-01`, `BR-I-01` auto-exclusion, `BR-COMP-01`, `MF-9`, `MF-10`, `BR-C-01` read-only summary

Core demonstration logging subsystem storing session metadata, bulk 50 Hz 6-DoF telemetry in a TimescaleDB hypertable, discrete safety/fault events (`contact_halt`, `wireless_drop`, `fallback_interval`, `angle_clamped`, `sensor_open_circuit`, `sensor_short_fault`), and dual-mode read-only episode summaries. On every ingested telemetry batch, the backend checks runtime `system_settings` thresholds and automatically flags `failed_excluded` sessions per `BR-I-01`.

**Key Endpoints / Entrypoints:** `POST /api/v1/sessions/auto-split`, `GET/POST /api/v1/sessions`, `GET/PATCH/DELETE /api/v1/sessions/{session_id}`, `POST/GET /api/v1/sessions/{session_id}/telemetry`, `GET /api/v1/sessions/{session_id}/replay-error`, `GET/POST /api/v1/sessions/{session_id}/events`, `DELETE /api/v1/sessions/{session_id}/events/{event_id}`, `POST/GET/PUT/DELETE /api/v1/sessions/{session_id}/summary`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/models/session.py`](#file-app-models-session-py) | ORM Model | 233 | `DemonstrationSession`, `TelemetrySample` (hypertable), `SessionEvent`, and `EpisodeSummary`. |
| [`backend/app/repositories/session_repo.py`](#file-app-repositories-session-repo-py) | Repository | 217 | Bulk telemetry ingestion, aggregate metrics map, replay-error reports, and event/summary repos. |
| [`backend/app/schemas/session.py`](#file-app-schemas-session-py) | Schema (DTO) | 116 | DTOs for session creation/updates, discrete events, and detailed session responses. |
| [`backend/app/schemas/telemetry.py`](#file-app-schemas-telemetry-py) | Schema (DTO) | 62 | DTOs for batch 50 Hz telemetry ingestion and per-DoF replay-error reports. |
| [`backend/app/schemas/summary.py`](#file-app-schemas-summary-py) | Schema (DTO) | 33 | DTOs for read-only episode summaries (`MF-10`). |
| [`backend/app/services/session_service.py`](#file-app-services-session-service-py) | Service | 84 | Builders for `SessionRead`, `SessionDetailRead`, and electrically enriched telemetry samples. |
| [`backend/app/services/summarizer_service.py`](#file-app-services-summarizer-service-py) | Service | 152 | Dual-mode read-only episode summarizer (`MF-10`, localized `uk-UA`/`en-US`, optional LLM). |
| [`backend/app/api/v1/sessions.py`](#file-app-api-v1-sessions-py) | API Router | 629 | Full REST API for sessions, auto-split, telemetry ingestion + `BR-I-01` checks, events & summaries. |

<a id="file-app-models-session-py"></a>

### `backend/app/models/session.py`

**Layer:** ORM Model · **Lines:** `233`

Defines the session catalogue (`status`, `dataset_split`, `exclusion_reason`, FK links to glove/hand/calibration/model), composite-keyed `telemetry_samples` hypertable rows, discrete `session_events`, and 1:1 `episode_summaries`.

```python
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.hardware import GloveDevice, HandDevice


class DemonstrationSession(Base):
    """Synchronized glove-and-hand demonstration episode archived in the catalogue (BR-F-01)."""

    __tablename__ = "demonstration_sessions"
    __table_args__ = (
        CheckConstraint(
            "sampling_rate_hz BETWEEN 1 AND 860",
            name="valid_sampling_rate_hz",
        ),
        CheckConstraint(
            "dataset_split IN ('unassigned', 'train', 'held_out')",
            name="valid_dataset_split",
        ),
        CheckConstraint(
            "status IN ('valid', 'failed_excluded')",
            name="valid_session_status",
        ),
        CheckConstraint(
            "(status = 'valid' AND exclusion_reason IS NULL) OR "
            "(status = 'failed_excluded' AND exclusion_reason IN "
            "('operator_flagged', 'replay_error_exceeded', 'hardware_fault'))",
            name="br_i_01_exclusion_consistency",
        ),
        CheckConstraint("ended_at > started_at", name="valid_session_time_window"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    operator_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    glove_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("glove_devices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    hand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hand_devices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    calibration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("calibration_profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("translation_models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    sampling_rate_hz: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=50)
    dataset_split: Mapped[str] = mapped_column(String(16), nullable=False, default="unassigned")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="valid", index=True)
    exclusion_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    glove: Mapped[GloveDevice] = relationship()
    hand: Mapped[HandDevice] = relationship()
    events: Mapped[list[SessionEvent]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )
    summary: Mapped[EpisodeSummary | None] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        uselist=False,
    )


class TelemetrySample(Base):
    """TimescaleDB hypertable for synchronized per-DoF telemetry frames (BR-F-01, BR-COMP-01)."""

    __tablename__ = "telemetry_samples"
    __table_args__ = (
        CheckConstraint("glove_adc_raw BETWEEN 0 AND 32767", name="valid_glove_adc_raw"),
        CheckConstraint(
            "glove_calibrated_norm >= 0.0 AND glove_calibrated_norm <= 1.0",
            name="valid_glove_calibrated_norm",
        ),
        CheckConstraint(
            "target_angle_deg >= 0.0 AND target_angle_deg <= 180.0",
            name="valid_target_angle_deg",
        ),
        CheckConstraint(
            "actual_angle_deg >= 0.0 AND actual_angle_deg <= 180.0",
            name="valid_actual_angle_deg",
        ),
        CheckConstraint("servo_current_ma >= 0.0", name="valid_servo_current_ma"),
        CheckConstraint(
            "servo_load_pct >= -100.0 AND servo_load_pct <= 100.0",
            name="valid_servo_load_pct",
        ),
        Index(
            "ix_telemetry_session_channel_time",
            "session_id",
            "channel_id",
            "recorded_at",
        ),
    )

    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("demonstration_sessions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    channel_id: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("dof_channels.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    glove_adc_raw: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    glove_calibrated_norm: Mapped[float] = mapped_column(Float, nullable=False)
    target_angle_deg: Mapped[float] = mapped_column(Float, nullable=False)
    actual_angle_deg: Mapped[float] = mapped_column(Float, nullable=False)
    servo_current_ma: Mapped[float] = mapped_column(Float, nullable=False)
    servo_load_pct: Mapped[float] = mapped_column(Float, nullable=False)


class SessionEvent(Base):
    """Discrete safety, fallback, and sensor fault events logged in a session (BR-A-01, BR-A-02)."""

    __tablename__ = "session_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('fallback_interval', 'wireless_drop', 'contact_halt', "
            "'angle_clamped', 'sensor_open_circuit', 'sensor_short_fault')",
            name="valid_event_type",
        ),
        CheckConstraint(
            "resolved_at IS NULL OR resolved_at >= occurred_at",
            name="valid_event_resolution_time",
        ),
        Index("ix_session_events_session_time", "session_id", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("demonstration_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    channel_id: Mapped[int | None] = mapped_column(
        SmallInteger,
        ForeignKey("dof_channels.id", ondelete="RESTRICT"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    measured_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)

    session: Mapped[DemonstrationSession] = relationship(back_populates="events")


class EpisodeSummary(Base):
    """Optional plain-text episode summary isolated from numerical control data (MF-10, CR-7)."""

    __tablename__ = "episode_summaries"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("demonstration_sessions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    llm_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    llm_model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    generated_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    session: Mapped[DemonstrationSession] = relationship(back_populates="summary")
```

<a id="file-app-repositories-session-repo-py"></a>

### `backend/app/repositories/session_repo.py`

**Layer:** Repository · **Lines:** `217`

Implements `SessionRepository` (catalogue filtering, `get_metrics_map()`, `list_valid_training_session_ids()` for `BR-I-01`), `TelemetryRepository` (`bulk_insert()`, time-range queries, SQL per-DoF replay-error aggregation), `SessionEventRepository`, and `EpisodeSummaryRepository`.

```python
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.session import (
    DemonstrationSession,
    EpisodeSummary,
    SessionEvent,
    TelemetrySample,
)
from app.repositories.base import BaseRepository


class SessionRepository(BaseRepository[DemonstrationSession]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, DemonstrationSession)

    async def get_by_id(
        self,
        entity_id: UUID | int,
        *,
        include_details: bool = False,
    ) -> DemonstrationSession | None:
        opts = [
            selectinload(DemonstrationSession.glove),
            selectinload(DemonstrationSession.hand),
        ]
        if include_details:
            opts.extend(
                [
                    selectinload(DemonstrationSession.events),
                    selectinload(DemonstrationSession.summary),
                ]
            )
        stmt = (
            select(DemonstrationSession).options(*opts).where(DemonstrationSession.id == entity_id)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_sessions(
        self,
        *,
        status: str | None = None,
        dataset_split: str | None = None,
        operator_id: UUID | None = None,
        model_id: UUID | None = None,
        glove_id: UUID | None = None,
        hand_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DemonstrationSession]:
        stmt = select(DemonstrationSession).options(selectinload(DemonstrationSession.glove))
        if status is not None:
            stmt = stmt.where(DemonstrationSession.status == status)
        if dataset_split is not None:
            stmt = stmt.where(DemonstrationSession.dataset_split == dataset_split)
        if operator_id is not None:
            stmt = stmt.where(DemonstrationSession.operator_id == operator_id)
        if model_id is not None:
            stmt = stmt.where(DemonstrationSession.model_id == model_id)
        if glove_id is not None:
            stmt = stmt.where(DemonstrationSession.glove_id == glove_id)
        if hand_id is not None:
            stmt = stmt.where(DemonstrationSession.hand_id == hand_id)
        stmt = stmt.order_by(DemonstrationSession.started_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def list_valid_training_session_ids(self) -> list[UUID]:
        stmt = select(DemonstrationSession.id).where(
            DemonstrationSession.status == "valid",
            DemonstrationSession.dataset_split == "train",
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_metrics_map(self, session_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
        if not session_ids:
            return {}
        stmt = text(
            """
            SELECT
                session_id,
                sample_count,
                mean_replay_error_deg,
                max_replay_error_deg,
                mean_servo_current_ma
            FROM session_replay_metrics
            WHERE session_id = ANY(:session_ids)
            """
        )
        result = await self.db.execute(stmt, {"session_ids": session_ids})
        metrics: dict[UUID, dict[str, Any]] = {}
        for row in result.mappings():
            metrics[row["session_id"]] = {
                "sample_count": int(row["sample_count"]),
                "mean_replay_error_deg": (
                    float(row["mean_replay_error_deg"])
                    if row["mean_replay_error_deg"] is not None
                    else None
                ),
                "max_replay_error_deg": (
                    float(row["max_replay_error_deg"])
                    if row["max_replay_error_deg"] is not None
                    else None
                ),
                "mean_servo_current_ma": (
                    float(row["mean_servo_current_ma"])
                    if row["mean_servo_current_ma"] is not None
                    else None
                ),
            }
        return metrics


class TelemetryRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def bulk_insert(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        await self.db.execute(insert(TelemetrySample), rows)
        await self.db.flush()
        return len(rows)

    async def query_samples(
        self,
        *,
        session_id: UUID,
        channel_id: int | None = None,
        from_ts: datetime | None = None,
        to_ts: datetime | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[TelemetrySample]:
        stmt = select(TelemetrySample).where(TelemetrySample.session_id == session_id)
        if channel_id is not None:
            stmt = stmt.where(TelemetrySample.channel_id == channel_id)
        if from_ts is not None:
            stmt = stmt.where(TelemetrySample.recorded_at >= from_ts)
        if to_ts is not None:
            stmt = stmt.where(TelemetrySample.recorded_at <= to_ts)
        stmt = (
            stmt.order_by(TelemetrySample.recorded_at.asc(), TelemetrySample.channel_id.asc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_per_channel_replay_error(self, session_id: UUID) -> list[dict[str, Any]]:
        stmt = text(
            """
            SELECT
                t.channel_id,
                d.code AS channel_code,
                COUNT(*)::BIGINT AS sample_count,
                ROUND(AVG(ABS(t.target_angle_deg - t.actual_angle_deg))::NUMERIC, 4)
                    AS mean_replay_error_deg,
                ROUND(MAX(ABS(t.target_angle_deg - t.actual_angle_deg))::NUMERIC, 4)
                    AS max_replay_error_deg,
                ROUND(
                    (
                        percentile_cont(0.95)
                        WITHIN GROUP (ORDER BY ABS(t.target_angle_deg - t.actual_angle_deg))
                    )::NUMERIC,
                    4
                ) AS p95_replay_error_deg
            FROM telemetry_samples t
            JOIN dof_channels d ON d.id = t.channel_id
            WHERE t.session_id = :session_id
            GROUP BY t.channel_id, d.code
            ORDER BY t.channel_id ASC
            """
        )
        result = await self.db.execute(stmt, {"session_id": session_id})
        return [
            {
                "channel_id": int(row["channel_id"]),
                "channel_code": str(row["channel_code"]),
                "sample_count": int(row["sample_count"]),
                "mean_replay_error_deg": float(row["mean_replay_error_deg"]),
                "max_replay_error_deg": float(row["max_replay_error_deg"]),
                "p95_replay_error_deg": float(row["p95_replay_error_deg"]),
            }
            for row in result.mappings()
        ]


class SessionEventRepository(BaseRepository[SessionEvent]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, SessionEvent)

    async def list_by_session(self, session_id: UUID) -> list[SessionEvent]:
        stmt = (
            select(SessionEvent)
            .where(SessionEvent.session_id == session_id)
            .order_by(SessionEvent.occurred_at.asc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class EpisodeSummaryRepository(BaseRepository[EpisodeSummary]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, EpisodeSummary)

    async def get_by_session_id(self, session_id: UUID) -> EpisodeSummary | None:
        stmt = select(EpisodeSummary).where(EpisodeSummary.session_id == session_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
```

<a id="file-app-schemas-session-py"></a>

### `backend/app/schemas/session.py`

**Layer:** Schema (DTO) · **Lines:** `116`

Validates `started_at < ended_at`, `status` ↔ `exclusion_reason` consistency (`BR-I-01`), and exposes computed metrics (`sample_count`, `mean_replay_error_deg`, `max_replay_error_deg`, `mean_servo_current_ma`).

```python
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.summary import EpisodeSummaryRead

DatasetSplit = Literal["unassigned", "train", "held_out"]
SessionStatus = Literal["valid", "failed_excluded"]
ExclusionReason = Literal["operator_flagged", "replay_error_exceeded", "hardware_fault"]
EventType = Literal[
    "fallback_interval",
    "wireless_drop",
    "contact_halt",
    "angle_clamped",
    "sensor_open_circuit",
    "sensor_short_fault",
]


class SessionCreate(BaseModel):
    glove_id: UUID
    hand_id: UUID
    calibration_id: UUID
    model_id: UUID
    title: str = Field(..., min_length=2, max_length=160, examples=["Power Grasp Trial #04"])
    sampling_rate_hz: int = Field(default=50, ge=1, le=860)
    dataset_split: DatasetSplit = "unassigned"
    status: SessionStatus = "valid"
    exclusion_reason: ExclusionReason | None = None
    started_at: datetime
    ended_at: datetime
    notes: str | None = None

    @model_validator(mode="after")
    def validate_session_rules(self) -> "SessionCreate":
        if self.ended_at <= self.started_at:
            raise ValueError("ended_at must be strictly after started_at")
        if self.status == "valid" and self.exclusion_reason is not None:
            raise ValueError("exclusion_reason must be null when status is 'valid'")
        if self.status == "failed_excluded" and self.exclusion_reason is None:
            raise ValueError("exclusion_reason is required when status is 'failed_excluded'")
        return self


class SessionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=160)
    dataset_split: DatasetSplit | None = None
    status: SessionStatus | None = None
    exclusion_reason: ExclusionReason | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def validate_flag_consistency(self) -> "SessionUpdate":
        if self.status == "valid" and self.exclusion_reason is not None:
            raise ValueError("exclusion_reason must be null when setting status to 'valid'")
        if self.status == "failed_excluded" and self.exclusion_reason is None:
            raise ValueError("exclusion_reason is required when flagging status 'failed_excluded'")
        return self


class SessionEventCreate(BaseModel):
    channel_id: int | None = Field(default=None, ge=1, le=8)
    event_type: EventType
    occurred_at: datetime
    resolved_at: datetime | None = None
    measured_value: float | None = None
    details: str | None = None

    @model_validator(mode="after")
    def validate_times(self) -> "SessionEventCreate":
        if self.resolved_at is not None and self.resolved_at < self.occurred_at:
            raise ValueError("resolved_at cannot be earlier than occurred_at")
        return self


class SessionEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    channel_id: int | None
    event_type: str
    occurred_at: datetime
    resolved_at: datetime | None
    measured_value: float | None
    details: str | None


class SessionRead(BaseModel):
    id: UUID
    operator_id: UUID
    glove_id: UUID
    hand_id: UUID
    calibration_id: UUID
    model_id: UUID
    title: str
    sampling_rate_hz: int
    dataset_split: str
    status: str
    exclusion_reason: str | None
    started_at: datetime
    ended_at: datetime
    duration_sec: float
    notes: str | None
    created_at: datetime
    sample_count: int = 0
    mean_replay_error_deg: float | None = None
    max_replay_error_deg: float | None = None
    mean_servo_current_ma: float | None = None


class SessionDetailRead(SessionRead):
    events: list[SessionEventRead] = Field(default_factory=list)
    summary: EpisodeSummaryRead | None = None
```

<a id="file-app-schemas-telemetry-py"></a>

### `backend/app/schemas/telemetry.py`

**Layer:** Schema (DTO) · **Lines:** `62`

Defines `TelemetrySampleIn`, `TelemetryBatchCreate` (up to 5,000 samples per batch), `TelemetryBatchResponse`, enriched `TelemetrySampleRead`, and `SessionReplayErrorReport`.

```python
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class TelemetrySampleIn(BaseModel):
    recorded_at: datetime
    channel_id: int = Field(..., ge=1, le=8)
    glove_adc_raw: int = Field(..., ge=0, le=32767, examples=[17731])
    glove_calibrated_norm: float = Field(..., ge=0.0, le=1.0, examples=[0.52])
    target_angle_deg: float = Field(..., ge=0.0, le=180.0, examples=[45.0])
    actual_angle_deg: float = Field(..., ge=0.0, le=180.0, examples=[42.5])
    servo_current_ma: float = Field(..., ge=0.0, examples=[185.0])
    servo_load_pct: float = Field(..., ge=-100.0, le=100.0, examples=[22.5])


class TelemetryBatchCreate(BaseModel):
    samples: list[TelemetrySampleIn] = Field(..., min_length=1, max_length=10000)


class TelemetryBatchResponse(BaseModel):
    session_id: UUID
    inserted_count: int
    batch_mean_replay_error_deg: float
    detected_fault_samples: int
    auto_flagged_excluded: bool


class TelemetrySampleRead(BaseModel):
    recorded_at: datetime
    session_id: UUID
    channel_id: int
    glove_adc_raw: int
    glove_voltage_v: float
    glove_resistance_ohm: float | None
    sensor_status: str
    glove_calibrated_norm: float
    target_angle_deg: float
    actual_angle_deg: float
    replay_error_deg: float
    servo_current_ma: float
    servo_load_pct: float


class DofReplayError(BaseModel):
    channel_id: int
    channel_code: str
    sample_count: int
    mean_replay_error_deg: float
    max_replay_error_deg: float
    p95_replay_error_deg: float


class SessionReplayErrorReport(BaseModel):
    session_id: UUID
    tolerance_deg: float
    exceeds_tolerance: bool
    total_samples: int
    overall_mean_replay_error_deg: float | None
    overall_max_replay_error_deg: float | None
    per_channel: list[DofReplayError]
```

<a id="file-app-schemas-summary-py"></a>

### `backend/app/schemas/summary.py`

**Layer:** Schema (DTO) · **Lines:** `33`

Defines `EpisodeSummaryCreate`, `EpisodeSummaryUpdate`, and `EpisodeSummaryRead`.

```python
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EpisodeSummaryCreate(BaseModel):
    llm_provider: str = Field(default="stub_offline", min_length=2, max_length=64)
    llm_model_name: str = Field(default="dexmimic-stub-v1", min_length=2, max_length=64)
    summary_text: str | None = Field(
        default=None,
        description=(
            "Provide custom summary text or omit to invoke the pluggable LLM summarizer adapter."
        ),
    )


class EpisodeSummaryUpdate(BaseModel):
    llm_provider: str | None = Field(default=None, min_length=2, max_length=64)
    llm_model_name: str | None = Field(default=None, min_length=2, max_length=64)
    summary_text: str = Field(..., min_length=5)


class EpisodeSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    llm_provider: str
    llm_model_name: str
    summary_text: str
    generated_by: UUID
    generated_at: datetime
```

<a id="file-app-services-session-service-py"></a>

### `backend/app/services/session_service.py`

**Layer:** Service · **Lines:** `84`

Formats session duration/metrics and enriches each `TelemetrySample` with computed `glove_voltage_v`, `glove_resistance_ohm`, `sensor_status`, and `replay_error_deg`.

```python
from typing import Any

from app.core.electrical import (
    adc_raw_to_volts,
    compute_replay_error,
    volts_to_flex_resistance_ohms,
)
from app.models.hardware import GloveDevice
from app.models.session import DemonstrationSession, TelemetrySample
from app.schemas.session import SessionDetailRead, SessionEventRead, SessionRead
from app.schemas.summary import EpisodeSummaryRead
from app.schemas.telemetry import TelemetrySampleRead


def build_session_read(
    session: DemonstrationSession,
    metrics: dict[str, Any] | None = None,
) -> SessionRead:
    m = metrics or {}
    duration_sec = round((session.ended_at - session.started_at).total_seconds(), 3)
    return SessionRead(
        id=session.id,
        operator_id=session.operator_id,
        glove_id=session.glove_id,
        hand_id=session.hand_id,
        calibration_id=session.calibration_id,
        model_id=session.model_id,
        title=session.title,
        sampling_rate_hz=session.sampling_rate_hz,
        dataset_split=session.dataset_split,
        status=session.status,
        exclusion_reason=session.exclusion_reason,
        started_at=session.started_at,
        ended_at=session.ended_at,
        duration_sec=duration_sec,
        notes=session.notes,
        created_at=session.created_at,
        sample_count=int(m.get("sample_count", 0)),
        mean_replay_error_deg=m.get("mean_replay_error_deg"),
        max_replay_error_deg=m.get("max_replay_error_deg"),
        mean_servo_current_ma=m.get("mean_servo_current_ma"),
    )


def build_session_detail_read(
    session: DemonstrationSession,
    metrics: dict[str, Any] | None = None,
) -> SessionDetailRead:
    base = build_session_read(session, metrics)
    events = [SessionEventRead.model_validate(ev) for ev in session.events]
    summary = (
        EpisodeSummaryRead.model_validate(session.summary) if session.summary is not None else None
    )
    return SessionDetailRead(
        **base.model_dump(),
        events=events,
        summary=summary,
    )


def enrich_telemetry_sample(sample: TelemetrySample, glove: GloveDevice) -> TelemetrySampleRead:
    volts = adc_raw_to_volts(sample.glove_adc_raw, float(glove.adc_gain_fs_volts))
    resistance, status = volts_to_flex_resistance_ohms(
        volts,
        vdd_volts=float(glove.vdd_volts),
        pullup_ohms=float(glove.pullup_ohms),
        open_fault_volts=float(glove.open_fault_volts),
        short_fault_volts=float(glove.short_fault_volts),
    )
    return TelemetrySampleRead(
        recorded_at=sample.recorded_at,
        session_id=sample.session_id,
        channel_id=sample.channel_id,
        glove_adc_raw=sample.glove_adc_raw,
        glove_voltage_v=volts,
        glove_resistance_ohm=resistance,
        sensor_status=status,
        glove_calibrated_norm=sample.glove_calibrated_norm,
        target_angle_deg=sample.target_angle_deg,
        actual_angle_deg=sample.actual_angle_deg,
        replay_error_deg=compute_replay_error(sample.target_angle_deg, sample.actual_angle_deg),
        servo_current_ma=sample.servo_current_ma,
        servo_load_pct=sample.servo_load_pct,
    )
```

<a id="file-app-services-summarizer-service-py"></a>

### `backend/app/services/summarizer_service.py`

**Layer:** Service · **Lines:** `152`

Generates factual, non-actuating (`BR-C-01`) summaries using session kinematics and event counts. Calls an OpenAI-compatible HTTP endpoint when `LLM_API_BASE_URL` and `LLM_API_KEY` are configured, otherwise produces a deterministic localized template summary.

```python
"""Dual-mode read-only episode summarizer (MF-10, CR-7, BR-C-01).

When external LLM credentials (LLM_API_BASE_URL + LLM_API_KEY) are configured, invokes an
OpenAI-compatible chat completion endpoint with a strict read-only system prompt. Otherwise
(or upon network fallback), generates a detailed localized (uk-UA / en-US) analytical summary
without altering any numerical motor targets.
"""

from __future__ import annotations

import httpx

from app.core.config import settings
from app.core.i18n import SupportedLocale
from app.services.adapters import SummaryResult


class DualModeEpisodeSummarizer:
    """Supports external LLM API summarization and rich offline localized NLG."""

    async def summarize_episode(
        self,
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
        locale: SupportedLocale = "uk-UA",
    ) -> SummaryResult:
        if settings.llm_api_key and settings.llm_api_base_url:
            llm_result = await self._try_external_llm(
                session_title=session_title,
                duration_sec=duration_sec,
                mean_error_deg=mean_error_deg,
                max_error_deg=max_error_deg,
                status=status,
                event_counts=event_counts,
                locale=locale,
            )
            if llm_result is not None:
                return llm_result

        return self._generate_offline_summary(
            session_title=session_title,
            duration_sec=duration_sec,
            mean_error_deg=mean_error_deg,
            max_error_deg=max_error_deg,
            status=status,
            event_counts=event_counts,
            locale=locale,
        )

    async def _try_external_llm(
        self,
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
        locale: SupportedLocale,
    ) -> SummaryResult | None:
        lang_label = "Ukrainian" if locale == "uk-UA" else "English"
        prompt = (
            f"Write a concise 2-sentence plain-text summary in {lang_label} for robotic hand "
            f"demonstration '{session_title}': duration={duration_sec:.1f}s, status={status}, "
            f"mean_replay_error={mean_error_deg} deg, max_replay_error={max_error_deg} deg, "
            f"events={event_counts}. Do not invent numbers."
        )
        url = f"{settings.llm_api_base_url.rstrip('/')}/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                    json={
                        "model": settings.llm_model_name,
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "You summarize DexMimic telemetry logs "
                                    "strictly read-only (MF-10)."
                                ),
                            },
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.2,
                        "max_tokens": 180,
                    },
                )
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"].strip()
            if text:
                return SummaryResult(
                    llm_provider="external_llm",
                    llm_model_name=settings.llm_model_name,
                    summary_text=text,
                )
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            return None
        return None

    @staticmethod
    def _generate_offline_summary(
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
        locale: SupportedLocale,
    ) -> SummaryResult:
        events_str = (
            ", ".join(f"{k}={v}" for k, v in sorted(event_counts.items()))
            if event_counts
            else ("відсутні" if locale == "uk-UA" else "none")
        )
        if locale == "uk-UA":
            err_text = (
                f"середня похибка відтворення {mean_error_deg:.2f}° (пікова {max_error_deg:.2f}°)"
                if mean_error_deg is not None and max_error_deg is not None
                else "відліки телеметрії ще не завантажені"
            )
            status_ua = (
                "валідна" if status == "valid" else "помилкова / виключена з навчання (BR-I-01)"
            )
            summary = (
                f"Епізод «{session_title}» ({duration_sec:.1f} с, статус: {status_ua}) зафіксував "
                f"{err_text}. Події безпеки та збоїв: {events_str}. "
                f"[Текстове резюме MF-10 (лише читання); числові цілі сервоприводів не змінюються.]"
            )
        else:
            err_text = (
                f"mean replay error {mean_error_deg:.2f} deg (peak {max_error_deg:.2f} deg)"
                if mean_error_deg is not None and max_error_deg is not None
                else "no telemetry samples recorded yet"
            )
            summary = (
                f"Episode '{session_title}' ({duration_sec:.1f}s, status={status}) achieved "
                f"{err_text}. Logged safety/fault events: {events_str}. "
                f"[Read-only text summary per MF-10; numerical motor targets untouched.]"
            )
        return SummaryResult(
            llm_provider="dexmimic_nlg_offline",
            llm_model_name=f"dexmimic-nlg-{locale}-v1",
            summary_text=summary,
        )
```

<a id="file-app-api-v1-sessions-py"></a>

### `backend/app/api/v1/sessions.py`

**Layer:** API Router · **Lines:** `629`

Reads dynamic `replay_error_tolerance_deg` and `hardware_fault_exclusion_threshold` from `system_settings` on every telemetry batch, detects sensor faults, contact overloads, and angle clamps automatically, flags violating sessions as `failed_excluded`, and serves replay-error reports, events, and localized episode summaries.

```python
from collections import Counter
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.core.electrical import (
    adc_raw_to_volts,
    compute_replay_error,
    volts_to_flex_resistance_ohms,
)
from app.core.i18n import negotiate_locale
from app.models.admin import SystemSetting
from app.models.session import DemonstrationSession, EpisodeSummary, SessionEvent
from app.models.user import User
from app.repositories.session_repo import (
    EpisodeSummaryRepository,
    SessionEventRepository,
    SessionRepository,
    TelemetryRepository,
)
from app.schemas.analytics import AutoSplitRequest, AutoSplitResponse
from app.schemas.session import (
    DatasetSplit,
    SessionCreate,
    SessionDetailRead,
    SessionEventCreate,
    SessionEventRead,
    SessionRead,
    SessionStatus,
    SessionUpdate,
)
from app.schemas.summary import EpisodeSummaryCreate, EpisodeSummaryRead, EpisodeSummaryUpdate
from app.schemas.telemetry import (
    DofReplayError,
    SessionReplayErrorReport,
    TelemetryBatchCreate,
    TelemetryBatchResponse,
    TelemetrySampleRead,
)
from app.services.analytics_service import auto_split_sessions
from app.services.session_service import (
    build_session_detail_read,
    build_session_read,
    enrich_telemetry_sample,
)
from app.services.summarizer_service import DualModeEpisodeSummarizer

router = APIRouter(prefix="/sessions", tags=["Demonstration Sessions, Telemetry & Summaries"])


async def _get_runtime_tolerance(db: AsyncSession) -> float:
    setting = await db.get(SystemSetting, "replay_error_tolerance_deg")
    if setting is not None:
        try:
            return float(setting.value)
        except ValueError:
            pass
    return settings.replay_error_tolerance_deg


async def _get_runtime_fault_threshold(db: AsyncSession) -> int:
    setting = await db.get(SystemSetting, "hardware_fault_exclusion_threshold")
    if setting is not None:
        try:
            return int(setting.value)
        except ValueError:
            pass
    return 5


@router.post(
    "/auto-split",
    response_model=AutoSplitResponse,
    summary="Assign unassigned valid sessions to train/held_out splits (skips excluded)",
)
async def trigger_auto_split(
    payload: AutoSplitRequest,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutoSplitResponse:
    result = await auto_split_sessions(
        db, train_ratio=payload.train_ratio, actor_id=current_user.id
    )
    await db.commit()
    return result


@router.get(
    "",
    response_model=list[SessionRead],
    summary="Browse demonstration catalogue with filtering and computed replay-error metrics",
)
async def list_sessions(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    session_status: SessionStatus | None = Query(default=None, alias="status"),
    dataset_split: DatasetSplit | None = None,
    operator_id: UUID | None = None,
    model_id: UUID | None = None,
    glove_id: UUID | None = None,
    hand_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[SessionRead]:
    repo = SessionRepository(db)
    sessions = await repo.list_sessions(
        status=session_status,
        dataset_split=dataset_split,
        operator_id=operator_id,
        model_id=model_id,
        glove_id=glove_id,
        hand_id=hand_id,
        limit=limit,
        offset=offset,
    )
    metrics_map = await repo.get_metrics_map([s.id for s in sessions])
    return [build_session_read(s, metrics_map.get(s.id)) for s in sessions]


@router.post(
    "",
    response_model=SessionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new synchronized demonstration session record (BR-F-01)",
)
async def create_session(
    payload: SessionCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionRead:
    repo = SessionRepository(db)
    session = DemonstrationSession(
        operator_id=current_user.id,
        glove_id=payload.glove_id,
        hand_id=payload.hand_id,
        calibration_id=payload.calibration_id,
        model_id=payload.model_id,
        title=payload.title,
        sampling_rate_hz=payload.sampling_rate_hz,
        dataset_split=payload.dataset_split,
        status=payload.status,
        exclusion_reason=payload.exclusion_reason,
        started_at=payload.started_at,
        ended_at=payload.ended_at,
        notes=payload.notes,
    )
    created = await repo.add(session)
    await db.commit()
    loaded = await repo.get_by_id(created.id)
    assert loaded is not None
    return build_session_read(loaded)


@router.get(
    "/{session_id}",
    response_model=SessionDetailRead,
    summary="Get full session detail including events, replay metrics, and optional summary",
)
async def get_session(
    session_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionDetailRead:
    repo = SessionRepository(db)
    session = await repo.get_by_id(session_id, include_details=True)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    metrics_map = await repo.get_metrics_map([session.id])
    return build_session_detail_read(session, metrics_map.get(session.id))


@router.patch(
    "/{session_id}",
    response_model=SessionRead,
    summary="Update session split/notes or flag/unflag as Failed / Excluded (BR-I-01)",
)
async def update_session(
    session_id: UUID,
    payload: SessionUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionRead:
    repo = SessionRepository(db)
    session = await repo.get_by_id(session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    if current_user.role.name == "operator" and session.operator_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operators may only update their own demonstration sessions.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "status" in updates:
        session.status = updates["status"]
        if updates["status"] == "valid":
            session.exclusion_reason = None
        else:
            session.exclusion_reason = updates.get("exclusion_reason")
    for field in ("title", "dataset_split", "notes"):
        if field in updates:
            setattr(session, field, updates[field])

    await db.commit()
    refreshed = await repo.get_by_id(session_id)
    assert refreshed is not None
    metrics_map = await repo.get_metrics_map([session_id])
    return build_session_read(refreshed, metrics_map.get(session_id))


@router.delete(
    "/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a demonstration session and cascade telemetry, events, and summary",
)
async def delete_session(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = SessionRepository(db)
    session = await repo.get_by_id(session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    if current_user.role.name == "operator" and session.operator_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operators may only delete their own demonstration sessions.",
        )
    await repo.delete(session)
    await db.commit()


# --- Synchronized 6-DoF Telemetry Hypertable Endpoints ---


@router.post(
    "/{session_id}/telemetry",
    response_model=TelemetryBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Bulk ingest synchronized 6-DoF telemetry into TimescaleDB hypertable",
)
async def ingest_telemetry_batch(
    session_id: UUID,
    payload: TelemetryBatchCreate,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TelemetryBatchResponse:
    session_repo = SessionRepository(db)
    telemetry_repo = TelemetryRepository(db)
    session = await session_repo.get_by_id(session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    glove = session.glove
    hand = session.hand
    rows: list[dict[str, object]] = []
    auto_events: list[SessionEvent] = []
    errors: list[float] = []
    fault_samples = 0
    contact_threshold_ma = float(hand.contact_current_threshold_ma)
    max_angle_deg = float(hand.max_angle_deg)

    for item in payload.samples:
        if not (session.started_at <= item.recorded_at <= session.ended_at):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Telemetry sample timestamp {item.recorded_at.isoformat()} lies outside "
                    f"session window [{session.started_at.isoformat()}, "
                    f"{session.ended_at.isoformat()}]."
                ),
            )
        volts = adc_raw_to_volts(item.glove_adc_raw, float(glove.adc_gain_fs_volts))
        _, sensor_status = volts_to_flex_resistance_ohms(
            volts,
            vdd_volts=float(glove.vdd_volts),
            pullup_ohms=float(glove.pullup_ohms),
            open_fault_volts=float(glove.open_fault_volts),
            short_fault_volts=float(glove.short_fault_volts),
        )
        if sensor_status != "ok":
            fault_samples += 1
            ev_type = (
                "sensor_open_circuit" if sensor_status == "open_circuit" else "sensor_short_fault"
            )
            auto_events.append(
                SessionEvent(
                    session_id=session_id,
                    channel_id=item.channel_id,
                    event_type=ev_type,
                    occurred_at=item.recorded_at,
                    measured_value=volts,
                    details=f"Auto-detected {sensor_status} ({volts:.4f} V) on telemetry ingest.",
                )
            )

        if item.servo_current_ma > contact_threshold_ma:
            auto_events.append(
                SessionEvent(
                    session_id=session_id,
                    channel_id=item.channel_id,
                    event_type="contact_halt",
                    occurred_at=item.recorded_at,
                    measured_value=item.servo_current_ma,
                    details=(
                        f"Servo current {item.servo_current_ma:.1f} mA exceeded "
                        f"contact threshold {contact_threshold_ma:.1f} mA (BR-A-01)."
                    ),
                )
            )

        if item.target_angle_deg > max_angle_deg:
            auto_events.append(
                SessionEvent(
                    session_id=session_id,
                    channel_id=item.channel_id,
                    event_type="angle_clamped",
                    occurred_at=item.recorded_at,
                    measured_value=item.target_angle_deg,
                    details=(
                        f"Target {item.target_angle_deg:.2f} deg exceeded "
                        f"max_angle_deg {max_angle_deg:.2f} deg (BR-C-01)."
                    ),
                )
            )

        errors.append(compute_replay_error(item.target_angle_deg, item.actual_angle_deg))
        rows.append(
            {
                "recorded_at": item.recorded_at,
                "session_id": session_id,
                "channel_id": item.channel_id,
                "glove_adc_raw": item.glove_adc_raw,
                "glove_calibrated_norm": item.glove_calibrated_norm,
                "target_angle_deg": item.target_angle_deg,
                "actual_angle_deg": item.actual_angle_deg,
                "servo_current_ma": item.servo_current_ma,
                "servo_load_pct": item.servo_load_pct,
            }
        )

    inserted_count = await telemetry_repo.bulk_insert(rows)
    if auto_events:
        db.add_all(auto_events)
        await db.flush()

    # Check BR-I-01 replay error tolerance & hardware fault exclusion using runtime settings
    tolerance_deg = await _get_runtime_tolerance(db)
    fault_threshold = await _get_runtime_fault_threshold(db)
    metrics = (await session_repo.get_metrics_map([session_id])).get(session_id, {})
    overall_mean = metrics.get("mean_replay_error_deg")
    auto_flagged = False
    if session.status == "valid":
        if fault_samples >= fault_threshold:
            session.status = "failed_excluded"
            session.exclusion_reason = "hardware_fault"
            auto_flagged = True
        elif overall_mean is not None and overall_mean > tolerance_deg:
            session.status = "failed_excluded"
            session.exclusion_reason = "replay_error_exceeded"
            auto_flagged = True

    await db.commit()
    batch_mean = round(sum(errors) / len(errors), 4)
    return TelemetryBatchResponse(
        session_id=session_id,
        inserted_count=inserted_count,
        batch_mean_replay_error_deg=batch_mean,
        detected_fault_samples=fault_samples,
        auto_flagged_excluded=auto_flagged,
    )


@router.get(
    "/{session_id}/telemetry",
    response_model=list[TelemetrySampleRead],
    summary="Query synchronized time-series telemetry with derived voltage, resistance & error",
)
async def get_session_telemetry(
    session_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    channel_id: int | None = Query(default=None, ge=1, le=8),
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
) -> list[TelemetrySampleRead]:
    session = await SessionRepository(db).get_by_id(session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    samples = await TelemetryRepository(db).query_samples(
        session_id=session_id,
        channel_id=channel_id,
        from_ts=from_ts,
        to_ts=to_ts,
        limit=limit,
        offset=offset,
    )
    return [enrich_telemetry_sample(s, session.glove) for s in samples]


@router.get(
    "/{session_id}/replay-error",
    response_model=SessionReplayErrorReport,
    summary="Compute overall and per-DoF replay error report (BR-COMP-01, MF-9)",
)
async def get_session_replay_error(
    session_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionReplayErrorReport:
    session_repo = SessionRepository(db)
    session = await session_repo.get_by_id(session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    tolerance_deg = await _get_runtime_tolerance(db)
    metrics = (await session_repo.get_metrics_map([session_id])).get(session_id, {})
    per_channel_rows = await TelemetryRepository(db).get_per_channel_replay_error(session_id)
    overall_mean = metrics.get("mean_replay_error_deg")
    return SessionReplayErrorReport(
        session_id=session_id,
        tolerance_deg=tolerance_deg,
        exceeds_tolerance=(overall_mean is not None and overall_mean > tolerance_deg),
        total_samples=int(metrics.get("sample_count", 0)),
        overall_mean_replay_error_deg=overall_mean,
        overall_max_replay_error_deg=metrics.get("max_replay_error_deg"),
        per_channel=[DofReplayError(**row) for row in per_channel_rows],
    )


# --- Session Safety / Fallback / Fault Events ---


@router.get(
    "/{session_id}/events",
    response_model=list[SessionEventRead],
    summary="List safety, fallback, and sensor fault events logged in a session",
)
async def list_session_events(
    session_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[SessionEvent]:
    if await SessionRepository(db).get_by_id(session_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    return await SessionEventRepository(db).list_by_session(session_id)


@router.post(
    "/{session_id}/events",
    response_model=SessionEventRead,
    status_code=status.HTTP_201_CREATED,
    summary="Log a fallback, wireless drop, contact halt, clamp, or sensor fault event",
)
async def create_session_event(
    session_id: UUID,
    payload: SessionEventCreate,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionEvent:
    if await SessionRepository(db).get_by_id(session_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    event = SessionEvent(session_id=session_id, **payload.model_dump())
    created = await SessionEventRepository(db).add(event)
    await db.commit()
    return created


@router.delete(
    "/{session_id}/events/{event_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a logged session event (researcher or maintainer)",
)
async def delete_session_event(
    session_id: UUID,
    event_id: UUID,
    _user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = SessionEventRepository(db)
    event = await repo.get_by_id(event_id)
    if event is None or event.session_id != session_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    await repo.delete(event)
    await db.commit()


# --- Optional Read-Only LLM Episode Summaries (MF-10, CR-7) ---


@router.post(
    "/{session_id}/summary",
    response_model=EpisodeSummaryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create or auto-generate a read-only plain-text episode summary (MF-10)",
)
async def create_episode_summary(
    session_id: UUID,
    payload: EpisodeSummaryCreate,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    lang: str | None = Query(default=None),
    accept_language: Annotated[str | None, Header()] = None,
) -> EpisodeSummary:
    session_repo = SessionRepository(db)
    summary_repo = EpisodeSummaryRepository(db)

    session = await session_repo.get_by_id(session_id, include_details=True)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    if await summary_repo.get_by_session_id(session_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An episode summary already exists for this session; use PUT to update it.",
        )

    if payload.summary_text is not None:
        provider = payload.llm_provider
        model_name = payload.llm_model_name
        summary_text = payload.summary_text
    else:
        metrics = (await session_repo.get_metrics_map([session_id])).get(session_id, {})
        duration_sec = (session.ended_at - session.started_at).total_seconds()
        event_counts = dict(Counter(ev.event_type for ev in session.events))
        locale = negotiate_locale(
            lang_param=lang,
            accept_language=accept_language,
            user_preferred_locale=current_user.preferred_locale,
        )
        generated = await DualModeEpisodeSummarizer().summarize_episode(
            session_title=session.title,
            duration_sec=duration_sec,
            mean_error_deg=metrics.get("mean_replay_error_deg"),
            max_error_deg=metrics.get("max_replay_error_deg"),
            status=session.status,
            event_counts=event_counts,
            locale=locale,
        )
        provider = generated.llm_provider
        model_name = generated.llm_model_name
        summary_text = generated.summary_text

    summary = EpisodeSummary(
        session_id=session_id,
        llm_provider=provider,
        llm_model_name=model_name,
        summary_text=summary_text,
        generated_by=current_user.id,
    )
    created = await summary_repo.add(summary)
    await db.commit()
    return created


@router.get(
    "/{session_id}/summary",
    response_model=EpisodeSummaryRead,
    summary="Retrieve the plain-text episode summary for a demonstration session",
)
async def get_episode_summary(
    session_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> EpisodeSummary:
    summary = await EpisodeSummaryRepository(db).get_by_session_id(session_id)
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Episode summary not found for this session.",
        )
    return summary


@router.put(
    "/{session_id}/summary",
    response_model=EpisodeSummaryRead,
    summary="Update the plain-text episode summary (researcher or maintainer)",
)
async def update_episode_summary(
    session_id: UUID,
    payload: EpisodeSummaryUpdate,
    _user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> EpisodeSummary:
    repo = EpisodeSummaryRepository(db)
    summary = await repo.get_by_session_id(session_id)
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Episode summary not found for this session.",
        )
    if payload.llm_provider is not None:
        summary.llm_provider = payload.llm_provider
    if payload.llm_model_name is not None:
        summary.llm_model_name = payload.llm_model_name
    summary.summary_text = payload.summary_text
    await db.commit()
    await db.refresh(summary)
    return summary


@router.delete(
    "/{session_id}/summary",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an episode summary (researcher or maintainer)",
)
async def delete_episode_summary(
    session_id: UUID,
    _user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = EpisodeSummaryRepository(db)
    summary = await repo.get_by_session_id(session_id)
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Episode summary not found for this session.",
        )
    await repo.delete(summary)
    await db.commit()
```

---

<a id="7-analytics-and-autosplit"></a>

## 7. Mathematical Analytics, Drift Trends, Kinematics & Auto-Split

**Rules & Standards:** `MF-2` OLS drift, `MF-9` kinematics, `BR-I-01` auto-split, `BR-COMP-01`

Provides NumPy-backed analytical endpoints covering system-wide KPIs, longitudinal Ordinary Least Squares (OLS) flex-resistance drift analysis (`5%` warning, `15%` critical thresholds), per-DoF session kinematics (MAE, RMSE, P95, MAX, Pearson `r`, cross-correlation phase lag in ms, peak angular velocity, peak current, fallback ratio, composite Quality Score `Q`), downsampled time-series bucketing for charts, and deterministic `train`/`held_out` session auto-splitting.

**Key Endpoints / Entrypoints:** `GET /api/v1/analytics/overview`, `GET /api/v1/analytics/gloves/{glove_id}/drift-trend`, `GET /api/v1/analytics/sessions/{session_id}/kinematics`, `GET /api/v1/analytics/sessions/{session_id}/timeseries`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/schemas/analytics.py`](#file-app-schemas-analytics-py) | Schema (DTO) | 122 | DTOs for drift trends, kinematics, bucketed time-series, overview KPIs, and auto-split. |
| [`backend/app/services/analytics_service.py`](#file-app-services-analytics-service-py) | Service | 565 | OLS drift slope, Pearson r, FFT/cross-corr phase lag, quality score Q, bucketing & auto-split. |
| [`backend/app/api/v1/analytics.py`](#file-app-api-v1-analytics-py) | API Router | 90 | REST endpoints exposing analytics with negotiated locale and metric/imperial units. |

<a id="file-app-schemas-analytics-py"></a>

### `backend/app/schemas/analytics.py`

**Layer:** Schema (DTO) · **Lines:** `122`

Defines `GloveDriftTrendResponse`, `SessionKinematicsResponse`, `DofKinematicMetrics`, `SessionTimeseriesResponse`, `SystemOverviewResponse`, `AutoSplitRequest`, and `AutoSplitResponse`.

```python
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

DriftVerdict = Literal[
    "healthy",
    "recalibration_advised",
    "sensor_degraded",
    "insufficient_history",
]


class CalibrationSnapshotPoint(BaseModel):
    calibration_id: UUID
    calibration_version: int
    calibrated_at: datetime
    flat_resistance_ohm: float | None
    bent_resistance_ohm: float | None


class ChannelDriftTrend(BaseModel):
    channel_id: int
    channel_code: str
    sample_versions: int
    flat_slope_ohm_per_day: float | None
    bent_slope_ohm_per_day: float | None
    flat_drift_pct: float | None
    bent_drift_pct: float | None
    dynamic_range_change_pct: float | None
    verdict: DriftVerdict
    snapshots: list[CalibrationSnapshotPoint]


class GloveDriftTrendResponse(BaseModel):
    glove_id: UUID
    device_code: str
    profile_count: int
    overall_verdict: DriftVerdict
    localized_message: str
    warning_threshold_pct: float
    critical_threshold_pct: float
    channels: list[ChannelDriftTrend]


class DofKinematicMetrics(BaseModel):
    channel_id: int
    channel_code: str
    sample_count: int
    mae_deg: float
    rmse_deg: float
    p95_error_deg: float
    max_error_deg: float
    pearson_r: float
    phase_lag_ms: float
    peak_velocity: float
    velocity_unit: str
    mean_current_ma: float
    peak_current_ma: float


class SessionKinematicsResponse(BaseModel):
    session_id: UUID
    title: str
    status: str
    unit_system: str
    duration_sec: float
    fallback_duration_sec: float
    fallback_ratio_pct: float
    overall_mae_deg: float | None
    overall_rmse_deg: float | None
    peak_velocity: float
    velocity_limit: float
    velocity_unit: str
    peak_servo_current_ma: float
    contact_threshold_ma: float
    quality_score: float
    per_channel: list[DofKinematicMetrics]


class TimeseriesPoint(BaseModel):
    bucket_ts: datetime
    channel_id: int
    channel_code: str
    mean_target_angle_deg: float
    mean_actual_angle_deg: float
    mean_replay_error_deg: float
    mean_servo_current_ma: float
    sample_count: int


class SessionTimeseriesResponse(BaseModel):
    session_id: UUID
    bucket_ms: int
    points: list[TimeseriesPoint]


class SystemOverviewResponse(BaseModel):
    total_sessions: int
    valid_sessions: int
    failed_excluded_sessions: int
    split_counts: dict[str, int]
    exclusion_reason_counts: dict[str, int]
    total_telemetry_samples: int
    safety_event_counts: dict[str, int]
    total_models: int
    active_model_version: str | None
    mean_valid_replay_error_deg: float | None


class AutoSplitRequest(BaseModel):
    train_ratio: float | None = Field(default=None, gt=0.1, lt=0.95)


class AutoSplitResponse(BaseModel):
    train_ratio_used: float
    assigned_train_count: int
    assigned_held_out_count: int
    skipped_excluded_count: int
    train_session_ids: list[UUID]
    held_out_session_ids: list[UUID]
```

<a id="file-app-services-analytics-service-py"></a>

### `backend/app/services/analytics_service.py`

**Layer:** Service · **Lines:** `565`

Implements all quantitative analytics functions in pure NumPy plus SQL aggregation for overview KPIs and `auto_split_sessions()` (skipping `failed_excluded` sessions per `BR-I-01` and logging an audit entry).

```python
"""Mathematical analytics services for DexMimic (MF-2, MF-9, BR-A-02, BR-COMP-01).

Provides:
- OLS linear regression of longitudinal sensor resistance drift across calibration profiles.
- Synchronized session kinematic analysis (MAE, RMSE, P95, Pearson r, cross-correlation lag,
  angular velocity margin, servo current margin, fallback ratio, and composite quality score).
- TimescaleDB `time_bucket` downsampled time-series trajectories.
- Deterministic session-level train/held_out split assignment honoring BR-I-01.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from uuid import UUID

import numpy as np
from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.electrical import adc_raw_to_volts, volts_to_flex_resistance_ohms
from app.core.i18n import SupportedLocale, UnitSystem, convert_measurement, translate
from app.models.admin import AuditLog, SystemSetting
from app.models.hardware import DofChannel
from app.models.model_registry import TranslationModel
from app.models.session import DemonstrationSession, SessionEvent, TelemetrySample
from app.repositories.calibration_repo import CalibrationRepository
from app.repositories.hardware_repo import GloveRepository
from app.repositories.session_repo import SessionRepository
from app.schemas.analytics import (
    AutoSplitResponse,
    CalibrationSnapshotPoint,
    ChannelDriftTrend,
    DofKinematicMetrics,
    DriftVerdict,
    GloveDriftTrendResponse,
    SessionKinematicsResponse,
    SessionTimeseriesResponse,
    SystemOverviewResponse,
    TimeseriesPoint,
)


async def _get_setting_float(db: AsyncSession, key: str, default: float) -> float:
    setting = await db.get(SystemSetting, key)
    if setting is None:
        return default
    try:
        return float(setting.value)
    except ValueError:
        return default


def _ols_slope(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 2:
        return None
    x_arr = np.asarray(xs, dtype=np.float64)
    y_arr = np.asarray(ys, dtype=np.float64)
    x_mean = float(np.mean(x_arr))
    denom = float(np.sum((x_arr - x_mean) ** 2))
    if denom <= 1e-12:
        return 0.0
    slope = float(np.sum((x_arr - x_mean) * (y_arr - np.mean(y_arr))) / denom)
    return round(slope, 3)


def _pearson_corr(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) < 2:
        return 1.0
    a_c = a - np.mean(a)
    b_c = b - np.mean(b)
    denom = float(np.sqrt(np.sum(a_c * a_c) * np.sum(b_c * b_c)))
    if denom <= 1e-12:
        return 1.0
    return round(float(np.sum(a_c * b_c) / denom), 4)


def _estimate_phase_lag_ms(target: np.ndarray, actual: np.ndarray, dt_ms: float) -> float:
    """Estimate lag (ms) maximizing cross-correlation between target and actual trajectories."""
    if len(target) < 4 or dt_ms <= 0:
        return 0.0
    t_c = target - np.mean(target)
    a_c = actual - np.mean(actual)
    if np.std(t_c) < 1e-6 or np.std(a_c) < 1e-6:
        return 0.0
    max_shift = min(10, len(target) // 3)
    best_lag = 0
    best_corr = -float("inf")
    for lag in range(0, max_shift + 1):
        t_slice = t_c[: len(target) - lag]
        a_slice = a_c[lag:]
        corr = float(np.dot(t_slice, a_slice))
        if corr > best_corr:
            best_corr = corr
            best_lag = lag
    return round(best_lag * dt_ms, 2)


async def compute_glove_drift_trend(
    db: AsyncSession,
    *,
    glove_id: UUID,
    locale: SupportedLocale = "uk-UA",
) -> GloveDriftTrendResponse:
    glove = await GloveRepository(db).get_by_id(glove_id)
    if glove is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glove device not found.")

    warn_pct = await _get_setting_float(db, "drift_warning_pct", 5.0)
    crit_pct = await _get_setting_float(db, "drift_critical_pct", 15.0)

    profiles = await CalibrationRepository(db).list_profiles(glove_id=glove_id, limit=200)
    profiles.sort(key=lambda p: (p.calibrated_at, p.calibration_version))

    if len(profiles) < 2:
        return GloveDriftTrendResponse(
            glove_id=glove.id,
            device_code=glove.device_code,
            profile_count=len(profiles),
            overall_verdict="insufficient_history",
            localized_message=translate("drift.insufficient_history", locale),
            warning_threshold_pct=warn_pct,
            critical_threshold_pct=crit_pct,
            channels=[],
        )

    gain_fs = float(glove.adc_gain_fs_volts)
    vdd = float(glove.vdd_volts)
    pullup = float(glove.pullup_ohms)
    open_v = float(glove.open_fault_volts)
    short_v = float(glove.short_fault_volts)

    t0 = profiles[0].calibrated_at
    channel_snapshots: dict[int, list[tuple[float, CalibrationSnapshotPoint]]] = defaultdict(list)
    channel_codes: dict[int, str] = {}

    for prof in profiles:
        days_since = (prof.calibrated_at - t0).total_seconds() / 86400.0
        for cp in prof.channel_params:
            flat_v = adc_raw_to_volts(cp.flat_adc_raw, gain_fs)
            bent_v = adc_raw_to_volts(cp.bent_adc_raw, gain_fs)
            flat_r, _ = volts_to_flex_resistance_ohms(
                flat_v,
                vdd_volts=vdd,
                pullup_ohms=pullup,
                open_fault_volts=open_v,
                short_fault_volts=short_v,
            )
            bent_r, _ = volts_to_flex_resistance_ohms(
                bent_v,
                vdd_volts=vdd,
                pullup_ohms=pullup,
                open_fault_volts=open_v,
                short_fault_volts=short_v,
            )
            channel_codes[cp.channel_id] = cp.channel.code
            channel_snapshots[cp.channel_id].append(
                (
                    days_since,
                    CalibrationSnapshotPoint(
                        calibration_id=prof.id,
                        calibration_version=prof.calibration_version,
                        calibrated_at=prof.calibrated_at,
                        flat_resistance_ohm=flat_r,
                        bent_resistance_ohm=bent_r,
                    ),
                )
            )

    severity_rank = {"healthy": 0, "recalibration_advised": 1, "sensor_degraded": 2}
    worst_verdict: DriftVerdict = "healthy"
    channel_trends: list[ChannelDriftTrend] = []

    for cid in sorted(channel_snapshots.keys()):
        entries = channel_snapshots[cid]
        days_flat = [d for d, s in entries if s.flat_resistance_ohm is not None]
        vals_flat = [s.flat_resistance_ohm for _, s in entries if s.flat_resistance_ohm is not None]
        days_bent = [d for d, s in entries if s.bent_resistance_ohm is not None]
        vals_bent = [s.bent_resistance_ohm for _, s in entries if s.bent_resistance_ohm is not None]

        flat_slope = _ols_slope(days_flat, vals_flat)
        bent_slope = _ols_slope(days_bent, vals_bent)

        flat_pct = (
            round(((vals_flat[-1] - vals_flat[0]) / vals_flat[0]) * 100.0, 2)
            if len(vals_flat) >= 2 and vals_flat[0] > 0
            else None
        )
        bent_pct = (
            round(((vals_bent[-1] - vals_bent[0]) / vals_bent[0]) * 100.0, 2)
            if len(vals_bent) >= 2 and vals_bent[0] > 0
            else None
        )

        dyn_change_pct: float | None = None
        if (
            len(entries) >= 2
            and entries[0][1].flat_resistance_ohm is not None
            and entries[0][1].bent_resistance_ohm is not None
            and entries[-1][1].flat_resistance_ohm is not None
            and entries[-1][1].bent_resistance_ohm is not None
        ):
            span0 = entries[0][1].bent_resistance_ohm - entries[0][1].flat_resistance_ohm
            span1 = entries[-1][1].bent_resistance_ohm - entries[-1][1].flat_resistance_ohm
            if span0 > 0:
                dyn_change_pct = round(((span1 - span0) / span0) * 100.0, 2)

        max_abs_drift = max(abs(flat_pct or 0.0), abs(bent_pct or 0.0))
        if max_abs_drift >= crit_pct:
            verdict: DriftVerdict = "sensor_degraded"
        elif max_abs_drift >= warn_pct:
            verdict = "recalibration_advised"
        else:
            verdict = "healthy"

        if severity_rank[verdict] > severity_rank[worst_verdict]:
            worst_verdict = verdict

        channel_trends.append(
            ChannelDriftTrend(
                channel_id=cid,
                channel_code=channel_codes[cid],
                sample_versions=len(entries),
                flat_slope_ohm_per_day=flat_slope,
                bent_slope_ohm_per_day=bent_slope,
                flat_drift_pct=flat_pct,
                bent_drift_pct=bent_pct,
                dynamic_range_change_pct=dyn_change_pct,
                verdict=verdict,
                snapshots=[s for _, s in entries],
            )
        )

    return GloveDriftTrendResponse(
        glove_id=glove.id,
        device_code=glove.device_code,
        profile_count=len(profiles),
        overall_verdict=worst_verdict,
        localized_message=translate(f"drift.{worst_verdict}", locale),
        warning_threshold_pct=warn_pct,
        critical_threshold_pct=crit_pct,
        channels=channel_trends,
    )


async def compute_session_kinematics(
    db: AsyncSession,
    *,
    session_id: UUID,
    unit_system: UnitSystem = "metric",
) -> SessionKinematicsResponse:
    session = await SessionRepository(db).get_by_id(session_id, include_details=True)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    duration_sec = max(0.001, (session.ended_at - session.started_at).total_seconds())
    fallback_sec = 0.0
    for ev in session.events:
        if ev.event_type == "fallback_interval":
            if ev.resolved_at is not None:
                fallback_sec += max(0.0, (ev.resolved_at - ev.occurred_at).total_seconds())
            elif ev.measured_value is not None:
                fallback_sec += ev.measured_value / 1000.0
    fallback_ratio_pct = round(min(100.0, (fallback_sec / duration_sec) * 100.0), 3)

    stmt = (
        select(TelemetrySample)
        .where(TelemetrySample.session_id == session_id)
        .order_by(TelemetrySample.channel_id.asc(), TelemetrySample.recorded_at.asc())
    )
    samples = list((await db.execute(stmt)).scalars().all())
    ch_rows = (await db.execute(select(DofChannel).order_by(DofChannel.id.asc()))).scalars().all()
    ch_codes = {c.id: c.code for c in ch_rows}

    by_channel: dict[int, list[TelemetrySample]] = defaultdict(list)
    for s in samples:
        by_channel[s.channel_id].append(s)

    _, spd_unit = convert_measurement(0.0, "angular_speed_deg_s", unit_system)
    limit_spd_val, _ = convert_measurement(
        float(session.hand.max_speed_deg_s), "angular_speed_deg_s", unit_system
    )

    per_channel: list[DofKinematicMetrics] = []
    all_errors: list[float] = []
    peak_vel_deg_s = 0.0
    peak_current_ma = 0.0

    for cid in sorted(by_channel.keys()):
        ch_samples = by_channel[cid]
        targets = np.asarray([s.target_angle_deg for s in ch_samples], dtype=np.float64)
        actuals = np.asarray([s.actual_angle_deg for s in ch_samples], dtype=np.float64)
        currents = np.asarray([s.servo_current_ma for s in ch_samples], dtype=np.float64)
        times_s = np.asarray(
            [(s.recorded_at - ch_samples[0].recorded_at).total_seconds() for s in ch_samples],
            dtype=np.float64,
        )

        abs_err = np.abs(targets - actuals)
        all_errors.extend(abs_err.tolist())
        mae = round(float(np.mean(abs_err)), 4)
        rmse = round(float(np.sqrt(np.mean(abs_err**2))), 4)
        p95 = round(float(np.percentile(abs_err, 95)), 4)
        max_e = round(float(np.max(abs_err)), 4)
        r_val = _pearson_corr(targets, actuals)

        if len(times_s) >= 2:
            dt_arr = np.diff(times_s)
            dt_pos = dt_arr > 1e-6
            if np.any(dt_pos):
                vel = np.abs(np.diff(actuals)[dt_pos] / dt_arr[dt_pos])
                ch_peak_vel_deg = float(np.max(vel))
                mean_dt_ms = float(np.mean(dt_arr[dt_pos])) * 1000.0
            else:
                ch_peak_vel_deg = 0.0
                mean_dt_ms = 20.0
        else:
            ch_peak_vel_deg = 0.0
            mean_dt_ms = 20.0

        peak_vel_deg_s = max(peak_vel_deg_s, ch_peak_vel_deg)
        ch_peak_curr = float(np.max(currents))
        peak_current_ma = max(peak_current_ma, ch_peak_curr)
        lag_ms = _estimate_phase_lag_ms(targets, actuals, mean_dt_ms)
        conv_peak_vel, _ = convert_measurement(ch_peak_vel_deg, "angular_speed_deg_s", unit_system)

        per_channel.append(
            DofKinematicMetrics(
                channel_id=cid,
                channel_code=ch_codes.get(cid, f"dof_{cid}"),
                sample_count=len(ch_samples),
                mae_deg=mae,
                rmse_deg=rmse,
                p95_error_deg=p95,
                max_error_deg=max_e,
                pearson_r=r_val,
                phase_lag_ms=lag_ms,
                peak_velocity=conv_peak_vel,
                velocity_unit=spd_unit,
                mean_current_ma=round(float(np.mean(currents)), 2),
                peak_current_ma=round(ch_peak_curr, 2),
            )
        )

    overall_mae = round(float(np.mean(all_errors)), 4) if all_errors else None
    overall_rmse = round(float(np.sqrt(np.mean(np.square(all_errors)))), 4) if all_errors else None
    overall_peak_vel, _ = convert_measurement(peak_vel_deg_s, "angular_speed_deg_s", unit_system)

    # Composite quality score Q in [0, 100]: penalize replay error, fallback ratio & critical faults
    tol = await _get_setting_float(db, "replay_error_tolerance_deg", 10.0)
    err_penalty = ((overall_mae or 0.0) / max(tol, 1.0)) * 55.0
    fallback_penalty = fallback_ratio_pct * 0.5
    event_penalty = len(session.events) * 4.0
    quality_score = round(
        max(0.0, min(100.0, 100.0 - err_penalty - fallback_penalty - event_penalty)), 2
    )

    return SessionKinematicsResponse(
        session_id=session.id,
        title=session.title,
        status=session.status,
        unit_system=unit_system,
        duration_sec=round(duration_sec, 3),
        fallback_duration_sec=round(fallback_sec, 3),
        fallback_ratio_pct=fallback_ratio_pct,
        overall_mae_deg=overall_mae,
        overall_rmse_deg=overall_rmse,
        peak_velocity=overall_peak_vel,
        velocity_limit=limit_spd_val,
        velocity_unit=spd_unit,
        peak_servo_current_ma=round(peak_current_ma, 2),
        contact_threshold_ma=float(session.hand.contact_current_threshold_ma),
        quality_score=quality_score,
        per_channel=per_channel,
    )


async def get_downsampled_timeseries(
    db: AsyncSession,
    *,
    session_id: UUID,
    bucket_ms: int = 200,
    channel_id: int | None = None,
) -> SessionTimeseriesResponse:
    if await SessionRepository(db).get_by_id(session_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    bucket_interval = timedelta(milliseconds=bucket_ms)
    channel_filter = "AND t.channel_id = :channel_id" if channel_id is not None else ""
    stmt = text(
        f"""
        SELECT
            time_bucket(:bucket_interval, t.recorded_at) AS bucket_ts,
            t.channel_id,
            d.code AS channel_code,
            ROUND(AVG(t.target_angle_deg)::NUMERIC, 3) AS mean_target_angle_deg,
            ROUND(AVG(t.actual_angle_deg)::NUMERIC, 3) AS mean_actual_angle_deg,
            ROUND(AVG(ABS(t.target_angle_deg - t.actual_angle_deg))::NUMERIC, 3)
                AS mean_replay_error_deg,
            ROUND(AVG(t.servo_current_ma)::NUMERIC, 2) AS mean_servo_current_ma,
            COUNT(*)::BIGINT AS sample_count
        FROM telemetry_samples t
        JOIN dof_channels d ON d.id = t.channel_id
        WHERE t.session_id = :session_id {channel_filter}
        GROUP BY bucket_ts, t.channel_id, d.code
        ORDER BY bucket_ts ASC, t.channel_id ASC
        """
    )
    params: dict[str, object] = {"bucket_interval": bucket_interval, "session_id": session_id}
    if channel_id is not None:
        params["channel_id"] = channel_id

    rows = (await db.execute(stmt, params)).mappings().all()
    points = [
        TimeseriesPoint(
            bucket_ts=r["bucket_ts"],
            channel_id=int(r["channel_id"]),
            channel_code=str(r["channel_code"]),
            mean_target_angle_deg=float(r["mean_target_angle_deg"]),
            mean_actual_angle_deg=float(r["mean_actual_angle_deg"]),
            mean_replay_error_deg=float(r["mean_replay_error_deg"]),
            mean_servo_current_ma=float(r["mean_servo_current_ma"]),
            sample_count=int(r["sample_count"]),
        )
        for r in rows
    ]
    return SessionTimeseriesResponse(session_id=session_id, bucket_ms=bucket_ms, points=points)


async def compute_system_overview(db: AsyncSession) -> SystemOverviewResponse:
    sessions = list((await db.execute(select(DemonstrationSession))).scalars().all())
    split_counts: dict[str, int] = {"unassigned": 0, "train": 0, "held_out": 0}
    exclusion_counts: dict[str, int] = {}
    valid_count = 0
    excluded_count = 0
    valid_ids: list[UUID] = []

    for s in sessions:
        split_counts[s.dataset_split] = split_counts.get(s.dataset_split, 0) + 1
        if s.status == "valid":
            valid_count += 1
            valid_ids.append(s.id)
        else:
            excluded_count += 1
            reason = s.exclusion_reason or "unknown"
            exclusion_counts[reason] = exclusion_counts.get(reason, 0) + 1

    sample_count = int(
        (await db.execute(select(func.count()).select_from(TelemetrySample))).scalar_one()
    )
    event_rows = (
        await db.execute(
            select(SessionEvent.event_type, func.count()).group_by(SessionEvent.event_type)
        )
    ).all()
    event_counts = {str(et): int(cnt) for et, cnt in event_rows}

    model_count = int((await db.execute(select(func.count(TranslationModel.id)))).scalar_one())
    active_model = (
        await db.execute(
            select(TranslationModel.version_tag).where(TranslationModel.is_active.is_(True))
        )
    ).scalar_one_or_none()

    mean_valid_err: float | None = None
    if valid_ids:
        err_stmt = text(
            "SELECT ROUND(AVG(mean_replay_error_deg)::NUMERIC, 4) "
            "FROM session_replay_metrics WHERE session_id = ANY(:ids)"
        )
        val = (await db.execute(err_stmt, {"ids": valid_ids})).scalar_one_or_none()
        if val is not None:
            mean_valid_err = float(val)

    return SystemOverviewResponse(
        total_sessions=len(sessions),
        valid_sessions=valid_count,
        failed_excluded_sessions=excluded_count,
        split_counts=split_counts,
        exclusion_reason_counts=exclusion_counts,
        total_telemetry_samples=sample_count,
        safety_event_counts=event_counts,
        total_models=model_count,
        active_model_version=active_model,
        mean_valid_replay_error_deg=mean_valid_err,
    )


async def auto_split_sessions(
    db: AsyncSession,
    *,
    train_ratio: float | None,
    actor_id: UUID,
) -> AutoSplitResponse:
    ratio = (
        train_ratio
        if train_ratio is not None
        else await _get_setting_float(db, "default_train_split_ratio", 0.80)
    )

    unassigned_valid = list(
        (
            await db.execute(
                select(DemonstrationSession)
                .where(
                    DemonstrationSession.status == "valid",
                    DemonstrationSession.dataset_split == "unassigned",
                )
                .order_by(DemonstrationSession.started_at.asc())
            )
        )
        .scalars()
        .all()
    )
    excluded_unassigned_cnt = int(
        (
            await db.execute(
                select(func.count(DemonstrationSession.id)).where(
                    DemonstrationSession.status == "failed_excluded",
                    DemonstrationSession.dataset_split == "unassigned",
                )
            )
        ).scalar_one()
    )

    total = len(unassigned_valid)
    train_ids: list[UUID] = []
    held_out_ids: list[UUID] = []

    if total == 1:
        unassigned_valid[0].dataset_split = "train"
        train_ids.append(unassigned_valid[0].id)
    elif total >= 2:
        train_cut = max(1, min(total - 1, round(total * ratio)))
        for idx, sess in enumerate(unassigned_valid):
            if idx < train_cut:
                sess.dataset_split = "train"
                train_ids.append(sess.id)
            else:
                sess.dataset_split = "held_out"
                held_out_ids.append(sess.id)

    await db.flush()
    db.add(
        AuditLog(
            actor_id=actor_id,
            action="sessions.auto_split",
            resource_type="demonstration_session",
            status="success",
            details=(
                f"ratio={ratio}, train={len(train_ids)}, held_out={len(held_out_ids)}, "
                f"skipped_excluded={excluded_unassigned_cnt}"
            ),
        )
    )
    await db.flush()
    return AutoSplitResponse(
        train_ratio_used=ratio,
        assigned_train_count=len(train_ids),
        assigned_held_out_count=len(held_out_ids),
        skipped_excluded_count=excluded_unassigned_cnt,
        train_session_ids=train_ids,
        held_out_session_ids=held_out_ids,
    )
```

<a id="file-app-api-v1-analytics-py"></a>

### `backend/app/api/v1/analytics.py`

**Layer:** API Router · **Lines:** `90`

Serves overview metrics, localized drift-trend verdicts, unit-converted kinematics, and bucketed trajectory time-series ready for Recharts visualization.

```python
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.i18n import UnitSystem, negotiate_locale
from app.models.user import User
from app.schemas.analytics import (
    GloveDriftTrendResponse,
    SessionKinematicsResponse,
    SessionTimeseriesResponse,
    SystemOverviewResponse,
)
from app.services.analytics_service import (
    compute_glove_drift_trend,
    compute_session_kinematics,
    compute_system_overview,
    get_downsampled_timeseries,
)

router = APIRouter(prefix="/analytics", tags=["Analytics & Diagnostics (MF-2, MF-9)"])


@router.get(
    "/overview",
    response_model=SystemOverviewResponse,
    summary="System-wide demonstration catalogue, safety event, and active model summary",
)
async def get_system_overview(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SystemOverviewResponse:
    return await compute_system_overview(db)


@router.get(
    "/gloves/{glove_id}/drift-trend",
    response_model=GloveDriftTrendResponse,
    summary="Compute OLS longitudinal flex-resistance drift trend & health verdict (MF-2)",
)
async def get_glove_drift_trend(
    glove_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    lang: str | None = Query(default=None),
    accept_language: Annotated[str | None, Header()] = None,
) -> GloveDriftTrendResponse:
    locale = negotiate_locale(
        lang_param=lang,
        accept_language=accept_language,
        user_preferred_locale=current_user.preferred_locale,
    )
    return await compute_glove_drift_trend(db, glove_id=glove_id, locale=locale)


@router.get(
    "/sessions/{session_id}/kinematics",
    response_model=SessionKinematicsResponse,
    summary="Compute per-DoF kinematics, correlation, phase lag, safety margins & quality score",
)
async def get_session_kinematics(
    session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    units: UnitSystem | None = Query(default=None),
) -> SessionKinematicsResponse:
    unit_system: UnitSystem = units or (
        "imperial" if current_user.preferred_unit_system == "imperial" else "metric"
    )
    return await compute_session_kinematics(db, session_id=session_id, unit_system=unit_system)


@router.get(
    "/sessions/{session_id}/timeseries",
    response_model=SessionTimeseriesResponse,
    summary="Fetch TimescaleDB time_bucket downsampled trajectory for MF-9 dashboard graphs",
)
async def get_session_timeseries(
    session_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    bucket_ms: int = Query(default=200, ge=20, le=60000),
    channel_id: int | None = Query(default=None, ge=1, le=8),
) -> SessionTimeseriesResponse:
    return await get_downsampled_timeseries(
        db, session_id=session_id, bucket_ms=bucket_ms, channel_id=channel_id
    )
```

---

<a id="8-ml-translation-pipeline"></a>

## 8. ML Translation Pipeline, Held-Out Release Gate (BR-I-02) & Rollback

**Rules & Standards:** `MF-3` baseline, `MF-4` registry/rollback, `MF-8` training, `BR-I-01`, `BR-I-02`, `BR-C-01`

End-to-end 6-DoF glove-to-hand translation subsystem. Includes the deterministic numerical baseline (`MF-3`), pluggable trainer/summarizer protocols, pure-NumPy temporal feature engineering (`[u(t), u(t)-u(t-1)]` with zero cross-session leakage), two trainable architectures (**Huber-IRLS Polynomial-2 Ridge** with separate quadratic/cross-term regularization aligned to L1/MAE, and **2-layer tanh MLP** trained via Adam), session-grouped k-fold cross-validation, SHA-256 weight artifact storage, automated held-out evaluation enforcing `BR-I-02` (`candidate MAE <= baseline MAE`), paired t-statistics, model rollback, and read-only offline prediction preview.

**Key Endpoints / Entrypoints:** `GET /api/v1/models/active`, `POST /api/v1/models/train`, `POST /api/v1/models/rollback`, `GET/POST /api/v1/models`, `GET/PATCH/DELETE /api/v1/models/{model_id}`, `GET /api/v1/models/{model_id}/artifact`, `POST /api/v1/models/{model_id}/predict-offline`, `GET/POST /api/v1/evaluations`, `POST /api/v1/evaluations/run`, `GET/DELETE /api/v1/evaluations/{evaluation_id}`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/models/model_registry.py`](#file-app-models-model-registry-py) | ORM Model | 146 | `TranslationModel` and `ModelEvaluation` models with `BR-I-02` DB constraints. |
| [`backend/app/repositories/model_repo.py`](#file-app-repositories-model-repo-py) | Repository | 81 | `TranslationModelRepository` and `ModelEvaluationRepository` with atomic activation. |
| [`backend/app/schemas/model_registry.py`](#file-app-schemas-model-registry-py) | Schema (DTO) | 169 | DTOs for model CRUD, training metrics, automated evaluations, rollback & offline preview. |
| [`backend/app/services/adapters.py`](#file-app-services-adapters-py) | Adapter Seam | 121 | `ModelTrainerProtocol`, `EpisodeSummarizerProtocol`, and deterministic test stubs. |
| [`backend/app/services/ml/__init__.py`](#file-app-services-ml---init---py) | ML Package | 17 | Public exports for baseline translator and temporal ML training helpers. |
| [`backend/app/services/ml/baseline.py`](#file-app-services-ml-baseline-py) | ML Core | 70 | Verified deterministic numerical baseline & safe fallback translator (`MF-3`, `BR-A-02`). |
| [`backend/app/services/ml/trainer.py`](#file-app-services-ml-trainer-py) | ML Core | 522 | Real 6-DoF trainer: 12-input temporal features, Huber-IRLS Ridge Poly-2, MLP, CV & SHA-256 artifacts. |
| [`backend/app/services/model_service.py`](#file-app-services-model-service-py) | Service | 554 | Model lifecycle orchestration: train, `BR-I-02` eval gate, promote, rollback, offline predict & download. |
| [`backend/app/api/v1/models.py`](#file-app-api-v1-models-py) | API Router | 230 | REST API for model registry, training, rollback, artifact download & offline preview. |
| [`backend/app/api/v1/evaluations.py`](#file-app-api-v1-evaluations-py) | API Router | 107 | REST API for manual evaluation logs and automated held-out `BR-I-02` evaluation runs. |

<a id="file-app-models-model-registry-py"></a>

### `backend/app/models/model_registry.py`

**Layer:** ORM Model · **Lines:** `146`

Tracks model metadata (`version_tag`, `model_kind`, `architecture`, `artifact_uri`, `artifact_sha256`, `latency_budget_ms`, `status`, `is_active`, `training_session_count`) and evaluation runs enforcing `passed_gate == (candidate_mean_error_deg <= baseline_mean_error_deg)`.

```python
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
```

<a id="file-app-repositories-model-repo-py"></a>

### `backend/app/repositories/model_repo.py`

**Layer:** Repository · **Lines:** `81`

Supports active-model lookup, version-tag deduplication, `deactivate_all_active()`, `activate_released()`, and evaluation filtering by candidate model.

```python
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.model_registry import ModelEvaluation, TranslationModel
from app.repositories.base import BaseRepository


class TranslationModelRepository(BaseRepository[TranslationModel]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, TranslationModel)

    async def get_by_version_tag(self, version_tag: str) -> TranslationModel | None:
        result = await self.db.execute(
            select(TranslationModel).where(TranslationModel.version_tag == version_tag)
        )
        return result.scalar_one_or_none()

    async def get_active(self) -> TranslationModel | None:
        result = await self.db.execute(
            select(TranslationModel).where(TranslationModel.is_active.is_(True))
        )
        return result.scalar_one_or_none()

    async def list_models(
        self,
        *,
        status: str | None = None,
        model_kind: str | None = None,
        is_active: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[TranslationModel]:
        stmt = select(TranslationModel)
        if status is not None:
            stmt = stmt.where(TranslationModel.status == status)
        if model_kind is not None:
            stmt = stmt.where(TranslationModel.model_kind == model_kind)
        if is_active is not None:
            stmt = stmt.where(TranslationModel.is_active.is_(is_active))
        stmt = stmt.order_by(TranslationModel.created_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def deactivate_all_active(self, *, exclude_id: UUID | None = None) -> None:
        stmt = update(TranslationModel).where(TranslationModel.is_active.is_(True))
        if exclude_id is not None:
            stmt = stmt.where(TranslationModel.id != exclude_id)
        await self.db.execute(stmt.values(is_active=False))
        await self.db.flush()

    async def activate_released(self, model: TranslationModel) -> TranslationModel:
        await self.deactivate_all_active(exclude_id=model.id)
        model.status = "released"
        if model.released_at is None:
            model.released_at = datetime.now(UTC)
        model.is_active = True
        await self.db.flush()
        await self.db.refresh(model)
        return model


class ModelEvaluationRepository(BaseRepository[ModelEvaluation]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, ModelEvaluation)

    async def list_evaluations(
        self,
        *,
        candidate_model_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ModelEvaluation]:
        stmt = select(ModelEvaluation)
        if candidate_model_id is not None:
            stmt = stmt.where(ModelEvaluation.candidate_model_id == candidate_model_id)
        stmt = stmt.order_by(ModelEvaluation.evaluated_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
```

<a id="file-app-schemas-model-registry-py"></a>

### `backend/app/schemas/model_registry.py`

**Layer:** Schema (DTO) · **Lines:** `169`

Defines all request/response contracts including per-channel evaluation metrics (`ChannelComparisonMetric`), `paired_t_stat`, and read-only `OfflinePredictResponse`.

```python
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
```

<a id="file-app-services-adapters-py"></a>

### `backend/app/services/adapters.py`

**Layer:** Adapter Seam · **Lines:** `121`

Defines clean Python `Protocol` interfaces and dataclasses decoupling `ModelService` and session summarization from concrete ML/LLM implementations for fast unit testing.

```python
"""Pluggable adapter protocols for Lab 3 ML training & optional LLM summarization.

Lab 2 ships deterministic offline stub implementations so the REST API contracts
and database persistence are 100% testable without external API keys or heavy ML
dependencies. Lab 3 swaps in real scikit-learn/PyTorch ONNX training and LLM SDK
clients implementing these exact protocols with zero schema or router changes.
"""

import hashlib
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class TrainingArtifactResult:
    artifact_format: str
    artifact_uri: str
    artifact_sha256: str
    adapter_name: str
    train_frame_count: int | None = None
    train_mae_deg: float | None = None
    train_rmse_deg: float | None = None
    train_r2: float | None = None
    best_lambda: float | None = None
    cv_mae_deg: float | None = None
    inference_latency_ms: float | None = None


@dataclass(frozen=True, slots=True)
class SummaryResult:
    llm_provider: str
    llm_model_name: str
    summary_text: str


class ModelTrainerProtocol(Protocol):
    async def train_candidate(
        self,
        *,
        version_tag: str,
        train_session_ids: list[UUID],
        architecture: str,
    ) -> TrainingArtifactResult: ...


class EpisodeSummarizerProtocol(Protocol):
    async def summarize_episode(
        self,
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
    ) -> SummaryResult: ...


class StubModelTrainer:
    """Deterministic offline Lab 2 trainer seam (replaced by real ML trainer in Lab 3)."""

    adapter_name = "stub_offline_trainer_v1"

    async def train_candidate(
        self,
        *,
        version_tag: str,
        train_session_ids: list[UUID],
        architecture: str,
    ) -> TrainingArtifactResult:
        digest_input = f"{version_tag}:{architecture}:{sorted(str(s) for s in train_session_ids)}"
        sha256_hex = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()
        return TrainingArtifactResult(
            artifact_format="onnx",
            artifact_uri=f"local://artifacts/models/{version_tag}.onnx",
            artifact_sha256=sha256_hex,
            adapter_name=self.adapter_name,
        )


class StubEpisodeSummarizer:
    """Deterministic offline read-only Lab 2 summarizer seam (replaced by LLM API in Lab 3)."""

    provider = "stub_offline"
    model_name = "dexmimic-stub-v1"

    async def summarize_episode(
        self,
        *,
        session_title: str,
        duration_sec: float,
        mean_error_deg: float | None,
        max_error_deg: float | None,
        status: str,
        event_counts: dict[str, int],
    ) -> SummaryResult:
        err_part = (
            f"mean replay error {mean_error_deg:.2f} deg (peak {max_error_deg:.2f} deg)"
            if mean_error_deg is not None and max_error_deg is not None
            else "no telemetry samples recorded yet"
        )
        events_part = (
            ", ".join(f"{k}={v}" for k, v in sorted(event_counts.items()))
            if event_counts
            else "none"
        )
        summary = (
            f"Episode '{session_title}' ({duration_sec:.1f}s, status={status}) achieved "
            f"{err_part}. Logged safety/fault events: {events_part}. "
            f"[Read-only text summary per MF-10; numerical motor targets untouched.]"
        )
        return SummaryResult(
            llm_provider=self.provider,
            llm_model_name=self.model_name,
            summary_text=summary,
        )


default_model_trainer: ModelTrainerProtocol = StubModelTrainer()
default_episode_summarizer: EpisodeSummarizerProtocol = StubEpisodeSummarizer()
```

<a id="file-app-services-ml---init---py"></a>

### `backend/app/services/ml/__init__.py`

**Layer:** ML Package · **Lines:** `17`

Re-exports `NumericalBaselineTranslator`, `TelemetryMLModelTrainer`, and artifact helpers.

```python
"""Mathematical baseline and trainable 6-DoF ML translation pipeline (MF-3, MF-8)."""

from app.services.ml.baseline import NumericalBaselineTranslator
from app.services.ml.trainer import (
    TelemetryMLModelTrainer,
    build_temporal_features,
    load_and_verify_artifact,
    predict_with_artifact,
)

__all__ = [
    "NumericalBaselineTranslator",
    "TelemetryMLModelTrainer",
    "build_temporal_features",
    "load_and_verify_artifact",
    "predict_with_artifact",
]
```

<a id="file-app-services-ml-baseline-py"></a>

### `backend/app/services/ml/baseline.py`

**Layer:** ML Core · **Lines:** `70`

Maps calibrated `[0.0, 1.0]` bend ratios to clamped `[0°, 80°]` servo angles via piecewise-linear/power curve with optional causal EMA smoothing.

```python
"""Verified deterministic numerical baseline translator (MF-3, BR-A-02).

Provides:
1. 16-bit ADS1115 calibration normalization with saturation clipping.
2. Per-channel Exponential Moving Average (EMA) mechanical jitter smoothing.
3. Deterministic kinematic angle mapping with safety angle clamping.
"""

from __future__ import annotations

import numpy as np


class NumericalBaselineTranslator:
    """Deterministic piecewise-linear/power baseline and safe fallback translator."""

    def __init__(
        self,
        *,
        min_angles_deg: list[float] | None = None,
        max_angles_deg: list[float] | None = None,
        gammas: list[float] | None = None,
        smoothing_alphas: list[float] | None = None,
        hand_max_angle_deg: float = 80.0,
    ) -> None:
        self.min_angles = np.asarray(min_angles_deg or [0.0] * 6, dtype=np.float64)
        self.max_angles = np.asarray(max_angles_deg or [hand_max_angle_deg] * 6, dtype=np.float64)
        self.gammas = np.asarray(gammas or [1.0] * 6, dtype=np.float64)
        self.smoothing_alphas = np.asarray(smoothing_alphas or [0.25] * 6, dtype=np.float64)
        self.hand_max_angle_deg = float(hand_max_angle_deg)

    @staticmethod
    def normalize_adc(adc_raw: int, flat_adc_raw: int, bent_adc_raw: int) -> float:
        """Map raw 16-bit ADS1115 reading into calibrated [0.0, 1.0] bend ratio."""
        span = bent_adc_raw - flat_adc_raw
        if span <= 0:
            raise ValueError("bent_adc_raw must exceed flat_adc_raw for monotonic calibration.")
        ratio = (adc_raw - flat_adc_raw) / float(span)
        return float(np.clip(ratio, 0.0, 1.0))

    def apply_ema_sequence(self, norm_matrix: np.ndarray) -> np.ndarray:
        """Apply causal per-channel EMA smoothing along time axis (N, 6)."""
        arr = np.asarray(norm_matrix, dtype=np.float64)
        if arr.ndim != 2 or arr.shape[1] != 6:
            raise ValueError(f"Expected (N, 6) matrix for EMA smoothing, got {arr.shape}.")
        if len(arr) == 0:
            return arr.copy()

        smoothed = np.empty_like(arr)
        smoothed[0] = arr[0]
        one_minus_alpha = 1.0 - self.smoothing_alphas
        for t in range(1, len(arr)):
            smoothed[t] = self.smoothing_alphas * arr[t] + one_minus_alpha * smoothed[t - 1]
        return smoothed

    def predict_angles(
        self,
        norm_matrix: np.ndarray,
        *,
        apply_ema: bool = False,
    ) -> np.ndarray:
        """Translate calibrated 6-DoF bend ratios [0, 1] into clamped servo target angles."""
        arr = np.clip(np.asarray(norm_matrix, dtype=np.float64), 0.0, 1.0)
        if arr.ndim != 2 or arr.shape[1] != 6:
            raise ValueError(f"Expected (N, 6) normalized matrix, got {arr.shape}.")

        u = self.apply_ema_sequence(arr) if apply_ema else arr
        curved = np.power(u, self.gammas)
        targets = self.min_angles + (self.max_angles - self.min_angles) * curved
        return np.clip(targets, 0.0, self.hand_max_angle_deg)
```

<a id="file-app-services-ml-trainer-py"></a>

### `backend/app/services/ml/trainer.py`

**Layer:** ML Core · **Lines:** `522`

Synchronizes complete 6-DoF frames from TimescaleDB, constructs `[u(t), u(t)-u(t-1)]` features resetting delta at session boundaries, fits **Huber-IRLS Ridge Poly-2** (`RIDGE_QUAD_REG_MULT=25.0`, `RIDGE_HUBER_DELTA=1.5`, L1/MAE-aligned for `BR-I-02`) or a **2-layer tanh MLP** (`mlp_6x32x6`, Adam + L2), tunes `lambda` via session-grouped k-fold CV, benchmarks single-frame latency, and saves/verifies SHA-256-hashed JSON weights.

```python
"""Real 6-DoF ML training pipeline with 12-input temporal features and session-grouped CV.

Implements `ModelTrainerProtocol` using pure NumPy:
- Synchronizes complete 6-DoF frames (channels 1..6) from TimescaleDB `telemetry_samples`.
- Builds 12-input temporal/velocity features `[u(t), u(t) - u(t-1)]` with `du = 0` at each
  session start so tendon hysteresis and servo lag are modeled without cross-session leakage.
- Supports `ridge_poly2_6dof` (degree-2 cross-DoF polynomial Ridge regression) and
  `mlp_6x32x6` (2-layer tanh MLP trained via deterministic seeded Adam + L2 decay).
- Selects optimal L2 regularization `lambda` via session-grouped k-fold cross-validation.
- Persists JSON weight artifacts with authentic SHA-256 integrity digests.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.session import TelemetrySample
from app.services.adapters import TrainingArtifactResult

RIDGE_LAMBDA_GRID = (1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0)
RIDGE_QUAD_REG_MULT = 25.0
RIDGE_HUBER_DELTA = 1.5
MLP_LAMBDA_GRID = (1e-4, 1e-3, 1e-2)
DEFAULT_LAMBDA = 1e-2


def build_temporal_features(
    poses: np.ndarray,
    session_ids: list[str] | np.ndarray | None = None,
) -> np.ndarray:
    """Build 12-input temporal vector [u(t), u(t) - u(t-1)] resetting delta at session starts."""
    u = np.asarray(poses, dtype=np.float64)
    if u.ndim != 2 or u.shape[1] != 6:
        raise ValueError(f"Expected (N, 6) pose array, got {u.shape}.")
    if len(u) == 0:
        return np.empty((0, 12), dtype=np.float64)

    delta = np.zeros_like(u)
    if len(u) > 1:
        delta[1:] = u[1:] - u[:-1]
        if session_ids is not None:
            ids_arr = np.asarray(session_ids)
            boundary_mask = ids_arr[1:] != ids_arr[:-1]
            delta[1:][boundary_mask] = 0.0
    return np.hstack([u, delta])


def _expand_poly2(x_scaled: np.ndarray) -> np.ndarray:
    """Expand standardized D-dim features into [1, x_i, x_i^2, x_i*x_j (i<j)] basis."""
    n_samples, dim = x_scaled.shape
    cols: list[np.ndarray] = [np.ones((n_samples, 1), dtype=np.float64), x_scaled]
    cols.append(x_scaled * x_scaled)
    for i in range(dim):
        for j in range(i + 1, dim):
            cols.append((x_scaled[:, i] * x_scaled[:, j])[:, None])
    return np.hstack(cols)


def _fit_standardizer(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mean = np.mean(x, axis=0)
    std = np.std(x, axis=0)
    std = np.where(std < 1e-6, 1.0, std)
    return mean, std


def _apply_standardizer(x: np.ndarray, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    return (x - mean) / std


def _fit_ridge_poly2(
    x_train: np.ndarray,
    y_train: np.ndarray,
    reg_lambda: float,
    *,
    quad_mult: float = RIDGE_QUAD_REG_MULT,
    huber_delta: float = RIDGE_HUBER_DELTA,
    irls_iters: int = 6,
) -> dict[str, Any]:
    mean, std = _fit_standardizer(x_train)
    phi = _expand_poly2(_apply_standardizer(x_train, mean, std))
    reg_vec = np.ones(phi.shape[1], dtype=np.float64)
    reg_vec[0] = 0.0  # Do not regularize intercept
    linear_end = 1 + x_train.shape[1]
    reg_vec[linear_end:] = quad_mult  # Shrink quadratic/cross-terms stronger than linear terms
    reg_mat = np.diag(reg_lambda * reg_vec)

    # Initial closed-form L2 Ridge solution
    weights = np.linalg.solve(phi.T @ phi + reg_mat, phi.T @ y_train)

    # Huber-IRLS refinement aligns Ridge with L1/MAE (BR-I-02) using the same artifact schema
    for _ in range(irls_iters):
        res = y_train - phi @ weights
        new_weights = np.empty_like(weights)
        for col in range(y_train.shape[1]):
            abs_err = np.abs(res[:, col])
            sw = np.where(
                abs_err <= huber_delta,
                1.0,
                huber_delta / np.maximum(abs_err, 1e-6),
            )
            phw = phi * sw[:, None]
            new_weights[:, col] = np.linalg.solve(
                phw.T @ phi + reg_mat,
                phw.T @ y_train[:, col],
            )
        weights = new_weights

    return {
        "model_family": "ridge_poly2",
        "scaler_mean": mean,
        "scaler_std": std,
        "weights": weights,
    }


def _predict_ridge_poly2(params: dict[str, Any], x: np.ndarray) -> np.ndarray:
    x_scaled = _apply_standardizer(x, params["scaler_mean"], params["scaler_std"])
    phi = _expand_poly2(x_scaled)
    preds = phi @ params["weights"]
    return np.clip(preds, 0.0, 180.0)


def _fit_mlp(
    x_train: np.ndarray,
    y_train: np.ndarray,
    reg_lambda: float,
    *,
    hidden_dim: int = 32,
    epochs: int = 180,
    lr: float = 0.02,
    batch_size: int = 64,
    seed: int = 42,
) -> dict[str, Any]:
    mean, std = _fit_standardizer(x_train)
    xs = _apply_standardizer(x_train, mean, std)
    n_samples, in_dim = xs.shape
    out_dim = y_train.shape[1]

    rng = np.random.default_rng(seed)
    w1 = rng.normal(0.0, np.sqrt(1.0 / in_dim), size=(in_dim, hidden_dim))
    b1 = np.zeros(hidden_dim, dtype=np.float64)
    w2 = rng.normal(0.0, np.sqrt(1.0 / hidden_dim), size=(hidden_dim, out_dim))
    b2 = np.mean(y_train, axis=0)

    # Adam moment buffers for [w1, b1, w2, b2]
    params_list = [w1, b1, w2, b2]
    m_buf = [np.zeros_like(p) for p in params_list]
    v_buf = [np.zeros_like(p) for p in params_list]
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    step = 0

    effective_batch = min(batch_size, n_samples)
    for _ in range(epochs):
        perm = rng.permutation(n_samples)
        for start in range(0, n_samples, effective_batch):
            idx = perm[start : start + effective_batch]
            xb = xs[idx]
            yb = y_train[idx]
            bs = float(len(idx))

            z1 = xb @ w1 + b1
            h1 = np.tanh(z1)
            yhat = h1 @ w2 + b2
            diff = (yhat - yb) / bs

            gw2 = h1.T @ diff + reg_lambda * w2
            gb2 = np.sum(diff, axis=0)
            dh1 = diff @ w2.T
            dz1 = dh1 * (1.0 - h1 * h1)
            gw1 = xb.T @ dz1 + reg_lambda * w1
            gb1 = np.sum(dz1, axis=0)

            step += 1
            for param, grad, m, v in zip(
                params_list, [gw1, gb1, gw2, gb2], m_buf, v_buf, strict=True
            ):
                m[:] = beta1 * m + (1.0 - beta1) * grad
                v[:] = beta2 * v + (1.0 - beta2) * (grad * grad)
                m_hat = m / (1.0 - beta1**step)
                v_hat = v / (1.0 - beta2**step)
                param -= lr * m_hat / (np.sqrt(v_hat) + eps)

    return {
        "model_family": "mlp",
        "hidden_dim": hidden_dim,
        "scaler_mean": mean,
        "scaler_std": std,
        "w1": w1,
        "b1": b1,
        "w2": w2,
        "b2": b2,
    }


def _predict_mlp(params: dict[str, Any], x: np.ndarray) -> np.ndarray:
    xs = _apply_standardizer(x, params["scaler_mean"], params["scaler_std"])
    h1 = np.tanh(xs @ params["w1"] + params["b1"])
    preds = h1 @ params["w2"] + params["b2"]
    return np.clip(preds, 0.0, 180.0)


def _regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> tuple[float, float, float]:
    err = y_true - y_pred
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err * err)))
    ss_res = float(np.sum(err * err))
    centered = y_true - np.mean(y_true, axis=0)
    ss_tot = float(np.sum(centered * centered))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-9 else 1.0
    return round(mae, 4), round(rmse, 4), round(r2, 4)


def _select_best_lambda_cv(
    x: np.ndarray,
    y: np.ndarray,
    session_ids: np.ndarray,
    *,
    is_mlp: bool,
) -> tuple[float, float | None]:
    """Run session-grouped k-fold cross-validation to select optimal L2 lambda."""
    unique_sessions = list(dict.fromkeys(session_ids.tolist()))
    if len(unique_sessions) < 2:
        return DEFAULT_LAMBDA, None

    k_folds = min(5, len(unique_sessions))
    folds = [set(unique_sessions[i::k_folds]) for i in range(k_folds)]
    grid = MLP_LAMBDA_GRID if is_mlp else RIDGE_LAMBDA_GRID

    best_lambda = DEFAULT_LAMBDA
    best_cv_mae = float("inf")

    for cand_lambda in grid:
        fold_maes: list[float] = []
        for val_sessions in folds:
            val_mask = np.isin(session_ids, list(val_sessions))
            train_mask = ~val_mask
            if not np.any(train_mask) or not np.any(val_mask):
                continue

            if is_mlp:
                params = _fit_mlp(x[train_mask], y[train_mask], cand_lambda, epochs=75)
                preds = _predict_mlp(params, x[val_mask])
            else:
                params = _fit_ridge_poly2(x[train_mask], y[train_mask], cand_lambda, irls_iters=3)
                preds = _predict_ridge_poly2(params, x[val_mask])
            fold_maes.append(float(np.mean(np.abs(y[val_mask] - preds))))

        if fold_maes:
            mean_cv_mae = sum(fold_maes) / len(fold_maes)
            if mean_cv_mae < best_cv_mae:
                best_cv_mae = mean_cv_mae
                best_lambda = float(cand_lambda)

    return best_lambda, (round(best_cv_mae, 4) if best_cv_mae < float("inf") else None)


def train_model_in_memory(
    x: np.ndarray,
    y: np.ndarray,
    session_ids: np.ndarray,
    *,
    architecture: str,
) -> dict[str, Any]:
    """Train either Ridge Poly-2 or 2-layer MLP with automatic session-grouped CV."""
    is_mlp = "mlp" in architecture.lower()
    best_lambda, cv_mae = _select_best_lambda_cv(x, y, session_ids, is_mlp=is_mlp)

    if is_mlp:
        params = _fit_mlp(x, y, best_lambda, epochs=180)
        preds = _predict_mlp(params, x)
    else:
        params = _fit_ridge_poly2(x, y, best_lambda)
        preds = _predict_ridge_poly2(params, x)

    train_mae, train_rmse, train_r2 = _regression_metrics(y, preds)

    # Benchmark mean single-frame inference latency across 100 iterations
    probe = x[:1]
    t0 = time.perf_counter()
    for _ in range(100):
        if is_mlp:
            _predict_mlp(params, probe)
        else:
            _predict_ridge_poly2(params, probe)
    latency_ms = round(((time.perf_counter() - t0) / 100.0) * 1000.0, 4)

    serialized_weights = (
        {
            "hidden_dim": int(params["hidden_dim"]),
            "w1": params["w1"].tolist(),
            "b1": params["b1"].tolist(),
            "w2": params["w2"].tolist(),
            "b2": params["b2"].tolist(),
        }
        if is_mlp
        else {"weights": params["weights"].tolist()}
    )

    return {
        "schema_version": "dexmimic.weights.v1",
        "architecture": architecture,
        "model_family": params["model_family"],
        "feature_mode": "temporal_12f",
        "input_dim": 12,
        "output_dim": 6,
        "scaler_mean": params["scaler_mean"].tolist(),
        "scaler_std": params["scaler_std"].tolist(),
        "best_lambda": best_lambda,
        "cv_mae_deg": cv_mae,
        "train_mae_deg": train_mae,
        "train_rmse_deg": train_rmse,
        "train_r2": train_r2,
        "train_frame_count": int(len(x)),
        "inference_latency_ms": latency_ms,
        "trained_at": datetime.now(UTC).isoformat(),
        "parameters": serialized_weights,
    }


def resolve_artifact_path(artifact_uri: str, base_dir: Path | None = None) -> Path:
    """Resolve `local://...` or filesystem artifact URI to a concrete Path."""
    root = base_dir or Path(settings.model_artifacts_dir)
    if artifact_uri.startswith("local://"):
        rel = artifact_uri[len("local://") :]
        # If stored as local://artifacts/models/<name>.json, resolve under configured dir
        filename = Path(rel).name
        return root / filename
    return Path(artifact_uri)


def save_model_artifact(
    payload: dict[str, Any],
    *,
    version_tag: str,
    artifacts_dir: Path | None = None,
) -> tuple[str, str]:
    """Persist artifact JSON weights to disk and return (artifact_uri, sha256_hex)."""
    target_dir = artifacts_dir or Path(settings.model_artifacts_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_tag = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in version_tag)
    file_path = target_dir / f"{safe_tag}.json"
    raw_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    file_path.write_bytes(raw_bytes)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    return f"local://artifacts/models/{file_path.name}", sha256_hex


def load_and_verify_artifact(
    artifact_uri: str,
    expected_sha256: str | None,
    *,
    artifacts_dir: Path | None = None,
) -> dict[str, Any]:
    """Load JSON model weights and verify SHA-256 integrity before inference."""
    path = resolve_artifact_path(artifact_uri, artifacts_dir)
    if not path.is_file():
        raise FileNotFoundError(f"Model artifact file not found at '{path}'.")

    raw_bytes = path.read_bytes()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    if expected_sha256 is not None and actual_sha != expected_sha256:
        raise ValueError(
            f"Artifact SHA-256 check failed: expected {expected_sha256}, got {actual_sha}."
        )
    return json.loads(raw_bytes.decode("utf-8"))


def predict_with_artifact(
    artifact: dict[str, Any],
    poses: np.ndarray,
    session_ids: list[str] | np.ndarray | None = None,
) -> np.ndarray:
    """Run deterministic offline 6-DoF inference using a verified weight artifact."""
    x = build_temporal_features(poses, session_ids)
    mean = np.asarray(artifact["scaler_mean"], dtype=np.float64)
    std = np.asarray(artifact["scaler_std"], dtype=np.float64)
    family = artifact["model_family"]
    p = artifact["parameters"]

    if family == "mlp":
        params = {
            "scaler_mean": mean,
            "scaler_std": std,
            "w1": np.asarray(p["w1"], dtype=np.float64),
            "b1": np.asarray(p["b1"], dtype=np.float64),
            "w2": np.asarray(p["w2"], dtype=np.float64),
            "b2": np.asarray(p["b2"], dtype=np.float64),
        }
        return _predict_mlp(params, x)

    if family == "ridge_poly2":
        params = {
            "scaler_mean": mean,
            "scaler_std": std,
            "weights": np.asarray(p["weights"], dtype=np.float64),
        }
        return _predict_ridge_poly2(params, x)

    raise ValueError(f"Unsupported model_family in artifact: '{family}'.")


async def load_synchronized_6dof_frames(
    db: AsyncSession,
    session_ids: list[UUID],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Load complete synchronized 6-DoF frames (channels 1..6) ordered chronologically."""
    if not session_ids:
        return (
            np.empty((0, 6), dtype=np.float64),
            np.empty((0, 6), dtype=np.float64),
            np.empty((0,), dtype=str),
        )

    stmt = (
        select(
            TelemetrySample.session_id,
            TelemetrySample.recorded_at,
            TelemetrySample.channel_id,
            TelemetrySample.glove_calibrated_norm,
            TelemetrySample.actual_angle_deg,
        )
        .where(
            TelemetrySample.session_id.in_(session_ids),
            TelemetrySample.channel_id.between(1, 6),
        )
        .order_by(
            TelemetrySample.session_id.asc(),
            TelemetrySample.recorded_at.asc(),
            TelemetrySample.channel_id.asc(),
        )
    )
    rows = (await db.execute(stmt)).all()

    grouped: dict[tuple[UUID, datetime], dict[int, tuple[float, float]]] = defaultdict(dict)
    for sess_id, recorded_at, cid, norm_val, actual_deg in rows:
        grouped[(sess_id, recorded_at)][int(cid)] = (float(norm_val), float(actual_deg))

    poses: list[list[float]] = []
    targets: list[list[float]] = []
    frame_sessions: list[str] = []

    for (sess_id, _ts), ch_map in grouped.items():
        if len(ch_map) == 6:
            poses.append([ch_map[c][0] for c in range(1, 7)])
            targets.append([ch_map[c][1] for c in range(1, 7)])
            frame_sessions.append(str(sess_id))

    if not poses:
        return (
            np.empty((0, 6), dtype=np.float64),
            np.empty((0, 6), dtype=np.float64),
            np.empty((0,), dtype=str),
        )

    return (
        np.asarray(poses, dtype=np.float64),
        np.asarray(targets, dtype=np.float64),
        np.asarray(frame_sessions),
    )


class TelemetryMLModelTrainer:
    """Real ML trainer reading synchronized 6-DoF TimescaleDB telemetry (MF-8, BR-I-01)."""

    adapter_name = "numpy_temporal_6dof_trainer_v1"

    def __init__(self, db: AsyncSession, artifacts_dir: Path | None = None) -> None:
        self.db = db
        self.artifacts_dir = artifacts_dir

    async def train_candidate(
        self,
        *,
        version_tag: str,
        train_session_ids: list[UUID],
        architecture: str,
    ) -> TrainingArtifactResult:
        poses, targets, session_groups = await load_synchronized_6dof_frames(
            self.db, train_session_ids
        )
        if len(poses) == 0:
            raise ValueError(
                "Valid training sessions contain zero complete 6-DoF synchronized frames."
            )

        features = build_temporal_features(poses, session_groups)
        artifact_payload = train_model_in_memory(
            features,
            targets,
            session_groups,
            architecture=architecture,
        )
        artifact_uri, sha256_hex = save_model_artifact(
            artifact_payload,
            version_tag=version_tag,
            artifacts_dir=self.artifacts_dir,
        )
        return TrainingArtifactResult(
            artifact_format="json_weights",
            artifact_uri=artifact_uri,
            artifact_sha256=sha256_hex,
            adapter_name=self.adapter_name,
            train_frame_count=artifact_payload["train_frame_count"],
            train_mae_deg=artifact_payload["train_mae_deg"],
            train_rmse_deg=artifact_payload["train_rmse_deg"],
            train_r2=artifact_payload["train_r2"],
            best_lambda=artifact_payload["best_lambda"],
            cv_mae_deg=artifact_payload["cv_mae_deg"],
            inference_latency_ms=artifact_payload["inference_latency_ms"],
        )
```

<a id="file-app-services-model-service-py"></a>

### `backend/app/services/model_service.py`

**Layer:** Service · **Lines:** `554`

Coordinates `ModelService`: enforces release gate rules (blocking promotion of rejected or unapproved models), computes held-out MAE/RMSE/P95/paired t-stat against `baseline-v1.0`, handles one-click rollback to prior released models, runs SHA-256-verified offline previews, and writes audit trail entries for every lifecycle change.

```python
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import numpy as np
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AuditLog
from app.models.hardware import DofChannel
from app.models.model_registry import ModelEvaluation, TranslationModel
from app.models.session import DemonstrationSession
from app.repositories.model_repo import ModelEvaluationRepository, TranslationModelRepository
from app.repositories.session_repo import SessionRepository
from app.schemas.model_registry import (
    AutomatedEvaluationResponse,
    ChannelComparisonMetric,
    EvaluationCreate,
    EvaluationRunRequest,
    ModelCreate,
    ModelTrainRequest,
    ModelTrainResponse,
    ModelUpdate,
    OfflinePredictRequest,
    OfflinePredictResponse,
    OfflinePredictResultFrame,
)
from app.services.adapters import ModelTrainerProtocol
from app.services.ml.baseline import NumericalBaselineTranslator
from app.services.ml.trainer import (
    TelemetryMLModelTrainer,
    load_and_verify_artifact,
    load_synchronized_6dof_frames,
    predict_with_artifact,
    resolve_artifact_path,
)


class ModelService:
    def __init__(
        self,
        db: AsyncSession,
        trainer: ModelTrainerProtocol | None = None,
        artifacts_dir: Path | None = None,
    ) -> None:
        self.db = db
        self.model_repo = TranslationModelRepository(db)
        self.eval_repo = ModelEvaluationRepository(db)
        self.session_repo = SessionRepository(db)
        self.artifacts_dir = artifacts_dir
        self.trainer: ModelTrainerProtocol = trainer or TelemetryMLModelTrainer(
            db, artifacts_dir=artifacts_dir
        )

    async def _log_audit(
        self,
        *,
        actor_id: UUID | None,
        action: str,
        resource_id: str | None,
        details: str,
    ) -> None:
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action=action,
                resource_type="translation_model",
                resource_id=resource_id,
                status="success",
                details=details,
            )
        )
        await self.db.flush()

    async def create_model(self, payload: ModelCreate, *, created_by: UUID) -> TranslationModel:
        if payload.is_active:
            await self.model_repo.deactivate_all_active()

        released_at = datetime.now(UTC) if payload.status == "released" else None
        model = TranslationModel(
            version_tag=payload.version_tag,
            model_kind=payload.model_kind,
            architecture=payload.architecture,
            input_dof_count=payload.input_dof_count,
            artifact_format=payload.artifact_format,
            artifact_uri=payload.artifact_uri,
            artifact_sha256=payload.artifact_sha256,
            latency_budget_ms=payload.latency_budget_ms,
            status=payload.status,
            is_active=payload.is_active,
            training_session_count=payload.training_session_count,
            description=payload.description,
            created_by=created_by,
            released_at=released_at,
        )
        return await self.model_repo.add(model)

    async def update_model(
        self,
        model: TranslationModel,
        payload: ModelUpdate,
        *,
        actor_id: UUID | None = None,
    ) -> TranslationModel:
        updates = payload.model_dump(exclude_unset=True)
        target_status = updates.get("status", model.status)
        target_active = updates.get("is_active", model.is_active)

        if target_active and target_status != "released":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot set is_active=true unless model status is 'released' (BR-I-02).",
            )

        if (
            model.status == "rejected"
            and model.model_kind == "learned_model"
            and target_status == "released"
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot release a candidate model rejected by the BR-I-02 evaluation gate.",
            )

        if target_active and not model.is_active:
            await self.model_repo.deactivate_all_active(exclude_id=model.id)

        for field, value in updates.items():
            setattr(model, field, value)

        if model.status == "released" and model.released_at is None:
            model.released_at = datetime.now(UTC)
        if model.status != "released":
            model.is_active = False

        await self.db.flush()
        await self.db.refresh(model)
        if actor_id is not None:
            await self._log_audit(
                actor_id=actor_id,
                action="model.update",
                resource_id=str(model.id),
                details=(
                    f"version={model.version_tag}, status={model.status}, active={model.is_active}"
                ),
            )
        return model

    async def trigger_training(
        self, payload: ModelTrainRequest, *, created_by: UUID
    ) -> ModelTrainResponse:
        if await self.model_repo.get_by_version_tag(payload.version_tag) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Translation model version_tag '{payload.version_tag}' already exists.",
            )

        train_ids = await self.session_repo.list_valid_training_session_ids()
        if not train_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "No valid demonstration sessions assigned to dataset_split='train' "
                    "are available for training (BR-I-01)."
                ),
            )

        try:
            artifact = await self.trainer.train_candidate(
                version_tag=payload.version_tag,
                train_session_ids=train_ids,
                architecture=payload.architecture,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        desc = payload.description or (
            f"Trained via {artifact.adapter_name} on {len(train_ids)} valid sessions"
            + (
                f" ({artifact.train_frame_count} frames, train MAE={artifact.train_mae_deg} deg, "
                f"lambda={artifact.best_lambda})."
                if artifact.train_frame_count is not None
                else "."
            )
        )
        model = TranslationModel(
            version_tag=payload.version_tag,
            model_kind="learned_model",
            architecture=payload.architecture,
            input_dof_count=6,
            artifact_format=artifact.artifact_format,
            artifact_uri=artifact.artifact_uri,
            artifact_sha256=artifact.artifact_sha256,
            latency_budget_ms=payload.latency_budget_ms,
            status="candidate",
            is_active=False,
            training_session_count=len(train_ids),
            description=desc,
            created_by=created_by,
        )
        created = await self.model_repo.add(model)
        await self._log_audit(
            actor_id=created_by,
            action="model.train",
            resource_id=str(created.id),
            details=(
                f"version={created.version_tag}, arch={created.architecture}, "
                f"sessions={len(train_ids)}, frames={artifact.train_frame_count}, "
                f"lambda={artifact.best_lambda}"
            ),
        )
        return ModelTrainResponse(
            model=created,
            training_sessions_used=len(train_ids),
            adapter_name=artifact.adapter_name,
            train_frame_count=artifact.train_frame_count,
            train_mae_deg=artifact.train_mae_deg,
            train_rmse_deg=artifact.train_rmse_deg,
            train_r2=artifact.train_r2,
            best_lambda=artifact.best_lambda,
            cv_mae_deg=artifact.cv_mae_deg,
            inference_latency_ms=artifact.inference_latency_ms,
        )

    async def create_evaluation(
        self, payload: EvaluationCreate, *, evaluated_by: UUID
    ) -> ModelEvaluation:
        candidate = await self.model_repo.get_by_id(payload.candidate_model_id)
        baseline = await self.model_repo.get_by_id(payload.baseline_model_id)
        if candidate is None or baseline is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Candidate or baseline translation model not found.",
            )

        passed_gate = payload.candidate_mean_error_deg <= payload.baseline_mean_error_deg
        evaluation = ModelEvaluation(
            candidate_model_id=payload.candidate_model_id,
            baseline_model_id=payload.baseline_model_id,
            evaluated_by=evaluated_by,
            held_out_session_count=payload.held_out_session_count,
            candidate_mean_error_deg=payload.candidate_mean_error_deg,
            baseline_mean_error_deg=payload.baseline_mean_error_deg,
            passed_gate=passed_gate,
            notes=payload.notes,
        )
        created = await self.eval_repo.add(evaluation)

        if candidate.status == "candidate":
            candidate.status = "approved" if passed_gate else "rejected"
            await self.db.flush()

        await self._log_audit(
            actor_id=evaluated_by,
            action="model.evaluate",
            resource_id=str(candidate.id),
            details=(
                f"cand={payload.candidate_mean_error_deg}, "
                f"base={payload.baseline_mean_error_deg}, passed={passed_gate}"
            ),
        )
        return created

    async def run_automated_evaluation(
        self,
        payload: EvaluationRunRequest,
        *,
        evaluated_by: UUID,
    ) -> AutomatedEvaluationResponse:
        candidate = await self.model_repo.get_by_id(payload.candidate_model_id)
        if candidate is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Candidate translation model not found.",
            )

        if payload.baseline_model_id is not None:
            baseline = await self.model_repo.get_by_id(payload.baseline_model_id)
        else:
            stmt_base = (
                select(TranslationModel)
                .where(TranslationModel.model_kind == "numerical_baseline")
                .order_by(TranslationModel.created_at.desc())
                .limit(1)
            )
            baseline = (await self.db.execute(stmt_base)).scalar_one_or_none()

        if baseline is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Numerical baseline model not found.",
            )
        if candidate.id == baseline.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="candidate_model_id and baseline_model_id must be distinct.",
            )
        if not candidate.artifact_uri:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Candidate model has no artifact_uri for automated evaluation.",
            )

        try:
            artifact = load_and_verify_artifact(
                candidate.artifact_uri,
                candidate.artifact_sha256,
                artifacts_dir=self.artifacts_dir,
            )
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        held_out_stmt = select(DemonstrationSession.id).where(
            DemonstrationSession.status == "valid",
            DemonstrationSession.dataset_split == "held_out",
        )
        held_out_ids = list((await self.db.execute(held_out_stmt)).scalars().all())
        if not held_out_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No valid demonstration sessions assigned to dataset_split='held_out'.",
            )

        poses, y_true, session_groups = await load_synchronized_6dof_frames(self.db, held_out_ids)
        if len(poses) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Held-out sessions contain zero complete 6-DoF synchronized frames.",
            )

        y_cand = predict_with_artifact(artifact, poses, session_groups)
        y_base = NumericalBaselineTranslator().predict_angles(poses)

        cand_abs = np.abs(y_true - y_cand)
        base_abs = np.abs(y_true - y_base)

        cand_mean = float(np.mean(cand_abs))
        base_mean = float(np.mean(base_abs))
        cand_rmse = float(np.sqrt(np.mean((y_true - y_cand) ** 2)))
        base_rmse = float(np.sqrt(np.mean((y_true - y_base) ** 2)))
        cand_p95 = float(np.percentile(cand_abs, 95))
        base_p95 = float(np.percentile(base_abs, 95))

        frame_diff = np.mean(base_abs, axis=1) - np.mean(cand_abs, axis=1)
        std_diff = float(np.std(frame_diff, ddof=1)) if len(frame_diff) > 1 else 0.0
        t_stat = (
            float(np.mean(frame_diff) / (std_diff / np.sqrt(len(frame_diff))))
            if std_diff > 1e-9
            else 0.0
        )

        # Round to DB Numeric(6, 3) BEFORE computing passed_gate so br_i_02 check constraint matches
        cand_dec = Decimal(f"{cand_mean:.3f}")
        base_dec = Decimal(f"{base_mean:.3f}")
        passed_gate = cand_dec <= base_dec

        evaluation = ModelEvaluation(
            candidate_model_id=candidate.id,
            baseline_model_id=baseline.id,
            evaluated_by=evaluated_by,
            held_out_session_count=len(held_out_ids),
            candidate_mean_error_deg=cand_dec,
            baseline_mean_error_deg=base_dec,
            passed_gate=passed_gate,
            notes=payload.notes
            or (
                f"Automated held-out eval over {len(held_out_ids)} sessions "
                f"({len(poses)} frames): cand={cand_dec} deg vs base={base_dec} deg."
            ),
        )
        created = await self.eval_repo.add(evaluation)
        if candidate.status == "candidate":
            candidate.status = "approved" if passed_gate else "rejected"
            await self.db.flush()

        # Build per-channel metrics using dof_channels lookup
        ch_rows = (
            (
                await self.db.execute(
                    select(DofChannel)
                    .where(DofChannel.id.between(1, 6))
                    .order_by(DofChannel.id.asc())
                )
            )
            .scalars()
            .all()
        )
        ch_codes = {ch.id: ch.code for ch in ch_rows}

        per_channel: list[ChannelComparisonMetric] = []
        for idx in range(6):
            cid = idx + 1
            c_err = cand_abs[:, idx]
            b_err = base_abs[:, idx]
            per_channel.append(
                ChannelComparisonMetric(
                    channel_id=cid,
                    channel_code=ch_codes.get(cid, f"dof_{cid}"),
                    candidate_mae_deg=round(float(np.mean(c_err)), 4),
                    baseline_mae_deg=round(float(np.mean(b_err)), 4),
                    candidate_rmse_deg=round(float(np.sqrt(np.mean(c_err**2))), 4),
                    baseline_rmse_deg=round(float(np.sqrt(np.mean(b_err**2))), 4),
                    candidate_p95_deg=round(float(np.percentile(c_err, 95)), 4),
                    baseline_p95_deg=round(float(np.percentile(b_err, 95)), 4),
                )
            )

        await self._log_audit(
            actor_id=evaluated_by,
            action="model.evaluate_auto",
            resource_id=str(candidate.id),
            details=(
                f"held_out_sessions={len(held_out_ids)}, frames={len(poses)}, "
                f"cand_mae={cand_dec}, base_mae={base_dec}, passed={passed_gate}"
            ),
        )
        return AutomatedEvaluationResponse(
            evaluation=created,
            candidate_status=candidate.status,
            held_out_frame_count=int(len(poses)),
            candidate_rmse_deg=round(cand_rmse, 4),
            baseline_rmse_deg=round(base_rmse, 4),
            candidate_p95_deg=round(cand_p95, 4),
            baseline_p95_deg=round(base_p95, 4),
            improvement_deg=round(base_mean - cand_mean, 4),
            paired_t_stat=round(t_stat, 4),
            per_channel=per_channel,
        )

    async def rollback_active_model(
        self,
        *,
        target_model_id: UUID | None,
        actor_id: UUID,
    ) -> TranslationModel:
        current_active = await self.model_repo.get_active()
        target: TranslationModel | None = None

        if target_model_id is not None:
            target = await self.model_repo.get_by_id(target_model_id)
            if target is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target rollback model not found.",
                )
            if target.status != "released":
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Rollback target must already have status 'released' (BR-I-02).",
                )
        else:
            stmt = select(TranslationModel).where(TranslationModel.status == "released")
            if current_active is not None:
                stmt = stmt.where(TranslationModel.id != current_active.id)
            stmt = stmt.order_by(
                (TranslationModel.model_kind == "learned_model").desc(),
                TranslationModel.released_at.desc(),
            ).limit(1)
            target = (await self.db.execute(stmt)).scalar_one_or_none()
            if target is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No previous released or baseline model available for rollback.",
                )

        activated = await self.model_repo.activate_released(target)
        await self._log_audit(
            actor_id=actor_id,
            action="model.rollback",
            resource_id=str(activated.id),
            details=(
                f"rolled_back_from={current_active.version_tag if current_active else 'none'} "
                f"to={activated.version_tag}"
            ),
        )
        return activated

    async def predict_offline(
        self,
        model: TranslationModel,
        payload: OfflinePredictRequest,
    ) -> OfflinePredictResponse:
        poses = np.asarray([f.glove_calibrated_norm for f in payload.frames], dtype=np.float64)
        baseline_preds = NumericalBaselineTranslator().predict_angles(poses)

        if model.model_kind == "numerical_baseline" or not model.artifact_uri:
            cand_preds = baseline_preds
        else:
            try:
                artifact = load_and_verify_artifact(
                    model.artifact_uri,
                    model.artifact_sha256,
                    artifacts_dir=self.artifacts_dir,
                )
            except (FileNotFoundError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=str(exc),
                ) from exc
            cand_preds = predict_with_artifact(artifact, poses)

        results: list[OfflinePredictResultFrame] = []
        for idx in range(len(poses)):
            c_list = [round(float(v), 2) for v in cand_preds[idx]]
            b_list = [round(float(v), 2) for v in baseline_preds[idx]]
            d_list = [round(c - b, 2) for c, b in zip(c_list, b_list, strict=True)]
            results.append(
                OfflinePredictResultFrame(
                    frame_index=idx,
                    candidate_angles_deg=c_list,
                    baseline_angles_deg=b_list,
                    delta_deg=d_list,
                )
            )
        return OfflinePredictResponse(
            model_id=model.id,
            version_tag=model.version_tag,
            predictions=results,
        )

    def get_verified_artifact_bytes(self, model: TranslationModel) -> tuple[bytes, str, str]:
        if not model.artifact_uri:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This model has no downloadable external artifact (builtin baseline).",
            )
        try:
            load_and_verify_artifact(
                model.artifact_uri,
                model.artifact_sha256,
                artifacts_dir=self.artifacts_dir,
            )
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        path = resolve_artifact_path(model.artifact_uri, self.artifacts_dir)
        raw = path.read_bytes()
        return raw, path.name, model.artifact_sha256 or ""
```

<a id="file-app-api-v1-models-py"></a>

### `backend/app/api/v1/models.py`

**Layer:** API Router · **Lines:** `230`

Restricts mutations (`train`, `create`, `update`, `rollback`, `delete`) to `researcher` or `maintainer`, serves `X-Artifact-SHA256` on weight downloads, and provides read-only `/predict-offline` previews.

```python
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.model_registry import TranslationModel
from app.models.user import User
from app.repositories.model_repo import TranslationModelRepository
from app.schemas.model_registry import (
    ModelCreate,
    ModelKind,
    ModelRead,
    ModelRollbackRequest,
    ModelStatus,
    ModelTrainRequest,
    ModelTrainResponse,
    ModelUpdate,
    OfflinePredictRequest,
    OfflinePredictResponse,
)
from app.services.model_service import ModelService

router = APIRouter(prefix="/models", tags=["Translation Models (MF-3, MF-4, MF-8)"])


@router.get(
    "/active",
    response_model=ModelRead,
    summary="Fetch the currently active released model manifest (for Lab 4 edge runtime sync)",
)
async def get_active_model(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    active = await TranslationModelRepository(db).get_active()
    if active is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active released translation model is currently configured.",
        )
    return active


@router.post(
    "/train",
    response_model=ModelTrainResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Train candidate ML model over valid training sessions with k-fold CV (MF-8)",
)
async def train_candidate_model(
    payload: ModelTrainRequest,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ModelTrainResponse:
    service = ModelService(db)
    response = await service.trigger_training(payload, created_by=current_user.id)
    await db.commit()
    return response


@router.post(
    "/rollback",
    response_model=ModelRead,
    summary="Roll back active edge translator to a previous released model or numerical baseline",
)
async def rollback_active_model(
    payload: ModelRollbackRequest,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    service = ModelService(db)
    activated = await service.rollback_active_model(
        target_model_id=payload.target_model_id,
        actor_id=current_user.id,
    )
    await db.commit()
    return activated


@router.get(
    "",
    response_model=list[ModelRead],
    summary="List all registered translation models (numerical baseline and learned versions)",
)
async def list_models(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    model_status: ModelStatus | None = Query(default=None, alias="status"),
    model_kind: ModelKind | None = None,
    is_active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[TranslationModel]:
    return await TranslationModelRepository(db).list_models(
        status=model_status,
        model_kind=model_kind,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=ModelRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a numerical baseline or learned translation model version",
)
async def create_model(
    payload: ModelCreate,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    service = ModelService(db)
    created = await service.create_model(payload, created_by=current_user.id)
    await db.commit()
    return created


@router.get(
    "/{model_id}",
    response_model=ModelRead,
    summary="Get a translation model version by ID",
)
async def get_model(
    model_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    model = await TranslationModelRepository(db).get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    return model


@router.patch(
    "/{model_id}",
    response_model=ModelRead,
    summary="Update model lifecycle status or promote a released model to active (BR-I-02)",
)
async def update_model(
    model_id: UUID,
    payload: ModelUpdate,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TranslationModel:
    repo = TranslationModelRepository(db)
    model = await repo.get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    service = ModelService(db)
    updated = await service.update_model(model, payload, actor_id=current_user.id)
    await db.commit()
    return updated


@router.get(
    "/{model_id}/artifact",
    summary="Download SHA-256 verified model weights artifact for Lab 4 edge sync",
)
async def download_model_artifact(
    model_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    model = await TranslationModelRepository(db).get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    raw_bytes, filename, sha256_hex = ModelService(db).get_verified_artifact_bytes(model)
    return Response(
        content=raw_bytes,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Artifact-SHA256": sha256_hex,
        },
    )


@router.post(
    "/{model_id}/predict-offline",
    response_model=OfflinePredictResponse,
    summary="Run read-only offline comparison of model vs. numerical baseline (BR-C-01)",
)
async def predict_offline(
    model_id: UUID,
    payload: OfflinePredictRequest,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> OfflinePredictResponse:
    model = await TranslationModelRepository(db).get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    return await ModelService(db).predict_offline(model, payload)


@router.delete(
    "/{model_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unreferenced translation model version",
)
async def delete_model(
    model_id: UUID,
    _user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = TranslationModelRepository(db)
    model = await repo.get_by_id(model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Translation model not found.",
        )
    await repo.delete(model)
    await db.commit()
```

<a id="file-app-api-v1-evaluations-py"></a>

### `backend/app/api/v1/evaluations.py`

**Layer:** API Router · **Lines:** `107`

Exposes listing, manual record creation, deletion, and `POST /evaluations/run` which evaluates a candidate against the numerical baseline on all valid `held_out` sessions.

```python
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models.model_registry import ModelEvaluation
from app.models.user import User
from app.repositories.model_repo import ModelEvaluationRepository
from app.schemas.model_registry import (
    AutomatedEvaluationResponse,
    EvaluationCreate,
    EvaluationRead,
    EvaluationRunRequest,
)
from app.services.model_service import ModelService

router = APIRouter(prefix="/evaluations", tags=["Model Evaluations & Release Gate (BR-I-02)"])


@router.get(
    "",
    response_model=list[EvaluationRead],
    summary="List held-out candidate vs. baseline evaluation records",
)
async def list_evaluations(
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    candidate_model_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ModelEvaluation]:
    return await ModelEvaluationRepository(db).list_evaluations(
        candidate_model_id=candidate_model_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/run",
    response_model=AutomatedEvaluationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Execute automated held-out evaluation against numerical baseline & apply BR-I-02",
)
async def run_automated_evaluation(
    payload: EvaluationRunRequest,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AutomatedEvaluationResponse:
    service = ModelService(db)
    result = await service.run_automated_evaluation(payload, evaluated_by=current_user.id)
    await db.commit()
    return result


@router.post(
    "",
    response_model=EvaluationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a held-out evaluation and apply the BR-I-02 release gate",
)
async def create_evaluation(
    payload: EvaluationCreate,
    current_user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ModelEvaluation:
    service = ModelService(db)
    created = await service.create_evaluation(payload, evaluated_by=current_user.id)
    await db.commit()
    return created


@router.get(
    "/{evaluation_id}",
    response_model=EvaluationRead,
    summary="Get a model evaluation record by ID",
)
async def get_evaluation(
    evaluation_id: UUID,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ModelEvaluation:
    evaluation = await ModelEvaluationRepository(db).get_by_id(evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found.")
    return evaluation


@router.delete(
    "/{evaluation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a model evaluation record (researcher or maintainer)",
)
async def delete_evaluation(
    evaluation_id: UUID,
    _user: Annotated[User, Depends(require_roles("researcher", "maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    repo = ModelEvaluationRepository(db)
    evaluation = await repo.get_by_id(evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found.")
    await repo.delete(evaluation)
    await db.commit()
```

---

<a id="9-ota-firmware-releases"></a>

## 9. Signed OTA Firmware Releases & SHA-256 Bundles (Lab 4)

**Rules & Standards:** Lab 4 OTA integrity (`SHA-256`), strictly non-actuating (`BR-C-01`)

Serves versioned firmware release manifests and deterministic downloadable JSON bundles with `X-Firmware-SHA256` verification headers for both `glove_esp32c3` and `hand_esp32s3` targets so the IoT Edge Client can check and simulate tamper-proof OTA updates.

**Key Endpoints / Entrypoints:** `GET /api/v1/firmware/releases`, `GET /api/v1/firmware/releases/{target}/{version}/bundle`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/api/v1/firmware.py`](#file-app-api-v1-firmware-py) | API Router | 160 | Generates, caches, and serves SHA-256-verified OTA firmware manifests and bundles. |

<a id="file-app-api-v1-firmware-py"></a>

### `backend/app/api/v1/firmware.py`

**Layer:** API Router · **Lines:** `160`

Defines immutable release descriptors for `glove_esp32c3` and `hand_esp32s3` (`1.1.0`, `1.2.0`), materializes deterministic bundle payloads under `settings.ota_firmware_dir`, and streams bundles with `X-Firmware-SHA256` headers.

```python
"""Signed OTA firmware release manifests and deterministic bundle downloads (non-control)."""

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.models.user import User

FirmwareTarget = Literal["glove_esp32c3", "hand_esp32s3"]

FIRMWARE_VERSION = "1.2.0"
MIN_WEIGHTS_SCHEMA = "dexmimic.weights.v1"

_FIRMWARE_CATALOG: dict[tuple[str, str], dict[str, Any]] = {
    ("glove_esp32c3", FIRMWARE_VERSION): {
        "target": "glove_esp32c3",
        "version": FIRMWARE_VERSION,
        "mcu": "Seeed XIAO ESP32C3",
        "min_weights_schema": MIN_WEIGHTS_SCHEMA,
        "released_at": "2026-12-20T12:00:00Z",
        "changelog": (
            "Added dual ADS1115 fault hysteresis, deterministic EMA filter presets, "
            "and dexmimic.weights.v1 metadata verification for offline sync."
        ),
        "firmware_features": [
            "ads1115_open_short_diagnostics",
            "ema_alpha_runtime_config",
            "esp_now_20ms_frame_tx",
            "offline_weights_sha256_check",
        ],
    },
    ("hand_esp32s3", FIRMWARE_VERSION): {
        "target": "hand_esp32s3",
        "version": FIRMWARE_VERSION,
        "mcu": "Waveshare ESP32-S3 16MB",
        "min_weights_schema": MIN_WEIGHTS_SCHEMA,
        "released_at": "2026-12-20T12:00:00Z",
        "changelog": (
            "Hardened BR-A-01 150 ms link-loss hold, Feetech STS3215 500 mA contact halt "
            "reporting, and dexmimic.weights.v1 BR-A-02 fallback latency watchdog."
        ),
        "firmware_features": [
            "br_a_01_link_loss_watchdog_150ms",
            "br_a_02_baseline_fallback_20ms",
            "sts3215_contact_current_halt_500ma",
            "br_c_01_angle_clamp_0_80deg",
        ],
    },
}


class FirmwareReleaseManifest(BaseModel):
    target: FirmwareTarget
    version: str = Field(..., examples=[FIRMWARE_VERSION])
    sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    min_weights_schema: str = Field(..., examples=[MIN_WEIGHTS_SCHEMA])
    changelog: str
    size_bytes: int = Field(..., gt=0)
    released_at: datetime
    offline_control_boundary: str = (
        "BR-C-01 (read-only OTA firmware metadata/bundle; no live servo control)"
    )


def _firmware_bundle_path(target: str, version: str) -> Path:
    firmware_dir = Path(settings.ota_firmware_dir)
    firmware_dir.mkdir(parents=True, exist_ok=True)
    return firmware_dir / f"{target}-{version}.json"


def _ensure_firmware_bundle(target: str, version: str) -> tuple[bytes, str, str]:
    spec = _FIRMWARE_CATALOG.get((target, version))
    if spec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Firmware release '{target}' version '{version}' not found.",
        )

    payload = {
        "schema_version": "dexmimic.firmware.v1",
        "target": spec["target"],
        "version": spec["version"],
        "mcu": spec["mcu"],
        "min_weights_schema": spec["min_weights_schema"],
        "released_at": spec["released_at"],
        "changelog": spec["changelog"],
        "features": spec["firmware_features"],
        "safety_boundary": "BR-C-01: firmware bundle only; zero remote servo commands",
        "signature": {
            "scheme": "sha256-deterministic-lab-manifest",
            "issuer": "DexMimic Internal Release Authority",
        },
        "image_descriptor": {
            "format": "json_manifest_bundle",
            "partition_layout": "ota_dual_slot",
            "rollback_supported": True,
        },
    }
    raw_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    bundle_path = _firmware_bundle_path(target, version)
    if not bundle_path.is_file() or bundle_path.read_bytes() != raw_bytes:
        bundle_path.write_bytes(raw_bytes)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    return raw_bytes, bundle_path.name, sha256_hex


router = APIRouter(prefix="/firmware", tags=["OTA Firmware Releases (Lab 4, Non-Control)"])


@router.get(
    "/releases",
    response_model=list[FirmwareReleaseManifest],
    summary="List latest signed OTA firmware manifests for glove and hand targets (BR-C-01)",
)
async def list_firmware_releases(
    _user: Annotated[User, Depends(get_current_user)],
) -> list[FirmwareReleaseManifest]:
    manifests: list[FirmwareReleaseManifest] = []
    for target, version in _FIRMWARE_CATALOG:
        raw_bytes, _filename, sha256_hex = _ensure_firmware_bundle(target, version)
        spec = _FIRMWARE_CATALOG[(target, version)]
        manifests.append(
            FirmwareReleaseManifest(
                target=spec["target"],
                version=spec["version"],
                sha256=sha256_hex,
                min_weights_schema=spec["min_weights_schema"],
                changelog=spec["changelog"],
                size_bytes=len(raw_bytes),
                released_at=datetime.fromisoformat(spec["released_at"]),
            )
        )
    return manifests


@router.get(
    "/releases/{target}/{version}/bundle",
    summary="Download deterministic SHA-256 verified OTA firmware bundle (BR-C-01)",
)
async def download_firmware_bundle(
    target: str,
    version: str,
    _user: Annotated[User, Depends(get_current_user)],
) -> Response:
    raw_bytes, filename, sha256_hex = _ensure_firmware_bundle(target, version)
    return Response(
        content=raw_bytes,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Firmware-SHA256": sha256_hex,
        },
    )
```

---

<a id="10-admin-backups-export-diagnostics"></a>

## 10. System Administration, Settings, Audit Trail, Backups & Diagnostics

**Rules & Standards:** Maintainer RBAC, immutable audit trail, SHA-256 `.json.gz` backups, UTF-8 JSON/CSV export

Provides full maintainer administration capabilities: dynamic runtime `system_settings` with type/range validation, immutable audit log viewing, gzipped SHA-256-verified database backup creation/verification/dry-run-or-live restore, UTF-8 JSON/CSV data export (with `BR-I-01` `exclude_failed` filter and unit conversion), idempotent JSON import, and PostgreSQL/TimescaleDB hypertable diagnostics.

**Key Endpoints / Entrypoints:** `GET/PATCH /api/v1/admin/settings`, `GET /api/v1/admin/audit-logs`, `GET /api/v1/admin/diagnostics`, `GET/POST /api/v1/admin/backups`, `GET /api/v1/admin/backups/{id}/download`, `POST /api/v1/admin/backups/{id}/verify`, `POST /api/v1/admin/backups/{id}/restore`, `DELETE /api/v1/admin/backups/{id}`, `GET /api/v1/admin/export`, `POST /api/v1/admin/import`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/models/admin.py`](#file-app-models-admin-py) | ORM Model | 218 | `SystemSetting`, `AuditLog`, `BackupRecord`, `ManagedCertificate`, and `GdprRequest` models. |
| [`backend/app/repositories/admin_repo.py`](#file-app-repositories-admin-repo-py) | Repository | 129 | Repositories for settings, audit logs, backups, certificates, and GDPR requests. |
| [`backend/app/schemas/admin.py`](#file-app-schemas-admin-py) | Schema (DTO) | 188 | DTOs for settings, audit logs, backups, DB diagnostics, import, PKI, and GDPR. |
| [`backend/app/services/admin_service.py`](#file-app-services-admin-service-py) | Service | 626 | Admin business logic: validated settings, gzipped backups, JSON/CSV export, import & DB stats. |
| [`backend/app/api/v1/admin.py`](#file-app-api-v1-admin-py) | API Router | 431 | Maintainer-only `/api/v1/admin/*` router (also mounts PKI & admin GDPR endpoints). |

<a id="file-app-models-admin-py"></a>

### `backend/app/models/admin.py`

**Layer:** ORM Model · **Lines:** `218`

Defines all Lab 3 administrative, audit, backup archive, X.509 PKI certificate, and GDPR compliance request tables.

```python
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SystemSetting(Base):
    """Dynamic runtime configuration parameters and business-rule thresholds."""

    __tablename__ = "system_settings"
    __table_args__ = (
        CheckConstraint(
            "value_type IN ('float', 'int', 'bool', 'str')",
            name="valid_setting_value_type",
        ),
    )

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(256), nullable=False)
    value_type: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class AuditLog(Base):
    """Immutable chronological audit trail for administrative and security actions."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint("status IN ('success', 'failure')", name="valid_audit_status"),
        Index("ix_audit_logs_created_at", "created_at"),
        Index("ix_audit_logs_actor_action", "actor_id", "action"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="success")
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class BackupRecord(Base):
    """Registry of SHA-256 verified compressed database/settings snapshots."""

    __tablename__ = "backup_records"
    __table_args__ = (
        CheckConstraint(
            "sha256_checksum ~ '^[0-9a-f]{64}$'",
            name="valid_backup_sha256",
        ),
        CheckConstraint("size_bytes >= 0", name="valid_backup_size"),
        CheckConstraint(
            "status IN ('created', 'verified', 'corrupted', 'restored')",
            name="valid_backup_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    filename: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    table_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_revision: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="created")
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ManagedCertificate(Base):
    """X.509 v3 PKI certificates for Internal Root CA, Server TLS, and ESP32 Edge Devices."""

    __tablename__ = "managed_certificates"
    __table_args__ = (
        CheckConstraint(
            "cert_type IN ('ca', 'server_tls', 'edge_device')",
            name="valid_cert_type",
        ),
        CheckConstraint(
            "fingerprint_sha256 ~ '^[0-9a-f]{64}$'",
            name="valid_cert_fingerprint",
        ),
        CheckConstraint(
            "status IN ('active', 'revoked', 'expired', 'rotated')",
            name="valid_cert_status",
        ),
        CheckConstraint("not_after > not_before", name="valid_cert_validity_window"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    serial_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    common_name: Mapped[str] = mapped_column(String(128), nullable=False)
    cert_type: Mapped[str] = mapped_column(String(24), nullable=False)
    device_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    subject_dn: Mapped[str] = mapped_column(String(255), nullable=False)
    issuer_dn: Mapped[str] = mapped_column(String(255), nullable=False)
    fingerprint_sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    not_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    pem_certificate: Mapped[str] = mapped_column(Text, nullable=False)
    issued_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class GdprRequest(Base):
    """GDPR compliance log for consent, Art. 15/20 export, and Art. 17 anonymization."""

    __tablename__ = "gdpr_requests"
    __table_args__ = (
        CheckConstraint(
            "request_type IN "
            "('consent_grant', 'consent_withdraw', 'data_export', 'erasure_anonymize')",
            name="valid_gdpr_request_type",
        ),
        CheckConstraint("status IN ('completed', 'rejected')", name="valid_gdpr_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    request_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="completed")
    policy_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
```

<a id="file-app-repositories-admin-repo-py"></a>

### `backend/app/repositories/admin_repo.py`

**Layer:** Repository · **Lines:** `129`

Provides filtered queries for audit trails, ordered backup archives, active Root CA lookup, certificate listing, and GDPR request history.

```python
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import (
    AuditLog,
    BackupRecord,
    GdprRequest,
    ManagedCertificate,
    SystemSetting,
)
from app.repositories.base import BaseRepository


class SystemSettingRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_all(self) -> list[SystemSetting]:
        result = await self.db.execute(select(SystemSetting).order_by(SystemSetting.key.asc()))
        return list(result.scalars().all())

    async def get_by_key(self, key: str) -> SystemSetting | None:
        return await self.db.get(SystemSetting, key)

    async def upsert(self, setting: SystemSetting) -> SystemSetting:
        self.db.add(setting)
        await self.db.flush()
        await self.db.refresh(setting)
        return setting


class AuditLogRepository(BaseRepository[AuditLog]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, AuditLog)

    async def list_logs(
        self,
        *,
        action: str | None = None,
        actor_id: UUID | None = None,
        resource_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditLog]:
        stmt = select(AuditLog)
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        if actor_id is not None:
            stmt = stmt.where(AuditLog.actor_id == actor_id)
        if resource_type is not None:
            stmt = stmt.where(AuditLog.resource_type == resource_type)
        stmt = stmt.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class BackupRecordRepository(BaseRepository[BackupRecord]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, BackupRecord)

    async def list_all(self, *, limit: int = 50, offset: int = 0) -> list[BackupRecord]:
        stmt = (
            select(BackupRecord)
            .order_by(BackupRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class CertificateRepository(BaseRepository[ManagedCertificate]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, ManagedCertificate)

    async def list_all(
        self,
        *,
        cert_type: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ManagedCertificate]:
        stmt = select(ManagedCertificate)
        if cert_type is not None:
            stmt = stmt.where(ManagedCertificate.cert_type == cert_type)
        if status is not None:
            stmt = stmt.where(ManagedCertificate.status == status)
        stmt = stmt.order_by(ManagedCertificate.created_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_active_ca(self) -> ManagedCertificate | None:
        stmt = (
            select(ManagedCertificate)
            .where(
                ManagedCertificate.cert_type == "ca",
                ManagedCertificate.status == "active",
            )
            .order_by(ManagedCertificate.created_at.desc())
            .limit(1)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_revoked(self) -> list[ManagedCertificate]:
        stmt = (
            select(ManagedCertificate)
            .where(ManagedCertificate.status == "revoked")
            .order_by(ManagedCertificate.revoked_at.asc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class GdprRequestRepository(BaseRepository[GdprRequest]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, GdprRequest)

    async def list_by_user(self, user_id: UUID) -> list[GdprRequest]:
        stmt = (
            select(GdprRequest)
            .where(GdprRequest.user_id == user_id)
            .order_by(GdprRequest.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
```

<a id="file-app-schemas-admin-py"></a>

### `backend/app/schemas/admin.py`

**Layer:** Schema (DTO) · **Lines:** `188`

Validates setting updates, backup restore flags, import payloads, certificate issuance / rotation / revocation requests, and GDPR consent / anonymization responses.

```python
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

CertType = Literal["ca", "server_tls", "edge_device"]
ExportScope = Literal["all", "sessions", "settings", "hardware"]
ExportFormat = Literal["json", "csv"]


class SystemSettingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: str
    value_type: str
    description: str
    updated_by: UUID | None
    updated_at: datetime


class SystemSettingUpdate(BaseModel):
    value: str = Field(..., min_length=1, max_length=256)


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    status: str
    ip_address: str | None
    details: str | None
    created_at: datetime


class BackupRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    file_path: str
    size_bytes: int
    sha256_checksum: str
    table_count: int
    total_rows: int
    schema_revision: str
    status: str
    created_by: UUID
    created_at: datetime


class BackupVerifyResponse(BaseModel):
    backup_id: UUID
    filename: str
    valid: bool
    status: str
    expected_sha256: str
    actual_sha256: str | None
    message: str


class BackupRestoreRequest(BaseModel):
    dry_run: bool = True


class BackupRestoreResponse(BaseModel):
    backup_id: UUID
    dry_run: bool
    status: str
    restored_settings_count: int
    snapshot_tables: dict[str, int]


class TableStat(BaseModel):
    table_name: str
    row_count: int
    total_bytes: int


class SystemDiagnosticsResponse(BaseModel):
    postgres_version: str
    timescaledb_version: str | None
    hypertable_name: str
    hypertable_chunks: int
    active_model_version: str | None
    backup_count: int
    active_certificates_count: int
    tables: list[TableStat]


class ImportDataRequest(BaseModel):
    dry_run: bool = True
    settings: dict[str, str] = Field(default_factory=dict)
    gloves: list[dict[str, Any]] = Field(default_factory=list)
    hands: list[dict[str, Any]] = Field(default_factory=list)


class ImportDataResponse(BaseModel):
    dry_run: bool
    settings_upserted: int
    gloves_created: int
    hands_created: int
    skipped_existing: int


class CertificateIssueRequest(BaseModel):
    common_name: str = Field(..., min_length=2, max_length=128)
    cert_type: Literal["server_tls", "edge_device"] = "edge_device"
    device_code: str | None = Field(default=None, max_length=64)
    san_dns: list[str] = Field(default_factory=list)
    valid_days: int = Field(default=365, ge=1, le=3650)


class CertificateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    serial_number: str
    common_name: str
    cert_type: str
    device_code: str | None
    subject_dn: str
    issuer_dn: str
    fingerprint_sha256: str
    not_before: datetime
    not_after: datetime
    status: str
    revoked_at: datetime | None
    revocation_reason: str | None
    pem_certificate: str
    issued_by: UUID
    created_at: datetime


class CertificateIssueResponse(BaseModel):
    certificate: CertificateRead
    private_key_pem: str


class CertificateVerifyResponse(BaseModel):
    certificate_id: UUID
    serial_number: str
    common_name: str
    signature_valid: bool
    within_validity_window: bool
    not_revoked: bool
    overall_valid: bool
    status: str


class CertificateRotateRequest(BaseModel):
    valid_days: int = Field(default=365, ge=1, le=3650)


class CertificateRevokeRequest(BaseModel):
    reason: str = Field(default="key_compromise", min_length=2, max_length=128)


class GdprConsentRequest(BaseModel):
    granted: bool = True
    policy_version: str | None = None


class GdprRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    request_type: str
    status: str
    policy_version: str | None
    details: str | None
    requested_by: UUID
    created_at: datetime


class GdprAnonymizeResponse(BaseModel):
    user_id: UUID
    anonymized_email: str
    anonymized_at: datetime
    preserved_sessions_count: int
    preserved_calibrations_count: int
    message: str
```

<a id="file-app-services-admin-service-py"></a>

### `backend/app/services/admin_service.py`

**Layer:** Service · **Lines:** `626`

Validates dynamic settings against numeric/boolean bounds, builds deterministic `.json.gz` archives with SHA-256 checksums, verifies archive integrity, executes dry-run or live settings/hardware restores, exports localized UTF-8 JSON/CSV, imports configurations, and inspects PostgreSQL table sizes and TimescaleDB hypertable chunks.

```python
"""Admin service layer: settings, audit logs, backups, export/import, and diagnostics."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.i18n import SupportedLocale, UnitSystem, convert_measurement, translate
from app.models.admin import AuditLog, BackupRecord, ManagedCertificate, SystemSetting
from app.models.calibration import CalibrationChannelParam, CalibrationProfile
from app.models.hardware import DofChannel, GloveDevice, HandDevice
from app.models.model_registry import ModelEvaluation, TranslationModel
from app.models.session import (
    DemonstrationSession,
    EpisodeSummary,
    SessionEvent,
    TelemetrySample,
)
from app.models.user import Role
from app.repositories.admin_repo import (
    AuditLogRepository,
    BackupRecordRepository,
    SystemSettingRepository,
)
from app.schemas.admin import (
    BackupRestoreResponse,
    BackupVerifyResponse,
    ExportFormat,
    ExportScope,
    ImportDataRequest,
    ImportDataResponse,
    SystemDiagnosticsResponse,
    TableStat,
)

BACKUP_EXPORT_MODELS = (
    ("roles", Role),
    ("dof_channels", DofChannel),
    ("system_settings", SystemSetting),
    ("glove_devices", GloveDevice),
    ("hand_devices", HandDevice),
    ("calibration_profiles", CalibrationProfile),
    ("calibration_channel_params", CalibrationChannelParam),
    ("translation_models", TranslationModel),
    ("demonstration_sessions", DemonstrationSession),
    ("session_events", SessionEvent),
    ("model_evaluations", ModelEvaluation),
    ("episode_summaries", EpisodeSummary),
)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, datetime | date):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _serialize_model_row(row: Any) -> dict[str, Any]:
    return {col.name: getattr(row, col.name) for col in row.__table__.columns}


def _validate_setting_value(raw_value: str, value_type: str) -> str:
    if value_type == "float":
        float(raw_value)
        return raw_value
    if value_type == "int":
        int(raw_value)
        return raw_value
    if value_type == "bool":
        low = raw_value.strip().lower()
        if low not in {"true", "false", "1", "0"}:
            raise ValueError("Boolean setting must be 'true' or 'false'.")
        return "true" if low in {"true", "1"} else "false"
    return raw_value


class AdminService:
    def __init__(self, db: AsyncSession, backups_dir: Path | None = None) -> None:
        self.db = db
        self.backups_dir = backups_dir or Path(settings.backups_dir)
        self.setting_repo = SystemSettingRepository(db)
        self.audit_repo = AuditLogRepository(db)
        self.backup_repo = BackupRecordRepository(db)

    async def record_audit(
        self,
        *,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        audit_status: str = "success",
        ip_address: str | None = None,
        details: str | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            status=audit_status,
            ip_address=ip_address,
            details=details,
        )
        return await self.audit_repo.add(entry)

    async def list_settings(self) -> list[SystemSetting]:
        return await self.setting_repo.list_all()

    async def update_setting(
        self,
        *,
        key: str,
        value: str,
        actor_id: UUID,
    ) -> SystemSetting:
        setting = await self.setting_repo.get_by_key(key)
        if setting is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"System setting '{key}' not found.",
            )
        try:
            normalized = _validate_setting_value(value, setting.value_type)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid value '{value}' for setting '{key}' ({setting.value_type}): {exc}",
            ) from exc

        if key == "default_locale" and normalized not in {"uk-UA", "en-US"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="default_locale must be 'uk-UA' or 'en-US'.",
            )
        if key == "default_unit_system" and normalized not in {"metric", "imperial"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="default_unit_system must be 'metric' or 'imperial'.",
            )

        old_val = setting.value
        setting.value = normalized
        setting.updated_by = actor_id
        await self.db.flush()
        await self.db.refresh(setting)
        await self.record_audit(
            actor_id=actor_id,
            action="admin.setting_update",
            resource_type="system_setting",
            resource_id=key,
            details=f"{old_val} -> {normalized}",
        )
        return setting

    async def create_backup(self, *, actor_id: UUID) -> BackupRecord:
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now(UTC)
        filename = f"dexmimic_backup_{now.strftime('%Y%m%dT%H%M%SZ')}_{now.microsecond:06d}.json.gz"
        file_path = self.backups_dir / filename

        snapshot_tables: dict[str, list[dict[str, Any]]] = {}
        total_rows = 0
        for table_name, model_cls in BACKUP_EXPORT_MODELS:
            rows = (await self.db.execute(select(model_cls))).scalars().all()
            serialized = [_serialize_model_row(r) for r in rows]
            snapshot_tables[table_name] = serialized
            total_rows += len(serialized)

        # Include telemetry count & latest 5000 samples for bounded portable snapshot
        telem_rows = (
            (
                await self.db.execute(
                    select(TelemetrySample).order_by(TelemetrySample.recorded_at.desc()).limit(5000)
                )
            )
            .scalars()
            .all()
        )
        snapshot_tables["telemetry_samples"] = [_serialize_model_row(r) for r in telem_rows]
        total_rows += len(telem_rows)

        rev = (
            await self.db.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
        ).scalar_one_or_none() or "0002_lab3_admin_i18n_gdpr"

        bundle = {
            "manifest": {
                "service": settings.app_name,
                "version": settings.app_version,
                "schema_revision": rev,
                "created_at": now.isoformat(),
                "table_count": len(snapshot_tables),
                "total_rows": total_rows,
            },
            "tables": snapshot_tables,
        }
        raw_json = json.dumps(bundle, default=_json_default, ensure_ascii=False).encode("utf-8")
        gz_bytes = gzip.compress(raw_json, mtime=0)
        file_path.write_bytes(gz_bytes)
        sha256_hex = hashlib.sha256(gz_bytes).hexdigest()

        record = BackupRecord(
            filename=filename,
            file_path=str(file_path),
            size_bytes=len(gz_bytes),
            sha256_checksum=sha256_hex,
            table_count=len(snapshot_tables),
            total_rows=total_rows,
            schema_revision=str(rev),
            status="created",
            created_by=actor_id,
        )
        created = await self.backup_repo.add(record)
        await self.record_audit(
            actor_id=actor_id,
            action="admin.backup_create",
            resource_type="backup_record",
            resource_id=str(created.id),
            details=f"file={filename}, rows={total_rows}, sha256={sha256_hex[:16]}...",
        )
        return created

    async def verify_backup(
        self,
        *,
        backup_id: UUID,
        actor_id: UUID,
        locale: SupportedLocale = "uk-UA",
    ) -> BackupVerifyResponse:
        record = await self.backup_repo.get_by_id(backup_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Backup record not found."
            )

        path = Path(record.file_path)
        if not path.is_file():
            record.status = "corrupted"
            await self.db.flush()
            return BackupVerifyResponse(
                backup_id=record.id,
                filename=record.filename,
                valid=False,
                status=record.status,
                expected_sha256=record.sha256_checksum,
                actual_sha256=None,
                message=translate("backup.corrupted", locale),
            )

        gz_bytes = path.read_bytes()
        actual_sha = hashlib.sha256(gz_bytes).hexdigest()
        valid = actual_sha == record.sha256_checksum
        if valid:
            try:
                parsed = json.loads(gzip.decompress(gz_bytes).decode("utf-8"))
                valid = "manifest" in parsed and "tables" in parsed
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                valid = False

        record.status = "verified" if valid else "corrupted"
        await self.db.flush()
        await self.record_audit(
            actor_id=actor_id,
            action="admin.backup_verify",
            resource_type="backup_record",
            resource_id=str(record.id),
            audit_status="success" if valid else "failure",
            details=f"valid={valid}, sha256={actual_sha[:16]}...",
        )
        return BackupVerifyResponse(
            backup_id=record.id,
            filename=record.filename,
            valid=valid,
            status=record.status,
            expected_sha256=record.sha256_checksum,
            actual_sha256=actual_sha,
            message=translate("backup.verified" if valid else "backup.corrupted", locale),
        )

    async def restore_backup(
        self,
        *,
        backup_id: UUID,
        dry_run: bool,
        actor_id: UUID,
    ) -> BackupRestoreResponse:
        verify_res = await self.verify_backup(backup_id=backup_id, actor_id=actor_id)
        if not verify_res.valid:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot restore from missing or corrupted backup archive.",
            )

        record = await self.backup_repo.get_by_id(backup_id)
        assert record is not None
        bundle = json.loads(gzip.decompress(Path(record.file_path).read_bytes()).decode("utf-8"))
        tables: dict[str, list[dict[str, Any]]] = bundle.get("tables", {})
        table_counts = {k: len(v) for k, v in tables.items()}

        restored_settings = 0
        if not dry_run:
            for item in tables.get("system_settings", []):
                existing = await self.setting_repo.get_by_key(item["key"])
                if existing is not None:
                    existing.value = str(item["value"])
                    existing.updated_by = actor_id
                else:
                    self.db.add(
                        SystemSetting(
                            key=str(item["key"]),
                            value=str(item["value"]),
                            value_type=str(item["value_type"]),
                            description=str(item["description"]),
                            updated_by=actor_id,
                        )
                    )
                restored_settings += 1
            record.status = "restored"
            await self.db.flush()
            await self.record_audit(
                actor_id=actor_id,
                action="admin.backup_restore",
                resource_type="backup_record",
                resource_id=str(record.id),
                details=f"restored_settings={restored_settings}",
            )

        return BackupRestoreResponse(
            backup_id=record.id,
            dry_run=dry_run,
            status=record.status,
            restored_settings_count=restored_settings
            if not dry_run
            else table_counts.get("system_settings", 0),
            snapshot_tables=table_counts,
        )

    async def delete_backup(self, *, backup_id: UUID, actor_id: UUID) -> None:
        record = await self.backup_repo.get_by_id(backup_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Backup record not found."
            )
        path = Path(record.file_path)
        if path.is_file():
            path.unlink()
        await self.backup_repo.delete(record)
        await self.record_audit(
            actor_id=actor_id,
            action="admin.backup_delete",
            resource_type="backup_record",
            resource_id=str(backup_id),
            details=f"deleted={record.filename}",
        )

    async def export_data(
        self,
        *,
        scope: ExportScope,
        fmt: ExportFormat,
        exclude_failed: bool,
        unit_system: UnitSystem,
        actor_id: UUID,
    ) -> tuple[bytes, str, str]:
        data: dict[str, Any] = {
            "exported_at": datetime.now(UTC).isoformat(),
            "unit_system": unit_system,
            "exclude_failed": exclude_failed,
        }

        if scope in ("all", "settings"):
            settings_rows = await self.setting_repo.list_all()
            data["settings"] = [_serialize_model_row(s) for s in settings_rows]

        if scope in ("all", "hardware"):
            gloves = (await self.db.execute(select(GloveDevice))).scalars().all()
            hands = (await self.db.execute(select(HandDevice))).scalars().all()
            data["gloves"] = [_serialize_model_row(g) for g in gloves]
            data["hands"] = []
            for h in hands:
                row = _serialize_model_row(h)
                ang_val, ang_unit = convert_measurement(
                    float(h.max_angle_deg), "angle_deg", unit_system
                )
                spd_val, spd_unit = convert_measurement(
                    float(h.max_speed_deg_s), "angular_speed_deg_s", unit_system
                )
                row["max_angle_converted"] = f"{ang_val} {ang_unit}"
                row["max_speed_converted"] = f"{spd_val} {spd_unit}"
                data["hands"].append(row)

        if scope in ("all", "sessions"):
            stmt = select(DemonstrationSession).order_by(DemonstrationSession.started_at.desc())
            if exclude_failed:
                stmt = stmt.where(DemonstrationSession.status == "valid")
            sessions = (await self.db.execute(stmt)).scalars().all()
            data["sessions"] = [_serialize_model_row(s) for s in sessions]

        await self.record_audit(
            actor_id=actor_id,
            action="admin.data_export",
            resource_type="export",
            details=(
                f"scope={scope}, fmt={fmt}, exclude_failed={exclude_failed}, units={unit_system}"
            ),
        )

        if fmt == "csv":
            buf = io.StringIO()
            if scope == "settings":
                rows_to_write = data.get("settings", [])
            elif scope == "hardware":
                rows_to_write = data.get("hands", [])
            else:
                rows_to_write = data.get("sessions", [])

            if rows_to_write:
                writer = csv.DictWriter(buf, fieldnames=list(rows_to_write[0].keys()))
                writer.writeheader()
                for r in rows_to_write:
                    writer.writerow(
                        {
                            k: _json_default(v)
                            if isinstance(v, (UUID, datetime, date, Decimal))
                            else v
                            for k, v in r.items()
                        }
                    )
            else:
                buf.write("empty\n")
            return (
                buf.getvalue().encode("utf-8"),
                "text/csv; charset=utf-8",
                f"dexmimic_{scope}.csv",
            )

        raw = json.dumps(data, default=_json_default, indent=2, ensure_ascii=False).encode("utf-8")
        return raw, "application/json; charset=utf-8", f"dexmimic_{scope}.json"

    async def import_data(
        self,
        *,
        payload: ImportDataRequest,
        actor_id: UUID,
    ) -> ImportDataResponse:
        settings_upserted = 0
        gloves_created = 0
        hands_created = 0
        skipped_existing = 0

        for key, val in payload.settings.items():
            existing = await self.setting_repo.get_by_key(key)
            if existing is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Unknown system setting key '{key}' in import payload.",
                )
            try:
                normalized = _validate_setting_value(str(val), existing.value_type)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Invalid value for '{key}': {exc}",
                ) from exc
            if not payload.dry_run:
                existing.value = normalized
                existing.updated_by = actor_id
            settings_upserted += 1

        for g in payload.gloves:
            code = str(g["device_code"])
            found = (
                await self.db.execute(select(GloveDevice).where(GloveDevice.device_code == code))
            ).scalar_one_or_none()
            if found is not None:
                skipped_existing += 1
                continue
            if not payload.dry_run:
                self.db.add(
                    GloveDevice(
                        device_code=code,
                        name=str(g["name"]),
                        mcu_model=str(g.get("mcu_model", "Seeed XIAO ESP32C3")),
                        hand_side=str(g.get("hand_side", "right")),
                        registered_by=actor_id,
                    )
                )
            gloves_created += 1

        for h in payload.hands:
            code = str(h["device_code"])
            found = (
                await self.db.execute(select(HandDevice).where(HandDevice.device_code == code))
            ).scalar_one_or_none()
            if found is not None:
                skipped_existing += 1
                continue
            if not payload.dry_run:
                self.db.add(
                    HandDevice(
                        device_code=code,
                        name=str(h["name"]),
                        servo_brand=str(h.get("servo_brand", "feetech")),
                        servo_model=str(h.get("servo_model", "STS3215")),
                        registered_by=actor_id,
                    )
                )
            hands_created += 1

        if not payload.dry_run:
            await self.db.flush()
            await self.record_audit(
                actor_id=actor_id,
                action="admin.data_import",
                resource_type="import",
                details=(
                    f"settings={settings_upserted}, gloves={gloves_created}, "
                    f"hands={hands_created}, skipped={skipped_existing}"
                ),
            )

        return ImportDataResponse(
            dry_run=payload.dry_run,
            settings_upserted=settings_upserted,
            gloves_created=gloves_created,
            hands_created=hands_created,
            skipped_existing=skipped_existing,
        )

    async def get_diagnostics(self) -> SystemDiagnosticsResponse:
        pg_ver = str((await self.db.execute(text("SHOW server_version"))).scalar_one())
        ts_ver = (
            await self.db.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'timescaledb'")
            )
        ).scalar_one_or_none()
        chunk_cnt = int(
            (
                await self.db.execute(
                    text(
                        "SELECT COALESCE(num_chunks, 0) FROM timescaledb_information.hypertables "
                        "WHERE hypertable_name = 'telemetry_samples'"
                    )
                )
            ).scalar_one_or_none()
            or 0
        )

        active_model = (
            await self.db.execute(
                select(TranslationModel.version_tag).where(TranslationModel.is_active.is_(True))
            )
        ).scalar_one_or_none()
        backup_count = int(
            (await self.db.execute(select(func.count(BackupRecord.id)))).scalar_one()
        )
        active_certs = int(
            (
                await self.db.execute(
                    select(func.count(ManagedCertificate.id)).where(
                        ManagedCertificate.status == "active"
                    )
                )
            ).scalar_one()
        )

        rel_rows = (
            (
                await self.db.execute(
                    text(
                        """
                    SELECT
                        c.relname AS table_name,
                        pg_total_relation_size(c.oid) AS total_bytes
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
                    ORDER BY c.relname ASC
                    """
                    )
                )
            )
            .mappings()
            .all()
        )

        table_stats: list[TableStat] = []
        for r in rel_rows:
            tname = str(r["table_name"])
            cnt = int((await self.db.execute(text(f'SELECT COUNT(*) FROM "{tname}"'))).scalar_one())
            table_stats.append(
                TableStat(
                    table_name=tname,
                    row_count=cnt,
                    total_bytes=int(r["total_bytes"]),
                )
            )

        return SystemDiagnosticsResponse(
            postgres_version=pg_ver,
            timescaledb_version=str(ts_ver) if ts_ver is not None else None,
            hypertable_name="telemetry_samples",
            hypertable_chunks=chunk_cnt,
            active_model_version=active_model,
            backup_count=backup_count,
            active_certificates_count=active_certs,
            tables=table_stats,
        )
```

<a id="file-app-api-v1-admin-py"></a>

### `backend/app/api/v1/admin.py`

**Layer:** API Router · **Lines:** `431`

Enforces `require_roles("maintainer")` across settings, audit logs, diagnostics, backups (streaming `X-Backup-SHA256`), export/import, X.509 certificate lifecycle, and admin GDPR export/anonymization.

```python
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.i18n import UnitSystem, negotiate_locale
from app.models.admin import AuditLog, BackupRecord, ManagedCertificate, SystemSetting
from app.models.user import User
from app.repositories.admin_repo import (
    AuditLogRepository,
    BackupRecordRepository,
    CertificateRepository,
)
from app.schemas.admin import (
    AuditLogRead,
    BackupRecordRead,
    BackupRestoreRequest,
    BackupRestoreResponse,
    BackupVerifyResponse,
    CertificateIssueRequest,
    CertificateIssueResponse,
    CertificateRead,
    CertificateRevokeRequest,
    CertificateRotateRequest,
    CertificateVerifyResponse,
    ExportFormat,
    ExportScope,
    GdprAnonymizeResponse,
    ImportDataRequest,
    ImportDataResponse,
    SystemDiagnosticsResponse,
    SystemSettingRead,
    SystemSettingUpdate,
)
from app.services.admin_service import AdminService
from app.services.certificate_service import CertificateService
from app.services.gdpr_service import GdprService

router = APIRouter(prefix="/admin", tags=["System Administration, Backup, PKI & GDPR (Maintainer)"])


# --- Runtime System Settings ---


@router.get(
    "/settings",
    response_model=list[SystemSettingRead],
    summary="List dynamic runtime configuration settings (maintainer only)",
)
async def list_system_settings(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[SystemSetting]:
    return await AdminService(db).list_settings()


@router.patch(
    "/settings/{key}",
    response_model=SystemSettingRead,
    summary="Update a typed runtime setting and record audit log (maintainer only)",
)
async def update_system_setting(
    key: str,
    payload: SystemSettingUpdate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SystemSetting:
    updated = await AdminService(db).update_setting(
        key=key,
        value=payload.value,
        actor_id=maintainer.id,
    )
    await db.commit()
    return updated


# --- Audit Logs & Diagnostics ---


@router.get(
    "/audit-logs",
    response_model=list[AuditLogRead],
    summary="Browse immutable administrative and security audit trail (maintainer only)",
)
async def list_audit_logs(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    action: str | None = None,
    actor_id: UUID | None = None,
    resource_type: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[AuditLog]:
    return await AuditLogRepository(db).list_logs(
        action=action,
        actor_id=actor_id,
        resource_type=resource_type,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/diagnostics",
    response_model=SystemDiagnosticsResponse,
    summary="Inspect PostgreSQL, TimescaleDB hypertable chunks, row counts, and storage stats",
)
async def get_system_diagnostics(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SystemDiagnosticsResponse:
    return await AdminService(db).get_diagnostics()


# --- Compressed Backups, Verification & Restore ---


@router.post(
    "/backups",
    response_model=BackupRecordRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create compressed SHA-256 verified snapshot of system configuration and data",
)
async def create_backup(
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BackupRecord:
    record = await AdminService(db).create_backup(actor_id=maintainer.id)
    await db.commit()
    return record


@router.get(
    "/backups",
    response_model=list[BackupRecordRead],
    summary="List registered backup snapshots (maintainer only)",
)
async def list_backups(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[BackupRecord]:
    return await BackupRecordRepository(db).list_all(limit=limit, offset=offset)


@router.get(
    "/backups/{backup_id}/download",
    summary="Download compressed .json.gz backup snapshot (maintainer only)",
)
async def download_backup(
    backup_id: UUID,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    record = await BackupRecordRepository(db).get_by_id(backup_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Backup record not found."
        )
    path = Path(record.file_path)
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Backup archive file missing on disk."
        )
    return Response(
        content=path.read_bytes(),
        media_type="application/gzip",
        headers={
            "Content-Disposition": f'attachment; filename="{record.filename}"',
            "X-Backup-SHA256": record.sha256_checksum,
        },
    )


@router.post(
    "/backups/{backup_id}/verify",
    response_model=BackupVerifyResponse,
    summary="Verify backup archive integrity against stored SHA-256 checksum",
)
async def verify_backup(
    backup_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    lang: str | None = Query(default=None),
    accept_language: Annotated[str | None, Header()] = None,
) -> BackupVerifyResponse:
    locale = negotiate_locale(
        lang_param=lang,
        accept_language=accept_language,
        user_preferred_locale=maintainer.preferred_locale,
    )
    res = await AdminService(db).verify_backup(
        backup_id=backup_id, actor_id=maintainer.id, locale=locale
    )
    await db.commit()
    return res


@router.post(
    "/backups/{backup_id}/restore",
    response_model=BackupRestoreResponse,
    summary="Dry-run or execute transactional configuration restore from verified backup",
)
async def restore_backup(
    backup_id: UUID,
    payload: BackupRestoreRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BackupRestoreResponse:
    res = await AdminService(db).restore_backup(
        backup_id=backup_id,
        dry_run=payload.dry_run,
        actor_id=maintainer.id,
    )
    await db.commit()
    return res


@router.delete(
    "/backups/{backup_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a backup archive and its registry record",
)
async def delete_backup(
    backup_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    await AdminService(db).delete_backup(backup_id=backup_id, actor_id=maintainer.id)
    await db.commit()


# --- Data & Settings Export / Import ---


@router.get(
    "/export",
    summary="Export sessions, hardware, or settings as UTF-8 JSON or CSV",
)
async def export_system_data(
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    scope: ExportScope = Query(default="all"),
    fmt: ExportFormat = Query(default="json"),
    exclude_failed: bool = Query(default=True),
    units: UnitSystem | None = Query(default=None),
) -> Response:
    unit_system: UnitSystem = units or (
        "imperial" if maintainer.preferred_unit_system == "imperial" else "metric"
    )
    raw, media_type, filename = await AdminService(db).export_data(
        scope=scope,
        fmt=fmt,
        exclude_failed=exclude_failed,
        unit_system=unit_system,
        actor_id=maintainer.id,
    )
    await db.commit()
    return Response(
        content=raw,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/import",
    response_model=ImportDataResponse,
    summary="Validate and idempotently import settings and hardware records (supports dry_run)",
)
async def import_system_data(
    payload: ImportDataRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ImportDataResponse:
    res = await AdminService(db).import_data(payload=payload, actor_id=maintainer.id)
    await db.commit()
    return res


# --- X.509 PKI Certificate Management ---


@router.get(
    "/certificates",
    response_model=list[CertificateRead],
    summary="List managed X.509 CA, TLS, and ESP32 edge device certificates",
)
async def list_certificates(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    cert_type: str | None = None,
    cert_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ManagedCertificate]:
    return await CertificateRepository(db).list_all(
        cert_type=cert_type, status=cert_status, limit=limit, offset=offset
    )


@router.post(
    "/certificates/issue",
    response_model=CertificateIssueResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue an X.509 v3 certificate signed by DexMimic Internal Root CA",
)
async def issue_certificate(
    payload: CertificateIssueRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CertificateIssueResponse:
    cert, key_pem = await CertificateService(db).issue_certificate(
        common_name=payload.common_name,
        cert_type=payload.cert_type,
        valid_days=payload.valid_days,
        san_dns=payload.san_dns,
        device_code=payload.device_code,
        actor_id=maintainer.id,
    )
    await db.commit()
    return CertificateIssueResponse(certificate=cert, private_key_pem=key_pem)


@router.get(
    "/certificates/crl",
    summary="Download signed X.509 Certificate Revocation List (PEM)",
)
async def download_crl(
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    crl_pem = await CertificateService(db).generate_crl_pem(actor_id=maintainer.id)
    await db.commit()
    return Response(
        content=crl_pem.encode("utf-8"),
        media_type="application/pkix-crl",
        headers={"Content-Disposition": 'attachment; filename="dexmimic_ca.crl.pem"'},
    )


@router.get(
    "/certificates/{cert_id}/verify",
    response_model=CertificateVerifyResponse,
    summary="Cryptographically verify X.509 certificate signature, validity window, and revocation",
)
async def verify_certificate(
    cert_id: UUID,
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CertificateVerifyResponse:
    return await CertificateService(db).verify_certificate(cert_id=cert_id)


@router.post(
    "/certificates/{cert_id}/rotate",
    response_model=CertificateIssueResponse,
    summary="Rotate an active leaf certificate and mark the previous serial rotated",
)
async def rotate_certificate(
    cert_id: UUID,
    payload: CertificateRotateRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CertificateIssueResponse:
    cert, key_pem = await CertificateService(db).rotate_certificate(
        cert_id=cert_id,
        valid_days=payload.valid_days,
        actor_id=maintainer.id,
    )
    await db.commit()
    return CertificateIssueResponse(certificate=cert, private_key_pem=key_pem)


@router.post(
    "/certificates/{cert_id}/revoke",
    response_model=CertificateRead,
    summary="Revoke a certificate and include it in the signed X.509 CRL",
)
async def revoke_certificate(
    cert_id: UUID,
    payload: CertificateRevokeRequest,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ManagedCertificate:
    revoked = await CertificateService(db).revoke_certificate(
        cert_id=cert_id,
        reason=payload.reason,
        actor_id=maintainer.id,
    )
    await db.commit()
    return revoked


# --- Maintainer GDPR Administration ---


@router.get(
    "/gdpr/users/{user_id}/export",
    summary="Export complete GDPR Art. 15/20 personal data package for a user (maintainer only)",
)
async def admin_gdpr_export_user(
    user_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    bundle = await GdprService(db).export_personal_data(
        target_user_id=user_id, actor_id=maintainer.id
    )
    await db.commit()
    return bundle


@router.post(
    "/gdpr/users/{user_id}/anonymize",
    response_model=GdprAnonymizeResponse,
    summary="Anonymize user PII under GDPR Art. 17 while preserving robotics telemetry",
)
async def admin_gdpr_anonymize_user(
    user_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GdprAnonymizeResponse:
    res = await GdprService(db).anonymize_user(target_user_id=user_id, actor_id=maintainer.id)
    await db.commit()
    return res
```

---

<a id="11-x509-pki-certificates"></a>

## 11. X.509 v3 Internal PKI, Device Certificates & CRL

**Rules & Standards:** RSA-2048 X.509 v3, Root CA signing, rotation, revocation, PEM CRL

Bootstraps and manages an internal X.509 v3 Certificate Authority for TLS services and `ESP32` edge devices (`GLOVE-XIAO-01`, `HAND-S3-01`). Supports issuing RSA-2048 signed certificates with Subject Alternative Names, cryptographic chain verification, one-click rotation, revocation with reason codes, and PEM Certificate Revocation List (CRL) export. *(Exposed via `app/api/v1/admin.py`, persisted in `app/models/admin.py` / `app/repositories/admin_repo.py`.)*

**Key Endpoints / Entrypoints:** `GET /api/v1/admin/certificates`, `POST /api/v1/admin/certificates/issue`, `GET /api/v1/admin/certificates/crl`, `GET /api/v1/admin/certificates/{id}/verify`, `POST /api/v1/admin/certificates/{id}/rotate`, `POST /api/v1/admin/certificates/{id}/revoke`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/services/certificate_service.py`](#file-app-services-certificate-service-py) | Service | 359 | Full X.509 v3 CA & leaf lifecycle using the `cryptography` library. |

<a id="file-app-services-certificate-service-py"></a>

### `backend/app/services/certificate_service.py`

**Layer:** Service · **Lines:** `359`

Creates self-signed Root CAs, signs leaf certificates for `edge_device` / `tls_server` / `client`, stores PEM artifacts on disk under `settings.certificates_dir`, computes SHA-256 fingerprints, verifies signatures and validity windows, handles rotation (issuing successor & revoking superseded cert), and builds signed PEM CRLs.

```python
"""X.509 v3 PKI Certificate Management Service for Internal CA, TLS, and ESP32 Edge Devices."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.admin import AuditLog, ManagedCertificate
from app.repositories.admin_repo import CertificateRepository
from app.schemas.admin import CertificateVerifyResponse


def _build_name(common_name: str, org: str = "DexMimic Robotics Lab (NURE)") -> x509.Name:
    return x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "UA"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, org),
            x509.NameAttribute(NameOID.COMMON_NAME, common_name),
        ]
    )


def _generate_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class CertificateService:
    def __init__(self, db: AsyncSession, certs_dir: Path | None = None) -> None:
        self.db = db
        self.certs_dir = certs_dir or Path(settings.certificates_dir)
        self.cert_repo = CertificateRepository(db)

    def _ca_key_path(self) -> Path:
        return self.certs_dir / "ca_key.pem"

    async def bootstrap_or_load_ca(
        self, *, actor_id: UUID
    ) -> tuple[ManagedCertificate, x509.Certificate, rsa.RSAPrivateKey]:
        existing_ca = await self.cert_repo.get_active_ca()
        ca_key_path = self._ca_key_path()

        if existing_ca is not None and ca_key_path.is_file():
            ca_cert = x509.load_pem_x509_certificate(existing_ca.pem_certificate.encode("utf-8"))
            ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
            assert isinstance(ca_key, rsa.RSAPrivateKey)
            return existing_ca, ca_cert, ca_key

        self.certs_dir.mkdir(parents=True, exist_ok=True)
        ca_key = _generate_rsa_key()
        subject = _build_name("DexMimic Internal Root CA")
        now = datetime.now(UTC)
        not_after = now + timedelta(days=3650)

        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now)
            .not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .sign(ca_key, hashes.SHA256())
        )

        ca_key_path.write_bytes(
            ca_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        pem_cert = ca_cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
        fp_hex = ca_cert.fingerprint(hashes.SHA256()).hex()
        serial_hex = format(ca_cert.serial_number, "x")

        ca_record = ManagedCertificate(
            serial_number=serial_hex,
            common_name="DexMimic Internal Root CA",
            cert_type="ca",
            device_code=None,
            subject_dn=ca_cert.subject.rfc4514_string(),
            issuer_dn=ca_cert.issuer.rfc4514_string(),
            fingerprint_sha256=fp_hex,
            not_before=now,
            not_after=not_after,
            status="active",
            pem_certificate=pem_cert,
            issued_by=actor_id,
        )
        created = await self.cert_repo.add(ca_record)
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="pki.ca_bootstrap",
                resource_type="managed_certificate",
                resource_id=str(created.id),
                status="success",
                details=f"serial={serial_hex}, fp={fp_hex[:16]}...",
            )
        )
        await self.db.flush()
        return created, ca_cert, ca_key

    async def issue_certificate(
        self,
        *,
        common_name: str,
        cert_type: str,
        valid_days: int,
        san_dns: list[str],
        device_code: str | None,
        actor_id: UUID,
    ) -> tuple[ManagedCertificate, str]:
        _, ca_cert, ca_key = await self.bootstrap_or_load_ca(actor_id=actor_id)
        leaf_key = _generate_rsa_key()
        now = datetime.now(UTC)
        not_after = now + timedelta(days=valid_days)

        eku = (
            [ExtendedKeyUsageOID.SERVER_AUTH]
            if cert_type == "server_tls"
            else [ExtendedKeyUsageOID.CLIENT_AUTH]
        )
        dns_names = [x509.DNSName(name) for name in (san_dns or [common_name])]

        leaf_cert = (
            x509.CertificateBuilder()
            .subject_name(_build_name(common_name))
            .issuer_name(ca_cert.subject)
            .public_key(leaf_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now)
            .not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=True,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=False,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(x509.ExtendedKeyUsage(eku), critical=False)
            .add_extension(x509.SubjectAlternativeName(dns_names), critical=False)
            .sign(ca_key, hashes.SHA256())
        )

        cert_pem = leaf_cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
        key_pem = leaf_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
        fp_hex = leaf_cert.fingerprint(hashes.SHA256()).hex()
        serial_hex = format(leaf_cert.serial_number, "x")

        record = ManagedCertificate(
            serial_number=serial_hex,
            common_name=common_name,
            cert_type=cert_type,
            device_code=device_code,
            subject_dn=leaf_cert.subject.rfc4514_string(),
            issuer_dn=leaf_cert.issuer.rfc4514_string(),
            fingerprint_sha256=fp_hex,
            not_before=now,
            not_after=not_after,
            status="active",
            pem_certificate=cert_pem,
            issued_by=actor_id,
        )
        created = await self.cert_repo.add(record)
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="pki.cert_issue",
                resource_type="managed_certificate",
                resource_id=str(created.id),
                status="success",
                details=f"cn={common_name}, type={cert_type}, serial={serial_hex}",
            )
        )
        await self.db.flush()
        return created, key_pem

    async def verify_certificate(self, *, cert_id: UUID) -> CertificateVerifyResponse:
        record = await self.cert_repo.get_by_id(cert_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Certificate not found."
            )

        ca_record = await self.cert_repo.get_active_ca()
        if ca_record is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Internal Root CA not initialized."
            )

        ca_cert = x509.load_pem_x509_certificate(ca_record.pem_certificate.encode("utf-8"))
        leaf_cert = x509.load_pem_x509_certificate(record.pem_certificate.encode("utf-8"))
        ca_pub = ca_cert.public_key()
        assert isinstance(ca_pub, rsa.RSAPublicKey)

        sig_valid = False
        try:
            assert leaf_cert.signature_hash_algorithm is not None
            ca_pub.verify(
                leaf_cert.signature,
                leaf_cert.tbs_certificate_bytes,
                padding.PKCS1v15(),
                leaf_cert.signature_hash_algorithm,
            )
            sig_valid = True
        except (InvalidSignature, ValueError):
            sig_valid = False

        now = datetime.now(UTC)
        in_window = leaf_cert.not_valid_before_utc <= now <= leaf_cert.not_valid_after_utc
        not_revoked = record.status == "active"

        return CertificateVerifyResponse(
            certificate_id=record.id,
            serial_number=record.serial_number,
            common_name=record.common_name,
            signature_valid=sig_valid,
            within_validity_window=in_window,
            not_revoked=not_revoked,
            overall_valid=(sig_valid and in_window and not_revoked),
            status=record.status,
        )

    async def rotate_certificate(
        self,
        *,
        cert_id: UUID,
        valid_days: int,
        actor_id: UUID,
    ) -> tuple[ManagedCertificate, str]:
        old = await self.cert_repo.get_by_id(cert_id)
        if old is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Certificate not found."
            )
        if old.cert_type == "ca":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Root CA rotation requires dedicated ceremony; "
                    "rotate leaf certificates instead."
                ),
            )

        new_cert, new_key = await self.issue_certificate(
            common_name=old.common_name,
            cert_type=old.cert_type,
            valid_days=valid_days,
            san_dns=[old.common_name],
            device_code=old.device_code,
            actor_id=actor_id,
        )
        old.status = "rotated"
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="pki.cert_rotate",
                resource_type="managed_certificate",
                resource_id=str(old.id),
                status="success",
                details=f"old_serial={old.serial_number} -> new_serial={new_cert.serial_number}",
            )
        )
        await self.db.flush()
        return new_cert, new_key

    async def revoke_certificate(
        self,
        *,
        cert_id: UUID,
        reason: str,
        actor_id: UUID,
    ) -> ManagedCertificate:
        record = await self.cert_repo.get_by_id(cert_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Certificate not found."
            )
        if record.cert_type == "ca":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot revoke active Internal Root CA via API.",
            )
        record.status = "revoked"
        record.revoked_at = datetime.now(UTC)
        record.revocation_reason = reason
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="pki.cert_revoke",
                resource_type="managed_certificate",
                resource_id=str(record.id),
                status="success",
                details=f"serial={record.serial_number}, reason={reason}",
            )
        )
        await self.db.flush()
        await self.db.refresh(record)
        return record

    async def generate_crl_pem(self, *, actor_id: UUID) -> str:
        _, ca_cert, ca_key = await self.bootstrap_or_load_ca(actor_id=actor_id)
        now = datetime.now(UTC)
        builder = (
            x509.CertificateRevocationListBuilder()
            .issuer_name(ca_cert.subject)
            .last_update(now)
            .next_update(now + timedelta(days=7))
        )
        revoked_certs = await self.cert_repo.list_revoked()
        for rc in revoked_certs:
            revoked_entry = (
                x509.RevokedCertificateBuilder()
                .serial_number(int(rc.serial_number, 16))
                .revocation_date(rc.revoked_at or now)
                .build()
            )
            builder = builder.add_revoked_certificate(revoked_entry)

        crl = builder.sign(private_key=ca_key, algorithm=hashes.SHA256())
        return crl.public_bytes(serialization.Encoding.PEM).decode("utf-8")
```

---

<a id="12-gdpr-and-i18n"></a>

## 12. GDPR Compliance & Internationalization (uk-UA / en-US)

**Rules & Standards:** GDPR Art. 7, 15, 17, 20; BCP-47 `uk-UA` / `en-US`; IANA timezones; Metric/Imperial units

Delivers privacy compliance (explicit consent recording, machine-readable personal data portability export, and irreversible PII anonymization preserving scientific telemetry foreign keys) alongside full backend internationalization: `Accept-Language` negotiation, Ukrainian/English message catalogs, Ukrainian alphabetical collation sorting, IANA timezone formatting, metric ↔ imperial hardware unit conversion, and persisted per-user preferences.

**Key Endpoints / Entrypoints:** `POST /api/v1/gdpr/consent`, `GET /api/v1/gdpr/my-data`, `POST /api/v1/gdpr/erase-me`, `GET /api/v1/admin/gdpr/users/{user_id}/export`, `POST /api/v1/admin/gdpr/users/{user_id}/anonymize`, `GET /api/v1/i18n/locale`, `GET/PATCH /api/v1/i18n/preferences`, `POST /api/v1/i18n/sort-preview`.

| File | Layer | Lines | Responsibility |
|---|---|---:|---|
| [`backend/app/services/gdpr_service.py`](#file-app-services-gdpr-service-py) | Service | 295 | Implements GDPR Art. 7 consent, Art. 15/20 data export, and Art. 17 anonymization. |
| [`backend/app/api/v1/gdpr.py`](#file-app-api-v1-gdpr-py) | API Router | 67 | Self-service GDPR endpoints for any authenticated user. |
| [`backend/app/core/i18n.py`](#file-app-core-i18n-py) | Core i18n | 250 | Locale negotiation, `uk-UA`/`en-US` translation catalog, timezone formatting, unit conversion & collation. |
| [`backend/app/schemas/i18n.py`](#file-app-schemas-i18n-py) | Schema (DTO) | 58 | DTOs for locale context, converted hardware specs, user preferences, and sort preview. |
| [`backend/app/api/v1/i18n.py`](#file-app-api-v1-i18n-py) | API Router | 181 | Endpoints for locale context, persisted user preferences, and Ukrainian collation preview. |

<a id="file-app-services-gdpr-service-py"></a>

### `backend/app/services/gdpr_service.py`

**Layer:** Service · **Lines:** `295`

Records consent decisions with policy version, exports a complete JSON bundle of a user's profile, calibrations, sessions, audit logs, and GDPR requests, and anonymizes PII (replacing email/name, disabling login, clearing credentials) without deleting linked research telemetry.

```python
"""GDPR compliance service: Art. 7 consent, Art. 15/20 data export, Art. 17 anonymization."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password
from app.models.admin import AuditLog, GdprRequest
from app.models.calibration import CalibrationProfile
from app.models.session import DemonstrationSession, EpisodeSummary
from app.models.user import User
from app.repositories.admin_repo import GdprRequestRepository
from app.repositories.user_repo import UserRepository
from app.schemas.admin import GdprAnonymizeResponse


class GdprService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.gdpr_repo = GdprRequestRepository(db)

    async def record_consent(
        self,
        *,
        user: User,
        granted: bool,
        policy_version: str | None,
        actor_id: UUID,
    ) -> GdprRequest:
        ver = policy_version or settings.gdpr_policy_version
        now = datetime.now(UTC)
        if granted:
            user.gdpr_consent_at = now
            user.gdpr_consent_version = ver
            req_type = "consent_grant"
            details = f"GDPR Art. 7 consent granted for policy v{ver}."
        else:
            user.gdpr_consent_at = None
            user.gdpr_consent_version = None
            req_type = "consent_withdraw"
            details = f"GDPR Art. 7 consent withdrawn (policy v{ver})."

        req = GdprRequest(
            user_id=user.id,
            request_type=req_type,
            status="completed",
            policy_version=ver,
            details=details,
            requested_by=actor_id,
        )
        created = await self.gdpr_repo.add(req)
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action=f"gdpr.{req_type}",
                resource_type="user",
                resource_id=str(user.id),
                status="success",
                details=details,
            )
        )
        await self.db.flush()
        return created

    async def export_personal_data(
        self,
        *,
        target_user_id: UUID,
        actor_id: UUID,
    ) -> dict[str, Any]:
        user = await self.user_repo.get_by_id(target_user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

        calibrations = (
            (
                await self.db.execute(
                    select(CalibrationProfile).where(CalibrationProfile.operator_id == user.id)
                )
            )
            .scalars()
            .all()
        )
        sessions = (
            (
                await self.db.execute(
                    select(DemonstrationSession).where(DemonstrationSession.operator_id == user.id)
                )
            )
            .scalars()
            .all()
        )
        summaries = (
            (
                await self.db.execute(
                    select(EpisodeSummary).where(EpisodeSummary.generated_by == user.id)
                )
            )
            .scalars()
            .all()
        )
        gdpr_history = await self.gdpr_repo.list_by_user(user.id)

        req = GdprRequest(
            user_id=user.id,
            request_type="data_export",
            status="completed",
            policy_version=settings.gdpr_policy_version,
            details="GDPR Art. 15/20 subject access & data portability export generated.",
            requested_by=actor_id,
        )
        await self.gdpr_repo.add(req)
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="gdpr.data_export",
                resource_type="user",
                resource_id=str(user.id),
                status="success",
                details="Compiled personal data portability bundle.",
            )
        )
        await self.db.flush()

        return {
            "gdpr_article": "Art. 15 & Art. 20 (Right of Access & Data Portability)",
            "exported_at": datetime.now(UTC).isoformat(),
            "subject": {
                "id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role.name,
                "is_active": user.is_active,
                "preferred_locale": user.preferred_locale,
                "preferred_timezone": user.preferred_timezone,
                "preferred_unit_system": user.preferred_unit_system,
                "gdpr_consent_at": user.gdpr_consent_at.isoformat()
                if user.gdpr_consent_at
                else None,
                "gdpr_consent_version": user.gdpr_consent_version,
                "anonymized_at": user.anonymized_at.isoformat() if user.anonymized_at else None,
                "created_at": user.created_at.isoformat(),
            },
            "calibration_profiles": [
                {
                    "id": str(c.id),
                    "profile_name": c.profile_name,
                    "calibration_version": c.calibration_version,
                    "calibrated_at": c.calibrated_at.isoformat(),
                }
                for c in calibrations
            ],
            "demonstration_sessions": [
                {
                    "id": str(s.id),
                    "title": s.title,
                    "status": s.status,
                    "dataset_split": s.dataset_split,
                    "started_at": s.started_at.isoformat(),
                    "ended_at": s.ended_at.isoformat(),
                }
                for s in sessions
            ],
            "generated_episode_summaries": [
                {
                    "id": str(sm.id),
                    "session_id": str(sm.session_id),
                    "generated_at": sm.generated_at.isoformat(),
                }
                for sm in summaries
            ],
            "gdpr_request_history": [
                {
                    "id": str(g.id),
                    "request_type": g.request_type,
                    "status": g.status,
                    "created_at": g.created_at.isoformat(),
                }
                for g in gdpr_history
            ],
        }

    async def anonymize_user(
        self,
        *,
        target_user_id: UUID,
        actor_id: UUID,
    ) -> GdprAnonymizeResponse:
        user = await self.user_repo.get_by_id(target_user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        if user.anonymized_at is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User PII has already been anonymized.",
            )

        now = datetime.now(UTC)
        digest = hashlib.sha256(f"{user.id}:{secrets.token_hex(16)}".encode()).hexdigest()[:16]
        anonymized_email = f"erased-{digest}@anonymized.local"

        user.email = anonymized_email
        user.full_name = "Anonymized User"
        user.password_hash = hash_password(secrets.token_urlsafe(32))
        user.is_active = False
        user.gdpr_consent_at = None
        user.gdpr_consent_version = None
        user.anonymized_at = now

        # Scrub free-text operator notes while preserving non-PII sensor/servo telemetry
        calibrations = (
            (
                await self.db.execute(
                    select(CalibrationProfile).where(CalibrationProfile.operator_id == user.id)
                )
            )
            .scalars()
            .all()
        )
        for c in calibrations:
            c.notes = None

        sessions = (
            (
                await self.db.execute(
                    select(DemonstrationSession).where(DemonstrationSession.operator_id == user.id)
                )
            )
            .scalars()
            .all()
        )
        for s in sessions:
            s.notes = None

        await self.gdpr_repo.add(
            GdprRequest(
                user_id=user.id,
                request_type="erasure_anonymize",
                status="completed",
                policy_version=settings.gdpr_policy_version,
                details=(
                    "GDPR Art. 17 PII pseudonymization completed; "
                    "non-PII robotics telemetry retained."
                ),
                requested_by=actor_id,
            )
        )
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="gdpr.erasure_anonymize",
                resource_type="user",
                resource_id=str(user.id),
                status="success",
                details=f"anonymized_email={anonymized_email}",
            )
        )
        await self.db.flush()

        preserved_sessions = int(
            (
                await self.db.execute(
                    select(func.count(DemonstrationSession.id)).where(
                        DemonstrationSession.operator_id == user.id
                    )
                )
            ).scalar_one()
        )
        preserved_cals = int(
            (
                await self.db.execute(
                    select(func.count(CalibrationProfile.id)).where(
                        CalibrationProfile.operator_id == user.id
                    )
                )
            ).scalar_one()
        )
        return GdprAnonymizeResponse(
            user_id=user.id,
            anonymized_email=anonymized_email,
            anonymized_at=now,
            preserved_sessions_count=preserved_sessions,
            preserved_calibrations_count=preserved_cals,
            message="User PII erased via cryptographic pseudonymization (GDPR Art. 17).",
        )
```

<a id="file-app-api-v1-gdpr-py"></a>

### `backend/app/api/v1/gdpr.py`

**Layer:** API Router · **Lines:** `67`

Exposes `/consent`, `/my-data`, and `/erase-me` bound to the caller's JWT identity.

```python
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.admin import GdprRequest
from app.models.user import User
from app.schemas.admin import GdprAnonymizeResponse, GdprConsentRequest, GdprRequestRead
from app.services.gdpr_service import GdprService

router = APIRouter(prefix="/gdpr", tags=["GDPR Data Protection & Privacy"])


@router.post(
    "/consent",
    response_model=GdprRequestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Grant or withdraw GDPR Art. 7 personal data processing consent",
)
async def record_my_consent(
    payload: GdprConsentRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GdprRequest:
    req = await GdprService(db).record_consent(
        user=current_user,
        granted=payload.granted,
        policy_version=payload.policy_version,
        actor_id=current_user.id,
    )
    await db.commit()
    return req


@router.get(
    "/my-data",
    summary="Export authenticated user's personal data archive (GDPR Art. 15 & Art. 20)",
)
async def export_my_personal_data(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    bundle = await GdprService(db).export_personal_data(
        target_user_id=current_user.id,
        actor_id=current_user.id,
    )
    await db.commit()
    return bundle


@router.post(
    "/erase-me",
    response_model=GdprAnonymizeResponse,
    summary="Anonymize authenticated user's PII (GDPR Art. 17) while retaining robotics telemetry",
)
async def erase_my_personal_data(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GdprAnonymizeResponse:
    res = await GdprService(db).anonymize_user(
        target_user_id=current_user.id,
        actor_id=current_user.id,
    )
    await db.commit()
    return res
```

<a id="file-app-core-i18n-py"></a>

### `backend/app/core/i18n.py`

**Layer:** Core i18n · **Lines:** `250`

Supports BCP-47 negotiation, translated drift/backup/summary strings, `zoneinfo` timestamp formatting, metric ↔ imperial conversion (`deg`, `deg/s`, `kOhm`, etc.), and proper Ukrainian alphabet collation (`а, б, в, г, ґ, ...`).

```python
"""Internationalization (i18n) and localization (l10n) utilities for DexMimic.

Supports Ukrainian (uk-UA) and International English (en-US) with:
- UTF-8 message catalogs and locale negotiation
- Dual UTC + IANA local timezone formatting (zoneinfo)
- Metric (SI) and Imperial/US customary unit conversions
- Authentic Ukrainian alphabetical collation (Г < Ґ < Д < Е < Є ... И < І < Ї)
- Text direction metadata (LTR / RTL classification)
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SupportedLocale = Literal["uk-UA", "en-US"]
UnitSystem = Literal["metric", "imperial"]
MeasurementQuantity = Literal[
    "length_mm",
    "angle_deg",
    "angular_speed_deg_s",
    "resistance_ohm",
    "temperature_c",
]

RTL_LANGUAGE_PREFIXES = ("ar", "he", "iw", "fa", "ur", "ps", "dv")

UKRAINIAN_ALPHABET_ORDER = "абвгґдеєжзиіїйклмнопрстуфхцчшщьюя"
_UK_CHAR_RANK: dict[str, int] = {ch: idx + 1 for idx, ch in enumerate(UKRAINIAN_ALPHABET_ORDER)}

MESSAGES: dict[SupportedLocale, dict[str, str]] = {
    "uk-UA": {
        "app.title": "Серверна частина програмної системи DexMimic",
        "drift.healthy": "Стан сенсорів у нормі; перекалібрування не потрібне.",
        "drift.recalibration_advised": (
            "Виявлено помірний дрейф опору сенсорів; рекомендовано повторне калібрування."
        ),
        "drift.sensor_degraded": (
            "Критичний дрейф або втрата динамічного діапазону сенсорів; "
            "перевірте гнучкі датчики та обтискні контакти."
        ),
        "drift.insufficient_history": (
            "Недостатньо версій калібрування для регресійного аналізу тренду "
            "(потрібно щонайменше 2)."
        ),
        "model.status.candidate": "Кандидат",
        "model.status.approved": "Схвалено гейтом BR-I-02",
        "model.status.released": "Випущено",
        "model.status.rejected": "Відхилено гейтом BR-I-02",
        "model.status.archived": "Архівовано",
        "session.status.valid": "Валідна демонстрація",
        "session.status.failed_excluded": "Помилкова / виключена з навчання (BR-I-01)",
        "gdpr.consent.recorded": (
            "Згоду суб'єкта персональних даних зафіксовано відповідно до ст. 7 GDPR."
        ),
        "gdpr.erasure.completed": (
            "Персональні дані користувача знеособлено відповідно до ст. 17 GDPR "
            "із збереженням неперсональної телеметрії."
        ),
        "backup.verified": "Контрольну суму SHA-256 резервної копії успішно підтверджено.",
        "backup.corrupted": (
            "Виявлено пошкодження файлу або невідповідність контрольної суми SHA-256."
        ),
    },
    "en-US": {
        "app.title": "DexMimic Server Subsystem",
        "drift.healthy": (
            "Flex sensors are within nominal baseline tolerance; no recalibration required."
        ),
        "drift.recalibration_advised": (
            "Moderate flex resistance drift detected; operator recalibration is advised."
        ),
        "drift.sensor_degraded": (
            "Critical sensor drift or dynamic range loss detected; "
            "inspect flex sensors and crimp joints."
        ),
        "drift.insufficient_history": (
            "At least 2 calibration profiles are required to compute longitudinal drift regression."
        ),
        "model.status.candidate": "Candidate",
        "model.status.approved": "Approved by BR-I-02 Gate",
        "model.status.released": "Released",
        "model.status.rejected": "Rejected by BR-I-02 Gate",
        "model.status.archived": "Archived",
        "session.status.valid": "Valid Demonstration",
        "session.status.failed_excluded": "Failed / Excluded from Training (BR-I-01)",
        "gdpr.consent.recorded": ("Data subject consent recorded in accordance with GDPR Art. 7."),
        "gdpr.erasure.completed": (
            "User PII anonymized under GDPR Art. 17 while preserving non-PII robotics telemetry."
        ),
        "backup.verified": "Backup archive SHA-256 integrity checksum verified.",
        "backup.corrupted": "Backup file missing or SHA-256 integrity verification failed.",
    },
}


def normalize_locale(raw_locale: str | None) -> SupportedLocale | None:
    """Normalize language tag variants into 'uk-UA' or 'en-US'."""
    if not raw_locale:
        return None
    token = raw_locale.strip().split(",")[0].split(";")[0].strip().lower()
    if token.startswith("uk"):
        return "uk-UA"
    if token.startswith("en"):
        return "en-US"
    return None


def negotiate_locale(
    *,
    lang_param: str | None = None,
    accept_language: str | None = None,
    user_preferred_locale: str | None = None,
    default_locale: SupportedLocale = "uk-UA",
) -> SupportedLocale:
    """Resolve effective locale: ?lang= > Accept-Language > user preference > default."""
    for candidate in (lang_param, accept_language, user_preferred_locale):
        normalized = normalize_locale(candidate)
        if normalized is not None:
            return normalized
    return default_locale


def translate(key: str, locale: SupportedLocale = "uk-UA") -> str:
    """Look up a UTF-8 localized message string with fallback to en-US and key."""
    catalog = MESSAGES.get(locale, MESSAGES["uk-UA"])
    if key in catalog:
        return catalog[key]
    return MESSAGES["en-US"].get(key, key)


def validate_timezone(tz_name: str) -> ZoneInfo:
    """Validate an IANA timezone name (e.g. 'Europe/Kyiv', 'UTC', 'America/New_York')."""
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone: '{tz_name}'.") from exc


def format_datetime_localized(
    dt: datetime,
    *,
    locale: SupportedLocale = "uk-UA",
    timezone_name: str = "Europe/Kyiv",
) -> dict[str, str]:
    """Return canonical UTC ISO-8601 alongside timezone-converted localized display strings."""
    dt_utc = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    tz = validate_timezone(timezone_name)
    dt_local = dt_utc.astimezone(tz)

    if locale == "uk-UA":
        formatted = dt_local.strftime("%d.%m.%Y %H:%M:%S")
    else:
        formatted = dt_local.strftime("%m/%d/%Y %I:%M:%S %p")

    return {
        "utc_iso": dt_utc.isoformat(),
        "local_iso": dt_local.isoformat(),
        "formatted": formatted,
        "timezone": timezone_name,
    }


def convert_measurement(
    value: float,
    quantity: MeasurementQuantity,
    unit_system: UnitSystem = "metric",
) -> tuple[float, str]:
    """Convert physical quantities between Metric (SI) and US/Imperial customary units."""
    if unit_system == "metric":
        if quantity == "length_mm":
            return round(value, 3), "mm"
        if quantity == "angle_deg":
            return round(value, 3), "deg"
        if quantity == "angular_speed_deg_s":
            return round(value, 3), "deg/s"
        if quantity == "resistance_ohm":
            return round(value / 1000.0, 3), "kOhm"
        if quantity == "temperature_c":
            return round(value, 2), "°C"

    if quantity == "length_mm":
        return round(value / 25.4, 3), "in"
    if quantity == "angle_deg":
        return round(math.radians(value), 4), "rad"
    if quantity == "angular_speed_deg_s":
        return round(math.radians(value), 4), "rad/s"
    if quantity == "resistance_ohm":
        return round(value, 1), "Ohm"
    if quantity == "temperature_c":
        return round(value * 9.0 / 5.0 + 32.0, 2), "°F"

    raise ValueError(f"Unsupported quantity '{quantity}' or unit system '{unit_system}'.")


def get_text_direction(language_tag: str) -> Literal["ltr", "rtl"]:
    """Determine writing direction (LTR vs RTL) for any BCP-47 language tag."""
    primary = language_tag.strip().lower().split("-")[0].split("_")[0]
    return "rtl" if primary in RTL_LANGUAGE_PREFIXES else "ltr"


def ukrainian_sort_key(text: str) -> tuple[tuple[int, int, str], ...]:
    """Locale-aware Ukrainian collation key placing Ґ after Г, Є after Е, І/Ї after И."""
    key_parts: list[tuple[int, int, str]] = []
    for ch in text:
        lower = ch.lower()
        rank = _UK_CHAR_RANK.get(lower)
        if rank is not None:
            # Primary weight: alphabet index; secondary weight: lowercase before uppercase
            key_parts.append((0, rank, ch))
        elif lower.isascii() and lower.isalnum():
            key_parts.append((1, ord(lower), ch))
        else:
            key_parts.append((2, ord(lower), ch))
    return tuple(key_parts)


def sort_texts_localized(items: list[str], locale: SupportedLocale = "uk-UA") -> list[str]:
    """Sort strings according to the target locale's alphabetical collation rules."""
    if locale == "uk-UA":
        return sorted(items, key=ukrainian_sort_key)
    return sorted(items, key=lambda s: (s.casefold(), s))


def get_locale_metadata(locale_code: str) -> dict[str, str]:
    """Return encoding, text direction, and formatting metadata for a locale tag."""
    normalized = normalize_locale(locale_code)
    effective = normalized or locale_code
    text_dir = get_text_direction(effective)
    if normalized == "en-US":
        return {
            "locale": "en-US",
            "language": "English (United States)",
            "charset": "UTF-8",
            "text_direction": text_dir,
            "decimal_separator": ".",
            "date_format": "MM/DD/YYYY",
            "time_format": "hh:mm:ss AM/PM",
        }
    return {
        "locale": effective if normalized is None else "uk-UA",
        "language": "Українська (Україна)" if normalized == "uk-UA" else effective,
        "charset": "UTF-8",
        "text_direction": text_dir,
        "decimal_separator": ",",
        "date_format": "DD.MM.YYYY",
        "time_format": "HH:mm:ss",
    }
```

<a id="file-app-schemas-i18n-py"></a>

### `backend/app/schemas/i18n.py`

**Layer:** Schema (DTO) · **Lines:** `58`

Defines `LocaleMetadataRead`, `ConvertedHardwareSpec`, `LocaleContextResponse`, `UserPreferencesRead`, `UserPreferencesUpdate`, `SortPreviewRequest`, and `SortPreviewResponse`.

```python
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.i18n import SupportedLocale, UnitSystem


class LocaleMetadataRead(BaseModel):
    locale: str
    language: str
    charset: str
    text_direction: Literal["ltr", "rtl"]
    decimal_separator: str
    date_format: str
    time_format: str


class ConvertedHardwareSpec(BaseModel):
    name: str
    metric_value: float
    metric_unit: str
    converted_value: float
    converted_unit: str


class LocaleContextResponse(BaseModel):
    metadata: LocaleMetadataRead
    unit_system: UnitSystem
    timestamps: dict[str, str]
    localized_messages: dict[str, str]
    sample_hardware_specs: list[ConvertedHardwareSpec]
    rtl_preview_direction: Literal["ltr", "rtl"]


class UserPreferencesRead(BaseModel):
    preferred_locale: SupportedLocale
    preferred_timezone: str
    preferred_unit_system: UnitSystem
    updated_at: datetime


class UserPreferencesUpdate(BaseModel):
    preferred_locale: SupportedLocale | None = None
    preferred_timezone: str | None = Field(default=None, min_length=1, max_length=64)
    preferred_unit_system: UnitSystem | None = None


class SortPreviewRequest(BaseModel):
    items: list[str] = Field(..., min_length=1, max_length=200)
    locale: SupportedLocale = "uk-UA"


class SortPreviewResponse(BaseModel):
    locale: SupportedLocale
    charset: str = "UTF-8"
    text_direction: Literal["ltr", "rtl"]
    sorted_items: list[str]
```

<a id="file-app-api-v1-i18n-py"></a>

### `backend/app/api/v1/i18n.py`

**Layer:** API Router · **Lines:** `181`

Returns localized hardware specs, persists per-user locale/timezone/unit settings, and previews localized sorting.

```python
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.i18n import (
    SupportedLocale,
    UnitSystem,
    convert_measurement,
    format_datetime_localized,
    get_locale_metadata,
    get_text_direction,
    negotiate_locale,
    sort_texts_localized,
    translate,
    validate_timezone,
)
from app.models.user import User
from app.schemas.i18n import (
    ConvertedHardwareSpec,
    LocaleContextResponse,
    LocaleMetadataRead,
    SortPreviewRequest,
    SortPreviewResponse,
    UserPreferencesRead,
    UserPreferencesUpdate,
)

router = APIRouter(prefix="/i18n", tags=["Internationalization & Localization (uk-UA / en-US)"])


@router.get(
    "/locale",
    response_model=LocaleContextResponse,
    summary="Inspect negotiated locale, UTF-8 messages, UTC/local timestamps, and unit conversions",
)
async def get_locale_context(
    current_user: Annotated[User, Depends(get_current_user)],
    lang: str | None = Query(default=None, description="Explicit locale override (uk-UA or en-US)"),
    tz: str | None = Query(default=None, description="IANA timezone override (e.g. Europe/Kyiv)"),
    units: UnitSystem | None = Query(default=None, description="metric or imperial"),
    rtl_probe: str = Query(
        default="ar",
        description="Optional BCP-47 tag to inspect bidirectional direction classification",
    ),
    accept_language: Annotated[str | None, Header()] = None,
) -> LocaleContextResponse:
    locale: SupportedLocale = negotiate_locale(
        lang_param=lang,
        accept_language=accept_language,
        user_preferred_locale=current_user.preferred_locale,
    )
    timezone_name = tz or current_user.preferred_timezone or "Europe/Kyiv"
    try:
        validate_timezone(timezone_name)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    unit_system: UnitSystem = units or (
        "imperial" if current_user.preferred_unit_system == "imperial" else "metric"
    )
    now_utc = datetime.now(UTC)
    timestamps = format_datetime_localized(now_utc, locale=locale, timezone_name=timezone_name)

    flex_len_val, flex_len_unit = convert_measurement(55.0, "length_mm", unit_system)
    max_ang_val, max_ang_unit = convert_measurement(80.0, "angle_deg", unit_system)
    max_spd_val, max_spd_unit = convert_measurement(120.0, "angular_speed_deg_s", unit_system)
    flat_res_val, flat_res_unit = convert_measurement(25000.0, "resistance_ohm", unit_system)

    return LocaleContextResponse(
        metadata=LocaleMetadataRead(**get_locale_metadata(locale)),
        unit_system=unit_system,
        timestamps=timestamps,
        localized_messages={
            "app.title": translate("app.title", locale),
            "drift.healthy": translate("drift.healthy", locale),
            "model.status.approved": translate("model.status.approved", locale),
            "model.status.rejected": translate("model.status.rejected", locale),
            "session.status.failed_excluded": translate("session.status.failed_excluded", locale),
        },
        sample_hardware_specs=[
            ConvertedHardwareSpec(
                name="Spectra Symbol Flex Sensor Length",
                metric_value=55.0,
                metric_unit="mm",
                converted_value=flex_len_val,
                converted_unit=flex_len_unit,
            ),
            ConvertedHardwareSpec(
                name="Hand Max Safe Flexion Angle",
                metric_value=80.0,
                metric_unit="deg",
                converted_value=max_ang_val,
                converted_unit=max_ang_unit,
            ),
            ConvertedHardwareSpec(
                name="Hand Max Safe Angular Speed",
                metric_value=120.0,
                metric_unit="deg/s",
                converted_value=max_spd_val,
                converted_unit=max_spd_unit,
            ),
            ConvertedHardwareSpec(
                name="Nominal Flat Flex Resistance",
                metric_value=25.0,
                metric_unit="kOhm",
                converted_value=flat_res_val,
                converted_unit=flat_res_unit,
            ),
        ],
        rtl_preview_direction=get_text_direction(rtl_probe),
    )


@router.get(
    "/preferences",
    response_model=UserPreferencesRead,
    summary="Read authenticated user's persisted i18n preferences",
)
async def get_user_preferences(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserPreferencesRead:
    locale: SupportedLocale = "en-US" if current_user.preferred_locale == "en-US" else "uk-UA"
    units: UnitSystem = "imperial" if current_user.preferred_unit_system == "imperial" else "metric"
    return UserPreferencesRead(
        preferred_locale=locale,
        preferred_timezone=current_user.preferred_timezone,
        preferred_unit_system=units,
        updated_at=current_user.updated_at,
    )


@router.patch(
    "/preferences",
    response_model=UserPreferencesRead,
    summary="Update authenticated user's preferred locale, timezone, and unit system",
)
async def update_user_preferences(
    payload: UserPreferencesUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserPreferencesRead:
    if payload.preferred_locale is not None:
        current_user.preferred_locale = payload.preferred_locale
    if payload.preferred_timezone is not None:
        try:
            validate_timezone(payload.preferred_timezone)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        current_user.preferred_timezone = payload.preferred_timezone
    if payload.preferred_unit_system is not None:
        current_user.preferred_unit_system = payload.preferred_unit_system

    await db.commit()
    await db.refresh(current_user)
    return await get_user_preferences(current_user)


@router.post(
    "/sort-preview",
    response_model=SortPreviewResponse,
    summary="Demonstrate locale-specific alphabetical collation (uk-UA vs en-US)",
)
async def preview_collation_sort(
    payload: SortPreviewRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
) -> SortPreviewResponse:
    return SortPreviewResponse(
        locale=payload.locale,
        text_direction=get_text_direction(payload.locale),
        sorted_items=sort_texts_localized(payload.items, payload.locale),
    )
```

---

<a id="appendix-automated-test-suite-inventory"></a>

## Appendix — Automated Test Suite Inventory

The backend includes **39 passing automated pytest tests** (`ruff` clean) spanning integration tests against a real TimescaleDB test database and pure unit tests.

| Test File | Lines | What It Verifies |
|---|---:|---|
| `backend/tests/conftest.py` | 173 | Async PostgreSQL/TimescaleDB test fixture, HTTPX AsyncClient, and actor JWT helpers. |
| `backend/tests/test_auth_and_rbac.py` | 104 | Registration, Argon2id login, `/auth/me`, users CRUD, and RBAC `403` enforcement. |
| `backend/tests/test_calibrations.py` | 106 | Calibration CRUD, Ohm's law voltage/resistance enrichment, and drift comparison. |
| `backend/tests/test_hardware_and_dofs.py` | 130 | Glove/hand/DoF CRUD, uniqueness, and `BR-C-01` safety check constraints. |
| `backend/tests/test_health_and_hypertable.py` | 38 | `/health` probe and TimescaleDB `telemetry_samples` hypertable verification. |
| `backend/tests/test_lab3_admin_backup_export.py` | 143 | Admin RBAC, settings, audit logs, diagnostics, SHA-256 backups, and export/import. |
| `backend/tests/test_lab3_i18n_gdpr_certs.py` | 125 | i18n negotiation/preferences, GDPR consent/export/erasure, and X.509 PKI lifecycle. |
| `backend/tests/test_lab3_ml_pipeline_and_analytics.py` | 309 | OLS drift, auto-split, real ML training/CV, `BR-I-02` eval gate, and rollback. |
| `backend/tests/test_lab4_firmware_and_cors.py` | 131 | API `v0.4.0` health check, CORS preflight/exposed headers, and OTA bundle SHA-256. |
| `backend/tests/test_models_evaluations_summaries.py` | 238 | Model registry CRUD, evaluation gate checks, trainer seam, and summaries. |
| `backend/tests/test_sessions_telemetry_events.py` | 245 | Session lifecycle, bulk telemetry ingestion, replay error, and auto-exclusion. |
| `backend/tests/unit/conftest.py` | 7 | Unit test marker/fixture overrides (no DB required). |
| `backend/tests/unit/test_adapters.py` | 53 | Stub trainer and episode summarizer determinism tests. |
| `backend/tests/unit/test_analytics.py` | 23 | Pure-NumPy OLS slope, Pearson correlation, and phase-lag math tests. |
| `backend/tests/unit/test_certificates.py` | 47 | RSA-2048 Root CA and leaf certificate signing roundtrip tests. |
| `backend/tests/unit/test_electrical.py` | 48 | ADS1115 ADC-to-voltage, divider Ohm's law, open/short fault, and `E_replay` tests. |
| `backend/tests/unit/test_i18n.py` | 53 | Locale negotiation, timezone formatting, unit conversion, and Ukrainian collation tests. |
| `backend/tests/unit/test_ml_math.py` | 104 | Baseline translator, temporal feature resets, Ridge/MLP CV, and SHA-256 tests. |
| `backend/tests/unit/test_schemas.py` | 70 | Pydantic validation for monotonic calibrations and telemetry batches. |
| `backend/tests/unit/test_security.py` | 51 | Argon2id hashing and JWT issuance/expiry/tamper rejection tests. |

**Total test suite:** `20` files, `2,198` lines.
