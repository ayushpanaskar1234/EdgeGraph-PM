type Tone = 'good' | 'warn' | 'bad' | 'neutral' | 'history'

export function statusTone(status: string | null | undefined): Tone {
  const value = status?.toUpperCase() ?? ''
  if (['NORMAL', 'READY', 'AVAILABLE', 'RESOLVED', 'BELOW_THRESHOLD', 'FRESH', 'CONNECTED'].includes(value)) return 'good'
  if (['WARNING', 'PENDING', 'WAITING_FOR_DATA', 'STALE'].includes(value)) return 'warn'
  if (['ANOMALY', 'CRITICAL', 'ERROR', 'FAILED'].includes(value)) return 'bad'
  if (['HISTORICAL', 'HISTORICAL_OFFLINE'].includes(value)) return 'history'
  return 'neutral'
}

export default function StatusBadge({ status, tone }: { status: string | null | undefined; tone?: Tone }) {
  return <span className="status-badge" data-tone={tone ?? statusTone(status)}>{status?.replaceAll('_', ' ') ?? 'Unavailable'}</span>
}
