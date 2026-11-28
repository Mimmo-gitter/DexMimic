# DexMimic — Server Architecture & Database Normalization Proof (Lab 2)

## 1. Architectural Decisions

### 1.1 Layered Server Architecture
The DexMimic backend follows a four-layer clean architecture built with **Python 3.12**, **FastAPI**, **SQLAlchemy 2.0 (async via `asyncpg`)**, **Alembic**, and **PostgreSQL 16 + TimescaleDB**:

1. **HTTP / Presentation Layer (`app/api/v1/` + `app/schemas/`):** Exposes versioned REST endpoints (`/api/v1/...`), validates payloads via Pydantic v2 DTOs, enforces JWT Bearer authentication and role-based access control (`operator`, `researcher`, `maintainer`), and automatically emits an OpenAPI 3.1 contract (`docs/openapi.yaml`).
2. **Service & Adapter Layer (`app/services/`):** Encapsulates domain rules from VNS v1.1 (`BR-COMP-01` replay error math, `BR-I-01` session exclusion, `BR-I-02` candidate vs. baseline release gate, `MF-2` calibration drift diff) and defines `Protocol` adapters (`ModelTrainerProtocol`, `EpisodeSummarizerProtocol`) that serve deterministic stubs in Lab 2 and swap cleanly to real ML training (Lab 3) and LLM SDK clients (Lab 3).
3. **ORM / Data Access Layer (`app/repositories/` + `app/models/`):** Implements typed async CRUD operations over SQLAlchemy 2.0 `Mapped` ORM classes, bulk ingestion into the `telemetry_samples` TimescaleDB hypertable, and PostgreSQL analytical aggregations (`percentile_cont`, `session_replay_metrics` view).
4. **Persistence Layer (`PostgreSQL 16 + TimescaleDB`):** Enforces relational integrity via foreign keys (`RESTRICT`/`CASCADE`), domain `CHECK` constraints, partial unique indexes, and time-partitioned hypertable chunks (`INTERVAL '7 days'`).

### 1.2 Offline Control Boundary (`BR-C-01`)
Real-time 6-DoF motion reproduction runs locally over ESP-NOW/BLE between the `Seeed XIAO ESP32C3` wearable glove, the local edge inference runtime, and the `Waveshare ESP32-S3` robotic hand controller. Because internet latency violates real-time safety budgets, this server intentionally provides **zero live motor-command endpoints**; it handles only asynchronous uploads, analytics, model lifecycle management, and read-only episode summaries (`MF-10`).

---

## 2. Database Normalization Proof (1NF → 2NF → 3NF)

### 2.1 First Normal Form (1NF) — Atomic Values & Zero Repeating Groups
- **Unnormalized anti-pattern avoided:** Storing 6-DoF telemetry or calibrations as repeating columns (`ch1_adc`, `ch2_adc`, ..., `ch6_adc`) or nested `JSONB`/array blobs would violate 1NF atomicity and require breaking DDL migrations when expanding from 6 active channels to 8 channels in Release 2 (VNS Sec. 3.2).
- **1NF Resolution:**
  - Every table has an explicit primary key and exclusively atomic scalar attributes (no repeating column groups, no arrays, no `JSONB`).
  - Per-channel calibration parameters are decomposed into `calibration_channel_params(calibration_id, channel_id, ...)`.
  - Per-channel telemetry readings are decomposed into the TimescaleDB hypertable `telemetry_samples(recorded_at, session_id, channel_id, ...)`, referencing the normalized lookup table `dof_channels(id, code, display_name, anatomical_joint, adc_i2c_address, adc_pin, is_active)`.

