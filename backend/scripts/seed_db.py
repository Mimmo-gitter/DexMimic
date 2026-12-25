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
