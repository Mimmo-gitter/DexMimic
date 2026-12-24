# DexMimic Embedded Firmware (PlatformIO C++17)

Production-ready embedded firmware for the dual-MCU DexMimic hardware architecture, maintaining exact electrical, kinematic, protocol, and safety parity with `backend/` and `iot/edge_client/`:

- **`common/dexmimic_protocol.h`** — Shared packed binary ESP-NOW packet (`GlovePacketV1`, 24 B, CRC-16/CCITT-FALSE), BLE GATT UUID contract, electrical divider constants, and BR-A-01 / BR-A-02 / BR-C-01 safety bounds.
- **`glove_esp32c3/`** — Seeed Studio XIAO ESP32C3 wearable sensor glove firmware (dual ADS1115 @ 860 SPS, Ohm's law & fault detection, per-channel EMA, 50 Hz ESP-NOW TX, BLE GATT peripheral, Option A/B power manager targeting SC-4 10–15 h, NVS persistence).
- **`hand_esp32s3/`** — Waveshare ESP32-S3 16MB robotic hand controller firmware (ESP-NOW RX + CRC verification, MF-3 baseline translator, offline `dexmimic.weights.v1` `ridge_poly2` / `mlp` evaluator with 20 ms BR-A-02 watchdog, immutable BR-C-01 + BR-A-01 `SafetyLayer`, Feetech STS3215 half-duplex UART driver @ 1 Mbps).

---

## 1. Hardware Pinout & Wiring

### 1.1 Wearable Glove (`GLOVE-XIAO-01` — Seeed XIAO ESP32C3)

| Signal | XIAO Pin | GPIO | Peripheral / Function |
|---|---|---|---|
| I2C SDA | `D4` | `GPIO6` | Dual ADS1115 SDA (400 kHz Fast-Mode) |
| I2C SCL | `D5` | `GPIO7` | Dual ADS1115 SCL (400 kHz Fast-Mode) |
| VBAT Sense (Option B) | `A0` / `D0` | `GPIO2` | Optional 100 kΩ / 100 kΩ divider to 1S LiPo `+` |
| Power (Option A) | `USB-C` | — | Regulated 5 V rail (`3V3` pin powers ADS1115 & dividers) |
| Power (Option B) | `BAT+`/`BAT-` | — | 1S LiPo 500–800 mAh w/ light-sleep duty cycling |

### 1.2 Dual ADS1115 Analog Front-End (`GAIN_ONE` ±4.096 V, `860 SPS`)

| Ch ID | Code | Joint | ADS1115 Chip | I2C Addr (`ADDR` pin) | Input Pin |
|---|---|---|---|---|---|
| 1 | `thumb_opposition` | CMC Saddle | U1 | `0x48` (`GND`) | `A0` |
| 2 | `thumb_curl` | MCP + IP | U1 | `0x48` (`GND`) | `A1` |
| 3 | `index_curl` | MCP + PIP | U1 | `0x48` (`GND`) | `A2` |
| 4 | `middle_curl` | MCP + PIP | U2 | `0x49` (`3V3`) | `A0` |
| 5 | `ring_curl` | MCP + PIP | U2 | `0x49` (`3V3`) | `A1` |
| 6 | `pinky_curl` | MCP + PIP | U2 | `0x49` (`3V3`) | `A2` |
| 7–8 | `spare_adc{1,2}_a3` | Reserved | U1 / U2 | `0x48` / `0x49` | `A3` (GND ref) |

**Per-channel low-side voltage divider + RC filter:**
```text
3.300 V (VDD) ──[ 22 kΩ 1% pull-up ]──┬──> ADS1115 Ax
                                      ├──[ 100 nF X7R ]──> GND
                                      └──[ Spectra Symbol flex (25–75 kΩ) ]──> GND
```
- Recovery equation: `V_AIN = adc_raw × (4.096 / 32768.0)`, `R_flex = 22000.0 × V_AIN / (3.300 − V_AIN)`
- Fault detection: `V_AIN >= 3.150 V` → `open_circuit`; `V_AIN <= 0.200 V` → `short_fault`

### 1.3 Robotic Hand Controller (`HAND-S3-01` — Waveshare ESP32-S3 16MB)

| Signal | GPIO | Function |
|---|---|---|
| `UART1 TX` | `GPIO17` | Feetech STS3215 half-duplex bus TX (via FE-URT-1 / TTL buffer, 1 Mbps 8N1) |
| `UART1 RX` | `GPIO18` | Feetech STS3215 half-duplex bus RX |
| `DIR` (optional) | `-1` (disabled) | Direction enable if using discrete RS485/74HC126 transceiver |
| `USB-CDC` | Native USB | 115200 baud diagnostic JSON & maintenance commands (`status`/`load_weights`/`reboot`/`factory_reset`) |

Servo IDs `1..6` map 1:1 to DoF channels `1..6` (`thumb_opposition` .. `pinky_curl`).

---

## 2. Wireless Protocol Contract

### 2.1 Packed ESP-NOW Frame (`GlovePacketV1` — 24 bytes, little-endian, 50 Hz)

| Offset | Field | Type | Description |
|---|---|---|---|
| `0..1` | `magic` | `uint16_t` | Fixed magic `0x4D44` (bytes `0x44 0x4D`, ASCII `"DM"`) |
| `2..3` | `seq` | `uint16_t` | Rolling packet sequence number |
| `4..7` | `timestamp_us` | `uint32_t` | Sampling timestamp from `micros()` |
| `8..19` | `adc_raw[6]` | `uint16_t[6]` | Raw ADS1115 counts (clamped non-negative) for ch 1..6 |
| `20` | `fault_mask` | `uint8_t` | Bits `0..5`: channel fault; bit `6` (`0x40`): open-circuit; bit `7` (`0x80`): short-fault |
| `21` | `battery_pct` | `uint8_t` | `0..100` % (Option B 1S LiPo) or `255` (Option A USB-C) |
| `22..23` | `crc16` | `uint16_t` | CRC-16/CCITT-FALSE (`poly=0x1021`, `init=0xFFFF`) over bytes `0..21` |

### 2.2 BLE GATT Service (`DexMimic-Glove-C3`)

| Role | UUID | Properties | Payload |
|---|---|---|---|
| Service | `d3a10001-5b4f-4d1c-9e2a-8f0b1c2d3e00` | — | Primary DexMimic Glove Service |
| Telemetry | `d3a10002-5b4f-4d1c-9e2a-8f0b1c2d3e00` | `READ`, `NOTIFY` | 24-byte `GlovePacketV1` |
| Calibration | `d3a10003-5b4f-4d1c-9e2a-8f0b1c2d3e00` | `READ`, `WRITE` | JSON `{"flat":[6],"bent":[6],"alpha":0.22}` |
| Config | `d3a10004-5b4f-4d1c-9e2a-8f0b1c2d3e00` | `READ`, `WRITE` | JSON (`sample_rate_hz`, `ema_alpha`, `power_mode`, `lipo_capacity_mah`, `espnow_channel`, `peer_mac`, `wifi_ssid`) |
| Command | `d3a10005-5b4f-4d1c-9e2a-8f0b1c2d3e00` | `WRITE` | JSON `{"cmd":"reboot"\|"factory_reset"}` (motor commands rejected per `BR-C-01`) |

---

## 3. Build & Flash Commands (PlatformIO)

```bash
# Build & flash wearable sensor glove (Seeed XIAO ESP32C3)
cd iot/firmware/glove_esp32c3
pio run
pio run -t upload
pio device monitor -b 115200

# Build & flash robotic hand controller (Waveshare ESP32-S3 16MB)
cd ../hand_esp32s3
pio run
pio run -t upload
pio device monitor -b 115200
```

> **Note:** On Waveshare ESP32-S3 modules without OPI PSRAM, switch `board_build.arduino.memory_type` in `hand_esp32s3/platformio.ini` from `qio_opi` to `qio_qspi`.

---

## 4. Parity Matrix (`backend/` ↔ `iot/edge_client/` ↔ `iot/firmware/`)

| Parameter / Rule | Value | Verified Source |
|---|---|---|
| `VDD_V` / `R_PULLUP_OHM` | `3.300 V` / `22000.0 Ω` | `backend/app/core/electrical.py` |
| `ADS1115_FS_V` / `ADS1115_POS_FS` | `4.096 V` (`GAIN_ONE`) / `32768.0` | `backend/app/core/electrical.py` |
| `OPEN_FAULT_V` / `SHORT_FAULT_V` | `3.150 V` / `0.200 V` | `backend/app/core/electrical.py` |
| `MAX_ANGLE_DEG` / `MAX_SPEED_DEG_S` | `80.0°` / `120.0°/s` | `seed_db.py`, `BR-C-01` |
| `CONTACT_CURRENT_MA` / `MAX_CURRENT_MA` | `500.0 mA` / `800.0 mA` | `seed_db.py`, `BR-A-01`, `BR-C-01` |
| `LINK_TIMEOUT_MS` / `LATENCY_BUDGET_MS` | `150 ms` / `20.0 ms` | `seed_db.py`, `BR-A-01`, `BR-A-02` |
| ML weight schema | `dexmimic.weights.v1` (`ridge_poly2` 91-basis & `mlp` 12→32→6 tanh) | `backend/app/services/ml/trainer.py` |
| Option B power target | 500–800 mAh 1S LiPo, light-sleep + +11 dBm TX (10–15 h) | VNS `SC-4` |
