import { describe, expect, it } from 'vitest'
import {
  ContinuousResampler,
  TARGET_SAMPLE_RATE,
  encodeWavBuffer,
  float32ToPcm16LE,
  mixChannelsToMono,
} from '@/utils/audioResampler'

describe('V3 Continuous Anti-Aliased Resampler & PCM16LE Encoder', () => {
  it('preserves exact duration and sample counts at 48 kHz and 44.1 kHz across 128-sample blocks', () => {
    for (const inputRate of [48000, 44100, 16000]) {
      const durationSec = 2.0
      const totalIn = Math.round(inputRate * durationSec)
      const sig = new Float32Array(totalIn)
      for (let i = 0; i < totalIn; i++) {
        sig[i] = 0.5 * Math.sin((2 * Math.PI * 440 * i) / inputRate)
      }

      const resampler = new ContinuousResampler(inputRate, TARGET_SAMPLE_RATE)
      const pieces: Float32Array[] = []
      for (let off = 0; off < totalIn; off += 128) {
        pieces.push(resampler.process(sig.subarray(off, Math.min(totalIn, off + 128))))
      }
      const tail = resampler.flush()
      if (tail.length > 0) pieces.push(tail)

      const outLen = pieces.reduce((acc, p) => acc + p.length, 0)
      const expected = Math.round(durationSec * TARGET_SAMPLE_RATE)
      expect(Math.abs(outLen - expected)).toBeLessThanOrEqual(3)
    }
  })

  it('attenuates above-Nyquist frequencies (11.5 kHz @ 48 kHz) via anti-aliasing LPF', () => {
    const sr = 48000
    const len = 48000
    const aliasTone = new Float32Array(len)
    for (let i = 0; i < len; i++) {
      aliasTone[i] = 0.8 * Math.sin((2 * Math.PI * 11500 * i) / sr)
    }
    const resampler = new ContinuousResampler(sr, TARGET_SAMPLE_RATE)
    const out = resampler.process(aliasTone)
    let sq = 0
    // Measure steady-state RMS after initial filter settle
    for (let i = 400; i < out.length; i++) sq += out[i] * out[i]
    const rmsOut = Math.sqrt(sq / (out.length - 400))
    expect(rmsOut).toBeLessThan(0.18)
  })

  it('encodes strict little-endian PCM16 with clipping clamping and clean silence', () => {
    const samples = new Float32Array([0.0, 0.5, -0.5, 1.8, -1.8])
    const buf = float32ToPcm16LE(samples)
    expect(buf.byteLength).toBe(10)
    const view = new DataView(buf)
    expect(view.getInt16(0, true)).toBe(0)
    expect(view.getInt16(2, true)).toBeGreaterThan(16000)
    expect(view.getInt16(4, true)).toBeLessThan(-16000)
    expect(view.getInt16(6, true)).toBe(32767)
    expect(view.getInt16(8, true)).toBe(-32768)
  })

  it('mixes multi-channel audio to mono and builds valid RIFF WAV header', () => {
    const left = new Float32Array([0.4, -0.2, 0.8])
    const right = new Float32Array([0.2, -0.6, 0.0])
    const mono = mixChannelsToMono([left, right])
    expect(mono[0]).toBeCloseTo(0.3, 4)
    expect(mono[1]).toBeCloseTo(-0.4, 4)
    expect(mono[2]).toBeCloseTo(0.4, 4)

    const wav = encodeWavBuffer(mono, 16000)
    const u8 = new Uint8Array(wav)
    expect(String.fromCharCode(u8[0], u8[1], u8[2], u8[3])).toBe('RIFF')
    expect(String.fromCharCode(u8[8], u8[9], u8[10], u8[11])).toBe('WAVE')
    expect(wav.byteLength).toBe(44 + 6)
  })
})
