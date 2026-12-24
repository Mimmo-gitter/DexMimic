import { useEffect, useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  BrainCircuit,
  Cpu,
  Globe,
  Hand,
  LayoutDashboard,
  Lock,
  LogOut,
  ShieldCheck,
  Sliders,
  Settings2,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useI18n } from '../i18n/I18nContext';
import { edgeApi } from '../lib/iot';
import { TIMEZONES } from '../lib/format';
import type { SupportedLocale, UnitSystem } from '../types/api';

export function Layout() {
  const { user, logout } = useAuth();
  const { locale, units, timezone, t, setLocale, setUnits, setTimezone } = useI18n();
  const [edgeOnline, setEdgeOnline] = useState<boolean>(false);

  useEffect(() => {
    let active = true;
    const probe = async () => {
      try {
        await edgeApi.getStatus();
        if (active) setEdgeOnline(true);
      } catch {
        if (active) setEdgeOnline(false);
      }
    };
    void probe();
    const id = window.setInterval(() => void probe(), 8000);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, []);

  const isMaintainer = user?.role.name === 'maintainer';

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <div className="brand">
            <span className="brand-mark">
              <Hand size={17} />
            </span>
            <span>{t.app.title}</span>
            <span className="brand-ver">v0.4.0</span>
          </div>

          <span className="brc01-pill" data-testid="brc01-badge">
            <ShieldCheck size={14} />
            {t.app.offlineBoundary}
          </span>
        </div>

        <div className="topbar-right">
          <span className="edge-dot-pill" title="/edge/status">
            <span className={`dot ${edgeOnline ? 'ok' : 'off'}`} />
            {edgeOnline ? t.app.edgeOnline : t.app.edgeOffline}
          </span>

          <button
            type="button"
            className="topbar-toggle"
            data-testid="locale-toggle"
            onClick={() => void setLocale(locale === 'uk-UA' ? 'en-US' : 'uk-UA')}
            title="Switch language (uk-UA / en-US)"
          >
            <Globe size={13} />
            {locale === 'uk-UA' ? 'UA' : 'EN'}
          </button>

          <select
            className="topbar-select"
            aria-label="Language"
            value={locale}
            onChange={(e) => void setLocale(e.target.value as SupportedLocale)}
            style={{ display: 'none' }}
          >
            <option value="uk-UA">uk-UA</option>
            <option value="en-US">en-US</option>
          </select>

          <select
            className="topbar-select"
            aria-label="Units"
            data-testid="units-select"
            value={units}
            onChange={(e) => void setUnits(e.target.value as UnitSystem)}
          >
            <option value="metric">{t.app.metric}</option>
            <option value="imperial">{t.app.imperial}</option>
          </select>

          <select
            className="topbar-select"
            aria-label="Timezone"
            data-testid="timezone-select"
            value={timezone}
            onChange={(e) => void setTimezone(e.target.value)}
          >
            {TIMEZONES.map((tz) => (
              <option key={tz} value={tz}>
                {tz}
              </option>
            ))}
          </select>

          {user && (
            <div className="user-chip">
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {user.email}
              </span>
              <span className="role-tag">{user.role.name}</span>
            </div>
          )}

          <button type="button" className="topbar-toggle" onClick={logout} title={t.app.logout}>
            <LogOut size={13} />
            {t.app.logout}
          </button>
        </div>
      </header>

      <div className="app-body">
        <nav className="sidebar" aria-label="Main navigation">
          <div className="nav-section-label">{t.nav.sectionMain}</div>
          <NavLink to="/" end className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <span className="nav-link-inner">
              <LayoutDashboard size={16} />
              {t.nav.dashboard}
            </span>
          </NavLink>
          <NavLink to="/calibrations" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <span className="nav-link-inner">
              <Sliders size={16} />
              {t.nav.calibrations}
            </span>
          </NavLink>
          <NavLink to="/sessions" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <span className="nav-link-inner">
              <Activity size={16} />
              {t.nav.sessions}
            </span>
          </NavLink>
          <NavLink to="/models" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <span className="nav-link-inner">
              <BrainCircuit size={16} />
              {t.nav.models}
            </span>
          </NavLink>
          <NavLink to="/iot" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <span className="nav-link-inner">
              <Cpu size={16} />
              {t.nav.iot}
            </span>
          </NavLink>

          <div className="nav-section-label">{t.nav.sectionSystem}</div>
          <NavLink to="/admin" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <span className="nav-link-inner">
              <Settings2 size={16} />
              {t.nav.admin}
            </span>
            {!isMaintainer && <Lock size={13} color="#8b9ab0" aria-label={t.nav.maintainerOnly} />}
          </NavLink>

          <div className="sidebar-footer">
            <div>DexMimic Lab 5 Client</div>
            <div className="mono" style={{ fontSize: 11, marginTop: 2 }}>
              {locale} · {units} · {timezone}
            </div>
          </div>
        </nav>

        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
