// 场景：没有底板，青蛙直接悬浮在桌面上（和打字小猫一样）。所有图形都是 tools/draw_tuner.py 预先“毡”好的 PNG（和 typing-cat 同一套羊毛毡效果）。
// 每个会动的部件单独一张图，动画只改 CSS transform / opacity，桌面常驻也几乎不耗电。
import { SPRITES } from './sprites.js';

export const W = 280;
export const H = 430;
export const ARC_SPAN = 38; // ±50 音分对应拨片转 ±38°

function img(parent, name, cls = '') {
  const [x, y, w, h] = SPRITES[name];
  const el = document.createElement('img');
  el.src = `felt/${name}.png`;
  el.alt = '';
  el.draggable = false;
  el.className = ('layer ' + cls).trim();
  el.style.left = x + 'px';
  el.style.top = y + 'px';
  el.style.width = w + 'px';
  el.style.height = h + 'px';
  parent.appendChild(el);
  return el;
}

function wrap(parent, cls, origin) {
  const div = document.createElement('div');
  div.className = 'wrap ' + cls;
  if (origin) div.style.transformOrigin = `${origin[0]}px ${origin[1]}px`;
  parent.appendChild(div);
  return div;
}

export function buildScene(stage, { labels }) {
  img(stage, 'badge');
  img(stage, 'label');

  // 音名牌：字母 / 升号 / 八度数字，全部预先放好，靠 class 切换
  const badgeText = wrap(stage, 'badge-text');
  const badgeParts = {};
  for (const name of Object.keys(SPRITES)) {
    if (/^(letter-|octave-|sharp$|badge-idle$)/.test(name)) badgeParts[name] = img(badgeText, name, 'bt');
  }

  // 六根弦的小毛球：普通 / 锁定 / 正在响 三种样子
  const chips = labels.map((_, i) => {
    const [x, y, w, h] = SPRITES[`chip${i}`];
    const box = document.createElement('div');
    box.className = 'chip';
    box.dataset.chip = String(i);
    box.dataset.ui = '';
    box.style.cssText = `left:${x}px;top:${y}px;width:${w}px;height:${h}px`;
    for (const [suffix, cls] of [['', 'c-normal'], ['-locked', 'c-locked'], ['-hot', 'c-hot']]) {
      const el = img(box, `chip${i}${suffix}`, cls);
      el.style.left = '0px';
      el.style.top = '0px';
    }
    stage.appendChild(box);
    return box;
  });

  img(stage, 'arc');
  img(stage, 'arc-glow', 'intune-only');
  const pickWrap = wrap(stage, 'pick-wrap', [140, 340]);
  img(pickWrap, 'pick', 'pick-normal');
  img(pickWrap, 'pick-good', 'intune-only');

  const frogWrap = wrap(stage, 'frog-wrap', [140, 392]);
  img(frogWrap, 'pad');
  img(frogWrap, 'frog-shadow');
  img(frogWrap, 'body');
  const armWrap = wrap(frogWrap, 'arm-wrap', [98, 303]);
  img(armWrap, 'arm');

  const headTilt = wrap(frogWrap, 'head-tilt', [140, 290]);
  const headBob = wrap(headTilt, 'head-bob', [140, 290]);
  img(headBob, 'head');
  const pupilWrap = wrap(headBob, 'pupil-wrap');
  img(pupilWrap, 'eyes', 'eyes-open');
  img(headBob, 'eyes-closed', 'eyes-closed');
  img(headBob, 'eyes-happy', 'intune-only');
  img(headBob, 'mouth-smile', 'mouth-smile');
  img(headBob, 'mouth-happy', 'intune-only');
  img(headBob, 'mouth-frown', 'flat-only');
  img(headBob, 'mouth-o', 'sharp-only');
  img(headBob, 'blush-glow', 'intune-only');
  img(headBob, 'sweat', 'sweat');

  const notes = wrap(stage, 'notes');
  img(notes, 'note1', 'note n1');
  img(notes, 'note2', 'note n2');
  img(notes, 'note3', 'note n3');

  const pinBtn = img(stage, 'btn-pin', 'ctrl ctrl-pin');
  const closeBtn = img(stage, 'btn-close', 'ctrl ctrl-close');
  pinBtn.dataset.ui = '';
  closeBtn.dataset.ui = '';
  const badgeHit = document.createElement('div');
  badgeHit.className = 'badge-hit';
  badgeHit.dataset.ui = '';
  badgeHit.title = '滚动滚轮调整基准音 A4，双击恢复 440 Hz';
  stage.appendChild(badgeHit);

  let badgeKey = null;
  let shown = [];
  let chipKey = '';

  return {
    chips: stage,
    pinBtn,
    closeBtn,
    badgeHit,
    setBadge(note) {
      const key = note ? `${note.letter}${note.sharp}${note.octave}` : 'idle';
      if (key === badgeKey) return;
      badgeKey = key;
      for (const el of shown) el.classList.remove('on');
      let names;
      if (!note) names = ['badge-idle'];
      else {
        const s = note.sharp ? '-s' : '';
        names = [`letter-${note.letter}${s}`];
        if (note.sharp) names.push('sharp');
        if (note.octave >= 1 && note.octave <= 6) names.push(`octave-${note.octave}${s}`);
      }
      shown = names.map((n) => badgeParts[n]).filter(Boolean);
      for (const el of shown) el.classList.add('on');
    },
    setChips(locked, hot) {
      const key = `${locked}|${hot}`;
      if (key === chipKey) return;
      chipKey = key;
      chips.forEach((box, i) => {
        box.dataset.state = i === locked ? 'locked' : i === hot ? 'hot' : '';
      });
    },
    setPick(deg) {
      pickWrap.style.transform = `rotate(${deg.toFixed(2)}deg)`;
    },
    setHeadTilt(deg) {
      headTilt.style.transform = `rotate(${deg.toFixed(2)}deg)`;
    },
    setPupils(dx, dy) {
      pupilWrap.style.transform = `translate(${dx.toFixed(2)}px, ${dy.toFixed(2)}px)`;
    },
  };
}
