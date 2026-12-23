// Layout is a projection of the pinned definitions. Never derive a layer from
// project values, a translated display label or the name of an application.
const names = ['基础对象', '业务输入', '中间成果', '业务输出'];
const meanings = [
  '未声明读取或影响方向',
  '提供输入，未接收结果',
  '接收结果，也被读取',
  '接收结果，未被其他环节读取',
];
export function objectBands(graph, tasks, placements = new Map()) {
  const ids = Object.keys(graph.objects),
    links = Object.values(graph.links);
  const incoming = new Set(),
    outgoing = new Set(),
    peers = new Map(ids.map((k) => [k, new Set()]));
  for (const l of links) {
    peers.get(l.from)?.add(l.to);
    peers.get(l.to)?.add(l.from);
    if (l.role === 'input' || l.role === 'output') {
      const [from, to] = l.role === 'input' ? [l.to, l.from] : [l.from, l.to];
      incoming.add(to);
      outgoing.add(from);
    }
  }
  for (const t of tasks) {
    for (const id of t.reads) outgoing.add(id);
    for (const id of t.writes) incoming.add(id);
  }
  const bands = names.map((title, index) => ({ title, index, meaning: meanings[index], ids: [] }));
  for (const id of ids) {
    const i = incoming.has(id) ? (outgoing.has(id) ? 2 : 3) : outgoing.has(id) ? 1 : 0;
    bands[placements.get(id) ?? i].ids.push(id);
  }
  // Keep neighbours close while retaining stable positions across selections.
  const order = new Map();
  for (const row of bands) {
    const weight = (id) => {
      const near = [...peers.get(id)].filter((k) => order.has(k));
      return near.length ? near.reduce((n, k) => n + order.get(k), 0) / near.length : 0.5;
    };
    row.ids.sort((a, b) => weight(a) - weight(b));
    row.ids.forEach((id, n) => order.set(id, (n + 0.5) / row.ids.length));
  }
  return bands;
}

export function layerLayout(bands, ids, folded, width, height, decision, plain = false) {
  const left = plain ? 18 : width < 670 ? 84 : 108,
    right = 18,
    gutter = width - left - right;
  const chosen = new Set(ids),
    columns = Math.max(2, Math.min(5, Math.floor(gutter / 155)));
  const compact = height < (decision ? 536 : 480);
  const stride = compact ? 58 : 78;
  const rows = bands
    .map((b) => ({ ...b, ids: b.ids.filter((id) => chosen.has(id)) }))
    .filter((b) => b.ids.length);
  // A band can grow vertically instead of scaling all labels to fit.
  let before = 0;
  for (const band of rows) {
    band.closed = folded.includes(band.index);
    band.columns = Math.min(columns, band.ids.length);
    band.h = band.closed ? 42 : Math.ceil(band.ids.length / columns) * stride;
    if (band.index < 2) before++;
  }
  const slots = [...rows];
  const lens = decision ? { lens: true, h: 54 } : null;
  if (lens) slots.splice(before, 0, lens);
  const used = slots.reduce((n, b) => n + b.h, 0);
  const pad = compact ? 14 : 24;
  const gap = Math.max(
    compact ? (lens ? 19 : 27) : lens ? 28 : 39,
    Math.min(98, (height - used - pad) / Math.max(1, slots.length - 1))
  );
  const extent = used + Math.max(0, slots.length - 1) * gap;
  height = Math.max(height, extent + pad);
  const positions = new Map(),
    boxes = [],
    collapsed = new Map();
  let y = (height - extent) / 2;
  for (const [row, b] of slots.entries()) {
    b.y = Math.round(y + b.h / 2);
    b.row = row;
    y += b.h + gap;
    if (b.lens) {
      Object.assign(b, { x: left + gutter / 2, w: gutter - 12 });
      boxes.push(b);
      continue;
    }
    if (b.closed) {
      const p = {
        x: left + gutter / 2,
        y: b.y,
        w: Math.min(390, gutter - 22),
        h: 36,
        band: b.index,
        closed: true,
      };
      boxes.push(p);
      collapsed.set(b.index, p);
      for (const k of b.ids) positions.set(k, p);
      continue;
    }
    b.ids.forEach((k, i) => {
      const line = Math.floor(i / b.columns),
        col = i % b.columns;
      const n = Math.min(b.columns, b.ids.length - line * b.columns),
        dx = gutter / n;
      const w = Math.min(196, Math.floor(dx - Math.min(70, dx * 0.22)));
      const p = {
        x: Math.round(left + dx * (col + 0.5)),
        y: b.y - b.h / 2 + stride * (0.5 + line),
        w,
        h: compact ? 52 : 58,
        band: b.index,
      };
      positions.set(k, p);
      boxes.push(p);
    });
  }
  return { positions, rows, boxes, collapsed, width, height, left, right, lens };
}

