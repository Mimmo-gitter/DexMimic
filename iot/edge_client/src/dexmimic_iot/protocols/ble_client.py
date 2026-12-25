"""Windows-native / cross-platform BLE GATT client for Seeed XIAO ESP32C3 glove.

Matches exact UUIDs & 24-byte LE GlovePacketV1 contract in:
- `iot/firmware/common/dexmimic_protocol.h`
- `iot/firmware/glove_esp32c3_arduino/glove_esp32c3_arduino.ino`
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import threading
import time
from typing import Any

from bleak import BleakClient, BleakScanner

from dexmimic_iot.glove_node import GlovePacketV1

logger = logging.getLogger(__name__)

BLE_DEFAULT_DEVICE_NAME = "DexMimic-Glove-C3"
BLE_SERVICE_UUID = "d3a10001-5b4f-4d1c-9e2a-8f0b1c2d3e00"
BLE_CHAR_TELEMETRY_UUID = "d3a10002-5b4f-4d1c-9e2a-8f0b1c2d3e00"
BLE_CHAR_CALIBRATION_UUID = "d3a10003-5b4f-4d1c-9e2a-8f0b1c2d3e00"
BLE_CHAR_CONFIG_UUID = "d3a10004-5b4f-4d1c-9e2a-8f0b1c2d3e00"
BLE_CHAR_COMMAND_UUID = "d3a10005-5b4f-4d1c-9e2a-8f0b1c2d3e00"


class BleGloveTransport:
    """Async BLE client streaming 24-byte GlovePacketV1 notifications with auto-reconnect."""

    def __init__(
        self,
        *,
        device_name: str = BLE_DEFAULT_DEVICE_NAME,
        address: str | None = None,
        scan_timeout_s: float = 5.0,
        reconnect_delay_s: float = 2.0,
    ) -> None:
        self.device_name = device_name
        self.address = address
        self.scan_timeout_s = scan_timeout_s
        self.reconnect_delay_s = reconnect_delay_s

        self._lock = threading.RLock()
        self._client: BleakClient | None = None
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._running = False

        self._connected = False
        self._connected_address: str | None = None
        self._latest_packet: GlovePacketV1 | None = None
        self._last_packet_monotonic: float | None = None
        self._packets_received = 0
        self._crc_errors = 0
        self._last_error: str | None = None

    @property
    def connected(self) -> bool:
        with self._lock:
            return self._connected

    def _on_notification(self, _sender: Any, data: bytearray | bytes) -> None:
        raw = bytes(data)
        try:
            pkt = GlovePacketV1.unpack(raw)
        except ValueError as exc:
            with self._lock:
                self._crc_errors += 1
                self._last_error = f"Packet decode error: {exc}"
            return

        now_mono = time.monotonic()
        with self._lock:
            self._latest_packet = pkt
            self._last_packet_monotonic = now_mono
            self._packets_received += 1

    def _on_disconnect(self, _client: BleakClient) -> None:
        logger.warning("BLE glove disconnected.")
        with self._lock:
            self._connected = False

    def get_latest_packet(self, max_age_ms: float = 150.0) -> tuple[GlovePacketV1 | None, bool]:
        """Return `(packet, is_fresh)` where freshness checks BR-A-01 link-loss window."""
        with self._lock:
            pkt = self._latest_packet
            last_mono = self._last_packet_monotonic
        if pkt is None or last_mono is None:
            return None, False
        age_ms = (time.monotonic() - last_mono) * 1000.0
        return pkt, age_ms <= max_age_ms

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            age_ms: float | None = None
            if self._last_packet_monotonic is not None:
                age_ms = round((time.monotonic() - self._last_packet_monotonic) * 1000.0, 1)
            return {
                "device_name": self.device_name,
                "target_address": self.address,
                "connected": self._connected,
                "connected_address": self._connected_address,
                "packets_received": self._packets_received,
                "crc_errors": self._crc_errors,
                "last_packet_age_ms": age_ms,
                "last_error": self._last_error,
            }

    async def _find_target_address(self) -> str | None:
        if self.address:
            return self.address
        devices = await BleakScanner.discover(timeout=self.scan_timeout_s, return_adv=True)
        for addr, (dev, adv) in devices.items():
            adv_uuids = [u.lower() for u in (adv.service_uuids or [])]
            name = (dev.name or adv.local_name or "").strip()
            if BLE_SERVICE_UUID.lower() in adv_uuids:
                return addr
            if name and name == self.device_name:
                return addr
        return None

    async def _run_forever(self) -> None:
        while self._running and not self._stop_event.is_set():
            try:
                target_addr = await self._find_target_address()
                if not target_addr:
                    with self._lock:
                        self._last_error = f"Glove '{self.device_name}' not found during BLE scan."
                    await asyncio.sleep(self.reconnect_delay_s)
                    continue

                logger.info("Connecting to BLE glove at %s...", target_addr)
                disconnected_event = asyncio.Event()

                def _handle_disc(
                    client: BleakClient, _evt: asyncio.Event = disconnected_event
                ) -> None:
                    self._on_disconnect(client)
                    _evt.set()

                async with BleakClient(
                    target_addr, disconnected_callback=_handle_disc, timeout=15.0
                ) as client:
                    with self._lock:
                        self._client = client
                        self._connected = True
                        self._connected_address = target_addr
                        self._last_error = None
                    logger.info("Connected to BLE glove %s; subscribing to telemetry.", target_addr)
                    await client.start_notify(BLE_CHAR_TELEMETRY_UUID, self._on_notification)

                    while (
                        self._running
                        and not self._stop_event.is_set()
                        and not disconnected_event.is_set()
                        and client.is_connected
                    ):
                        await asyncio.sleep(0.25)

                    if client.is_connected:
                        with contextlib.suppress(Exception):
                            await client.stop_notify(BLE_CHAR_TELEMETRY_UUID)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("BLE connection loop error: %s", exc)
                with self._lock:
                    self._last_error = str(exc)
            finally:
                with self._lock:
                    self._client = None
                    self._connected = False

            if self._running and not self._stop_event.is_set():
                await asyncio.sleep(self.reconnect_delay_s)

    async def start(self) -> None:
        if self._running:
            return
        self._stop_event = asyncio.Event()
        self._running = True
        self._task = asyncio.create_task(self._run_forever())

    async def stop(self) -> None:
        self._running = False
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        with self._lock:
            self._connected = False
            self._client = None

    async def _write_char(self, uuid: str, payload: str) -> None:
        with self._lock:
            client = self._client
            is_conn = self._connected
        if client is None or not is_conn or not client.is_connected:
            raise RuntimeError("BLE glove is not connected.")
        await client.write_gatt_char(uuid, payload.encode("utf-8"), response=True)

    async def write_calibration(self, payload: dict[str, Any] | str) -> None:
        text = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
        await self._write_char(BLE_CHAR_CALIBRATION_UUID, text)

    async def write_config(self, payload: dict[str, Any] | str) -> None:
        text = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
        await self._write_char(BLE_CHAR_CONFIG_UUID, text)

    async def send_command(self, cmd: str) -> None:
        if cmd not in ("reboot", "factory_reset"):
            raise ValueError(f"BR-C-01: unsupported BLE maintenance command '{cmd}'.")
        await self._write_char(BLE_CHAR_COMMAND_UUID, json.dumps({"cmd": cmd}))
