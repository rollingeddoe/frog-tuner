// 音频采集 + 读数平滑 + 调音状态
import { detectPitch, freqToMidiFloat, midiToFreq, STANDARD_STRINGS } from './pitch.js';

export class Tuner {
  constructor() {
    this.ctx = null;
    this.input = null;
    this.analyser = null;
    this.mode = null; // 'mic' | 'demo'
  }

  _graph() {
    if (!this.ctx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      this.ctx = new Ctx();
    }
    const ctx = this.ctx;
    if (!this.input) {
      // 高通去掉低频嗡嗡声，低通压掉高次泛音和噪声，让检测更稳
      const hp = ctx.createBiquadFilter();
      hp.type = 'highpass';
      hp.frequency.value = 55;
      hp.Q.value = 0.7;
      const lp = ctx.createBiquadFilter();
      lp.type = 'lowpass';
      lp.frequency.value = 1400;
      lp.Q.value = 0.7;
      const an = ctx.createAnalyser();
      an.fftSize = 4096; // 48kHz 下约 85ms，足够覆盖低音 E 弦的 5 个周期以上
      an.smoothingTimeConstant = 0;
      const mute = ctx.createGain();
      mute.gain.value = 0; // 不把声音放出来，只是让音频图保持运转
      hp.connect(lp);
      lp.connect(an);
      an.connect(mute);
      mute.connect(ctx.destination);
      this.input = hp;
      this.analyser = an;
      this.buf = new Float32Array(an.fftSize);
      this.scratch = new Float32Array(an.fftSize);
    }
    return ctx;
  }

  async startMic() {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    });
    const ctx = this._graph();
    this.stopDemo();
    if (this.source) this.source.disconnect();
    this.source = ctx.createMediaStreamSource(stream);
    this.source.connect(this.input);
    this.stream = stream;
    this.mode = 'mic';
    await this.resume();
  }

  get suspended() {
    return !!this.ctx && this.ctx.state !== 'running';
  }

  async resume() {
    if (this.ctx && this.ctx.state === 'suspended') {
      try {
        await this.ctx.resume();
      } catch (_) {
        /* 需要用户点击后再试 */
      }
    }
  }

  // 演示模式：合成一个“正在调音”的吉他声，走和麦克风完全一样的检测流程
  startDemo() {
    const ctx = this._graph();
    if (this.source) {
      this.source.disconnect();
      this.source = null;
    }
    this.stopDemo();
    this.mode = 'demo';
    const osc = ctx.createOscillator();
    osc.type = 'sawtooth';
    const tone = ctx.createBiquadFilter();
    tone.type = 'lowpass';
    tone.frequency.value = 900;
    const env = ctx.createGain();
    env.gain.value = 0.0001;
    osc.connect(tone);
    tone.connect(env);
    env.connect(this.input);
    osc.start();

    const offsets = [-32, -13, 10, 2, 0];
    let si = 0;
    let pi = 0;
    const step = () => {
      if (this.mode !== 'demo') return;
      if (si >= STANDARD_STRINGS.length) {
        si = 0;
        pi = 0;
        this.demo.timer = setTimeout(step, 2600); // 安静一会儿，展示待机状态
        return;
      }
      const cents = offsets[pi];
      const f = midiToFreq(STANDARD_STRINGS[si].midi) * Math.pow(2, cents / 1200);
      const t = ctx.currentTime + 0.02;
      osc.frequency.setValueAtTime(f, t);
      env.gain.cancelScheduledValues(t);
      env.gain.setValueAtTime(0.0001, t);
      env.gain.linearRampToValueAtTime(0.5, t + 0.012);
      env.gain.exponentialRampToValueAtTime(0.06, t + 1.25);
      env.gain.exponentialRampToValueAtTime(0.0001, t + 1.45);
      pi++;
      if (pi >= offsets.length) {
        pi = 0;
        si++;
      }
      this.demo.timer = setTimeout(step, 1450);
    };
    this.demo = { osc, env, timer: setTimeout(step, 300) };
    this.resume();
  }

  stopDemo() {
    if (!this.demo) return;
    clearTimeout(this.demo.timer);
    try {
      this.demo.osc.stop();
    } catch (_) {}
    this.demo.osc.disconnect();
    this.demo.env.disconnect();
    this.demo = null;
  }

  read() {
    if (!this.analyser || !this.ctx || this.ctx.state !== 'running') return null;
    this.analyser.getFloatTimeDomainData(this.buf);
    return detectPitch(this.buf, this.ctx.sampleRate, { _scratch: this.scratch, minFreq: 65 });
  }
}

function median(arr) {
  const s = [...arr].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

/**
 * 把一帧帧的原始读数变成稳定的显示状态：
 * idle（没声音）/ flat（偏低）/ near（快准了）/ sharp（偏高）/ intune（准了）
 */
export class PitchTracker {
  constructor() {
    this.recent = [];
    this.midi = null;
    this.candidate = null;
    this.candCount = 0;
    this.cents = 0;
    this.freq = 0;
    this.lastHeard = -1e9;
    this.inTuneSince = null;
    this.state = 'idle';
  }

  reset() {
    this.recent = [];
    this.midi = null;
    this.inTuneSince = null;
  }

  update(reading, now, { a4 = 440, lockedMidi = null } = {}) {
    const fresh = !!(reading && reading.clarity > 0.8);
    if (fresh) {
      const f = reading.freq;
      const last = this.recent[this.recent.length - 1];
      // 换了一根弦：清掉旧读数，反应更快
      if (last && Math.abs(1200 * Math.log2(f / last)) > 80) this.recent = [];
      this.recent.push(f);
      if (this.recent.length > 5) this.recent.shift();
      const fm = median(this.recent);
      this.freq = fm;

      let target;
      if (lockedMidi != null) {
        target = lockedMidi;
      } else {
        const mf = freqToMidiFloat(fm, a4);
        const m = Math.round(mf);
        if (this.midi == null || now - this.lastHeard > 1600) {
          this.midi = m;
        } else if (m !== this.midi) {
          if (m === this.candidate) this.candCount++;
          else {
            this.candidate = m;
            this.candCount = 1;
          }
          if (this.candCount >= 3 || Math.abs(mf - this.midi) > 0.8) {
            this.midi = m;
            this.candCount = 0;
          }
        }
        target = this.midi;
      }
      const switched = target !== this.midi || this.state === 'idle';
      this.midi = target;
      const raw = 1200 * Math.log2(fm / midiToFreq(target, a4));
      this.cents = switched ? raw : this.cents + (raw - this.cents) * 0.35;
      this.lastHeard = now;
    }

    const heardAgo = now - this.lastHeard;
    if (heardAgo > 1600) {
      this.state = 'idle';
      this.inTuneSince = null;
      this.recent = [];
    } else {
      const c = Math.abs(this.cents);
      const holding = this.state === 'intune' && c <= 8;
      if (c <= 5 || holding) {
        if (this.inTuneSince == null) this.inTuneSince = now;
        this.state = holding || now - this.inTuneSince >= 300 ? 'intune' : 'near';
      } else {
        this.inTuneSince = null;
        this.state = this.cents < 0 ? 'flat' : 'sharp';
      }
    }

    return {
      state: this.state,
      fresh,
      sounding: heardAgo < 250,
      midi: this.midi,
      cents: this.cents,
      freq: this.freq,
      targetFreq: this.midi != null ? midiToFreq(this.midi, a4) : 0,
    };
  }
}
