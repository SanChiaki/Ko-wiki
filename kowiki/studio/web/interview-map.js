// The interview preview follows the evidence flow for one decision. It never
// changes the active question, graph selection or the expert's answer draft.
import { U, act, btn, empty, esc, ic, modal, tabbar, tip } from './ui.js';
import {
  graphData as data,
  flowData,
  subject as obj,
  label,
  title as getTitle,
  description,
  distinct,
  implementation,
  isDecision,
} from './definitions.js';
const iconTypes = { actions: 'bolt', functions: 'fn' };
function descriptor(a) {
  return { id: a.select, item: a.impl && implementation(a.tab, a.impl) };
}
const edges = () =>
  Object.values(flowData().edges)
    .map((l) => ({
      a: l.role === 'input' ? l.to : l.from,
      b: l.role === 'input' ? l.from : l.to,
      kind: l.role === 'input' ? 'read' : l.role === 'output' ? 'write' : 'ref',
      link: l,
    }))
    .filter((e) => obj(e.a) && obj(e.b));
const swatch = {
  read: ['#086b9f', '#e4f4fe', '输入'],
  write: ['#057869', '#dff7ef', '输出'],
  decision: ['#5f41c8', '#f0eaff', '决策点'],
  ref: ['#647892', '#eef2fa', '关联'],
  both: ['#b36018', '#fff3df', '读写'],
  logic: ['#5740c9', '#eee9ff', '函数或操作类型'],
  text: ['#ad6210', '#fff1da', '输出名称'],
};
const shade = (k, links = edges()) =>
  isDecision(k)
    ? 'decision'
    : links.some((e) => e.kind === 'write' && e.b === k)
      ? 'write'
      : links.some((e) => e.kind === 'read' && e.a === k)
        ? 'read'
        : 'ref';
