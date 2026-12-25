// Types for IoT Edge Gateway (:8090, proxied at /edge/)

export type EdgeScenario =
  | 'power_grasp'
  | 'precision_pinch'
  | 'tripod_grip'
  | 'contact_overload'
  | 'wireless_drop'
  | 'model_stall_80ms'
  | 'sensor_open_circuit'
  | 'sensor_short_fault'
  | 'angle_clamp_test'
  | 'remote_cmd_attack_brc01'
  | 'clear_faults';

export type SafetyState =
  | 'normal'
  | 'contact_halt'
  | 'link_loss_hold'
  | 'fallback_active'
  | string;

export interface EdgeConfig {
  device_code: string;
  hand_device_code: string;
  wifi_ssid: string;
  api_base_url: string;
  api_email?: string;
  mqtt_host: string;
  mqtt_port: number;
  mqtt_publish_interval_ms: number;
  sampling_rate_hz: number;
  ema_alpha: number;
  glove_source?: 'simulator' | 'ble' | string;
  translator_mode?: 'auto' | 'baseline' | 'learned' | string;
  power_mode: 'option_a_usbc' | 'option_b_lipo' | string;
  lipo_capacity_mah: number;
  tx_interval_ms: number;
  latency_budget_ms: number;
  firmware_version: string;
  hand_firmware_version: string;
  boot_count: number;
  [key: string]: unknown;
}

export interface EdgeChannelTelemetry {
  channel_id: number;
  channel_code?: string;
  adc_i2c_address?: string;
  adc_pin?: number;
  glove_adc_raw?: number;
  glove_voltage_v?: number;
  glove_resistance_ohm?: number | null;
  glove_calibrated_norm?: number;
  // Optional shorthand aliases
  adc_raw?: number;
  voltage_v?: number;
  resistance_ohm?: number | null;
  calibrated_norm?: number;
  sensor_status: string;
  target_angle_deg: number;
  actual_angle_deg: number;
  replay_error_deg: number;
  servo_current_ma: number;
  servo_load_pct?: number;
}

export interface EdgeTelemetryFrame {
  timestamp?: string;
  seq_num?: number;
  device_code?: string;
  hand_device_code?: string;
  gesture_profile?: string;
  wireless_dropped?: boolean;
  packet_size_bytes?: number;
  fault_mask?: number;
  translator_source?: 'learned' | 'baseline_default' | 'baseline_fallback' | string;
  inference_latency_ms?: number;
  fallback_triggered?: boolean;
  safety_state?: SafetyState;
  mean_replay_error_deg?: number;
  recording?: boolean;
  channels?: EdgeChannelTelemetry[];
  [key: string]: unknown;
}

export interface ActiveCalibrationInfo {
  id?: string | null;
  profile_name: string;
  calibration_version?: number | null;
  calibrated_at?: string | null;
  source?: string;
  applied_at?: string;
  channels?: Array<{
    channel_id: number;
    flat_adc_raw: number;
    bent_adc_raw: number;
  }>;
}

export interface EdgeStatus {
  device_code?: string;
  hand_device_code?: string;
  firmware_version?: string;
  hand_firmware_version?: string;
  boot_count?: number;
  control_boundary?: string;
  glove_source?: 'simulator' | 'ble' | string;
  translator_mode?: 'auto' | 'baseline' | 'learned' | string;
  ble_transport?: {
    device_name?: string;
    connected?: boolean;
    connected_address?: string | null;
    packets_received?: number;
    crc_errors?: number;
    last_packet_age_ms?: number | null;
    last_error?: string | null;
  } | null;
  api_online?: boolean;
  mqtt_connected?: boolean;
  last_sync_at?: string | null;
  active_calibration?: ActiveCalibrationInfo | null;
  safety_state?: SafetyState;
  remote_cmd_rejections?: number;
  model_runtime?: {
    loaded?: boolean;
    version_tag?: string | null;
    architecture?: string | null;
    model_family?: string | null;
    schema_version?: string | null;
    sha256?: string | null;
    latency_budget_ms?: number;
    active_source?: 'learned' | 'baseline_default' | 'baseline_fallback' | string;
    translator_mode?: 'auto' | 'baseline' | 'learned' | string;
    fallback_count?: number;
    latency_stats?: {
      count?: number;
      mean_ms?: number;
      p50_ms?: number;
      p95_ms?: number;
      max_ms?: number;
    };
    [key: string]: unknown;
  };
  recording?: {
    recording?: boolean;
    title?: string;
    frame_count?: number;
    [key: string]: unknown;
  };
  offline_queue?: {
    sessions?: number;
    [key: string]: unknown;
  };
  power_budget?: {
    power_mode?: string;
    estimated_runtime_hours?: number;
    avg_current_ma?: number;
    [key: string]: unknown;
  };
  recent_events?: Array<{
    channel_id?: number | null;
    event_type?: string;
    occurred_at?: string;
    measured_value?: number | null;
    details?: string;
  }>;
  mqtt_topics?: Record<string, string>;
  [key: string]: unknown;
}

export interface CalibrationCaptureResponse {
  pose: 'flat' | 'bent' | string;
  sample_count?: number;
  captured_at?: string;
  device_code?: string;
  channels: Array<{
    channel_id: number;
    channel_code?: string;
    adc_raw: number;
    voltage_v?: number;
    resistance_ohm?: number | null;
    sensor_status?: string;
  }>;
  [key: string]: unknown;
}
