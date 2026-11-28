from typing import Any

from httpx import AsyncClient


async def test_register_login_and_me_flow(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "new.operator@dexmimic.io",
            "full_name": "New Operator",
            "password": "SecurePassword123!",
        },
    )
    assert reg.status_code == 201
    user_data = reg.json()
    assert user_data["role"]["name"] == "operator"

    # Duplicate email fails with 409 Conflict
    dup = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "new.operator@dexmimic.io",
            "full_name": "Duplicate",
            "password": "SecurePassword123!",
        },
    )
    assert dup.status_code == 409

    # Bad password fails with 401
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "new.operator@dexmimic.io", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Valid login returns JWT Bearer token
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "new.operator@dexmimic.io", "password": "SecurePassword123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    assert login.json()["role"] == "operator"

    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "new.operator@dexmimic.io"


async def test_users_crud_and_rbac_enforcement(client: AsyncClient, actors: dict[str, Any]) -> None:
    op_h = actors["headers"]["operator"]
    mnt_h = actors["headers"]["maintainer"]

    # Operator is blocked from listing or creating users
    assert (await client.get("/api/v1/users", headers=op_h)).status_code == 403
    assert (
        await client.post(
            "/api/v1/users",
            headers=op_h,
            json={
                "email": "blocked@dexmimic.io",
                "full_name": "Blocked",
                "password": "Password123!",
                "role_name": "researcher",
            },
        )
    ).status_code == 403

    # Any authenticated role can read roles
    roles_resp = await client.get("/api/v1/roles", headers=op_h)
    assert roles_resp.status_code == 200
    assert {r["name"] for r in roles_resp.json()} == {"operator", "researcher", "maintainer"}

    # Maintainer performs full CRUD on users
    created = await client.post(
        "/api/v1/users",
        headers=mnt_h,
        json={
            "email": "created.res@dexmimic.io",
            "full_name": "Created Researcher",
            "password": "Password123!",
            "role_name": "researcher",
        },
    )
    assert created.status_code == 201
    uid = created.json()["id"]

    fetched = await client.get(f"/api/v1/users/{uid}", headers=mnt_h)
    assert fetched.status_code == 200
    assert fetched.json()["role"]["name"] == "researcher"

    patched = await client.patch(
        f"/api/v1/users/{uid}",
        headers=mnt_h,
        json={"full_name": "Updated Researcher", "is_active": False},
    )
    assert patched.status_code == 200
    assert patched.json()["full_name"] == "Updated Researcher"
    assert patched.json()["is_active"] is False

    deleted = await client.delete(f"/api/v1/users/{uid}", headers=mnt_h)
    assert deleted.status_code == 204
    assert (await client.get(f"/api/v1/users/{uid}", headers=mnt_h)).status_code == 404
