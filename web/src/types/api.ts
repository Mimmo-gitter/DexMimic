// Exact TypeScript mirror of DexMimic Backend API v0.4.0 Pydantic schemas

export type RoleName = 'operator' | 'researcher' | 'maintainer';
export type SupportedLocale = 'uk-UA' | 'en-US';
export type UnitSystem = 'metric' | 'imperial';

export interface RoleRead {
  id: number;
  name: RoleName;
  description: string;
}

export interface UserRead {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  preferred_locale: SupportedLocale | string;
  preferred_timezone: string;
  preferred_unit_system: UnitSystem | string;
  gdpr_consent_at: string | null;
  gdpr_consent_version: string | null;
  anonymized_at: string | null;
  role: RoleRead;
  created_at: string;
  updated_at: string;
}

export interface UserCreate {
  email: string;
  full_name: string;
  password: string;
  role_name: RoleName;
}

export interface UserUpdate {
  full_name?: string;
  role_name?: RoleName;
  is_active?: boolean;
  password?: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest {
  email: string;
  full_name: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  role: RoleName | string;
}

// i18n
export interface UserPreferencesRead {
  preferred_locale: SupportedLocale;
  preferred_timezone: string;
  preferred_unit_system: UnitSystem;
  updated_at: string;
}

export interface UserPreferencesUpdate {
  preferred_locale?: SupportedLocale;
  preferred_timezone?: string;
  preferred_unit_system?: UnitSystem;
}

export interface LocaleMetadataRead {
  locale: string;
  language: string;
  charset: string;
  text_direction: 'ltr' | 'rtl';
  decimal_separator: string;
  date_format: string;
  time_format: string;
}

export interface ConvertedHardwareSpec {
  name: string;
  metric_value: number;
  metric_unit: string;
  converted_value: number;
  converted_unit: string;
}

export interface LocaleContextResponse {
  metadata: LocaleMetadataRead;
  unit_system: UnitSystem;
  timestamps: Record<string, string>;
  localized_messages: Record<string, string>;
  sample_hardware_specs: ConvertedHardwareSpec[];
  rtl_preview_direction: 'ltr' | 'rtl';
}

// Hardware
export interface GloveRead {
  id: string;
  device_code: string;
  name: string;
  mcu_model: string;
  hand_side: 'right' | 'left' | string;
  mac_address: string | null;
  firmware_version: string;
  power_mode: 'option_a_usbc' | 'option_b_lipo' | string;
  vdd_volts: string | number;
  pullup_ohms: string | number;
  adc_gain_fs_volts: string | number;
  adc_sample_rate_sps: number;
  open_fault_volts: string | number;
  short_fault_volts: string | number;
  rc_filter_cap_nf: string | number;
  is_active: boolean;
  registered_by: string;
  created_at: string;
}

export interface GloveCreate {
  device_code: string;
  name: string;
  mcu_model?: string;
  hand_side?: 'right' | 'left';
  mac_address?: string | null;
  firmware_version?: string;
  power_mode?: 'option_a_usbc' | 'option_b_lipo';
  vdd_volts?: number;
  pullup_ohms?: number;
  adc_gain_fs_volts?: number;
  adc_sample_rate_sps?: number;
  open_fault_volts?: number;
  short_fault_volts?: number;
  rc_filter_cap_nf?: number;
}

export interface HandRead {
  id: string;
  device_code: string;
  name: string;
  mcu_model: string;
  servo_brand: 'feetech' | 'dynamixel' | string;
  servo_model: string;
  mac_address: string | null;
  firmware_version: string;
  wireless_protocol: 'esp_now' | 'ble' | string;
  max_angle_deg: string | number;
  max_speed_deg_s: string | number;
  max_current_ma: string | number;
  contact_current_threshold_ma: string | number;
  link_loss_timeout_ms: number;
  is_active: boolean;
  registered_by: string;
  created_at: string;
}

export interface HandCreate {
  device_code: string;
  name: string;
  mcu_model?: string;
  servo_brand?: 'feetech' | 'dynamixel';
  servo_model: string;
  mac_address?: string | null;
  firmware_version?: string;
  wireless_protocol?: 'esp_now' | 'ble';
  max_angle_deg?: number;
  max_speed_deg_s?: number;
  max_current_ma?: number;
  contact_current_threshold_ma?: number;
  link_loss_timeout_ms?: number;
}

export interface DofChannelRead {
  id: number;
  code: string;
  display_name: string;
  anatomical_joint: string;
  adc_i2c_address: string;
  adc_pin: number;
  is_active: boolean;
}

export interface DofChannelUpdate {
  display_name?: string;
  anatomical_joint?: string;
  is_active?: boolean;
}

// Calibration
export interface CalibrationChannelCreate {
  channel_id: number;
  flat_adc_raw: number;
  bent_adc_raw: number;
  min_angle_deg: number;
  max_angle_deg: number;
  smoothing_alpha: number;
}

export interface CalibrationChannelRead {
  channel_id: number;
  channel_code: string;
  flat_adc_raw: number;
  bent_adc_raw: number;
  flat_voltage_v: number;
  bent_voltage_v: number;
  flat_resistance_ohm: number | null;
  bent_resistance_ohm: number | null;
  flat_sensor_status: string;
  bent_sensor_status: string;
  min_angle_deg: string | number;
  max_angle_deg: string | number;
  smoothing_alpha: string | number;
}

export interface CalibrationCreate {
  glove_id: string;
  profile_name: string;
  notes?: string | null;
  channels: CalibrationChannelCreate[];
}

export interface CalibrationRead {
  id: string;
  operator_id: string;
  glove_id: string;
  profile_name: string;
  calibration_version: number;
  notes: string | null;
  calibrated_at: string;
  channels: CalibrationChannelRead[];
}

export interface CalibrationChannelDrift {
  channel_id: number;
  channel_code: string;
  delta_flat_adc: number;
  delta_bent_adc: number;
  delta_flat_voltage_v: number;
  delta_bent_voltage_v: number;
  delta_flat_resistance_ohm: number | null;
  delta_bent_resistance_ohm: number | null;
}

export interface CalibrationCompareResponse {
  base_calibration_id: string;
  target_calibration_id: string;
  base_version: number;
  target_version: number;
  glove_id: string;
  channel_drifts: CalibrationChannelDrift[];
}

// Analytics
export type DriftVerdict =
  | 'healthy'
  | 'recalibration_advised'
  | 'sensor_degraded'
  | 'insufficient_history';

export interface CalibrationSnapshotPoint {
  calibration_id: string;
  calibration_version: number;
  calibrated_at: string;
  flat_resistance_ohm: number | null;
  bent_resistance_ohm: number | null;
}

export interface ChannelDriftTrend {
  channel_id: number;
  channel_code: string;
  sample_versions: number;
  flat_slope_ohm_per_day: number | null;
  bent_slope_ohm_per_day: number | null;
  flat_drift_pct: number | null;
  bent_drift_pct: number | null;
  dynamic_range_change_pct: number | null;
  verdict: DriftVerdict;
  snapshots: CalibrationSnapshotPoint[];
}

export interface GloveDriftTrendResponse {
  glove_id: string;
  device_code: string;
  profile_count: number;
  overall_verdict: DriftVerdict;
  localized_message: string;
  warning_threshold_pct: number;
  critical_threshold_pct: number;
  channels: ChannelDriftTrend[];
}

export interface DofKinematicMetrics {
  channel_id: number;
  channel_code: string;
  sample_count: number;
  mae_deg: number;
  rmse_deg: number;
  p95_error_deg: number;
  max_error_deg: number;
  pearson_r: number;
  phase_lag_ms: number;
  peak_velocity: number;
  velocity_unit: string;
  mean_current_ma: number;
  peak_current_ma: number;
}

export interface SessionKinematicsResponse {
  session_id: string;
  title: string;
  status: string;
  unit_system: string;
  duration_sec: number;
  fallback_duration_sec: number;
  fallback_ratio_pct: number;
  overall_mae_deg: number | null;
  overall_rmse_deg: number | null;
  peak_velocity: number;
  velocity_limit: number;
  velocity_unit: string;
  peak_servo_current_ma: number;
  contact_threshold_ma: number;
  quality_score: number;
  per_channel: DofKinematicMetrics[];
}

export interface TimeseriesPoint {
  bucket_ts: string;
  channel_id: number;
  channel_code: string;
  mean_target_angle_deg: number;
  mean_actual_angle_deg: number;
  mean_replay_error_deg: number;
  mean_servo_current_ma: number;
  sample_count: number;
}

export interface SessionTimeseriesResponse {
  session_id: string;
  bucket_ms: number;
  points: TimeseriesPoint[];
}

export interface SystemOverviewResponse {
  total_sessions: number;
  valid_sessions: number;
  failed_excluded_sessions: number;
  split_counts: Record<string, number>;
  exclusion_reason_counts: Record<string, number>;
  total_telemetry_samples: number;
  safety_event_counts: Record<string, number>;
  total_models: number;
  active_model_version: string | null;
  mean_valid_replay_error_deg: number | null;
}

export interface AutoSplitRequest {
  train_ratio?: number | null;
}

export interface AutoSplitResponse {
  train_ratio_used: number;
  assigned_train_count: number;
  assigned_held_out_count: number;
  skipped_excluded_count: number;
  train_session_ids: string[];
  held_out_session_ids: string[];
}

// Sessions & Summaries
export type DatasetSplit = 'unassigned' | 'train' | 'held_out';
export type SessionStatus = 'valid' | 'failed_excluded';
export type ExclusionReason = 'operator_flagged' | 'replay_error_exceeded' | 'hardware_fault';
export type EventType =
  | 'fallback_interval'
  | 'wireless_drop'
  | 'contact_halt'
  | 'angle_clamped'
  | 'sensor_open_circuit'
  | 'sensor_short_fault';

export interface EpisodeSummaryRead {
  id: string;
  session_id: string;
  llm_provider: string;
  llm_model_name: string;
  summary_text: string;
  generated_by: string;
  generated_at: string;
}

export interface SessionEventRead {
  id: string;
  session_id: string;
  channel_id: number | null;
  event_type: EventType | string;
  occurred_at: string;
  resolved_at: string | null;
  measured_value: number | null;
  details: string | null;
}

export interface SessionRead {
  id: string;
  operator_id: string;
  glove_id: string;
  hand_id: string;
  calibration_id: string;
  model_id: string;
  title: string;
  sampling_rate_hz: number;
  dataset_split: DatasetSplit | string;
  status: SessionStatus | string;
  exclusion_reason: ExclusionReason | string | null;
  started_at: string;
  ended_at: string;
  duration_sec: number;
  notes: string | null;
  created_at: string;
  sample_count: number;
  mean_replay_error_deg: number | null;
  max_replay_error_deg: number | null;
  mean_servo_current_ma: number | null;
}

export interface SessionDetailRead extends SessionRead {
  events: SessionEventRead[];
  summary: EpisodeSummaryRead | null;
}

export interface SessionUpdate {
  title?: string;
  dataset_split?: DatasetSplit;
  status?: SessionStatus;
  exclusion_reason?: ExclusionReason | null;
  notes?: string | null;
}

// Models & Evaluations
export type ModelKind = 'numerical_baseline' | 'learned_model';
export type ArtifactFormat = 'builtin' | 'onnx' | 'tflite' | 'json_weights';
export type ModelStatus = 'candidate' | 'approved' | 'released' | 'rejected' | 'archived';

export interface ModelRead {
  id: string;
  version_tag: string;
  model_kind: ModelKind | string;
  architecture: string;
  input_dof_count: number;
  artifact_format: ArtifactFormat | string;
  artifact_uri: string | null;
  artifact_sha256: string | null;
  latency_budget_ms: string | number;
  status: ModelStatus | string;
  is_active: boolean;
  training_session_count: number | null;
  description: string | null;
  created_by: string;
  created_at: string;
  released_at: string | null;
}

export interface ModelUpdate {
  architecture?: string;
  latency_budget_ms?: number;
  status?: ModelStatus;
  is_active?: boolean;
  description?: string | null;
}

export interface ModelTrainRequest {
  version_tag: string;
  architecture: string;
  latency_budget_ms?: number;
  description?: string | null;
}

export interface ModelTrainResponse {
  model: ModelRead;
  training_sessions_used: number;
  adapter_name: string;
  train_frame_count: number | null;
  train_mae_deg: number | null;
  train_rmse_deg: number | null;
  train_r2: number | null;
  best_lambda: number | null;
  cv_mae_deg: number | null;
  inference_latency_ms: number | null;
}

export interface EvaluationRead {
  id: string;
  candidate_model_id: string;
  baseline_model_id: string;
  evaluated_by: string;
  held_out_session_count: number;
  candidate_mean_error_deg: string | number;
  baseline_mean_error_deg: string | number;
  passed_gate: boolean;
  evaluated_at: string;
  notes: string | null;
}

export interface EvaluationRunRequest {
  candidate_model_id: string;
  baseline_model_id?: string | null;
  notes?: string | null;
}

export interface ChannelComparisonMetric {
  channel_id: number;
  channel_code: string;
  candidate_mae_deg: number;
  baseline_mae_deg: number;
  candidate_rmse_deg: number;
  baseline_rmse_deg: number;
  candidate_p95_deg: number;
  baseline_p95_deg: number;
}

export interface AutomatedEvaluationResponse {
  evaluation: EvaluationRead;
  candidate_status: string;
  held_out_frame_count: number;
  candidate_rmse_deg: number;
  baseline_rmse_deg: number;
  candidate_p95_deg: number;
  baseline_p95_deg: number;
  improvement_deg: number;
  paired_t_stat: number;
  per_channel: ChannelComparisonMetric[];
}

export interface OfflinePredictResponse {
  model_id: string;
  version_tag: string;
  offline_control_boundary: string;
  predictions: {
    frame_index: number;
    candidate_angles_deg: number[];
    baseline_angles_deg: number[];
    delta_deg: number[];
  }[];
}

// Firmware (Lab 4)
export interface FirmwareReleaseManifest {
  target: 'glove_esp32c3' | 'hand_esp32s3' | string;
  version: string;
  sha256: string;
  min_weights_schema: string;
  changelog: string;
  size_bytes: number;
  released_at: string;
  offline_control_boundary: string;
}

// Admin, Backups, Diagnostics, PKI, GDPR
export interface SystemSettingRead {
  key: string;
  value: string;
  value_type: string;
  description: string;
  updated_by: string | null;
  updated_at: string;
}

export interface AuditLogRead {
  id: string;
  actor_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  status: string;
  ip_address: string | null;
  details: string | null;
  created_at: string;
}

export interface BackupRecordRead {
  id: string;
  filename: string;
  file_path: string;
  size_bytes: number;
  sha256_checksum: string;
  table_count: number;
  total_rows: number;
  schema_revision: string;
  status: string;
  created_by: string;
  created_at: string;
}

export interface BackupVerifyResponse {
  backup_id: string;
  filename: string;
  valid: boolean;
  status: string;
  expected_sha256: string;
  actual_sha256: string | null;
  message: string;
}

export interface BackupRestoreResponse {
  backup_id: string;
  dry_run: boolean;
  status: string;
  restored_settings_count: number;
  snapshot_tables: Record<string, number>;
}

export interface TableStat {
  table_name: string;
  row_count: number;
  total_bytes: number;
}

export interface SystemDiagnosticsResponse {
  postgres_version: string;
  timescaledb_version: string | null;
  hypertable_name: string;
  hypertable_chunks: number;
  active_model_version: string | null;
  backup_count: number;
  active_certificates_count: number;
  tables: TableStat[];
}

export interface ImportDataRequest {
  dry_run: boolean;
  settings?: Record<string, string>;
  gloves?: Record<string, unknown>[];
  hands?: Record<string, unknown>[];
}

export interface ImportDataResponse {
  dry_run: boolean;
  settings_upserted: number;
  gloves_created: number;
  hands_created: number;
  skipped_existing: number;
}

export interface CertificateRead {
  id: string;
  serial_number: string;
  common_name: string;
  cert_type: string;
  device_code: string | null;
  subject_dn: string;
  issuer_dn: string;
  fingerprint_sha256: string;
  not_before: string;
  not_after: string;
  status: string;
  revoked_at: string | null;
  revocation_reason: string | null;
  pem_certificate: string;
  issued_by: string;
  created_at: string;
}

export interface CertificateIssueRequest {
  common_name: string;
  cert_type: 'server_tls' | 'edge_device';
  device_code?: string | null;
  san_dns?: string[];
  valid_days?: number;
}

export interface CertificateIssueResponse {
  certificate: CertificateRead;
  private_key_pem: string;
}

export interface CertificateVerifyResponse {
  certificate_id: string;
  serial_number: string;
  common_name: string;
  signature_valid: boolean;
  within_validity_window: boolean;
  not_revoked: boolean;
  overall_valid: boolean;
  status: string;
}

export interface GdprRequestRead {
  id: string;
  user_id: string;
  request_type: string;
  status: string;
  policy_version: string | null;
  details: string | null;
  requested_by: string;
  created_at: string;
}

export interface GdprAnonymizeResponse {
  user_id: string;
  anonymized_email: string;
  anonymized_at: string;
  preserved_sessions_count: number;
  preserved_calibrations_count: number;
  message: string;
}
