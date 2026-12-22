// The overview groups by module, then follows adjacent objects. These groups
// are navigation only: they add neither objects nor links to a definition.
import { esc, ic } from './ui.js';
import { object, label, graphData, linkName } from './definitions.js';
import { running, statusLabel } from './projection.js';

export const pageSize = 9;
let source, index;
export function clusters() {
  const graph = graphData();
  if (source === graph) return index;
  const ids = Object.keys(graph.objects);
  const adjacent = new Map(ids.map((k) => [k, new Set()]));
  const links = Object.values(graph.links);
  if (ids.length <= pageSize) return [];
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

// The grid is bounded by pageSize. Prefer adjacent cells, with a small
// directional penalty. Swaps never change data order outside the canvas.
function cellsFor(ids, edges, cols, rows) {
  const slots = Array.from({ length: cols * rows }, (_, i) => ({ col: i % cols, row: Math.floor(i / cols) }));
  const links = edges.map(([, l]) => [ids.indexOf(l.from), ids.indexOf(l.to)]);
  function cost(order) {
    let sum = 0;
    for (const [from, to] of links) {
      const a = order[from],
        b = order[to];
      const dx = b.col - a.col,
        dy = b.row - a.row;
      sum += 5 * (dx * dx + dy * dy) + (dx && dy ? 5 : 0) + (dx < 0 || (!dx && dy < 0) ? 1 : 0);
    }
    return sum;
  }
  let best = slots,
    score = Infinity;
  for (let i = 0; i < Math.min(6, ids.length); i++) {
    const current = slots.slice(i).concat(slots.slice(0, i));
    let penalty = cost(current);
    for (let n = 0; n < slots.length; n++) {
      let changed = false;
      for (let l = 0; l < ids.length; l++)
        for (let r = l + 1; r < slots.length; r++) {
          [current[l], current[r]] = [current[r], current[l]];
          const next = cost(current);
          if (next < penalty) {
            penalty = next;
            changed = true;
          } else [current[l], current[r]] = [current[r], current[l]];
        }
      if (!changed) break;
    }
    if (penalty < score) {
      score = penalty;
      best = current;
    }
  }
  return best;
}
export function objectLayout(ids, edges, w, h) {
  const positions = new Map();
  const n = ids.length;
  const cols = Math.max(
    1,
    Math.min(n, n <= 4 && w < 720 ? 2 : n <= 6 && w < 460 ? 2 : n === 4 && w > 780 && h < 300 ? 4 : 3)
  );
  const rows = Math.max(1, Math.ceil(n / cols));
  const width = Math.max(w, cols * 150 + 8),
    height = Math.max(h, rows * 84 + 8);
  const dx = (width - 12) / cols,
    dy = (height - 6) / rows;
  const cells = cellsFor(ids, edges, cols, rows);
  const cardWidth = Math.floor(Math.min(192, dx - Math.max(24, dx * 0.25)));
  ids.forEach((id, i) => {
    const { col, row } = cells[i];
    const props = Object.entries(object(id).properties || {}).map(([k, v]) => v.label || k);
    positions.set(id, {
      x: Math.round(6 + (col + 0.5) * dx),
      y: Math.round(3 + (row + 0.5) * dy),
      dx,
      dy,
      col,
      row,
      rows,
      w: cardWidth,
      h: 56,
      props,
      degree: edges.filter(([, l]) => l.from === id || l.to === id).length,
    });
  });
  return { width, height, positions };
}

// Route parallel edges to distinct ports. Long spans leave the source column,
// cross through a row gutter, then enter the target column.
export function cardPath(a, b, sweep) {
  const sx = Math.sign(b.x - a.x),
    sy = Math.sign(b.y - a.y);
  const offset = Math.max(-16, Math.min(16, sweep * 0.32)) * (sx || sy || 1);
  if (!sx && !sy) return `M${a.x - 16} ${a.y - a.h / 2} c-26 -25 58 -25 32 -2`;
  if (!sx) {
    const y = a.y + (sy * a.h) / 2,
      end = b.y - sy * (b.h / 2 + 2),
      x = a.x + offset;
    if (Math.abs(a.row - b.row) === 1) return `M${x} ${y} V${end}`;
    const side = a.col ? -1 : 1;
    const lane = a.x + side * (a.dx / 2 - 3) + offset * 0.5;
    return `M${a.x + (side * a.w) / 2} ${a.y + offset} H${lane} V${b.y + offset} H${b.x + side * (b.w / 2 + 2)}`;
  }
  const x = a.x + (sx * a.w) / 2,
    end = b.x - sx * (b.w / 2 + 2);
  const y = a.y + sy * 12 + offset,
    dest = b.y - sy * 12 + offset;
  if (Math.abs(a.col - b.col) === 1) {
    const mid = (x + end) / 2;
    return `M${x} ${y} C${mid} ${y} ${mid} ${dest} ${end} ${dest}`;
  }
  const sign = sy || (a.row === a.rows - 1 ? -1 : 1);
  const lane = a.y + (sign * a.dy) / 2 + offset * 0.4;
  const l = a.x + sx * (a.dx / 2 - 3),
    r = b.x - sx * (b.dx / 2 - 3);
  return `M${x} ${y} Q${l} ${y} ${l} ${y + sign * 10} L${l} ${lane - sign * 9} Q${l} ${lane} ${l + sx * 9} ${lane} H${r - sx * 9} Q${r} ${lane} ${r} ${lane + Math.sign(dest - lane) * 9} L${r} ${dest - Math.sign(dest - lane) * 10} Q${r} ${dest} ${end} ${dest}`;
}

function symbol(name, size, x, y) {
  return ic(name, size).replace('<svg ', `<svg x="${x}" y="${y}" `);
}
const fit = (str, limit) => {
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

export function objectCard(k, p, state, pressed) {
  const { w, h, props, degree } = p;
  const name = label(k);
  const heading = fit(name, (w - 36) / (w >= 136 ? 14 : 13));
  const summary = [name, props.length + ' 个属性', ...props, running() && statusLabel[state]]
    .filter(Boolean)
    .join(' · ');
  const hint = props.length ? props.length + ' 属性 · ' + props[0] : degree + ' 条关系';
  const status = running() && ['manual', 'missing', 'conflict'].includes(state);
  return `<g class="at-node lp-object ob-card ${w >= 136 ? 'ob-roomy' : ''}" data-type="objects" data-id="${esc(k)}"
    data-act="atPick" data-arg="${esc(k)}" role="button" tabindex="0" transform="translate(${p.x} ${p.y})"
    aria-pressed="${pressed}" aria-label="${esc('对象 · ' + summary)}">
    <title>${esc(summary)}</title>
    <g transform="translate(${-w / 2} ${-h / 2})">
    <rect class="core" width="${w}" height="${h}" rx="9"/>
    ${symbol('cube', 16, 10, 10)}
    <text class="ob-name" x="31" y="23">${esc(heading)}</text>
    <text class="ob-props" x="11" y="43">${esc(fit(hint, (w - 24) / 12))}</text>
    ${status ? `<circle cx="${w - 3}" cy="3" r="5" class="lp-dot is-${state}"/>` : ''}
    </g></g>`;
}

// Label a relationship only when there is room along the line. The full
// subject, predicate and object remain available on hover and on focus.
export function relationshipLabels(svg, model) {
  const { positions, width, height } = model;
  const connectors = [...svg.querySelectorAll('.at-connector')];
  if (positions.size > 50 || connectors.length > 100) return;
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
  const taken = [...positions.values()].map(({ x, y, w, h }) => ({ x, y, w, h }));
  for (const group of connectors) {
    const line = group.querySelector('.at-line');
    const length = line.getTotalLength();
    if (length < 68) continue;
    const name = linkName(graphData().links[group.dataset.id]);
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
