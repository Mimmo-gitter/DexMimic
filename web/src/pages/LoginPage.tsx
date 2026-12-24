import { useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { Globe, Hand, ShieldCheck, UserCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useI18n } from '../i18n/I18nContext';
import { ApiError } from '../lib/api';

const DEMO_ACCOUNTS = [
  { roleKey: 'roleOperator' as const, email: 'operator@dexmimic.io', pass: 'Operator123!', badge: 'operator' },
  { roleKey: 'roleResearcher' as const, email: 'researcher@dexmimic.io', pass: 'Researcher123!', badge: 'researcher' },
  { roleKey: 'roleMaintainer' as const, email: 'maintainer@dexmimic.io', pass: 'Maintainer123!', badge: 'maintainer' },
];

export function LoginPage() {
  const { login, register } = useAuth();
  const { locale, t, setLocale } = useI18n();
  const navigate = useNavigate();

  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('researcher@dexmimic.io');
  const [password, setPassword] = useState('Researcher123!');
  const [fullName, setFullName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSubmitting(true);
    try {
      if (mode === 'login') {
        await login(email.trim(), password);
        navigate('/');
      } else {
        await register(email.trim(), fullName.trim(), password);
        setNotice(t.login.registerSuccess);
        setMode('login');
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const quickFill = (demoEmail: string, demoPass: string) => {
    setMode('login');
    setEmail(demoEmail);
    setPassword(demoPass);
    setError(null);
    setNotice(null);
  };

  return (
    <div className="login-page">
      <div style={{ width: '100%', maxWidth: 880, display: 'flex', justifyContent: 'flex-end', marginBottom: 10 }}>
        <button
          type="button"
          className="topbar-toggle"
          onClick={() => void setLocale(locale === 'uk-UA' ? 'en-US' : 'uk-UA')}
          data-testid="login-locale-toggle"
        >
          <Globe size={13} />
          {locale === 'uk-UA' ? 'Українська (UA)' : 'English (EN)'}
        </button>
      </div>

      <div className="login-shell">
        <aside className="login-aside">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
              <span className="brand-mark" style={{ width: 34, height: 34 }}>
                <Hand size={20} />
              </span>
              <div>
                <div style={{ fontSize: 18, fontWeight: 700 }}>DexMimic v0.4.0</div>
                <div style={{ fontSize: 12, color: '#bcd4ee' }}>{t.app.subtitle}</div>
              </div>
            </div>

            <h2 style={{ fontSize: 17, margin: '0 0 8px', fontWeight: 700 }}>{t.login.asideTitle}</h2>
            <p style={{ fontSize: 13, lineHeight: 1.55, color: '#d7e5f5', margin: '0 0 18px' }}>
              {t.login.asideBody}
            </p>

            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 9, fontSize: 12.5 }}>
              {[t.login.spec1, t.login.spec2, t.login.spec3, t.login.spec4].map((line, i) => (
                <li key={i} style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
                  <ShieldCheck size={15} color="#4ade80" style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          </div>

          <div
            style={{
              padding: '8px 10px',
              background: 'rgba(13, 75, 60, 0.7)',
              border: '1px solid #27a37e',
              borderRadius: 5,
              fontSize: 12,
              display: 'flex',
              alignItems: 'center',
              gap: 7,
            }}
          >
            <ShieldCheck size={15} color="#6ee7b7" />
            <span>{t.app.offlineBoundary}</span>
          </div>
        </aside>

        <section className="login-form-pane">
          <div>
            <h1 style={{ margin: 0, fontSize: 20, fontWeight: 700 }}>
              {mode === 'login' ? t.login.title : t.login.signUp}
            </h1>
            <p style={{ margin: '3px 0 0', fontSize: 12.5, color: 'var(--text-secondary)' }}>
              {t.login.subtitle}
            </p>
          </div>

          {error && <div className="alert alert-danger">{error}</div>}
          {notice && <div className="alert alert-ok">{notice}</div>}

          <form onSubmit={handleSubmit} className="stack" style={{ gap: 11 }}>
            {mode === 'register' && (
              <div className="field">
                <label htmlFor="fullName">{t.login.fullName}</label>
                <input
                  id="fullName"
                  className="input"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                  minLength={2}
                />
              </div>
            )}

            <div className="field">
              <label htmlFor="email">{t.login.email}</label>
              <input
                id="email"
                type="email"
                className="input"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoComplete="username"
              />
            </div>

            <div className="field">
              <label htmlFor="password">{t.login.password}</label>
              <input
                id="password"
                type="password"
                className="input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={mode === 'register' ? 8 : 1}
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={submitting} style={{ padding: '8px 14px' }}>
              {submitting ? t.app.loading : mode === 'login' ? t.login.signIn : t.login.signUp}
            </button>
          </form>

          <button
            type="button"
            className="btn btn-sm"
            style={{ alignSelf: 'flex-start' }}
            onClick={() => {
              setMode(mode === 'login' ? 'register' : 'login');
              setError(null);
              setNotice(null);
            }}
          >
            {mode === 'login' ? t.login.switchToRegister : t.login.switchToLogin}
          </button>

          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12 }}>
            <div style={{ fontSize: 11.5, fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-muted)', marginBottom: 8 }}>
              {t.login.demoHeading}
            </div>
            <div className="stack" style={{ gap: 6 }}>
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  className="demo-btn"
                  data-testid={`demo-${acc.badge}`}
                  onClick={() => quickFill(acc.email, acc.pass)}
                >
                  <span style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                    <UserCheck size={14} color="#0f4c81" />
                    <span style={{ fontWeight: 600, fontSize: 12.5 }}>{t.login[acc.roleKey]}</span>
                  </span>
                  <span className="mono" style={{ color: 'var(--text-secondary)', fontSize: 11.5 }}>
                    {acc.email}
                  </span>
                </button>
              ))}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
