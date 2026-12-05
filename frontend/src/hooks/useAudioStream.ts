import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ContinuousResampler,
  TARGET_SAMPLE_RATE,
  float32ToPcm16LE,
  mixChannelsToMono,
} from '@/utils/audioResampler'

export interface MicrophoneDevice {
  deviceId: string
  label: string
}

export interface CaptureDiagnostics {
  inputSampleRate: number
  targetSampleRate: number
  trackSampleRate: number | null
  captureMode: 'audio_worklet' | 'script_processor' | 'idle'
  droppedFrames: number
  samplesCaptured: number
  samplesSent16k: number
}

const STREAM_PACKET_SAMPLES = 4000 // 250ms chunks @ 16 kHz mono PCM16 LE

export function useAudioStream(onPcmChunk: (pcm16: ArrayBuffer) => void) {
  const [devices, setDevices] = useState<MicrophoneDevice[]>([])
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>('')
  const [permissionState, setPermissionState] = useState<'prompt' | 'granted' | 'denied'>('prompt')
  const [waveform, setWaveform] = useState<number[]>(new Array(32).fill(4))
  const [isCapturing, setIsCapturing] = useState(false)
  const [isPaused, setIsPaused] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [captureDiag, setCaptureDiag] = useState<CaptureDiagnostics>({
    inputSampleRate: 48000,
    targetSampleRate: TARGET_SAMPLE_RATE,
    trackSampleRate: null,
    captureMode: 'idle',
    droppedFrames: 0,
    samplesCaptured: 0,
    samplesSent16k: 0,
  })

  const streamRef = useRef<MediaStream | null>(null)
  const ctxRef = useRef<AudioContext | null>(null)
  const workletRef = useRef<AudioWorkletNode | null>(null)
  const procRef = useRef<ScriptProcessorNode | null>(null)
  const sinkGainRef = useRef<GainNode | null>(null)
  const resamplerRef = useRef<ContinuousResampler | null>(null)
  const pendingRef = useRef<Float32Array>(new Float32Array(STREAM_PACKET_SAMPLES * 2))
  const pendingLenRef = useRef(0)
  const pausedRef = useRef(false)
  const waveRingRef = useRef<number[]>(new Array(32).fill(4))
  const lastWavePaintRef = useRef(0)
  const callbackRef = useRef(onPcmChunk)
  callbackRef.current = onPcmChunk

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return
    try {
      const list = await navigator.mediaDevices.enumerateDevices()
      const inputs = list
        .filter((d) => d.kind === 'audioinput')
        .map((d, idx) => ({
          deviceId: d.deviceId,
          label: d.label || `Microphone ${idx + 1}`,
        }))
      setDevices(inputs)
      setSelectedDeviceId((prev) => {
        if (prev && inputs.some((d) => d.deviceId === prev)) return prev
        return inputs[0]?.deviceId || ''
      })
    } catch {
      // ignore before permission
    }
  }, [])

  useEffect(() => {
    void refreshDevices()
    if (!navigator.mediaDevices?.addEventListener) return
    const onDeviceChange = () => {
      void refreshDevices()
    }
    navigator.mediaDevices.addEventListener('devicechange', onDeviceChange)
    return () => {
      navigator.mediaDevices.removeEventListener('devicechange', onDeviceChange)
    }
  }, [refreshDevices])

  const emitSamples = useCallback((resampled: Float32Array, rawCount: number) => {
    if (resampled.length === 0) return

    let buf = pendingRef.current
    const needed = pendingLenRef.current + resampled.length
    if (needed > buf.length) {
      const expanded = new Float32Array(Math.max(needed, buf.length * 2))
      expanded.set(buf.subarray(0, pendingLenRef.current))
      buf = expanded
      pendingRef.current = buf
    }
    buf.set(resampled, pendingLenRef.current)
    pendingLenRef.current += resampled.length

    let offset = 0
    let sentThisCall = 0
    while (pendingLenRef.current - offset >= STREAM_PACKET_SAMPLES) {
      const packet = buf.subarray(offset, offset + STREAM_PACKET_SAMPLES)
      callbackRef.current(float32ToPcm16LE(packet))
      offset += STREAM_PACKET_SAMPLES
      sentThisCall += STREAM_PACKET_SAMPLES
    }
    if (offset > 0) {
      const rem = pendingLenRef.current - offset
      buf.copyWithin(0, offset, pendingLenRef.current)
      pendingLenRef.current = rem
    }

    setCaptureDiag((prev) => ({
      ...prev,
      samplesCaptured: prev.samplesCaptured + rawCount,
      samplesSent16k: prev.samplesSent16k + sentThisCall,
    }))
  }, [])

  const flushPending = useCallback(() => {
    const tail = resamplerRef.current ? resamplerRef.current.flush() : new Float32Array(0)
    if (tail.length > 0) {
      emitSamples(tail, 0)
    }
    if (pendingLenRef.current > 0) {
      const rem = pendingRef.current.subarray(0, pendingLenRef.current)
      callbackRef.current(float32ToPcm16LE(rem))
      const flushedCount = pendingLenRef.current
      pendingLenRef.current = 0
      setCaptureDiag((prev) => ({ ...prev, samplesSent16k: prev.samplesSent16k + flushedCount }))
    }
  }, [emitSamples])

  const stopCapture = useCallback(() => {
    flushPending()
    if (workletRef.current) {
      try {
        workletRef.current.port.onmessage = null
        workletRef.current.disconnect()
      } catch {
        // ignore disconnect errors
      }
      workletRef.current = null
    }
    if (procRef.current) {
      procRef.current.disconnect()
      procRef.current.onaudioprocess = null
      procRef.current = null
    }
    if (sinkGainRef.current) {
      sinkGainRef.current.disconnect()
      sinkGainRef.current = null
    }
    if (ctxRef.current) {
      void ctxRef.current.close().catch(() => {})
      ctxRef.current = null
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => {
        t.onended = null
        t.stop()
      })
      streamRef.current = null
    }
    resamplerRef.current = null
    pendingLenRef.current = 0
    setIsCapturing(false)
    setIsPaused(false)
    pausedRef.current = false
    setWaveform(new Array(32).fill(4))
  }, [flushPending])

  const updateMeter = useCallback((peak: number) => {
    const now = performance.now()
    const level = pausedRef.current ? 4 : Math.max(4, Math.min(100, Math.round(peak * 220)))
    const ring = waveRingRef.current
    ring.shift()
    ring.push(level)
    if (now - lastWavePaintRef.current >= 80) {
      lastWavePaintRef.current = now
      setWaveform([...ring])
    }
  }, [])

  const startCapture = useCallback(async () => {
    setError(null)
    if (!navigator.mediaDevices?.getUserMedia) {
      setError('Web Audio microphone capture is unavailable in this browser context.')
      return false
    }
    try {
      // Disable double noiseSuppression & echoCancellation when Speakify handles local DSP,
      // while keeping raw audio dynamics intact across browsers.
      const constraints: MediaStreamConstraints = {
        audio: {
          deviceId: selectedDeviceId ? { exact: selectedDeviceId } : undefined,
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
          channelCount: 1,
        },
      }
      let stream: MediaStream
      try {
        stream = await navigator.mediaDevices.getUserMedia(constraints)
      } catch {
        // Retry with flexible device fallback if exact deviceId unplugged
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
        })
      }

      streamRef.current = stream
      setPermissionState('granted')
      void refreshDevices()

      const track = stream.getAudioTracks()[0]
      const trackSettings = track?.getSettings?.()
      const trackRate = typeof trackSettings?.sampleRate === 'number' ? trackSettings.sampleRate : null

      if (track) {
        track.onended = () => {
          setError('Microphone disconnected during capture. Please reconnect or select another device.')
          stopCapture()
        }
      }

      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      const ctx = new AudioCtx()
      if (ctx.state === 'suspended') {
        await ctx.resume()
      }
      ctxRef.current = ctx
      const source = ctx.createMediaStreamSource(stream)

      // Zero-gain sink keeps graph pulling frames across Chrome/Firefox/Safari without audio feedback
      const sinkGain = ctx.createGain()
      sinkGain.gain.value = 0
      sinkGain.connect(ctx.destination)
      sinkGainRef.current = sinkGain

      const resampler = new ContinuousResampler(ctx.sampleRate, TARGET_SAMPLE_RATE)
      resamplerRef.current = resampler
      pendingLenRef.current = 0

      let modeUsed: 'audio_worklet' | 'script_processor' = 'script_processor'
      if (ctx.audioWorklet && typeof AudioWorkletNode !== 'undefined') {
        try {
          await ctx.audioWorklet.addModule('/pcm-worklet.js')
          const workletNode = new AudioWorkletNode(ctx, 'speakify-capture-processor', {
            numberOfInputs: 1,
            numberOfOutputs: 1,
            channelCount: 1,
          })
          workletNode.port.onmessage = (ev) => {
            const payload = ev.data
            if (!payload) return
            if (payload.type === 'level') {
              updateMeter(payload.peak || 0)
              return
            }
            if (payload.type === 'audio' && payload.samples instanceof Float32Array) {
              updateMeter(payload.peak || 0)
              if (pausedRef.current) return
              const out16k = resampler.process(payload.samples)
              emitSamples(out16k, payload.samples.length)
            }
          }
          source.connect(workletNode)
          workletNode.connect(sinkGain)
          workletRef.current = workletNode
          modeUsed = 'audio_worklet'
        } catch {
          modeUsed = 'script_processor'
        }
      }

      if (modeUsed === 'script_processor') {
        const processor = ctx.createScriptProcessor(2048, 1, 1)
        procRef.current = processor
        processor.onaudioprocess = (ev) => {
          const chCount = ev.inputBuffer.numberOfChannels
          const chans: Float32Array[] = []
          for (let c = 0; c < chCount; c++) {
            chans.push(ev.inputBuffer.getChannelData(c))
          }
          const mono = mixChannelsToMono(chans)
          let peak = 0
          for (let i = 0; i < mono.length; i++) {
            const a = Math.abs(mono[i])
            if (a > peak) peak = a
          }
          updateMeter(peak)
          if (pausedRef.current) return
          const out16k = resampler.process(mono)
          emitSamples(out16k, mono.length)
        }
        source.connect(processor)
        processor.connect(sinkGain)
      }

      setCaptureDiag({
        inputSampleRate: ctx.sampleRate,
        targetSampleRate: TARGET_SAMPLE_RATE,
        trackSampleRate: trackRate,
        captureMode: modeUsed,
        droppedFrames: 0,
        samplesCaptured: 0,
        samplesSent16k: 0,
      })
      setIsCapturing(true)
      setIsPaused(false)
      pausedRef.current = false
      return true
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Microphone permission denied'
      setPermissionState('denied')
      setError(`Microphone access failed: ${msg}`)
      stopCapture()
      return false
    }
  }, [emitSamples, refreshDevices, selectedDeviceId, stopCapture, updateMeter])

  const pauseCapture = useCallback(() => {
    flushPending()
    pausedRef.current = true
    workletRef.current?.port.postMessage({ paused: true })
    setIsPaused(true)
  }, [flushPending])

  const resumeCapture = useCallback(() => {
    pausedRef.current = false
    workletRef.current?.port.postMessage({ paused: false })
    setIsPaused(false)
  }, [])

  useEffect(() => stopCapture, [stopCapture])

  return {
    devices,
    selectedDeviceId,
    setSelectedDeviceId,
    permissionState,
    waveform,
    captureDiag,
    isCapturing,
    isPaused,
    error,
    startCapture,
    pauseCapture,
    resumeCapture,
    stopCapture,
  }
}
