// The optional reference bitmap lives only in an unnamed input on this page.
// Dragging edits the same four relative coordinates as the ordinary form.
import { toast } from './build-base.js';

export function mapFields() {
  return `<details class="du-map">
    <summary>在页面上调整核对位置</summary>
    <small>选区域后拖动方框，拖右下角调整大小。也可以用方向键移动，按住 Shift 调整大小。这里只改变验收范围，排版仍由出稿工具决定。</small>
    <div class="actions">
      <label class="btn small">选参考页图片<input type="file" hidden data-backdrop accept=".png,.jpg,.jpeg"></label>
      <button type="button" class="btn small" data-clear-map>移除图片</button>
      <button type="button" class="btn small" data-reset-map>还原位置</button>
      <small>图片只在此浏览器查看，不保存</small>
    </div>
    <div class="du-areas"></div>
    <div class="du-canvas"><img hidden alt="本地参考页"><div class="du-outlines"></div></div>
  </details>`;
}

const bounded = (n, max, min = 0) => Math.max(min, Math.min(n, max));

function place(node, values) {
  ['left', 'top', 'width', 'height'].forEach((key, i) => (node.style[key] = values[i] + '%'));
}
function handles(frame, box, fields) {
  const board = frame.closest('.du-canvas');
  let down = null;
  const adjust = (dx, dy, size, initial, commit) => {
    let [x, y, w, h] = initial;
    if (size) {
      w = bounded(w + dx, 100 - x, Math.min(1, 100 - x));
      h = bounded(h + dy, 100 - y, Math.min(1, 100 - y));
    } else {
      x = bounded(x + dx, 100 - w);
      y = bounded(y + dy, 100 - h);
    }
    const next = [x, y, w, h].map((t) => Math.round(t * 100) / 100);
    place(frame, next);
    if (commit) {
      next.forEach((v, i) => (fields[i].value = String(v)));
      fields[0].dispatchEvent(new Event('input', { bubbles: true }));
    }
  };
  frame.onpointerdown = (ev) => {
    if (ev.button !== 0 || down) return;
    ev.preventDefault();
    frame.setPointerCapture(ev.pointerId);
    down = { x: ev.clientX, y: ev.clientY, size: ev.target.matches('i'), id: ev.pointerId };
  };
  const move = (ev, commit) => {
    if (!down || down.id !== ev.pointerId) return;
    const bounds = board.getBoundingClientRect();
    const dx = (100 * (ev.clientX - down.x)) / bounds.width,
      dy = (100 * (ev.clientY - down.y)) / bounds.height;
    if (commit && Math.abs(dx) + Math.abs(dy) < 0.1) {
      place(frame, box);
      down = null;
      frame.focus({ preventScroll: true });
      return;
    }
    adjust(dx, dy, down.size, box, commit);
    if (commit) down = null;
  };
  frame.onpointermove = (ev) => move(ev, false);
  frame.onpointerup = (ev) => move(ev, true);
  frame.onpointercancel = () => {
    down = null;
    place(frame, box);
  };
  frame.onkeydown = (ev) => {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key];
    if (!step) return;
    ev.preventDefault();
    adjust(...step, ev.shiftKey, box, true);
    board.querySelector('.du-handle')?.focus({ preventScroll: true });
  };
}

export function updateMap(unit) {
  const map = unit?.querySelector('.du-map');
  if (!map?.open) return;
  const buttons = map.querySelector('.du-areas'),
    outlines = map.querySelector('.du-outlines');
  const sections = Array.from(unit.querySelectorAll('.du-part'));
  const enabled = sections.filter((part) => part.querySelector('input[name$="_on"]').checked);
  const selected = enabled.find((part) => sections.indexOf(part) === Number(map.dataset.current)) || enabled[0];
  buttons.replaceChildren();
  outlines.replaceChildren();
  if (!selected) {
    buttons.textContent = '请先保留一个区域。';
    return;
  }
  for (const part of enabled) {
    const n = sections.indexOf(part);
    const label = n + 1 + ' ' + part.querySelector('.du-part-label').textContent;
    const choose = document.createElement('button');
    choose.type = 'button';
    choose.className = 'btn small';
    choose.textContent = label;
    choose.setAttribute('aria-pressed', String(part === selected));
    choose.onclick = () => {
      map.dataset.current = String(n);
      updateMap(unit);
      outlines.querySelector('.du-handle')?.focus({ preventScroll: true });
    };
    buttons.append(choose);
    const fields = Array.from(part.querySelectorAll('.du-box input'));
    const box = fields.map((input) => input.valueAsNumber);
    if (
      !box.every(Number.isFinite) ||
      box[0] < 0 ||
      box[1] < 0 ||
      box[2] <= 0 ||
      box[3] <= 0 ||
      box[0] + box[2] > 100.01 ||
      box[1] + box[3] > 100.01
    ) {
      choose.textContent += ' · 位置无效';
      continue;
    }
    const frame = document.createElement('div');
    frame.className = 'du-outline';
    place(frame, box);
    outlines.append(frame);
    if (part === selected) {
      frame.classList.add('du-handle');
      frame.tabIndex = 0;
      frame.setAttribute('role', 'group');
      frame.setAttribute('aria-label', label + '的位置和尺寸');
      frame.append(document.createElement('i'));
      handles(frame, box, fields);
    }
  }
}

document.addEventListener(
  'toggle',
  (ev) => {
    if (!ev.target.matches?.('.du-map') || !ev.target.open) return;
    updateMap(ev.target.closest('[data-unit]'));
    if (ev.target.getBoundingClientRect().bottom > window.innerHeight)
      ev.target.scrollIntoView({ block: 'center' });
  },
  true
);
document.addEventListener('click', (ev) => {
  const map = ev.target.closest('.du-map');
  if (!map) return;
  if (ev.target.hasAttribute('data-clear-map')) {
    const img = map.querySelector('img');
    img.hidden = true;
    img.removeAttribute('src');
    img.closest('.du-canvas').style.aspectRatio = '';
    map.querySelector('input[data-backdrop]').value = '';
  }
  if (ev.target.hasAttribute('data-reset-map')) {
    const fields = [...map.closest('[data-unit]').querySelectorAll('.du-box input')];
    for (const input of fields) input.value = input.defaultValue;
    fields[0]?.dispatchEvent(new Event('input', { bubbles: true }));
  }
});
document.addEventListener('change', async (ev) => {
  const input = ev.target;
  if (!input.matches('[data-backdrop]')) return;
  const file = input.files[0];
  if (!file) return;
  if (!['image/png', 'image/jpeg'].includes(file.type) || file.size > 12 * 1024 ** 2) {
    input.value = '';
    toast('请选择 12 MB 以内的 PNG 或 JPEG');
    return;
  }
  const img = input.closest('.du-map').querySelector('img');
  const url = URL.createObjectURL(file);
  img.hidden = true;
  img.src = url;
  try {
    await img.decode();
    if (img.src !== url) return;
    img.closest('.du-canvas').style.aspectRatio = img.naturalWidth + '/' + img.naturalHeight;
    img.hidden = false;
  } catch {
    if (img.src === url) toast('无法读取参考页图片。');
  } finally {
    URL.revokeObjectURL(url);
  }
});
