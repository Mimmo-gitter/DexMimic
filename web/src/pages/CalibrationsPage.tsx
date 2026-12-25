import { useCallback, useEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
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
import { Cpu, GitCompare, PlusCircle, RefreshCw, TrendingUp } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';
import { useToast } from '../components/Toast';
import { api, ApiError } from '../lib/api';
import { edgeApi } from '../lib/iot';
import { convertResistanceOhm, DOF_LABELS, formatDateTime, formatNumber } from '../lib/format';
import { driftVerdictTone, sensorStatusTone, StatusBadge } from '../components/StatusBadge';
import type {
  CalibrationChannelCreate,
  CalibrationCompareResponse,
  CalibrationRead,
  GloveDriftTrendResponse,
  GloveRead,
} from '../types/api';

const DEFAULT_CHANNELS: CalibrationChannelCreate[] = [
  { channel_id: 1, flat_adc_raw: 14042, bent_adc_raw: 20412, min_angle_deg: 0, max_angle_deg: 80, smoothing_alpha: 0.25 },
  { channel_id: 2, flat_adc_raw: 14120, bent_adc_raw: 20280, min_angle_deg: 0, max_angle_deg: 80, smoothing_alpha: 0.25 },
  { channel_id: 3, flat_adc_raw: 14080, bent_adc_raw: 20510, min_angle_deg: 0, max_angle_deg: 80, smoothing_alpha: 0.25 },
  { channel_id: 4, flat_adc_raw: 14150, bent_adc_raw: 20490, min_angle_deg: 0, max_angle_deg: 80, smoothing_alpha: 0.25 },
  { channel_id: 5, flat_adc_raw: 14090, bent_adc_raw: 20360, min_angle_deg: 0, max_angle_deg: 80, smoothing_alpha: 0.25 },
  { channel_id: 6, flat_adc_raw: 14020, bent_adc_raw: 20210, min_angle_deg: 0, max_angle_deg: 80, smoothing_alpha: 0.25 },
];

export function CalibrationsPage() {
  const { locale, timezone, t } = useI18n();
  const toast = useToast();

  const [gloves, setGloves] = useState<GloveRead[]>([]);
  const [selectedGloveId, setSelectedGloveId] = useState<string>('');
  const [profiles, setProfiles] = useState<CalibrationRead[]>([]);
  const [selectedProfileId, setSelectedProfileId] = useState<string>('');
  const [drift, setDrift] = useState<GloveDriftTrendResponse | null>(null);
  const [selectedDriftChannel, setSelectedDriftChannel] = useState<number>(1);
  const [compareBaseId, setCompareBaseId] = useState<string>('');
  const [compareTargetId, setCompareTargetId] = useState<string>('');
  const [comparison, setComparison] = useState<CalibrationCompareResponse | null>(null);

  // Create form
  const [profileName, setProfileName] = useState('');
  const [notes, setNotes] = useState('');
  const [channels, setChannels] = useState<CalibrationChannelCreate[]>(DEFAULT_CHANNELS);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async (gloveOverride?: string) => {
    setError(null);
    try {
      const gloveList = await api.listGloves();
      setGloves(gloveList);
      const gid = gloveOverride || selectedGloveId || gloveList[0]?.id || '';
      if (!gid) return;
      setSelectedGloveId(gid);
      const [calList, driftRes] = await Promise.all([
        api.listCalibrations(gid),
        api.getGloveDriftTrend(gid, locale).catch(() => null),
      ]);
      setProfiles(calList);
      setDrift(driftRes);
      if (calList.length > 0) {
        setSelectedProfileId((prev) => (calList.some((c) => c.id === prev) ? prev : calList[0].id));
        setCompareBaseId((prev) => (calList.some((c) => c.id === prev) ? prev : calList[calList.length - 1].id));
        setCompareTargetId((prev) => (calList.some((c) => c.id === prev) ? prev : calList[0].id));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    }
  }, [selectedGloveId, locale]);

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [locale]);

  const activeProfile = useMemo(
    () => profiles.find((p) => p.id === selectedProfileId) ?? profiles[0] ?? null,
    [profiles, selectedProfileId]
  );

  const handleCapture = async (mode: 'flat' | 'bent') => {
    setBusy(true);
    try {
      const res = await edgeApi.captureCalibration(mode, 15);
      setChannels((prev) =>
        prev.map((ch) => {
          const cap = res.channels.find((c) => c.channel_id === ch.channel_id);
          if (!cap) return ch;
          return mode === 'flat'
            ? { ...ch, flat_adc_raw: Math.round(cap.adc_raw) }
            : { ...ch, bent_adc_raw: Math.round(cap.adc_raw) };
        })
      );
      toast.push(`Captured ${mode.toUpperCase()} snapshot from live IoT (${res.channels.length} ch)`, 'ok');
    } catch (err) {
      toast.push(err instanceof Error ? err.message : String(err), 'danger');
    } finally {
      setBusy(false);
    }
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedGloveId) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.createCalibration({
        glove_id: selectedGloveId,
        profile_name: profileName.trim(),
        notes: notes.trim() || null,
        channels,
      });
      toast.push(`Saved calibration v${created.calibration_version}: ${created.profile_name}`, 'ok');
      await edgeApi.applyCalibration(created.id).catch(() => edgeApi.syncModel().catch(() => null));
      setProfileName('');
      setNotes('');
      await loadData(selectedGloveId);
      setSelectedProfileId(created.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleLoadOnEdge = async (profile: CalibrationRead) => {
    setBusy(true);
    try {
      await edgeApi.applyCalibration(profile.id);
      toast.push(`Loaded "${profile.profile_name}" (v${profile.calibration_version}) on live IoT Edge`, 'ok');
    } catch (err) {
      toast.push(err instanceof Error ? err.message : String(err), 'danger');
    } finally {
      setBusy(false);
    }
  };

  const handleCompare = async () => {
    if (!compareBaseId || !compareTargetId) return;
    setBusy(true);
    try {
      const res = await api.compareCalibrations(compareBaseId, compareTargetId);
      setComparison(res);
    } catch (err) {
      toast.push(err instanceof ApiError ? err.detail : String(err), 'danger');
    } finally {
      setBusy(false);
    }
  };

  const activeDriftChannel = drift?.channels.find((c) => c.channel_id === selectedDriftChannel) ?? drift?.channels[0] ?? null;

  const driftChartData = useMemo(() => {
    if (!activeDriftChannel || activeDriftChannel.snapshots.length === 0) return [];
    const baseFlat = activeDriftChannel.snapshots[0].flat_resistance_ohm || 1;
    const baseBent = activeDriftChannel.snapshots[0].bent_resistance_ohm || 1;
    return activeDriftChannel.snapshots.map((s) => ({
      label: `v${s.calibration_version}`,
      flat_kohm: s.flat_resistance_ohm ? Number((s.flat_resistance_ohm / 1000).toFixed(2)) : null,
      bent_kohm: s.bent_resistance_ohm ? Number((s.bent_resistance_ohm / 1000).toFixed(2)) : null,
      flat_drift_pct: s.flat_resistance_ohm
        ? Number((((s.flat_resistance_ohm - baseFlat) / baseFlat) * 100).toFixed(2))
        : 0,
      bent_drift_pct: s.bent_resistance_ohm
        ? Number((((s.bent_resistance_ohm - baseBent) / baseBent) * 100).toFixed(2))
        : 0,
    }));
  }, [activeDriftChannel]);

  const updateChannelField = (
    channelId: number,
    field: keyof CalibrationChannelCreate,
    raw: string
  ) => {
    const val = Number(raw);
    if (!Number.isFinite(val)) return;
    setChannels((prev) => prev.map((c) => (c.channel_id === channelId ? { ...c, [field]: val } : c)));
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">{t.calibrations.title}</h1>
          <p className="page-subtitle">{t.calibrations.subtitle}</p>
        </div>
        <div className="page-actions">
          <select
            className="select"
            style={{ width: 220 }}
            value={selectedGloveId}
            onChange={(e) => void loadData(e.target.value)}
            aria-label={t.calibrations.glove}
          >
            {gloves.map((g) => (
              <option key={g.id} value={g.id}>
                {g.device_code} — {g.name}
              </option>
            ))}
          </select>
          <button type="button" className="btn" onClick={() => void loadData(selectedGloveId)}>
            <RefreshCw size={14} />
            {t.app.refresh}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      {/* Profiles Table + Selected Profile Channel Details */}
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">{t.calibrations.profilesTitle}</h2>
          {drift && (
            <StatusBadge tone={driftVerdictTone(drift.overall_verdict)}>
              {drift.overall_verdict} — {drift.localized_message}
            </StatusBadge>
          )}
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t.calibrations.version}</th>
                <th>{t.calibrations.profileName}</th>
                <th>Calibrated At</th>
                <th>Channels</th>
                <th>{t.calibrations.notes}</th>
              </tr>
            </thead>
            <tbody>
              {profiles.length === 0 ? (
                <tr>
                  <td colSpan={5} className="empty-state">{t.app.noData}</td>
                </tr>
              ) : (
                profiles.map((p) => (
                  <tr
                    key={p.id}
                    className={`clickable ${activeProfile?.id === p.id ? 'selected' : ''}`}
                    onClick={() => setSelectedProfileId(p.id)}
                  >
                    <td className="mono" style={{ fontWeight: 700 }}>v{p.calibration_version}</td>
                    <td style={{ fontWeight: 600 }}>{p.profile_name}</td>
                    <td className="tabular">{formatDateTime(p.calibrated_at, locale, timezone)}</td>
                    <td className="tabular">{p.channels.length} DoF</td>
                    <td style={{ color: 'var(--text-secondary)' }}>{p.notes || '—'}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {activeProfile && (
          <div style={{ marginTop: 14 }}>
            <div className="row-between" style={{ marginBottom: 6 }}>
              <div style={{ fontWeight: 700, fontSize: 13 }}>
                {activeProfile.profile_name} (v{activeProfile.calibration_version}) — V_AIN / R_flex
              </div>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => void handleLoadOnEdge(activeProfile)}
                disabled={busy}
              >
                <Cpu size={13} />
                {t.calibrations.loadOnEdge}
              </button>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>DoF</th>
                    <th>{t.calibrations.flatAdc}</th>
                    <th>{t.calibrations.flatV}</th>
                    <th>{t.calibrations.flatR}</th>
                    <th>Flat Status</th>
                    <th>{t.calibrations.bentAdc}</th>
                    <th>{t.calibrations.bentV}</th>
                    <th>{t.calibrations.bentR}</th>
                    <th>Bent Status</th>
                    <th>{t.calibrations.alpha}</th>
                  </tr>
                </thead>
                <tbody>
                  {activeProfile.channels.map((ch) => (
                    <tr key={ch.channel_id}>
                      <td className="mono" style={{ fontWeight: 600 }}>{ch.channel_code}</td>
                      <td className="tabular">{ch.flat_adc_raw}</td>
                      <td className="tabular">{formatNumber(ch.flat_voltage_v, 3, locale)} V</td>
                      <td className="tabular">{convertResistanceOhm(ch.flat_resistance_ohm, locale)}</td>
                      <td><StatusBadge tone={sensorStatusTone(ch.flat_sensor_status)}>{ch.flat_sensor_status}</StatusBadge></td>
                      <td className="tabular">{ch.bent_adc_raw}</td>
                      <td className="tabular">{formatNumber(ch.bent_voltage_v, 3, locale)} V</td>
                      <td className="tabular">{convertResistanceOhm(ch.bent_resistance_ohm, locale)}</td>
                      <td><StatusBadge tone={sensorStatusTone(ch.bent_sensor_status)}>{ch.bent_sensor_status}</StatusBadge></td>
                      <td className="tabular">{formatNumber(ch.smoothing_alpha, 3, locale)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      {/* Create Calibration Form */}
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">
            <PlusCircle size={16} color="#0f4c81" />
            {t.calibrations.createTitle}
          </h2>
          <div className="row">
            <button type="button" className="btn btn-sm" onClick={() => void handleCapture('flat')} disabled={busy}>
              <Cpu size={13} />
              {t.calibrations.captureFlat}
            </button>
            <button type="button" className="btn btn-sm" onClick={() => void handleCapture('bent')} disabled={busy}>
              <Cpu size={13} />
              {t.calibrations.captureBent}
            </button>
          </div>
        </div>
        <p style={{ margin: '0 0 10px', fontSize: 12, color: 'var(--text-secondary)' }}>
          {t.calibrations.captureHint}
        </p>
        <form onSubmit={handleCreate} className="stack">
          <div className="grid-2">
            <div className="field">
              <label>{t.calibrations.profileName}</label>
              <input
                className="input"
                value={profileName}
                onChange={(e) => setProfileName(e.target.value)}
                required
                minLength={2}
                placeholder="e.g. Lab 5 Live Capture"
              />
            </div>
            <div className="field">
              <label>{t.calibrations.notes}</label>
              <input
                className="input"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Optional notes"
              />
            </div>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>DoF</th>
                  <th>{t.calibrations.flatAdc}</th>
                  <th>{t.calibrations.bentAdc}</th>
                  <th>{t.calibrations.minDeg}</th>
                  <th>{t.calibrations.maxDeg}</th>
                  <th>{t.calibrations.alpha}</th>
                </tr>
              </thead>
              <tbody>
                {channels.map((ch) => (
                  <tr key={ch.channel_id}>
                    <td className="mono" style={{ fontWeight: 600 }}>
                      {DOF_LABELS[ch.channel_id]?.code || `CH${ch.channel_id}`}
                    </td>
                    <td>
                      <input
                        type="number"
                        className="input tabular"
                        style={{ width: 96 }}
                        value={ch.flat_adc_raw}
                        onChange={(e) => updateChannelField(ch.channel_id, 'flat_adc_raw', e.target.value)}
                      />
                    </td>
                    <td>
                      <input
                        type="number"
                        className="input tabular"
                        style={{ width: 96 }}
                        value={ch.bent_adc_raw}
                        onChange={(e) => updateChannelField(ch.channel_id, 'bent_adc_raw', e.target.value)}
                      />
                    </td>
                    <td>
                      <input
                        type="number"
                        step="0.5"
                        className="input tabular"
                        style={{ width: 76 }}
                        value={ch.min_angle_deg}
                        onChange={(e) => updateChannelField(ch.channel_id, 'min_angle_deg', e.target.value)}
                      />
                    </td>
                    <td>
                      <input
                        type="number"
                        step="0.5"
                        className="input tabular"
                        style={{ width: 76 }}
                        value={ch.max_angle_deg}
                        onChange={(e) => updateChannelField(ch.channel_id, 'max_angle_deg', e.target.value)}
                      />
                    </td>
                    <td>
                      <input
                        type="number"
                        step="0.01"
                        min="0.01"
                        max="1"
                        className="input tabular"
                        style={{ width: 76 }}
                        value={ch.smoothing_alpha}
                        onChange={(e) => updateChannelField(ch.channel_id, 'smoothing_alpha', e.target.value)}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div>
            <button type="submit" className="btn btn-primary" disabled={busy || !selectedGloveId}>
              {t.calibrations.saveProfile}
            </button>
          </div>
        </form>
      </section>

      <div className="grid-2">
        {/* Side-by-Side Compare */}
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">
              <GitCompare size={16} color="#0f4c81" />
              {t.calibrations.compareTitle}
            </h2>
          </div>
          <div className="row" style={{ marginBottom: 10 }}>
            <select className="select" style={{ flex: 1 }} value={compareBaseId} onChange={(e) => setCompareBaseId(e.target.value)}>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  v{p.calibration_version}: {p.profile_name}
                </option>
              ))}
            </select>
            <span>→</span>
            <select className="select" style={{ flex: 1 }} value={compareTargetId} onChange={(e) => setCompareTargetId(e.target.value)}>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  v{p.calibration_version}: {p.profile_name}
                </option>
              ))}
            </select>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => void handleCompare()} disabled={busy || profiles.length < 2}>
              {t.calibrations.compareBtn}
            </button>
          </div>
          {comparison ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>DoF</th>
                    <th>Δ Flat ADC</th>
                    <th>Δ Bent ADC</th>
                    <th>Δ Flat Ω</th>
                    <th>Δ Bent Ω</th>
                  </tr>
                </thead>
                <tbody>
                  {comparison.channel_drifts.map((d) => (
                    <tr key={d.channel_id}>
                      <td className="mono">{d.channel_code}</td>
                      <td className="tabular">{d.delta_flat_adc >= 0 ? '+' : ''}{d.delta_flat_adc}</td>
                      <td className="tabular">{d.delta_bent_adc >= 0 ? '+' : ''}{d.delta_bent_adc}</td>
                      <td className="tabular">{d.delta_flat_resistance_ohm !== null ? `${formatNumber(d.delta_flat_resistance_ohm, 0, locale)} Ω` : '—'}</td>
                      <td className="tabular">{d.delta_bent_resistance_ohm !== null ? `${formatNumber(d.delta_bent_resistance_ohm, 0, locale)} Ω` : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty-state">{t.app.noData}</div>
          )}
        </section>

        {/* OLS Resistance Drift Chart */}
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">
              <TrendingUp size={16} color="#0f4c81" />
              {t.calibrations.driftTitle}
            </h2>
            {drift && (
              <select
                className="select"
                style={{ width: 150 }}
                value={selectedDriftChannel}
                onChange={(e) => setSelectedDriftChannel(Number(e.target.value))}
              >
                {drift.channels.map((ch) => (
                  <option key={ch.channel_id} value={ch.channel_id}>
                    {ch.channel_code}
                  </option>
                ))}
              </select>
            )}
          </div>
          {activeDriftChannel && (
            <div className="row" style={{ marginBottom: 8, fontSize: 12 }}>
              <StatusBadge tone={driftVerdictTone(activeDriftChannel.verdict)}>
                {activeDriftChannel.verdict}
              </StatusBadge>
              <span className="tabular">
                Flat drift: <strong>{formatNumber(activeDriftChannel.flat_drift_pct, 2, locale)}%</strong>
              </span>
              <span className="tabular">
                Bent drift: <strong>{formatNumber(activeDriftChannel.bent_drift_pct, 2, locale)}%</strong>
              </span>
              <span className="tabular">
                Slope: <strong>{formatNumber(activeDriftChannel.flat_slope_ohm_per_day, 1, locale)} Ω/d</strong>
              </span>
            </div>
          )}
          {driftChartData.length === 0 ? (
            <div className="empty-state">{t.app.noData}</div>
          ) : (
            <div className="chart-box">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={driftChartData} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#dce4ed" />
                  <XAxis dataKey="label" tick={{ fontSize: 12 }} />
                  <YAxis unit="%" tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <ReferenceLine y={drift?.warning_threshold_pct ?? 5} stroke="#b46908" strokeDasharray="5 4" label={{ value: '5%', position: 'insideTopRight', fill: '#b46908', fontSize: 11 }} />
                  <ReferenceLine y={-(drift?.warning_threshold_pct ?? 5)} stroke="#b46908" strokeDasharray="5 4" />
                  <ReferenceLine y={drift?.critical_threshold_pct ?? 15} stroke="#b42318" strokeDasharray="5 4" label={{ value: '15%', position: 'insideTopRight', fill: '#b42318', fontSize: 11 }} />
                  <ReferenceLine y={-(drift?.critical_threshold_pct ?? 15)} stroke="#b42318" strokeDasharray="5 4" />
                  <Line type="monotone" dataKey="flat_drift_pct" name="Flat R_flex drift (%)" stroke="#0f4c81" strokeWidth={2.2} dot={{ r: 4 }} />
                  <Line type="monotone" dataKey="bent_drift_pct" name="Bent R_flex drift (%)" stroke="#0b7a5c" strokeWidth={2.2} dot={{ r: 4 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
