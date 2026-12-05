class SpeakifyCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this._paused = false
    this.port.onmessage = (event) => {
      if (event.data && typeof event.data.paused === 'boolean') {
        this._paused = event.data.paused
      }
    }
  }

  process(inputs) {
    const inputList = inputs[0]
    if (!inputList || inputList.length === 0) return true
    const ch0 = inputList[0]
    if (!ch0 || ch0.length === 0) return true

    const mono = new Float32Array(ch0.length)
    if (inputList.length === 1) {
      mono.set(ch0)
    } else {
      const inv = 1 / inputList.length
      for (let i = 0; i < ch0.length; i++) {
        let sum = 0
        for (let c = 0; c < inputList.length; c++) {
          sum += inputList[c][i] || 0
        }
        mono[i] = sum * inv
      }
    }

    // Compute peak for lightweight UI meter even when paused
    let peak = 0
    for (let i = 0; i < mono.length; i++) {
      const a = Math.abs(mono[i])
      if (a > peak) peak = a
    }

    if (this._paused) {
      this.port.postMessage({ type: 'level', peak: 0 })
      return true
    }

    this.port.postMessage({ type: 'audio', samples: mono, peak }, [mono.buffer])
    return true
  }
}

registerProcessor('speakify-capture-processor', SpeakifyCaptureProcessor)
