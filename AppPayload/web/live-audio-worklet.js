'use strict';
class LiveAudioMeter extends AudioWorkletProcessor {
  constructor() {
    super();
    this.samples = 0;
    this.sumSquares = 0;
    this.peak = 0;
    this.crossings = 0;
    this.last = 0;
    this.previousSet = false;
    this.targetSamples = Math.max(2048, Math.floor(sampleRate * 0.1));
  }
  process(inputs) {
    const channels = inputs[0];
    if (!channels || !channels.length || !channels[0].length) return true;
    const length = channels[0].length;
    for (let i = 0; i < length; i++) {
      let value = 0;
      for (let c = 0; c < channels.length; c++) value += channels[c][i] || 0;
      value /= channels.length;
      this.sumSquares += value * value;
      const abs = Math.abs(value);
      if (abs > this.peak) this.peak = abs;
      if (this.previousSet && ((value >= 0) !== (this.last >= 0))) this.crossings++;
      this.last = value;
      this.previousSet = true;
      this.samples++;
    }
    if (this.samples >= this.targetSamples) {
      this.port.postMessage({
        rms: Math.sqrt(this.sumSquares / this.samples),
        peak: this.peak,
        zcr: this.crossings / Math.max(1, this.samples - 1),
        samples: this.samples
      });
      this.samples = 0;
      this.sumSquares = 0;
      this.peak = 0;
      this.crossings = 0;
    }
    return true;
  }
}
registerProcessor('live-audio-meter', LiveAudioMeter);
