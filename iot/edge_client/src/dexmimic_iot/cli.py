"""Command-line interface (`dexmimic-iot`) for inspecting and controlling the local edge gateway."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import httpx


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dexmimic-iot",
        description="DexMimic IoT Edge Client CLI (talks to Local Gateway on :8090).",
    )
    parser.add_argument(
        "--gateway",
        default="http://127.0.0.1:8090",
        help="Base URL of the local IoT edge gateway.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Show edge device, safety, model, queue & battery status.")

    cfg = sub.add_parser("config", help="Read or patch persistent edge configuration.")
    cfg.add_argument(
        "--set",
        dest="set_json",
        help="JSON patch object to apply via PATCH /edge/config.",
    )

    rec = sub.add_parser("record", help="Start or stop a synchronized 6-DoF recording session.")
    rec.add_argument("action", choices=["start", "stop"])
    rec.add_argument("--title", default="CLI Demonstration Session")
    rec.add_argument("--mark-failed", action="store_true")

    sync = sub.add_parser(
        "sync", help="Sync active model/calibration or flush offline SQLite spool."
    )
    sync.add_argument("action", choices=["model", "flush"], default="model", nargs="?")

    ota = sub.add_parser("ota", help="Check or apply OTA firmware releases.")
    ota.add_argument("action", choices=["check", "apply"], default="check", nargs="?")
    ota.add_argument("--target", choices=["glove_esp32c3", "hand_esp32s3"])
    ota.add_argument("--version")

    fault = sub.add_parser("inject-fault", help="Trigger a simulation scenario or fault injection.")
    fault.add_argument(
        "scenario",
        choices=[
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
        ],
    )
    fault.add_argument("--channel-id", type=int, default=3)

    sub.add_parser("reboot", help="Trigger simulated MCU reboot.")
    sub.add_parser("factory-reset", help="Restore factory defaults preserving device IDs.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    base = args.gateway.rstrip("/")

    with httpx.Client(base_url=base, timeout=15.0) as client:
        if args.command == "status":
            resp = client.get("/edge/status")
        elif args.command == "config":
            if args.set_json:
                patch = json.loads(args.set_json)
                resp = client.patch("/edge/config", json=patch)
            else:
                resp = client.get("/edge/config")
        elif args.command == "record":
            if args.action == "start":
                resp = client.post("/edge/sessions/start", json={"title": args.title})
            else:
                resp = client.post(
                    "/edge/sessions/stop",
                    json={"title": args.title, "mark_failed": args.mark_failed},
                )
        elif args.command == "sync":
            endpoint = "/edge/sync/model" if args.action == "model" else "/edge/sync/flush"
            resp = client.post(endpoint)
        elif args.command == "ota":
            if args.action == "check":
                resp = client.post("/edge/ota/check")
            else:
                body: dict[str, Any] = {}
                if args.target:
                    body["target"] = args.target
                if args.version:
                    body["version"] = args.version
                resp = client.post("/edge/ota/apply", json=body)
        elif args.command == "inject-fault":
            resp = client.post(
                "/edge/simulate/scenario",
                json={"scenario": args.scenario, "channel_id": args.channel_id},
            )
        elif args.command == "reboot":
            resp = client.post("/edge/reboot")
        elif args.command == "factory-reset":
            resp = client.post("/edge/factory-reset")
        else:
            parser.error(f"Unknown command {args.command}")
            return 2

    if resp.is_error:
        print(f"ERROR {resp.status_code}: {resp.text}", file=sys.stderr)
        return 1
    _print_json(resp.json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
