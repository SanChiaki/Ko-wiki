import { esc, ic, modal } from './ui.js';
import { layerReview, localShape, selectLayer } from './layer-review.js';

const labels = { pass: '通过', failed: '未通过', incomplete: '未测全' };
export const businessLabel = report => labels[report.state];
const field = (row, name) => Object.hasOwn(row, name) ? esc(JSON.stringify(row[name])) : '缺少观测';

export function businessView(report, detail = false, review, actions) {
  if (!report) return layerReview(review, { actions });
  const references = new Map();
  review?.layers.forEach((layer,i) => {
    for (const record of layer.rows) {
      if (!record.check) continue;
      const [axis,index] = record.check;
      const source = report.axes[axis];
      const row = source?.rows?.[index];
      if (row && row.label === record.label) references.set(record.check.join('-'), { i, row, axis:source.label });
    }
  });
  function check(row, key) {
    const ref = references.get(key);
    const where = row.other ? row.other.join(' / ') : row.terms?.map(p=>p.join(' / ')).join(' + ');
    return `<article tabindex="-1" data-business-check="${esc(key)}">
      <b>${esc(row.label)} · ${row.pass === null ? '未测全' : row.pass ? '通过' : '未通过'}</b>
      ${ref ? `<button type="button" class="lr-jump" data-lr-back="${ref.i}">查看 L${ref.i+1} 证据 ${ic('up',14)}</button>` : ''}
      <p>${esc(row.path.join(' / '))}　${esc(row.op)}　${esc(where)}</p>
      <p>实际　${field(row, 'actual')}　对照　${field(row, 'reference')}</p></article>`;
  }
  return `<section class="card pad" style="overflow-wrap:anywhere" data-panel="business">
    <h3>独立业务验收 · ${esc(businessLabel(report))}</h3>
    ${report.scope ? '<p>' + esc(report.scope) + '</p>' : ''}
    ${layerReview(review, { references, actions })}
    ${Object.entries(report.axes).map(([key,axis]) => {
      const heading = `<b>${esc(axis.label)} · ${esc(labels[axis.state])}</b>　通过 ${esc(axis.passed)} / ${esc(axis.total)}　未通过 ${esc(axis.failed)}　缺少观测 ${esc(axis.missing)}`;
      if (!detail || !axis.rows?.length) return '<p>' + heading + '</p>';
      // A failure outside the preview must remain visible in the authoritative table.
      const show = review && axis.rows.some((row,i) => row.pass !== true && !references.has(key+'-'+i));
      return `<details${show?' open':''}><summary>${heading}</summary>` +
        axis.rows.map((row,i)=>check(row,key+'-'+i)).join('') + '</details>';
    }).join('')}</section>`;
}

// Resolve both directions inside the displayed report, never against the current workspace.
document.addEventListener('click', event => {
  const pick = event.target.closest('[data-lr-source],[data-lr-back]');
  const panel = pick?.closest('[data-panel=business]');
  if (!panel) return;
  let target;
  if (pick.dataset.lrSource) {
    target = [...panel.querySelectorAll('[data-business-check]')].find(n => n.dataset.businessCheck === pick.dataset.lrSource);
    if (!target) return;
    target.closest('details').open = true;
  } else {
    const key = pick.closest('article').dataset.businessCheck;
    selectLayer(panel, pick.dataset.lrBack);
    target = [...panel.querySelectorAll('[data-lr-source]')].find(n => n.dataset.lrSource === key);
    if (!target) return;
    if (target.closest('tr').hidden) {
      const search = target.closest('.lr-detail').querySelector('input');
      search.value = '';
      search.dispatchEvent(new Event('input', { bubbles:true }));
    }
  }
  target.focus({ preventScroll:true });
  target.scrollIntoView({ block:'center' });
});

export function localReport() {
  modal('查看本机报告', `<div class="lr-local">
    <p>${ic('lock',16)}仅在本机查看，来源与内容未经核验。不会上传、关联当前项目或用于签认。</p>
    <div class="lr-picker">
      <label class="btn slim">${ic('file',16)}选择本机文件<input type="file" accept=".json,application/json"></label>
      <span>quality run 报告或原有摘要 · JSON · 最大 1 MiB</span>
    </div>
    <div role="status"></div><div data-lr-local></div></div>`, 'lr-dialog');
  const host = document.querySelector('#modal .lr-local');
  const input = host.querySelector('input');
  const message = host.querySelector('[role=status]');
  const pane = host.querySelector('[data-lr-local]');
  host.closest('dialog').addEventListener('close', () => host.remove(), { once:true });
  input.onchange = async () => {
    pane.replaceChildren();
    message.textContent = '';
    const file = input.files[0];
    if (!file) return;
    if (file.size > 1024 * 1024) {
      message.textContent = '文件过大，请选择不超过 1 MiB 的 JSON 报告。';
      return;
    }
    try {
      const data = JSON.parse(await file.text());
      if (!host.isConnected || file !== input.files[0]) return;
      const full = data.engine === 'ko-quality/3';
      const report = full ? data.layerReview : data;
      const business = full ? data.business : null;
      if (full && (data.businessAccepted !== false || data.run !== report.run ||
          (business && (business.engine !== 'ko-business/1' || business.businessAccepted !== false ||
            business.files?.pptx !== data.fileDigest || !/^[0-9a-f]{64}$/.test(data.fileDigest))))) throw Error();
      if (!localShape(report, business)) throw Error();
      message.textContent = `本机文件 · ${file.name} · 运行 ${report.run.slice(0,12)}`;
      pane.innerHTML = businessView(business, true, report);
    } catch {
      if (file === input.files[0]) message.textContent = '无法读取。请选择含同一运行证据的 quality run 报告或原有独立摘要。';
    }
  };
}
