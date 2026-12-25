"""Virtual Seeed XIAO ESP32C3 + dual ADS1115 (0x48/0x49) 6-DoF sensor glove node."""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from typing import ClassVar, Literal

import numpy as np

from dexmimic_iot.baseline import NumericalBaselineTranslator
from dexmimic_iot.electrical import (
    DEFAULT_GAIN_FS_VOLTS,
    DEFAULT_OPEN_FAULT_VOLTS,
    DEFAULT_PULLUP_OHMS,
    DEFAULT_SHORT_FAULT_VOLTS,
    DEFAULT_VDD_VOLTS,
    SensorStatus,
    adc_raw_to_volts,
    volts_to_adc_raw,
    volts_to_flex_resistance_ohms,
)

GestureProfile = Literal["idle", "power_grasp", "precision_pinch", "tripod_grip"]
FaultInjection = Literal["open_circuit", "short_fault"]


@dataclass(frozen=True)
class DofChannelSpec:
    channel_id: int
    code: str
    adc_i2c_address: str
    adc_pin: int


DOF_CHANNEL_SPECS: tuple[DofChannelSpec, ...] = (
    DofChannelSpec(1, "thumb_opposition", "0x48", 0),
    DofChannelSpec(2, "thumb_curl", "0x48", 2),
    DofChannelSpec(3, "index_curl", "0x48", 1),
    DofChannelSpec(4, "middle_curl", "0x49", 0),
    DofChannelSpec(5, "ring_curl", "0x49", 1),
    DofChannelSpec(6, "pinky_curl", "0x49", 2),
)


def crc16_ccitt(data: bytes, init: int = 0xFFFF) -> int:
    """Compute CRC-16/CCITT-FALSE checksum for packed ESP-NOW frames."""
    crc = init
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


@dataclass(frozen=True)
class GlovePacketV1:
    """Packed 24-byte LE ESP-NOW frame matching `iot/firmware/common/dexmimic_protocol.h`."""

    MAGIC: ClassVar[int] = 0x4D44
    BODY_FMT: ClassVar[str] = "<HHI6HBB"
    STRUCT_FMT: ClassVar[str] = "<HHI6HBBH"

    seq_num: int
    timestamp_us: int
    adc_raw: tuple[int, int, int, int, int, int]
    fault_mask: int = 0
    battery_pct: int = 255  # 255 = USB-C Option A; 0..100 = Option B 1S LiPo

    def pack(self) -> bytes:
        header_and_body = struct.pack(
            self.BODY_FMT,
            self.MAGIC,
            self.seq_num & 0xFFFF,
            self.timestamp_us & 0xFFFFFFFF,
            *self.adc_raw,
            self.fault_mask & 0xFF,
            self.battery_pct & 0xFF,
        )
        checksum = crc16_ccitt(header_and_body)
        return header_and_body + struct.pack("<H", checksum)

    @classmethod
    def unpack(cls, payload: bytes) -> GlovePacketV1:
        expected_size = struct.calcsize(cls.STRUCT_FMT)
        if len(payload) != expected_size:
            raise ValueError(
                f"Expected {expected_size} bytes for GlovePacketV1, got {len(payload)}."
            )
        body = payload[:-2]
        (received_crc,) = struct.unpack("<H", payload[-2:])
        if crc16_ccitt(body) != received_crc:
            raise ValueError("GlovePacketV1 CRC-16 checksum mismatch.")
        magic, seq, ts_us, *rest = struct.unpack(cls.BODY_FMT, body)
        if magic != cls.MAGIC:
            raise ValueError(f"Invalid GlovePacketV1 magic: {magic:#x} (expected {cls.MAGIC:#x}).")
        adc_raw = tuple(int(v) for v in rest[:6])
        fault_mask = int(rest[6])
        battery_pct = int(rest[7])
        return cls(
            seq_num=int(seq),
            timestamp_us=int(ts_us),
            adc_raw=adc_raw,  # type: ignore[arg-type]
            fault_mask=fault_mask,
            battery_pct=battery_pct,
        )


@dataclass
class ChannelCalibration:
    channel_id: int
    flat_adc_raw: int
    bent_adc_raw: int


@dataclass
class GloveSample:
    channel_id: int
    channel_code: str
    adc_i2c_address: str
    adc_pin: int
    adc_raw: int
    voltage_v: float
    resistance_ohm: float | None
    sensor_status: SensorStatus
    raw_norm: float
    calibrated_norm: float


@dataclass
class GloveFrame:
    seq_num: int
    timestamp_ms: int
    gesture_profile: GestureProfile
    wireless_dropped: bool
    channels: list[GloveSample]
    norm_vector: np.ndarray
    packet_bytes: bytes = field(repr=False)

    @property
    def fault_mask(self) -> int:
        mask = 0
        for idx, ch in enumerate(self.channels):
            if ch.sensor_status != "ok":
                mask |= 1 << idx
        return mask


