"""FastAPI + WebSocket local edge gateway on port 8090 (`/edge/*`)."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ScenarioName = Literal[
    "power_grasp",
    "precision_pinch",
    "tripod_grip",
    "contact_overload",
    "wireless_drop",
    "model_stall_80ms",
    "sensor_open_circuit",
    "sensor_short_fault",
    "angle_clamp_test",
    "remote_cmd_attack_brc01",
    "clear_faults",
]


class ConfigPatchRequest(BaseModel):
    wifi_ssid: str | None = Field(default=None, min_length=1, max_length=64)
    api_base_url: str | None = Field(default=None, min_length=1, max_length=256)
    api_email: str | None = Field(default=None, min_length=3, max_length=160)
    api_password: str | None = Field(default=None, min_length=1, max_length=160)
    mqtt_host: str | None = Field(default=None, min_length=1, max_length=128)
    mqtt_port: int | None = Field(default=None, ge=1, le=65535)
    mqtt_publish_interval_ms: int | None = Field(default=None, ge=20, le=10000)
    sampling_rate_hz: int | None = Field(default=None, ge=1, le=860)
    ema_alpha: float | None = Field(default=None, gt=0.0, le=1.0)
    translator_mode: Literal["auto", "baseline", "learned"] | None = None
    power_mode: Literal["option_a_usbc", "option_b_lipo"] | None = None
    lipo_capacity_mah: int | None = Field(default=None, ge=100, le=5000)
    tx_interval_ms: int | None = Field(default=None, ge=5, le=1000)
    latency_budget_ms: float | None = Field(default=None, gt=0.0, le=500.0)


class CalibrationCaptureRequest(BaseModel):
    pose: Literal["flat", "bent"] = "flat"
    sample_count: int = Field(default=10, ge=1, le=100)


class CalibrationSweepRequest(BaseModel):
    duration_s: float = Field(default=5.0, ge=0.5, le=30.0)
    save_to_backend: bool = True
    profile_name: str | None = Field(default=None, min_length=2, max_length=160)


class CalibrationApplyRequest(BaseModel):
    calibration_id: str = Field(..., min_length=1, max_length=64)


class SessionStartRequest(BaseModel):
    title: str = Field(default="Live Edge Demonstration", min_length=2, max_length=160)
    notes: str | None = None


class SessionStopRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=160)
    mark_failed: bool = False
    exclusion_reason: (
        Literal["operator_flagged", "replay_error_exceeded", "hardware_fault"] | None
    ) = None
    notes: str | None = None


class OtaApplyRequest(BaseModel):
    target: Literal["glove_esp32c3", "hand_esp32s3"] | None = None
    version: str | None = None


class ScenarioRequest(BaseModel):
    scenario: ScenarioName
    channel_id: int | None = Field(default=3, ge=1, le=6)


def create_gateway_app(runtime: Any, lifespan: Any = None) -> FastAPI:
    """Create FastAPI gateway bound to an EdgeRuntime instance."""
    app = FastAPI(
        title="DexMimic IoT Edge Gateway",
        version="0.4.0",
        description=(
            "Local HIL monitoring, configuration, calibration, recording, sync, and OTA gateway. "
            "Strictly non-actuating per BR-C-01."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.runtime = runtime

    @app.get("/health", tags=["Health"])
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "dexmimic-iot-edge",
            "version": "0.4.0",
            "device_code": runtime.config_manager.config.device_code,
            "control_boundary": "BR-C-01_OFFLINE_ONLY",
        }

    @app.get("/edge/status", tags=["Status"])
    async def edge_status() -> dict[str, Any]:
        return await runtime.get_status()

    @app.get("/edge/telemetry/latest", tags=["Telemetry"])
    async def latest_telemetry() -> dict[str, Any]:
        return runtime.get_latest_telemetry()

    @app.websocket("/edge/ws/telemetry")
    async def ws_telemetry(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            while True:
                await websocket.send_json(runtime.get_latest_telemetry())
                await asyncio.sleep(0.033)
        except WebSocketDisconnect:
            return
        except Exception:
            return

    @app.get("/edge/config", tags=["Config"])
    async def get_config() -> dict[str, Any]:
        return runtime.config_manager.config.to_public_dict()

    @app.patch("/edge/config", tags=["Config"])
    async def patch_config(payload: ConfigPatchRequest) -> dict[str, Any]:
        updates = payload.model_dump(exclude_unset=True, exclude_none=True)
        try:
            updated = runtime.apply_config_update(updates)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
            ) from exc
        return updated.to_public_dict()

    @app.post("/edge/calibration/capture", tags=["Calibration"])
    async def capture_calibration(
        payload: CalibrationCaptureRequest = CalibrationCaptureRequest(),
    ) -> dict[str, Any]:
        try:
            return await runtime.capture_calibration_snapshot(
                pose=payload.pose, sample_count=payload.sample_count
            )
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
            ) from exc

    @app.post("/edge/calibration/sweep", tags=["Calibration"])
    async def sweep_calibration(
        payload: CalibrationSweepRequest = CalibrationSweepRequest(),
    ) -> dict[str, Any]:
        try:
            return await runtime.run_calibration_sweep(
                duration_s=payload.duration_s,
                save_to_backend=payload.save_to_backend,
                profile_name=payload.profile_name,
            )
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
            ) from exc

    @app.post("/edge/calibration/apply", tags=["Calibration"])
    async def apply_calibration(payload: CalibrationApplyRequest) -> dict[str, Any]:
        try:
            return await runtime.apply_calibration_profile(payload.calibration_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to apply calibration profile: {exc}",
            ) from exc

    @app.post("/edge/sessions/start", tags=["Sessions"])
    async def start_session(payload: SessionStartRequest) -> dict[str, Any]:
        try:
            return runtime.start_recording(title=payload.title, notes=payload.notes)
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @app.post("/edge/sessions/stop", tags=["Sessions"])
    async def stop_session(
        payload: SessionStopRequest = SessionStopRequest(),
    ) -> dict[str, Any]:
        try:
            return await runtime.stop_recording(
                title=payload.title,
                mark_failed=payload.mark_failed,
                exclusion_reason=payload.exclusion_reason,
                notes=payload.notes,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    @app.post("/edge/sync/model", tags=["Sync"])
    async def sync_model() -> dict[str, Any]:
        try:
            return await runtime.sync_model_and_calibration()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Backend sync failed: {exc}",
            ) from exc

    @app.post("/edge/sync/flush", tags=["Sync"])
    async def flush_offline_queue() -> dict[str, Any]:
        return await runtime.flush_offline_queue()

    @app.post("/edge/ota/check", tags=["OTA"])
    async def ota_check() -> dict[str, Any]:
        try:
            return await runtime.check_ota()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"OTA check failed: {exc}",
            ) from exc

    @app.post("/edge/ota/apply", tags=["OTA"])
    async def ota_apply(payload: OtaApplyRequest = OtaApplyRequest()) -> dict[str, Any]:
        try:
            return await runtime.apply_ota(target=payload.target, version=payload.version)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"OTA apply failed: {exc}",
            ) from exc

    @app.post("/edge/reboot", tags=["Lifecycle"])
    async def reboot() -> dict[str, Any]:
        return runtime.reboot()

    @app.post("/edge/factory-reset", tags=["Lifecycle"])
    async def factory_reset() -> dict[str, Any]:
        return runtime.factory_reset()

    @app.post("/edge/simulate/scenario", tags=["Simulation"])
    async def simulate_scenario(payload: ScenarioRequest) -> dict[str, Any]:
        return runtime.trigger_scenario(payload.scenario, channel_id=payload.channel_id)

    return app
