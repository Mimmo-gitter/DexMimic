// REST client for DexMimic FastAPI backend (/api/v1/*)

import type {
  AuditLogRead,
  AutomatedEvaluationResponse,
  AutoSplitRequest,
  AutoSplitResponse,
  BackupRecordRead,
  BackupRestoreResponse,
  BackupVerifyResponse,
  CalibrationCompareResponse,
  CalibrationCreate,
  CalibrationRead,
  CertificateIssueRequest,
  CertificateIssueResponse,
  CertificateRead,
  CertificateVerifyResponse,
  DatasetSplit,
  DofChannelRead,
  DofChannelUpdate,
  EpisodeSummaryRead,
  EvaluationRead,
  EvaluationRunRequest,
  FirmwareReleaseManifest,
  GdprAnonymizeResponse,
  GdprRequestRead,
  GloveCreate,
  GloveDriftTrendResponse,
  GloveRead,
  HandCreate,
  HandRead,
  ImportDataRequest,
  ImportDataResponse,
  LocaleContextResponse,
  LoginRequest,
  ModelRead,
  ModelTrainRequest,
  ModelTrainResponse,
  ModelUpdate,
  OfflinePredictResponse,
  RegisterRequest,
  RoleRead,
  SessionDetailRead,
  SessionEventRead,
  SessionKinematicsResponse,
  SessionRead,
  SessionStatus,
  SessionTimeseriesResponse,
  SessionUpdate,
  SupportedLocale,
  SystemDiagnosticsResponse,
  SystemOverviewResponse,
  SystemSettingRead,
  TokenResponse,
  UnitSystem,
  UserCreate,
  UserPreferencesRead,
  UserPreferencesUpdate,
  UserRead,
  UserUpdate,
} from '../types/api';

const TOKEN_STORAGE_KEY = 'dexmimic_access_token';

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_STORAGE_KEY, token);
    else localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage failures in private browsing
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  auth = true
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has('Content-Type') && options.body && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }
  if (auth) {
    const token = getStoredToken();
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
  }

  const res = await fetch(path, { ...options, headers });

  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (typeof data.detail === 'string') {
        detail = data.detail;
      } else if (Array.isArray(data.detail)) {
        detail = data.detail
          .map((e) =>
            typeof e === 'object' && e && 'msg' in e ? String((e as { msg: unknown }).msg) : JSON.stringify(e)
          )
          .join('; ');
      }
    } catch {
      // keep default status text
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

async function downloadFile(path: string, fallbackFilename: string): Promise<{
  filename: string;
  sha256: string | null;
  sizeBytes: number;
}> {
  const headers = new Headers();
  const token = getStoredToken();
  if (token) headers.set('Authorization', `Bearer ${token}`);

  const res = await fetch(path, { headers });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const d = (await res.json()) as { detail?: string };
      if (d.detail) detail = d.detail;
    } catch {
      // ignore
    }
    throw new ApiError(res.status, detail);
  }

  const blob = await res.blob();
  const disposition = res.headers.get('Content-Disposition') || '';
  const match = /filename="([^"]+)"/.exec(disposition);
  const filename = match?.[1] || fallbackFilename;
  const sha256 =
    res.headers.get('X-Artifact-SHA256') ||
    res.headers.get('X-Backup-SHA256') ||
    res.headers.get('X-Firmware-SHA256');

  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);

  return { filename, sha256, sizeBytes: blob.size };
}