@dataclass(frozen=True)
class PowerBudgetEstimate:
    """Option B 1S LiPo power & runtime model verifying SC-4 (10-15 h continuous streaming)."""

    power_mode: str
    lipo_capacity_mah: int
    usable_capacity_mah: float
    tx_interval_ms: int
    mcu_tx_burst_ma: float
    mcu_active_i2c_ma: float
    mcu_sleep_ma: float
    adc_dual_ma: float
    dividers_ma: float
    regulator_overhead_ma: float
    avg_current_ma: float
    estimated_runtime_hours: float
    sc4_compliant: bool


def estimate_battery_runtime(
    *,
    power_mode: str = "option_b_lipo",
    lipo_capacity_mah: int = 650,
    tx_interval_ms: int = 20,
    tx_burst_ms: float = 3.0,
    i2c_active_ms: float = 4.0,
    usable_fraction: float = 0.92,
) -> PowerBudgetEstimate:
    """Compute ESP32-C3 + dual ADS1115 + 6x flex divider average current and LiPo runtime.

    Target (SC-4): 10-15 h continuous BLE/ESP-NOW streaming on a 500-800 mAh 1S LiPo cell.
    """
    interval = max(float(tx_interval_ms), tx_burst_ms + i2c_active_ms + 1.0)
    sleep_ms = interval - tx_burst_ms - i2c_active_ms

    # Seeed XIAO ESP32C3 duty-cycled current components
    tx_avg = 175.0 * (tx_burst_ms / interval)
    i2c_avg = 42.0 * (i2c_active_ms / interval)
    sleep_avg = 20.0 * (sleep_ms / interval)

    # Dual ADS1115 @ 860 SPS (duty-cycled continuous/single-shot) + 6x (22k+45k) @ 3.3 V
    adc_dual_ma = 0.30
    dividers_ma = round(6 * (DEFAULT_VDD_VOLTS / (DEFAULT_PULLUP_OHMS + 45000.0)) * 1000.0, 2)
    regulator_overhead_ma = 0.75

    avg_current_ma = round(
        tx_avg + i2c_avg + sleep_avg + adc_dual_ma + dividers_ma + regulator_overhead_ma, 2
    )
    usable_capacity_mah = round(lipo_capacity_mah * usable_fraction, 1)
    runtime_hours = round(usable_capacity_mah / avg_current_ma, 2) if avg_current_ma > 0 else 0.0
    sc4_ok = 10.0 <= runtime_hours <= 15.0 or (
        power_mode == "option_b_lipo" and 500 <= lipo_capacity_mah <= 800 and runtime_hours >= 10.0
    )

    return PowerBudgetEstimate(
        power_mode=power_mode,
        lipo_capacity_mah=lipo_capacity_mah,
        usable_capacity_mah=usable_capacity_mah,
        tx_interval_ms=int(tx_interval_ms),
        mcu_tx_burst_ma=round(tx_avg, 2),
        mcu_active_i2c_ma=round(i2c_avg, 2),
        mcu_sleep_ma=round(sleep_avg, 2),
        adc_dual_ma=adc_dual_ma,
        dividers_ma=dividers_ma,
        regulator_overhead_ma=regulator_overhead_ma,
        avg_current_ma=avg_current_ma,
        estimated_runtime_hours=runtime_hours,
        sc4_compliant=sc4_ok,
    )


GESTURE_TARGET_AMPS: dict[GestureProfile, tuple[float, ...]] = {
    "idle": (0.08, 0.06, 0.07, 0.06, 0.05, 0.04),
    "power_grasp": (0.78, 0.85, 0.92, 0.94, 0.90, 0.86),
    "precision_pinch": (0.86, 0.62, 0.76, 0.14, 0.10, 0.08),
    "tripod_grip": (0.82, 0.68, 0.78, 0.74, 0.18, 0.12),
}


