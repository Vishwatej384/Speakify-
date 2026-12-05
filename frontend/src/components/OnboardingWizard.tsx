import React, { useEffect, useState } from 'react'
import {
  Activity,
  CheckCircle2,
  Cpu,
  HardDrive,
  Languages,
  Mic,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react'
import { apiRequest } from '@/services/api'
import { useAuth } from '@/stores/AuthContext'
import { useToast } from '@/components/Toast'
import type { HardwareProfile } from '@/types'

interface Props {
  open: boolean
  hardware: HardwareProfile | null
  onClose: () => void
  onStartLive: () => void
}

interface ModelSpec {
  model: string
  disk_mb: number
  min_ram_gb: number
  english_quality: string
  indic_quality: string
  relative_speed: string
}

export const OnboardingWizard: React.FC<Props> = ({
  open,
  hardware,
  onClose,
  onStartLive,
}) => {
  const { user, refreshUser } = useAuth()
  const { notify } = useToast()
  const [step, setStep] = useState(1)
  const [readyInfo, setReadyInfo] = useState<{
    status: string
    database_dialect: string
    deployment_mode: string
    asr: { backend: string; model: string; loaded: boolean }
  } | null>(null)
  const [modelCatalog, setModelCatalog] = useState<ModelSpec[]>([])
  const [calibrating, setCalibrating] = useState(false)
  const [calResult, setCalResult] = useState<{
    calibration: { inference_ms: number; measured_rtf: number; backend_used: string; model_used: string }
    recommendation: { recommended_model: string; recommended_mode: string; tradeoff_summary: string; disk_space_sufficient: boolean }
  } | null>(null)

  const [prefLang, setPrefLang] = useState(user?.preferred_language || 'en')
  const [defaultMode, setDefaultMode] = useState(user?.default_mode || 'balanced')
  const [skipOptionalAi, setSkipOptionalAi] = useState(true)
  const [micPermission, setMicPermission] = useState<'unknown' | 'granted' | 'denied'>('unknown')
  const [mics, setMics] = useState<Array<{ deviceId: string; label: string }>>([])
  const [selectedMic, setSelectedMic] = useState('')

  useEffect(() => {
    if (!open) return
    void apiRequest<NonNullable<typeof readyInfo>>('/api/ready').then(setReadyInfo).catch(() => {})
    void apiRequest<{ model_catalog?: ModelSpec[] }>('/api/system/hardware')
      .then((res) => setModelCatalog(res.model_catalog || []))
      .catch(() => {})
  }, [open])

  if (!open) return null

  const runCalibration = async () => {
    setCalibrating(true)
    try {
      const res = await apiRequest<NonNullable<typeof calResult>>('/api/system/calibrate', {
        method: 'POST',
      })
      setCalResult(res)
      if (res.recommendation.recommended_mode) {
        setDefaultMode(res.recommendation.recommended_mode as typeof defaultMode)
      }
      notify(`Host calibration: ${res.calibration.measured_rtf}x RTF`, 'success')
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Calibration failed', 'error')
    } finally {
      setCalibrating(false)
    }
  }

  const testMicPermission = async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setMicPermission('denied')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach((t) => t.stop())
      setMicPermission('granted')
      const list = await navigator.mediaDevices.enumerateDevices()
      const inputs = list
        .filter((d) => d.kind === 'audioinput')
        .map((d, idx) => ({ deviceId: d.deviceId, label: d.label || `Microphone ${idx + 1}` }))
      setMics(inputs)
      if (inputs[0]) setSelectedMic(inputs[0].deviceId)
      notify('Microphone access & device list ready!', 'success')
    } catch {
      setMicPermission('denied')
      notify('Microphone permission denied in browser.', 'error')
    }
  }

  const finishWizard = async (goLive = false) => {
    try {
      await apiRequest('/api/auth/profile', {
        method: 'PATCH',
        body: JSON.stringify({
          preferred_language: prefLang,
          default_mode: defaultMode,
        }),
      })
      await refreshUser()
    } catch {
      // non-fatal if skipped
    }
    try {
      localStorage?.setItem('speakify_onboarding_done', '1')
    } catch {
      // ignore
    }
    onClose()
    if (goLive) onStartLive()
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="onboarding-wizard-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
    >
      <div className="max-w-2xl w-full max-h-[90vh] overflow-y-auto rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-2xl space-y-5">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
          <div className="flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-violet-400" />
            <h2 id="onboarding-wizard-title" className="text-base font-bold">
              Speakify V3 First-Time Setup Wizard (Step {step} of 5)
            </h2>
          </div>
          <button
            type="button"
            onClick={() => void finishWizard(false)}
            aria-label="Close setup wizard"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {step === 1 && (
          <div className="space-y-3 text-xs">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Cpu className="h-4 w-4 text-cyan-400" /> 1. Cross-Platform Hardware Compatibility
            </div>
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3.5 space-y-1.5 font-mono text-[11px]">
              <div>
                OS / CPU: {hardware?.os_name || '?'} ({hardware?.architecture || '?'}) · {hardware?.cpu_brand || 'Detecting...'}
              </div>
              <div>
                Memory / Disk: {hardware?.ram_total_gb ?? '?'} GB RAM ({hardware?.ram_available_gb ?? '?'} GB free) · {hardware?.free_disk_gb ?? '?'} GB Disk Free
              </div>
              <div>
                GPU: {hardware?.gpu_vendor || 'CPU-Only'} ({hardware?.gpu_name || 'Standard'}) · Verified Accel: {hardware?.acceleration_verified ? 'Yes' : 'CPU int8'}
              </div>
              <div>
                Backends Available: {(hardware?.available_backends || ['faster-whisper-cpu']).join(', ')}
              </div>
              <div>
                Deployment Mode: {readyInfo?.deployment_mode || 'local'} · Database: {readyInfo?.database_dialect || 'sqlite'}
              </div>
            </div>
            <p className="text-[var(--text-secondary)]">
              Speakify adapts automatically to Apple Silicon, NVIDIA CUDA, or everyday Windows/macOS/Linux CPU-only laptops with zero paid APIs.
            </p>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 font-semibold text-sm">
                <HardDrive className="h-4 w-4 text-violet-400" /> 2. Speech Models &amp; Host Calibration
              </div>
              <button
                type="button"
                disabled={calibrating}
                onClick={() => void runCalibration()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-3 py-1.5 font-semibold text-white"
              >
                <Activity className="h-3.5 w-3.5" />
                {calibrating ? 'Testing Host RTF...' : 'Run Calibration Test'}
              </button>
            </div>

            {calResult && (
              <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-3 space-y-1">
                <div className="font-mono text-[11px] text-emerald-300">
                  Measured RTF: {calResult.calibration.measured_rtf}x ({calResult.calibration.inference_ms}ms) · Backend: {calResult.calibration.backend_used}
                </div>
                <p>{calResult.recommendation.tradeoff_summary}</p>
              </div>
            )}

            <div className="max-h-40 overflow-y-auto space-y-1.5">
              {modelCatalog.map((m) => (
                <div key={m.model} className="flex items-center justify-between rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-1.5 font-mono text-[11px]">
                  <span className="font-semibold text-violet-300">
                    {m.model} ({m.disk_mb} MB · {m.min_ram_gb}+ GB RAM)
                  </span>
                  <span className="text-[var(--text-secondary)]">{m.english_quality}</span>
                </div>
              ))}
            </div>

            <label className="flex items-center gap-2 cursor-pointer pt-1">
              <input
                type="checkbox"
                checked={skipOptionalAi}
                onChange={(e) => setSkipOptionalAi(e.target.checked)}
                className="accent-violet-600"
              />
              <span>Skip optional translation / local LLM downloads for now (core ASR works independently)</span>
            </label>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-3 text-xs">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Languages className="h-4 w-4 text-violet-400" /> 3. Spoken Languages &amp; Processing Mode
            </div>
            <p className="text-[var(--text-secondary)]">
              Single-language English lock avoids unrelated scripts on noisy mics; select Multilingual for Telugu–English code-switching.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block">
                <span className="block mb-1 font-medium">Primary Spoken Language</span>
                <select
                  value={prefLang}
                  onChange={(e) => setPrefLang(e.target.value)}
                  className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
                >
                  <option value="en">English Only (Recommended Default)</option>
                  <option value="te">Telugu (తెలుగు)</option>
                  <option value="auto">Telugu–English Code-Switched</option>
                  <option value="hi">Hindi (हिन्दी)</option>
                  <option value="ta">Tamil (தமிழ்)</option>
                </select>
              </label>
              <label className="block">
                <span className="block mb-1 font-medium">Processing Mode</span>
                <select
                  value={defaultMode}
                  onChange={(e) => setDefaultMode(e.target.value as typeof defaultMode)}
                  className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
                >
                  <option value="fast">Fast (Lowest Latency)</option>
                  <option value="balanced">Balanced (Recommended)</option>
                  <option value="precision">Precision (Extended Context)</option>
                  <option value="high_accuracy_recording">High Accuracy Recording (Sentence Capture / Slow Laptops)</option>
                </select>
              </label>
            </div>
          </div>
        )}

        {step === 4 && (
          <div className="space-y-3 text-xs">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Mic className="h-4 w-4 text-emerald-400" /> 4. Microphone Permission &amp; Selection
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={() => void testMicPermission()}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 font-semibold hover:border-violet-400"
              >
                <Mic className="h-4 w-4 text-violet-400" /> Check Mic Permission &amp; List Devices
              </button>
              {micPermission === 'granted' && (
                <span className="inline-flex items-center gap-1 text-emerald-400 font-semibold">
                  <CheckCircle2 className="h-4 w-4" /> Permission Granted ({mics.length} device{mics.length === 1 ? '' : 's'})
                </span>
              )}
              {micPermission === 'denied' && (
                <span className="text-rose-400">Permission blocked or unavailable</span>
              )}
            </div>
            {mics.length > 0 && (
              <select
                value={selectedMic}
                onChange={(e) => setSelectedMic(e.target.value)}
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
              >
                {mics.map((m) => (
                  <option key={m.deviceId} value={m.deviceId}>
                    {m.label}
                  </option>
                ))}
              </select>
            )}
          </div>
        )}

        {step === 5 && (
          <div className="space-y-3 text-xs">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <ShieldCheck className="h-4 w-4 text-emerald-400" /> 5. Ready &amp; Privacy Confirmation
            </div>
            <p className="text-[var(--text-secondary)]">
              Audio capture requires explicit consent every session, local recordings stay OFF by default, and live AudioWorklet continuous resampling (16 kHz PCM16 LE) protects speech quality across Chrome, Edge, Brave, Firefox, and Safari.
            </p>
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3 font-mono text-[11px]">
              Default Lang: {prefLang.toUpperCase()} · Mode: {defaultMode} · Installed Models: {(hardware?.installed_models || []).length}
            </div>
          </div>
        )}

        <div className="flex items-center justify-between border-t border-[var(--border-subtle)] pt-3 text-xs">
          <button
            type="button"
            disabled={step === 1}
            onClick={() => setStep((s) => Math.max(1, s - 1))}
            className="rounded-xl border border-[var(--border-subtle)] px-3 py-1.5 disabled:opacity-40"
          >
            Back
          </button>
          <div className="flex items-center gap-2">
            {step < 5 ? (
              <button
                type="button"
                onClick={() => setStep((s) => Math.min(5, s + 1))}
                className="rounded-xl bg-violet-600 px-4 py-1.5 font-semibold text-white"
              >
                Next Step →
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => void finishWizard(false)}
                  className="rounded-xl border border-[var(--border-subtle)] px-3 py-1.5"
                >
                  Save &amp; Dashboard
                </button>
                <button
                  type="button"
                  onClick={() => void finishWizard(true)}
                  className="rounded-xl bg-violet-600 px-4 py-1.5 font-semibold text-white"
                >
                  Save &amp; Open Live Studio →
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