export const api = {
  // Health
  health: () => request<{ status: string }>('/health', {}, false),

  // Auth
  login: (payload: LoginRequest) =>
    request<TokenResponse>('/api/v1/auth/login', { method: 'POST', body: JSON.stringify(payload) }, false),
  register: (payload: RegisterRequest) =>
    request<UserRead>('/api/v1/auth/register', { method: 'POST', body: JSON.stringify(payload) }, false),
  me: () => request<UserRead>('/api/v1/auth/me'),

  // i18n Preferences
  getPreferences: () => request<UserPreferencesRead>('/api/v1/i18n/preferences'),
  updatePreferences: (payload: UserPreferencesUpdate) =>
    request<UserPreferencesRead>('/api/v1/i18n/preferences', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  getLocaleContext: (lang?: SupportedLocale, units?: UnitSystem, tz?: string) => {
    const q = new URLSearchParams();
    if (lang) q.set('lang', lang);
    if (units) q.set('units', units);
    if (tz) q.set('tz', tz);
    return request<LocaleContextResponse>(`/api/v1/i18n/locale?${q.toString()}`);
  },

  // Analytics
  getOverview: () => request<SystemOverviewResponse>('/api/v1/analytics/overview'),
  getGloveDriftTrend: (gloveId: string, lang?: SupportedLocale) => {
    const q = lang ? `?lang=${encodeURIComponent(lang)}` : '';
    return request<GloveDriftTrendResponse>(`/api/v1/analytics/gloves/${gloveId}/drift-trend${q}`);
  },
  getSessionKinematics: (sessionId: string, units?: UnitSystem) => {
    const q = units ? `?units=${units}` : '';
    return request<SessionKinematicsResponse>(`/api/v1/analytics/sessions/${sessionId}/kinematics${q}`);
  },
  getSessionTimeseries: (sessionId: string, bucketMs = 200, channelId?: number) => {
    const q = new URLSearchParams({ bucket_ms: String(bucketMs) });
    if (channelId) q.set('channel_id', String(channelId));
    return request<SessionTimeseriesResponse>(
      `/api/v1/analytics/sessions/${sessionId}/timeseries?${q.toString()}`
    );
  },

  // Hardware
  listGloves: () => request<GloveRead[]>('/api/v1/gloves'),
  createGlove: (payload: GloveCreate) =>
    request<GloveRead>('/api/v1/gloves', { method: 'POST', body: JSON.stringify(payload) }),
  deleteGlove: (id: string) => request<void>(`/api/v1/gloves/${id}`, { method: 'DELETE' }),
  listHands: () => request<HandRead[]>('/api/v1/hands'),
  createHand: (payload: HandCreate) =>
    request<HandRead>('/api/v1/hands', { method: 'POST', body: JSON.stringify(payload) }),
  deleteHand: (id: string) => request<void>(`/api/v1/hands/${id}`, { method: 'DELETE' }),
  listDofChannels: () => request<DofChannelRead[]>('/api/v1/dof-channels'),
  updateDofChannel: (id: number, payload: DofChannelUpdate) =>
    request<DofChannelRead>(`/api/v1/dof-channels/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  // Calibrations
  listCalibrations: (gloveId?: string) => {
    const q = gloveId ? `?glove_id=${encodeURIComponent(gloveId)}` : '';
    return request<CalibrationRead[]>(`/api/v1/calibrations${q}`);
  },
  createCalibration: (payload: CalibrationCreate) =>
    request<CalibrationRead>('/api/v1/calibrations', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  compareCalibrations: (baseId: string, targetId: string) =>
    request<CalibrationCompareResponse>(
      `/api/v1/calibrations/compare?base_id=${encodeURIComponent(baseId)}&target_id=${encodeURIComponent(targetId)}`
    ),
  deleteCalibration: (id: string) =>
    request<void>(`/api/v1/calibrations/${id}`, { method: 'DELETE' }),

  // Sessions
  listSessions: (params?: { status?: SessionStatus | ''; dataset_split?: DatasetSplit | ''; limit?: number }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set('status', params.status);
    if (params?.dataset_split) q.set('dataset_split', params.dataset_split);
    q.set('limit', String(params?.limit ?? 100));
    return request<SessionRead[]>(`/api/v1/sessions?${q.toString()}`);
  },
  getSession: (id: string) => request<SessionDetailRead>(`/api/v1/sessions/${id}`),
  updateSession: (id: string, payload: SessionUpdate) =>
    request<SessionRead>(`/api/v1/sessions/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  listSessionEvents: (id: string) => request<SessionEventRead[]>(`/api/v1/sessions/${id}/events`),
  autoSplitSessions: (payload: AutoSplitRequest = { train_ratio: 0.7 }) =>
    request<AutoSplitResponse>('/api/v1/sessions/auto-split', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  generateSummary: (sessionId: string, lang: SupportedLocale) =>
    request<EpisodeSummaryRead>(`/api/v1/sessions/${sessionId}/summary?lang=${encodeURIComponent(lang)}`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),
  updateSummary: (sessionId: string, summaryText: string) =>
    request<EpisodeSummaryRead>(`/api/v1/sessions/${sessionId}/summary`, {
      method: 'PUT',
      body: JSON.stringify({ summary_text: summaryText }),
    }),
  deleteSummary: (sessionId: string) =>
    request<void>(`/api/v1/sessions/${sessionId}/summary`, { method: 'DELETE' }),

  // Models & Evaluations
  listModels: () => request<ModelRead[]>('/api/v1/models'),
  getActiveModel: () => request<ModelRead>('/api/v1/models/active'),
  trainModel: (payload: ModelTrainRequest) =>
    request<ModelTrainResponse>('/api/v1/models/train', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateModel: (id: string, payload: ModelUpdate) =>
    request<ModelRead>(`/api/v1/models/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  rollbackModel: (targetModelId?: string | null) =>
    request<ModelRead>('/api/v1/models/rollback', {
      method: 'POST',
      body: JSON.stringify({ target_model_id: targetModelId || null }),
    }),
  downloadModelArtifact: (id: string, versionTag: string) =>
    downloadFile(`/api/v1/models/${id}/artifact`, `dexmimic-${versionTag}.json`),
  predictOffline: (id: string, frames: number[][]) =>
    request<OfflinePredictResponse>(`/api/v1/models/${id}/predict-offline`, {
      method: 'POST',
      body: JSON.stringify({
        frames: frames.map((glove_calibrated_norm) => ({ glove_calibrated_norm })),
      }),
    }),
  listEvaluations: (candidateId?: string) => {
    const q = candidateId ? `?candidate_model_id=${encodeURIComponent(candidateId)}` : '';
    return request<EvaluationRead[]>(`/api/v1/evaluations${q}`);
  },
  runEvaluation: (payload: EvaluationRunRequest) =>
    request<AutomatedEvaluationResponse>('/api/v1/evaluations/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Firmware (Lab 4)
  listFirmwareReleases: () => request<FirmwareReleaseManifest[]>('/api/v1/firmware/releases'),
  downloadFirmwareBundle: (target: string, version: string) =>
    downloadFile(`/api/v1/firmware/releases/${target}/${version}/bundle`, `${target}-${version}.json`),

  // Users & Roles (Admin)
  listRoles: () => request<RoleRead[]>('/api/v1/roles'),
  listUsers: () => request<UserRead[]>('/api/v1/users'),
  createUser: (payload: UserCreate) =>
    request<UserRead>('/api/v1/users', { method: 'POST', body: JSON.stringify(payload) }),
  updateUser: (id: string, payload: UserUpdate) =>
    request<UserRead>(`/api/v1/users/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteUser: (id: string) => request<void>(`/api/v1/users/${id}`, { method: 'DELETE' }),

  // Admin: Settings, Audit, Diagnostics
  listSettings: () => request<SystemSettingRead[]>('/api/v1/admin/settings'),
  updateSetting: (key: string, value: string) =>
    request<SystemSettingRead>(`/api/v1/admin/settings/${encodeURIComponent(key)}`, {
      method: 'PATCH',
      body: JSON.stringify({ value }),
    }),
  listAuditLogs: (limit = 100) =>
    request<AuditLogRead[]>(`/api/v1/admin/audit-logs?limit=${limit}`),
  getDiagnostics: () => request<SystemDiagnosticsResponse>('/api/v1/admin/diagnostics'),

  // Admin: Backups
  listBackups: () => request<BackupRecordRead[]>('/api/v1/admin/backups'),
  createBackup: () => request<BackupRecordRead>('/api/v1/admin/backups', { method: 'POST' }),
  verifyBackup: (id: string, lang: SupportedLocale) =>
    request<BackupVerifyResponse>(`/api/v1/admin/backups/${id}/verify?lang=${lang}`, {
      method: 'POST',
    }),
  restoreBackup: (id: string, dryRun = true) =>
    request<BackupRestoreResponse>(`/api/v1/admin/backups/${id}/restore`, {
      method: 'POST',
      body: JSON.stringify({ dry_run: dryRun }),
    }),
  downloadBackup: (id: string, filename: string) =>
    downloadFile(`/api/v1/admin/backups/${id}/download`, filename),
  deleteBackup: (id: string) => request<void>(`/api/v1/admin/backups/${id}`, { method: 'DELETE' }),

  // Admin: Export / Import
  exportData: (scope: 'all' | 'sessions' | 'settings' | 'hardware', fmt: 'json' | 'csv', excludeFailed: boolean, units: UnitSystem) => {
    const q = new URLSearchParams({
      scope,
      fmt,
      exclude_failed: String(excludeFailed),
      units,
    });
    return downloadFile(`/api/v1/admin/export?${q.toString()}`, `dexmimic_${scope}.${fmt}`);
  },
  importData: (payload: ImportDataRequest) =>
    request<ImportDataResponse>('/api/v1/admin/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Admin: X.509 PKI
  listCertificates: () => request<CertificateRead[]>('/api/v1/admin/certificates'),
  issueCertificate: (payload: CertificateIssueRequest) =>
    request<CertificateIssueResponse>('/api/v1/admin/certificates/issue', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  verifyCertificate: (id: string) =>
    request<CertificateVerifyResponse>(`/api/v1/admin/certificates/${id}/verify`),
  rotateCertificate: (id: string, validDays = 365) =>
    request<CertificateIssueResponse>(`/api/v1/admin/certificates/${id}/rotate`, {
      method: 'POST',
      body: JSON.stringify({ valid_days: validDays }),
    }),
  revokeCertificate: (id: string, reason = 'key_compromise') =>
    request<CertificateRead>(`/api/v1/admin/certificates/${id}/revoke`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  downloadCrl: () => downloadFile('/api/v1/admin/certificates/crl', 'dexmimic_ca.crl.pem'),

  // GDPR
  recordConsent: (granted: boolean) =>
    request<GdprRequestRead>('/api/v1/gdpr/consent', {
      method: 'POST',
      body: JSON.stringify({ granted }),
    }),
  exportMyData: () => request<Record<string, unknown>>('/api/v1/gdpr/my-data'),
  eraseMe: () => request<GdprAnonymizeResponse>('/api/v1/gdpr/erase-me', { method: 'POST' }),
  adminExportUserData: (userId: string) =>
    request<Record<string, unknown>>(`/api/v1/admin/gdpr/users/${userId}/export`),
  adminAnonymizeUser: (userId: string) =>
    request<GdprAnonymizeResponse>(`/api/v1/admin/gdpr/users/${userId}/anonymize`, {
      method: 'POST',
    }),
};