// Only formal object paths enter the read/write picture. A free-text output
// stays a separate label. No inferred edge is silently added to the ontology.
function network(a) {
  const d = descriptor(a),
    list = edges(),
    item = d.item,
    ids = Object.keys(flowData().nodes);
  let nodes = ids.map((k) => ({ k, text: label(k), type: shade(k, list) })),
    paths = list;
  let focus = d.id;

  if (item) {
    const token = 'impl:' + item.key;
    nodes.push({ k: token, text: getTitle(item.def, item.key), type: 'logic' });
    focus = token;
    paths = [
      ...list,
      ...item.reads.map((k) => ({ a: k, b: token, kind: 'read' })),
      ...item.writes.map((k) => ({ a: token, b: k, kind: 'write' })),
    ];
    if (d.id && !item.reads.includes(d.id) && !item.writes.includes(d.id))
      paths.push({ a: d.id, b: token, kind: 'bind' });
    item.outputs.forEach((text, i) => {
      const key = 'output:' + i;
      nodes.push({ k: key, text, type: 'text' });
      paths.push({ a: token, b: key, kind: 'named' });
    });
  }
  const active = new Set(focus ? [focus] : []);
  for (const e of paths) {
    e.on = !!focus && (e.a === focus || e.b === focus);
    if (e.on) {
      active.add(e.a);
      active.add(e.b);
    }
  }
  if (!focus) for (const n of nodes) active.add(n.k);
  if (a.focus) {
    nodes = nodes.filter((n) => active.has(n.k));
    paths = paths.filter((e) => active.has(e.a) && active.has(e.b));
  }
  for (const n of nodes) {
    n.lit = active.has(n.k);
    n.picked = n.k === focus;
    const left = paths.some((e) => e.on && e.a === n.k && e.kind !== 'ref');
    const right = paths.some((e) => e.on && e.b === n.k && e.kind !== 'ref');
    // A decision can itself be downstream of the selected input. Keep its icon and direction.
    n.downstream = right && !left;
    if (!['decision', 'logic', 'text'].includes(n.type) && focus && n.lit)
      n.type = left && right ? 'both' : left ? 'read' : right ? 'write' : 'ref';
  }
  return { nodes, paths, focus };
}
function positions(map) {
  const width = 365,
    maxCols = 3;
  const mid = map.nodes.filter((t) => t.picked || (!map.focus && t.type === 'decision'));
  const rest = map.nodes.filter((t) => !mid.includes(t));
  const right = rest.filter((t) => t.downstream || t.type === 'write' || t.type === 'text');
  const left = rest.filter((t) => !right.includes(t));
  const bands = [];
  const arrange = (items, cols, mode) => {
    if (!items.length) return;
    const count = Math.ceil(items.length / cols);
    let i = 0;
    for (let j = 0; j < count; j++) {
      const size = Math.ceil((items.length - i) / (count - j));
      bands.push({ items: items.slice(i, i + size), mode });
      i += size;
    }
  };
  // Keep inputs, the selected decision and outputs in separate rows.
  arrange(left, maxCols, 'in');
  arrange(mid, Math.min(4, maxCols), 'middle');
  arrange(right, maxCols, 'out');
  const h = 98;
  const height = Math.max(210, h * bands.length + 31);
  const gap = (height - 26) / Math.max(1, bands.length);
  const pos = new Map();
  for (const [r, b] of bands.entries()) {
    const count = b.items.length,
      span = count === 1 ? 0 : Math.min(width - 123, (count - 1) * 119);
    b.items.forEach((node, i) => {
      const frac = count === 1 ? 0 : i / (count - 1) - 0.5;
      const x = width / 2 + frac * span + (count > 2 && span < width - 130 ? (r % 2 ? -12 : 12) : 0);
      const bend = count > 2 ? Math.cos((i + r * 0.5) * 2.4) * Math.min(gap * 0.07, 8) : 0;
      const y = gap * (r + 0.5) - 3 + bend;
      pos.set(node.k, {
        ...node,
        x,
        y,
        r: node.picked ? 24 : node.type === 'decision' ? 21 : 14,
        index: r,
      });
    });
  }
  return { width, height, pos };
}
function caption(text, wide) {
  const letters = Array.from(text);
  let s = [''],
    w = 0;
  for (const c of letters) {
    const v = /[^\u0000-\u00ff]/.test(c) ? 1 : 0.58;
    if (w + v > wide) {
      if (s.length === 2) {
        s[1] = s[1].slice(0, -1) + '…';
        break;
      }
      s.push('');
      w = 0;
    }
    s[s.length - 1] += c;
    w += v;
  }
  // Balance labels without splitting short identifiers such as LLD or LTE.
  if (s.length === 2 && !s[1].endsWith('…')) {
    const widths = letters.map((c) => (/[^\u0000-\u00ff]/.test(c) ? 1 : 0.58));
    const total = widths.reduce((x, y) => x + y, 0);
    let best = Infinity,
      left = 0;
    for (let i = 1; i < letters.length; i++) {
      left += widths[i - 1];
      if (left > wide || total - left > wide) continue;
      const breaksWord = /[a-z0-9]/i.test(letters[i - 1]) && /[a-z0-9]/i.test(letters[i]);
      const score = Math.abs(2 * left - total) + (breaksWord ? wide : 0);
      if (score < best) {
        s = [letters.slice(0, i).join(''), letters.slice(i).join('')];
        best = score;
      }
    }
  }
  return s;
}
function symbol(t) {
  const [stroke, fill, captionText] = swatch[t.type];
  const actName = ['logic', 'text'].includes(t.type) ? '' : 'localObject';
  const title = t.text + ' · ' + captionText;
  const attrs = actName
    ? `role="button" data-act="${actName}" data-arg="${esc(t.k)}" tabindex="0" aria-label="${esc(title)}"`
    : '';
  const solid = t.picked || t.type === 'decision' || t.type === 'logic';
  const lines = caption(t.text, 6.35);
  const icon = {
    decision: 'target',
    read: 'cube',
    write: 'stack',
    both: 'swap',
    logic: 'bolt',
    ref: 'cube',
    text: 'file',
  }[t.type];
  return `<g class="at-node ${t.picked ? 'picked' : ''} ${!t.lit ? 'at-fade' : ''}" transform="translate(${t.x} ${t.y})" ${attrs} data-role="${t.type}"><title>${esc(title)}</title>
 ${t.picked ? `<circle r="${t.r + 6}" fill="none" stroke="${stroke}" stroke-width="2" stroke-opacity=".36"/>` : ''}
 <circle r="${t.r}" stroke-width="1.8" stroke="${stroke}" fill="${solid ? stroke : fill}"/>
 <g transform="translate(${-7} ${-7})" color="${solid ? '#fff' : stroke}">${ic(icon, 14)}</g>
 <text text-anchor="middle" font-size="${15.3}" font-weight="${t.picked ? 750 : 600}" stroke="#fff" stroke-width="5" stroke-linejoin="round" paint-order="stroke" fill="${t.picked ? stroke : '#233950'}">${lines.map((s, i) => `<tspan x="0" y="${t.r + 19 + i * 17}">${esc(s)}</tspan>`).join('')}</text></g>`;
}

