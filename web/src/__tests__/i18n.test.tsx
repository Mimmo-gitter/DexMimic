import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { I18nProvider, useI18n } from '../i18n/I18nContext';

function Probe() {
  const { locale, t, setLocale } = useI18n();
  return (
    <div>
      <span data-testid="locale">{locale}</span>
      <span data-testid="boundary">{t.app.offlineBoundary}</span>
      <span data-testid="nav-cal">{t.nav.calibrations}</span>
      <button type="button" onClick={() => void setLocale(locale === 'uk-UA' ? 'en-US' : 'uk-UA')}>
        switch
      </button>
    </div>
  );
}

describe('i18n context', () => {
  it('defaults to uk-UA and switches cleanly to en-US', async () => {
    const user = userEvent.setup();
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>
    );

    expect(screen.getByTestId('locale')).toHaveTextContent('uk-UA');
    expect(screen.getByTestId('boundary')).toHaveTextContent('Межа офлайн-керування');
    expect(screen.getByTestId('nav-cal')).toHaveTextContent('Калібрування');

    await user.click(screen.getByRole('button', { name: 'switch' }));

    expect(screen.getByTestId('locale')).toHaveTextContent('en-US');
    expect(screen.getByTestId('boundary')).toHaveTextContent('Offline Control Boundary');
    expect(screen.getByTestId('nav-cal')).toHaveTextContent('Calibrations');
  });
});
