"""MQTT client (`paho-mqtt`) with retained status/LWT, throttled telemetry, and BR-C-01 guard."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import paho.mqtt.client as mqtt

from dexmimic_iot.hand_controller import SafetyLayer

logger = logging.getLogger(__name__)

ALLOWED_COMMANDS = frozenset(
    {"sync_model", "sync_calibration", "check_ota", "reboot", "factory_reset"}
)
FORBIDDEN_CONTROL_COMMANDS = frozenset(
    {
        "move_servo",
        "set_angle",
        "set_angles",
        "actuate",
        "write_servo",
        "command_servo",
        "move_hand",
        "target_angles",
    }
)


class EdgeMqttClient:
    """Publishes device status/telemetry and handles non-control remote commands."""

    def __init__(
        self,
        *,
        device_code: str,
        host: str,
        port: int,
        publish_interval_ms: int = 100,
        safety_layer: SafetyLayer,
        on_command: Callable[[str, dict[str, Any]], None] | None = None,
        on_config_set: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.device_code = device_code
        self.host = host
        self.port = int(port)
        self.publish_interval_ms = max(20, int(publish_interval_ms))
        self.safety_layer = safety_layer
        self.on_command = on_command
        self.on_config_set = on_config_set

        self.status_topic = f"dexmimic/devices/{device_code}/status"
        self.alerts_topic = f"dexmimic/devices/{device_code}/alerts"
        self.config_set_topic = f"dexmimic/devices/{device_code}/config/set"
        self.command_topic = f"dexmimic/devices/{device_code}/command"
        self.telemetry_topic = "dexmimic/telemetry/live"

        self.connected = False
        self._last_publish_monotonic = 0.0
        self.published_alerts: list[dict[str, Any]] = []
        self._client = self._build_client()

    def _build_client(self) -> mqtt.Client:
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"dexmimic-edge-{self.device_code}",
            clean_session=True,
        )
        lwt_payload = json.dumps(
            {
                "device_code": self.device_code,
                "online": False,
                "reason": "lwt_disconnect",
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )
        client.will_set(self.status_topic, payload=lwt_payload, qos=1, retain=True)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        return client

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any,
    ) -> None:
        self.connected = reason_code == 0 or str(reason_code).lower() == "success"
        if self.connected:
            client.subscribe(self.config_set_topic, qos=1)
            client.subscribe(self.command_topic, qos=1)
            self.publish_status({"online": True})

    def _on_disconnect(
        self,
        client: mqtt.Client,
        userdata: Any,
        disconnect_flags: Any,
        reason_code: Any,
        properties: Any,
    ) -> None:
        self.connected = False

    def _on_message(self, client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        if msg.topic == self.config_set_topic:
            self.handle_config_message(msg.payload)
        elif msg.topic == self.command_topic:
            self.handle_command_message(msg.topic, msg.payload)

    def start(self) -> None:
        try:
            self._client.connect_async(self.host, self.port, keepalive=30)
            self._client.loop_start()
        except Exception as exc:
            logger.warning("MQTT connection to %s:%s deferred: %s", self.host, self.port, exc)

    def stop(self) -> None:
        try:
            if self.connected:
                self.publish_status({"online": False, "reason": "graceful_shutdown"})
            self._client.loop_stop()
            self._client.disconnect()
        except Exception:
            pass
        finally:
            self.connected = False

    def reconfigure(self, *, host: str, port: int, publish_interval_ms: int) -> None:
        self.publish_interval_ms = max(20, int(publish_interval_ms))
        if host != self.host or int(port) != self.port:
            self.stop()
            self.host = host
            self.port = int(port)
            self._client = self._build_client()
            self.start()

    def publish_status(self, extra: dict[str, Any] | None = None) -> None:
        payload = {
            "device_code": self.device_code,
            "online": True,
            "control_boundary": "BR-C-01_OFFLINE_ONLY",
            "timestamp": datetime.now(UTC).isoformat(),
        }
        if extra:
            payload.update(extra)
        if self.connected:
            self._client.publish(self.status_topic, json.dumps(payload), qos=1, retain=True)

    def publish_alert(self, alert: dict[str, Any]) -> None:
        enriched = {
            "device_code": self.device_code,
            "timestamp": datetime.now(UTC).isoformat(),
            **alert,
        }
        self.published_alerts.append(enriched)
        if len(self.published_alerts) > 100:
            self.published_alerts = self.published_alerts[-100:]
        if self.connected:
            self._client.publish(self.alerts_topic, json.dumps(enriched), qos=1, retain=False)

    def publish_telemetry_if_due(self, telemetry: dict[str, Any]) -> bool:
        now = time.monotonic()
        if (now - self._last_publish_monotonic) * 1000.0 < self.publish_interval_ms:
            return False
        self._last_publish_monotonic = now
        if self.connected:
            self._client.publish(self.telemetry_topic, json.dumps(telemetry), qos=0, retain=False)
            return True
        return False

    def handle_config_message(self, payload_bytes: bytes) -> dict[str, Any]:
        try:
            data = json.loads(payload_bytes.decode("utf-8"))
        except Exception as exc:
            err = {"accepted": False, "error": f"Invalid JSON config payload: {exc}"}
            self.publish_alert({"type": "config_error", **err})
            return err
        if not isinstance(data, dict):
            err = {"accepted": False, "error": "Config payload must be a JSON object."}
            self.publish_alert({"type": "config_error", **err})
            return err
        # Reject any servo/motor fields smuggled inside config/set
        forbidden_keys = [k for k in data if k in FORBIDDEN_CONTROL_COMMANDS]
        if forbidden_keys:
            rej = self.safety_layer.reject_remote_command(
                source="mqtt:config/set", command=",".join(forbidden_keys), payload=data
            )
            self.publish_alert(
                {
                    "type": "br_c_01_violation",
                    "rule": rej.rule,
                    "source": rej.source,
                    "command": rej.command,
                    "reason": rej.reason,
                }
            )
            return {"accepted": False, "rule": rej.rule, "reason": rej.reason}
        if self.on_config_set is not None:
            self.on_config_set(data)
        return {"accepted": True, "updated_keys": sorted(data.keys())}

    def handle_command_message(self, topic: str, payload_bytes: bytes) -> dict[str, Any]:
        try:
            data = json.loads(payload_bytes.decode("utf-8"))
        except Exception as exc:
            err = {"accepted": False, "error": f"Invalid JSON command payload: {exc}"}
            self.publish_alert({"type": "command_error", **err})
            return err

        if not isinstance(data, dict):
            err = {"accepted": False, "error": "Command payload must be a JSON object."}
            self.publish_alert({"type": "command_error", **err})
            return err

        cmd = str(data.get("command") or data.get("action") or "").strip().lower()
        has_servo_keys = any(
            k in data for k in ("angles", "angle_deg", "target_angles", "servo_id")
        )
        if cmd in FORBIDDEN_CONTROL_COMMANDS or has_servo_keys:
            rej = self.safety_layer.reject_remote_command(
                source=f"mqtt:{topic}",
                command=cmd or "servo_override",
                payload=data,
            )
            self.publish_alert(
                {
                    "type": "br_c_01_violation",
                    "rule": rej.rule,
                    "source": rej.source,
                    "command": rej.command,
                    "reason": rej.reason,
                }
            )
            return {"accepted": False, "rule": rej.rule, "reason": rej.reason}

        if cmd not in ALLOWED_COMMANDS:
            err = {"accepted": False, "error": f"Unsupported command '{cmd}'."}
            self.publish_alert({"type": "command_rejected", **err})
            return err

        if self.on_command is not None:
            self.on_command(cmd, data)
        return {"accepted": True, "command": cmd}
