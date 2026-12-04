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
