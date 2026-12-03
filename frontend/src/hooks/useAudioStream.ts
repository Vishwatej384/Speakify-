import { useCallback, useEffect, useRef, useState } from 'react'

export interface MicrophoneDevice {
  deviceId: string
  label: string
}

function downsampleTo16k(input: Float32Array, inputRate: number): Int16Array {
  if (inputRate === 16000) {
    const out = new Int16Array(input.length)
    for (let i = 0; i < input.length; i++) {
      const s = Math.max(-1, Math.min(1, input[i]))
      out[i] = s < 0 ? s * 0x8000 : s * 0x7fff
    }
    return out
  }
  const ratio = inputRate / 16000
  const newLength = Math.max(1, Math.round(input.length / ratio))
  const result = new Int16Array(newLength)
  let offsetResult = 0
  let offsetBuffer = 0
  while (offsetResult < newLength) {
    const nextOffsetBuffer = Math.min(input.length, Math.round((offsetResult + 1) * ratio))
    let accum = 0
    let count = 0
    for (let i = offsetBuffer; i < nextOffsetBuffer; i++) {
      accum += input[i]
      count++
    }
    const sample = count > 0 ? accum / count : 0
    const clamped = Math.max(-1, Math.min(1, sample))
    result[offsetResult] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff
    offsetResult++
    offsetBuffer = nextOffsetBuffer
  }
  return result
}

export function useAudioStream(onPcmChunk: (pcm16: ArrayBuffer) => void) {
  const [devices, setDevices] = useState<MicrophoneDevice[]>([])
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>('')
  const [permissionState, setPermissionState] = useState<'prompt' | 'granted' | 'denied'>('prompt')
  const [waveform, setWaveform] = useState<number[]>(new Array(32).fill(4))
  const [isCapturing, setIsCapturing] = useState(false)
  const [isPaused, setIsPaused] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const streamRef = useRef<MediaStream | null>(null)
  const ctxRef = useRef<AudioContext | null>(null)
  const procRef = useRef<ScriptProcessorNode | null>(null)
  const pausedRef = useRef(false)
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
      if (!selectedDeviceId && inputs.length > 0) {
        setSelectedDeviceId(inputs[0].deviceId)
      }
    } catch {
      // ignore before permission
    }
  }, [selectedDeviceId])

  useEffect(() => {
    void refreshDevices()
  }, [refreshDevices])

  const stopCapture = useCallback(() => {
    if (procRef.current) {
      procRef.current.disconnect()
      procRef.current.onaudioprocess = null
      procRef.current = null
    }
    if (ctxRef.current) {
      void ctxRef.current.close()
      ctxRef.current = null
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
    setIsCapturing(false)
    setIsPaused(false)
    pausedRef.current = false
    setWaveform(new Array(32).fill(4))
  }, [])

  const startCapture = useCallback(async () => {
    setError(null)
    if (!navigator.mediaDevices?.getUserMedia) {
      setError('Web Audio microphone capture is unavailable in this browser context.')
      return false
    }
    try {
      const constraints: MediaStreamConstraints = {
        audio: {
          deviceId: selectedDeviceId ? { exact: selectedDeviceId } : undefined,
          echoCancellation: true,
          noiseSuppression: false, // Speakify runs configurable server-side noise suppression
          autoGainControl: true,
          channelCount: 1,
        },
      }
      const stream = await navigator.mediaDevices.getUserMedia(constraints)
      streamRef.current = stream
      setPermissionState('granted')
      void refreshDevices()

      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      const ctx = new AudioCtx()
      ctxRef.current = ctx
      const source = ctx.createMediaStreamSource(stream)
      const processor = ctx.createScriptProcessor(4096, 1, 1)
      procRef.current = processor

      // Accumulate ~0.5s (8000 samples at 16kHz) before sending to reduce WS frame overhead
      const pending: number[] = []
      const CHUNK_SAMPLES = 8000

      processor.onaudioprocess = (ev) => {
        const input = ev.inputBuffer.getChannelData(0)
        // Compute 32-bar visual waveform
        const step = Math.max(1, Math.floor(input.length / 32))
        const bars: number[] = []
        for (let i = 0; i < 32; i++) {
          let peak = 0
          for (let j = 0; j < step; j++) {
            const val = Math.abs(input[i * step + j] || 0)
            if (val > peak) peak = val
          }
          bars.push(pausedRef.current ? 4 : Math.max(4, Math.min(100, Math.round(peak * 220))))
        }
        setWaveform(bars)

        if (pausedRef.current) return

        const pcm16 = downsampleTo16k(input, ctx.sampleRate)
        for (let i = 0; i < pcm16.length; i++) {
          pending.push(pcm16[i])
        }
        while (pending.length >= CHUNK_SAMPLES) {
          const slice = new Int16Array(pending.splice(0, CHUNK_SAMPLES))
          callbackRef.current(slice.buffer)
        }
      }

      source.connect(processor)
      processor.connect(ctx.destination)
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
  }, [refreshDevices, selectedDeviceId, stopCapture])

  const pauseCapture = useCallback(() => {
    pausedRef.current = true
    setIsPaused(true)
  }, [])

  const resumeCapture = useCallback(() => {
    pausedRef.current = false
    setIsPaused(false)
  }, [])

  useEffect(() => stopCapture, [stopCapture])

  return {
    devices,
    selectedDeviceId,
    setSelectedDeviceId,
    permissionState,
    waveform,
    isCapturing,
    isPaused,
    error,
    startCapture,
    pauseCapture,
    resumeCapture,
    stopCapture,
  }
}
