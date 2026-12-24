import type { ReactNode } from 'react';

export type BadgeTone = 'ok' | 'warn' | 'danger' | 'info' | 'neutral';

export function StatusBadge({
  tone = 'neutral',
  children,
}: {
  tone?: BadgeTone;
  children: ReactNode;
}) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function sensorStatusTone(status: string): BadgeTone {
  if (status === 'ok') return 'ok';
  if (status === 'open_circuit' || status === 'short_fault') return 'danger';
  return 'warn';
}

export function modelStatusTone(status: string): BadgeTone {
  switch (status) {
    case 'released':
      return 'ok';
    case 'approved':
      return 'info';
    case 'rejected':
      return 'danger';
    case 'archived':
      return 'neutral';
    default:
      return 'warn';
  }
}

export function driftVerdictTone(verdict: string): BadgeTone {
  switch (verdict) {
    case 'healthy':
      return 'ok';
    case 'recalibration_advised':
      return 'warn';
    case 'sensor_degraded':
      return 'danger';
    default:
      return 'neutral';
  }
}

export function safetyStateTone(state: string): BadgeTone {
  switch (state) {
    case 'normal':
      return 'ok';
    case 'fallback_active':
      return 'warn';
    case 'contact_halt':
    case 'link_loss_hold':
      return 'danger';
    default:
      return 'neutral';
  }
}
