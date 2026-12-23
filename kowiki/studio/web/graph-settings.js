// A view preference belongs to this browser tab. Never send it through an
// ontology edit, the team review queue, project state, exports or evaluation.
import { U, act, esc, ic, opts, $ } from './ui.js';
import { graphData, object } from './definitions.js';
import { projection } from './projection.js';
import { objectBands } from './atlas-layout.js';

let memo;
export function settings() {
  const s = U.s,
    sel = s.selection || {};
  const key =
    'ko.atlas.1:' +
    JSON.stringify([
      U.graphHost ? 'builder' : 'project',
      U.graphHost?.user ?? s.user,
      s.id,
      s.ref,
      sel.team,
      sel.version,
      sel.template,
      sel.lock,
    ]);
  if (memo?.key === key) return memo;
  // Only an explicit preference in this tab turns on role bands.
  let plain = true;
  const placements = new Map();
  try {
    const value = JSON.parse(sessionStorage.getItem(key));
    plain = value?.plain !== false;
    for (const [id, band] of value?.placements || [])
      if (object(id) && Number.isInteger(band) && band >= 0 && band < 4) placements.set(id, band);
  } catch {
    /* Locked-down browsers retain only the in-memory preference. */
  }
  memo = { key, plain, placements };
  return memo;
}
export const visibleBands = () =>
  objectBands(graphData(), projection().tasks.values(), settings().placements);
function refresh() {
  const { key, plain, placements } = settings();
  try {
    sessionStorage.setItem(key, JSON.stringify({ plain, placements: [...placements] }));
  } catch {}
  Object.assign(U.atlas, { folded: [], z: 1, x: 0, y: 0 });
  U.render();
}
export function layerButton() {
  const { plain, placements } = settings();
  return `<button class="ob-option" data-act="atLayers" aria-pressed="${!plain}" title="${plain ? '按数据角色分层' : '关闭分层，按对象间的链接排布'}">${ic('stack', 15)}分层展示${!plain && placements.size ? `<small>· 已调整</small>` : ''}</button>`;
}
export function placement(id) {
  const { plain, placements } = settings();
  const bands = objectBands(graphData(), projection().tasks.values());
  const natural = bands.find((b) => b.ids.includes(id));
  if (!natural) return '';
  const choices = [['auto', '自动 · ' + natural.title], ...bands.map((b) => [b.index, b.title])];
  return `<section class="ob-position">
 <label for="at-layer">${ic('stack', 15)}图中位置</label>
 <select id="at-layer" data-object="${esc(id)}">${opts(choices, placements.get(id) ?? 'auto')}</select>
 <small>${plain ? '选择分层后将开启分层展示。' : `自动归为${natural.title}，${natural.meaning}。`}调整只影响当前标签页的排版。</small>
 ${placements.size ? `<button data-act="atRestoreLayers">恢复全部自动分层（${placements.size}）</button>` : ''}</section>`;
}
export function mountPlacement() {
  const el = $('#at-layer');
  if (!el) return;
  el.onchange = () => {
    const id = el.dataset.object;
    if (!object(id)) return;
    const view = settings();
    if (el.value === 'auto') view.placements.delete(id);
    else if (/^[0-3]$/.test(el.value)) view.placements.set(id, Number(el.value));
    view.plain = false;
    refresh();
  };
}
act({
  atLayers: () => {
    const view = settings();
    view.plain = !view.plain;
    refresh();
  },
  atRestoreLayers: () => {
    settings().placements.clear();
    refresh();
  },
});
