import React, { useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, Layers, Mic, Play, Square, Volume2, X } from 'lucide-react'
import { getApiBaseUrl, getStoredToken } from '@/services/api'
import {
  ContinuousResampler,
  TARGET_SAMPLE_RATE,
  encodeWavBuffer,
} from '@/utils/audioResampler'

interface Props {
  open: boolean
  selectedDeviceId: string
  languageConfig: {
    language: string
    constraintMode: string
    expectedLanguages: string[]
    primaryLanguage: string
    noiseSuppression: boolean
    preprocessMode?: 'raw' | 'standard' | 'noisy'
  }
  onClose: () => void
}

interface StageReport {
  stage: string
  sample_rate: number
  sample_count: number
  duration_sec: number
  rms_dbfs: number
  peak_dbfs: number
  clipping_ratio: number
  snr_db?: number
  quality_label?: string
  is_speech?: boolean
  wav_base64?: string
  asr_text?: string
  asr_confidence?: number
}

export const MicDiagnosticsModal: React.FC<Props> = ({
  open,
  selectedDeviceId,
  languageConfig,
  onClose,
}) => {
  const [status, setStatus] = useState<'idle' | 'monitoring' | 'error'>('idle')
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [hwRate, setHwRate] = useState(48000)
  const [rmsDbfs, setRmsDbfs] = useState(-60)
  const [signalPct, setSignalPct] = useState(0)
  const [noiseFloorDbfs, setNoiseFloorDbfs] = useState(-55)
  const [snrDb, setSnrDb] = useState(0)
  const [clipping, setClipping] = useState(false)
  const [voiceActive, setVoiceActive] = useState(false)
  const [recordingClip, setRecordingClip] = useState(false)
  const [origClipUrl, setOrigClipUrl] = useState<string | null>(null)
  const [origBlob, setOrigBlob] = useState<Blob | null>(null)
  const [resampledUrl, setResampledUrl] = useState<string | null>(null)
  const [resampledBlob, setResampledBlob] = useState<Blob | null>(null)
  const [diagMode, setDiagMode] = useState<'raw' | 'standard' | 'noisy'>(
    languageConfig.preprocessMode || 'standard'
  )
  const [verifying, setVerifying] = useState(false)
  const [stageResult, setStageResult] = useState<{
    stages: StageReport[]
    asr_comparison: {
      raw_text: string
      raw_confidence: number
      preprocessed_text: string
      preprocessed_confidence: number
      language: string
      unexpected_script: boolean
    }
  } | null>(null)

  const ctxRef = useRef<AudioContext | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const procRef = useRef<ScriptProcessorNode | null>(null)
  const sinkGainRef = useRef<GainNode | null>(null)
  const noiseFloorRmsRef = useRef(0.004)
  const recRawChunksRef = useRef<Float32Array[]>([])
  const rec16kChunksRef = useRef<Float32Array[]>([])
  const resamplerRef = useRef<ContinuousResampler | null>(null)
  const recordingFlagRef = useRef(false)

  const cleanup = () => {
    procRef.current?.disconnect()
    procRef.current = null
    sinkGainRef.current?.disconnect()
    sinkGainRef.current = null
    void ctxRef.current?.close().catch(() => {})
    ctxRef.current = null
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    resamplerRef.current = null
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
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
          channelCount: 1,
        },
      })
      streamRef.current = stream
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      const ctx = new AudioCtx()
      if (ctx.state === 'suspended') {
        await ctx.resume()
      }
      ctxRef.current = ctx
      setHwRate(ctx.sampleRate)
      resamplerRef.current = new ContinuousResampler(ctx.sampleRate, TARGET_SAMPLE_RATE)

      const src = ctx.createMediaStreamSource(stream)
      const sinkGain = ctx.createGain()
      sinkGain.gain.value = 0
      sinkGain.connect(ctx.destination)
      sinkGainRef.current = sinkGain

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
        const active = rms > Math.max(0.012, noiseFloorRmsRef.current * 2.2)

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

        if (recordingFlagRef.current && resamplerRef.current) {
          recRawChunksRef.current.push(new Float32Array(data))
          rec16kChunksRef.current.push(resamplerRef.current.process(data))
        }
      }

      src.connect(proc)
      proc.connect(sinkGain)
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
    if (clipping) liveWarnings.push('Audio is clipping. Lower microphone gain or move back.')
    if (!voiceActive && rmsDbfs < -48) liveWarnings.push('No speech detected. Check mute switch or selected mic.')
    else if (voiceActive && rmsDbfs < -38)
      liveWarnings.push('Microphone input is too quiet. Move closer to the microphone.')
    if (noiseFloorDbfs > -32) liveWarnings.push('Excessive background noise detected.')
  }

  const startTestClip = () => {
    recRawChunksRef.current = []
    rec16kChunksRef.current = []
    resamplerRef.current?.reset()
    recordingFlagRef.current = true
    setRecordingClip(true)
    setStageResult(null)

    window.setTimeout(() => {
      recordingFlagRef.current = false
      setRecordingClip(false)
      if (resamplerRef.current) {
        const tail = resamplerRef.current.flush()
        if (tail.length > 0) rec16kChunksRef.current.push(tail)
      }

      const mergeChunks = (arr: Float32Array[]) => {
        const total = arr.reduce((acc, c) => acc + c.length, 0)
        const out = new Float32Array(total)
        let off = 0
        for (const c of arr) {
          out.set(c, off)
          off += c.length
        }
        return out
      }

      const rawMerged = mergeChunks(recRawChunksRef.current)
      const resMerged = mergeChunks(rec16kChunksRef.current)
      const sr = ctxRef.current?.sampleRate || 48000

      const origW = new Blob([encodeWavBuffer(rawMerged, sr)], { type: 'audio/wav' })
      const resW = new Blob([encodeWavBuffer(resMerged, TARGET_SAMPLE_RATE)], { type: 'audio/wav' })
      setOrigBlob(origW)
      setResampledBlob(resW)
      setOrigClipUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev)
        return URL.createObjectURL(origW)
      })
      setResampledUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev)
        return URL.createObjectURL(resW)
      })
    }, 4000)
  }

  const runStageInspection = async () => {
    if (!resampledBlob) return
    setVerifying(true)
    setErrorMsg(null)
    try {
      const form = new FormData()
      form.append('file', resampledBlob, 'browser_16k.wav')
      if (origBlob) form.append('original_file', origBlob, 'browser_orig.wav')
      form.append('language', languageConfig.language)
      form.append('constraint_mode', languageConfig.constraintMode)
      form.append('expected_languages', JSON.stringify(languageConfig.expectedLanguages))
      form.append('primary_language', languageConfig.primaryLanguage)
      form.append('noise_suppression', String(languageConfig.noiseSuppression))
      form.append('preprocess_mode', diagMode)
      form.append('include_audio_previews', 'true')

      const token = getStoredToken()
      const res = await fetch(`${getApiBaseUrl()}/api/audio/diagnose-stages`, {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: form,
      })
      if (!res.ok) throw new Error(`Stage diagnostics failed (${res.status})`)
      setStageResult(await res.json())
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Diagnostics failed')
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
      <div className="max-w-2xl w-full max-h-[90vh] overflow-y-auto rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-2xl space-y-4">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
          <div className="flex items-center gap-2">
            <Mic className="h-5 w-5 text-cyan-400" />
            <div>
              <h2 id="mic-diag-title" className="text-base font-bold">
                Microphone &amp; 5-Stage Audio Pipeline Diagnostics
              </h2>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Temporary in-memory inspection only — recordings are never uploaded or saved automatically.
              </p>
            </div>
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

        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3">
            <p className="text-[var(--text-secondary)]">Input Level</p>
            <p className="text-lg font-bold font-mono mt-0.5">{rmsDbfs} dBFS</p>
          </div>
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3">
            <p className="text-[var(--text-secondary)]">Noise Floor / SNR</p>
            <p className="text-lg font-bold font-mono mt-0.5">{snrDb} dB</p>
          </div>
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-3">
            <p className="text-[var(--text-secondary)]">Hardware AudioContext</p>
            <p className="text-sm font-bold font-mono mt-1 text-cyan-400">
              {hwRate} Hz → 16000 Hz
            </p>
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
            <p className="text-[var(--text-secondary)]">Preprocessing Mode</p>
            <select
              value={diagMode}
              onChange={(e) => setDiagMode(e.target.value as typeof diagMode)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 text-xs"
            >
              <option value="raw">Raw (Minimal)</option>
              <option value="standard">Standard</option>
              <option value="noisy">Noisy Env</option>
            </select>
          </div>
        </div>

        <div className="space-y-1">
          <div className="flex justify-between text-[11px] text-[var(--text-secondary)]">
            <span className="inline-flex items-center gap-1">
              <Volume2 className="h-3.5 w-3.5" /> Live Signal Strength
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

        {liveWarnings.length > 0 && (
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 space-y-1 text-xs text-amber-300">
            {liveWarnings.map((w) => (
              <p key={w} className="flex items-center gap-2">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" /> {w}
              </p>
            ))}
          </div>
        )}

        <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-app)] p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold flex items-center gap-1.5">
              <Layers className="h-4 w-4 text-violet-400" />
              Consented 4s Multi-Stage Recording &amp; Playback
            </span>
            <button
              type="button"
              disabled={status !== 'monitoring' || recordingClip}
              onClick={startTestClip}
              className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:opacity-50 px-3 py-1.5 font-semibold text-white"
            >
              {recordingClip ? <Square className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}
              {recordingClip ? 'Recording 4s...' : 'Capture 4s Diagnostic Clip'}
            </button>
          </div>

          {origClipUrl && resampledUrl && (
            <div className="space-y-2 pt-1">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div className="rounded border border-[var(--border-subtle)] p-2">
                  <div className="text-[11px] font-medium mb-1">1. Browser Original ({hwRate} Hz)</div>
                  <audio controls src={origClipUrl} className="w-full h-8" />
                </div>
                <div className="rounded border border-[var(--border-subtle)] p-2">
                  <div className="text-[11px] font-medium mb-1">2. Browser Resampled (16 kHz LE)</div>
                  <audio controls src={resampledUrl} className="w-full h-8" />
                </div>
              </div>
              <button
                type="button"
                disabled={verifying}
                onClick={() => void runStageInspection()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 px-3 py-1.5 font-semibold text-white"
              >
                <Play className="h-3.5 w-3.5" />
                {verifying ? 'Analyzing 5 Pipeline Stages...' : 'Inspect Backend Stages & Compare ASR'}
              </button>
            </div>
          )}

          {stageResult && (
            <div className="space-y-3 pt-2 border-t border-[var(--border-subtle)]">
              <div className="space-y-1.5">
                {stageResult.stages.map((st) => (
                  <div
                    key={st.stage}
                    className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 space-y-1"
                  >
                    <div className="flex flex-wrap justify-between font-mono text-[11px]">
                      <span className="font-semibold text-cyan-300">{st.stage}</span>
                      <span>
                        {st.sample_rate}Hz · {st.sample_count} samples ({st.duration_sec}s) · {st.rms_dbfs} dBFS
                        {st.snr_db != null ? ` · SNR ${st.snr_db}dB` : ''}
                      </span>
                    </div>
                    {st.wav_base64 && (
                      <audio controls src={`data:audio/wav;base64,${st.wav_base64}`} className="w-full h-7" />
                    )}
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5">
                  <div className="text-[11px] font-mono text-[var(--text-secondary)]">
                    Raw Audio ASR ({Math.round(stageResult.asr_comparison.raw_confidence * 100)}%)
                  </div>
                  <p className="mt-1 font-medium">{stageResult.asr_comparison.raw_text || '(No speech)'}</p>
                </div>
                <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-2.5">
                  <div className="text-[11px] font-mono text-emerald-400 inline-flex items-center gap-1">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Preprocessed ({diagMode}) ASR ({Math.round(stageResult.asr_comparison.preprocessed_confidence * 100)}%)
                  </div>
                  <p className="mt-1 font-medium">{stageResult.asr_comparison.preprocessed_text || '(No speech)'}</p>
                </div>
              </div>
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
