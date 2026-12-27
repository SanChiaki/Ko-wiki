import { esc } from './ui.js';

const labels = { pass: '通过', failed: '未通过', incomplete: '未测全' };
const field = (row, name) => Object.hasOwn(row, name) ? esc(JSON.stringify(row[name])) : '缺少观测';
export function businessView(report, detail = false) {
  if (!report) return '';
  return `<section class="card pad" style="overflow-wrap:anywhere" data-panel="business">
    <h3>独立业务验收 · ${esc(labels[report.state])}</h3>
    ${report.scope ? '<p>' + esc(report.scope) + '</p>' : ''}
    ${Object.values(report.axes).map(axis => {
      const heading = `<b>${esc(axis.label)} · ${esc(labels[axis.state])}</b>　通过 ${esc(axis.passed)} / ${esc(axis.total)}　未通过 ${esc(axis.failed)}　缺少观测 ${esc(axis.missing)}`;
      if (!detail || !axis.rows?.length) return '<p>' + heading + '</p>';
      return '<details><summary>' + heading + '</summary>' + axis.rows.map(row =>
        `<article><b>${esc(row.label)} · ${row.pass === null ? '未测全' : row.pass ? '通过' : '未通过'}</b>
          <p>${esc(row.path.join(' / '))}　${esc(row.op)}　${esc(row.other?.join(' / ') || '')}</p>
          <p>实际　${field(row, 'actual')}　对照　${field(row, 'reference')}</p></article>`).join('') + '</details>';
    }).join('')}</section>`;
}