class GloveNode:
    """Emulates the Seeed XIAO ESP32C3 + dual ADS1115 wearable sensor glove."""

    def __init__(
        self,
        *,
        ema_alpha: float = 0.22,
        vdd_volts: float = DEFAULT_VDD_VOLTS,
        pullup_ohms: float = DEFAULT_PULLUP_OHMS,
        gain_fs_volts: float = DEFAULT_GAIN_FS_VOLTS,
        open_fault_volts: float = DEFAULT_OPEN_FAULT_VOLTS,
        short_fault_volts: float = DEFAULT_SHORT_FAULT_VOLTS,
        seed: int = 42,
    ) -> None:
        self.ema_alpha = float(ema_alpha)
        self.vdd_volts = float(vdd_volts)
        self.pullup_ohms = float(pullup_ohms)
        self.gain_fs_volts = float(gain_fs_volts)
        self.open_fault_volts = float(open_fault_volts)
        self.short_fault_volts = float(short_fault_volts)

        # Matches backend/scripts/seed_db.py cal_v2 exactly
        self.calibrations: dict[int, ChannelCalibration] = {
            cid: ChannelCalibration(
                channel_id=cid,
                flat_adc_raw=14140 + cid * 22,
                bent_adc_raw=20480 + cid * 45,
            )
            for cid in range(1, 7)
        }
        self._rng = np.random.default_rng(seed)
        self._ema_state = np.zeros(6, dtype=np.float64)
        self._ema_initialized = False
        self._seq = 0
        self._sim_time_s = 0.0

        self.gesture_profile: GestureProfile = "idle"
        self.wireless_dropped = False
        self.injected_faults: dict[int, FaultInjection] = {}

    def set_ema_alpha(self, alpha: float) -> None:
        self.ema_alpha = float(np.clip(alpha, 0.01, 1.0))

    def set_calibrations(self, cal_items: list[dict[str, int]]) -> None:
        for item in cal_items:
            cid = int(item["channel_id"])
            if 1 <= cid <= 6 and item["bent_adc_raw"] > item["flat_adc_raw"]:
                self.calibrations[cid] = ChannelCalibration(
                    channel_id=cid,
                    flat_adc_raw=int(item["flat_adc_raw"]),
                    bent_adc_raw=int(item["bent_adc_raw"]),
                )

    def set_gesture_profile(self, profile: GestureProfile) -> None:
        self.gesture_profile = profile

    def inject_fault(self, channel_id: int | None, fault: FaultInjection) -> None:
        if channel_id is None:
            for cid in range(1, 7):
                self.injected_faults[cid] = fault
        elif 1 <= channel_id <= 6:
            self.injected_faults[channel_id] = fault

    def clear_faults(self) -> None:
        self.injected_faults.clear()
        self.wireless_dropped = False

    def reset_state(self) -> None:
        self._ema_state = np.zeros(6, dtype=np.float64)
        self._ema_initialized = False
        self.clear_faults()
        self.gesture_profile = "idle"

    def _compute_raw_bends(self, t_s: float) -> np.ndarray:
        amps = np.asarray(GESTURE_TARGET_AMPS[self.gesture_profile], dtype=np.float64)
        if self.gesture_profile == "idle":
            wave = 0.5 + 0.5 * np.sin(2.0 * math.pi * 0.22 * t_s + np.arange(6) * 0.3)
            base = amps * (0.6 + 0.4 * wave)
        else:
            # Smooth grasp open/close cycle (~4 s period) with subtle inter-finger phase offset
            phase = 2.0 * math.pi * 0.25 * t_s + np.arange(6) * 0.14
            envelope = 0.5 * (1.0 - np.cos(phase))
            base = amps * (0.20 + 0.80 * envelope)

        # Mild anatomical tendon coupling between adjacent fingers
        coupled = base.copy()
        for idx in range(2, 5):
            coupled[idx] = np.clip(base[idx] + 0.06 * base[idx + 1], 0.0, 1.0)
        noise = self._rng.normal(0.0, 0.006, size=6)
        return np.clip(coupled + noise, 0.0, 1.0)

    def sample_frame(self, dt_s: float = 0.02) -> GloveFrame:
        """Advance virtual glove clock by dt_s and produce a calibrated 6-DoF frame."""
        self._seq += 1
        self._sim_time_s += max(dt_s, 0.001)
        ts_ms = int(round(self._sim_time_s * 1000.0))

        raw_bends = self._compute_raw_bends(self._sim_time_s)
        channels: list[GloveSample] = []
        norm_list: list[float] = []
        adc_list: list[int] = []
        fault_mask = 0

        for idx, spec in enumerate(DOF_CHANNEL_SPECS):
            cal = self.calibrations[spec.channel_id]
            raw_u = float(raw_bends[idx])

            fault = self.injected_faults.get(spec.channel_id)
            if fault == "open_circuit":
                adc_raw = volts_to_adc_raw(3.280, self.gain_fs_volts)
            elif fault == "short_fault":
                adc_raw = volts_to_adc_raw(0.050, self.gain_fs_volts)
            else:
                adc_raw = int(
                    round(cal.flat_adc_raw + raw_u * (cal.bent_adc_raw - cal.flat_adc_raw))
                )
                adc_raw = max(0, min(32767, adc_raw))

            volts = adc_raw_to_volts(adc_raw, self.gain_fs_volts)
            resistance, sensor_status = volts_to_flex_resistance_ohms(
                volts,
                vdd_volts=self.vdd_volts,
                pullup_ohms=self.pullup_ohms,
                open_fault_volts=self.open_fault_volts,
                short_fault_volts=self.short_fault_volts,
            )

            if sensor_status != "ok":
                fault_mask |= 1 << idx
                fault_mask |= 0x40 if sensor_status == "open_circuit" else 0x80
                # Hold last valid EMA reading during a sensor open/short fault
                u_norm = float(self._ema_state[idx]) if self._ema_initialized else 0.0
                norm_val = u_norm
            else:
                u_norm = NumericalBaselineTranslator.normalize_adc(
                    adc_raw, cal.flat_adc_raw, cal.bent_adc_raw
                )
                if not self._ema_initialized:
                    self._ema_state[idx] = u_norm
                else:
                    self._ema_state[idx] = (
                        self.ema_alpha * u_norm + (1.0 - self.ema_alpha) * self._ema_state[idx]
                    )
                norm_val = float(self._ema_state[idx])

            channels.append(
                GloveSample(
                    channel_id=spec.channel_id,
                    channel_code=spec.code,
                    adc_i2c_address=spec.adc_i2c_address,
                    adc_pin=spec.adc_pin,
                    adc_raw=adc_raw,
                    voltage_v=volts,
                    resistance_ohm=resistance,
                    sensor_status=sensor_status,
                    raw_norm=round(u_norm, 4),
                    calibrated_norm=round(norm_val, 4),
                )
            )
            norm_list.append(round(norm_val, 4))
            adc_list.append(adc_raw)

        self._ema_initialized = True
        packet = GlovePacketV1(
            seq_num=self._seq,
            timestamp_us=ts_ms * 1000,
            adc_raw=tuple(adc_list),  # type: ignore[arg-type]
            fault_mask=fault_mask,
            battery_pct=255,
        )
        return GloveFrame(
            seq_num=self._seq,
            timestamp_ms=ts_ms,
            gesture_profile=self.gesture_profile,
            wireless_dropped=self.wireless_dropped,
            channels=channels,
            norm_vector=np.asarray(norm_list, dtype=np.float64),
            packet_bytes=packet.pack(),
        )

    def frame_from_packet(
        self, pkt: GlovePacketV1, *, wireless_dropped: bool = False
    ) -> GloveFrame:
        """Convert a real BLE GlovePacketV1 into a calibrated, EMA-filtered GloveFrame."""
        ts_ms = int(pkt.timestamp_us // 1000)
        channels: list[GloveSample] = []
        norm_list: list[float] = []

        for idx, spec in enumerate(DOF_CHANNEL_SPECS):
            cal = self.calibrations[spec.channel_id]
            adc_raw = max(0, min(32767, int(pkt.adc_raw[idx])))
            volts = adc_raw_to_volts(adc_raw, self.gain_fs_volts)
            resistance, sensor_status = volts_to_flex_resistance_ohms(
                volts,
                vdd_volts=self.vdd_volts,
                pullup_ohms=self.pullup_ohms,
                open_fault_volts=self.open_fault_volts,
                short_fault_volts=self.short_fault_volts,
            )

            if sensor_status != "ok":
                u_norm = float(self._ema_state[idx]) if self._ema_initialized else 0.0
                norm_val = u_norm
            else:
                u_norm = NumericalBaselineTranslator.normalize_adc(
                    adc_raw, cal.flat_adc_raw, cal.bent_adc_raw
                )
                if not self._ema_initialized:
                    self._ema_state[idx] = u_norm
                else:
                    self._ema_state[idx] = (
                        self.ema_alpha * u_norm + (1.0 - self.ema_alpha) * self._ema_state[idx]
                    )
                norm_val = float(self._ema_state[idx])

            channels.append(
                GloveSample(
                    channel_id=spec.channel_id,
                    channel_code=spec.code,
                    adc_i2c_address=spec.adc_i2c_address,
                    adc_pin=spec.adc_pin,
                    adc_raw=adc_raw,
                    voltage_v=volts,
                    resistance_ohm=resistance,
                    sensor_status=sensor_status,
                    raw_norm=round(u_norm, 4),
                    calibrated_norm=round(norm_val, 4),
                )
            )
            norm_list.append(round(norm_val, 4))

        self._ema_initialized = True
        self._seq = pkt.seq_num
        return GloveFrame(
            seq_num=pkt.seq_num,
            timestamp_ms=ts_ms,
            gesture_profile=self.gesture_profile,
            wireless_dropped=wireless_dropped,
            channels=channels,
            norm_vector=np.asarray(norm_list, dtype=np.float64),
            packet_bytes=pkt.pack(),
        )
