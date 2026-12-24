import type { SupportedLocale, UnitSystem } from '../types/api';

export const DOF_LABELS: Record<number, { code: string; uk: string; en: string }> = {
  1: { code: 'THUMB_FLEX', uk: 'Великий (згин.)', en: 'Thumb Flex' },
  2: { code: 'THUMB_ABD', uk: 'Великий (відвед.)', en: 'Thumb Abd' },
  3: { code: 'INDEX_FLEX', uk: 'Вказівний', en: 'Index Flex' },
  4: { code: 'MIDDLE_FLEX', uk: 'Середній', en: 'Middle Flex' },
  5: { code: 'RING_FLEX', uk: 'Безіменний', en: 'Ring Flex' },
  6: { code: 'PINKY_FLEX', uk: 'Мізинець', en: 'Pinky Flex' },
};

export const TIMEZONES = [
  'Europe/Kyiv',
  'UTC',
  'Europe/London',
  'Europe/Berlin',
  'America/New_York',
  'Asia/Tokyo',
];

export function convertLengthMm(mm: number, units: UnitSystem): { value: number; unit: string } {
  if (units === 'imperial') {
    return { value: Number((mm / 25.4).toFixed(3)), unit: 'in' };
  }
  return { value: Number(mm.toFixed(1)), unit: 'mm' };
}

export function convertVelocityDegS(
  degPerSec: number,
  units: UnitSystem
): { value: number; unit: string } {
  if (units === 'imperial') {
    return { value: Number((degPerSec * (Math.PI / 180)).toFixed(3)), unit: 'rad/s' };
  }
  return { value: Number(degPerSec.toFixed(1)), unit: 'deg/s' };
}

export function convertResistanceOhm(
  ohms: number | null | undefined,
  locale: SupportedLocale
): string {
  if (ohms === null || ohms === undefined || !Number.isFinite(ohms)) return '—';
  const k = ohms / 1000;
  return `${formatNumber(k, 2, locale)} kΩ`;
}

export function formatNumber(
  value: number | string | null | undefined,
  decimals = 2,
  locale: SupportedLocale = 'uk-UA'
): string {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'string' ? Number(value) : value;
  if (!Number.isFinite(n)) return '—';
  return new Intl.NumberFormat(locale, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(n);
}

export function formatDateTime(
  iso: string | null | undefined,
  locale: SupportedLocale = 'uk-UA',
  timeZone = 'Europe/Kyiv'
): string {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  try {
    return new Intl.DateTimeFormat(locale, {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    }).format(date);
  } catch {
    return date.toISOString();
  }
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function shortHash(hash: string | null | undefined, len = 12): string {
  if (!hash) return '—';
  if (hash.length <= len * 2) return hash;
  return `${hash.slice(0, len)}…${hash.slice(-6)}`;
}

export function num(value: number | string | null | undefined, fallback = 0): number {
  if (value === null || value === undefined || value === '') return fallback;
  const n = typeof value === 'string' ? Number(value) : value;
  return Number.isFinite(n) ? n : fallback;
}
