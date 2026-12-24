"""Tests for Lab 4 CORS configuration, app version bump, and OTA firmware release API."""

import hashlib
from typing import Any

from httpx import AsyncClient


async def test_health_version_bumped_to_0_4_0(client: AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["version"] == "0.4.0"


async def test_cors_preflight_and_exposed_headers(
    client: AsyncClient,
    actors: dict[str, Any],
) -> None:
    op_h = actors["headers"]["operator"]

    # Allowed Vite origin preflight
    preflight = await client.options(
        "/api/v1/firmware/releases",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert preflight.headers["access-control-allow-credentials"] == "true"
    assert "GET" in preflight.headers["access-control-allow-methods"]

    # Allowed port 3000 origin preflight on model active endpoint
    preflight_3000 = await client.options(
        "/api/v1/models/active",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert preflight_3000.status_code == 200
    assert preflight_3000.headers["access-control-allow-origin"] == "http://localhost:3000"

    # Disallowed origin must not be reflected
    disallowed = await client.options(
        "/api/v1/firmware/releases",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in disallowed.headers

    # GET exposes X-Artifact-SHA256, X-Firmware-SHA256, and Content-Disposition
    get_resp = await client.get(
        "/api/v1/firmware/releases",
        headers={**op_h, "Origin": "http://localhost:5173"},
    )
    assert get_resp.status_code == 200
    assert get_resp.headers["access-control-allow-origin"] == "http://localhost:5173"
    expose = {
        h.strip().lower() for h in get_resp.headers["access-control-expose-headers"].split(",")
    }
    assert {"x-artifact-sha256", "x-firmware-sha256", "content-disposition"}.issubset(expose)


async def test_firmware_releases_and_bundle_sha256_verification(
    client: AsyncClient,
    actors: dict[str, Any],
) -> None:
    # Requires authentication
    unauth_list = await client.get("/api/v1/firmware/releases")
    assert unauth_list.status_code == 401
    unauth_bundle = await client.get("/api/v1/firmware/releases/glove_esp32c3/1.2.0/bundle")
    assert unauth_bundle.status_code == 401

    op_h = actors["headers"]["operator"]
    res_h = actors["headers"]["researcher"]
    mnt_h = actors["headers"]["maintainer"]

    # Any authenticated stakeholder role can list firmware manifests
    for hdr in (op_h, res_h, mnt_h):
        resp = await client.get("/api/v1/firmware/releases", headers=hdr)
        assert resp.status_code == 200
        releases = resp.json()
        assert len(releases) == 2
        by_target = {r["target"]: r for r in releases}
        assert set(by_target.keys()) == {"glove_esp32c3", "hand_esp32s3"}

        for target, manifest in by_target.items():
            assert manifest["version"] == "1.2.0"
            assert manifest["min_weights_schema"] == "dexmimic.weights.v1"
            assert len(manifest["sha256"]) == 64
            assert manifest["size_bytes"] > 0
            assert manifest["changelog"]
            assert manifest["released_at"]
            assert "BR-C-01" in manifest["offline_control_boundary"]

            bundle = await client.get(
                f"/api/v1/firmware/releases/{target}/{manifest['version']}/bundle",
                headers=hdr,
            )
            assert bundle.status_code == 200
            raw = bundle.content
            actual_sha = hashlib.sha256(raw).hexdigest()
            assert bundle.headers["x-firmware-sha256"] == actual_sha
            assert manifest["sha256"] == actual_sha
            assert len(raw) == manifest["size_bytes"]
            assert f"{target}-{manifest['version']}.json" in bundle.headers["content-disposition"]

            body = bundle.json()
            assert body["target"] == target
            assert body["version"] == "1.2.0"
            assert body["min_weights_schema"] == "dexmimic.weights.v1"
            assert "BR-C-01" in body["safety_boundary"]

    # Unknown target or version returns 404
    bad_target = await client.get(
        "/api/v1/firmware/releases/unknown_board/1.2.0/bundle",
        headers=op_h,
    )
    assert bad_target.status_code == 404

    bad_version = await client.get(
        "/api/v1/firmware/releases/glove_esp32c3/9.9.9/bundle",
        headers=op_h,
    )
    assert bad_version.status_code == 404
