import React, { useEffect, useState } from 'react'
import { CheckCircle2, Cpu, Languages, Mic, ShieldCheck, Sparkles, X } from 'lucide-react'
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
  const [prefLang, setPrefLang] = useState(user?.preferred_language || 'en')
  const [defaultMode, setDefaultMode] = useState(user?.default_mode || 'balanced')
  const [micPermission, setMicPermission] = useState<'unknown' | 'granted' | 'denied'>('unknown')

  useEffect(() => {
    if (!open) return
    void apiRequest<NonNullable<typeof readyInfo>>('/api/ready')
      .then(setReadyInfo)
      .catch(() => {})
  }, [open])

  if (!open) return null

  const testMicPermission = async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setMicPermission('denied')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach((t) => t.stop())
      setMicPermission('granted')
      notify('Microphone access ready!', 'success')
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
      <div className="max-w-xl w-full rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-2xl space-y-5">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
          <div className="flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-violet-400" />
            <h2 id="onboarding-wizard-title" className="text-base font-bold">
              Speakify V2 First-Time Setup Wizard (Step {step} of 3)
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
              <Cpu className="h-4 w-4 text-cyan-400" /> Hardware &amp; Local Engine Readiness
            </div>
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3.5 space-y-1.5 font-mono">
              <div>Host CPU: {hardware?.cpu_brand || 'Detecting...'} ({hardware?.ram_total_gb ?? '?'} GB RAM)</div>
              <div>
                ASR Backend: {readyInfo?.asr.backend || hardware?.recommended_backend || 'auto'} · Model:{' '}
                {readyInfo?.asr.model || hardware?.recommended_model || 'small'}
              </div>
              <div>
                Database: {readyInfo?.database_dialect || 'sqlite'} · Mode: {readyInfo?.deployment_mode || 'local'}
              </div>
            </div>
            <p className="text-[var(--text-secondary)]">
              Speakify runs Whisper ASR locally without paid APIs. Models stay cached on your machine.
            </p>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-3 text-xs">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Languages className="h-4 w-4 text-violet-400" /> Language Lock &amp; Hybrid Mode Defaults
            </div>
            <p className="text-[var(--text-secondary)]">
              To prevent unrelated-script hallucinations (such as Urdu/Cyrillic in English speech), Speakify defaults new accounts to explicit <strong>English</strong> transcription with translation disabled.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block">
                <span className="block mb-1 font-medium">Primary Spoken Language</span>
                <select
                  value={prefLang}
                  onChange={(e) => setPrefLang(e.target.value)}
                  className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
                >
                  <option value="en">English (Recommended Default)</option>
                  <option value="te">Telugu (తెలుగు)</option>
                  <option value="auto">Telugu–English Code-Switched</option>
                  <option value="hi">Hindi (हिन्दी)</option>
                  <option value="ta">Tamil (தமிழ்)</option>
                </select>
              </label>
              <label className="block">
                <span className="block mb-1 font-medium">Hybrid Inference Preset</span>
                <select
                  value={defaultMode}
                  onChange={(e) => setDefaultMode(e.target.value as typeof defaultMode)}
                  className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
                >
                  <option value="balanced">Balanced (Dynamic Speed + Accuracy)</option>
                  <option value="fast">Fast (Lowest Latency)</option>
                  <option value="precision">Precision (Beam=4 Context)</option>
                </select>
              </label>
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-3 text-xs">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <ShieldCheck className="h-4 w-4 text-emerald-400" /> Microphone &amp; Privacy Check
            </div>
            <p className="text-[var(--text-secondary)]">
              Audio capture never starts automatically. Passwords use salted bcrypt hashes; local SQLite data stays on disk without transparent DB encryption unless OS disk encryption is enabled.
            </p>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => void testMicPermission()}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 font-semibold hover:border-violet-400"
              >
                <Mic className="h-4 w-4 text-violet-400" /> Check Mic Permission
              </button>
              {micPermission === 'granted' && (
                <span className="inline-flex items-center gap-1 text-emerald-400 font-semibold">
                  <CheckCircle2 className="h-4 w-4" /> Ready
                </span>
              )}
              {micPermission === 'denied' && (
                <span className="text-rose-400">Permission blocked or no mic available</span>
              )}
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
            {step < 3 ? (
              <button
                type="button"
                onClick={() => setStep((s) => Math.min(3, s + 1))}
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
                  Save &amp; Finish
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
