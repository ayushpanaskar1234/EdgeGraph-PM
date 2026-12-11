export default function MetricCard({ label, value, unit, note, tone = 'default' }: { label: string; value: string | number | null | undefined; unit?: string; note?: string; tone?: 'default' | 'good' | 'warn' | 'bad' }) {
  return <article className={`metric-card metric-${tone}`}><h3>{label}</h3><p className="metric-value tabular-nums">{value == null || value === '' ? 'Unavailable' : value}<span>{value == null || value === '' ? '' : ` ${unit ?? ''}`}</span></p>{note && <p className="metric-note">{note}</p>}</article>
}
