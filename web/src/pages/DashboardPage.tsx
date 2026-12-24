import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  BrainCircuit,
  CheckCircle2,
  Cpu,
  Database,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';
import { api, ApiError } from '../lib/api';
import { edgeApi } from '../lib/iot';
import { formatDateTime, formatNumber, shortHash } from '../lib/format';
import { MetricCard } from '../components/MetricCard';
import { safetyStateTone, StatusBadge } from '../components/StatusBadge';
import type { ModelRead, SessionRead, SystemOverviewResponse } from '../types/api';
import type { EdgeStatus } from '../types/iot';

export function DashboardPage() {
  const { locale, timezone, t } = useI18n();
  const [overview, setOverview] = useState<SystemOverviewResponse | null>(null);
  const [activeModel, setActiveModel] = useState<ModelRead | null>(null);
  const [sessions, setSessions] = useState<SessionRead[]>([]);
  const [edgeStatus, setEdgeStatus] = useState<EdgeStatus | null>(null);
  const [edgeErr, setEdgeErr] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, sess] = await Promise.all([
        api.getOverview(),
        api.listSessions({ limit: 6 }),
      ]);
      setOverview(ov);
      setSessions(sess);
      try {
        setActiveModel(await api.getActiveModel());
      } catch {
        setActiveModel(null);
      }
      try {
        const es = await edgeApi.getStatus();
        setEdgeStatus(es);
        setEdgeErr(false);
      } catch {
        setEdgeStatus(null);
        setEdgeErr(true);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const safetyEntries = Object.entries(overview?.safety_event_counts ?? {});
  const splitEntries = Object.entries(overview?.split_counts ?? {});
  const exclusionEntries = Object.entries(overview?.exclusion_reason_counts ?? {});

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">{t.dashboard.title}</h1>
          <p className="page-subtitle">{t.dashboard.subtitle}</p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn" onClick={() => void loadAll()} disabled={loading}>
            <RefreshCw size={14} />
            {t.app.refresh}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      <div className="grid-kpi">
        <MetricCard
          label={t.dashboard.totalSessions}
          value={overview?.total_sessions ?? '—'}
          hint={`${t.dashboard.validSessions}: ${overview?.valid_sessions ?? 0}`}
          icon={<Activity size={16} color="#0f4c81" />}
        />
        <MetricCard
          label={t.dashboard.validSessions}
          value={overview?.valid_sessions ?? '—'}
          tone="ok"
          hint={`train: ${overview?.split_counts?.train ?? 0} · held_out: ${overview?.split_counts?.held_out ?? 0}`}
          icon={<CheckCircle2 size={16} color="#0b7a5c" />}
        />
        <MetricCard
          label={t.dashboard.excludedSessions}
          value={overview?.failed_excluded_sessions ?? '—'}
          tone={(overview?.failed_excluded_sessions ?? 0) > 0 ? 'warn' : 'ok'}
          hint="BR-I-01 auto/operator"
          icon={<AlertTriangle size={16} color="#b46908" />}
        />
        <MetricCard
          label={t.dashboard.totalSamples}
          value={overview ? formatNumber(overview.total_telemetry_samples, 0, locale) : '—'}
          tone="info"
          hint="TimescaleDB hypertable"
          icon={<Database size={16} color="#1d5ba8" />}
        />
        <MetricCard
          label={t.dashboard.meanError}
          value={
            overview?.mean_valid_replay_error_deg !== null &&
            overview?.mean_valid_replay_error_deg !== undefined
              ? `${formatNumber(overview.mean_valid_replay_error_deg, 2, locale)}°`
              : '—'
          }
          hint="E_replay = |target − actual|"
          icon={<ShieldAlert size={16} color="#0f4c81" />}
        />
      </div>

      <div className="grid-2">
        {/* Active Model Card */}
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">
              <BrainCircuit size={16} color="#0f4c81" />
              {t.dashboard.activeModel}
            </h2>
            <Link to="/models" className="btn btn-sm">
              {t.dashboard.openModels}
            </Link>
          </div>
          {activeModel ? (
            <div className="stack" style={{ gap: 8 }}>
              <div className="row-between">
                <span style={{ fontSize: 18, fontWeight: 700 }} className="mono">
                  {activeModel.version_tag}
                </span>
                <div className="row">
                  <StatusBadge tone="ok">{t.models.active}</StatusBadge>
                  <StatusBadge tone="info">{activeModel.architecture}</StatusBadge>
                </div>
              </div>
              <div className="form-grid" style={{ fontSize: 12.5 }}>
                <div>
                  <span style={{ color: 'var(--text-muted)' }}>{t.dashboard.latencyBudget}: </span>
                  <strong className="tabular">{formatNumber(activeModel.latency_budget_ms, 1, locale)} ms</strong>
                </div>
                <div>
                  <span style={{ color: 'var(--text-muted)' }}>Format: </span>
                  <strong className="mono">{activeModel.artifact_format}</strong>
                </div>
                <div>
                  <span style={{ color: 'var(--text-muted)' }}>SHA-256: </span>
                  <span className="mono">{shortHash(activeModel.artifact_sha256, 10)}</span>
                </div>
                <div>
                  <span style={{ color: 'var(--text-muted)' }}>Released: </span>
                  <span>{formatDateTime(activeModel.released_at, locale, timezone)}</span>
                </div>
              </div>
              {activeModel.description && (
                <p style={{ margin: 0, fontSize: 12.5, color: 'var(--text-secondary)' }}>
                  {activeModel.description}
                </p>
              )}
            </div>
          ) : (
            <div className="empty-state">{t.dashboard.noActiveModel}</div>
          )}
        </section>

        {/* Live IoT Edge Status */}
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">
              <Cpu size={16} color="#0f4c81" />
              {t.dashboard.edgeStatusTitle}
            </h2>
            <Link to="/iot" className="btn btn-sm">
              {t.dashboard.openIot}
            </Link>
          </div>
          {edgeErr || !edgeStatus ? (
            <div className="alert alert-warn">
              <AlertTriangle size={16} style={{ flexShrink: 0 }} />
              <span>{t.app.edgeOffline} (/edge/status)</span>
            </div>
          ) : (
            <div className="form-grid" style={{ gap: 10 }}>
              <div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{t.dashboard.safetyState}</div>
                <StatusBadge tone={safetyStateTone(edgeStatus.safety_state || 'normal')}>
                  {edgeStatus.safety_state || 'normal'}
                </StatusBadge>
              </div>
              <div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{t.dashboard.translatorSource}</div>
                {(() => {
                  const source =
                    edgeStatus.model_runtime?.active_source ||
                    (edgeStatus.model_runtime?.loaded ? 'learned' : 'baseline_fallback');
                  return (
                    <StatusBadge tone={source === 'baseline_fallback' ? 'warn' : 'ok'}>
                      {source}
                      {edgeStatus.model_runtime?.version_tag ? ` (${edgeStatus.model_runtime.version_tag})` : ''}
                    </StatusBadge>
                  );
                })()}
              </div>
              <div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>Device / FW</div>
                <div className="mono" style={{ fontWeight: 600 }}>
                  {edgeStatus.device_code || 'GLOVE-XIAO-01'} · v{edgeStatus.firmware_version || '—'}
                </div>
              </div>
              <div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{t.dashboard.offlineQueue}</div>
                <div className="tabular" style={{ fontWeight: 700 }}>
                  {edgeStatus.offline_queue?.sessions ?? 0}
                </div>
              </div>
              <div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>API / MQTT</div>
                <div className="row" style={{ gap: 4 }}>
                  <StatusBadge tone={edgeStatus.api_online ? 'ok' : 'warn'}>
                    API: {edgeStatus.api_online ? 'ON' : 'OFF'}
                  </StatusBadge>
                  <StatusBadge tone={edgeStatus.mqtt_connected ? 'ok' : 'warn'}>
                    MQTT: {edgeStatus.mqtt_connected ? 'ON' : 'OFF'}
                  </StatusBadge>
                </div>
              </div>
              <div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{t.iot.inferenceLatency}</div>
                <div className="tabular" style={{ fontWeight: 700 }}>
                  {formatNumber(edgeStatus.model_runtime?.latency_stats?.mean_ms ?? 0, 2, locale)}{' '}
                  ms
                </div>
              </div>
            </div>
          )}
        </section>
      </div>

      <div className="grid-3">
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">{t.dashboard.safetyEventsTitle}</h2>
          </div>
          {safetyEntries.length === 0 ? (
            <div className="empty-state">{t.app.noData}</div>
          ) : (
            <div className="stack" style={{ gap: 6 }}>
              {safetyEntries.map(([k, v]) => (
                <div key={k} className="row-between">
                  <span className="mono">{k}</span>
                  <StatusBadge tone={k.includes('fault') || k.includes('halt') ? 'danger' : 'warn'}>
                    {v}
                  </StatusBadge>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card">
          <div className="card-header">
            <h2 className="card-title">{t.dashboard.splitBreakdownTitle}</h2>
          </div>
          {splitEntries.length === 0 ? (
            <div className="empty-state">{t.app.noData}</div>
          ) : (
            <div className="stack" style={{ gap: 6 }}>
              {splitEntries.map(([k, v]) => (
                <div key={k} className="row-between">
                  <span className="mono">{k}</span>
                  <StatusBadge tone={k === 'held_out' ? 'info' : k === 'train' ? 'ok' : 'neutral'}>
                    {v}
                  </StatusBadge>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card">
          <div className="card-header">
            <h2 className="card-title">{t.dashboard.exclusionBreakdownTitle}</h2>
          </div>
          {exclusionEntries.length === 0 ? (
            <div className="empty-state">{t.app.noData}</div>
          ) : (
            <div className="stack" style={{ gap: 6 }}>
              {exclusionEntries.map(([k, v]) => (
                <div key={k} className="row-between">
                  <span className="mono">{k}</span>
                  <StatusBadge tone="danger">{v}</StatusBadge>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Recent Sessions */}
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">{t.dashboard.recentSessionsTitle}</h2>
          <Link to="/sessions" className="btn btn-sm">
            {t.dashboard.viewAll}
          </Link>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Title</th>
                <th>{t.app.status}</th>
                <th>{t.sessions.split}</th>
                <th>{t.sessions.samples}</th>
                <th>{t.sessions.meanErr}</th>
                <th>{t.sessions.duration}</th>
                <th>Started</th>
              </tr>
            </thead>
            <tbody>
              {sessions.length === 0 ? (
                <tr>
                  <td colSpan={7} className="empty-state">
                    {t.app.noData}
                  </td>
                </tr>
              ) : (
                sessions.map((s) => (
                  <tr key={s.id}>
                    <td style={{ fontWeight: 600 }}>{s.title}</td>
                    <td>
                      <StatusBadge tone={s.status === 'valid' ? 'ok' : 'danger'}>
                        {s.status}
                      </StatusBadge>
                    </td>
                    <td>
                      <StatusBadge tone={s.dataset_split === 'held_out' ? 'info' : s.dataset_split === 'train' ? 'ok' : 'neutral'}>
                        {s.dataset_split}
                      </StatusBadge>
                    </td>
                    <td className="tabular">{formatNumber(s.sample_count, 0, locale)}</td>
                    <td className="tabular">
                      {s.mean_replay_error_deg !== null ? `${formatNumber(s.mean_replay_error_deg, 2, locale)}°` : '—'}
                    </td>
                    <td className="tabular">{formatNumber(s.duration_sec, 1, locale)} s</td>
                    <td className="tabular" style={{ whiteSpace: 'nowrap' }}>
                      {formatDateTime(s.started_at, locale, timezone)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
