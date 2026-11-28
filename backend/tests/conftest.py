import os
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from alembic import command
from app.core.config import settings
from app.core.database import get_db
from app.core.security import hash_password
from app.main import app
from app.models.hardware import DofChannel
from app.models.user import Role, User
from scripts.seed_db import DOF_CHANNEL_SEEDS, ROLE_SEEDS

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def test_engine():
    """Run Alembic migrations against dexmimic_test and expose a session-scoped async engine."""
    os.environ["ALEMBIC_DATABASE_URL"] = settings.test_database_url
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(alembic_cfg, "head")

    engine = create_async_engine(settings.test_database_url, echo=False, pool_pre_ping=True)
    return engine


@pytest.fixture(scope="session")
def test_session_factory(test_engine):
    return async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@pytest.fixture(autouse=True)
async def clean_db(test_session_factory) -> AsyncGenerator[AsyncSession, None]:
    """Truncate mutable domain tables before each test and keep lookup tables seeded."""
    async with test_session_factory() as db:
        await db.execute(
            text(
                "TRUNCATE TABLE "
                "episode_summaries, model_evaluations, session_events, telemetry_samples, "
                "demonstration_sessions, translation_models, calibration_channel_params, "
                "calibration_profiles, hand_devices, glove_devices, users "
                "RESTART IDENTITY CASCADE;"
            )
        )
        # Ensure roles and dof_channels lookup tables exist
        for name, desc in ROLE_SEEDS:
            await db.execute(
                text(
                    "INSERT INTO roles (name, description) VALUES (:name, :desc) "
                    "ON CONFLICT (name) DO NOTHING"
                ),
                {"name": name, "desc": desc},
            )
        for cid, code, display_name, joint, i2c_addr, pin, active in DOF_CHANNEL_SEEDS:
            await db.execute(
                text(
                    "INSERT INTO dof_channels "
                    "(id, code, display_name, anatomical_joint, "
                    "adc_i2c_address, adc_pin, is_active) "
                    "VALUES (:id, :code, :display_name, :joint, :i2c, :pin, :active) "
                    "ON CONFLICT (id) DO UPDATE SET "
                    "display_name = EXCLUDED.display_name, "
                    "anatomical_joint = EXCLUDED.anatomical_joint, "
                    "is_active = EXCLUDED.is_active"
                ),
                {
                    "id": cid,
                    "code": code,
                    "display_name": display_name,
                    "joint": joint,
                    "i2c": i2c_addr,
                    "pin": pin,
                    "active": active,
                },
            )
        await db.commit()

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with test_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    async with test_session_factory() as session:
        yield session
    app.dependency_overrides.clear()


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def actors(client: AsyncClient, clean_db: AsyncSession) -> dict[str, Any]:
    """Seed one user per VNS stakeholder role and return their Bearer auth headers."""
    result = await clean_db.execute(text("SELECT id, name FROM roles"))
    role_ids = {row.name: row.id for row in result}

    creds = {
        "operator": ("op@dexmimic.io", "Test Operator", "OpPass123!"),
        "researcher": ("res@dexmimic.io", "Test Researcher", "ResPass123!"),
        "maintainer": ("mnt@dexmimic.io", "Test Maintainer", "MntPass123!"),
    }
    users: dict[str, User] = {}
    for role_name, (email, full_name, pwd) in creds.items():
        u = User(
            email=email,
            full_name=full_name,
            password_hash=hash_password(pwd),
            role_id=role_ids[role_name],
        )
        clean_db.add(u)
        users[role_name] = u
    await clean_db.commit()

    headers: dict[str, dict[str, str]] = {}
    for role_name, (email, _, pwd) in creds.items():
        resp = await client.post("/api/v1/auth/login", json={"email": email, "password": pwd})
        assert resp.status_code == 200, resp.text
        token = resp.json()["access_token"]
        headers[role_name] = {"Authorization": f"Bearer {token}"}

    # Verify lookup models work via ORM too
    assert await clean_db.get(DofChannel, 1) is not None
    assert await clean_db.get(Role, role_ids["operator"]) is not None
    return {"headers": headers, "users": users}
