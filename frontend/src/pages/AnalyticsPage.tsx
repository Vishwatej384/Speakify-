import React, { useEffect, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Activity, Cpu, Download, FlaskConical, Play } from 'lucide-react'
import { apiRequest, getStoredToken } from '@/services/api'
import { useToast } from '@/components/Toast'
import type { BenchmarkRun, HardwareProfile } from '@/types'

export const AnalyticsPage: React.FC = () => {
  const { notify } = useToast()
  const [hw, setHw] = useState<{
    hardware: HardwareProfile
    speech_engine: { backend: string; model: string; compute_type: string; loaded: boolean }
    runtime: { cpu_percent: number; memory_percent: number; process_rss_mb: number }
  } | null>(null)
  const [overview, setOverview] = useState<{
    session_metrics: {
      total_live_or_uploaded_sessions: number
      total_segments: number
      code_switched_segments: number
      median_latency_ms: number | null
      p95_latency_ms: number | null
      avg_confidence: number | null
      avg_snr_db: number | null
      latency_series: number[]
    }
    benchmark_runs: BenchmarkRun[]
  } | null>(null)

  const [experimentType, setExperimentType] = useState<
    | 'fixed_vs_adaptive'
    | 'fast_vs_balanced_vs_precision'
    | 'noise_suppression_ablation'
    | 'vocabulary_ablation'
    | 'code_switched_vs_monolingual'
  >('fixed_vs_adaptive')
  const [snrDb, setSnrDb] = useState(6)
  const [runningExp, setRunningExp] = useState(false)

  const load = async () => {
    try {
      const [hRes, aRes] = await Promise.all([
        apiRequest<NonNullable<typeof hw>>('/api/system/hardware'),
        apiRequest<NonNullable<typeof overview>>('/api/analytics/overview'),
      ])
      setHw(hRes)
      setOverview(aRes)
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to load analytics', 'error')
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const handleRunExperiment = async () => {
    setRunningExp(true)
    try {
      await apiRequest('/api/analytics/run-experiment', {
        method: 'POST',
        body: JSON.stringify({
          experiment_type: experimentType,
          noise_snr_db: snrDb,
        }),
      })
      notify('Benchmark experiment completed with real measured metrics', 'success')
      await load()
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Experiment failed', 'error')
    } finally {
      setRunningExp(false)
    }
  }

  const handleExport = async (fmt: 'csv' | 'json') => {
    const res = await fetch(`/api/analytics/export?fmt=${fmt}`, {
      headers: { Authorization: `Bearer ${getStoredToken()}` },
    })
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `speakify_benchmarks.${fmt}`
    a.click()
    URL.revokeObjectURL(url)
  }

  const latencyChartData = (overview?.session_metrics.latency_series || []).map((val, idx) => ({
    segment: idx + 1,
    latencyMs: val,
  }))

  const runComparisonData = (overview?.benchmark_runs || [])
    .slice(0, 6)
    .reverse()
    .map((r) => ({
      name: r.name.replace('[SYNTHETIC] ', '').slice(0, 24),
      WER_pct: Math.round((r.metrics.wer || 0) * 1000) / 10,
      CritAcc_pct: Math.round((r.metrics.critical_info_accuracy || 0) * 1000) / 10,
      MedianMs: r.metrics.median_latency_ms || 0,
    }))

  const m = overview?.session_metrics

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">AI Performance & Benchmarking Lab</h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Genuine measured telemetry & reproducible ablation runs. Synthetic fixtures are explicitly labeled [SYNTHETIC].
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleExport('csv')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs font-medium"
          >
            <Download className="h-3.5 w-3.5" /> Export CSV
          </button>
          <button
            type="button"
            onClick={() => void handleExport('json')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs font-medium"
          >
            <Download className="h-3.5 w-3.5" /> Export JSON
          </button>
        </div>
      </div>

      {/* Measured Live Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <p className="text-xs text-[var(--text-secondary)]">Median Latency</p>
          <p className="text-2xl font-bold font-mono mt-1">
            {m?.median_latency_ms != null ? `${m.median_latency_ms} ms` : 'N/A'}
          </p>
        </div>
        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <p className="text-xs text-[var(--text-secondary)]">P95 Latency</p>
          <p className="text-2xl font-bold font-mono mt-1">
            {m?.p95_latency_ms != null ? `${m.p95_latency_ms} ms` : 'N/A'}
          </p>
        </div>
        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <p className="text-xs text-[var(--text-secondary)]">Code-Switched Segments</p>
          <p className="text-2xl font-bold font-mono mt-1">{m?.code_switched_segments ?? 0}</p>
        </div>
        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <p className="text-xs text-[var(--text-secondary)]">Backend & Process RSS</p>
          <p className="text-sm font-bold font-mono mt-2">
            {hw ? `${hw.speech_engine.backend} (${hw.speech_engine.model})` : '—'}
          </p>
          <p className="text-xs text-[var(--text-secondary)] font-mono mt-0.5">
            {hw
              ? `${hw.hardware.os_name} · ${hw.hardware.gpu_vendor || 'CPU'} · ${hw.runtime.process_rss_mb} MB`
              : ''}
          </p>
        </div>
      </div>

      {/* Experiment Runner */}
      <section className="rounded-2xl border border-violet-500/30 bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex items-center gap-2">
          <FlaskConical className="h-5 w-5 text-violet-400" />
          <h2 className="text-base font-semibold">Run Reproducible Research Ablation</h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Experiment Comparison</label>
            <select
              value={experimentType}
              onChange={(e) => setExperimentType(e.target.value as typeof experimentType)}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              <option value="fixed_vs_adaptive">Fixed 2.0s Window vs Balanced Hybrid</option>
              <option value="fast_vs_balanced_vs_precision">Fast vs Balanced vs Precision Modes</option>
              <option value="noise_suppression_ablation">Noise Suppression Enabled vs Disabled</option>
              <option value="vocabulary_ablation">Personalized Vocabulary Enabled vs Disabled</option>
              <option value="code_switched_vs_monolingual">Quiet Baseline vs Noisy Adaptive</option>
            </select>
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">
              Simulated Room Noise SNR ({snrDb} dB)
            </label>
            <input
              type="range"
              min={0}
              max={25}
              value={snrDb}
              onChange={(e) => setSnrDb(Number(e.target.value))}
              className="w-full accent-violet-600 mt-2"
            />
          </div>
          <div className="flex items-end">
            <button
              type="button"
              disabled={runningExp}
              onClick={() => void handleRunExperiment()}
              className="w-full rounded-xl bg-violet-600 hover:bg-violet-500 disabled:opacity-50 py-2.5 px-4 font-semibold text-white inline-flex items-center justify-center gap-2"
            >
              <Play className="h-4 w-4" />
              {runningExp ? 'Running Real Audio Benchmark...' : 'Run Benchmark Experiment'}
            </button>
          </div>
        </div>
      </section>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
          <h3 className="text-sm font-semibold mb-4 flex items-center gap-2">
            <Activity className="h-4 w-4 text-cyan-400" /> Ablation Comparison (WER % vs Latency ms)
          </h3>
          {runComparisonData.length === 0 ? (
            <div className="h-56 flex items-center justify-center text-xs text-[var(--text-secondary)]">
              Run an experiment above to populate real benchmark comparison charts.
            </div>
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={runComparisonData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                  <XAxis dataKey="name" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="WER_pct" name="WER (%)" fill="#8b5cf6" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="CritAcc_pct" name="Critical Info (%)" fill="#10b981" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
          <h3 className="text-sm font-semibold mb-4 flex items-center gap-2">
            <Cpu className="h-4 w-4 text-violet-400" /> Live Session Inference Latency Timeline (ms)
          </h3>
          {latencyChartData.length === 0 ? (
            <div className="h-56 flex items-center justify-center text-xs text-[var(--text-secondary)]">
              Complete a live or uploaded transcription session to inspect segment-by-segment latency.
            </div>
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={latencyChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                  <XAxis dataKey="segment" tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <Tooltip />
                  <Line type="monotone" dataKey="latencyMs" stroke="#06b6d4" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>
      </div>

      {/* Experiment History Table */}
      <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 overflow-x-auto">
        <h3 className="text-sm font-semibold mb-3">Recorded Experiment Runs</h3>
        {!overview?.benchmark_runs.length ? (
          <p className="text-xs text-[var(--text-secondary)]">No benchmark runs recorded yet.</p>
        ) : (
          <table className="w-full text-left text-xs">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border-subtle)]">
              <tr>
                <th className="py-2 pr-3">Experiment</th>
                <th className="py-2 pr-3">WER</th>
                <th className="py-2 pr-3">CER</th>
                <th className="py-2 pr-3">Crit Info Acc</th>
                <th className="py-2 pr-3">Wrong Lang / Script</th>
                <th className="py-2 pr-3">ASR Inf (Med/P95)</th>
                <th className="py-2 pr-3">E2E Cap (Med/P95)</th>
                <th className="py-2 pr-3">RTF</th>
                <th className="py-2">Hypothesis Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {overview.benchmark_runs.map((r) => (
                <tr key={r.id}>
                  <td className="py-2.5 pr-3 font-medium">{r.name}</td>
                  <td className="py-2.5 pr-3 font-mono">{(r.metrics.wer * 100).toFixed(1)}%</td>
                  <td className="py-2.5 pr-3 font-mono">{(r.metrics.cer * 100).toFixed(1)}%</td>
                  <td className="py-2.5 pr-3 font-mono">{(r.metrics.critical_info_accuracy * 100).toFixed(1)}%</td>
                  <td className="py-2.5 pr-3 font-mono">
                    {((r.metrics.wrong_language_rate ?? 0) * 100).toFixed(1)}% /{' '}
                    {((r.metrics.unexpected_script_rate ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="py-2.5 pr-3 font-mono">
                    {r.metrics.median_latency_ms} / {r.metrics.p95_latency_ms} ms
                  </td>
                  <td className="py-2.5 pr-3 font-mono">
                    {r.metrics.median_e2e_ms != null
                      ? `${r.metrics.median_e2e_ms} / ${r.metrics.p95_e2e_ms} ms`
                      : '—'}
                  </td>
                  <td className="py-2.5 pr-3 font-mono">{r.metrics.rtf}x</td>
                  <td className="py-2.5 text-[var(--text-secondary)] max-w-xs truncate">{r.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  )
}
