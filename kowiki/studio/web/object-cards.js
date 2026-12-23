// The overview groups by module, then follows adjacent objects. These groups
// are navigation only: they add neither objects nor links to a definition.
import { esc, ic } from './ui.js';
import { object, label, graphData, linkName } from './definitions.js';
import { evidence, factText, running, statusLabel } from './projection.js';

export const pageSize = 9;
let source, index;
export function clusters() {
  const graph = graphData();
  if (source === graph) return index;
  const ids = Object.keys(graph.objects);
  const adjacent = new Map(ids.map((k) => [k, new Set()]));
  const links = Object.values(graph.links);
  if (ids.length <= pageSize * 2) return [];
  for (const l of links) {
    adjacent.get(l.from)?.add(l.to);
    adjacent.get(l.to)?.add(l.from);
  }
  const modules = new Map(),
    groups = [],
    member = new Map();
  for (const k of ids) {
    const name = k.split('.')[0];
    if (!modules.has(name)) modules.set(name, []);
    modules.get(name).push(k);
  }
  for (const [name, keys] of modules) {
    const order = keys.sort((a, b) => adjacent.get(b).size - adjacent.get(a).size);
    const remaining = new Set(order);
    // Start each neighbourhood at its best-connected remaining object.
    let cursor = 0;
    while (remaining.size) {
      const members = [];
      while (members.length < pageSize && remaining.size) {
        while (!remaining.has(order[cursor])) cursor++;
        const queue = new Set([order[cursor]]);
        for (const k of queue) {
          remaining.delete(k);
          members.push(k);
          if (members.length >= pageSize) break;
          for (const v of adjacent.get(k)) if (remaining.has(v)) queue.add(v);
        }
      }
      const first = members[0];
      const group = { id: first, name, members, internal: 0, external: 0 };
      groups.push(group);
      for (const k of members) member.set(k, group);
    }
  }
  for (const l of links) {
    const a = member.get(l.from),
      b = member.get(l.to);
    if (!a || !b) continue;
    if (a === b) a.internal++;
    else {
      a.external++;
      b.external++;
    }
  }
  source = graph;
  index = groups;
  return index;
}

function symbol(name, size, x, y) {
  return ic(name, size).replace('<svg ', `<svg x="${x}" y="${y}" `);
}
export const fit = (str, limit) => {
  const chars = Array.from(str);
  const size = (ch) => (/^[\x00-\x7F·]$/.test(ch) ? 0.56 : 1);
  let used = 0,
    fit = 0;
  for (const [i, ch] of chars.entries()) {
    used += size(ch);
    if (used > limit) return chars.slice(0, fit).join('') + '…';
    if (used <= limit - 1) fit = i + 1;
  }
  return str;
};

