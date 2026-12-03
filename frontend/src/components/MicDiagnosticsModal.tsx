import React, { useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, Mic, Play, Square, Volume2, X } from 'lucide-react'
import { getStoredToken } from '@/services/api'

interface Props {
  open: boolean
  selectedDeviceId: string
  languageConfig: {
    language: string
    constraintMode: string
    expectedLanguages: string[]
    primaryLanguage: string
    noiseSuppression: boolean
  }
  onClose: () => void
}

function encodeWav16k(samples: Float32Array, sampleRate: number): Blob {
  // Downsample to 16kHz PCM16 WAV cleanly in-browser
  const ratio = sampleRate / 16000
  const outLen = Math.max(1, Math.round(samples.length / ratio))
  const pcm16 = new Int16Array(outLen)
  for (let i = 0; i < outLen; i++) {
    const idx = Math.min(samples.length - 1, Math.round(i * ratio))
    const s = Math.max(-1, Math.min(1, samples[idx]))
    pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff
  }

  const buf = new ArrayBuffer(44 + pcm16.length * 2)
  const view = new DataView(buf)
  const writeStr = (off: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i))
  }
  writeStr(0, 'RIFF')
  view.setUint32(4, 36 + pcm16.length * 2, true)
  writeStr(8, 'WAVE')
  writeStr(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, 16000, true)
  view.setUint32(28, 32000, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeStr(36, 'data')
  view.setUint32(40, pcm16.length * 2, true)
  let offset = 44
  for (let i = 0; i < pcm16.length; i++) {
    view.setInt16(offset, pcm16[i], true)
    offset += 2
  }
  return new Blob([buf], { type: 'audio/wav' })
}

