"""Idempotent hardware-accurate database seeder for DexMimic Lab 2."""

import asyncio
import hashlib
import math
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
    TelemetrySample,
    TranslationModel,
    User,
)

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
            s1 = DemonstrationSession(
                operator_id=user_map["operator"].id,
                glove_id=glove.id,
                hand_id=hand.id,
                calibration_id=cal_v2.id,
                model_id=model_map["v0.3"].id,
                title="Power Grasp — Training Episode #01",
                sampling_rate_hz=50,
                dataset_split="train",
                status="valid",
                exclusion_reason=None,
                started_at=t_base,
                ended_at=t_base + timedelta(seconds=12),
                notes="Smooth 6-DoF full-hand flexion and extension cycle.",
            )
            s2 = DemonstrationSession(
                operator_id=user_map["operator"].id,
                glove_id=glove.id,
                hand_id=hand.id,
                calibration_id=cal_v2.id,
                model_id=model_map["v0.3"].id,
                title="Precision Pinch — Held-Out Evaluation #01",
                sampling_rate_hz=50,
                dataset_split="held_out",
                status="valid",
                exclusion_reason=None,
                started_at=t_base + timedelta(minutes=5),
                ended_at=t_base + timedelta(minutes=5, seconds=10),
                notes="Thumb opposition + index flexion held-out test episode.",
            )
            s3 = DemonstrationSession(
                operator_id=user_map["operator"].id,
                glove_id=glove.id,
                hand_id=hand.id,
                calibration_id=cal_v2.id,
                model_id=model_map["v0.3"].id,
                title="Missed Grasp — Overcurrent & Fallback Trial",
                sampling_rate_hz=50,
                dataset_split="unassigned",
                status="failed_excluded",
                exclusion_reason="operator_flagged",
                started_at=t_base + timedelta(minutes=10),
                ended_at=t_base + timedelta(minutes=10, seconds=6),
                notes="Flagged Failed in Android app after contact halt and 80 ms runtime stall.",
            )
            db.add_all([s1, s2, s3])
            await db.flush()

            # Generate realistic 6-DoF sinusoidal curl telemetry frames into hypertable
            telemetry_rows: list[dict[str, object]] = []
            for sess, n_frames, err_bias in ((s1, 60, 3.2), (s2, 40, 4.1), (s3, 25, 7.5)):
                for step in range(n_frames):
                    ts = sess.started_at + timedelta(milliseconds=step * 100)
                    phase = 0.5 * (1.0 - math.cos(2.0 * math.pi * step / max(n_frames - 1, 1)))
                    for cid in range(1, 7):
                        ch_scale = 0.85 + 0.03 * cid
                        norm = round(min(1.0, max(0.0, phase * ch_scale)), 4)
                        adc_raw = int(14140 + norm * (20480 - 14140))
                        target_deg = round(norm * 78.0, 2)
                        lag = err_bias * (0.7 + 0.1 * cid) * (0.5 + 0.5 * phase)
                        actual_deg = round(max(0.0, target_deg - lag), 2)
                        current_ma = round(95.0 + norm * 240.0 + cid * 8.0, 1)
                        load_pct = round(10.0 + norm * 35.0, 1)
                        telemetry_rows.append(
                            {
                                "recorded_at": ts,
                                "session_id": sess.id,
                                "channel_id": cid,
                                "glove_adc_raw": adc_raw,
                                "glove_calibrated_norm": norm,
                                "target_angle_deg": target_deg,
                                "actual_angle_deg": actual_deg,
                                "servo_current_ma": current_ma,
                                "servo_load_pct": load_pct,
                            }
                        )
            await db.execute(insert(TelemetrySample), telemetry_rows)

            # Sample discrete safety & fallback events (BR-A-01, BR-A-02)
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

            # Optional read-only episode summary (MF-10)
            db.add(
                EpisodeSummary(
                    session_id=s1.id,
                    llm_provider="stub_offline",
                    llm_model_name="dexmimic-stub-v1",
                    summary_text=(
                        "Episode 'Power Grasp — Training Episode #01' (12.0s, status=valid) "
                        "demonstrated smooth 6-DoF flexion tracking with low replay error and "
                        "zero safety halts or fallback intervals."
                    ),
                    generated_by=user_map["researcher"].id,
                )
            )

        await db.commit()
    print("[seed_db] DexMimic database seeded successfully (idempotent).")


if __name__ == "__main__":
    asyncio.run(seed_database())