function edgePath(e, pos) {
  const a = pos.get(e.a),
    b = pos.get(e.b);
  if (!a || !b) return '';
  const dx = b.x - a.x,
    dy = b.y - a.y,
    d = Math.hypot(dx, dy) || 1;
  if (e.a === e.b) return `M${a.x - 6},${a.y - a.r}c-35,-36 47,-36 20,0`;
  const ux = dx / d,
    uy = dy / d;
  const sx = a.x + ux * a.r,
    sy = a.y + uy * a.r,
    ex = b.x - ux * (b.r + 4),
    ey = b.y - uy * (b.r + 4);
  const bend =
    a.index === b.index ? Math.min(72, d * 0.2) : Math.abs(dy) > 100 ? Math.min(37, Math.abs(dx) * 0.2) : 10;
  return `M${sx},${sy} Q${(sx + ex) / 2 + uy * bend},${(sy + ey) / 2 - (a.index === b.index ? 1 : ux) * bend} ${ex},${ey}`;
}
function frame(map) {
  if (!map.nodes.length) return empty('当前项目没有对象类型定义', '先导入一份候选或模块版本。', 'graph');
  const { width, height, pos } = positions(map);
  const id = 'slice';
  const arrow = (id, c) =>
    `<marker id="${id}" markerUnits="userSpaceOnUse" markerWidth="8" markerHeight="8" refX="6" refY="3.5" orient="auto"><path d="M0 0L7 3.5L0 7Z" fill="${c}"/></marker>`;
  const colors = {
    base: '#9bacc4',
    read: swatch.read[0],
    write: swatch.write[0],
    ref: '#7a8da7',
    named: '#b77922',
    bind: '#8266b8',
  };
  const lines = map.paths
    .sort((a, b) => Number(a.on) - Number(b.on))
    .map((e) => {
      const v = e.on
        ? e.kind === 'read' || e.kind === 'write'
          ? e.a === map.focus
            ? 'write'
            : 'read'
          : e.kind
        : 'base';
      const path = edgePath(e, pos);
      const text = (pos.get(e.a)?.text || label(e.a)) + ' → ' + (pos.get(e.b)?.text || label(e.b));
      const active = e.on && ['read', 'write'].includes(v);
      return `<path d="${path}" class="at-edge ${e.on ? 'on' : ''} ${e.kind} ${!e.on && map.focus ? 'at-fade' : ''}" stroke="${colors[v]}" stroke-width="${e.on ? 2.2 : 1.15}" marker-end="url(#at-${id}-${v})"><title>${esc(text)}</title></path>${active ? `<path d="${path}" class="at-pulse ${v}" stroke="#fff" stroke-width="1.45"/>` : ''}`;
    })
    .join('');
  return `<svg class="at-svg"  viewBox="0 0 ${width} ${height}" role="group" aria-label="访谈决策关联图" xmlns="http://www.w3.org/2000/svg">
 <defs>${Object.entries(colors)
   .map(([v, c]) => arrow('at-' + id + '-' + v, c))
   .join('')}</defs><g class="at-viewport"><g fill="none">${lines}</g>${Array.from(pos.values())
   .sort((a, b) => Number(a.lit) - Number(b.lit))
   .map((p) => symbol(p))
   .join('')}</g></svg>`;
}
function legend(map) {
  const keys = [
    'read',
    'decision',
    'write',
    'ref',
    ...['both', 'logic', 'text'].filter((k) => map.nodes.some((n) => n.type === k)),
  ];
  return `<div class="at-legend">${keys.map((k) => `<span><i class="at-dot ${k}"></i>${swatch[k][2]}</span>`).join('')}</div>`;
}
export function sliceTabs() {
  return `<div class="at-slice-tabs">${tabbar(
    'sliceView',
    [
      ['card', '决策卡'],
      ['map', '本体图谱'],
    ],
    U.sliceTab || 'card'
  )}</div>`;
}
export function interviewSlice(c) {
  const id = c.object,
    def = obj(id);
  if (!def) return empty('该版本未找到对应决策');
  const keys = ['functions', 'actions'].flatMap((t) => (def[t] || []).map((k) => [t, k]));
  const pair = keys.find(([t, k]) => k === U.sliceImpl);
  const a = { select: id, focus: true, impl: pair?.[1], tab: pair?.[0] };
  const info = descriptor(a),
    m = network(a);
  return `<div class="at-slice">
 <div class="at-coverage">${['D', 'O', 'R', 'A'].map((k, i) => `<b class="${c.answers?.[k] ? 'done' : ''}">${c.answers?.[k] ? ic('check', 12) : k}${['决策', '对象', '规则', '操作'][i]}</b>`).join('')}</div>
 <h4>函数与操作类型 · ${keys.length}</h4>
 <div class="at-slice-ops scroll" data-scroll="slice-ops-${esc(id)}">${keys.map(([t, k]) => `<button data-act="slicePick" data-arg="${esc(k)}" aria-pressed="${a.impl === k}">${ic(iconTypes[t], 13)}<span>${esc(getTitle(data()[t][k], k))}</span></button>`).join('') || '<small>当前决策尚未绑定函数或操作类型。</small>'}</div>
 ${info.item ? `<p>${esc(description(info.item.def))}</p>` : ''}
 <div class="at-mini-graph">${frame(m)}</div>${legend(m)}
 ${info.item && !info.item.reads.length && !info.item.writes.length ? tip('尚未声明对象读写，已单列输出名称。', 'warn') : ''}
 <div class="actions">${btn('atPick', '展开决策图', 'zoom', 'slim', id)}${btn('doraLog', '变更记录', 'time', 'slim', c.id)}</div>
 </div>`;
}

act({
  localObject: (id) => {
    const v = obj(id);
    if (!v) return;
    const fields = Object.entries(v.properties || v.results || {})
      .map(
        ([k, r]) =>
          `<div class="at-field"><span>${esc(r.label || k)}</span><small>${esc(r.unit || r.type || '')}</small></div>`
      )
      .join('');
    modal(
      label(id),
      `<div class="vstack"><p>${esc(v.description || v.identity || '')}</p>${fields}${btn('atPick', '在本体全景中打开', 'graph', 'slim', id)}</div>`
    );
  },
});
