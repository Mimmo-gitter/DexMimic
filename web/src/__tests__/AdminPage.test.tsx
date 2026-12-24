import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { I18nProvider } from '../i18n/I18nContext';
import { ToastProvider } from '../components/Toast';
import { AdminPage } from '../pages/AdminPage';
import { api } from '../lib/api';

let currentRole: 'operator' | 'researcher' | 'maintainer' = 'operator';

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    user: {
      id: 'u1',
      email: `${currentRole}@dexmimic.io`,
      full_name: 'Test User',
      is_active: true,
      preferred_locale: 'uk-UA',
      preferred_timezone: 'Europe/Kyiv',
      preferred_unit_system: 'metric',
      gdpr_consent_at: null,
      gdpr_consent_version: null,
      anonymized_at: null,
      role: { id: 1, name: currentRole, description: currentRole },
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
    token: 'tok',
    loading: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

describe('AdminPage RBAC guard', () => {
  it('blocks non-maintainer roles with explicit RBAC message', () => {
    currentRole = 'operator';
    render(
      <I18nProvider>
        <ToastProvider>
          <AdminPage />
        </ToastProvider>
      </I18nProvider>
    );
    expect(screen.getByTestId('admin-rbac-guard')).toBeInTheDocument();
    expect(screen.getByText(/Current role: operator/i)).toBeInTheDocument();
  });

  it('renders admin tabs for maintainer role', async () => {
    currentRole = 'maintainer';
    vi.spyOn(api, 'listGloves').mockResolvedValue([]);
    vi.spyOn(api, 'listHands').mockResolvedValue([]);
    vi.spyOn(api, 'listDofChannels').mockResolvedValue([]);

    render(
      <I18nProvider>
        <ToastProvider>
          <AdminPage />
        </ToastProvider>
      </I18nProvider>
    );
    expect(screen.queryByTestId('admin-rbac-guard')).not.toBeInTheDocument();
    expect(await screen.findByRole('tab', { name: /Обладнання/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /X\.509 PKI/i })).toBeInTheDocument();
  });
});
