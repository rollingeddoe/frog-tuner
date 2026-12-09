// 音高检测：McLeod Pitch Method (MPM)
// 参考 Philip McLeod & Geoff Wyvill, "A Smarter Way to Find Pitch" (2005)

const NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];

// 标准调弦（6 弦 → 1 弦）
export const STANDARD_STRINGS = [
  { label: 'E', name: 'E2', midi: 40 },
  { label: 'A', name: 'A2', midi: 45 },
  { label: 'D', name: 'D3', midi: 50 },
  { label: 'G', name: 'G3', midi: 55 },
  { label: 'B', name: 'B3', midi: 59 },
  { label: 'e', name: 'E4', midi: 64 },
];

export function midiToFreq(midi, a4 = 440) {
  return a4 * Math.pow(2, (midi - 69) / 12);
}

export function freqToMidiFloat(freq, a4 = 440) {
  return 69 + 12 * Math.log2(freq / a4);
}

export function midiToName(midi) {
  const m = Math.round(midi);
  const name = NOTE_NAMES[((m % 12) + 12) % 12];
  return { letter: name[0], sharp: name.length > 1, octave: Math.floor(m / 12) - 1, full: name + (Math.floor(m / 12) - 1) };
}

/**
 * 检测一段音频的基频。
 * @param {Float32Array} buf  时域采样
 * @param {number} sampleRate
 * @param {object} [opts]
 * @returns {{freq:number, clarity:number, rms:number} | null}
 */
export function detectPitch(buf, sampleRate, opts = {}) {
  const minFreq = opts.minFreq ?? 60;
  const maxFreq = opts.maxFreq ?? 1100;
  const rmsGate = opts.rmsGate ?? 0.006;
  const k = opts.k ?? 0.9;
  const n = buf.length;

  // 去直流 + 音量门限
  let mean = 0;
  for (let i = 0; i < n; i++) mean += buf[i];
  mean /= n;
  const x = opts._scratch && opts._scratch.length === n ? opts._scratch : new Float32Array(n);
  let rms = 0;
  for (let i = 0; i < n; i++) {
    const v = buf[i] - mean;
    x[i] = v;
    rms += v * v;
  }
  rms = Math.sqrt(rms / n);
  if (rms < rmsGate) return null;

  const maxLag = Math.min(Math.ceil(sampleRate / minFreq), (n >> 1) - 2);
  const minLag = Math.max(2, Math.floor(sampleRate / maxFreq));
  const W = n - maxLag - 1; // 固定积分窗口

  // 平方前缀和，用来 O(1) 求每个 lag 的能量项
  const sq = new Float64Array(n + 1);
  for (let i = 0; i < n; i++) sq[i + 1] = sq[i] + x[i] * x[i];
  const e0 = sq[W];

  // 归一化平方差函数 NSDF
  const nsdf = new Float32Array(maxLag + 2);
  for (let tau = 0; tau <= maxLag + 1; tau++) {
    let acf = 0;
    for (let j = 0; j < W; j++) acf += x[j] * x[j + tau];
    const m = e0 + (sq[tau + W] - sq[tau]);
    nsdf[tau] = m > 0 ? (2 * acf) / m : 0;
  }

  // 找"关键极大值"：每段正区间里的最大值
  const peaks = [];
  let tau = 1;
  while (tau < maxLag && nsdf[tau] > 0) tau++; // 跳过 lag 0 附近的正区间
  while (tau < maxLag) {
    while (tau < maxLag && nsdf[tau] <= 0) tau++;
    let best = -1;
    let bestVal = -Infinity;
    while (tau < maxLag && nsdf[tau] > 0) {
      if (nsdf[tau] > bestVal && nsdf[tau] >= nsdf[tau - 1] && nsdf[tau] >= nsdf[tau + 1]) {
        bestVal = nsdf[tau];
        best = tau;
      }
      tau++;
    }
    if (best > 0 && best >= minLag) peaks.push(best);
  }
  if (!peaks.length) return null;

  let highest = 0;
  for (const p of peaks) highest = Math.max(highest, nsdf[p]);
  const threshold = k * highest;
  let chosen = peaks.find((p) => nsdf[p] >= threshold);
  if (chosen === undefined) return null;

  // 抛物线插值，得到亚采样精度
  const a = nsdf[chosen - 1];
  const b = nsdf[chosen];
  const c = nsdf[chosen + 1];
  const denom = a - 2 * b + c;
  let shift = 0;
  let peakVal = b;
  if (denom !== 0) {
    shift = (0.5 * (a - c)) / denom;
    peakVal = b - 0.25 * (a - c) * shift;
  }
  const period = chosen + shift;
  const freq = sampleRate / period;
  if (freq < minFreq || freq > maxFreq) return null;
  return { freq, clarity: Math.min(1, peakVal), rms };
}