### 2.2 Second Normal Form (2NF) — Elimination of Partial Dependencies
Two tables have composite primary keys, and both are verified free of partial dependencies:
1. **`calibration_channel_params` — PK `(calibration_id, channel_id)`:**
   - Every non-key attribute (`flat_adc_raw`, `bent_adc_raw`, `min_angle_deg`, `max_angle_deg`, `smoothing_alpha`) depends on *both* the specific calibration snapshot (`calibration_id`) AND the specific finger channel (`channel_id`).
   - Snapshot-level attributes (`operator_id`, `glove_id`, `profile_name`, `calibration_version`, `calibrated_at`) live strictly in `calibration_profiles(id)`.
   - Hardware pin mappings (`adc_i2c_address`, `adc_pin`, `anatomical_joint`) live strictly in `dof_channels(id)`.
2. **`telemetry_samples` — PK `(recorded_at, session_id, channel_id)`:**
   - Every non-key column (`glove_adc_raw`, `glove_calibrated_norm`, `target_angle_deg`, `actual_angle_deg`, `servo_current_ma`, `servo_load_pct`) is a measurement of one specific DoF channel (`channel_id`) inside one session (`session_id`) at one instant (`recorded_at`).
   - Session-wide discrete anomalies (`fallback_interval`, `wireless_drop`) that do not depend on every `(recorded_at, channel_id)` sample are extracted into `session_events(id, session_id, channel_id, event_type, occurred_at, resolved_at, ...)`.
   - Session metadata (`operator_id`, `glove_id`, `hand_id`, `calibration_id`, `model_id`, `status`) resides strictly in `demonstration_sessions(id)`.

### 2.3 Third Normal Form (3NF) — Elimination of Transitive & Derived Dependencies
Every non-key attribute depends *only* on its table's primary key ("the key, the whole key, and nothing but the key"):
- **Role metadata extracted:** `users.role_id -> roles.id` removes the transitive dependency `user_id -> role_name -> role_description`.
- **Hardware subtype separation:** Splitting `glove_devices` (ESP32-C3 + ADS1115 divider constants) and `hand_devices` (ESP32-S3 + Feetech/Dynamixel safety limit mirror) eliminates sparse NULL subtype attributes and guarantees type-safe foreign keys.
- **No transitive I2C address dependency:** `dof_channels` stores `(adc_i2c_address, adc_pin)` without a redundant `adc_module` text column (which would transitively depend on `adc_i2c_address`).
- **Optional 1:0..1 summary isolation:** `episode_summaries(session_id UNIQUE)` isolates optional LLM prose (`MF-10`) from `demonstration_sessions`.
- **Zero derived-attribute denormalization:**
  - ADC voltage $V_{\text{AIN}} = \text{adc\_raw} \cdot \frac{\text{adc\_gain\_fs\_volts}}{32768}$ and recovered resistance $R_{\text{flex}} = R_{\text{pullup}} \cdot \frac{V_{\text{AIN}}}{V_{\text{DD}} - V_{\text{AIN}}}$ (Assembly Guide Sec. 2.2) are derived dynamically from `glove_devices` + raw ADC counts.
  - Instantaneous replay error $E_{\text{replay}}(t) = |\theta_{\text{target}}(t) - \theta_{\text{hand}}(t)|$ (`BR-COMP-01`), session duration (`ended_at - started_at`), and per-session aggregates (`mean_replay_error_deg`, `max_replay_error_deg`) are computed via SQL queries and the read-only `session_replay_metrics` view rather than stored redundantly in base tables.

---

## 3. TimescaleDB Hypertable Design Rationale

- `telemetry_samples` is converted into a TimescaleDB hypertable partitioned by `recorded_at` (`chunk_time_interval = INTERVAL '7 days'`).
- TimescaleDB enforces that any primary key on a hypertable includes the partitioning column (`recorded_at`), resulting in `PRIMARY KEY (recorded_at, session_id, channel_id)`.
- Because TimescaleDB permits foreign keys *from* a hypertable to regular PostgreSQL tables (`session_id -> demonstration_sessions(id)`, `channel_id -> dof_channels(id)`) while disallowing foreign keys *targeting* a hypertable, keeping all discrete annotations in `session_events` and `episode_summaries` referencing `demonstration_sessions(id)` ensures 100% referential integrity without architectural compromises.
