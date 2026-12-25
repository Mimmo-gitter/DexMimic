"""Standalone quick-test script for connecting to the real DexMimic-Glove-C3 over Windows BLE."""

from __future__ import annotations

import argparse
import asyncio
import time

from bleak import BleakClient, BleakScanner

from dexmimic_iot.electrical import adc_raw_to_volts, volts_to_flex_resistance_ohms
from dexmimic_iot.glove_node import DOF_CHANNEL_SPECS, GlovePacketV1
from dexmimic_iot.protocols.ble_client import (
    BLE_CHAR_TELEMETRY_UUID,
    BLE_DEFAULT_DEVICE_NAME,
    BLE_SERVICE_UUID,
)


async def run_test(*, device_name: str, address: str | None, duration_s: float) -> int:
    target_addr = address
    if not target_addr:
        print(f"[SCAN] Scanning BLE for '{device_name}' ({BLE_SERVICE_UUID})...")
        devices = await BleakScanner.discover(timeout=5.0, return_adv=True)
        for addr, (dev, adv) in devices.items():
            adv_uuids = [u.lower() for u in (adv.service_uuids or [])]
            name = (dev.name or adv.local_name or "").strip()
            if BLE_SERVICE_UUID.lower() in adv_uuids or name == device_name:
                target_addr = addr
                print(f"[FOUND] {name or '(no name)'} @ {addr} (RSSI={adv.rssi} dBm)")
                break
        if not target_addr:
            print(f"[NOT FOUND] '{device_name}' was not seen in 5 s.")
            if devices:
                seen = ", ".join(
                    f"{(d.name or a.local_name or '?')} ({addr})"
                    for addr, (d, a) in list(devices.items())[:8]
                )
                print(f"  Nearby BLE devices: {seen}")
            return 2

    count = 0
    crc_errors = 0
    last_print = 0.0
    t0 = time.monotonic()

    def on_notify(_sender: object, data: bytearray) -> None:
        nonlocal count, crc_errors, last_print
        try:
            pkt = GlovePacketV1.unpack(bytes(data))
        except ValueError as exc:
            crc_errors += 1
            print(f"[CRC ERR] {exc} (len={len(data)})")
            return

        count += 1
        now = time.monotonic()
        if now - last_print >= 0.5:
            last_print = now
            parts: list[str] = []
            for idx, spec in enumerate(DOF_CHANNEL_SPECS):
                volts = adc_raw_to_volts(pkt.adc_raw[idx])
                ohms, status = volts_to_flex_resistance_ohms(volts)
                if status == "open_circuit":
                    parts.append(f"{spec.code}:OPEN({volts:.2f}V)")
                elif status == "short_fault":
                    parts.append(f"{spec.code}:SHORT({volts:.2f}V)")
                else:
                    assert ohms is not None
                    parts.append(f"{spec.code}:{volts:.3f}V({ohms / 1000.0:.1f}k)")
            print(f"seq={pkt.seq_num:5d} fault=0x{pkt.fault_mask:02X} | " + " ".join(parts))

    print(f"[CONNECT] Connecting to {target_addr}...")
    async with BleakClient(target_addr, timeout=15.0) as client:
        print(f"[OK] Connected={client.is_connected}. Listening for {duration_s:.1f} s...")
        await client.start_notify(BLE_CHAR_TELEMETRY_UUID, on_notify)
        await asyncio.sleep(duration_s)
        await client.stop_notify(BLE_CHAR_TELEMETRY_UUID)

    elapsed = max(time.monotonic() - t0, 0.001)
    print(f"[DONE] Received {count} packets ({count / elapsed:.1f} Hz), crc_errors={crc_errors}.")
    return 0 if count > 0 else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Live BLE test for DexMimic-Glove-C3")
    parser.add_argument("--name", default=BLE_DEFAULT_DEVICE_NAME)
    parser.add_argument("--address", default=None)
    parser.add_argument("--duration", type=float, default=8.0)
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(run_test(device_name=args.name, address=args.address, duration_s=args.duration))
    )


if __name__ == "__main__":
    main()
