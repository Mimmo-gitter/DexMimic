import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { I18nProvider } from '../i18n/I18nContext';
import { ToastProvider } from '../components/Toast';
import { AuthProvider } from '../context/AuthContext';
import { LoginPage } from '../pages/LoginPage';

function renderLogin() {
  return render(
    <I18nProvider>
      <ToastProvider>
        <AuthProvider>
          <MemoryRouter>
            <LoginPage />
          </MemoryRouter>
        </AuthProvider>
      </ToastProvider>
    </I18nProvider>
  );
}

describe('LoginPage', () => {
  it('quick-fills credentials from demo role buttons', async () => {
    const user = userEvent.setup();
    renderLogin();

    const emailInput = screen.getByLabelText(/Електронна пошта/i) as HTMLInputElement;
    const passwordInput = screen.getByLabelText(/Пароль/i) as HTMLInputElement;

    await user.click(screen.getByTestId('demo-operator'));
    expect(emailInput.value).toBe('operator@dexmimic.io');
    expect(passwordInput.value).toBe('Operator123!');

    await user.click(screen.getByTestId('demo-maintainer'));
    expect(emailInput.value).toBe('maintainer@dexmimic.io');
    expect(passwordInput.value).toBe('Maintainer123!');

    await user.click(screen.getByTestId('demo-researcher'));
    expect(emailInput.value).toBe('researcher@dexmimic.io');
    expect(passwordInput.value).toBe('Researcher123!');
  });

  it('toggles between login and register modes', async () => {
    const user = userEvent.setup();
    renderLogin();

    expect(screen.queryByLabelText(/Повне ім’я/i)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Створити акаунт оператора/i }));
    expect(screen.getByLabelText(/Повне ім’я/i)).toBeInTheDocument();
  });
});
