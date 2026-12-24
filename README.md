# DexMimic — Integrated 5-Service Robotics Telemetry, ML & IoT Stack (Labs 3–5)

Full-stack deployment for **DexMimic** (*Glove-Controlled Training Robotic Hand with Demonstration Logging*, VNS v1.1), unifying the PostgreSQL/TimescaleDB archive, FastAPI backend, Mosquitto MQTT broker, 50 Hz IoT edge HIL runtime, and React 19 Web Demo Client.

> **Offline Control Safety Boundary (`BR-C-01`):** Real-time 6-DoF glove-to-hand teleoperation, local translation inference, and servo angle (`0–80°`), slew rate (`120°/s`), and contact current (`>500 mA`) protection execute strictly **offline** on local edge hardware (`Seeed XIAO ESP32C3` + `Waveshare ESP32-S3`). Neither the REST API nor the Web UI nor MQTT remote topics can command live servo actuation; forbidden commands (e.g., `move_servo`) are rejected and emit `br_c_01_violation` alerts.

---

## 5-Service Architecture (`dexmimic-net` bridge network)

| Service | Container | Image / Build | Host Port(s) | Purpose |
|---|---|---|---|---|
| `db` | `dexmimic-timescaledb` | `timescale/timescaledb:latest-pg16` | `5433 → 5432` | 17 relational 3NF tables + `telemetry_samples` hypertable + `session_replay_metrics` view |
| `mqtt` | `dexmimic-mosquitto` | `eclipse-mosquitto:2` | `1883 → 1883`, `9001 → 9001` | Local MQTT & WebSockets broker for edge status, live telemetry, config & alerts |
| `api` | `dexmimic-api` | `./backend` | `8000 → 8000` | FastAPI REST API (`v0.4.0`), ML training (`v0.5-ridge-prod`), `BR-I-02` gate, OTA firmware, PKI, GDPR, i18n |
| `iot-edge` | `dexmimic-iot-edge` | `./iot/edge_client` | `8090 → 8090` | 50 Hz HIL glove/hand emulator, SHA-256 verified offline inference, SQLite spool, MQTT client, `/edge/*` gateway |
| `web` | `dexmimic-web` | `./web` | `3000 → 80` | React 19 + Vite 6 + Recharts SPA (`uk-UA`/`en-US`) served by Nginx reverse proxy (`/api/`, `/edge/`, `/edge/ws/`) |

Named persistent volumes: `pgdata`, `mosquitto_data`, `api_storage`, `iot_data`.

---

## Quick Start

```pwsh
# Build and start all 5 services with healthchecks
docker compose up -d --build

# Verify all 5 containers report Up (healthy)
docker compose ps

# Inspect logs if needed
docker compose logs -f api iot-edge web mqtt
```

### Live Endpoints

- **Web Demo Client (Nginx):** `http://localhost:3000`
- **Backend Swagger UI:** `http://localhost:8000/docs`
- **Backend ReDoc:** `http://localhost:8000/redoc`
- **Backend Health Probe:** `http://localhost:8000/health`
- **IoT Edge Gateway Status:** `http://localhost:8090/edge/status` (also proxied at `http://localhost:3000/edge/status`)
- **Mosquitto MQTT / WS:** `mqtt://localhost:1883`, `ws://localhost:9001`

### Demo Credentials (Seeded by `backend/scripts/seed_db.py`)

| Role | Email | Password |
|---|---|---|
| `operator` | `operator@dexmimic.io` | `Operator123!` |
| `researcher` | `researcher@dexmimic.io` | `Researcher123!` |
| `maintainer` | `maintainer@dexmimic.io` | `Maintainer123!` |

---

## MQTT Topic Map (`GLOVE-XIAO-01`)

| Topic | Direction | QoS / Retain | Payload |
|---|---|---|---|
| `dexmimic/devices/GLOVE-XIAO-01/status` | Edge → Broker | QoS 1, retained (LWT) | Online state, boot count, `BR-C-01` boundary flag |
| `dexmimic/telemetry/live` | Edge → Broker | QoS 0 | Throttled 6-DoF telemetry frame, latency, safety state |
| `dexmimic/devices/GLOVE-XIAO-01/alerts` | Edge → Broker | QoS 1 | Safety violations (`br_c_01_violation`), config/command rejections |
| `dexmimic/devices/GLOVE-XIAO-01/config/set` | Broker → Edge | QoS 1 | Safe runtime parameters (sampling rate, power mode, LiPo mAh) |
| `dexmimic/devices/GLOVE-XIAO-01/command` | Broker → Edge | QoS 1 | Non-control lifecycle (`sync_model`, `check_ota`, `reboot`, `factory_reset`) |

---

## Automated Tests & Live E2E Verification

```pwsh
# Backend lint, format & integration tests (against TimescaleDB dexmimic_test)
cd backend
uv run ruff check .
uv run ruff format --check .
uv run pytest -v

# IoT Edge lint, format & unit/gateway tests
cd ../iot/edge_client
uv run ruff check .
uv run ruff format --check .
uv run pytest -v

# Web Demo Client tests & TypeScript/Vite production build
cd ../web
npm run test -- --run
npm run build

# Live 5-service E2E verification (saves metrics & logs to ATRK/Lab4 & Lab5)
cd ..
uv run --project iot/edge_client python scripts/e2e_verify.py
```

---

## Repository Layout

- `backend/` — FastAPI + SQLAlchemy 2.0 (asyncpg) + Alembic + NumPy ML pipeline + X.509 PKI + GDPR + i18n
- `iot/edge_client/` — 50 Hz HIL glove/hand emulator, safety layer, offline SQLite spool, OTA manager, MQTT & HTTP gateway
- `web/` — React 19 + TypeScript + Vite 6 + Recharts SPA + Nginx reverse proxy config
- `docker/` — `init-dbs.sql` (`dexmimic` + `dexmimic_test`) and `mosquitto/mosquitto.conf`
- `scripts/e2e_verify.py` — Live 5-service end-to-end verification suite
- `diagrams/` — Native `.drawio` architecture, ER, DB schema, activity, and sequence diagrams
- `docs/openapi.yaml` — Exported OpenAPI 3.1 contract