export function objectCard(k, p, task, pressed) {
  const { w, h } = p;
  const o = object(k),
    name = label(k),
    props = Object.entries(o.properties || {}).map(([k, r]) => r.label || k);
  const { state, rows } = evidence('objects', k, task?.objects.includes(k) ? task : null);
  const read = task?.reads.includes(k),
    effect = task?.writes.includes(k);
  const usage = read && effect ? '读取与影响' : read ? '决策输入' : effect ? '影响对象' : '';
  const values = rows.filter(([, v]) => !['method', 'note'].includes(v.kind));
  const reading = (f) =>
    f.pending || f.conflict ? statusLabel[f.conflict ? 'conflict' : 'missing'] : factText(f);
  const caption = values.map(([, f]) => f.label + ' ' + reading(f));
  const scopes = new Set(values.map(([, v]) => JSON.stringify(v.scope)).filter(Boolean));
  const current = scopes.size > 1 ? scopes.size + ' 个范围 · ' + values.length + ' 项记录' : caption[0];
  const hint = running()
    ? current || (task?.objects.includes(k) ? '本次未见依赖' : '未记录取值')
    : usage || props.slice(0, 2).join(' · ') || o.description || p.degree + ' 条关系';
  const summary = [name, ...(running() ? caption : props), usage, running() && statusLabel[state]]
    .filter(Boolean)
    .join(' · ');
  const roomy = w >= 143,
    start = roomy ? 50 : 12;
  const limit = (w - start - 8) / 12;
  // On a compact instance card preserve the value and unit. The full field
  // name remains available in the tooltip and the accessible label.
  const value = running() && values.length && scopes.size <= 1 ? reading(values[0][1]) : '';
  const subtitle = value && fit(hint, limit) !== hint ? value : hint;
  const tone = running() && ['manual', 'missing', 'conflict'].includes(state);
  return `<g class="at-node lp-object ob-card band-${p.band}" data-type="objects" data-id="${esc(k)}" data-act="atPick" data-arg="${esc(k)}" role="button" tabindex="0" transform="translate(${p.x} ${p.y})" aria-pressed="${pressed}" aria-label="${esc('对象 · ' + summary)}">
 <title>${esc(summary)}</title><g transform="translate(${-w / 2} ${-h / 2})">
 <rect class="core" width="${w}" height="${h}" rx="10"/>
 ${roomy ? `<rect class="ob-icon" x="11" y="13" width="32" height="32" rx="8"/>${symbol(['cube', 'form', 'layout', 'file'][p.band], 18, 18, 20)}` : ''}
 <text class="ob-name" x="${start}" y="24">${esc(fit(name, (w - start - 8) / 14))}</text>
 <text class="ob-props" x="${start}" y="44">${esc(fit(subtitle, limit))}</text>
 ${tone ? `<circle cx="${w - 3}" cy="3" r="5" class="lp-dot is-${state}"/>` : ''}
 </g></g>`;
}

// Label a relationship only when there is room along the line. The full
// subject, predicate and object remain available on hover and on focus.
export function relationshipLabels(svg, model) {
  const { positions, width, height } = model;
  const connectors = [...svg.querySelectorAll('.at-connector')];
  if (model.boxes.length > 50 || connectors.length > 100) return;
  // Sample the other routes too, so a label cannot obscure a crossing.
  const samples = [];
  for (const edge of connectors) {
    const path = edge.querySelector('.at-line'),
      length = path.getTotalLength();
    for (let i = 0; i < length; i += 9) {
      const { x, y } = path.getPointAtLength(i);
      samples.push({ edge, x, y });
    }
  }
  const taken = (model.boxes || [...positions.values()]).map(({ x, y, w, h }) => ({ x, y, w, h }));
  for (const group of connectors) {
    const line = group.querySelector('.at-line');
    const length = line.getTotalLength();
    if (length < 38) continue;
    const name = group.dataset.caption || linkName(graphData().links[group.dataset.id]);
    if (!name || name.length > 10) continue;
    const w = name.length * 12 + 10,
      h = 20;
    for (const f of [0.5, 0.32, 0.68, 0.23, 0.77]) {
      const { x, y } = line.getPointAtLength(length * f);
      if (x < w / 2 + 4 || x > width - w / 2 - 4 || y < h / 2 + 3 || y > height - h / 2 - 3) continue;
      if (taken.some((r) => Math.abs(x - r.x) < (w + r.w) / 2 + 5 && Math.abs(y - r.y) < (h + r.h) / 2 + 6))
        continue;
      if (
        samples.some(
          (pt) => pt.edge !== group && Math.abs(x - pt.x) < w / 2 + 5 && Math.abs(y - pt.y) < h / 2 + 5
        )
      )
        continue;
      taken.push({ x, y, w, h });
      group.insertAdjacentHTML(
        'beforeend',
        `<g class="ob-caption" transform="translate(${x} ${y})"><rect x="${-w / 2}" y="-10" width="${w}" height="20" rx="5"/><text y="4" text-anchor="middle">${esc(name)}</text></g>`
      );
      break;
    }
  }
}
