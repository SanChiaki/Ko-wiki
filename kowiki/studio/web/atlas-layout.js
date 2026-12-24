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

// Grow the virtual drawing in both dimensions. The SVG fits it to the
// viewport at 100%, so no object needs a placeholder, even on a small canvas.
function grid(count, width, height, decision, left) {
  const aspect = Math.max(1, (width - left - 18) / Math.max(220, height - (decision ? 84 : 0)));
  const ideal = Math.round(Math.sqrt(count * aspect * 0.6));
  const columns = Math.max(1, Math.min(count, Math.max(2, ideal)));
  return { columns, width: Math.max(width, left + 18 + columns * 158) };
}

export function layerLayout(bands, ids, width, height, decision, plain = false) {
  const left = plain ? 18 : width < 670 ? 84 : 108,
    right = 18;
  const plan = grid(ids.length, width, height, decision, left);
  width = plan.width;
  const columns = plan.columns,
    gutter = width - left - right;
  const chosen = new Set(ids);
  const compact = height < (decision ? 536 : 480);
  const stride = compact ? 78 : 92;
  const rows = bands
    .map((b) => ({ ...b, ids: b.ids.filter((id) => chosen.has(id)) }))
    .filter((b) => b.ids.length);
  let before = 0;
  for (const band of rows) {
    band.columns = Math.min(columns, band.ids.length);
    band.h = Math.ceil(band.ids.length / columns) * stride;
    if (band.index < 2) before++;
  }
  const slots = [...rows];
  const lens = decision ? { lens: true, h: 54 } : null;
  if (lens) slots.splice(before, 0, lens);
  const used = slots.reduce((n, b) => n + b.h, 0);
  const pad = 44;
  const gap = Math.max(
    plain ? 5 : compact ? 20 : 28,
    Math.min(98, (height - used - pad) / Math.max(1, slots.length - 1))
  );
  const extent = used + Math.max(0, slots.length - 1) * gap;
  height = Math.max(height, extent + pad);
  const positions = new Map(),
    boxes = [];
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
  // Sorting once lets every long connector find the union of blocked
  // horizontal intervals, including partially overlapping rows and the lens.
  boxes.sort((a, b) => a.x - a.w / 2 - (b.x - b.w / 2));
  return { positions, rows, boxes, width, height, lens };
}

// A label-free grid is an alternative to assigning business roles. Only the
// topology influences placement. Nearby slots keep directly connected cards
// close, with the current decision's inputs and effects beside its band.
export function relationLayout(ids, edges, width, height, task) {
  const { columns } = grid(ids.length, width, height, !!task, 18);
  const n = Math.ceil(ids.length / columns);
  const cut = Math.ceil(n / 2);
  const bands = Array.from({ length: n }, (_, i) => ({
    index: i - cut + 2,
    ids: ids.slice(i * columns, (i + 1) * columns),
  }));
  const model = layerLayout(bands, ids, width, height, !!task, true);
  const pos = model.positions;
  const peers = new Map(ids.map((k) => [k, new Set()]));
  for (const [, { from, to }] of edges) {
    if (from === to || !pos.has(from) || !pos.has(to)) continue;
    peers.get(from).add(to);
    peers.get(to).add(from);
  }
  const reads = new Set(task?.reads),
    writes = new Set(task?.writes);
  // A swap changes only the incident links. A link between the two swapped
  // cards has constant length. Avoid rescoring the entire graph per swap.
  function cost(id, p, other) {
    let score = 0;
    for (const k of peers.get(id)) {
      if (k === other) continue;
      const q = pos.get(k);
      score += ((p.x - q.x) / model.width) ** 2 + ((p.y - q.y) / model.height) ** 2;
    }
    if (task) {
      const y = (p.y - model.lens.y) / model.height;
      if (reads.has(id)) score += Math.abs(y) * 3 + (y > 0 ? 1 : 0);
      if (writes.has(id)) score += Math.abs(y) * 3 + (y < 0 ? 1 : 0);
    }
    return score;
  }
  // Try nearby as well as distant slots on large maps. This bounds the
  // placement work per link independently of the size of the catalogue.
  for (let round = 0; round < 4; round++) {
    let improvement = false;
    const step = Math.max(1, Math.ceil(ids.length / 80));
    for (let i = 0; i < ids.length; i++) {
      const a = ids[i];
      for (let j = i + 1; j < ids.length; j += j < i + 8 ? 1 : step) {
        const b = ids[j],
          p = pos.get(a),
          q = pos.get(b);
        if (cost(a, q, b) + cost(b, p, a) + 0.00001 >= cost(a, p, b) + cost(b, q, a)) continue;
        pos.set(a, q);
        pos.set(b, p);
        improvement = true;
      }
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
  const { boxes } = model;
  const shift = bound(sweep * 0.28, -15, 15);
  if (a === b) return `M${a.x - 16 + shift} ${a.y - a.h / 2}c-24 -24 56 -24 32 0`;
  const sign = Math.sign(b.y - a.y);
  if (!sign) {
    const dir = Math.sign(b.x - a.x);
    const x = a.x + (dir * a.w) / 2,
      tx = b.x - dir * (b.w / 2 + 2);
    const between = boxes.some((p) => p.y === a.y && (p.x - a.x) * dir > 0 && (b.x - p.x) * dir > 0);
    if (!between) return `M${x} ${a.y + shift}H${tx}`;
    const y = a.y - a.h / 2,
      y2 = y - 18 - shift * 0.5;
    return `M${a.x + dir * 24} ${y}Q${a.x + dir * 24} ${y2} ${a.x + dir * 45} ${y2}H${b.x - dir * 45}Q${b.x - dir * 24} ${y2} ${b.x - dir * 24} ${y - 2}`;
  }
  const other = (p, q) => bound(q.x - p.x, -p.w / 2 + 16, p.w / 2 - 16);
  const anchor = (p, q) => p.x + (p.lens ? other(p, q) : bound((q.x - p.x) * 0.055, -22, 22)) + shift;
  const x = anchor(a, b),
    tx = anchor(b, a),
    y = a.y + (sign * a.h) / 2,
    ty = b.y - sign * (b.h / 2 + 2),
    mid = (y + ty) / 2;
  // Subtract occupied horizontal intervals from the free corridors. Scan
  // each intervening card once instead of trying every pixel of a wide map.
  const preferred = (x + tx) / 2;
  let low = Infinity,
    high = -Infinity;
  for (const p of boxes) {
    if (p === a || p === b || (p.y - y) * sign <= 0 || (ty - p.y) * sign <= 0) continue;
    const l = p.x - p.w / 2 - 8,
      r = p.x + p.w / 2 + 8;
    if (l > high) {
      if (high >= preferred) break;
      low = l;
    }
    high = Math.max(high, r);
  }
  if (high === -Infinity) return `M${x} ${y}C${x} ${mid} ${tx} ${mid} ${tx} ${ty}`;
  const lane =
    preferred <= low || preferred >= high ? preferred : preferred - low <= high - preferred ? low : high;
  const gap = sign * 15;
  return `M${x} ${y}C${x} ${y + gap} ${lane} ${y + gap} ${lane} ${y + 2 * gap}V${ty - 2 * gap}C${lane} ${ty - gap} ${tx} ${ty - gap} ${tx} ${ty}`;
}
