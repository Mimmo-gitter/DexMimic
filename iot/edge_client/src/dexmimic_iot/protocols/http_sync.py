"""Async HTTP synchronization client for the DexMimic FastAPI backend."""

from __future__ import annotations

import hashlib
from typing import Any

import httpx


class HttpSyncClient:
    """Handles JWT auth, model/calibration sync, session upload, and OTA downloads."""

    def __init__(
        self,
        *,
        base_url: str,
        email: str,
        password: str,
        device_code: str = "GLOVE-XIAO-01",
        hand_device_code: str = "HAND-S3-01",
        timeout_s: float = 15.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.email = email
        self.password = password
        self.device_code = device_code
        self.hand_device_code = hand_device_code
        self.timeout_s = timeout_s
        self._token: str | None = None
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=timeout_s)

        # Cached backend foreign keys for session creation
        self._glove_id: str | None = None
        self._hand_id: str | None = None
        self._calibration_id: str | None = None
        self._model_id: str | None = None

    def configure(
        self,
        *,
        base_url: str,
        email: str,
        password: str,
        device_code: str,
        hand_device_code: str,
    ) -> None:
        new_base = base_url.rstrip("/")
        if new_base != self.base_url or email != self.email or password != self.password:
            self.base_url = new_base
            self.email = email
            self.password = password
            self._token = None
            self._client = httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout_s)
        self.device_code = device_code
        self.hand_device_code = hand_device_code

    async def close(self) -> None:
        await self._client.aclose()

    async def login(self, *, force: bool = False) -> str:
        if self._token and not force:
            return self._token
        resp = await self._client.post(
            "/api/v1/auth/login",
            json={"email": self.email, "password": self.password},
        )
        resp.raise_for_status()
        data = resp.json()
        self._token = str(data["access_token"])
        return self._token

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        token = await self.login()
        headers = dict(kwargs.pop("headers", {}))
        headers["Authorization"] = f"Bearer {token}"
        resp = await self._client.request(method, path, headers=headers, **kwargs)
        if resp.status_code == 401:
            token = await self.login(force=True)
            headers["Authorization"] = f"Bearer {token}"
            resp = await self._client.request(method, path, headers=headers, **kwargs)
        resp.raise_for_status()
        return resp

    async def check_health(self) -> bool:
        try:
            resp = await self._client.get("/health", timeout=3.0)
            return resp.status_code == 200
        except Exception:
            return False

    async def fetch_hardware_ids(self) -> dict[str, str]:
        gloves = (await self._request("GET", "/api/v1/gloves")).json()
        hands = (await self._request("GET", "/api/v1/hands")).json()
        glove = next(
            (g for g in gloves if g.get("device_code") == self.device_code),
            gloves[0] if gloves else None,
        )
        hand = next(
            (h for h in hands if h.get("device_code") == self.hand_device_code),
            hands[0] if hands else None,
        )
        if glove is None or hand is None:
            raise RuntimeError("Backend hardware registry missing glove or hand device.")
        self._glove_id = str(glove["id"])
        self._hand_id = str(hand["id"])
        return {"glove_id": self._glove_id, "hand_id": self._hand_id}

    async def fetch_latest_calibration(self) -> dict[str, Any]:
        if self._glove_id is None:
            await self.fetch_hardware_ids()
        profiles = (
            await self._request("GET", "/api/v1/calibrations", params={"glove_id": self._glove_id})
        ).json()
        if not profiles:
            raise RuntimeError("No calibration profiles found for glove.")
        # Pick most recently calibrated profile (fall back to version on ties)
        latest = max(
            profiles,
            key=lambda p: (
                str(p.get("calibrated_at") or ""),
                int(p.get("calibration_version", 0)),
            ),
        )
        self._calibration_id = str(latest["id"])
        return latest

    async def fetch_calibration_by_id(self, calibration_id: str) -> dict[str, Any]:
        """Fetch a specific calibration profile by UUID and cache its ID for session uploads."""
        profile = (await self._request("GET", f"/api/v1/calibrations/{calibration_id}")).json()
        self._calibration_id = str(profile["id"])
        return profile

    async def create_calibration(
        self,
        *,
        profile_name: str,
        channels: list[dict[str, Any]],
        notes: str | None = None,
    ) -> dict[str, Any]:
        """Persist a new calibration profile on the backend and cache its ID."""
        if self._glove_id is None:
            await self.fetch_hardware_ids()
        payload = {
            "glove_id": self._glove_id,
            "profile_name": profile_name,
            "notes": notes,
            "channels": channels,
        }
        created = (await self._request("POST", "/api/v1/calibrations", json=payload)).json()
        self._calibration_id = str(created["id"])
        return created

    async def fetch_active_model_manifest(self) -> dict[str, Any]:
        manifest = (await self._request("GET", "/api/v1/models/active")).json()
        self._model_id = str(manifest["id"])
        return manifest

    async def download_model_artifact(self, model_id: str) -> tuple[bytes, str | None, str]:
        resp = await self._request("GET", f"/api/v1/models/{model_id}/artifact")
        raw = resp.content
        header_sha = resp.headers.get("X-Artifact-SHA256")
        computed = hashlib.sha256(raw).hexdigest()
        if header_sha and header_sha.lower() != computed.lower():
            raise ValueError(
                f"Downloaded model artifact SHA-256 mismatch: header={header_sha}, got={computed}."
            )
        cd = resp.headers.get("Content-Disposition", "")
        filename = f"{model_id}.json"
        if 'filename="' in cd:
            filename = cd.split('filename="', 1)[1].split('"', 1)[0]
        return raw, header_sha or computed, filename

    async def upload_session_bundle(self, bundle: dict[str, Any]) -> str:
        """Create session, bulk-upload telemetry in chunks, and post discrete session events."""
        if not (self._glove_id and self._hand_id):
            await self.fetch_hardware_ids()
        if not self._calibration_id:
            await self.fetch_latest_calibration()
        if not self._model_id:
            await self.fetch_active_model_manifest()

        session_payload = {
            "glove_id": self._glove_id,
            "hand_id": self._hand_id,
            "calibration_id": self._calibration_id,
            "model_id": self._model_id,
            "title": bundle["title"],
            "sampling_rate_hz": int(bundle.get("sampling_rate_hz", 50)),
            "dataset_split": "unassigned",
            "status": bundle.get("status", "valid"),
            "exclusion_reason": bundle.get("exclusion_reason"),
            "started_at": bundle["started_at"],
            "ended_at": bundle["ended_at"],
            "notes": bundle.get("notes"),
        }
        created = (await self._request("POST", "/api/v1/sessions", json=session_payload)).json()
        session_id = str(created["id"])

        samples: list[dict[str, Any]] = list(bundle.get("samples", []))
        chunk_size = 1000
        for idx in range(0, len(samples), chunk_size):
            chunk = samples[idx : idx + chunk_size]
            await self._request(
                "POST",
                f"/api/v1/sessions/{session_id}/telemetry",
                json={"samples": chunk},
            )

        for ev in bundle.get("events", []):
            await self._request("POST", f"/api/v1/sessions/{session_id}/events", json=ev)

        return session_id

    async def list_firmware_releases(self) -> list[dict[str, Any]]:
        return (await self._request("GET", "/api/v1/firmware/releases")).json()

    async def download_firmware_bundle(self, target: str, version: str) -> tuple[bytes, str | None]:
        resp = await self._request("GET", f"/api/v1/firmware/releases/{target}/{version}/bundle")
        return resp.content, resp.headers.get("X-Firmware-SHA256")

    async def try_report_firmware_versions(
        self,
        *,
        device_code: str,
        hand_device_code: str,
        glove_version: str,
        hand_version: str,
    ) -> bool:
        """Best-effort PATCH hardware firmware versions (requires maintainer role)."""
        try:
            if self._glove_id is None or self._hand_id is None:
                await self.fetch_hardware_ids()
            await self._request(
                "PATCH",
                f"/api/v1/gloves/{self._glove_id}",
                json={"firmware_version": glove_version},
            )
            await self._request(
                "PATCH",
                f"/api/v1/hands/{self._hand_id}",
                json={"firmware_version": hand_version},
            )
            return True
        except Exception:
            return False
