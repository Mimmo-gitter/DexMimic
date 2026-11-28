from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def test_health_endpoint_and_timescaledb_hypertable(
    client: AsyncClient,
    clean_db: AsyncSession,
) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["timescaledb_version"] is not None
    assert "BR-C-01" in body["offline_control_boundary"]

    # Prove telemetry_samples is an actual TimescaleDB hypertable
    ht = await clean_db.execute(
        text(
            "SELECT hypertable_name, num_dimensions "
            "FROM timescaledb_information.hypertables "
            "WHERE hypertable_name = 'telemetry_samples'"
        )
    )
    row = ht.mappings().one_or_none()
    assert row is not None
    assert row["hypertable_name"] == "telemetry_samples"
    assert row["num_dimensions"] == 1

    # Prove read-only 3NF view session_replay_metrics exists
    vw = await clean_db.execute(
        text(
            "SELECT table_name FROM information_schema.views "
            "WHERE table_name = 'session_replay_metrics'"
        )
    )
    assert vw.scalar_one_or_none() == "session_replay_metrics"
