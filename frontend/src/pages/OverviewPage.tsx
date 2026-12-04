import React, { useEffect, useState } from 'react'
import {
  Activity,
  Cpu,
  FileAudio,
  FlaskConical,
  Mic,
  PlayCircle,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { apiRequest } from '@/services/api'
import { useAuth } from '@/stores/AuthContext'
import { useToast } from '@/components/Toast'
import { OnboardingWizard } from '@/components/OnboardingWizard'
import type { NavSection } from '@/components/Layout'
import type { HardwareProfile, SpeechSession } from '@/types'

interface OverviewProps {
  onNavigate: (section: NavSection, sessionId?: string) => void
}

export const OverviewPage: React.FC<OverviewProps> = ({ onNavigate }) => {
  const { user } = useAuth()
  const { notify } = useToast()
  const [hardware, setHardware] = useState<HardwareProfile | null>(null)
  const [sessions, setSessions] = useState<SpeechSession[]>([])
  const [stats, setStats] = useState<{
    total_live_or_uploaded_sessions: number
    total_segments: number
    median_latency_ms: number | null
    avg_confidence: number | null
  } | null>(null)
  const [loading, setLoading] = useState(true)
  const [creatingDemo, setCreatingDemo] = useState(false)
  const [wizardOpen, setWizardOpen] = useState(() => {
    try {
      return typeof localStorage?.getItem === 'function' && !localStorage.getItem('speakify_onboarding_done')
    } catch {
      return false
    }
  })

  const loadData = async () => {
    setLoading(true)
    try {
      const [hwData, sessData, analyticsData] = await Promise.all([
        apiRequest<{ hardware: HardwareProfile }>('/api/system/hardware'),
        apiRequest<{ sessions: SpeechSession[] }>('/api/sessions'),
        apiRequest<{
          session_metrics: {
            total_live_or_uploaded_sessions: number
            total_segments: number
            median_latency_ms: number | null
            avg_confidence: number | null
          }
        }>('/api/analytics/overview'),
      ])
      setHardware(hwData.hardware)
      setSessions(sessData.sessions)
      setStats(analyticsData.session_metrics)
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to load workspace overview', 'error')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadData()
  }, [])

  const handleLoadDemo = async () => {
    setCreatingDemo(true)
    try {
      const data = await apiRequest<{ session: SpeechSession }>('/api/sessions/demo', {
        method: 'POST',
      })
      notify('Loaded clearly labeled Demo Sample session', 'success')
      onNavigate('history', data.session.id)
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to load demo session', 'error')
    } finally {
      setCreatingDemo(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Welcome, {user?.full_name}
          </h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Speakify local speech intelligence workspace · Every Voice. Every Language. Understood.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => onNavigate('live')}
            className="inline-flex items-center gap-2 rounded-xl bg-violet-600 hover:bg-violet-500 px-4 py-2.5 text-sm font-semibold text-white transition shadow-lg shadow-violet-600/20"
          >
            <Mic className="h-4 w-4" />
            Start Live Captions
          </button>
          <button
            type="button"
            onClick={() => setWizardOpen(true)}
            className="inline-flex items-center gap-2 rounded-xl border border-violet-500/40 bg-violet-500/10 hover:bg-violet-500/20 px-4 py-2.5 text-sm font-medium text-violet-300 transition"
          >
            <Sparkles className="h-4 w-4" /> Setup Wizard
          </button>
          <button
            type="button"
            disabled={creatingDemo}
            onClick={() => void handleLoadDemo()}
            className="inline-flex items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-elevated)] px-4 py-2.5 text-sm font-medium transition"
          >
            <PlayCircle className="h-4 w-4 text-cyan-400" />
            {creatingDemo ? 'Loading Demo...' : 'Load Demo Sample'}
          </button>
        </div>
      </div>

      {/* Measured Metrics Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Recorded Sessions</span>
            <Mic className="h-4 w-4 text-violet-400" />
          </div>
          <p className="text-2xl font-bold mt-2 font-mono">
            {loading ? '—' : stats?.total_live_or_uploaded_sessions ?? 0}
          </p>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Excludes labeled demo fixtures
          </p>
        </div>

        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Transcript Segments</span>
            <Sparkles className="h-4 w-4 text-cyan-400" />
          </div>
          <p className="text-2xl font-bold mt-2 font-mono">
            {loading ? '—' : stats?.total_segments ?? 0}
          </p>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Measured across live & uploaded audio
          </p>
        </div>

        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Median Inference Latency</span>
            <Activity className="h-4 w-4 text-emerald-400" />
          </div>
          <p className="text-2xl font-bold mt-2 font-mono">
            {loading
              ? '—'
              : stats?.median_latency_ms != null
                ? `${stats.median_latency_ms} ms`
                : 'No runs yet'}
          </p>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Adaptive local ASR measurement
          </p>
        </div>

        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span>Hardware Profile</span>
            <Cpu className="h-4 w-4 text-amber-400" />
          </div>
          <p className="text-lg font-bold mt-2 truncate">
            {hardware ? hardware.cpu_brand : 'Detecting...'}
          </p>
          <p className="text-xs text-[var(--text-secondary)] mt-1 font-mono">
            {hardware
              ? `${hardware.ram_total_gb} GB · ${hardware.recommended_backend} (${hardware.recommended_model})`
              : '—'}
          </p>
        </div>
      </div>

      {/* Quick Action Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <button
          type="button"
          onClick={() => onNavigate('upload')}
          className="text-left rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-violet-500/50 p-5 transition"
        >
          <FileAudio className="h-5 w-5 text-violet-400 mb-3" />
          <h2 className="font-semibold text-sm">Transcribe Audio File</h2>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Upload WAV, MP3, M4A, or WebM lectures & meetings asynchronously without blocking live captions.
          </p>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('analytics')}
          className="text-left rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-violet-500/50 p-5 transition"
        >
          <FlaskConical className="h-5 w-5 text-cyan-400 mb-3" />
          <h2 className="font-semibold text-sm">Run Benchmark Ablations</h2>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Compare Fixed-Window vs Adaptive Inference, Noise Suppression, and Vocabulary prompting with real WER/CER & RTF.
          </p>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('settings')}
          className="text-left rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-violet-500/50 p-5 transition"
        >
          <ShieldCheck className="h-5 w-5 text-emerald-400 mb-3" />
          <h2 className="font-semibold text-sm">Offline Privacy & Consent</h2>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Recording is disabled by default. Configure local retention, delete sessions, or export before deletion.
          </p>
        </button>
      </div>

      {/* Recent Sessions */}
      <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-base font-semibold">Recent Sessions</h2>
          <button
            type="button"
            onClick={() => onNavigate('history')}
            className="text-xs font-medium text-violet-400 hover:underline"
          >
            View all
          </button>
        </div>

        {loading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-14 rounded-xl bg-[var(--bg-elevated)] animate-pulse" />
            ))}
          </div>
        ) : sessions.length === 0 ? (
          <div className="text-center py-8 text-sm text-[var(--text-secondary)]">
            No sessions yet. Start a live caption session or click{' '}
            <span className="text-violet-400 font-medium">Load Demo Sample</span> to explore
            Speakify with a Telugu–English meeting fixture.
          </div>
        ) : (
          <div className="divide-y divide-[var(--border-subtle)]">
            {sessions.slice(0, 5).map((s) => (
              <div
                key={s.id}
                className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-sm truncate">{s.title}</span>
                    {s.is_demo && (
                      <span className="rounded-full bg-cyan-500/15 px-2 py-0.5 text-[10px] font-semibold text-cyan-400">
                        DEMO SAMPLE
                      </span>
                    )}
                    <span className="rounded-full bg-[var(--bg-elevated)] px-2 py-0.5 text-[10px] font-mono text-[var(--text-secondary)]">
                      {s.inference_mode}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    {s.duration_sec}s · Language: {s.language_mode} · {new Date(s.created_at).toLocaleString()}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate('history', s.id)}
                  className="self-start sm:self-center rounded-lg border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium hover:bg-[var(--bg-elevated)]"
                >
                  Open Transcript
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
      <OnboardingWizard
        open={wizardOpen}
        hardware={hardware}
        onClose={() => setWizardOpen(false)}
        onStartLive={() => onNavigate('live')}
      />
    </div>
  )
}
