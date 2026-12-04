# DexMimic REST API Specification (v0.3.0)

Machine-readable OpenAPI 3.1 schema: [`docs/openapi.yaml`](./openapi.yaml)  
Interactive documentation (when server is running): `http://localhost:8000/docs` (Swagger UI) and `http://localhost:8000/redoc` (ReDoc).

---

## 1. API Design Rationale (REST vs. GraphQL vs. gRPC)

Per **DexMimic VNS Section 4.3**, the backend exposes a **RESTful Web API** over HTTP/JSON:
- **Resource-oriented domain model:** Hardware devices, calibrations, demonstration sessions, telemetry slices, models, evaluations, and summaries map naturally onto hierarchical REST resources (`/api/v1/sessions/{id}/telemetry`, `/api/v1/models/active`).
- **Heterogeneous clients:** Easily consumed by the Kotlin Android app (Retrofit/OkHttp), edge synchronization scripts (Lab 4), analytics dashboards, and standard HTTP testing tools (`curl`, `httpx`, Swagger UI) without Protobuf codegen (gRPC) or query-planner overhead (GraphQL).
- **Strict Offline Control Boundary (`BR-C-01`):** No live servo-command endpoints exist in this API; real-time motor control runs exclusively offline on the ESP32-C3 / ESP32-S3 edge hardware.

---

## 2. Authentication & RBAC

Protected endpoints require an `Authorization: Bearer <jwt_token>` header obtained from `POST /api/v1/auth/login`.

| Role | Stakeholder (VNS Sec. 4.1) | Permissions |
|---|---|---|
| `operator` | Glove Operators (Demonstrators) | Own calibrations, upload sessions & telemetry, flag own failed sessions (`BR-I-01`), read hardware/models |
| `researcher` | Robotics Researchers & ML Engineers | Full catalogue & replay-error analytics, manage models/evaluations/summaries, trigger training seam |
| `maintainer` | System Builders & Lab Maintainers | Full access including user/role management, ESP32-C3 glove & ESP32-S3 hand registry, DoF channel config |

### Standard Error Responses

| HTTP Status | Meaning | Example Body |
|---|---|---|
| `400 Bad Request` | Business precondition failed (e.g., comparing calibrations from different gloves) | `{"detail": "..."}` |
| `401 Unauthorized` | Missing, expired, or invalid JWT / credentials | `{"detail": "Invalid email or password."}` |
| `403 Forbidden` | Authenticated role lacks required permission | `{"detail": "Role 'operator' is not authorized..."}` |
| `404 Not Found` | Resource ID does not exist | `{"detail": "Session not found."}` |
| `409 Conflict` | Unique or FK `RESTRICT` violation (e.g., duplicate `device_code` or deleting referenced calibration) | `{"detail": "Database integrity conflict: ..."}` |
| `422 Unprocessable Entity` | Pydantic validation or PostgreSQL `CHECK` constraint failure | `{"detail": [...]}` |

---

## 3. Complete Endpoint Reference

### 3.1 System & Authentication

| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/health` | Public | Liveness probe + PostgreSQL & TimescaleDB extension version |
| `POST` | `/api/v1/auth/register` | Public | Register a new `operator` user (Argon2id hash) |
| `POST` | `/api/v1/auth/login` | Public | Authenticate email + password → JWT Bearer token |
| `GET` | `/api/v1/auth/me` | Any | Return authenticated user profile & role |

### 3.2 Users & Roles

| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/api/v1/roles` | Any | List stakeholder roles (`operator`, `researcher`, `maintainer`) |
| `GET` | `/api/v1/users` | `maintainer` | Paginated user list (`limit`, `offset`) |
| `POST` | `/api/v1/users` | `maintainer` | Create user with assigned role |
| `GET` | `/api/v1/users/{user_id}` | `maintainer` or self | Fetch user profile by UUID |
| `PATCH` | `/api/v1/users/{user_id}` | `maintainer` | Update full name, role, password, or active flag |
| `DELETE` | `/api/v1/users/{user_id}` | `maintainer` | Delete user account (cannot self-delete) |

### 3.3 Hardware Registry & DoF Channels

| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/api/v1/gloves` | Any | List registered ESP32-C3 sensor gloves & divider specs |
| `POST` | `/api/v1/gloves` | `maintainer` | Register sensor glove (validates ADS1115 gain/rate & fault bounds) |
| `GET` | `/api/v1/gloves/{glove_id}` | Any | Get glove electrical & firmware details |
| `PATCH` | `/api/v1/gloves/{glove_id}` | `maintainer` | Update firmware version, power mode, or divider parameters |
| `DELETE` | `/api/v1/gloves/{glove_id}` | `maintainer` | Delete unreferenced glove |
| `GET` | `/api/v1/hands` | Any | List registered ESP32-S3 robotic hands |
| `POST` | `/api/v1/hands` | `maintainer` | Register robotic hand & safety limit metadata mirror |
| `GET` | `/api/v1/hands/{hand_id}` | Any | Get robotic hand specifications |
| `PATCH` | `/api/v1/hands/{hand_id}` | `maintainer` | Update robotic hand metadata |
| `DELETE` | `/api/v1/hands/{hand_id}` | `maintainer` | Delete unreferenced robotic hand |
| `GET` | `/api/v1/dof-channels` | Any | List 6 active + 2 spare ADS1115 DoF channel mappings (`?active_only=true`) |
| `GET` | `/api/v1/dof-channels/{channel_id}` | Any | Get single DoF channel mapping |
| `PATCH` | `/api/v1/dof-channels/{channel_id}` | `maintainer` | Update channel display name/joint or activate spare channels for 8-DoF |

### 3.4 Calibrations (`MF-2`)

| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/api/v1/calibrations` | Any | List calibration profiles (`?operator_id=&glove_id=`) with derived $V$ and $R_{\text{flex}}$ |
| `POST` | `/api/v1/calibrations` | Any | Create auto-versioned calibration profile with per-channel `flat_adc_raw` / `bent_adc_raw` |
| `GET` | `/api/v1/calibrations/compare` | Any | Longitudinal drift diff between `?base_id=&target_id=` on the same glove |
| `GET` | `/api/v1/calibrations/{calibration_id}` | Any | Get single calibration profile with Ohm's law voltage & resistance metrics |
| `PATCH` | `/api/v1/calibrations/{calibration_id}` | Owner / `maintainer` | Update notes or replace channel calibration points |
| `DELETE` | `/api/v1/calibrations/{calibration_id}` | Owner / `maintainer` | Delete unreferenced calibration profile |

### 3.5 Demonstration Sessions, Telemetry Hypertable, Events & Summaries

| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/api/v1/sessions` | Any | Browse catalogue (`status`, `dataset_split`, `operator_id`, `model_id`, `glove_id`, `hand_id`) |
| `POST` | `/api/v1/sessions` | Any | Create demonstration session linked to glove, hand, calibration, and model (`BR-F-01`) |
| `GET` | `/api/v1/sessions/{session_id}` | Any | Detailed session view with computed replay metrics, events, and optional summary |
| `PATCH` | `/api/v1/sessions/{session_id}` | Owner / `researcher` / `maintainer` | Update metadata, `dataset_split`, or flag/unflag `failed_excluded` (`BR-I-01`) |
| `DELETE` | `/api/v1/sessions/{session_id}` | Owner / `researcher` / `maintainer` | Delete session (cascades telemetry, events, summary) |
| `POST` | `/api/v1/sessions/auto-split` | `researcher` / `maintainer` | Deterministically split unassigned `valid` sessions into `train` / `held_out` (skips `failed_excluded`) |
| `POST` | `/api/v1/sessions/{session_id}/telemetry` | Any | Bulk ingest synchronized 6-DoF samples into TimescaleDB hypertable (auto-logs fault/clamp/overcurrent events & `BR-I-01`) |
| `GET` | `/api/v1/sessions/{session_id}/telemetry` | Any | Query time-series samples (`channel_id`, `from_ts`, `to_ts`, `limit`, `offset`) with $V$, $R_{\text{flex}}$, $E_{\text{replay}}(t)$ |
| `GET` | `/api/v1/sessions/{session_id}/replay-error` | Any | Overall & per-DoF mean/max/p95 replay error analytics (`BR-COMP-01`, `MF-9`) |
| `GET` | `/api/v1/sessions/{session_id}/events` | Any | List safety, fallback, and sensor fault events (`BR-A-01`, `BR-A-02`) |
| `POST` | `/api/v1/sessions/{session_id}/events` | Any | Log a discrete session event |
| `DELETE` | `/api/v1/sessions/{session_id}/events/{event_id}` | `researcher` / `maintainer` | Delete a session event |
| `POST` | `/api/v1/sessions/{session_id}/summary` | `researcher` / `maintainer` | Create or auto-generate read-only plain-text episode summary (`MF-10`) |
| `GET` | `/api/v1/sessions/{session_id}/summary` | Any | Get episode summary for a session |
| `PUT` | `/api/v1/sessions/{session_id}/summary` | `researcher` / `maintainer` | Update episode summary text/provider |
| `DELETE` | `/api/v1/sessions/{session_id}/summary` | `researcher` / `maintainer` | Delete episode summary |

### 3.6 Translation Models & Evaluations (`MF-8`, `BR-I-02`)

| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/api/v1/models` | Any | List models (`status`, `model_kind`, `is_active`) |
| `GET` | `/api/v1/models/active` | Any | Fetch currently active released model manifest (Lab 4 edge sync) |
| `POST` | `/api/v1/models` | `researcher` / `maintainer` | Register baseline or candidate learned model |
| `POST` | `/api/v1/models/train` | `researcher` / `maintainer` | Train 12-feature `[u(t), Δu(t)]` model (`ridge_poly2_6dof` / `mlp_6x32x6`) with k-fold CV λ selection |
| `POST` | `/api/v1/models/rollback` | `researcher` / `maintainer` | Roll back active translator to previous `released` version or `baseline-v1.0` |
| `GET` | `/api/v1/models/{model_id}` | Any | Get translation model by ID |
| `PATCH` | `/api/v1/models/{model_id}` | `researcher` / `maintainer` | Update status or transactionally activate a `released` model (`rejected` models blocked) |
| `GET` | `/api/v1/models/{model_id}/artifact` | Any | Download SHA-256 verified `json_weights` artifact (`X-Artifact-SHA256`) |
| `POST` | `/api/v1/models/{model_id}/predict-offline` | Any | Read-only offline pose sequence comparison vs. numerical baseline (`BR-C-01`) |
| `DELETE` | `/api/v1/models/{model_id}` | `researcher` / `maintainer` | Delete unreferenced translation model |
| `GET` | `/api/v1/evaluations` | Any | List held-out candidate vs. baseline evaluation records |
| `POST` | `/api/v1/evaluations/run` | `researcher` / `maintainer` | Run automated held-out evaluation vs. `NumericalBaselineTranslator` & enforce `BR-I-02` gate |
| `POST` | `/api/v1/evaluations` | `researcher` / `maintainer` | Record evaluation manually and enforce `BR-I-02` gate |

