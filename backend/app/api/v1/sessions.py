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
