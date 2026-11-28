# DexMimic — Server-Side Database & REST API (Lab 2)

Server-side backend for **DexMimic** (*Glove-Controlled Training Robotic Hand with Demonstration Logging*, VNS v1.1).

> **Offline Control Safety Boundary (`BR-C-01`):** Real-time 6-DoF glove-to-hand teleoperation, local translation inference, and servo angle/speed/current protection run strictly offline on local edge hardware (`Seeed XIAO ESP32C3` + `Waveshare ESP32-S3`). This server manages asynchronous demonstration archiving, longitudinal calibration tracking, replay-error analytics, model versioning/release gating, and optional read-only episode summaries — it never issues live motor control commands.

---

## Tech Stack

- **Runtime & Packaging:** Python 3.12 (`uv`)
- **API Framework:** FastAPI + Uvicorn + Pydantic v2 (OpenAPI 3.1 / Swagger UI)
- **Database:** PostgreSQL 16 + **TimescaleDB** (12 strict-3NF relational tables + 1 TimescaleDB hypertable `telemetry_samples` + read-only SQL view `session_replay_metrics`)
- **ORM & Migrations:** SQLAlchemy 2.0 (async via `asyncpg`) + Alembic
- **Auth & RBAC:** JWT Bearer (`PyJWT`) + Argon2id (`pwdlib[argon2]`) enforcing the 3 VNS roles (`operator`, `researcher`, `maintainer`)
- **Diagrams:** Native `.drawio` XML (`diagrams/use_case.drawio`, `diagrams/er_diagram.drawio`, `diagrams/db_schema.drawio`)
- **Testing & QA:** `pytest` + `pytest-asyncio` + `httpx` against a real TimescaleDB test database (`dexmimic_test`), plus `ruff`

---

## Repository Structure

```text
DexMimic/
├── docker-compose.yml              # TimescaleDB (pg16) + FastAPI container
├── docker/init-dbs.sql             # Creates dexmimic & dexmimic_test with TimescaleDB
├── .env.example                    # Environment configuration template
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── alembic.ini & alembic/      # Async Alembic migrations + create_hypertable
│   ├── app/
│   │   ├── main.py                 # FastAPI entrypoint, OpenAPI metadata, error handlers
│   │   ├── core/                   # Settings, async DB engine, JWT/Argon2 RBAC, Ohm's law math
│   │   ├── models/                 # SQLAlchemy 2.0 ORM models (13 tables)
│   │   ├── schemas/                # Pydantic v2 request/response DTOs
│   │   ├── repositories/           # Async ORM CRUD & bulk hypertable ingestion
│   │   ├── services/               # Replay-error math, drift diff, release gate, Lab 3 adapters
│   │   └── api/v1/                 # Versioned REST routers
│   ├── scripts/
│   │   ├── seed_db.py              # Hardware-accurate demo data seeder
│   │   └── export_openapi.py       # Exports docs/openapi.yaml
│   └── tests/                      # End-to-end API <-> TimescaleDB integration tests
├── diagrams/
│   ├── use_case.drawio             # UML 2.5 Use Case diagram
│   ├── er_diagram.drawio           # Conceptual/Logical ER diagram
│   └── db_schema.drawio            # Physical PostgreSQL + TimescaleDB schema diagram
└── docs/
    ├── openapi.yaml                # Exported OpenAPI 3.1 specification
    ├── api_spec.md                 # Human-readable REST API specification & examples
    └── architecture_and_normalization.md  # Architecture & 1NF/2NF/3NF proof
```

---

## Quick Start

### Option A: Full Stack via Docker Compose

```pwsh
docker compose up -d --build
```

- **Swagger UI:** `http://localhost:8000/docs`
- **ReDoc:** `http://localhost:8000/redoc`
- **Health Probe:** `http://localhost:8000/health`

### Option B: Local FastAPI Dev Mode (`uv`) + Docker TimescaleDB

```pwsh
# 1. Start PostgreSQL + TimescaleDB (exposed on host port 5433 to avoid local Postgres 5432 conflicts)
docker compose up -d db

# 2. Install Python dependencies, migrate, seed, and start API
cd backend
uv sync
uv run alembic upgrade head
uv run python -m scripts.seed_db
uv run uvicorn app.main:app --reload --port 8000
```

### Demo Credentials (Seeded by `scripts/seed_db.py`)

| Role | Email | Password |
|---|---|---|
| `operator` | `operator@dexmimic.io` | `Operator123!` |
| `researcher` | `researcher@dexmimic.io` | `Researcher123!` |
| `maintainer` | `maintainer@dexmimic.io` | `Maintainer123!` |

---

## Verification & Testing

```pwsh
cd backend
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
uv run python -m scripts.export_openapi
```
