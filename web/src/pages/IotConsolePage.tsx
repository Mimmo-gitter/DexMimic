import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import {
  AlertTriangle,
  BatteryCharging,
  CloudUpload,
  Download,
  Play,
  Power,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  SlidersHorizontal,
  Square,
  Wifi,
  WifiOff,
  Zap,
} from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';
import { useToast } from '../components/Toast';
import { api } from '../lib/api';
import { edgeApi, extractChannels } from '../lib/iot';
import { convertResistanceOhm, formatDateTime, formatNumber } from '../lib/format';
import { safetyStateTone, sensorStatusTone, StatusBadge } from '../components/StatusBadge';
import { RoboticHand3D } from '../components/RoboticHand3D';
import type { CalibrationRead } from '../types/api';
import type { EdgeConfig, EdgeScenario, EdgeStatus, EdgeTelemetryFrame } from '../types/iot';

const SCENARIOS: Array<{ id: EdgeScenario; tone: 'ok' | 'warn' | 'danger' | 'neutral' }> = [
  { id: 'power_grasp', tone: 'ok' },
  { id: 'precision_pinch', tone: 'ok' },
  { id: 'tripod_grip', tone: 'ok' },
  { id: 'contact_overload', tone: 'danger' },
  { id: 'wireless_drop', tone: 'danger' },
  { id: 'model_stall_80ms', tone: 'warn' },
  { id: 'sensor_open_circuit', tone: 'danger' },
  { id: 'sensor_short_fault', tone: 'danger' },
  { id: 'angle_clamp_test', tone: 'warn' },
  { id: 'remote_cmd_attack_brc01', tone: 'danger' },
  { id: 'clear_faults', tone: 'neutral' },
];

