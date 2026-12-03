import React, { useState } from 'react'
import { ArrowLeftRight, X } from 'lucide-react'
import { apiRequest } from '@/services/api'
import type { SpeechSession } from '@/types'

interface Props {
  open: boolean
  sessions: SpeechSession[]
  onClose: () => void
}

interface CompareSummary {
  id: string
  title: string
  duration_sec: number
  inference_mode: string
  segment_count: number
  language_distribution: Record<string, number>
  decision_count: number
  confirmed_decisions: number
  action_count: number
  completed_actions: number
  correction_count: number
  avg_inference_ms: number
  avg_e2e_latency_ms: number
  speaker_stats: Array<{ speaker_label: string; speaking_sec: number; share_percent: number }>
}

export const CompareSessionsModal: React.FC<Props> = ({ open, sessions, onClose }) => {
  const [leftId, setLeftId] = useState(sessions[0]?.id || '')
  const [rightId, setRightId] = useState(sessions[1]?.id || sessions[0]?.id || '')
  const [result, setResult] = useState<{ left: CompareSummary; right: CompareSummary } | null>(null)
  const [loading, setLoading] = useState(false)

  if (!open) return null

  const runCompare = async () => {
    if (!leftId || !rightId) return
    setLoading(true)
    try {
      const res = await apiRequest<{ left: CompareSummary; right: CompareSummary }>(
        `/api/sessions/compare?a=${encodeURIComponent(leftId)}&b=${encodeURIComponent(rightId)}`
      )
      setResult(res)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="compare-sessions-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
    >
      <div className="max-w-3xl w-full rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-2xl space-y-4">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
          <div className="flex items-center gap-2">
            <ArrowLeftRight className="h-5 w-5 text-violet-400" />
            <h2 id="compare-sessions-title" className="text-base font-bold">
              Compare Two Sessions
            </h2>
          </div>
          <button type="button" onClick={onClose} aria-label="Close session comparison">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
          <select
            value={leftId}
            onChange={(e) => setLeftId(e.target.value)}
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
          >
            {sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
          <select
            value={rightId}
            onChange={(e) => setRightId(e.target.value)}
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
          >
            {sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={loading}
            onClick={() => void runCompare()}
            className="rounded-xl bg-violet-600 px-4 py-2 font-semibold text-white"
          >
            {loading ? 'Comparing...' : 'Compare Sessions'}
          </button>
        </div>

        {result && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            {[result.left, result.right].map((item, idx) => (
              <div
                key={`${item.id}-${idx}`}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-4 space-y-2"
              >
                <div className="font-bold text-sm text-violet-300">{item.title}</div>
                <div className="grid grid-cols-2 gap-2 font-mono text-[11px]">
                  <div>Duration: {item.duration_sec}s</div>
                  <div>Mode: {item.inference_mode}</div>
                  <div>Segments: {item.segment_count}</div>
                  <div>Edits: {item.correction_count}</div>
                  <div>Decisions: {item.decision_count} ({item.confirmed_decisions} ok)</div>
                  <div>Actions: {item.action_count} ({item.completed_actions} done)</div>
                  <div>Avg ASR: {item.avg_inference_ms} ms</div>
                  <div>Avg E2E: {item.avg_e2e_latency_ms} ms</div>
                </div>
                <div>
                  <span className="font-semibold">Languages:</span>{' '}
                  {Object.entries(item.language_distribution)
                    .map(([k, v]) => `${k.toUpperCase()}:${v}`)
                    .join(', ') || '—'}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
