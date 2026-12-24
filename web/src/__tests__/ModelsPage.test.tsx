import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { I18nProvider } from '../i18n/I18nContext';
import { ToastProvider } from '../components/Toast';
import { ModelsPage } from '../pages/ModelsPage';
import { api } from '../lib/api';

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    user: {
      id: 'u1',
      email: 'researcher@dexmimic.io',
      full_name: 'Researcher',
      is_active: true,
      preferred_locale: 'en-US',
      preferred_timezone: 'Europe/Kyiv',
      preferred_unit_system: 'metric',
      gdpr_consent_at: null,
      gdpr_consent_version: null,
      anonymized_at: null,
      role: { id: 2, name: 'researcher', description: 'Researcher' },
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

describe('ModelsPage BR-I-02 gate display', () => {
  it('displays BR-I-02 passed badge after automated evaluation', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'listModels').mockResolvedValue([
      {
        id: 'm1',
        version_tag: 'v0.5-ridge-prod',
        model_kind: 'learned_model',
        architecture: 'ridge_poly2_6dof',
        input_dof_count: 6,
        artifact_format: 'json_weights',
        artifact_uri: 'storage/models/v0.5.json',
        artifact_sha256: 'a'.repeat(64),
        latency_budget_ms: 20,
        status: 'candidate',
        is_active: false,
        training_session_count: 6,
        description: 'Candidate',
        created_by: 'u1',
        created_at: '2026-12-01T00:00:00Z',
        released_at: null,
      },
    ]);
    vi.spyOn(api, 'runEvaluation').mockResolvedValue({
      evaluation: {
        id: 'e1',
        candidate_model_id: 'm1',
        baseline_model_id: 'm0',
        evaluated_by: 'u1',
        held_out_session_count: 3,
        candidate_mean_error_deg: 1.85,
        baseline_mean_error_deg: 3.92,
        passed_gate: true,
        evaluated_at: '2026-12-01T01:00:00Z',
        notes: 'ok',
      },
      candidate_status: 'approved',
      held_out_frame_count: 300,
      candidate_rmse_deg: 2.1,
      baseline_rmse_deg: 4.5,
      candidate_p95_deg: 3.2,
      baseline_p95_deg: 6.4,
      improvement_deg: 2.07,
      paired_t_stat: 14.5,
      per_channel: [
        {
          channel_id: 1,
          channel_code: 'THUMB_FLEX',
          candidate_mae_deg: 1.8,
          baseline_mae_deg: 3.9,
          candidate_rmse_deg: 2.1,
          baseline_rmse_deg: 4.4,
          candidate_p95_deg: 3.1,
          baseline_p95_deg: 6.2,
        },
      ],
    });

    render(
      <I18nProvider>
        <ToastProvider>
          <ModelsPage />
        </ToastProvider>
      </I18nProvider>
    );

    const evalBtn = await screen.findByRole('button', { name: /Held-Out/i });
    await user.click(evalBtn);

    await waitFor(() => {
      expect(screen.getByTestId('eval-result-card')).toBeInTheDocument();
      expect(screen.getByText(/BR-I-02/i, { selector: '.badge' })).toHaveTextContent(/ГЕЙТ ПРОЙДЕНО|GATE PASSED/i);
    });
  });
});