export function IotConsolePage() {
  const { locale, timezone, t } = useI18n();
  const toast = useToast();

  const [status, setStatus] = useState<EdgeStatus | null>(null);
  const [frame, setFrame] = useState<EdgeTelemetryFrame | null>(null);
  const [config, setConfig] = useState<EdgeConfig | null>(null);
  const [calProfiles, setCalProfiles] = useState<CalibrationRead[]>([]);
  const [selectedCalId, setSelectedCalId] = useState<string>('');
  const [wsState, setWsState] = useState<'connected' | 'reconnecting' | 'polling'>('polling');
  const [offline, setOffline] = useState(false);

  const [sessionTitle, setSessionTitle] = useState('Live Power Grasp #1');
  const [markFailed, setMarkFailed] = useState(false);
  const [lastOutput, setLastOutput] = useState<string>('');
  const [busy, setBusy] = useState(false);
  const [sweeping, setSweeping] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const retryRef = useRef<number | null>(null);

  const pollSnapshot = useCallback(async () => {
    try {
      const [st, tel] = await Promise.all([
        edgeApi.getStatus(),
        edgeApi.getLatestTelemetry().catch(() => null),
      ]);
      setStatus(st);
      if (tel) setFrame(tel);
      setOffline(false);
    } catch {
      setOffline(true);
    }
  }, []);

  const loadConfig = useCallback(async () => {
    try {
      const cfg = await edgeApi.getConfig();
      setConfig(cfg);
    } catch {
      // handled via offline indicator
    }
  }, []);

  const loadCalibrations = useCallback(async () => {
    try {
      const list = await api.listCalibrations();
      setCalProfiles(list);
      setSelectedCalId((prev) => {
        if (prev && list.some((p) => p.id === prev)) return prev;
        return list[0]?.id ?? '';
      });
    } catch {
      // non-fatal when backend is offline or unauthenticated
    }
  }, []);

  useEffect(() => {
    void pollSnapshot();
    void loadConfig();
    void loadCalibrations();
    const pollId = window.setInterval(() => void pollSnapshot(), 2500);
    return () => window.clearInterval(pollId);
  }, [pollSnapshot, loadConfig, loadCalibrations]);

  useEffect(() => {
    const activeId = status?.active_calibration?.id;
    if (activeId && !selectedCalId) {
      setSelectedCalId(activeId);
    }
  }, [status?.active_calibration?.id, selectedCalId]);

  // WebSocket with graceful reconnect
  useEffect(() => {
    let disposed = false;

    const connect = () => {
      if (disposed) return;
      try {
        const ws = new WebSocket(edgeApi.wsUrl());
        wsRef.current = ws;

        ws.onopen = () => {
          if (!disposed) {
            setWsState('connected');
            setOffline(false);
          }
        };

        ws.onmessage = (evt) => {
          try {
            const parsed = JSON.parse(String(evt.data)) as EdgeTelemetryFrame;
            setFrame(parsed);
          } catch {
            // ignore non-JSON ping frames
          }
        };

        ws.onclose = () => {
          if (disposed) return;
          setWsState('reconnecting');
          retryRef.current = window.setTimeout(connect, 3000);
        };

        ws.onerror = () => {
          ws.close();
        };
      } catch {
        setWsState('polling');
      }
    };

    connect();
    return () => {
      disposed = true;
      if (retryRef.current) window.clearTimeout(retryRef.current);
      wsRef.current?.close();
    };
  }, []);

  const runAction = async (label: string, fn: () => Promise<unknown>, refreshCfg = false) => {
    setBusy(true);
    try {
      const res = await fn();
      setLastOutput(JSON.stringify(res, null, 2));
      toast.push(`${label}: OK`, 'ok');
      await pollSnapshot();
      if (refreshCfg) await loadConfig();
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setLastOutput(`ERROR: ${msg}`);
      toast.push(`${label}: ${msg}`, 'danger');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveConfig = async (e: FormEvent) => {
    e.preventDefault();
    if (!config) return;
    await runAction(
      t.iot.saveConfig,
      () =>
        edgeApi.updateConfig({
          wifi_ssid: config.wifi_ssid,
          mqtt_host: config.mqtt_host,
          mqtt_port: Number(config.mqtt_port),
          sampling_rate_hz: Number(config.sampling_rate_hz),
          ema_alpha: Number(config.ema_alpha),
          translator_mode: config.translator_mode || 'auto',
          power_mode: config.power_mode,
          lipo_capacity_mah: Number(config.lipo_capacity_mah),
          latency_budget_ms: Number(config.latency_budget_ms),
        }),
      true
    );
  };

  const channels = extractChannels(frame);
  const safetyState = String(frame?.safety_state || status?.safety_state || 'normal');
  const translatorSource = String(
    frame?.translator_source ||
      status?.model_runtime?.active_source ||
      (status?.model_runtime?.loaded ? 'learned' : 'baseline_fallback')
  );
  const latencyMs = Number(
    frame?.inference_latency_ms ?? status?.model_runtime?.latency_stats?.mean_ms ?? 0
  );
  const estHours = Number(status?.power_budget?.estimated_runtime_hours ?? 0);
  const isRecording = Boolean(status?.recording?.recording ?? frame?.recording);
  const alerts = status?.recent_events ?? [];
  const activeModelTag = status?.model_runtime?.version_tag || 'baseline-v1.0';
  const offlineQueueCount = status?.offline_queue?.sessions ?? 0;

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">{t.iot.title}</h1>
          <p className="page-subtitle">{t.iot.subtitle}</p>
        </div>
        <div className="page-actions">
          {status?.glove_source === 'ble' && (
            <StatusBadge tone={status.ble_transport?.connected ? 'ok' : 'warn'}>
              {status.ble_transport?.connected
                ? `BLE: ${status.ble_transport.connected_address || status.ble_transport.device_name || 'Connected'}`
                : 'BLE: Connecting...'}
            </StatusBadge>
          )}
          <StatusBadge tone={wsState === 'connected' ? 'ok' : wsState === 'reconnecting' ? 'warn' : 'neutral'}>
            {wsState === 'connected' ? <Wifi size={12} /> : <WifiOff size={12} />}
            {wsState === 'connected' ? t.iot.wsConnected : wsState === 'reconnecting' ? t.iot.wsReconnecting : t.iot.pollingMode}
          </StatusBadge>
          <button type="button" className="btn btn-sm" onClick={() => void pollSnapshot()}>
            <RefreshCw size={13} />
            {t.app.refresh}
          </button>
        </div>
      </div>

      {offline && (
        <div className="alert alert-danger">
          <AlertTriangle size={16} style={{ flexShrink: 0 }} />
          <span>{t.app.edgeOffline} — unable to reach `/edge/status`. Ensure `dexmimic-iot-edge` is running on port 8090.</span>
        </div>
      )}

      {/* Status KPIs */}
      <div className="grid-kpi">
        <div className={`kpi-card ${safetyState === 'normal' ? 'ok' : safetyState === 'fallback_active' ? 'warn' : 'danger'}`}>
          <div className="kpi-label">{t.iot.safetyState}</div>
          <div style={{ marginTop: 4 }}>
            <StatusBadge tone={safetyStateTone(safetyState)}>{safetyState}</StatusBadge>
          </div>
          <div className="kpi-hint">BR-A-01 / BR-C-01</div>
        </div>
        <div className={`kpi-card ${translatorSource === 'baseline_fallback' ? 'warn' : translatorSource === 'baseline_default' ? 'info' : 'ok'}`}>
          <div className="kpi-label">{t.iot.translatorSource}</div>
          <div style={{ marginTop: 4 }}>
            <StatusBadge tone={translatorSource === 'baseline_fallback' ? 'warn' : translatorSource === 'baseline_default' ? 'info' : 'ok'}>
              {translatorSource === 'baseline_fallback'
                ? t.iot.baselineFallback
                : translatorSource === 'baseline_default'
                ? 'Baseline (MF-3)'
                : t.iot.learned}
            </StatusBadge>
          </div>
          <div className="kpi-hint">{translatorSource === 'baseline_default' ? '1:1 independent' : activeModelTag}</div>
        </div>
        <div className={`kpi-card ${latencyMs > 20 ? 'danger' : 'info'}`}>
          <div className="kpi-label">{t.iot.inferenceLatency}</div>
          <div className="kpi-value" style={{ fontSize: 20 }}>
            {formatNumber(latencyMs, 2, locale)} ms
          </div>
          <div className="kpi-hint">Budget: {config?.latency_budget_ms ?? 20} ms</div>
        </div>
        <div className="kpi-card ok">
          <div className="kpi-label">
            <span>{t.iot.powerMode}</span>
            <BatteryCharging size={14} color="#0b7a5c" />
          </div>
          <div className="kpi-value" style={{ fontSize: 16 }}>
            {status?.power_budget?.power_mode || config?.power_mode || 'option_a_usbc'}
          </div>
          <div className="kpi-hint">
            {estHours > 0 ? `${t.iot.estRuntime}: ${formatNumber(estHours, 1, locale)} h` : `FW v${status?.firmware_version || config?.firmware_version || '—'}`}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">{t.iot.offlineQueue}</div>
          <div className="kpi-value" style={{ fontSize: 20 }}>
            {offlineQueueCount}
          </div>
          <div className="kpi-hint">{t.iot.bootCount}: {status?.boot_count ?? config?.boot_count ?? 0}</div>
        </div>
      </div>

      {/* Calibration Profile Switcher */}
      <section className="card" style={{ padding: '10px 14px' }}>
        <div className="row-between" style={{ flexWrap: 'wrap', gap: 10 }}>
          <div className="row" style={{ gap: 8 }}>
            <SlidersHorizontal size={15} color="#0f4c81" />
            <span style={{ fontSize: 13, fontWeight: 700 }}>{t.iot.activeCalibration}:</span>
            <StatusBadge tone={status?.active_calibration ? 'ok' : 'warn'}>
              {status?.active_calibration
                ? `${status.active_calibration.profile_name}${
                    status.active_calibration.calibration_version
                      ? ` (v${status.active_calibration.calibration_version})`
                      : ''
                  }`
                : t.iot.calibrationDefault}
            </StatusBadge>
          </div>
          <div className="row" style={{ gap: 8 }}>
            <select
              className="select"
              style={{ minWidth: 260, maxWidth: 380 }}
              value={selectedCalId}
              onChange={(e) => setSelectedCalId(e.target.value)}
              aria-label={t.iot.activeCalibration}
            >
              {calProfiles.map((p) => (
                <option key={p.id} value={p.id}>
                  v{p.calibration_version} · {p.profile_name} ({formatDateTime(p.calibrated_at, locale, timezone)})
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy || !selectedCalId}
              onClick={() =>
                void runAction(t.iot.applyCalibration, () => edgeApi.applyCalibration(selectedCalId))
              }
            >
              {t.iot.applyCalibration}
            </button>
          </div>
        </div>
      </section>

      {/* Interactive 3D Robotic Hand */}
      <RoboticHand3D
        channels={channels}
        safetyState={safetyState}
        translatorSource={translatorSource}
        calibrating={sweeping}
        onQuickCalibrate={() => {
          setSweeping(true);
          toast.push('Open hand flat, make a tight fist, and sweep thumb across palm for 5s...', 'warn');
          void runAction('Calibrate Range (5s)', () =>
            edgeApi.sweepCalibration(5.0, true, 'Live 5s Range Sweep')
          )
            .then(() => loadCalibrations())
            .finally(() => setSweeping(false));
        }}
      />

      {/* Live 6-DoF Bars */}
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">{t.iot.telemetryTitle}</h2>
          <div className="row" style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
            <span>Scenario: <strong className="mono">{frame?.gesture_profile || 'idle'}</strong></span>
            <span>· API: <strong>{status?.api_online ? 'UP' : 'DOWN'}</strong></span>
            <span>· MQTT: <strong>{status?.mqtt_connected ? 'UP' : 'DOWN'}</strong></span>
          </div>
        </div>
        {channels.length === 0 ? (
          <div className="empty-state">{t.app.noData}</div>
        ) : (
          <div className="grid-3">
            {channels.map((ch) => {
              const anglePct = Math.max(0, Math.min(100, (ch.actual_angle_deg / 80) * 100));
              const curPct = Math.max(0, Math.min(100, (ch.servo_current_ma / 800) * 100));
              const curTone = ch.servo_current_ma >= 500 ? 'danger' : ch.servo_current_ma >= 350 ? 'warn' : 'ok';
              return (
                <div key={ch.channel_id} className="dof-bar-card">
                  <div className="row-between" style={{ marginBottom: 6 }}>
                    <span className="mono" style={{ fontWeight: 700 }}>
                      CH{ch.channel_id} · {ch.channel_code || ''}
                    </span>
                    <StatusBadge tone={sensorStatusTone(ch.sensor_status)}>{ch.sensor_status}</StatusBadge>
                  </div>
                  <div className="form-grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)', gap: 4, fontSize: 11.5, marginBottom: 6 }}>
                    <div><span style={{ color: 'var(--text-muted)' }}>ADC</span><div className="mono tabular">{ch.adc_raw}</div></div>
                    <div><span style={{ color: 'var(--text-muted)' }}>V_AIN</span><div className="mono tabular">{formatNumber(ch.voltage_v, 3, locale)}V</div></div>
                    <div><span style={{ color: 'var(--text-muted)' }}>R_flex</span><div className="mono tabular">{convertResistanceOhm(ch.resistance_ohm, locale)}</div></div>
                  </div>
                  <div style={{ fontSize: 11.5, marginBottom: 3 }} className="row-between">
                    <span>Angle: <strong>{formatNumber(ch.actual_angle_deg, 1, locale)}°</strong> (target {formatNumber(ch.target_angle_deg, 1, locale)}°)</span>
                    <span className="mono" style={{ fontSize: 11 }}>E={formatNumber(ch.replay_error_deg, 1, locale)}°</span>
                  </div>
                  <div className="bar-track" style={{ marginBottom: 6 }}>
                    <div className="bar-fill" style={{ width: `${anglePct}%` }} />
                  </div>
                  <div style={{ fontSize: 11.5, marginBottom: 3 }} className="row-between">
                    <span>Current (STS3215)</span>
                    <strong className="mono" style={{ color: curTone === 'danger' ? 'var(--danger)' : undefined }}>
                      {formatNumber(ch.servo_current_ma, 0, locale)} mA
                    </strong>
                  </div>
                  <div className="bar-track">
                    <div className={`bar-fill ${curTone}`} style={{ width: `${curPct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <div className="grid-2">
        {/* Scenarios & Fault Injection */}
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">
              <Zap size={16} color="#b46908" />
              {t.iot.scenariosTitle}
            </h2>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 7 }}>
            {SCENARIOS.map((sc) => (
              <button
                key={sc.id}
                type="button"
                className={`btn btn-sm ${
                  sc.tone === 'danger'
                    ? 'btn-danger-outline'
                    : sc.tone === 'warn'
                    ? 'btn-warn'
                    : sc.tone === 'ok'
                    ? ''
                    : ''
                }`}
                style={{ justifyContent: 'flex-start' }}
                disabled={busy}
                onClick={() => void runAction(sc.id, () => edgeApi.simulateScenario(sc.id))}
              >
                {sc.tone === 'danger' && <ShieldAlert size={13} />}
                {t.iot.scenarios[sc.id]}
              </button>
            ))}
          </div>
        </section>

        {/* Session Recording & Edge Lifecycle Controls */}
        <section className="card stack">
          <div>
            <div className="card-header">
              <h2 className="card-title">{t.iot.recordingTitle}</h2>
              <StatusBadge tone={isRecording ? 'danger' : 'neutral'}>
                {isRecording ? 'REC' : 'IDLE'}
              </StatusBadge>
            </div>
            <div className="stack" style={{ gap: 8 }}>
              <input
                className="input"
                value={sessionTitle}
                onChange={(e) => setSessionTitle(e.target.value)}
                placeholder={t.iot.sessionTitlePlaceholder}
              />
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5 }}>
                <input
                  type="checkbox"
                  checked={markFailed}
                  onChange={(e) => setMarkFailed(e.target.checked)}
                />
                {t.iot.markFailed}
              </label>
              <div className="row">
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={busy || isRecording}
                  onClick={() => void runAction(t.iot.startRec, () => edgeApi.startSession(sessionTitle.trim() || 'Live Demo'))}
                >
                  <Play size={13} />
                  {t.iot.startRec}
                </button>
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  disabled={busy}
                  onClick={() =>
                    void runAction(t.iot.stopRec, () =>
                      edgeApi.stopSession({
                        title: sessionTitle.trim() || undefined,
                        mark_failed: markFailed,
                      })
                    )
                  }
                >
                  <Square size={13} />
                  {t.iot.stopRec}
                </button>
              </div>
            </div>
          </div>

          <div style={{ borderTop: '1px solid #e6ecf2', paddingTop: 10 }}>
            <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 8 }}>{t.iot.controlsTitle}</div>
            <div className="row">
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void runAction(t.iot.syncModel, edgeApi.syncModel)}>
                <Download size={13} />
                {t.iot.syncModel}
              </button>
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void runAction(t.iot.flushQueue, edgeApi.flushQueue)}>
                <CloudUpload size={13} />
                {t.iot.flushQueue}
              </button>
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void runAction(t.iot.checkOta, edgeApi.checkOta)}>
                {t.iot.checkOta}
              </button>
              <button type="button" className="btn btn-ok btn-sm" disabled={busy} onClick={() => void runAction(t.iot.applyOta, edgeApi.applyOta, true)}>
                {t.iot.applyOta}
              </button>
              <button type="button" className="btn btn-warn btn-sm" disabled={busy} onClick={() => void runAction(t.iot.reboot, edgeApi.reboot, true)}>
                <Power size={13} />
                {t.iot.reboot}
              </button>
              <button type="button" className="btn btn-danger-outline btn-sm" disabled={busy} onClick={() => void runAction(t.iot.factoryReset, edgeApi.factoryReset, true)}>
                <RotateCcw size={13} />
                {t.iot.factoryReset}
              </button>
            </div>
          </div>
        </section>
      </div>

      {/* Config Editor + Alerts / Last Output */}
      <div className="grid-2">
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">{t.iot.configTitle}</h2>
          </div>
          {!config ? (
            <div className="empty-state">{t.app.noData}</div>
          ) : (
            <form onSubmit={handleSaveConfig} className="stack">
              <div className="form-grid">
                <div className="field">
                  <label>{t.iot.wifiSsid}</label>
                  <input className="input" value={config.wifi_ssid} onChange={(e) => setConfig({ ...config, wifi_ssid: e.target.value })} />
                </div>
                <div className="field">
                  <label>{t.iot.mqttHost}</label>
                  <input className="input" value={config.mqtt_host} onChange={(e) => setConfig({ ...config, mqtt_host: e.target.value })} />
                </div>
                <div className="field">
                  <label>Translator Mode</label>
                  <select
                    className="select"
                    value={config.translator_mode || 'auto'}
                    onChange={(e) => setConfig({ ...config, translator_mode: e.target.value })}
                  >
                    <option value="baseline">baseline (MF-3 1:1)</option>
                    <option value="auto">auto (learned + fallback)</option>
                    <option value="learned">learned</option>
                  </select>
                </div>
                <div className="field">
                  <label>{t.iot.powerMode}</label>
                  <select className="select" value={config.power_mode} onChange={(e) => setConfig({ ...config, power_mode: e.target.value })}>
                    <option value="option_a_usbc">option_a_usbc</option>
                    <option value="option_b_lipo">option_b_lipo</option>
                  </select>
                </div>
                <div className="field">
                  <label>{t.iot.lipoCapacity}</label>
                  <input type="number" className="input tabular" value={config.lipo_capacity_mah} onChange={(e) => setConfig({ ...config, lipo_capacity_mah: Number(e.target.value) })} />
                </div>
                <div className="field">
                  <label>{t.iot.samplingRate}</label>
                  <input type="number" className="input tabular" value={config.sampling_rate_hz} onChange={(e) => setConfig({ ...config, sampling_rate_hz: Number(e.target.value) })} />
                </div>
                <div className="field">
                  <label>{t.iot.emaAlpha}</label>
                  <input type="number" step="0.01" min="0.01" max="1" className="input tabular" value={config.ema_alpha} onChange={(e) => setConfig({ ...config, ema_alpha: Number(e.target.value) })} />
                </div>
                <div className="field">
                  <label>{t.models.latencyBudget}</label>
                  <input type="number" step="0.5" className="input tabular" value={config.latency_budget_ms} onChange={(e) => setConfig({ ...config, latency_budget_ms: Number(e.target.value) })} />
                </div>
                <div className="field">
                  <label>{t.iot.firmwareVersion}</label>
                  <input className="input mono" value={`Glove ${config.firmware_version} / Hand ${config.hand_firmware_version}`} readOnly />
                </div>
              </div>
              <div>
                <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                  {t.iot.saveConfig}
                </button>
              </div>
            </form>
          )}
        </section>

        <section className="card stack">
          <div>
            <div className="card-header">
              <h2 className="card-title">{t.iot.alertsTitle}</h2>
            </div>
            {alerts.length === 0 ? (
              <div className="empty-state" style={{ padding: '12px' }}>{t.app.noData}</div>
            ) : (
              <div className="timeline" style={{ maxHeight: 160, overflowY: 'auto' }}>
                {alerts.slice(0, 8).map((a, idx) => (
                  <div key={idx} className="timeline-item danger mono" style={{ fontSize: 11.5 }}>
                    <strong>{a.event_type || 'event'}</strong>
                    {a.channel_id ? ` [CH${a.channel_id}]` : ''}: {a.details || JSON.stringify(a)}
                  </div>
                ))}
              </div>
            )}
          </div>
          <div>
            <div style={{ fontWeight: 700, fontSize: 12.5, marginBottom: 4 }}>{t.iot.lastActionOutput}</div>
            <pre className="code-box" style={{ maxHeight: 170 }}>
              {lastOutput || '—'}
            </pre>
          </div>
        </section>
      </div>
    </div>
  );
}
