import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  ArrowDownCircle,
  Columns2,
  Contrast,
  Maximize2,
  Mic,
  Minimize2,
  Pause,
  Play,
  Radio,
  Rows2,
  ShieldAlert,
  Square,
  Users,
  Volume2,
  Wifi,
  WifiOff,
} from 'lucide-react'
import { CaptionItem } from '@/components/CaptionItem'
import { useToast } from '@/components/Toast'
import { useAudioStream } from '@/hooks/useAudioStream'
import { apiRequest, getStoredToken, getWsBaseUrl } from '@/services/api'
import { useAuth } from '@/stores/AuthContext'
import type { AudioMetrics, EngineTelemetry, SpeechSession, TranscriptSegment } from '@/types'

function fmtDuration(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export const LiveCaptionsPage: React.FC = () => {
  const { user, theme, setTheme } = useAuth()
  const { notify } = useToast()

  // Session configuration
  const [title, setTitle] = useState('Live Lecture / Meeting')
  const [mode, setMode] = useState<'adaptive' | 'fast' | 'accuracy' | 'fixed'>(
    user?.default_mode || 'adaptive'
  )
  const [language, setLanguage] = useState(user?.preferred_language || 'auto')
  const [translationTarget, setTranslationTarget] = useState<string>('')
  const [translationLayout, setTranslationLayout] = useState<'stacked' | 'side-by-side'>('stacked')
  const [noiseSuppression, setNoiseSuppression] = useState(true)
  const [diarizationEnabled, setDiarizationEnabled] = useState(true)
  const [micConsent, setMicConsent] = useState(false)
  const [recordingConsent, setRecordingConsent] = useState(false)
  const [createRoom, setCreateRoom] = useState(false)

  // Live state
  const [session, setSession] = useState<SpeechSession | null>(null)
  const [wsStatus, setWsStatus] = useState<'disconnected' | 'connecting' | 'connected' | 'paused'>('disconnected')
  const [segments, setSegments] = useState<TranscriptSegment[]>([])
  const [partialCaption, setPartialCaption] = useState<string>('')
  const [audioMetrics, setAudioMetrics] = useState<AudioMetrics | null>(null)
  const [telemetry, setTelemetry] = useState<EngineTelemetry | null>(null)
  const [durationSec, setDurationSec] = useState(0)
  const [speakerColors, setSpeakerColors] = useState<Record<string, string>>({})

  // Accessibility & UI state
  const [autoScroll, setAutoScroll] = useState(true)
  const [fullscreen, setFullscreen] = useState(false)
  const [fontSizePx, setFontSizePx] = useState(16)
  const [renameKey, setRenameKey] = useState('Speaker 1')
  const [renameVal, setRenameVal] = useState('')

  const wsRef = useRef<WebSocket | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)

  const sendPcmChunk = useCallback((pcm16: ArrayBuffer) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(pcm16)
    }
  }, [])

  const {
    devices,
    selectedDeviceId,
    setSelectedDeviceId,
    waveform,
    isCapturing,
    isPaused,
    error: micError,
    startCapture,
    pauseCapture,
    resumeCapture,
    stopCapture,
  } = useAudioStream(sendPcmChunk)

  // Duration timer
  useEffect(() => {
    if (!isCapturing || isPaused) return
    const timer = window.setInterval(() => {
      setDurationSec((d) => d + 1)
    }, 1000)
    return () => window.clearInterval(timer)
  }, [isCapturing, isPaused])

  // Auto-scroll effect
  useEffect(() => {
    if (autoScroll && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [segments, partialCaption, autoScroll])

  // Keyboard shortcuts in accessibility / live mode
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return
      if (e.key === 'f' || e.key === 'F') {
        setFullscreen((v) => !v)
      } else if (e.key === 'Escape' && fullscreen) {
        setFullscreen(false)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [fullscreen])

  const sendConfigUpdate = (patch: Record<string, unknown>) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'config', ...patch }))
    }
  }

  const handleStart = async () => {
    if (!micConsent) {
      notify('Please confirm explicit microphone consent before starting captioning.', 'error')
      return
    }
    try {
      setWsStatus('connecting')
      const created = await apiRequest<{ session: SpeechSession }>('/api/sessions', {
        method: 'POST',
        body: JSON.stringify({
          title,
          inference_mode: mode,
          language_mode: language,
          translation_target: translationTarget || null,
          noise_suppression: noiseSuppression,
          diarization_enabled: diarizationEnabled,
          recording_consent: recordingConsent,
          create_room: createRoom,
        }),
      })

      setSession(created.session)
      setSegments([])
      setPartialCaption('')
      setDurationSec(0)

      const token = getStoredToken()
      const wsUrl = `${getWsBaseUrl()}/ws/transcribe/${created.session.id}?token=${encodeURIComponent(token || '')}`
      const ws = new WebSocket(wsUrl)
      ws.binaryType = 'arraybuffer'
      wsRef.current = ws

      ws.onopen = async () => {
        const ok = await startCapture()
        if (ok) {
          setWsStatus('connected')
          notify('Live captioning started', 'success')
        } else {
          ws.close()
          setWsStatus('disconnected')
        }
      }

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data as string)
          if (msg.type === 'caption') {
            if (!msg.is_final) {
              setPartialCaption(msg.text)
            } else {
              setPartialCaption('')
              if (msg.speaker_color && msg.speaker_label) {
                setSpeakerColors((prev) => ({
                  ...prev,
                  [msg.speaker_label]: msg.speaker_color,
                }))
              }
              setSegments((prev) => [
                ...prev,
                {
                  id: msg.id,
                  session_id: created.session.id,
                  seq_index: msg.seq_index ?? prev.length,
                  start_time: msg.start_time,
                  end_time: msg.end_time,
                  text: msg.text,
                  original_text: msg.text,
                  translated_text: null,
                  translation_language: null,
                  translation_uncertain: false,
                  translation_note: null,
                  language: msg.language,
                  language_confidence: msg.language_confidence ?? 0.8,
                  language_uncertain: Boolean(msg.language_uncertain),
                  code_switched: Boolean(msg.code_switched),
                  speaker_label: msg.speaker_label || 'Speaker 1',
                  speaker_uncertain: Boolean(msg.speaker_uncertain),
                  speaker_color: msg.speaker_color,
                  overlapping_speech: Boolean(msg.overlapping_speech),
                  confidence: msg.confidence ?? 0.8,
                  is_final: true,
                  is_edited: false,
                  entities: msg.entities || [],
                  words: msg.words || [],
                  inference_mode: msg.inference_mode || mode,
                  inference_ms: msg.inference_ms || 0,
                  snr_db: msg.snr_db || 0,
                },
              ])
            }
          } else if (msg.type === 'translation_update') {
            setSegments((prev) =>
              prev.map((seg) =>
                seg.id === msg.segment_id
                  ? {
                      ...seg,
                      translated_text: msg.translated_text,
                      translation_language: msg.translation_language,
                      translation_uncertain: Boolean(msg.translation_uncertain),
                      translation_note: msg.translation_note || null,
                    }
                  : seg
              )
            )
          } else if (msg.type === 'telemetry') {
            setAudioMetrics(msg.audio)
            setTelemetry(msg.engine)
          } else if (msg.type === 'error') {
            notify(msg.message || 'Inference error', 'error')
          }
        } catch {
          // ignore malformed frames
        }
      }

      ws.onclose = () => {
        stopCapture()
        setWsStatus('disconnected')
      }

      ws.onerror = () => {
        notify('WebSocket connection lost. Captions saved up to disconnect.', 'error')
      }
    } catch (err) {
      setWsStatus('disconnected')
      notify(err instanceof Error ? err.message : 'Failed to start session', 'error')
    }
  }

  const handlePauseResume = () => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return
    if (isPaused) {
      resumeCapture()
      wsRef.current.send(JSON.stringify({ type: 'resume' }))
      setWsStatus('connected')
    } else {
      pauseCapture()
      wsRef.current.send(JSON.stringify({ type: 'pause' }))
      setWsStatus('paused')
    }
  }

  const handleStop = () => {
    stopCapture()
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'stop' }))
      wsRef.current.close()
    }
    setWsStatus('disconnected')
    notify('Session stopped and saved locally', 'info')
  }

  const handleEditSegment = async (segmentId: string, newText: string, speakerLabel?: string) => {
    if (!session) return
    const res = await apiRequest<{ segment: TranscriptSegment }>(
      `/api/sessions/${session.id}/segments/${segmentId}`,
      {
        method: 'PATCH',
        body: JSON.stringify({ text: newText, speaker_label: speakerLabel }),
      }
    )
    setSegments((prev) => prev.map((s) => (s.id === segmentId ? res.segment : s)))
    notify('Caption confirmed & saved', 'success')
  }

  const handleRenameSpeaker = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!session || !renameVal.trim()) return
    await apiRequest(`/api/sessions/${session.id}/speakers`, {
      method: 'POST',
      body: JSON.stringify({ speaker_key: renameKey, display_name: renameVal.trim() }),
    })
    setSegments((prev) =>
      prev.map((s) => (s.speaker_label === renameKey ? { ...s, speaker_label: renameVal.trim() } : s))
    )
    notify(`Renamed ${renameKey} to ${renameVal.trim()}`, 'success')
    setRenameVal('')
  }

  return (
    <div
      className={
        fullscreen
          ? 'fixed inset-0 z-50 bg-[var(--bg-app)] text-[var(--text-primary)] flex flex-col p-4 sm:p-6 overflow-hidden'
          : 'space-y-5'
      }
    >
      {/* Header + Controls */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl sm:text-2xl font-bold tracking-tight">
              {fullscreen ? 'Accessibility Caption Stage' : 'Live Captions Studio'}
            </h1>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${
                wsStatus === 'connected'
                  ? 'bg-emerald-500/15 text-emerald-400'
                  : wsStatus === 'paused'
                    ? 'bg-amber-500/15 text-amber-400'
                    : 'bg-slate-700/40 text-[var(--text-secondary)]'
              }`}
            >
              {wsStatus === 'connected' ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
              {wsStatus.toUpperCase()}
            </span>
            {session?.room_code && (
              <span className="inline-flex items-center gap-1 rounded-full bg-violet-500/15 px-2.5 py-0.5 text-xs font-mono text-violet-300">
                <Radio className="h-3 w-3" /> Room: {session.room_code}
              </span>
            )}
          </div>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Duration: <span className="font-mono">{fmtDuration(durationSec)}</span> · ASR Inference:{' '}
            <span className="font-mono">
              {telemetry ? `${telemetry.last_inference_ms} ms` : '—'}
            </span>{' '}
            · E2E Caption:{' '}
            <span className="font-mono">
              {telemetry?.last_e2e_latency_ms != null ? `${telemetry.last_e2e_latency_ms} ms` : '—'}
            </span>{' '}
            · Audio SNR:{' '}
            <span className="font-mono">
              {audioMetrics ? `${audioMetrics.snr_db} dB (${audioMetrics.quality_label})` : '—'}
            </span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!isCapturing ? (
            <button
              type="button"
              onClick={() => void handleStart()}
              className="inline-flex items-center gap-2 rounded-xl bg-violet-600 hover:bg-violet-500 px-4 py-2 text-sm font-semibold text-white transition shadow-lg shadow-violet-600/20"
            >
              <Mic className="h-4 w-4" /> Start Captioning
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={handlePauseResume}
                className="inline-flex items-center gap-2 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2 text-sm font-semibold text-amber-300"
              >
                {isPaused ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}
                {isPaused ? 'Resume' : 'Pause'}
              </button>
              <button
                type="button"
                onClick={handleStop}
                className="inline-flex items-center gap-2 rounded-xl bg-rose-600 hover:bg-rose-500 px-4 py-2 text-sm font-semibold text-white"
              >
                <Square className="h-4 w-4" /> Stop
              </button>
            </>
          )}

          {/* Accessibility quick controls */}
          <div className="flex items-center gap-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1">
            <button
              type="button"
              onClick={() => setFontSizePx((s) => Math.max(13, s - 2))}
              aria-label="Decrease caption font size"
              className="px-2 py-1 text-xs font-bold hover:text-violet-400"
            >
              A-
            </button>
            <span className="text-xs font-mono px-1">{fontSizePx}px</span>
            <button
              type="button"
              onClick={() => setFontSizePx((s) => Math.min(42, s + 2))}
              aria-label="Increase caption font size"
              className="px-2 py-1 text-xs font-bold hover:text-violet-400"
            >
              A+
            </button>
          </div>

          <button
            type="button"
            onClick={() => setTheme(theme === 'high-contrast' ? 'dark' : 'high-contrast')}
            aria-label="Toggle high contrast accessibility mode"
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium ${
              theme === 'high-contrast'
                ? 'border-violet-400 bg-violet-600 text-white'
                : 'border-[var(--border-subtle)] bg-[var(--bg-surface)]'
            }`}
          >
            <Contrast className="h-4 w-4" /> High Contrast
          </button>

          <button
            type="button"
            onClick={() => setFullscreen((v) => !v)}
            aria-label={fullscreen ? 'Exit accessibility full-screen' : 'Enter accessibility full-screen'}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs font-medium"
          >
            {fullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
            {fullscreen ? 'Exit Fullscreen' : 'Accessibility Stage'}
          </button>
        </div>
      </div>

      {/* Config & Consent Panel (hidden in fullscreen for distraction-free captions) */}
      {!fullscreen && (
        <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
            <div>
              <label htmlFor="session-title" className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">
                Session Title
              </label>
              <input
                id="session-title"
                type="text"
                value={title}
                disabled={isCapturing}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 text-xs"
              />
            </div>

            <div>
              <label htmlFor="mic-select" className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">
                Microphone
              </label>
              <select
                id="mic-select"
                value={selectedDeviceId}
                disabled={isCapturing}
                onChange={(e) => setSelectedDeviceId(e.target.value)}
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 text-xs"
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

            <div>
              <label htmlFor="lang-select" className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">
                Speech Language
              </label>
              <select
                id="lang-select"
                value={language}
                onChange={(e) => {
                  setLanguage(e.target.value)
                  sendConfigUpdate({ language: e.target.value })
                }}
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 text-xs"
              >
                <option value="auto">Auto (Telugu–English & Multilingual)</option>
                <option value="en">English</option>
                <option value="te">Telugu (తెలుగు)</option>
                <option value="hi">Hindi (हिन्दी)</option>
                <option value="ta">Tamil (தமிழ்)</option>
              </select>
            </div>

            <div>
              <label htmlFor="mode-select" className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">
                Inference Strategy
              </label>
              <select
                id="mode-select"
                value={mode}
                onChange={(e) => {
                  const next = e.target.value as typeof mode
                  setMode(next)
                  sendConfigUpdate({ mode: next })
                }}
                className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 text-xs"
              >
                <option value="adaptive">Adaptive Engine (Recommended)</option>
                <option value="fast">Fast Mode (Low Latency)</option>
                <option value="accuracy">Accuracy Mode (Deep Context)</option>
                <option value="fixed">Fixed 2.0s Baseline</option>
              </select>
            </div>

            <div>
              <label htmlFor="tr-select" className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">
                Live Translation
              </label>
              <div className="flex gap-1.5">
                <select
                  id="tr-select"
                  value={translationTarget}
                  onChange={(e) => {
                    setTranslationTarget(e.target.value)
                    sendConfigUpdate({ translation_target: e.target.value || null })
                  }}
                  className="flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-2 text-xs"
                >
                  <option value="">Off (Original Only)</option>
                  <option value="en">English</option>
                  <option value="te">Telugu (తెలుగు)</option>
                  <option value="hi">Hindi (हिन्दी)</option>
                  <option value="ta">Tamil (தமிழ்)</option>
                </select>
                <button
                  type="button"
                  onClick={() =>
                    setTranslationLayout((l) => (l === 'stacked' ? 'side-by-side' : 'stacked'))
                  }
                  title="Toggle stacked vs side-by-side translation layout"
                  className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-2 text-xs"
                >
                  {translationLayout === 'stacked' ? (
                    <Rows2 className="h-3.5 w-3.5" />
                  ) : (
                    <Columns2 className="h-3.5 w-3.5" />
                  )}
                </button>
              </div>
            </div>
          </div>

          {/* Toggles + Waveform + Adaptive Telemetry */}
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pt-2 border-t border-[var(--border-subtle)]">
            <div className="flex flex-wrap items-center gap-4 text-xs">
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={noiseSuppression}
                  onChange={(e) => {
                    setNoiseSuppression(e.target.checked)
                    sendConfigUpdate({ noise_suppression: e.target.checked })
                  }}
                  className="accent-violet-600 rounded"
                />
                <span>Noise Suppression</span>
              </label>

              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={diarizationEnabled}
                  onChange={(e) => {
                    setDiarizationEnabled(e.target.checked)
                    sendConfigUpdate({ diarization_enabled: e.target.checked })
                  }}
                  className="accent-violet-600 rounded"
                />
                <span>Speaker Diarization</span>
              </label>

              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={createRoom}
                  disabled={isCapturing}
                  onChange={(e) => setCreateRoom(e.target.checked)}
                  className="accent-violet-600 rounded"
                />
                <span>Host Live Room</span>
              </label>

              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={recordingConsent}
                  disabled={isCapturing}
                  onChange={(e) => setRecordingConsent(e.target.checked)}
                  className="accent-violet-600 rounded"
                />
                <span>Save Consented Audio (Optional)</span>
              </label>

              <label className="inline-flex items-center gap-2 cursor-pointer font-semibold text-violet-300">
                <input
                  type="checkbox"
                  checked={micConsent}
                  disabled={isCapturing}
                  onChange={(e) => setMicConsent(e.target.checked)}
                  className="accent-violet-600 rounded"
                />
                <span>I consent to local microphone capture</span>
              </label>
            </div>

            {/* Live Waveform */}
            <div className="flex items-center gap-3">
              <Volume2 className="h-4 w-4 text-violet-400 shrink-0" />
              <div
                aria-label="Live microphone waveform"
                className="flex items-center gap-0.5 h-8 w-44 rounded-lg bg-[var(--bg-app)] px-2 border border-[var(--border-subtle)]"
              >
                {waveform.map((val, idx) => (
                  <div
                    key={idx}
                    className="flex-1 rounded-full bg-violet-500 transition-all duration-75"
                    style={{ height: `${Math.max(10, val)}%`, opacity: isCapturing ? 0.95 : 0.35 }}
                  />
                ))}
              </div>
            </div>
          </div>

          {telemetry && (
            <div className="rounded-xl bg-[var(--bg-app)] border border-[var(--border-subtle)] px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-[var(--text-secondary)]">
              <span className="inline-flex items-center gap-1.5 text-violet-300">
                <Activity className="h-3.5 w-3.5" />
                Adaptive Window: {telemetry.target_window_sec}s ({telemetry.strategy_reason})
              </span>
              <span>
                Queue: {telemetry.queue_depth} · CPU: {telemetry.cpu_percent}% · RAM:{' '}
                {telemetry.ram_percent}% · Reprocessed: {telemetry.reprocess_count}
              </span>
            </div>
          )}

          {micError && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300 flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              {micError}
            </div>
          )}
        </div>
      )}

      {/* Live Transcript Stage */}
      <div className={`relative flex flex-col ${fullscreen ? 'flex-1 min-h-0' : 'h-[52vh] min-h-[360px]'}`}>
        <div
          ref={scrollRef}
          onScroll={(e) => {
            const el = e.currentTarget
            const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60
            setAutoScroll(nearBottom)
          }}
          aria-live="polite"
          aria-label="Live captions feed"
          className="flex-1 overflow-y-auto space-y-3 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-4"
        >
          {segments.length === 0 && !partialCaption ? (
            <div className="h-full flex flex-col items-center justify-center text-center text-sm text-[var(--text-secondary)] max-w-md mx-auto">
              <Mic className="h-8 w-8 text-violet-400/70 mb-3" />
              <p className="font-medium text-[var(--text-primary)]">
                Ready for real-time multilingual captioning
              </p>
              <p className="text-xs mt-1 leading-relaxed">
                Check microphone consent above and click Start Captioning. Partial hypotheses appear
                in real time while finalized turns are stabilized, speaker-attributed, and indexed locally.
              </p>
            </div>
          ) : (
            <>
              {segments.map((seg) => (
                <CaptionItem
                  key={seg.id}
                  segment={seg}
                  translationLayout={translationLayout}
                  fontSizePx={fontSizePx}
                  speakerColorMap={speakerColors}
                  onEdit={handleEditSegment}
                />
              ))}
              {partialCaption && (
                <div className="rounded-xl border border-dashed border-violet-500/45 bg-violet-500/5 p-3.5">
                  <span className="text-[10px] font-mono uppercase tracking-wider text-violet-400">
                    Live Partial Hypothesis
                  </span>
                  <p style={{ fontSize: `${fontSizePx}px` }} className="mt-1 italic opacity-90">
                    {partialCaption}
                  </p>
                </div>
              )}
            </>
          )}
        </div>

        {!autoScroll && (
          <button
            type="button"
            onClick={() => {
              setAutoScroll(true)
              if (scrollRef.current) {
                scrollRef.current.scrollTop = scrollRef.current.scrollHeight
              }
            }}
            className="absolute bottom-4 right-6 inline-flex items-center gap-2 rounded-full bg-violet-600 hover:bg-violet-500 px-4 py-2 text-xs font-semibold text-white shadow-xl"
          >
            <ArrowDownCircle className="h-4 w-4" /> Return to Live Captions
          </button>
        )}
      </div>

      {/* Quick Speaker Rename Bar */}
      {session && !fullscreen && (
        <form
          onSubmit={(e) => void handleRenameSpeaker(e)}
          className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5 flex flex-wrap items-center gap-2 text-xs"
        >
          <Users className="h-4 w-4 text-violet-400" />
          <span className="font-medium">Assign Participant Name:</span>
          <select
            value={renameKey}
            onChange={(e) => setRenameKey(e.target.value)}
            className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-1"
          >
            {['Speaker 1', 'Speaker 2', 'Speaker 3', 'Speaker 4'].map((sp) => (
              <option key={sp} value={sp}>
                {sp}
              </option>
            ))}
          </select>
          <input
            type="text"
            value={renameVal}
            onChange={(e) => setRenameVal(e.target.value)}
            placeholder="e.g., Priya"
            className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-app)] px-2.5 py-1"
          />
          <button
            type="submit"
            className="rounded-lg bg-violet-600 px-3 py-1 font-medium text-white"
          >
            Rename
          </button>
        </form>
      )}
    </div>
  )
}
