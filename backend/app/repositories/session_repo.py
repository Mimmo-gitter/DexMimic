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