// A label-free grid is an alternative to assigning business roles. Only the
// topology influences placement. Nearby slots keep directly connected cards
// close, with the current decision's inputs and effects beside its band.
export function relationLayout(ids, edges, width, height, task) {
  const columns = Math.min(
    5,
    Math.max(2, Math.round(Math.sqrt(ids.length)), Math.ceil(ids.length / 4)),
    Math.max(2, Math.floor((width - 36) / 155))
  );
  const n = Math.ceil(ids.length / columns);
  const cut = Math.ceil(n / 2);
  const bands = Array.from({ length: n }, (_, i) => ({
    index: i - cut + 2,
    ids: ids.slice(i * columns, (i + 1) * columns),
  }));
  const model = layerLayout(bands, ids, [], width, height, !!task, true);
  const pos = model.positions;
  const pairs = edges.map(([, l]) => [l.from, l.to]).filter(([a, b]) => pos.has(a) && pos.has(b));
  const reads = new Set(task?.reads),
    writes = new Set(task?.writes);
  const score = () => {
    let cost = 0;
    for (const [a, b] of pairs) {
      const p = pos.get(a),
        q = pos.get(b);
      cost += ((p.x - q.x) / width) ** 2 + ((p.y - q.y) / model.height) ** 2;
    }
    if (task)
      for (const [id, p] of pos) {
        const y = (p.y - model.lens.y) / model.height;
        if (reads.has(id)) cost += Math.abs(y) * 3 + (y > 0 ? 1 : 0);
        if (writes.has(id)) cost += Math.abs(y) * 3 + (y < 0 ? 1 : 0);
      }
    return cost;
  };
  // Local search is bounded by the same 18-object/9-group display limits as
  // the layered view; it never runs over the entire definition catalogue.
  const swap = (a, b) => {
    const p = pos.get(a);
    pos.set(a, pos.get(b));
    pos.set(b, p);
  };
  let best = score();
  for (let round = 0; round < 5; round++) {
    let improvement = false;
    for (let i = 0; i < ids.length; i++)
      for (let j = i + 1; j < ids.length; j++) {
        const a = ids[i],
          b = ids[j];
        swap(a, b);
        const value = score();
        if (value + 0.0001 < best) {
          best = value;
          improvement = true;
        } else swap(a, b);
      }
    if (!improvement) break;
  }
  for (const p of pos.values()) p.band = 0;
  return model;
}

const bound = (n, lo, hi) => Math.min(hi, Math.max(lo, n));
// Each path ends on the card outline. Use the margins for long paths only
// when a direct curve would cross another card.
export function cardPath(a, b, sweep, model) {
  const { boxes, width, left } = model;
  const shift = bound(sweep * 0.28, -15, 15);
  if (a === b) return `M${a.x - 16} ${a.y - a.h / 2}c-24 -24 56 -24 32 0`;
  let sign = Math.sign(b.y - a.y);
  if (!sign) {
    const dir = Math.sign(b.x - a.x),
      pad = dir * shift;
    const x = a.x + (dir * a.w) / 2,
      tx = b.x - dir * (b.w / 2 + 2);
    const between = boxes.some((p) => p.y === a.y && (p.x - a.x) * dir > 0 && (b.x - p.x) * dir > 0);
    if (!between) return `M${x} ${a.y + pad}H${tx}`;
    const y = a.y - a.h / 2,
      y2 = y - 18 - pad * 0.5;
    return `M${a.x + dir * 24} ${y}Q${a.x + dir * 24} ${y2} ${a.x + dir * 45} ${y2}H${b.x - dir * 45}Q${b.x - dir * 24} ${y2} ${b.x - dir * 24} ${y - 2}`;
  }
  const other = (p, q) => bound(q.x - p.x, -p.w / 2 + 16, p.w / 2 - 16);
  const anchor = (p, q) =>
    p.x + (p.lens || p.closed ? other(p, q) : bound((q.x - p.x) * 0.055, -22, 22)) + sign * shift;
  const x = anchor(a, b),
    tx = anchor(b, a),
    y = a.y + (sign * a.h) / 2,
    ty = b.y - sign * (b.h / 2 + 2),
    mid = (y + ty) / 2;
  const crossed = boxes.filter((p) => p !== a && p !== b && (p.y - y) * sign > 0 && (ty - p.y) * sign > 0);
  if (!crossed.length) return `M${x} ${y}C${x} ${mid} ${tx} ${mid} ${tx} ${ty}`;
  // Find a free vertical corridor, including between cards.
  const preferred = (x + tx) / 2;
  let lane = left - 6,
    dist = Infinity;
  for (let px = left - 6; px < width - 5; px += 6) {
    if (Math.abs(px - preferred) >= dist || crossed.some((p) => Math.abs(px - p.x) < p.w / 2 + 8)) continue;
    lane = px;
    dist = Math.abs(px - preferred);
  }
  const gap = sign * 19;
  return `M${x} ${y}C${x} ${y + gap} ${lane} ${y + gap} ${lane} ${y + 2 * gap}V${ty - 2 * gap}C${lane} ${ty - gap} ${tx} ${ty - gap} ${tx} ${ty}`;
}
