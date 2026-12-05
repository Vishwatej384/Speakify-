/**
 * Continuous anti-aliased 16 kHz mono resampler & little-endian PCM16 encoder.
 *
 * Prevents aliasing distortion and phase discontinuities across isolated
 * Web Audio callbacks (128-sample AudioWorklet quanta or 4096-sample fallbacks)
 * at common OS hardware rates (44.1 kHz, 48 kHz, 32 kHz, 96 kHz, 16 kHz).
 */

export const TARGET_SAMPLE_RATE = 16000

/** Second-order Butterworth low-pass filter keeping continuous biquad state across chunks. */
class ContinuousLowPass {
  private b0 = 1
  private b1 = 0
  private b2 = 0
  private a1 = 0
  private a2 = 0
  private x1 = 0
  private x2 = 0
  private y1 = 0
  private y2 = 0
  private enabled = false

  constructor(sampleRate: number, cutoffHz = 7000) {
    if (sampleRate > TARGET_SAMPLE_RATE && cutoffHz < sampleRate * 0.49) {
      const k = Math.tan((Math.PI * cutoffHz) / sampleRate)
      const k2 = k * k
      const norm = 1 / (1 + Math.SQRT2 * k + k2)
      this.b0 = k2 * norm
      this.b1 = 2 * this.b0
      this.b2 = this.b0
      this.a1 = 2 * (k2 - 1) * norm
      this.a2 = (1 - Math.SQRT2 * k + k2) * norm
      this.enabled = true
    }
  }

  reset(): void {
    this.x1 = 0
    this.x2 = 0
    this.y1 = 0
    this.y2 = 0
  }

  processBlock(input: Float32Array): Float32Array {
    if (!this.enabled || input.length === 0) return input
    const out = new Float32Array(input.length)
    const { b0, b1, b2, a1, a2 } = this
    let x1 = this.x1
    let x2 = this.x2
    let y1 = this.y1
    let y2 = this.y2

    for (let i = 0; i < input.length; i++) {
      const x0 = Number.isFinite(input[i]) ? input[i] : 0
      const y0 = b0 * x0 + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
      out[i] = y0
      x2 = x1
      x1 = x0
      y2 = y1
      y1 = y0
    }
    this.x1 = x1
    this.x2 = x2
    this.y1 = y1
    this.y2 = y2
    return out
  }
}

export class ContinuousResampler {
  readonly inputRate: number
  readonly targetRate: number
  private readonly step: number
  private readonly lpf: ContinuousLowPass
  private phase = 0
  private prevSample = 0
  private hasPrev = false

  constructor(inputRate: number, targetRate = TARGET_SAMPLE_RATE) {
    this.inputRate = Math.max(8000, Math.round(inputRate))
    this.targetRate = targetRate
    this.step = this.inputRate / this.targetRate
    this.lpf = new ContinuousLowPass(this.inputRate, Math.min(7000, this.targetRate * 0.44))
  }

  reset(): void {
    this.lpf.reset()
    this.phase = 0
    this.prevSample = 0
    this.hasPrev = false
  }

  /** Resample a mono Float32 block while maintaining phase continuity with previous blocks. */
  process(input: Float32Array): Float32Array {
    if (input.length === 0) return new Float32Array(0)
    const filtered = this.lpf.processBlock(input)

    if (this.inputRate === this.targetRate) {
      const copy = new Float32Array(filtered.length)
      copy.set(filtered)
      return copy
    }

    const estOut = Math.ceil((filtered.length + 2) / this.step)
    const tmp = new Float32Array(estOut)
    let outCount = 0

    // Virtual buffer starts at index -1 with prevSample when available
    let pos = this.phase
    if (!this.hasPrev) {
      this.prevSample = filtered[0]
      this.hasPrev = true
    }

    while (pos < filtered.length - 1) {
      const idx = Math.floor(pos)
      const frac = pos - idx
      const s0 = idx < 0 ? this.prevSample : filtered[idx]
      const s1 = filtered[idx + 1]
      tmp[outCount++] = s0 + (s1 - s0) * frac
      pos += this.step
    }

    // Carry fractional phase relative to the next block's sample 0 (current last sample becomes -1)
    this.phase = pos - filtered.length
    this.prevSample = filtered[filtered.length - 1]
    return tmp.subarray(0, outCount)
  }

  /** Flush final trailing interpolated sample at end-of-stream so trailing words aren't truncated. */
  flush(): Float32Array {
    if (!this.hasPrev || this.inputRate === this.targetRate) {
      this.reset()
      return new Float32Array(0)
    }
    const out = this.phase <= 0.5 ? new Float32Array([this.prevSample]) : new Float32Array(0)
    this.reset()
    return out
  }
}

/** Downmix multi-channel or stereo buffers into clean mono Float32 samples. */
export function mixChannelsToMono(channels: Float32Array[]): Float32Array {
  if (channels.length === 0) return new Float32Array(0)
  if (channels.length === 1) return channels[0]
  const len = channels[0].length
  const mono = new Float32Array(len)
  const scale = 1 / channels.length
  for (let i = 0; i < len; i++) {
    let sum = 0
    for (let c = 0; c < channels.length; c++) {
      sum += channels[c][i] || 0
    }
    mono[i] = sum * scale
  }
  return mono
}

/** Soft-clip & encode normalized Float32 [-1, 1] audio to strict little-endian PCM16 ArrayBuffer. */
export function float32ToPcm16LE(samples: Float32Array): ArrayBuffer {
  const buf = new ArrayBuffer(samples.length * 2)
  const view = new DataView(buf)
  for (let i = 0; i < samples.length; i++) {
    let s = Number.isFinite(samples[i]) ? samples[i] : 0
    if (s > 1) s = 1
    else if (s < -1) s = -1
    const intVal = s < 0 ? Math.round(s * 0x8000) : Math.round(s * 0x7fff)
    view.setInt16(i * 2, Math.max(-32768, Math.min(32767, intVal)), true)
  }
  return buf
}

/** Encode mono Float32 samples into a standard RIFF WAV ArrayBuffer (little-endian PCM16). */
export function encodeWavBuffer(samples: Float32Array, sampleRate: number): ArrayBuffer {
  const dataBytes = samples.length * 2
  const buf = new ArrayBuffer(44 + dataBytes)
  const view = new DataView(buf)
  const writeStr = (off: number, str: string) => {
    for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i))
  }
  writeStr(0, 'RIFF')
  view.setUint32(4, 36 + dataBytes, true)
  writeStr(8, 'WAVE')
  writeStr(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true) // PCM
  view.setUint16(22, 1, true) // mono
  view.setUint32(24, Math.round(sampleRate), true)
  view.setUint32(28, Math.round(sampleRate) * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeStr(36, 'data')
  view.setUint32(40, dataBytes, true)
  const pcmBytes = new Uint8Array(float32ToPcm16LE(samples))
  new Uint8Array(buf, 44).set(pcmBytes)
  return buf
}
