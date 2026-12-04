# DexMimic — Server-Side Business Logic, ML Pipeline, Administration & REST API (Lab 3)

Server-side backend for **DexMimic** (*Glove-Controlled Training Robotic Hand with Demonstration Logging*, VNS v1.1).

> **Offline Control Safety Boundary (`BR-C-01`):** Real-time 6-DoF glove-to-hand teleoperation, local translation inference, and servo angle/speed/current protection run strictly offline on local edge hardware (`Seeed XIAO ESP32C3` + `Waveshare ESP32-S3`). This server manages asynchronous demonstration archiving, longitudinal calibration drift regression, 12-feature ML training with session-grouped cross-validation, automated `BR-I-02` release gating, localization (`uk-UA`/`en-US`), administration (backups, export/import, audit logs), GDPR compliance, and X.509 PKI certificates — it never issues live motor control commands.

---

## Tech Stack

- **Runtime & Packaging:** Python 3.12 (`uv`)
- **API Framework:** FastAPI + Uvicorn + Pydantic v2 (OpenAPI 3.1 / Swagger UI)
- **Database:** PostgreSQL 16 + **TimescaleDB** (17 strict-3NF relational tables + 1 TimescaleDB hypertable `telemetry_samples` + read-only SQL view `session_replay_metrics`)
- **ORM & Migrations:** SQLAlchemy 2.0 (async via `asyncpg`) + Alembic (`0001_initial_schema`, `0002_lab3_admin_i18n_gdpr`)
- **Business Logic & ML (`NumPy`):** Deterministic `NumericalBaselineTranslator` (`MF-3`), 12-input temporal `[u(t), Δu(t)]` `ridge_poly2_6dof` & `mlp_6x32x6` with session-grouped k-fold CV for optimal λ selection, SHA-256 artifact verification, OLS resistance drift regression, session kinematics, TimescaleDB `time_bucket` trajectories, and dual-mode read-only episode summarization (`MF-10`)
- **Auth, Security & Compliance:** JWT Bearer (`PyJWT`) + Argon2id (`pwdlib[argon2]`), RBAC (`operator`, `researcher`, `maintainer`), immutable `audit_logs`, GDPR Art. 7/15/17/20, and `cryptography` X.509 v3 PKI (Root CA, TLS/ESP32 certs, rotation, CRL)
- **Localization & i18n:** `uk-UA` & `en-US` UTF-8 catalogs, `zoneinfo` dual UTC/local timestamps, Metric/Imperial conversions, Ukrainian alphabet collation (`Г < Ґ < Д < Е < Є ... И < І < Ї`), and LTR/RTL metadata
- **Diagrams:** Native `.drawio` XML (`use_case.drawio`, `er_diagram.drawio`, `db_schema.drawio`, `activity.drawio`, `sequence.drawio`)
- **Testing & QA:** `pytest` + `pytest-asyncio` + `httpx` (26 unit tests + 10 integration suites against real TimescaleDB `dexmimic_test`), plus `ruff`

---

## Quick Start

```pwsh
# Start TimescaleDB (pg16) + FastAPI container
docker compose up -d --build

# Or run migrations, seed, and tests locally against Docker DB
cd backend
uv sync
uv run alembic upgrade head
uv run python -m scripts.seed_db
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
uv run python -m scripts.export_openapi
```

- **Swagger UI:** `http://localhost:8000/docs`
- **ReDoc:** `http://localhost:8000/redoc`
- **Health Probe:** `http://localhost:8000/health`

### Demo Credentials (Seeded by `scripts/seed_db.py`)

| Role | Email | Password |
|---|---|---|
| `operator` | `operator@dexmimic.io` | `Operator123!` |
| `researcher` | `researcher@dexmimic.io` | `Researcher123!` |
| `maintainer` | `maintainer@dexmimic.io` | `Maintainer123!` |
