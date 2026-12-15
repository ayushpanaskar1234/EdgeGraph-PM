import { useEffect, useState } from 'react'
import { getHistoricalPhysicalAssessment } from '../services/api'
import type { AnomalyLatest, HardwareStatus, HistoricalPhysicalAssessment, ModelSelection } from '../types/api'
import PhysicalLiveControls from './PhysicalLiveControls'
import StatusBadge from './ui/StatusBadge'

export default function PhysicalInferencePanel({ selection, hardware, anomaly, onChanged, role = 'ADMIN' }: { selection: ModelSelection | null; hardware?: HardwareStatus | null; anomaly?: AnomalyLatest | null; onChanged?: () => Promise<void>; role?: string }) {
  const [assessment, setAssessment] = useState<HistoricalPhysicalAssessment | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!selection?.experimental_physical_model.available) return
    let active = true
    void getHistoricalPhysicalAssessment().then(value => { if (active) setAssessment(value) })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Historical assessment unavailable') })
    return () => { active = false }
  }, [selection?.experimental_physical_model.available])

  const physical = selection?.experimental_physical_model
  return <section className="panel" aria-label="Experimental physical inference">
    <h2>Experimental physical vibration model</h2>
    <div className="mt-3 flex flex-wrap gap-2"><StatusBadge status="EXPERIMENTAL_PHYSICAL_VIBRATION" tone="history" /><StatusBadge status={physical?.state} /><StatusBadge status={selection?.current_inference_eligible ? 'READY' : 'UNAVAILABLE'} /></div>
    <p className="mt-2 text-sm text-slate-300">Model: {physical?.model_id ?? 'unavailable'} · Source: LIVE_HARDWARE · {physical?.feature_count ?? 9} vibration features · {physical?.state ?? 'unavailable'}</p>
    <p className="mt-1 text-sm text-slate-300">Active source: {selection?.source ?? 'none'} · Operating state: {selection?.operating_state ?? 'UNKNOWN'} · Current inference: {selection?.current_inference_eligible ? 'eligible' : 'unavailable'}</p>
    <p className="mt-1 text-sm text-amber-200">{selection?.reason ?? physical?.reason ?? 'Model selection unavailable'}</p>
    {['ADMIN'].includes(role) ? <PhysicalLiveControls selection={selection} hardware={hardware} onChanged={onChanged} /> : <p className="text-sm text-slate-400">Physical inference controls require Engineer or Administrator access.</p>}
    <p className="mt-2 text-sm">Current physical result: {selection?.source === 'LIVE_HARDWARE' && anomaly?.state === 'READY' && !anomaly.historical ? `${anomaly.result?.classification ?? 'UNAVAILABLE'} · score ${anomaly.result?.decision_function_score.toFixed(5) ?? '—'} · ${anomaly.result?.event_status ?? 'NONE'}` : 'UNAVAILABLE'}</p>
    <p className="text-xs text-amber-200">{selection?.source === 'LIVE_HARDWARE' && anomaly?.state !== 'READY' ? anomaly?.reason : null}</p>
    <p className="mt-2 text-xs text-slate-400">Features: {physical?.feature_names.join(', ') ?? 'unavailable'}. Trained on {physical?.training_windows ?? '—'} windows; evaluated on {physical?.evaluation_windows ?? '—'} independent windows.</p>
    {error && <p role="alert" className="mt-2 text-xs text-amber-200">Historical assessment: {error}</p>}
    {assessment && <div className="mt-4 rounded-lg border border-purple-500/40 bg-purple-950/10 p-3" aria-label="Historical physical assessment">
      <h3 className="font-semibold">Historical offline assessment</h3>
      <div className="mt-2"><StatusBadge status="HISTORICAL_OFFLINE" /></div>
      <p className="mt-1 text-xs text-sky-200">{assessment.provenance} · saved session {assessment.session_id} · STEADY_RUNNING windows only. These are historical results, not current LIVE_HARDWARE predictions.</p>
      <p className="mt-2 text-sm">{assessment.evaluated_windows} windows: {assessment.normal_predictions} NORMAL, {assessment.anomaly_predictions} ANOMALY. Median decision score {assessment.decision_score.median.toFixed(5)}.</p>
      <p className="mt-1 text-xs text-slate-400">Score range {assessment.decision_score.min.toFixed(5)} to {assessment.decision_score.max.toFixed(5)}; mean {assessment.decision_score.mean.toFixed(5)}. Confirmed events {assessment.confirmed_events}; resolved events {assessment.resolved_events}.</p>
      <p className="mt-1 text-xs text-slate-400">Historical graph impact: {assessment.historical_impact.availability}; {assessment.historical_impact.affected.length} affected graph nodes. {assessment.historical_impact.limitation}</p>
      <ul className="mt-2 list-disc pl-5 text-xs text-amber-200">{assessment.limitations.map(item => <li key={item}>{item}</li>)}</ul>
    </div>}
  </section>
}