export const MicDiagnosticsModal: React.FC<Props> = ({
  open,
  selectedDeviceId,
  languageConfig,
  onClose,
}) => {
  const [status, setStatus] = useState<'idle' | 'monitoring' | 'error'>('idle')
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [rmsDbfs, setRmsDbfs] = useState(-60)
  const [signalPct, setSignalPct] = useState(0)
  const [noiseFloorDbfs, setNoiseFloorDbfs] = useState(-55)
  const [snrDb, setSnrDb] = useState(0)
  const [clipping, setClipping] = useState(false)
  const [voiceActive, setVoiceActive] = useState(false)
  const [recordingClip, setRecordingClip] = useState(false)
  const [clipUrl, setClipUrl] = useState<string | null>(null)
  const [clipBlob, setClipBlob] = useState<Blob | null>(null)
  const [verifying, setVerifying] = useState(false)
  const [serverResult, setServerResult] = useState<{
    diagnostics: { snr_db: number; rms_dbfs: number; warnings: string[]; quality_label: string }
    transcription: { text: string; language: string; confidence: number; unexpected_script: boolean }
  } | null>(null)

  const ctxRef = useRef<AudioContext | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const procRef = useRef<ScriptProcessorNode | null>(null)
  const noiseFloorRmsRef = useRef(0.004)
  const recSamplesRef = useRef<Float32Array[]>([])
  const recordingFlagRef = useRef(false)

  const cleanup = () => {
    procRef.current?.disconnect()
    procRef.current = null
    void ctxRef.current?.close()
    ctxRef.current = null
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    setStatus('idle')
  }

  const startMonitor = async () => {
    setErrorMsg(null)
    if (!navigator.mediaDevices?.getUserMedia) {
      setStatus('error')
      setErrorMsg('Browser microphone API unavailable.')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          deviceId: selectedDeviceId ? { exact: selectedDeviceId } : undefined,
          echoCancellation: true,
          noiseSuppression: false,
          autoGainControl: false,
          channelCount: 1,
        },
      })
      streamRef.current = stream
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      const ctx = new AudioCtx()
      ctxRef.current = ctx
      const src = ctx.createMediaStreamSource(stream)
      const proc = ctx.createScriptProcessor(2048, 1, 1)
      procRef.current = proc

      proc.onaudioprocess = (ev) => {
        const data = ev.inputBuffer.getChannelData(0)
        let sumSq = 0
        let peak = 0
        for (let i = 0; i < data.length; i++) {
          const v = data[i]
          sumSq += v * v
          const av = Math.abs(v)
          if (av > peak) peak = av
        }
        const rms = Math.sqrt(sumSq / data.length)
        const db = Math.max(-75, Math.min(0, 20 * Math.log10(Math.max(rms, 1e-6))))
        const active = rms > Math.max(0.014, noiseFloorRmsRef.current * 2.2)

        if (!active && rms > 1e-5) {
          noiseFloorRmsRef.current = 0.9 * noiseFloorRmsRef.current + 0.1 * rms
        }
        const nfDb = Math.max(-75, Math.min(0, 20 * Math.log10(Math.max(noiseFloorRmsRef.current, 1e-6))))
        const snr = Math.max(-5, Math.min(45, db - nfDb))

        setRmsDbfs(Math.round(db * 10) / 10)
        setSignalPct(Math.max(0, Math.min(100, Math.round(((db + 65) / 60) * 100))))
        setNoiseFloorDbfs(Math.round(nfDb * 10) / 10)
        setSnrDb(Math.round(snr * 10) / 10)
        setClipping(peak >= 0.98)
        setVoiceActive(active)

        if (recordingFlagRef.current) {
          recSamplesRef.current.push(new Float32Array(data))
        }
      }

      src.connect(proc)
      proc.connect(ctx.destination)
      setStatus('monitoring')
    } catch (err) {
      setStatus('error')
      setErrorMsg(err instanceof Error ? err.message : 'Microphone access denied')
    }
  }

  useEffect(() => {
    if (open) {
      void startMonitor()
    } else {
      cleanup()
    }
    return cleanup
  }, [open])

  if (!open) return null

  const liveWarnings: string[] = []
  if (status === 'monitoring') {
    if (clipping) liveWarnings.push('Microphone input is clipping. Lower gain or step back.')
    if (!voiceActive && rmsDbfs < -48) liveWarnings.push('No speech detected.')
    else if (voiceActive && rmsDbfs < -38)
      liveWarnings.push('Your microphone input is too quiet. Move closer to the microphone.')
    if (noiseFloorDbfs > -32) liveWarnings.push('Excessive background noise detected.')
  }

  const startTestClip = () => {
    recSamplesRef.current = []
    recordingFlagRef.current = true
    setRecordingClip(true)
    setServerResult(null)
    window.setTimeout(() => {
      recordingFlagRef.current = false
      setRecordingClip(false)
      const chunks = recSamplesRef.current
      const total = chunks.reduce((acc, c) => acc + c.length, 0)
      const merged = new Float32Array(total)
      let off = 0
      for (const c of chunks) {
        merged.set(c, off)
        off += c.length
      }
      const sr = ctxRef.current?.sampleRate || 48000
      const blob = encodeWav16k(merged, sr)
      setClipBlob(blob)
      setClipUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev)
        return URL.createObjectURL(blob)
      })
    }, 4000)
  }

  const verifyClip = async () => {
    if (!clipBlob) return
    setVerifying(true)
    try {
      const form = new FormData()
      form.append('file', clipBlob, 'mic_test.wav')
      form.append('language', languageConfig.language)
      form.append('constraint_mode', languageConfig.constraintMode)
      form.append('expected_languages', JSON.stringify(languageConfig.expectedLanguages))
      form.append('primary_language', languageConfig.primaryLanguage)
      form.append('noise_suppression', String(languageConfig.noiseSuppression))

      const res = await fetch('/api/audio/test-transcribe', {
        method: 'POST',
        headers: { Authorization: `Bearer ${getStoredToken()}` },
        body: form,
      })
      if (!res.ok) throw new Error(`Verification failed (${res.status})`)
      setServerResult(await res.json())
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Test transcription failed')
    } finally {
      setVerifying(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="mic-diag-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
    >
      <div className="max-w-xl w-full rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-2xl space-y-4">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
          <div className="flex items-center gap-2">
            <Mic className="h-5 w-5 text-cyan-400" />
            <h2 id="mic-diag-title" className="text-lg font-bold">
              Microphone & Audio Quality Diagnostics
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close diagnostics"
            className="p-1.5 rounded-lg text-[var(--text-secondary)] hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {errorMsg && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
            {errorMsg}
          </div>
        )}

        {/* Genuine Live Measurements */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3">
            <p className="text-[var(--text-secondary)]">Input Level</p>
            <p className="text-lg font-bold font-mono mt-0.5">{rmsDbfs} dBFS</p>
          </div>
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3">
            <p className="text-[var(--text-secondary)]">Noise Floor</p>
            <p className="text-lg font-bold font-mono mt-0.5">{noiseFloorDbfs} dBFS</p>
          </div>
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3">
            <p className="text-[var(--text-secondary)]">Est. SNR</p>
            <p className="text-lg font-bold font-mono mt-0.5">{snrDb} dB</p>
          </div>
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3">
            <p className="text-[var(--text-secondary)]">Voice Activity</p>
            <p className={`text-sm font-semibold mt-1 ${voiceActive ? 'text-emerald-400' : 'text-slate-400'}`}>
              {voiceActive ? 'Speech Active' : 'Silent / Idle'}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3">
            <p className="text-[var(--text-secondary)]">Clipping</p>
            <p className={`text-sm font-semibold mt-1 ${clipping ? 'text-rose-400' : 'text-emerald-400'}`}>
              {clipping ? 'CLIPPING' : 'Clean'}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3">
            <p className="text-[var(--text-secondary)]">Mic Connection</p>
            <p className="text-sm font-semibold mt-1 text-cyan-400 uppercase">{status}</p>
          </div>
        </div>

        {/* Signal Strength Meter */}
        <div className="space-y-1">
          <div className="flex justify-between text-[11px] text-[var(--text-secondary)]">
            <span className="inline-flex items-center gap-1">
              <Volume2 className="h-3.5 w-3.5" /> Signal Strength
            </span>
            <span className="font-mono">{signalPct}%</span>
          </div>
          <div className="h-2.5 rounded-full bg-[var(--bg-app)] overflow-hidden">
            <div
              className={`h-full transition-all duration-75 ${
                clipping ? 'bg-rose-500' : voiceActive ? 'bg-emerald-500' : 'bg-violet-500'
              }`}
              style={{ width: `${signalPct}%` }}
            />
          </div>
        </div>

        {/* Actionable Warnings */}
        {liveWarnings.length > 0 && (
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 space-y-1 text-xs text-amber-300">
            {liveWarnings.map((w) => (
              <p key={w} className="flex items-center gap-2">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" /> {w}
              </p>
            ))}
          </div>
        )}

        {/* 4s Test Clip Record, Local Playback & ASR Verification */}
        <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold">Local Test Clip & Transcription Check (4s)</span>
            <button
              type="button"
              disabled={status !== 'monitoring' || recordingClip}
              onClick={startTestClip}
              className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:opacity-50 px-3 py-1.5 font-semibold text-white"
            >
              {recordingClip ? <Square className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}
              {recordingClip ? 'Recording 4s...' : 'Record 4s Test Clip'}
            </button>
          </div>

          {clipUrl && (
            <div className="space-y-2 pt-1">
              <audio controls src={clipUrl} className="w-full h-8" />
              <button
                type="button"
                disabled={verifying}
                onClick={() => void verifyClip()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 px-3 py-1.5 font-semibold text-white"
              >
                <Play className="h-3.5 w-3.5" />
                {verifying ? 'Transcribing Clip...' : 'Verify Server Transcription'}
              </button>
            </div>
          )}

          {serverResult && (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 space-y-1">
              <div className="flex items-center justify-between text-[11px] font-mono">
                <span className="text-emerald-400 inline-flex items-center gap-1">
                  <CheckCircle2 className="h-3.5 w-3.5" /> Lang: {serverResult.transcription.language} ·{' '}
                  {Math.round(serverResult.transcription.confidence * 100)}% conf
                </span>
                <span>Server SNR: {serverResult.diagnostics.snr_db} dB ({serverResult.diagnostics.quality_label})</span>
              </div>
              <p className="text-sm font-medium">
                {serverResult.transcription.text || '(No speech detected / filtered as silence)'}
              </p>
              {serverResult.transcription.unexpected_script && (
                <p className="text-rose-400 text-[11px]">
                  Unexpected script flagged on test clip — verify primary language constraint.
                </p>
              )}
            </div>
          )}
        </div>

        <div className="flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl bg-violet-600 px-4 py-2 text-xs font-semibold text-white"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  )
}
