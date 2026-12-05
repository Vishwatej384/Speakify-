import React from 'react'
import { Check, Languages, Mic, Sliders, Sparkles, X } from 'lucide-react'
import type { MicrophoneDevice } from '@/hooks/useAudioStream'

export interface SessionConfigState {
  title: string
  sessionPurpose: string
  templateId: string | null
  constraintMode: 'single' | 'constrained_multi' | 'unrestricted'
  expectedLanguages: string[]
  primaryLanguage: string
  translationTarget: string
  expectedSpeakerCount: number | ''
  mode: 'fast' | 'balanced' | 'precision' | 'high_accuracy_recording' | 'fixed'
  noiseSuppression: boolean
  diarizationEnabled: boolean
  recordingConsent: boolean
  micConsent: boolean
  remoteAudioConsent?: boolean
  createRoom: boolean
}

export interface SessionTemplate {
  id: string
  label: string
  purpose: string
  desc: string
  apply: Partial<SessionConfigState>
}

export const SESSION_TEMPLATES: SessionTemplate[] = [
  {
    id: 'college_lecture',
    label: 'College Lecture',
    purpose: 'lecture',
    desc: 'Balanced mode, single or multilingual classroom notes, noise suppression on.',
    apply: {
      title: 'College Lecture Session',
      sessionPurpose: 'lecture',
      mode: 'balanced',
      noiseSuppression: true,
      diarizationEnabled: true,
      expectedSpeakerCount: 2,
    },
  },
  {
    id: 'project_meeting',
    label: 'Project Meeting',
    purpose: 'project_meeting',
    desc: 'Multi-speaker tracking, balanced latency, action & decision capture.',
    apply: {
      title: 'Project Sync & Standup',
      sessionPurpose: 'project_meeting',
      mode: 'balanced',
      noiseSuppression: true,
      diarizationEnabled: true,
      expectedSpeakerCount: 4,
    },
  },
  {
    id: 'interview_practice',
    label: 'Interview Practice',
    purpose: 'interview',
    desc: 'Precision mode for accurate technical terminology & Q&A review.',
    apply: {
      title: 'Technical Interview Practice',
      sessionPurpose: 'interview',
      mode: 'precision',
      constraintMode: 'single',
      expectedLanguages: ['en'],
      primaryLanguage: 'en',
      noiseSuppression: true,
      diarizationEnabled: true,
      expectedSpeakerCount: 2,
    },
  },
  {
    id: 'corporate_meeting',
    label: 'Corporate Meeting',
    purpose: 'corporate_meeting',
    desc: 'High-clarity diarization for multi-participant formal reviews.',
    apply: {
      title: 'Corporate Review Meeting',
      sessionPurpose: 'corporate_meeting',
      mode: 'balanced',
      noiseSuppression: true,
      diarizationEnabled: true,
      expectedSpeakerCount: 5,
    },
  },
  {
    id: 'multilingual_conversation',
    label: 'Multilingual Conversation',
    purpose: 'multilingual',
    desc: 'Constrained English + Telugu switching with hysteresis & script preservation.',
    apply: {
      title: 'Telugu–English Conversation',
      sessionPurpose: 'multilingual',
      constraintMode: 'constrained_multi',
      expectedLanguages: ['en', 'te'],
      primaryLanguage: 'en',
      mode: 'balanced',
      noiseSuppression: true,
      diarizationEnabled: true,
    },
  },
  {
    id: 'accessibility_captions',
    label: 'Accessibility Captions',
    purpose: 'accessibility',
    desc: 'Fast low-latency captions tuned for deaf and hard-of-hearing readability.',
    apply: {
      title: 'Accessibility Live Captions',
      sessionPurpose: 'accessibility',
      mode: 'fast',
      noiseSuppression: true,
      diarizationEnabled: true,
    },
  },
  {
    id: 'conference_seminar',
    label: 'Conference / Seminar',
    purpose: 'conference',
    desc: 'Live room ready with precision context and presenter focus.',
    apply: {
      title: 'Conference Seminar',
      sessionPurpose: 'conference',
      mode: 'precision',
      noiseSuppression: true,
      createRoom: true,
      expectedSpeakerCount: 2,
    },
  },
]

