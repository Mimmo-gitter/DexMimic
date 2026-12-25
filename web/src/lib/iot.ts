// Client for IoT Edge Gateway (:8090, proxied at /edge/)

import type {
  CalibrationCaptureResponse,
  EdgeChannelTelemetry,
  EdgeConfig,
  EdgeScenario,
  EdgeStatus,
  EdgeTelemetryFrame,
} from '../types/iot';

async function edgeRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }
  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = (await res.json()) as { detail?: string; message?: string };
      if (body.detail) msg = body.detail;
      else if (body.message) msg = body.message;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export const edgeApi = {
  getStatus: () => edgeRequest<EdgeStatus>('/edge/status'),
  getLatestTelemetry: () => edgeRequest<EdgeTelemetryFrame>('/edge/telemetry/latest'),
  getConfig: () => edgeRequest<EdgeConfig>('/edge/config'),
  updateConfig: (patch: Partial<EdgeConfig>) =>
    edgeRequest<EdgeConfig>('/edge/config', {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  captureCalibration: (pose: 'flat' | 'bent', sampleCount = 10) =>
    edgeRequest<CalibrationCaptureResponse>('/edge/calibration/capture', {
      method: 'POST',
      body: JSON.stringify({ pose, sample_count: sampleCount }),
    }),
  sweepCalibration: (durationS = 5.0, saveToBackend = true, profileName?: string) =>
    edgeRequest<Record<string, unknown>>('/edge/calibration/sweep', {
      method: 'POST',
      body: JSON.stringify({
        duration_s: durationS,
        save_to_backend: saveToBackend,
        profile_name: profileName ?? null,
      }),
    }),
  applyCalibration: (calibrationId: string) =>
    edgeRequest<Record<string, unknown>>('/edge/calibration/apply', {
      method: 'POST',
      body: JSON.stringify({ calibration_id: calibrationId }),
    }),
  startSession: (title: string) =>
    edgeRequest<Record<string, unknown>>('/edge/sessions/start', {
      method: 'POST',
      body: JSON.stringify({ title }),
    }),
  stopSession: (payload: { mark_failed?: boolean; exclusion_reason?: string | null; title?: string }) =>
    edgeRequest<Record<string, unknown>>('/edge/sessions/stop', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  syncModel: () =>
    edgeRequest<Record<string, unknown>>('/edge/sync/model', { method: 'POST' }),
  flushQueue: () =>
    edgeRequest<Record<string, unknown>>('/edge/sync/flush', { method: 'POST' }),
  checkOta: () =>
    edgeRequest<Record<string, unknown>>('/edge/ota/check', { method: 'POST' }),
  applyOta: () =>
    edgeRequest<Record<string, unknown>>('/edge/ota/apply', { method: 'POST' }),
  reboot: () =>
    edgeRequest<Record<string, unknown>>('/edge/reboot', { method: 'POST' }),
  factoryReset: () =>
    edgeRequest<Record<string, unknown>>('/edge/factory-reset', { method: 'POST' }),
  simulateScenario: (scenario: EdgeScenario) =>
    edgeRequest<Record<string, unknown>>('/edge/simulate/scenario', {
      method: 'POST',
      body: JSON.stringify({ scenario }),
    }),
  wsUrl: () => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${protocol}//${window.location.host}/edge/ws/telemetry`;
  },
};

export interface NormalizedChannelTelemetry {
  channel_id: number;
  channel_code: string;
  adc_raw: number;
  voltage_v: number;
  resistance_ohm: number | null;
  sensor_status: string;
  calibrated_norm: number;
  target_angle_deg: number;
  actual_angle_deg: number;
  replay_error_deg: number;
  servo_current_ma: number;
}

// Normalize Edge Gateway channels[] (matches dexmimic_iot/main.py)
export function extractChannels(frame: EdgeTelemetryFrame | null): NormalizedChannelTelemetry[] {
  if (!frame || !Array.isArray(frame.channels)) return [];
  const codes = ['THUMB_FLEX', 'THUMB_ABD', 'INDEX_FLEX', 'MIDDLE_FLEX', 'RING_FLEX', 'PINKY_FLEX'];
  return frame.channels.map((ch: EdgeChannelTelemetry, i: number) => ({
    channel_id: ch.channel_id ?? i + 1,
    channel_code: ch.channel_code || codes[i] || `CH${i + 1}`,
    adc_raw: Number(ch.glove_adc_raw ?? ch.adc_raw ?? 0),
    voltage_v: Number(ch.glove_voltage_v ?? ch.voltage_v ?? 0),
    resistance_ohm: ch.glove_resistance_ohm ?? ch.resistance_ohm ?? null,
    sensor_status: ch.sensor_status || 'ok',
    calibrated_norm: Number(ch.glove_calibrated_norm ?? ch.calibrated_norm ?? 0),
    target_angle_deg: Number(ch.target_angle_deg ?? 0),
    actual_angle_deg: Number(ch.actual_angle_deg ?? 0),
    replay_error_deg: Number(ch.replay_error_deg ?? Math.abs(Number(ch.target_angle_deg ?? 0) - Number(ch.actual_angle_deg ?? 0))),
    servo_current_ma: Number(ch.servo_current_ma ?? 0),
  }));
}
