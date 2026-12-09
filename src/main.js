import { buildScene, ARC_SPAN } from './scene.js';
import { Tuner, PitchTracker } from './tuner.js';
import { STANDARD_STRINGS, midiToName, midiToFreq } from './pitch.js';

const $ = (id) => document.getElementById(id);
const app = $('app');
const statusMain = $('status-main');
const statusSub = $('status-sub');
const startBox = $('start');
const startNote = $('start-note');

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const store = {
  get(k, d) {
    try {
      const v = localStorage.getItem('frog.' + k);
      return v == null ? d : JSON.parse(v);
    } catch (_) {
      return d;
    }
  },
  set(k, v) {
    try {
      localStorage.setItem('frog.' + k, JSON.stringify(v));
    } catch (_) {}
  },
};

const scene = buildScene($('stage'), { labels: STANDARD_STRINGS.map((s) => s.label) });
const tuner = new Tuner();
const tracker = new PitchTracker();

let a4 = store.get('a4', 440);
let locked = null; // 锁定的弦（0-5），null = 自动识别
let fakeFreq = null; // 调试用：window.__frog.feed(110)

// ---------- 桌面小窗（Tauri） ----------
const tauriWin = window.__TAURI__?.window?.getCurrentWindow?.() ?? null;
if (!tauriWin) app.classList.add('no-tauri');
let pinned = true;

document.addEventListener('mousedown', (e) => {
  if (e.button !== 0 || !tauriWin) return;
  if (e.target.closest('[data-ui]')) return;
  tauriWin.startDragging().catch(() => {});
});
document.addEventListener('contextmenu', (e) => e.preventDefault());

// 记住小青蛙待的位置（和打字小猫一样，下次打开还在原地）
async function restorePosition() {
  const saved = store.get('pos', null);
  const T = window.__TAURI__;
  if (!saved || !T?.dpi) return;
  try {
    const monitors = await T.window.availableMonitors();
    const onScreen = monitors.some(
      (m) =>
        saved.x > m.position.x - 120 &&
        saved.x < m.position.x + m.size.width - 120 &&
        saved.y > m.position.y - 60 &&
        saved.y < m.position.y + m.size.height - 160
    );
    if (onScreen) await tauriWin.setPosition(new T.dpi.PhysicalPosition(saved.x, saved.y));
  } catch (_) {}
}
if (tauriWin) {
  restorePosition();
  let saveTimer = 0;
  tauriWin
    .onMoved(({ payload }) => {
      clearTimeout(saveTimer);
      saveTimer = setTimeout(() => store.set('pos', { x: payload.x, y: payload.y }), 400);
    })
    .catch(() => {});
}

scene.closeBtn.addEventListener('click', () => tauriWin?.close());
scene.pinBtn.addEventListener('click', async () => {
  pinned = !pinned;
  app.classList.toggle('unpinned', !pinned);
  try {
    await tauriWin?.setAlwaysOnTop(pinned);
  } catch (_) {}
  flash(pinned ? '已置顶在最上层' : '已取消置顶');
});

// ---------- 交互：选弦 / 调 A4 ----------
scene.chips.addEventListener('click', (e) => {
  const g = e.target.closest('[data-chip]');
  if (!g) return;
  const i = Number(g.dataset.chip);
  locked = locked === i ? null : i;
  tracker.reset();
  flash(locked == null ? '自动识别音名' : `只看 ${STANDARD_STRINGS[locked].name} 这根弦`);
});

scene.badgeHit.addEventListener(
  'wheel',
  (e) => {
    e.preventDefault();
    a4 = clamp(a4 + (e.deltaY < 0 ? 1 : -1), 415, 466);
    store.set('a4', a4);
    flash(`基准音 A4 = ${a4} Hz（双击恢复 440）`);
  },
  { passive: false }
);
scene.badgeHit.addEventListener('dblclick', () => {
  a4 = 440;
  store.set('a4', a4);
  flash('基准音恢复 A4 = 440 Hz');
});

let flashMsg = '';
let flashUntil = 0;
function flash(msg) {
  flashMsg = msg;
  flashUntil = performance.now() + 1800;
  lastText = 0;
}

// ---------- 启动麦克风 ----------
function showStart(note) {
  startNote.textContent = note || '';
  startNote.hidden = !note;
  startBox.hidden = false;
}
function hideStart() {
  startBox.hidden = true;
}

async function startMic() {
  hideStart();
  try {
    await tuner.startMic();
  } catch (err) {
    console.warn('mic error', err);
    showStart('没拿到麦克风权限。可以在「系统设置 › 隐私与安全性 › 麦克风」里打开');
    return;
  }
  if (tuner.suspended) showStart('');
}

