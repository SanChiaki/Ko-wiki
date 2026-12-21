// Object cards show declared properties and direct bindings only. Read/write
// dependencies, action criteria and applicable methods belong to a decision.
import { esc, ic } from './ui.js';
import { object, label, distinct, graphData, linkName } from './definitions.js';
import { projection, running, statusLabel } from './projection.js';

export function cardColumns(groups, count, w, h) {
  if (!count) return [];
  // A narrow phone can scroll vertically. A short tablet canvas gains more
  // readable type by fitting three columns instead of shrinking six rows.
  const twoColumns = w < 480 && (count <= 4 || w < 365 || h >= 110 * Math.ceil(count / 2));
  const capacity = Math.max(3, Math.floor(w / 155));
  const n = Math.min(
    count,
    twoColumns ? 2 : Math.min(capacity, Math.max(3, Math.ceil(Math.sqrt((count * w) / h))))
  );
  const rows = Math.ceil(count / n);
  if (groups.length <= n && groups.length >= Math.min(count, 3) && groups.every((col) => col.length <= rows))
    return groups;
  const ids = groups.flat();
  // Keep the objects that own decisions together if a full middle column fits.
  const anchors = new Set([...projection().tasks.values()].map((t) => t.id));
  const ordinary = ids.filter((id) => !anchors.has(id));
  const decisions = ids.filter((id) => anchors.has(id));
  const separate = n >= 3 && decisions.length === rows;
  const remaining = separate ? ordinary : ids;
  if (separate) {
    const tasks = [...projection().tasks.values()];
    const reads = new Set(tasks.flatMap((t) => t.reads));
    const writes = new Set(tasks.flatMap((t) => t.writes));
    for (const l of Object.values(graphData().links))
      if (l.role === 'output' && !reads.has(l.to)) writes.add(l.to);
    // Keep first-order inputs close to the anchor column, followed by its results.
    const rank = (id) => (writes.has(id) ? 2 : reads.has(id) ? 1 : 0);
    remaining.sort((a, b) => rank(a) - rank(b));
  }
  const total = separate ? n - 1 : n;
  const cols = Array.from({ length: total }, (_, i) =>
    remaining.slice(
      Math.round((i * remaining.length) / total),
      Math.round(((i + 1) * remaining.length) / total)
    )
  );
  if (separate) cols.splice(Math.floor(n / 2), 0, decisions);
  return cols;
}

export function objectLayout(cols, w, h, peers) {
  const positions = new Map();
  const tasks = new Map();
  for (const t of projection().tasks.values()) {
    if (!tasks.has(t.id)) tasks.set(t.id, []);
    tasks.get(t.id).push(t);
  }
  const rows = Math.max(1, ...cols.map((c) => c.length));
  const width = Math.max(w, cols.length * 148 + 8);
  const height = Math.max(h, rows * 126 + 8);
  const dx = (width - 8) / Math.max(1, cols.length);
  const dy = (height - 8) / rows;
  const cardWidth = Math.min(206, Math.floor(dx - Math.max(24, dx * 0.17)));
  for (const [i, col] of cols.entries())
    col.forEach((id, j) => {
      const o = object(id);
      const props = Object.entries(o.properties || {}).map(([k, v]) => v.label || k);
      const actions = distinct(o.actions || []).length;
      const functions = distinct(o.functions || []).length;
      const choices = tasks.get(id) || [];
      const degree = peers.get(id).length;
      const cardHeight = 62 + (actions || functions ? 22 : 0) + (choices.length ? 26 : 0);
      // Shared gutters are kept clear for links that span more than one column.
      const row =
        col.length === 1 ? Math.floor((rows - 1) / 2) : Math.round((j * (rows - 1)) / (col.length - 1));
      positions.set(id, {
        x: Math.round(4 + (i + 0.5) * dx),
        y: Math.round(4 + (row + 0.5) * dy),
        dx,
        dy,
        col: i,
        row,
        rows,
        w: cardWidth,
        h: cardHeight,
        props,
        actions,
        functions,
        choices,
        degree,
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
  const { w, h, choices, props, degree, actions, functions } = p;
  const name = label(k);
  const choose = choices.length === 1;
  const title = fit(name, (w - 31) / (w >= 136 ? 14 : 13));
  const info = props.length
    ? w >= 142
      ? `${props.length} 属性 · ${props[0]}`
      : `${props[0]}${props.length > 1 ? '等' + props.length + '项' : ''}`
    : `${degree} 条关系`;
  const summary = [
    name,
    props.length + ' 个属性',
    ...props,
    functions && functions + ' 个函数',
    actions && actions + ' 个动作',
    choices.length && (choose ? '展开决策 · ' + choices[0].name : '查看 ' + choices.length + ' 项决策'),
    running() && statusLabel[state],
  ]
    .filter(Boolean)
    .join(' · ');
  const status = running() && ['manual', 'missing', 'conflict'].includes(state);
  return `<g class="at-node lp-object ob-card ${w >= 136 ? 'ob-roomy' : ''} ${choices.length ? 'ob-decision' : ''}" data-type="objects" data-id="${esc(k)}"
    data-act="${choose ? 'atExplore' : 'atPick'}" data-arg="${esc(k)}" role="button" tabindex="0" transform="translate(${p.x} ${p.y})"
    aria-pressed="${pressed}" aria-label="${esc('对象 · ' + summary)}">
    <title>${esc(summary)}</title>
    <g transform="translate(${-w / 2} ${-h / 2})">
    <rect class="core" width="${w}" height="${h}" rx="10"/>
    ${symbol('cube', 16, 9, 11)}
    <text class="ob-name" x="28" y="24">${esc(title)}</text>
    <text class="ob-props" x="10" y="46">${esc(fit(info, (w - 18) / 12))}</text>
    ${functions ? `<g class="ob-functions">${symbol('fn', 14, 9, 56)}<text x="26" y="68">函数 ${functions}</text></g>` : ''}
    ${actions ? `<g class="ob-actions" transform="translate(${functions ? Math.max(56, w / 2 - 2) : 0} 0)">${symbol('bolt', 14, 9, 56)}<text x="26" y="68">动作 ${actions}</text></g>` : ''}
    ${
      choices.length
        ? `<g class="ob-open" transform="translate(0 ${h - 28})">
      <path d="M1 0 H${w - 1} v18 q0 9 -9 9 H10 q-9 0 -9 -9 Z"/>
      ${symbol('target', 14, 10, 6)}<text x="28" y="18">${choose ? '展开决策' : choices.length + ' 项决策'}</text>
      ${symbol('right', 14, w - 23, 6)}</g>`
        : ''
    }
    ${status ? `<circle cx="${w - 3}" cy="3" r="5" class="lp-dot is-${state}"/>` : ''}
    </g>
  </g>`;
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
