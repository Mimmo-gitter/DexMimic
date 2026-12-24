import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertTriangle,
  CheckCircle2,
  FileText,
  RefreshCw,
  ShieldCheck,
  Split,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useI18n } from '../i18n/I18nContext';
import { useToast } from '../components/Toast';
import { api, ApiError } from '../lib/api';
import { DOF_LABELS, formatDateTime, formatNumber } from '../lib/format';
import { StatusBadge } from '../components/StatusBadge';
import type {
  DatasetSplit,
  ExclusionReason,
  SessionDetailRead,
  SessionKinematicsResponse,
  SessionRead,
  SessionStatus,
  SessionTimeseriesResponse,
} from '../types/api';

export function SessionsPage() {
  const { user } = useAuth();
  const { locale, units, timezone, t } = useI18n();
  const toast = useToast();

  const [sessions, setSessions] = useState<SessionRead[]>([]);
  const [statusFilter, setStatusFilter] = useState<SessionStatus | ''>('');
  const [splitFilter, setSplitFilter] = useState<DatasetSplit | ''>('');
  const [selectedId, setSelectedId] = useState<string>('');
  const [detail, setDetail] = useState<SessionDetailRead | null>(null);
  const [kinematics, setKinematics] = useState<SessionKinematicsResponse | null>(null);
  const [timeseries, setTimeseries] = useState<SessionTimeseriesResponse | null>(null);
  const [chartChannel, setChartChannel] = useState<number>(3);
  const [exclReason, setExclReason] = useState<ExclusionReason>('operator_flagged');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canResearch = user?.role.name === 'researcher' || user?.role.name === 'maintainer';

  const loadList = useCallback(async () => {
    setError(null);
    try {
      const list = await api.listSessions({
        status: statusFilter,
        dataset_split: splitFilter,
        limit: 100,
      });
      setSessions(list);
      if (list.length > 0) {
        setSelectedId((prev) => (list.some((s) => s.id === prev) ? prev : list[0].id));
      } else {
        setSelectedId('');
        setDetail(null);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    }
  }, [statusFilter, splitFilter]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  const loadDetail = useCallback(async (sessionId: string) => {
    if (!sessionId) return;
    try {
      const [det, kin, ts] = await Promise.all([
        api.getSession(sessionId),
        api.getSessionKinematics(sessionId, units).catch(() => null),
        api.getSessionTimeseries(sessionId, 200, chartChannel).catch(() => null),
      ]);
      setDetail(det);
      setKinematics(kin);
      setTimeseries(ts);
    } catch (err) {
      toast.push(err instanceof ApiError ? err.detail : String(err), 'danger');
    }
  }, [units, chartChannel, toast]);

  useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId);
    }
  }, [selectedId, loadDetail]);

  const handleAutoSplit = async () => {
    setBusy(true);
    try {
      const res = await api.autoSplitSessions({ train_ratio: 0.7 });
      toast.push(
        `${t.sessions.autoSplitResult}: train=${res.assigned_train_count}, held_out=${res.assigned_held_out_count}, skipped=${res.skipped_excluded_count}`,
        'ok'
      );
      await loadList();
    } catch (err) {
      toast.push(err instanceof ApiError ? err.detail : String(err), 'danger');
    } finally {
      setBusy(false);
    }
  };

  const handleToggleExcluded = async () => {
    if (!detail) return;
    setBusy(true);
    try {
      if (detail.status === 'valid') {
        await api.updateSession(detail.id, {
          status: 'failed_excluded',
          exclusion_reason: exclReason,
        });
        toast.push(`Marked "${detail.title}" as failed_excluded (${exclReason})`, 'warn');
      } else {
        await api.updateSession(detail.id, {
          status: 'valid',
          exclusion_reason: null,
        });
        toast.push(`Restored "${detail.title}" as valid`, 'ok');
      }
      await loadList();
      await loadDetail(detail.id);
    } catch (err) {
      toast.push(err instanceof ApiError ? err.detail : String(err), 'danger');
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateSummary = async () => {
    if (!detail) return;
    setBusy(true);
    try {
      const summary = await api.generateSummary(detail.id, locale);
      setDetail((prev) => (prev ? { ...prev, summary } : prev));
      toast.push('Episode summary generated (MF-10, read-only)', 'ok');
    } catch (err) {
      toast.push(err instanceof ApiError ? err.detail : String(err), 'danger');
    } finally {
      setBusy(false);
    }
  };

  const chartData = useMemo(() => {
    if (!timeseries) return [];
    const startMs = timeseries.points.length > 0 ? new Date(timeseries.points[0].bucket_ts).getTime() : 0;
    return timeseries.points.map((pt) => ({
      t: `${((new Date(pt.bucket_ts).getTime() - startMs) / 1000).toFixed(1)}s`,
      target: Number(pt.mean_target_angle_deg.toFixed(2)),
      actual: Number(pt.mean_actual_angle_deg.toFixed(2)),
      error: Number(pt.mean_replay_error_deg.toFixed(2)),
      current: Number(pt.mean_servo_current_ma.toFixed(1)),
    }));
  }, [timeseries]);

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">{t.sessions.title}</h1>
          <p className="page-subtitle">{t.sessions.subtitle}</p>
        </div>
        <div className="page-actions">
          <select
            className="select"
            style={{ width: 145 }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as SessionStatus | '')}
            aria-label={t.sessions.filterStatus}
          >
            <option value="">{t.sessions.filterStatus}: {t.sessions.all}</option>
            <option value="valid">{t.sessions.valid}</option>
            <option value="failed_excluded">{t.sessions.failedExcluded}</option>
          </select>
          <select
            className="select"
            style={{ width: 150 }}
            value={splitFilter}
            onChange={(e) => setSplitFilter(e.target.value as DatasetSplit | '')}
            aria-label={t.sessions.filterSplit}
          >
            <option value="">{t.sessions.filterSplit}: {t.sessions.all}</option>
            <option value="train">{t.sessions.train}</option>
            <option value="held_out">{t.sessions.heldOut}</option>
            <option value="unassigned">{t.sessions.unassigned}</option>
          </select>
          {canResearch && (
            <button type="button" className="btn btn-primary" onClick={() => void handleAutoSplit()} disabled={busy}>
              <Split size={14} />
              {t.sessions.autoSplit}
            </button>
          )}
          <button type="button" className="btn" onClick={() => void loadList()}>
            <RefreshCw size={14} />
            {t.app.refresh}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      {/* Catalogue Table */}
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">{t.sessions.catalogueTitle} ({sessions.length})</h2>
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
                <th>Max E_replay</th>
                <th>{t.sessions.duration}</th>
                <th>Started</th>
              </tr>
            </thead>
            <tbody>
              {sessions.length === 0 ? (
                <tr>
                  <td colSpan={8} className="empty-state">{t.app.noData}</td>
                </tr>
              ) : (
                sessions.map((s) => (
                  <tr
                    key={s.id}
                    className={`clickable ${selectedId === s.id ? 'selected' : ''}`}
                    onClick={() => setSelectedId(s.id)}
                  >
                    <td style={{ fontWeight: 600 }}>{s.title}</td>
                    <td>
                      <StatusBadge tone={s.status === 'valid' ? 'ok' : 'danger'}>
                        {s.status}
                        {s.exclusion_reason ? ` (${s.exclusion_reason})` : ''}
                      </StatusBadge>
                    </td>
                    <td>
                      <StatusBadge
                        tone={s.dataset_split === 'held_out' ? 'info' : s.dataset_split === 'train' ? 'ok' : 'neutral'}
                      >
                        {s.dataset_split}
                      </StatusBadge>
                    </td>
                    <td className="tabular">{formatNumber(s.sample_count, 0, locale)}</td>
                    <td className="tabular">
                      {s.mean_replay_error_deg !== null ? `${formatNumber(s.mean_replay_error_deg, 2, locale)}°` : '—'}
                    </td>
                    <td className="tabular">
                      {s.max_replay_error_deg !== null ? `${formatNumber(s.max_replay_error_deg, 2, locale)}°` : '—'}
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

      {/* Session Detail Panel */}
      {!detail ? (
        <section className="card">
          <div className="empty-state">{t.sessions.selectHint}</div>
        </section>
      ) : (
        <div className="stack">
          <section className="card">
            <div className="card-header">
              <div className="row">
                <h2 className="card-title">{detail.title}</h2>
                <StatusBadge tone={detail.status === 'valid' ? 'ok' : 'danger'}>
                  {detail.status}
                </StatusBadge>
                <StatusBadge tone={detail.dataset_split === 'held_out' ? 'info' : detail.dataset_split === 'train' ? 'ok' : 'neutral'}>
                  {detail.dataset_split}
                </StatusBadge>
              </div>
              <div className="row">
                {detail.status === 'valid' && (
                  <select
                    className="select"
                    style={{ width: 175 }}
                    value={exclReason}
                    onChange={(e) => setExclReason(e.target.value as ExclusionReason)}
                    aria-label={t.sessions.exclusionReason}
                  >
                    <option value="operator_flagged">operator_flagged</option>
                    <option value="replay_error_exceeded">replay_error_exceeded</option>
                    <option value="hardware_fault">hardware_fault</option>
                  </select>
                )}
                <button
                  type="button"
                  className={detail.status === 'valid' ? 'btn btn-danger-outline btn-sm' : 'btn btn-ok btn-sm'}
                  onClick={() => void handleToggleExcluded()}
                  disabled={busy}
                >
                  {detail.status === 'valid' ? (
                    <>
                      <AlertTriangle size={13} />
                      {t.sessions.markExcluded}
                    </>
                  ) : (
                    <>
                      <CheckCircle2 size={13} />
                      {t.sessions.restoreValid}
                    </>
                  )}
                </button>
              </div>
            </div>

            {kinematics && (
              <div className="grid-kpi" style={{ marginBottom: 0 }}>
                <div className="kpi-card ok">
                  <div className="kpi-label">{t.sessions.qualityScore}</div>
                  <div className="kpi-value">{formatNumber(kinematics.quality_score, 1, locale)}</div>
                  <div className="kpi-hint">0–100 composite</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">MAE / RMSE</div>
                  <div className="kpi-value" style={{ fontSize: 19 }}>
                    {formatNumber(kinematics.overall_mae_deg, 2, locale)}° / {formatNumber(kinematics.overall_rmse_deg, 2, locale)}°
                  </div>
                  <div className="kpi-hint">Overall replay accuracy</div>
                </div>
                <div className="kpi-card info">
                  <div className="kpi-label">{t.sessions.peakVelocity}</div>
                  <div className="kpi-value" style={{ fontSize: 19 }}>
                    {formatNumber(kinematics.peak_velocity, 1, locale)} {kinematics.velocity_unit}
                  </div>
                  <div className="kpi-hint">Limit: {kinematics.velocity_limit} {kinematics.velocity_unit}</div>
                </div>
                <div className={`kpi-card ${kinematics.peak_servo_current_ma > kinematics.contact_threshold_ma ? 'danger' : 'ok'}`}>
                  <div className="kpi-label">{t.sessions.peakCurrent}</div>
                  <div className="kpi-value" style={{ fontSize: 19 }}>
                    {formatNumber(kinematics.peak_servo_current_ma, 0, locale)} mA
                  </div>
                  <div className="kpi-hint">Contact: {kinematics.contact_threshold_ma} mA</div>
                </div>
                <div className={`kpi-card ${kinematics.fallback_ratio_pct > 0 ? 'warn' : 'ok'}`}>
                  <div className="kpi-label">{t.sessions.fallbackRatio}</div>
                  <div className="kpi-value" style={{ fontSize: 19 }}>
                    {formatNumber(kinematics.fallback_ratio_pct, 1, locale)}%
                  </div>
                  <div className="kpi-hint">{formatNumber(kinematics.fallback_duration_sec, 2, locale)} s</div>
                </div>
              </div>
            )}
          </section>

          {/* Charts */}
          <div className="grid-2">
            <section className="card">
              <div className="card-header">
                <h3 className="card-title">{t.sessions.trajectoryTitle}</h3>
                <select
                  className="select"
                  style={{ width: 160 }}
                  value={chartChannel}
                  onChange={(e) => setChartChannel(Number(e.target.value))}
                >
                  {Object.entries(DOF_LABELS).map(([id, info]) => (
                    <option key={id} value={id}>
                      {id}: {info.code}
                    </option>
                  ))}
                </select>
              </div>
              {chartData.length === 0 ? (
                <div className="empty-state">{t.app.noData}</div>
              ) : (
                <div className="chart-box">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#dce4ed" />
                      <XAxis dataKey="t" tick={{ fontSize: 11 }} />
                      <YAxis domain={[0, 85]} unit="°" tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <ReferenceLine y={80} stroke="#b42318" strokeDasharray="4 4" label={{ value: '80° clamp', fill: '#b42318', fontSize: 10, position: 'insideTopRight' }} />
                      <Line type="monotone" dataKey="target" name={t.sessions.targetAngle} stroke="#0f4c81" strokeWidth={2} dot={false} />
                      <Line type="monotone" dataKey="actual" name={t.sessions.actualAngle} stroke="#0b7a5c" strokeWidth={2} dot={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </section>

            <section className="card">
              <div className="card-header">
                <h3 className="card-title">{t.sessions.errorCurrentTitle}</h3>
              </div>
              {chartData.length === 0 ? (
                <div className="empty-state">{t.app.noData}</div>
              ) : (
                <div className="chart-box">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#dce4ed" />
                      <XAxis dataKey="t" tick={{ fontSize: 11 }} />
                      <YAxis yAxisId="err" unit="°" tick={{ fontSize: 11 }} />
                      <YAxis yAxisId="cur" orientation="right" unit="mA" tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <ReferenceLine
                        yAxisId="cur"
                        y={500}
                        stroke="#b42318"
                        strokeDasharray="5 4"
                        label={{ value: t.sessions.contactLine, position: 'insideTopRight', fill: '#b42318', fontSize: 10 }}
                      />
                      <Line yAxisId="err" type="monotone" dataKey="error" name={t.sessions.replayError} stroke="#b46908" strokeWidth={2} dot={false} />
                      <Line yAxisId="cur" type="monotone" dataKey="current" name={t.sessions.servoCurrent} stroke="#b42318" strokeWidth={2} dot={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </section>
          </div>

          {/* Per-DoF Kinematics Table */}
          {kinematics && (
            <section className="card">
              <div className="card-header">
                <h3 className="card-title">{t.sessions.kinematicsTitle}</h3>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>{t.sessions.channel}</th>
                      <th>N</th>
                      <th>MAE (°)</th>
                      <th>RMSE (°)</th>
                      <th>P95 (°)</th>
                      <th>Max (°)</th>
                      <th>Pearson r</th>
                      <th>Phase Lag (ms)</th>
                      <th>Peak I (mA)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {kinematics.per_channel.map((ch) => (
                      <tr key={ch.channel_id}>
                        <td className="mono" style={{ fontWeight: 600 }}>{ch.channel_code}</td>
                        <td className="tabular">{ch.sample_count}</td>
                        <td className="tabular">{formatNumber(ch.mae_deg, 2, locale)}</td>
                        <td className="tabular">{formatNumber(ch.rmse_deg, 2, locale)}</td>
                        <td className="tabular">{formatNumber(ch.p95_error_deg, 2, locale)}</td>
                        <td className="tabular">{formatNumber(ch.max_error_deg, 2, locale)}</td>
                        <td className="tabular">{formatNumber(ch.pearson_r, 3, locale)}</td>
                        <td className="tabular">{formatNumber(ch.phase_lag_ms, 1, locale)}</td>
                        <td className="tabular" style={{ color: ch.peak_current_ma > 500 ? 'var(--danger)' : undefined, fontWeight: ch.peak_current_ma > 500 ? 700 : 400 }}>
                          {formatNumber(ch.peak_current_ma, 1, locale)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <div className="grid-2">
            {/* Event Timeline */}
            <section className="card">
              <div className="card-header">
                <h3 className="card-title">{t.sessions.eventsTitle} ({detail.events.length})</h3>
              </div>
              {detail.events.length === 0 ? (
                <div className="empty-state">{t.sessions.noEvents}</div>
              ) : (
                <div className="timeline">
                  {detail.events.map((ev) => {
                    const isDanger = ev.event_type.includes('fault') || ev.event_type.includes('halt') || ev.event_type.includes('open');
                    return (
                      <div key={ev.id} className={`timeline-item ${isDanger ? 'danger' : 'info'}`}>
                        <div className="row-between">
                          <StatusBadge tone={isDanger ? 'danger' : 'warn'}>{ev.event_type}</StatusBadge>
                          <span className="mono" style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                            {formatDateTime(ev.occurred_at, locale, timezone)}
                          </span>
                        </div>
                        <div style={{ fontSize: 12.5, marginTop: 4 }}>
                          {ev.channel_id && <strong>CH{ev.channel_id} · </strong>}
                          {ev.measured_value !== null && (
                            <span className="mono">[{formatNumber(ev.measured_value, 2, locale)}] </span>
                          )}
                          {ev.details}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {/* MF-10 Episode Summary */}
            <section className="card">
              <div className="card-header">
                <h3 className="card-title">
                  <FileText size={15} color="#0f4c81" />
                  {t.sessions.summaryTitle}
                </h3>
                <div className="row">
                  <StatusBadge tone="ok">
                    <ShieldCheck size={12} />
                    {t.sessions.readOnlyBadge}
                  </StatusBadge>
                  {canResearch && !detail.summary && (
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => void handleGenerateSummary()} disabled={busy}>
                      {t.sessions.generateSummary}
                    </button>
                  )}
                </div>
              </div>
              {detail.summary ? (
                <div className="stack" style={{ gap: 8 }}>
                  <div className="row" style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                    <span className="mono">{detail.summary.llm_provider} / {detail.summary.llm_model_name}</span>
                    <span>· {formatDateTime(detail.summary.generated_at, locale, timezone)}</span>
                  </div>
                  <pre className="code-box" style={{ fontFamily: 'var(--font-sans)', fontSize: 13 }}>
                    {detail.summary.summary_text}
                  </pre>
                </div>
              ) : (
                <div className="empty-state">{t.sessions.noSummary}</div>
              )}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
