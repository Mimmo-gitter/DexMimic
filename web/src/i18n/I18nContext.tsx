import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { api, getStoredToken } from '../lib/api';
import type { SupportedLocale, UnitSystem } from '../types/api';
import { enUS } from './en-US';
import type { Dictionary } from './types';
import { ukUA } from './uk-UA';

interface I18nContextValue {
  locale: SupportedLocale;
  units: UnitSystem;
  timezone: string;
  t: Dictionary;
  setLocale: (locale: SupportedLocale) => Promise<void>;
  setUnits: (units: UnitSystem) => Promise<void>;
  setTimezone: (timezone: string) => Promise<void>;
  syncFromServer: () => Promise<void>;
}

const I18nContext = createContext<I18nContextValue | null>(null);

const LOCALE_KEY = 'dexmimic_locale';
const UNITS_KEY = 'dexmimic_units';
const TZ_KEY = 'dexmimic_tz';

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<SupportedLocale>(() => {
    const saved = localStorage.getItem(LOCALE_KEY);
    return saved === 'en-US' ? 'en-US' : 'uk-UA';
  });
  const [units, setUnitsState] = useState<UnitSystem>(() => {
    const saved = localStorage.getItem(UNITS_KEY);
    return saved === 'imperial' ? 'imperial' : 'metric';
  });
  const [timezone, setTimezoneState] = useState<string>(() => {
    return localStorage.getItem(TZ_KEY) || 'Europe/Kyiv';
  });

  useEffect(() => {
    document.documentElement.lang = locale === 'uk-UA' ? 'uk' : 'en';
  }, [locale]);

  const syncFromServer = useCallback(async () => {
    if (!getStoredToken()) return;
    try {
      const prefs = await api.getPreferences();
      setLocaleState(prefs.preferred_locale);
      setUnitsState(prefs.preferred_unit_system);
      setTimezoneState(prefs.preferred_timezone);
      localStorage.setItem(LOCALE_KEY, prefs.preferred_locale);
      localStorage.setItem(UNITS_KEY, prefs.preferred_unit_system);
      localStorage.setItem(TZ_KEY, prefs.preferred_timezone);
    } catch {
      // keep local defaults if offline
    }
  }, []);

  const setLocale = useCallback(async (next: SupportedLocale) => {
    setLocaleState(next);
    localStorage.setItem(LOCALE_KEY, next);
    if (getStoredToken()) {
      try {
        await api.updatePreferences({ preferred_locale: next });
      } catch {
        // non-blocking
      }
    }
  }, []);

  const setUnits = useCallback(async (next: UnitSystem) => {
    setUnitsState(next);
    localStorage.setItem(UNITS_KEY, next);
    if (getStoredToken()) {
      try {
        await api.updatePreferences({ preferred_unit_system: next });
      } catch {
        // non-blocking
      }
    }
  }, []);

  const setTimezone = useCallback(async (next: string) => {
    setTimezoneState(next);
    localStorage.setItem(TZ_KEY, next);
    if (getStoredToken()) {
      try {
        await api.updatePreferences({ preferred_timezone: next });
      } catch {
        // non-blocking
      }
    }
  }, []);

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      units,
      timezone,
      t: locale === 'en-US' ? enUS : ukUA,
      setLocale,
      setUnits,
      setTimezone,
      syncFromServer,
    }),
    [locale, units, timezone, setLocale, setUnits, setTimezone, syncFromServer]
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    throw new Error('useI18n must be used within I18nProvider');
  }
  return ctx;
}
