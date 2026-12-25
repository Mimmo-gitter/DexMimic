<#
.SYNOPSIS
Switches DexMimic Web UI (/edge/) to a native Windows BLE edge client connected
to the physical DexMimic-Glove-C3 (Seeed XIAO ESP32C3).
#>
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

Write-Host "[1/3] Stopping Dockerized simulator container (dexmimic-iot-edge)..."
docker compose stop iot-edge
if ($LASTEXITCODE -ne 0) { throw "Failed to stop iot-edge container (exit $LASTEXITCODE)." }

Write-Host "[2/3] Rebuilding/restarting web container with host.docker.internal:8090 proxy..."
docker compose --progress plain -f docker-compose.yml -f docker-compose.ble.yml up -d --build --no-deps web
if ($LASTEXITCODE -ne 0) { throw "Failed to rebuild/restart web container (exit $LASTEXITCODE)." }

Write-Host "[3/3] Starting native Windows BLE edge client on :8090 (Ctrl+C to stop)..."
$env:EDGE_GLOVE_SOURCE = "ble"
$env:EDGE_TRANSLATOR_MODE = "baseline"
$env:EDGE_EMA_ALPHA = "0.45"
$env:EDGE_BLE_DEVICE_NAME = "DexMimic-Glove-C3"
$env:EDGE_API_BASE_URL = "http://127.0.0.1:8000"
$env:EDGE_MQTT_HOST = "127.0.0.1"
$env:EDGE_MQTT_PORT = "1883"
$env:EDGE_DATA_DIR = Join-Path $RepoRoot "iot\edge_client\data_ble"

uv run --project iot/edge_client uvicorn dexmimic_iot.main:app --host 0.0.0.0 --port 8090