const LANG_OPTIONS = [
  { code: 'en', label: 'English' },
  { code: 'te', label: 'Telugu (తెలుగు)' },
  { code: 'hi', label: 'Hindi (हिन्दी)' },
  { code: 'ta', label: 'Tamil (தமிழ்)' },
]

interface Props {
  open: boolean
  config: SessionConfigState
  devices: MicrophoneDevice[]
  selectedDeviceId: string
  deploymentMode?: 'local' | 'hosted' | 'demo'
  onSelectDevice: (id: string) => void
  onChange: (next: SessionConfigState) => void
  onClose: () => void
  onOpenDiagnostics: () => void
  onStart: () => void
}

export const SessionSetupModal: React.FC<Props> = ({
  open,
  config,
  devices,
  selectedDeviceId,
  deploymentMode = 'local',
  onSelectDevice,
  onChange,
  onClose,
  onOpenDiagnostics,
  onStart,
}) => {
  if (!open) return null

  const toggleExpectedLang = (code: string) => {
    const exists = config.expectedLanguages.includes(code)
    let next = exists
      ? config.expectedLanguages.filter((c) => c !== code)
      : [...config.expectedLanguages, code]
    if (next.length === 0) next = [config.primaryLanguage || 'en']
    const nextPrimary = next.includes(config.primaryLanguage) ? config.primaryLanguage : next[0]
    onChange({
      ...config,
      expectedLanguages: next,
      primaryLanguage: nextPrimary,
      constraintMode: next.length > 1 ? 'constrained_multi' : 'single',
    })
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="setup-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
    >
      <div className="max-w-3xl w-full max-h-[90vh] overflow-y-auto rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-2xl space-y-5">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
          <div className="flex items-center gap-2.5">
            <Sliders className="h-5 w-5 text-violet-400" />
            <div>
              <h2 id="setup-modal-title" className="text-lg font-bold">
                Smart Session Configuration
              </h2>
              <p className="text-xs text-[var(--text-secondary)]">
                Choose a template or customize spoken language constraints, inference speed, and microphone settings.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close session configuration"
            className="p-1.5 rounded-lg text-[var(--text-secondary)] hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* 7 Templates */}
        <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
            Session Templates
          </p>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {SESSION_TEMPLATES.map((tpl) => {
              const active = config.templateId === tpl.id
              return (
                <button
                  key={tpl.id}
                  type="button"
                  onClick={() =>
                    onChange({
                      ...config,
                      ...tpl.apply,
                      templateId: tpl.id,
                    })
                  }
                  className={`text-left rounded-xl border p-2.5 text-xs transition ${
                    active
                      ? 'border-violet-500 bg-violet-500/15 text-white'
                      : 'border-[var(--border-subtle)] bg-[var(--bg-app)] hover:border-violet-500/40'
                  }`}
                >
                  <div className="font-semibold flex items-center justify-between gap-1">
                    <span className="truncate">{tpl.label}</span>
                    {active && <Check className="h-3.5 w-3.5 text-violet-400 shrink-0" />}
                  </div>
                  <p className="text-[10px] text-[var(--text-secondary)] mt-1 line-clamp-2">
                    {tpl.desc}
                  </p>
                </button>
              )
            })}
          </div>
        </div>

        {/* Name, Purpose & Speakers */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Session Name</label>
            <input
              type="text"
              value={config.title}
              onChange={(e) => onChange({ ...config, title: e.target.value })}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            />
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Session Purpose</label>
            <input
              type="text"
              value={config.sessionPurpose}
              onChange={(e) => onChange({ ...config, sessionPurpose: e.target.value })}
              placeholder="e.g., lecture, standup, interview"
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            />
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">
              Expected Speakers (optional)
            </label>
            <input
              type="number"
              min={1}
              max={20}
              value={config.expectedSpeakerCount}
              onChange={(e) =>
                onChange({
                  ...config,
                  expectedSpeakerCount: e.target.value ? Number(e.target.value) : '',
                })
              }
              placeholder="Auto-detect"
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            />
          </div>
        </div>

        {/* Constrained Language Section */}
        <div className="rounded-xl border border-violet-500/25 bg-[var(--bg-app)] p-4 space-y-3 text-xs">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <span className="font-semibold inline-flex items-center gap-1.5">
              <Languages className="h-4 w-4 text-violet-400" />
              Source Language Constraints (Prevents Urdu/Unrelated Script Hallucinations)
            </span>
            <select
              value={config.constraintMode}
              onChange={(e) => {
                const cm = e.target.value as SessionConfigState['constraintMode']
                onChange({
                  ...config,
                  constraintMode: cm,
                  expectedLanguages:
                    cm === 'single'
                      ? [config.primaryLanguage]
                      : config.expectedLanguages.length < 2 && cm === 'constrained_multi'
                        ? [config.primaryLanguage, config.primaryLanguage === 'te' ? 'en' : 'te']
                        : config.expectedLanguages,
                })
              }}
              className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"
            >
              <option value="single">Single Language (Strict Lock)</option>
              <option value="constrained_multi">Constrained Multilingual (Code-Switching)</option>
              <option value="unrestricted">Unrestricted Auto-Detect (Experimental)</option>
            </select>
          </div>

          {config.constraintMode !== 'unrestricted' && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <p className="text-[11px] text-[var(--text-secondary)] mb-1.5">
                  {config.constraintMode === 'single'
                    ? 'Spoken Language'
                    : 'Expected Spoken Languages'}
                </p>
                <div className="flex flex-wrap gap-2">
                  {LANG_OPTIONS.map((opt) => {
                    const checked =
                      config.constraintMode === 'single'
                        ? config.primaryLanguage === opt.code
                        : config.expectedLanguages.includes(opt.code)
                    return (
                      <button
                        key={opt.code}
                        type="button"
                        onClick={() => {
                          if (config.constraintMode === 'single') {
                            onChange({
                              ...config,
                              primaryLanguage: opt.code,
                              expectedLanguages: [opt.code],
                            })
                          } else {
                            toggleExpectedLang(opt.code)
                          }
                        }}
                        className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                          checked
                            ? 'border-violet-500 bg-violet-600 text-white'
                            : 'border-[var(--border-subtle)] bg-[var(--bg-surface)]'
                        }`}
                      >
                        {opt.label}
                      </button>
                    )
                  })}
                </div>
              </div>

              <div>
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1.5">
                  Primary Language (Hysteresis Anchor & Fallback)
                </label>
                <select
                  value={config.primaryLanguage}
                  onChange={(e) => {
                    const p = e.target.value
                    const nextExp = config.expectedLanguages.includes(p)
                      ? config.expectedLanguages
                      : [p, ...config.expectedLanguages]
                    onChange({
                      ...config,
                      primaryLanguage: p,
                      expectedLanguages: config.constraintMode === 'single' ? [p] : nextExp,
                    })
                  }}
                  className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2"
                >
                  {LANG_OPTIONS.filter(
                    (o) =>
                      config.constraintMode === 'single' ||
                      config.expectedLanguages.includes(o.code)
                  ).map((o) => (
                    <option key={o.code} value={o.code}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}
        </div>

        {/* Inference, Translation & Mic */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Hybrid Inference Mode</label>
            <select
              value={config.mode}
              onChange={(e) =>
                onChange({ ...config, mode: e.target.value as SessionConfigState['mode'] })
              }
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              <option value="fast">Fast (Low Latency)</option>
              <option value="balanced">Balanced (Hybrid Adaptive)</option>
              <option value="precision">Precision (High Accuracy)</option>
              <option value="high_accuracy_recording">High Accuracy Recording (Full Sentence/Clause)</option>
              <option value="fixed">Fixed 2.0s Baseline</option>
            </select>
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">
              Optional Live Translation
            </label>
            <select
              value={config.translationTarget}
              onChange={(e) => onChange({ ...config, translationTarget: e.target.value })}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              <option value="">Disabled (Original Captions Only)</option>
              <option value="en">Translate to English</option>
              <option value="te">Translate to Telugu</option>
              <option value="hi">Translate to Hindi</option>
              <option value="ta">Translate to Tamil</option>
            </select>
          </div>
          <div>
            <label className="block text-[var(--text-secondary)] mb-1">Microphone</label>
            <select
              value={selectedDeviceId}
              onChange={(e) => onSelectDevice(e.target.value)}
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2"
            >
              {devices.length === 0 ? (
                <option value="">Default System Microphone</option>
              ) : (
                devices.map((d) => (
                  <option key={d.deviceId} value={d.deviceId}>
                    {d.label}
                  </option>
                ))
              )}
            </select>
          </div>
        </div>

        {/* Toggles & Consent */}
        <div className="flex flex-wrap gap-4 text-xs pt-1">
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.noiseSuppression}
              onChange={(e) => onChange({ ...config, noiseSuppression: e.target.checked })}
              className="accent-violet-600"
            />
            <span>Noise Suppression</span>
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.diarizationEnabled}
              onChange={(e) => onChange({ ...config, diarizationEnabled: e.target.checked })}
              className="accent-violet-600"
            />
            <span>Speaker Diarization</span>
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.createRoom}
              onChange={(e) => onChange({ ...config, createRoom: e.target.checked })}
              className="accent-violet-600"
            />
            <span>Host Live Room</span>
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              disabled={deploymentMode === 'demo'}
              checked={deploymentMode === 'demo' ? false : config.recordingConsent}
              onChange={(e) => onChange({ ...config, recordingConsent: e.target.checked })}
              className="accent-violet-600"
            />
            <span>
              {deploymentMode === 'demo'
                ? 'Audio Recording Disabled (Public Demo Mode)'
                : 'Save Consented Audio (.wav)'}
            </span>
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer font-semibold text-violet-300">
            <input
              type="checkbox"
              checked={config.micConsent}
              onChange={(e) => onChange({ ...config, micConsent: e.target.checked })}
              className="accent-violet-600"
            />
            <span>
              {deploymentMode === 'hosted'
                ? 'I consent to microphone capture'
                : 'I consent to local microphone capture'}
            </span>
          </label>
          {deploymentMode === 'hosted' && (
            <label className="inline-flex items-center gap-2 cursor-pointer font-semibold text-amber-300 sm:col-span-2">
              <input
                type="checkbox"
                checked={Boolean(config.remoteAudioConsent)}
                onChange={(e) => onChange({ ...config, remoteAudioConsent: e.target.checked })}
                className="accent-amber-500"
              />
              <span>Hosted Web Mode: I consent to sending microphone audio to the configured remote server for transcription</span>
            </label>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[var(--border-subtle)]">
          <button
            type="button"
            onClick={onOpenDiagnostics}
            className="inline-flex items-center gap-1.5 rounded-xl border border-cyan-500/40 bg-cyan-500/10 hover:bg-cyan-500/20 px-4 py-2 text-xs font-semibold text-cyan-300"
          >
            <Mic className="h-3.5 w-3.5" /> Run Pre-Session Mic Test
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-[var(--border-subtle)] px-4 py-2 text-xs font-medium"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={onStart}
              className="inline-flex items-center gap-1.5 rounded-xl bg-violet-600 hover:bg-violet-500 px-5 py-2 text-xs font-semibold text-white shadow-lg shadow-violet-600/25"
            >
              <Sparkles className="h-3.5 w-3.5" /> Start Session
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