### 3.7 Analytics & Diagnostics (`MF-2`, `MF-9`)

| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/api/v1/analytics/overview` | Any | System-wide demonstration counts, exclusions, safety events & active model stats |
| `GET` | `/api/v1/analytics/gloves/{glove_id}/drift-trend` | Any | OLS linear regression of flex resistance drift ($\Omega$/day, %) & localized verdict |
| `GET` | `/api/v1/analytics/sessions/{session_id}/kinematics` | Any | Per-DoF MAE, RMSE, P95, Pearson $r$, phase lag, velocity/current margins & quality score $Q$ |
| `GET` | `/api/v1/analytics/sessions/{session_id}/timeseries` | Any | TimescaleDB `time_bucket` downsampled trajectory points |

### 3.8 Localization & Internationalization (`uk-UA` / `en-US`)

| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/api/v1/i18n/locale` | Any | Negotiated locale metadata (`UTF-8`, `ltr`/`rtl`), dual UTC/local time & unit conversions |
| `GET` / `PATCH` | `/api/v1/i18n/preferences` | Any | Read or update user's preferred locale, IANA timezone & measurement unit system |
| `POST` | `/api/v1/i18n/sort-preview` | Any | Locale-aware alphabetical collation (`uk-UA` `Г < Ґ < Д < Е < Є ... И < І < Ї` vs `en-US`) |

### 3.9 Administration, Backups, Export/Import, GDPR & X.509 PKI

| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` / `PATCH` | `/api/v1/admin/settings[/{key}]` | `maintainer` | Manage dynamic runtime thresholds & parameters with typed validation |
| `GET` | `/api/v1/admin/audit-logs` | `maintainer` | Query immutable chronological security & admin audit trail |
| `GET` | `/api/v1/admin/diagnostics` | `maintainer` | PostgreSQL version, TimescaleDB chunks & per-table size/row metrics |
| `POST` / `GET` / `DELETE` | `/api/v1/admin/backups[/{id}]` | `maintainer` | Create, list, download (`.json.gz`), verify SHA-256, restore (`dry_run`), or delete snapshots |
| `GET` / `POST` | `/api/v1/admin/export`, `/import` | `maintainer` | Export UTF-8 JSON/CSV (`exclude_failed`, `units`) & idempotent validated import |
| `GET` / `POST` | `/api/v1/admin/certificates/*` | `maintainer` | Issue X.509 v3 Root CA/TLS/ESP32 certs, verify signatures, rotate, revoke & download CRL |
| `POST` / `GET` | `/api/v1/gdpr/consent`, `/my-data`, `/erase-me` | Any | GDPR Art. 7 consent, Art. 15/20 data export & Art. 17 PII anonymization (`maintainer` endpoints also under `/admin/gdpr/users/{id}/*`) |
| `DELETE` | `/api/v1/models/{model_id}` | `researcher` / `maintainer` | Delete unreferenced model |
| `GET` | `/api/v1/evaluations` | Any | List held-out candidate vs. baseline evaluations (`?candidate_model_id=`) |
| `POST` | `/api/v1/evaluations` | `researcher` / `maintainer` | Record held-out evaluation and apply `BR-I-02` gate (`candidate <= baseline`) |
| `GET` | `/api/v1/evaluations/{evaluation_id}` | Any | Get evaluation by ID |
| `DELETE` | `/api/v1/evaluations/{evaluation_id}` | `researcher` / `maintainer` | Delete evaluation record |

---

## 4. Usage Examples (`curl` & JSON Payloads)

### 4.1 Login and Obtain JWT Bearer Token

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "researcher@dexmimic.io",
    "password": "Researcher123!"
  }'
```

**Response (`200 OK`):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 7200,
  "role": "researcher"
}
```

### 4.2 Create a Glove Calibration Profile (`MF-2`)

```bash
curl -X POST http://localhost:8000/api/v1/calibrations \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "glove_id": "<GLOVE_UUID>",
    "profile_name": "Afternoon Calibration",
    "channels": [
      { "channel_id": 1, "flat_adc_raw": 14042, "bent_adc_raw": 20412, "min_angle_deg": 0.0, "max_angle_deg": 80.0, "smoothing_alpha": 0.25 },
      { "channel_id": 2, "flat_adc_raw": 14110, "bent_adc_raw": 20500, "min_angle_deg": 0.0, "max_angle_deg": 80.0, "smoothing_alpha": 0.25 }
    ]
  }'
```

**Response (`201 Created` — excerpt showing Ohm's law enrichment):**
```json
{
  "id": "...",
  "calibration_version": 3,
  "channels": [
    {
      "channel_id": 1,
      "channel_code": "thumb_opposition",
      "flat_adc_raw": 14042,
      "bent_adc_raw": 20412,
      "flat_voltage_v": 1.7552,
      "bent_voltage_v": 2.5515,
      "flat_resistance_ohm": 25005.2,
      "bent_resistance_ohm": 75004.0,
      "flat_sensor_status": "ok",
      "bent_sensor_status": "ok"
    }
  ]
}
```

### 4.3 Bulk Ingest Synchronized 6-DoF Telemetry (`BR-F-01`)

```bash
curl -X POST http://localhost:8000/api/v1/sessions/<SESSION_UUID>/telemetry \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "samples": [
      {
        "recorded_at": "2026-11-25T11:00:01.000Z",
        "channel_id": 3,
        "glove_adc_raw": 17731,
        "glove_calibrated_norm": 0.52,
        "target_angle_deg": 62.0,
        "actual_angle_deg": 55.0,
        "servo_current_ma": 210.5,
        "servo_load_pct": 28.0
      }
    ]
  }'
```

**Response (`201 Created`):**
```json
{
  "session_id": "<SESSION_UUID>",
  "inserted_count": 1,
  "batch_mean_replay_error_deg": 7.0,
  "detected_fault_samples": 0,
  "auto_flagged_excluded": false
}
```

### 4.4 Retrieve Per-DoF Replay Error Analytics (`BR-COMP-01`)

```bash
curl -X GET http://localhost:8000/api/v1/sessions/<SESSION_UUID>/replay-error \
  -H "Authorization: Bearer $TOKEN"
```

**Response (`200 OK`):**
```json
{
  "session_id": "<SESSION_UUID>",
  "tolerance_deg": 10.0,
  "exceeds_tolerance": false,
  "total_samples": 360,
  "overall_mean_replay_error_deg": 2.512,
  "overall_max_replay_error_deg": 4.16,
  "per_channel": [
    {
      "channel_id": 1,
      "channel_code": "thumb_opposition",
      "sample_count": 60,
      "mean_replay_error_deg": 1.92,
      "max_replay_error_deg": 2.56,
      "p95_replay_error_deg": 2.5344
    }
  ]
}
```

### 4.5 Record Held-Out Evaluation (`BR-I-02`)

```bash
curl -X POST http://localhost:8000/api/v1/evaluations \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "candidate_model_id": "<CANDIDATE_UUID>",
    "baseline_model_id": "<BASELINE_UUID>",
    "held_out_session_count": 8,
    "candidate_mean_error_deg": 4.100,
    "baseline_mean_error_deg": 5.200,
    "notes": "Candidate outperformed baseline on held-out split."
  }'
```
