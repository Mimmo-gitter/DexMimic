import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  CheckCircle2,
  Download,
  FlaskConical,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useI18n } from '../i18n/I18nContext';
import { useToast } from '../components/Toast';
import { api, ApiError } from '../lib/api';
import { formatDateTime, formatNumber, shortHash } from '../lib/format';
import { modelStatusTone, StatusBadge } from '../components/StatusBadge';
import type {
  AutomatedEvaluationResponse,
  ModelRead,
  ModelTrainResponse,
  OfflinePredictResponse,
} from '../types/api';

export function ModelsPage() {
  const { user } = useAuth();
  const { locale, timezone, t } = useI18n();
  const toast = useToast();

  const [models, setModels] = useState<ModelRead[]>([]);
  const [versionTag, setVersionTag] = useState('v0.6-ridge-lab5');
  const [architecture, setArchitecture] = useState('ridge_poly2_6dof');
  const [latencyBudget, setLatencyBudget] = useState('20');
  const [description, setDescription] = useState('Trained via Lab 5 web client');
  const [trainResult, setTrainResult] = useState<ModelTrainResponse | null>(null);
  const [evalResult, setEvalResult] = useState<AutomatedEvaluationResponse | null>(null);
  const [predictModelId, setPredictModelId] = useState<string>('');
  const [predictVector, setPredictVector] = useState('0.2, 0.15, 0.65, 0.72, 0.68, 0.55');
  const [predictResult, setPredictResult] = useState<OfflinePredictResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canManage = user?.role.name === 'researcher' || user?.role.name === 'maintainer';

  const loadModels = useCallback(async () => {
    setError(null);
    try {
      const list = await api.listModels();
      setModels(list);
      if (list.length > 0) {
        setPredictModelId((prev) => (list.some((m) => m.id === prev) ? prev : (list.find((m) => m.is_active)?.id || list[0].id)));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    }
  }, []);

  useEffect(() => {
    void loadModels();
  }, [loadModels]);

  const handleTrain = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.trainModel({
        version_tag: versionTag.trim(),
        architecture,
        latency_budget_ms: Number(latencyBudget) || 20,
        description: description.trim() || null,
      });
      setTrainResult(res);
      toast.push(`Trained ${res.model.version_tag} (CV MAE=${res.cv_mae_deg?.toFixed(2) ?? '—'}°)`, 'ok');
      await loadModels();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleEvaluate = async (candidateId: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.runEvaluation({ candidate_model_id: candidateId });
      setEvalResult(res);
      toast.push(
        res.evaluation.passed_gate ? t.models.gatePassed : t.models.gateFailed,
        res.evaluation.passed_gate ? 'ok' : 'warn'
      );
      await loadModels();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handlePromote = async (modelId: string) => {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.updateModel(modelId, { status: 'released', is_active: true });
      toast.push(`Promoted ${updated.version_tag} to ACTIVE`, 'ok');
      await loadModels();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRollback = async () => {
    setBusy(true);
    setError(null);
    try {
      const rolled = await api.rollbackModel();
      toast.push(`Rolled back active model to ${rolled.version_tag}`, 'warn');
      await loadModels();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDownload = async (m: ModelRead) => {
    try {
      const info = await api.downloadModelArtifact(m.id, m.version_tag);
      toast.push(`Downloaded ${info.filename} (SHA-256: ${shortHash(info.sha256, 8)})`, 'ok');
    } catch (err) {
      toast.push(err instanceof ApiError ? err.detail : String(err), 'danger');
    }
  };

  const handlePredict = async (e: FormEvent) => {
    e.preventDefault();
    if (!predictModelId) return;
    const nums = predictVector.split(',').map((s) => Number(s.trim()));
    if (nums.length !== 6 || nums.some((n) => !Number.isFinite(n) || n < 0 || n > 1)) {
      toast.push('Enter exactly 6 numbers between 0.0 and 1.0 separated by commas.', 'warn');
      return;
    }
    setBusy(true);
    try {
      const res = await api.predictOffline(predictModelId, [nums]);
      setPredictResult(res);
    } catch (err) {
      toast.push(err instanceof ApiError ? err.detail : String(err), 'danger');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">{t.models.title}</h1>
          <p className="page-subtitle">{t.models.subtitle}</p>
        </div>
        <div className="page-actions">
          {canManage && (
            <button type="button" className="btn btn-warn" onClick={() => void handleRollback()} disabled={busy}>
              <RotateCcw size={14} />
              {t.models.rollbackBtn}
            </button>
          )}
          <button type="button" className="btn" onClick={() => void loadModels()}>
            <RefreshCw size={14} />
            {t.app.refresh}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      {/* Registry Table */}
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">{t.models.registryTitle} ({models.length})</h2>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t.models.versionTag}</th>
                <th>Kind / {t.models.architecture}</th>
                <th>{t.app.status}</th>
                <th>Format</th>
                <th>SHA-256</th>
                <th>{t.models.latencyBudget}</th>
                <th>Created</th>
                <th>{t.app.actions}</th>
              </tr>
            </thead>
            <tbody>
              {models.length === 0 ? (
                <tr>
                  <td colSpan={8} className="empty-state">{t.app.noData}</td>
                </tr>
              ) : (
                models.map((m) => (
                  <tr key={m.id} className={m.is_active ? 'selected' : ''}>
                    <td>
                      <div className="row" style={{ gap: 5 }}>
                        <span className="mono" style={{ fontWeight: 700 }}>{m.version_tag}</span>
                        {m.is_active && <StatusBadge tone="ok">{t.models.active}</StatusBadge>}
                      </div>
                    </td>
                    <td>
                      <div style={{ fontSize: 12.5, fontWeight: 600 }}>{m.architecture}</div>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{m.model_kind}</div>
                    </td>
                    <td>
                      <StatusBadge tone={modelStatusTone(m.status)}>{m.status}</StatusBadge>
                    </td>
                    <td className="mono">{m.artifact_format}</td>
                    <td className="mono" style={{ fontSize: 11 }}>{shortHash(m.artifact_sha256, 8)}</td>
                    <td className="tabular">{formatNumber(m.latency_budget_ms, 1, locale)} ms</td>
                    <td className="tabular" style={{ whiteSpace: 'nowrap' }}>
                      {formatDateTime(m.created_at, locale, timezone)}
                    </td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        {canManage && m.model_kind === 'learned_model' && (
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => void handleEvaluate(m.id)}
                            disabled={busy}
                          >
                            <FlaskConical size={12} />
                            {t.models.evalBtn}
                          </button>
                        )}
                        {canManage && (m.status === 'approved' || m.status === 'released') && !m.is_active && (
                          <button
                            type="button"
                            className="btn btn-ok btn-sm"
                            onClick={() => void handlePromote(m.id)}
                            disabled={busy}
                          >
                            {t.models.promoteBtn}
                          </button>
                        )}
                        {m.artifact_uri && (
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => void handleDownload(m)}
                            title={t.models.downloadArtifact}
                          >
                            <Download size={12} />
                            {t.models.downloadArtifact}
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Automated Evaluation Result + BR-I-02 Gate */}
      {evalResult && (
        <section className="card" data-testid="eval-result-card">
          <div className="card-header">
            <h2 className="card-title">{t.models.evalResultTitle}</h2>
            <StatusBadge tone={evalResult.evaluation.passed_gate ? 'ok' : 'danger'}>
              {evalResult.evaluation.passed_gate ? <CheckCircle2 size={13} /> : <XCircle size={13} />}
              {evalResult.evaluation.passed_gate ? t.models.gatePassed : t.models.gateFailed}
            </StatusBadge>
          </div>
          <div className="grid-kpi" style={{ marginBottom: 12 }}>
            <div className="kpi-card info">
              <div className="kpi-label">{t.models.candidate} MAE</div>
              <div className="kpi-value" style={{ fontSize: 20 }}>
                {formatNumber(evalResult.evaluation.candidate_mean_error_deg, 3, locale)}°
              </div>
              <div className="kpi-hint">RMSE: {formatNumber(evalResult.candidate_rmse_deg, 3, locale)}°</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">{t.models.baseline} MAE</div>
              <div className="kpi-value" style={{ fontSize: 20 }}>
                {formatNumber(evalResult.evaluation.baseline_mean_error_deg, 3, locale)}°
              </div>
              <div className="kpi-hint">RMSE: {formatNumber(evalResult.baseline_rmse_deg, 3, locale)}°</div>
            </div>
            <div className={`kpi-card ${evalResult.improvement_deg > 0 ? 'ok' : 'danger'}`}>
              <div className="kpi-label">{t.models.improvement}</div>
              <div className="kpi-value" style={{ fontSize: 20 }}>
                {evalResult.improvement_deg >= 0 ? '+' : ''}{formatNumber(evalResult.improvement_deg, 3, locale)}°
              </div>
              <div className="kpi-hint">Status: {evalResult.candidate_status}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">{t.models.pairedTStat}</div>
              <div className="kpi-value" style={{ fontSize: 20 }}>
                {formatNumber(evalResult.paired_t_stat, 2, locale)}
              </div>
              <div className="kpi-hint">{t.models.heldOutFrames}: {evalResult.held_out_frame_count}</div>
            </div>
          </div>

          <div className="chart-box">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={evalResult.per_channel} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#dce4ed" />
                <XAxis dataKey="channel_code" tick={{ fontSize: 11 }} />
                <YAxis unit="°" tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="candidate_mae_deg" name={`${t.models.candidate} MAE (°)`} fill="#0b7a5c" radius={[3, 3, 0, 0]} />
                <Bar dataKey="baseline_mae_deg" name={`${t.models.baseline} MAE (°)`} fill="#6c7c91" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      <div className="grid-2">
        {/* Train Candidate Form */}
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">{t.models.trainTitle}</h2>
          </div>
          {!canManage ? (
            <div className="alert alert-info">Only researcher or maintainer can train candidate models.</div>
          ) : (
            <form onSubmit={handleTrain} className="stack">
              <div className="form-grid">
                <div className="field">
                  <label>{t.models.versionTag}</label>
                  <input className="input mono" value={versionTag} onChange={(e) => setVersionTag(e.target.value)} required minLength={2} />
                </div>
                <div className="field">
                  <label>{t.models.architecture}</label>
                  <select className="select" value={architecture} onChange={(e) => setArchitecture(e.target.value)}>
                    <option value="ridge_poly2_6dof">ridge_poly2_6dof</option>
                    <option value="mlp_6x32x6">mlp_6x32x6</option>
                  </select>
                </div>
                <div className="field">
                  <label>{t.models.latencyBudget}</label>
                  <input type="number" step="0.5" className="input tabular" value={latencyBudget} onChange={(e) => setLatencyBudget(e.target.value)} />
                </div>
              </div>
              <div className="field">
                <label>{t.models.description}</label>
                <input className="input" value={description} onChange={(e) => setDescription(e.target.value)} />
              </div>
              <div>
                <button type="submit" className="btn btn-primary" disabled={busy}>
                  <Play size={14} />
                  {t.models.trainBtn}
                </button>
              </div>
            </form>
          )}

          {trainResult && (
            <div className="alert alert-ok" style={{ marginTop: 12, flexDirection: 'column', gap: 4 }}>
              <strong>{t.models.trainingStats}: {trainResult.model.version_tag}</strong>
              <div className="mono" style={{ fontSize: 12 }}>
                sessions={trainResult.training_sessions_used} · frames={trainResult.train_frame_count ?? '—'} ·{' '}
                {t.models.cvMae}={formatNumber(trainResult.cv_mae_deg, 3, locale)}° ·{' '}
                {t.models.trainR2}={formatNumber(trainResult.train_r2, 4, locale)} ·{' '}
                {t.models.bestLambda}={trainResult.best_lambda ?? '—'} ·{' '}
                {t.models.latency}={formatNumber(trainResult.inference_latency_ms, 3, locale)} ms
              </div>
            </div>
          )}
        </section>

        {/* Read-Only Offline Predict Preview */}
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">{t.models.predictTitle}</h2>
            <StatusBadge tone="ok">
              <ShieldCheck size={12} />
              BR-C-01
            </StatusBadge>
          </div>
          <p style={{ margin: '0 0 10px', fontSize: 12, color: 'var(--text-secondary)' }}>
            {t.models.predictSubtitle}
          </p>
          <form onSubmit={handlePredict} className="stack">
            <div className="field">
              <label>Model</label>
              <select className="select" value={predictModelId} onChange={(e) => setPredictModelId(e.target.value)}>
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.version_tag} ({m.architecture})
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>{t.models.inputNorm}</label>
              <input className="input mono" value={predictVector} onChange={(e) => setPredictVector(e.target.value)} />
            </div>
            <div>
              <button type="submit" className="btn btn-primary btn-sm" disabled={busy || !predictModelId}>
                {t.models.predictBtn}
              </button>
            </div>
          </form>

          {predictResult && predictResult.predictions[0] && (
            <div style={{ marginTop: 12 }}>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>DoF</th>
                      <th>{t.models.candidate} (°)</th>
                      <th>{t.models.baseline} (°)</th>
                      <th>{t.models.delta}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {predictResult.predictions[0].candidate_angles_deg.map((cand, i) => (
                      <tr key={i}>
                        <td className="mono">CH{i + 1}</td>
                        <td className="tabular" style={{ fontWeight: 600 }}>{formatNumber(cand, 2, locale)}°</td>
                        <td className="tabular">{formatNumber(predictResult.predictions[0].baseline_angles_deg[i], 2, locale)}°</td>
                        <td className="tabular">{formatNumber(predictResult.predictions[0].delta_deg[i], 2, locale)}°</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
