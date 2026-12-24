import { esc, U } from './ui.js';
const PAD = 4;
function points(v, row) {
  let [a, b, c, d] = v.points;
  if (!v.start || !row) return [a, b, c, d];
  const start = row.items.find((x) => x.id === v.start),
    end = row.items.find((x) => x.id === v.end);
  function port(a, b) {
    const x = a.x + a.w / 2,
      y = a.y + a.h / 2,
      dx = b.x + b.w / 2 - x,
      dy = b.y + b.h / 2 - y;
    const ratio = Math.max(Math.abs(dx) / (a.w / 2), Math.abs(dy) / (a.h / 2), 0.0001);
    return [x + dx / ratio, y + dy / ratio];
  }
  return [...port(start, end), ...port(end, start)];
}
function line(v, row, pick, can) {
  const [a, b, c, d] = points(v, row);
  const coords = `x1="${a}" y1="${b}" x2="${c}" y2="${d}"`;
  const value = pick ? '#235fff' : v.stroke || '#2b5bd9';
  const angle = Math.atan2(d - b, c - a);
  const tip = v.arrow
    ? `<polygon points="0,0 -13,-6 -13,6" fill="${value}" transform="translate(${c} ${d}) rotate(${(angle * 180) / Math.PI})"/>`
    : '';
  return `${can ? `<line ${coords} stroke="transparent" stroke-width="16"/>` : ''}${pick ? `<line ${coords} stroke="#99bbff" stroke-width="12"/>` : ''}<line ${coords} stroke="${value}" stroke-width="${v.weight || 4}" stroke-linecap="round"/>${tip}`;
}
function chart(v) {
  const { points, color } = v.chart;
  const hi = Math.max(0, ...points.map((p) => p.value));
  const lo = Math.min(0, ...points.map((p) => p.value));
  const h = v.h / points.length;
  const longest = Math.max(1, ...points.map((p) => p.label.length));
  const size = Math.min(16, h / 1.4, (v.w * 0.38) / longest);
  const gap = Math.min(v.w * 0.4, size * longest + 16);
  const tx = v.x + gap;
  const digits = Math.max(...points.map((p) => String(p.value).length));
  const valueSize = Math.min(size, ((v.w - gap) * 0.27) / (digits * 0.66));
  const pad = Math.min((v.w - gap) * 0.32, valueSize * digits * 0.66 + 9);
  const left = lo < 0 ? pad : 0;
  const unit = (v.w - gap - left - pad) / (hi - lo || 1);
  const zero = tx + left - unit * lo;
  return points
    .map(({ label, value }, i) => {
      const cy = v.y + (i + 0.5) * h;
      const end = zero + unit * value;
      const baseline = cy + size * 0.34;
      return `<g fill="${v.color}" font-size="${size}">
        <text x="${tx - 10}" y="${baseline}" text-anchor="end">${esc(label)}</text>
        <rect x="${Math.min(zero, end)}" y="${cy - h * 0.25}" width="${Math.abs(end - zero)}" height="${h / 2}" fill="${esc(color)}"/>
        <text x="${end + (value < 0 ? -5 : 5)}" y="${cy + valueSize * 0.34}" font-size="${valueSize}" text-anchor="${value < 0 ? 'end' : 'start'}">${esc(String(value))}</text>
      </g>`;
    })
    .join('');
}
function shape(v, selected, can) {
  const { x, y, w, h, kind, fit, align, lines } = v,
    cx = x + w / 2,
    cy = y + h / 2;
  const attrs = `fill="${v.fill || 'transparent'}" stroke="${v.stroke || 'none'}" stroke-width="2"`;
  const bg =
    kind === 'ellipse'
      ? `<ellipse cx="${cx}" cy="${cy}" rx="${w / 2}" ry="${h / 2}" ${attrs}/>`
      : `<rect x="${x}" y="${y}" width="${w}" height="${h}" ${attrs}/>`;
  const margin = kind === 'text' ? 0 : (v.textPadding ?? 10),
    tx = align === 'left' ? x + margin : align === 'right' ? x + w - margin : cx;
  const copy = lines.length
    ? `<text ${v.font ? `font-family="${esc(v.font)}"` : ''} font-size="${fit}" fill="${v.color}" font-weight="${v.bold ? 650 : 430}" xml:space="preserve" text-anchor="${align === 'center' ? 'middle' : align === 'right' ? 'end' : 'start'}">${lines.map((s, i) => `<tspan x="${tx}" y="${cy + (i - (lines.length - 1) / 2) * fit * 1.27 + fit * 0.35}">${esc(s)}</tspan>`).join('')}</text>`
    : '';
  const frame =
    can || selected
      ? `<rect class="selection" x="${x - PAD}" y="${y - PAD}" width="${w + PAD * 2}" height="${h + PAD * 2}" rx="3" stroke="${selected ? '#3266f4' : 'transparent'}" fill="none" stroke-width="3" pointer-events="none"/>`
      : '';
  const handle =
    selected && can
      ? `<rect class="resize" x="${x + w - 6}" y="${y + h - 6}" width="18" height="18" rx="3" stroke="#285df4" stroke-width="3" fill="white"/>`
      : '';
  const warning = can && v.overflow ? `<circle cx="${x + w}" cy="${y}" r="6" fill="#da4124"/>` : '';
  return bg + (v.chart ? chart(v) : copy) + frame + handle + warning;
}
export function artwork(page, selection = '', can = false) {
  if (!page) return '';
  const body = page.items
    .map((v) => {
      let selected = v.id === selection;
      const attrs = can
        ? `class="element ${v.kind} ${selected ? 'picked' : ''}" data-id="${esc(v.id)}" aria-label="${esc(v.label)}"`
        : '';
      return `<g ${attrs}>${can ? `<title>${esc(v.label + (v.value ? ' · ' + v.value : ''))}</title>` : ''}${v.kind === 'line' ? line(v, page, selected, can) : shape(v, selected, can)}</g>`;
    })
    .join('');
  return `<svg class="art" role="img" viewBox="0 0 1280 720" aria-label="${esc(page.title)}"><rect width="1280" height="720" fill="${page.bg}"/>${body}</svg>`;
}
export const tokenItem = (token) =>
  U.s.pages.find((p) => p.id === token?.split('/')[0])?.items.find((i) => i.token === token);
