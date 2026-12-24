import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import {
  Archive,
  Database,
  Download,
  FileDown,
  HardDrive,
  Lock,
  RefreshCw,
  ScrollText,
  Settings,
  Shield,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useI18n } from '../i18n/I18nContext';
import { useToast } from '../components/Toast';
import { api, ApiError } from '../lib/api';
import { formatBytes, formatDateTime, shortHash } from '../lib/format';
import { StatusBadge } from '../components/StatusBadge';
import type {
  AuditLogRead,
  BackupRecordRead,
  CertificateRead,
  DofChannelRead,
  FirmwareReleaseManifest,
  GloveRead,
  HandRead,
  RoleName,
  SystemDiagnosticsResponse,
  SystemSettingRead,
  UserRead,
} from '../types/api';

type AdminTab =
  | 'hardware'
  | 'users'
  | 'settings'
  | 'audit'
  | 'backups'
  | 'exportImport'
  | 'diagnostics'
  | 'pki'
  | 'gdpr';

export function AdminPage() {
  const { user } = useAuth();
  const { locale, units, timezone, t } = useI18n();
  const toast = useToast();

  const [tab, setTab] = useState<AdminTab>('hardware');
  const [busy, setBusy] = useState(false);

  // Data states
  const [gloves, setGloves] = useState<GloveRead[]>([]);
  const [hands, setHands] = useState<HandRead[]>([]);
  const [dofs, setDofs] = useState<DofChannelRead[]>([]);
  const [users, setUsers] = useState<UserRead[]>([]);
  const [settings, setSettings] = useState<SystemSettingRead[]>([]);
  const [settingDrafts, setSettingDrafts] = useState<Record<string, string>>({});
  const [auditLogs, setAuditLogs] = useState<AuditLogRead[]>([]);
  const [backups, setBackups] = useState<BackupRecordRead[]>([]);
  const [diagnostics, setDiagnostics] = useState<SystemDiagnosticsResponse | null>(null);
  const [certs, setCerts] = useState<CertificateRead[]>([]);
  const [firmwares, setFirmwares] = useState<FirmwareReleaseManifest[]>([]);

  // Form states
  const [newGloveCode, setNewGloveCode] = useState('GLOVE-LAB5-02');
  const [newGloveName, setNewGloveName] = useState('Lab 5 Spare Glove');
  const [newHandCode, setNewHandCode] = useState('HAND-LAB5-02');
  const [newHandName, setNewHandName] = useState('Lab 5 Tendon Hand');
  const [newUserEmail, setNewUserEmail] = useState('');
  const [newUserName, setNewUserName] = useState('');
  const [newUserPass, setNewUserPass] = useState('');
  const [newUserRole, setNewUserRole] = useState<RoleName>('operator');
  const [exportScope, setExportScope] = useState<'all' | 'sessions' | 'settings' | 'hardware'>('all');
  const [exportFmt, setExportFmt] = useState<'json' | 'csv'>('json');
  const [excludeFailed, setExcludeFailed] = useState(true);
  const [importJson, setImportJson] = useState('{\n  "dry_run": true,\n  "settings": {},\n  "gloves": [],\n  "hands": []\n}');
  const [importOutput, setImportOutput] = useState('');
  const [certCn, setCertCn] = useState('edge-glove-01.dexmimic.local');
  const [certType, setCertType] = useState<'edge_device' | 'server_tls'>('edge_device');
  const [certOutput, setCertOutput] = useState('');
  const [gdprOutput, setGdprOutput] = useState('');

  const isMaintainer = user?.role.name === 'maintainer';

  const loadTab = useCallback(
    async (target: AdminTab) => {
      if (!isMaintainer) return;
      try {
        if (target === 'hardware') {
          const [g, h, d] = await Promise.all([api.listGloves(), api.listHands(), api.listDofChannels()]);
          setGloves(g);
          setHands(h);
          setDofs(d);
        } else if (target === 'users') {
          setUsers(await api.listUsers());
        } else if (target === 'settings') {
          const s = await api.listSettings();
          setSettings(s);
          const drafts: Record<string, string> = {};
          s.forEach((row) => {
            drafts[row.key] = row.value;
          });
          setSettingDrafts(drafts);
        } else if (target === 'audit') {
          setAuditLogs(await api.listAuditLogs(100));
        } else if (target === 'backups') {
          setBackups(await api.listBackups());
        } else if (target === 'diagnostics') {
          setDiagnostics(await api.getDiagnostics());
        } else if (target === 'pki') {
          setCerts(await api.listCertificates());
        } else if (target === 'gdpr') {
          const [u, fw] = await Promise.all([api.listUsers(), api.listFirmwareReleases().catch(() => [])]);
          setUsers(u);
          setFirmwares(fw);
        }
      } catch (err) {
        toast.push(err instanceof ApiError ? err.detail : String(err), 'danger');
      }
    },
    [isMaintainer, toast]
  );

  useEffect(() => {
    void loadTab(tab);
  }, [tab, loadTab]);

  // Clear RBAC guard for non-maintainers
  if (!isMaintainer) {
    return (
      <section className="card" data-testid="admin-rbac-guard" style={{ maxWidth: 640 }}>
        <div className="row" style={{ gap: 10, marginBottom: 8 }}>
          <Lock size={22} color="#b42318" />
          <h1 className="page-title" style={{ fontSize: 18 }}>{t.admin.rbacDeniedTitle}</h1>
        </div>
        <p style={{ margin: '0 0 12px', color: 'var(--text-secondary)' }}>{t.admin.rbacDeniedBody}</p>
        <StatusBadge tone="danger">
          Current role: {user?.role.name ?? 'anonymous'} (required: maintainer)
        </StatusBadge>
      </section>
    );
  }

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
      toast.push(`${label}: OK`, 'ok');
    } catch (err) {
      toast.push(err instanceof ApiError ? err.detail : String(err), 'danger');
    } finally {
      setBusy(false);
    }
  };

  const handleAddGlove = async (e: FormEvent) => {
    e.preventDefault();
    await run(t.admin.addGlove, async () => {
      await api.createGlove({ device_code: newGloveCode.trim(), name: newGloveName.trim() });
      await loadTab('hardware');
    });
  };

  const handleAddHand = async (e: FormEvent) => {
    e.preventDefault();
    await run(t.admin.addHand, async () => {
      await api.createHand({ device_code: newHandCode.trim(), name: newHandName.trim(), servo_model: 'Feetech STS3215' });
      await loadTab('hardware');
    });
  };

  const handleAddUser = async (e: FormEvent) => {
    e.preventDefault();
    await run(t.admin.addUser, async () => {
      await api.createUser({
        email: newUserEmail.trim(),
        full_name: newUserName.trim(),
        password: newUserPass,
        role_name: newUserRole,
      });
      setNewUserEmail('');
      setNewUserName('');
      setNewUserPass('');
      await loadTab('users');
    });
  };

  const handleImport = async (dryRun: boolean) => {
    await run(dryRun ? t.admin.dryRun : t.admin.runImport, async () => {
      const parsed = JSON.parse(importJson) as Record<string, unknown>;
      const res = await api.importData({
        dry_run: dryRun,
        settings: (parsed.settings as Record<string, string>) || {},
        gloves: (parsed.gloves as Record<string, unknown>[]) || [],
        hands: (parsed.hands as Record<string, unknown>[]) || [],
      });
      setImportOutput(JSON.stringify(res, null, 2));
    });
  };

  const handleIssueCert = async (e: FormEvent) => {
    e.preventDefault();
    await run(t.admin.issueCert, async () => {
      const res = await api.issueCertificate({
        common_name: certCn.trim(),
        cert_type: certType,
        valid_days: 365,
      });
      setCertOutput(
        `Issued serial=${res.certificate.serial_number}\nSHA-256=${res.certificate.fingerprint_sha256}`
      );
      await loadTab('pki');
    });
  };

  const tabs: Array<{ id: AdminTab; label: string; icon: typeof HardDrive }> = [
    { id: 'hardware', label: t.admin.tabs.hardware, icon: HardDrive },
    { id: 'users', label: t.admin.tabs.users, icon: Users },
    { id: 'settings', label: t.admin.tabs.settings, icon: Settings },
    { id: 'audit', label: t.admin.tabs.audit, icon: ScrollText },
    { id: 'backups', label: t.admin.tabs.backups, icon: Archive },
    { id: 'exportImport', label: t.admin.tabs.exportImport, icon: FileDown },
    { id: 'diagnostics', label: t.admin.tabs.diagnostics, icon: Database },
    { id: 'pki', label: t.admin.tabs.pki, icon: Shield },
    { id: 'gdpr', label: t.admin.tabs.gdpr, icon: ShieldCheck },
  ];

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">{t.admin.title}</h1>
          <p className="page-subtitle">{t.admin.subtitle}</p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-sm" onClick={() => void loadTab(tab)}>
            <RefreshCw size={13} />
            {t.app.refresh}
          </button>
        </div>
      </div>

      <div className="tabs" role="tablist">
        {tabs.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              className={`tab-btn ${tab === item.id ? 'active' : ''}`}
              onClick={() => setTab(item.id)}
            >
              <Icon size={14} />
              {item.label}
            </button>
          );
        })}
      </div>

      {/* 1. Hardware */}
      {tab === 'hardware' && (
        <div className="stack">
          <div className="grid-2">
            <section className="card">
              <div className="card-header">
                <h2 className="card-title">{t.admin.glovesTitle} ({gloves.length})</h2>
              </div>
              <div className="table-wrap" style={{ marginBottom: 10 }}>
                <table className="data-table">
                  <thead><tr><th>Code</th><th>Name</th><th>Power</th><th>V_DD / R_pu</th><th>FW</th></tr></thead>
                  <tbody>
                    {gloves.map((g) => (
                      <tr key={g.id}>
                        <td className="mono" style={{ fontWeight: 600 }}>{g.device_code}</td>
                        <td>{g.name}</td>
                        <td><StatusBadge tone="info">{g.power_mode}</StatusBadge></td>
                        <td className="tabular">{g.vdd_volts}V / {g.pullup_ohms}Ω</td>
                        <td className="mono">{g.firmware_version}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <form onSubmit={handleAddGlove} className="row">
                <input className="input mono" style={{ width: 145 }} value={newGloveCode} onChange={(e) => setNewGloveCode(e.target.value)} required />
                <input className="input" style={{ flex: 1 }} value={newGloveName} onChange={(e) => setNewGloveName(e.target.value)} required />
                <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{t.admin.addGlove}</button>
              </form>
            </section>

            <section className="card">
              <div className="card-header">
                <h2 className="card-title">{t.admin.handsTitle} ({hands.length})</h2>
              </div>
              <div className="table-wrap" style={{ marginBottom: 10 }}>
                <table className="data-table">
                  <thead><tr><th>Code</th><th>Servo</th><th>Limits (deg / mA)</th><th>Link-loss</th><th>FW</th></tr></thead>
                  <tbody>
                    {hands.map((h) => (
                      <tr key={h.id}>
                        <td className="mono" style={{ fontWeight: 600 }}>{h.device_code}</td>
                        <td>{h.servo_model}</td>
                        <td className="tabular">0–{h.max_angle_deg}° / {h.contact_current_threshold_ma}mA</td>
                        <td className="tabular">{h.link_loss_timeout_ms} ms</td>
                        <td className="mono">{h.firmware_version}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <form onSubmit={handleAddHand} className="row">
                <input className="input mono" style={{ width: 145 }} value={newHandCode} onChange={(e) => setNewHandCode(e.target.value)} required />
                <input className="input" style={{ flex: 1 }} value={newHandName} onChange={(e) => setNewHandName(e.target.value)} required />
                <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{t.admin.addHand}</button>
              </form>
            </section>
          </div>

          <section className="card">
            <div className="card-header">
              <h2 className="card-title">{t.admin.dofsTitle} ({dofs.length})</h2>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>ID</th><th>Code</th><th>Display Name</th><th>Joint</th><th>I2C / Pin</th><th>Active</th></tr></thead>
                <tbody>
                  {dofs.map((d) => (
                    <tr key={d.id}>
                      <td className="tabular">{d.id}</td>
                      <td className="mono" style={{ fontWeight: 600 }}>{d.code}</td>
                      <td>{d.display_name}</td>
                      <td>{d.anatomical_joint}</td>
                      <td className="mono">{d.adc_i2c_address} / AIN{d.adc_pin}</td>
                      <td><StatusBadge tone={d.is_active ? 'ok' : 'neutral'}>{d.is_active ? 'active' : 'spare'}</StatusBadge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {/* 2. Users */}
      {tab === 'users' && (
        <section className="card stack">
          <div className="card-header">
            <h2 className="card-title">{t.admin.usersTitle} ({users.length})</h2>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Email</th><th>Full Name</th><th>Role</th><th>Locale / Units</th><th>Active</th><th>Created</th></tr></thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="mono" style={{ fontWeight: 600 }}>{u.email}</td>
                    <td>{u.full_name}</td>
                    <td>
                      <select
                        className="select"
                        style={{ width: 125 }}
                        value={u.role.name}
                        onChange={(e) =>
                          void run('Update role', async () => {
                            await api.updateUser(u.id, { role_name: e.target.value as RoleName });
                            await loadTab('users');
                          })
                        }
                      >
                        <option value="operator">operator</option>
                        <option value="researcher">researcher</option>
                        <option value="maintainer">maintainer</option>
                      </select>
                    </td>
                    <td className="mono">{u.preferred_locale} / {u.preferred_unit_system}</td>
                    <td><StatusBadge tone={u.is_active ? 'ok' : 'danger'}>{u.is_active ? 'active' : 'disabled'}</StatusBadge></td>
                    <td className="tabular">{formatDateTime(u.created_at, locale, timezone)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <form onSubmit={handleAddUser} className="form-grid" style={{ alignItems: 'end' }}>
            <div className="field"><label>Email</label><input type="email" className="input" value={newUserEmail} onChange={(e) => setNewUserEmail(e.target.value)} required /></div>
            <div className="field"><label>Full Name</label><input className="input" value={newUserName} onChange={(e) => setNewUserName(e.target.value)} required /></div>
            <div className="field"><label>Password (min 8)</label><input type="password" className="input" minLength={8} value={newUserPass} onChange={(e) => setNewUserPass(e.target.value)} required /></div>
            <div className="field">
              <label>Role</label>
              <select className="select" value={newUserRole} onChange={(e) => setNewUserRole(e.target.value as RoleName)}>
                <option value="operator">operator</option>
                <option value="researcher">researcher</option>
                <option value="maintainer">maintainer</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary" disabled={busy}>{t.admin.addUser}</button>
          </form>
        </section>
      )}

      {/* 3. Settings */}
      {tab === 'settings' && (
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">{t.admin.settingsTitle}</h2>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Key</th><th>Type</th><th>Description</th><th>Value</th><th>{t.app.actions}</th></tr></thead>
              <tbody>
                {settings.map((s) => (
                  <tr key={s.key}>
                    <td className="mono" style={{ fontWeight: 600 }}>{s.key}</td>
                    <td><StatusBadge tone="neutral">{s.value_type}</StatusBadge></td>
                    <td style={{ color: 'var(--text-secondary)' }}>{s.description}</td>
                    <td>
                      <input
                        className="input mono"
                        style={{ width: 150 }}
                        value={settingDrafts[s.key] ?? s.value}
                        onChange={(e) => setSettingDrafts({ ...settingDrafts, [s.key]: e.target.value })}
                      />
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={busy}
                        onClick={() =>
                          void run(`Save ${s.key}`, async () => {
                            await api.updateSetting(s.key, settingDrafts[s.key] ?? s.value);
                            await loadTab('settings');
                          })
                        }
                      >
                        {t.app.save}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* 4. Audit Logs */}
      {tab === 'audit' && (
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">{t.admin.auditTitle} ({auditLogs.length})</h2>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Time</th><th>Action</th><th>Resource</th><th>Status</th><th>Details</th></tr></thead>
              <tbody>
                {auditLogs.map((l) => (
                  <tr key={l.id}>
                    <td className="tabular" style={{ whiteSpace: 'nowrap' }}>{formatDateTime(l.created_at, locale, timezone)}</td>
                    <td className="mono" style={{ fontWeight: 600 }}>{l.action}</td>
                    <td className="mono">{l.resource_type} {l.resource_id ? `(${l.resource_id.slice(0, 8)})` : ''}</td>
                    <td><StatusBadge tone={l.status === 'success' ? 'ok' : 'danger'}>{l.status}</StatusBadge></td>
                    <td style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{l.details || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* 5. Backups */}
      {tab === 'backups' && (
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">{t.admin.backupsTitle} ({backups.length})</h2>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy}
              onClick={() =>
                void run(t.admin.createBackup, async () => {
                  await api.createBackup();
                  await loadTab('backups');
                })
              }
            >
              {t.admin.createBackup}
            </button>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Filename</th><th>Size</th><th>Rows</th><th>SHA-256</th><th>Status</th><th>{t.app.actions}</th></tr></thead>
              <tbody>
                {backups.length === 0 ? (
                  <tr><td colSpan={6} className="empty-state">{t.app.noData}</td></tr>
                ) : (
                  backups.map((b) => (
                    <tr key={b.id}>
                      <td className="mono" style={{ fontWeight: 600 }}>{b.filename}</td>
                      <td className="tabular">{formatBytes(b.size_bytes)}</td>
                      <td className="tabular">{b.total_rows}</td>
                      <td className="mono" style={{ fontSize: 11 }}>{shortHash(b.sha256_checksum, 8)}</td>
                      <td><StatusBadge tone={b.status === 'verified' ? 'ok' : 'info'}>{b.status}</StatusBadge></td>
                      <td>
                        <div className="row" style={{ gap: 4 }}>
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={busy}
                            onClick={() =>
                              void run(t.admin.verifyBackup, async () => {
                                const res = await api.verifyBackup(b.id, locale);
                                toast.push(res.message, res.valid ? 'ok' : 'danger');
                                await loadTab('backups');
                              })
                            }
                          >
                            {t.admin.verifyBackup}
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={busy}
                            onClick={() =>
                              void run(t.admin.dryRunRestore, async () => {
                                const res = await api.restoreBackup(b.id, true);
                                toast.push(`Dry-run OK: ${res.restored_settings_count} settings`, 'ok');
                              })
                            }
                          >
                            {t.admin.dryRunRestore}
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={busy}
                            onClick={() => void api.downloadBackup(b.id, b.filename)}
                          >
                            <Download size={12} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* 6. Export / Import */}
      {tab === 'exportImport' && (
        <div className="grid-2">
          <section className="card stack">
            <div className="card-header"><h2 className="card-title">{t.admin.exportTitle}</h2></div>
            <div className="form-grid">
              <div className="field">
                <label>Scope</label>
                <select className="select" value={exportScope} onChange={(e) => setExportScope(e.target.value as typeof exportScope)}>
                  <option value="all">all</option>
                  <option value="sessions">sessions</option>
                  <option value="settings">settings</option>
                  <option value="hardware">hardware</option>
                </select>
              </div>
              <div className="field">
                <label>Format</label>
                <select className="select" value={exportFmt} onChange={(e) => setExportFmt(e.target.value as typeof exportFmt)}>
                  <option value="json">JSON (UTF-8)</option>
                  <option value="csv">CSV (UTF-8)</option>
                </select>
              </div>
            </div>
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
              <input type="checkbox" checked={excludeFailed} onChange={(e) => setExcludeFailed(e.target.checked)} />
              {t.admin.excludeFailed}
            </label>
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy}
              onClick={() =>
                void run('Export', async () => {
                  const res = await api.exportData(exportScope, exportFmt, excludeFailed, units);
                  toast.push(`Exported ${res.filename} (${formatBytes(res.sizeBytes)})`, 'ok');
                })
              }
            >
              <Download size={14} />
              {t.app.download} {exportScope}.{exportFmt}
            </button>
          </section>

          <section className="card stack">
            <div className="card-header"><h2 className="card-title">{t.admin.importTitle}</h2></div>
            <textarea className="textarea mono" style={{ minHeight: 130 }} value={importJson} onChange={(e) => setImportJson(e.target.value)} />
            <div className="row">
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void handleImport(true)}>
                {t.admin.dryRun}
              </button>
              <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void handleImport(false)}>
                {t.admin.runImport}
              </button>
            </div>
            {importOutput && <pre className="code-box">{importOutput}</pre>}
          </section>
        </div>
      )}

      {/* 7. DB Diagnostics */}
      {tab === 'diagnostics' && (
        <section className="card stack">
          <div className="card-header"><h2 className="card-title">{t.admin.diagnosticsTitle}</h2></div>
          {diagnostics && (
            <>
              <div className="grid-kpi" style={{ marginBottom: 0 }}>
                <div className="kpi-card"><div className="kpi-label">PostgreSQL</div><div className="kpi-value" style={{ fontSize: 15 }}>{diagnostics.postgres_version.split(' ')[0]} {diagnostics.postgres_version.split(' ')[1]}</div></div>
                <div className="kpi-card info"><div className="kpi-label">TimescaleDB</div><div className="kpi-value" style={{ fontSize: 16 }}>{diagnostics.timescaledb_version || 'N/A'}</div></div>
                <div className="kpi-card ok"><div className="kpi-label">{t.admin.hypertableChunks}</div><div className="kpi-value">{diagnostics.hypertable_chunks}</div><div className="kpi-hint">{diagnostics.hypertable_name}</div></div>
                <div className="kpi-card"><div className="kpi-label">Active Model</div><div className="kpi-value mono" style={{ fontSize: 16 }}>{diagnostics.active_model_version || '—'}</div></div>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>Table</th><th>Row Count</th><th>Total Size</th></tr></thead>
                  <tbody>
                    {diagnostics.tables.map((tbl) => (
                      <tr key={tbl.table_name}>
                        <td className="mono" style={{ fontWeight: 600 }}>{tbl.table_name}</td>
                        <td className="tabular">{tbl.row_count}</td>
                        <td className="tabular">{formatBytes(tbl.total_bytes)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      )}

      {/* 8. X.509 PKI */}
      {tab === 'pki' && (
        <section className="card stack">
          <div className="card-header">
            <h2 className="card-title">{t.admin.pkiTitle} ({certs.length})</h2>
            <button type="button" className="btn btn-sm" onClick={() => void api.downloadCrl()}>
              <Download size={13} />
              {t.admin.downloadCrl}
            </button>
          </div>
          <form onSubmit={handleIssueCert} className="row">
            <input className="input mono" style={{ width: 260 }} value={certCn} onChange={(e) => setCertCn(e.target.value)} required />
            <select className="select" style={{ width: 150 }} value={certType} onChange={(e) => setCertType(e.target.value as typeof certType)}>
              <option value="edge_device">edge_device</option>
              <option value="server_tls">server_tls</option>
            </select>
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{t.admin.issueCert}</button>
          </form>
          {certOutput && <pre className="code-box">{certOutput}</pre>}
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>CN</th><th>Type</th><th>Serial</th><th>Fingerprint</th><th>Status</th><th>{t.app.actions}</th></tr></thead>
              <tbody>
                {certs.map((c) => (
                  <tr key={c.id}>
                    <td className="mono" style={{ fontWeight: 600 }}>{c.common_name}</td>
                    <td><StatusBadge tone="info">{c.cert_type}</StatusBadge></td>
                    <td className="mono" style={{ fontSize: 11 }}>{shortHash(c.serial_number, 6)}</td>
                    <td className="mono" style={{ fontSize: 11 }}>{shortHash(c.fingerprint_sha256, 6)}</td>
                    <td><StatusBadge tone={c.status === 'active' ? 'ok' : c.status === 'revoked' ? 'danger' : 'neutral'}>{c.status}</StatusBadge></td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() =>
                            void run('Verify cert', async () => {
                              const v = await api.verifyCertificate(c.id);
                              setCertOutput(JSON.stringify(v, null, 2));
                            })
                          }
                        >
                          {t.admin.verifyCert}
                        </button>
                        {c.cert_type !== 'ca' && c.status === 'active' && (
                          <>
                            <button
                              type="button"
                              className="btn btn-warn btn-sm"
                              onClick={() =>
                                void run('Rotate cert', async () => {
                                  await api.rotateCertificate(c.id, 365);
                                  await loadTab('pki');
                                })
                              }
                            >
                              {t.admin.rotateCert}
                            </button>
                            <button
                              type="button"
                              className="btn btn-danger-outline btn-sm"
                              onClick={() =>
                                void run('Revoke cert', async () => {
                                  await api.revokeCertificate(c.id, 'key_compromise');
                                  await loadTab('pki');
                                })
                              }
                            >
                              {t.admin.revokeCert}
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* 9. GDPR & OTA Firmware Releases */}
      {tab === 'gdpr' && (
        <div className="stack">
          <section className="card stack">
            <div className="card-header"><h2 className="card-title">{t.admin.gdprTitle}</h2></div>
            <div className="row">
              <button
                type="button"
                className="btn btn-ok btn-sm"
                disabled={busy}
                onClick={() => void run('Grant consent', async () => { setGdprOutput(JSON.stringify(await api.recordConsent(true), null, 2)); })}
              >
                {t.admin.grantConsent}
              </button>
              <button
                type="button"
                className="btn btn-warn btn-sm"
                disabled={busy}
                onClick={() => void run('Withdraw consent', async () => { setGdprOutput(JSON.stringify(await api.recordConsent(false), null, 2)); })}
              >
                {t.admin.withdrawConsent}
              </button>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={busy}
                onClick={() => void run('Export my data', async () => { setGdprOutput(JSON.stringify(await api.exportMyData(), null, 2)); })}
              >
                {t.admin.exportMyData}
              </button>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Email</th><th>Role</th><th>Consent</th><th>Anonymized</th><th>{t.app.actions}</th></tr></thead>
                <tbody>
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="mono">{u.email}</td>
                      <td>{u.role.name}</td>
                      <td>{u.gdpr_consent_at ? formatDateTime(u.gdpr_consent_at, locale, timezone) : '—'}</td>
                      <td>{u.anonymized_at ? <StatusBadge tone="warn">anonymized</StatusBadge> : 'no'}</td>
                      <td>
                        <div className="row" style={{ gap: 4 }}>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => void run('GDPR export', async () => { setGdprOutput(JSON.stringify(await api.adminExportUserData(u.id), null, 2)); })}
                          >
                            Export
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger-outline btn-sm"
                            disabled={u.id === user?.id || Boolean(u.anonymized_at)}
                            onClick={() =>
                              void run('Anonymize PII', async () => {
                                setGdprOutput(JSON.stringify(await api.adminAnonymizeUser(u.id), null, 2));
                                await loadTab('gdpr');
                              })
                            }
                          >
                            {t.admin.anonymizeUser}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {gdprOutput && <pre className="code-box" style={{ maxHeight: 220 }}>{gdprOutput}</pre>}
          </section>

          <section className="card">
            <div className="card-header"><h2 className="card-title">{t.admin.firmwareTitle}</h2></div>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Target</th><th>Version</th><th>Weights Schema</th><th>Size</th><th>SHA-256</th><th>{t.app.actions}</th></tr></thead>
                <tbody>
                  {firmwares.length === 0 ? (
                    <tr><td colSpan={6} className="empty-state">{t.app.noData}</td></tr>
                  ) : (
                    firmwares.map((fw) => (
                      <tr key={`${fw.target}-${fw.version}`}>
                        <td className="mono" style={{ fontWeight: 600 }}>{fw.target}</td>
                        <td className="mono">{fw.version}</td>
                        <td className="mono">{fw.min_weights_schema}</td>
                        <td className="tabular">{formatBytes(fw.size_bytes)}</td>
                        <td className="mono" style={{ fontSize: 11 }}>{shortHash(fw.sha256, 8)}</td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => void api.downloadFirmwareBundle(fw.target, fw.version)}
                          >
                            <Download size={12} />
                            {t.app.download}
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