$('start-btn').addEventListener('click', async () => {
  if (tuner.mode === 'mic') {
    await tuner.resume();
    if (!tuner.suspended) hideStart();
  } else {
    startMic();
  }
});
$('demo-btn').addEventListener('click', () => {
  tuner.startDemo();
  hideStart();
});

const params = new URLSearchParams(location.search);
if (params.has('demo')) tuner.startDemo();
else if (!params.has('still')) startMic();

// ---------- 主循环 ----------
let lastAnalyse = 0;
let lastText = 0;
let pickDeg = 0;
let tilt = 0;
let pupilX = 0;
let pupilY = 0;
let blinkAt = performance.now() + 2500;
let mood = 'idle';

function setMood(m) {
  if (m === mood) return;
  app.classList.remove('mood-' + mood);
  app.classList.add('mood-' + m);
  mood = m;
}

function frame(now) {
  let reading = null;
  if (now - lastAnalyse >= 40) {
    lastAnalyse = now;
    reading = fakeFreq != null ? { freq: fakeFreq, clarity: 0.99, rms: 0.1 } : tuner.read();
  }
  const s = tracker.update(reading, now, {
    a4,
    lockedMidi: locked != null ? STANDARD_STRINGS[locked].midi : null,
  });
  render(s, now);
  requestAnimationFrame(frame);
}

function render(s, now) {
  const active = s.state !== 'idle';
  const c = clamp(s.cents, -50, 50);
  const wrongString = locked != null && Math.abs(s.cents) > 300;

  setMood(s.state);
  app.classList.toggle('sounding', active && s.sounding);
  app.classList.toggle('far', active && (s.state === 'flat' || s.state === 'sharp') && Math.abs(s.cents) > 18);

  pickDeg += ((active ? (c / 50) * ARC_SPAN : 0) - pickDeg) * 0.22;
  scene.setPick(pickDeg);

  const wantTilt = s.state === 'flat' || s.state === 'sharp' ? (c / 50) * 11 : 0;
  tilt += (wantTilt - tilt) * 0.12;
  scene.setHeadTilt(tilt);

  const wantPX = active ? (c / 50) * 3.6 : Math.sin(now / 1900) * 1.6;
  const wantPY = active ? -1.6 : 0;
  pupilX += (wantPX - pupilX) * 0.2;
  pupilY += (wantPY - pupilY) * 0.2;
  scene.setPupils(pupilX, pupilY);

  if (active && s.midi != null) scene.setBadge(midiToName(s.midi));
  else if (locked != null) scene.setBadge(midiToName(STANDARD_STRINGS[locked].midi));
  else scene.setBadge(null);

  let hot = null;
  if (active && !wrongString) {
    const idx = STANDARD_STRINGS.findIndex((x) => x.midi === s.midi);
    hot = idx >= 0 ? idx : null;
  }
  scene.setChips(locked, hot);

  if (now > blinkAt) {
    app.classList.add('blink');
    setTimeout(() => app.classList.remove('blink'), 150);
    blinkAt = now + 2200 + Math.random() * 3600;
  }

  if (now - lastText > 100) {
    lastText = now;
    const abs = Math.round(Math.abs(s.cents));
    let main;
    let sub = active ? `${s.freq.toFixed(1)} Hz → 目标 ${s.targetFreq.toFixed(1)} Hz` : '';
    if (!active) {
      if (locked != null) {
        const st = STANDARD_STRINGS[locked];
        main = `拨一下 ${st.label} 弦试试`;
        sub = `目标 ${st.name} · ${midiToFreq(st.midi, a4).toFixed(1)} Hz`;
      } else {
        main = '拨一下弦，小蛙在听～';
        sub = `A4 = ${a4} Hz · 点字母可以锁定一根弦`;
      }
    } else if (wrongString) {
      main = '这好像不是这根弦哦';
    } else if (s.state === 'intune') {
      main = '准啦！呱～';
    } else if (s.state === 'near') {
      main = '快准了…';
    } else if (s.state === 'flat') {
      main = `偏低 ${abs} 音分 · 拧紧一点`;
    } else {
      main = `偏高 ${abs} 音分 · 放松一点`;
    }
    if (now < flashUntil) sub = flashMsg;
    else if (tuner.mode === 'demo' && !active) sub = '演示模式 · 自动在调 6 根弦';
    if (statusMain.textContent !== main) statusMain.textContent = main;
    if (statusSub.textContent !== sub) statusSub.textContent = sub;
  }
}

requestAnimationFrame(frame);

// 调试 / 截图用
window.__frog = {
  feed(freq) {
    fakeFreq = freq;
  },
  lock(i) {
    locked = i;
    tracker.reset();
  },
  tuner,
  tracker,
};
