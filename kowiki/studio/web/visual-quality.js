// Present only the evaluator's recorded measurements, decisions and page evidence.
import {esc, opts, pill} from './ui.js';

const color = {unmeasured:'', review:'amber', failed:'red', pass:'green', diagnostic:'blue'};
const points = n => n == null ? '未测' : esc(n) + ' 分';
export const modeName = (policy, mode) => policy?.deliveryModes?.find(([key])=>key===mode)?.[1] || '';
export const visionConsent = vision => vision.remote
  ? '允许将成品页图、用途和整稿缩略图发送给 dsh Flash，判读视觉质量'
  : '使用本机 MLX 逐页检查视觉质量，并复核整稿';

export function enlarge(img) {
  const d = document.createElement('dialog');
  d.className='xr-dialog';
  const close=document.createElement('button');
  close.type='button';
  close.textContent='关闭';
  close.onclick=()=>d.close();
  d.append(close,img.cloneNode());
  d.onclose=()=>d.remove();
  document.body.append(d);
  d.showModal();
}

export function dimensions(d) {
  if (!d.dimensions) return '';
  return `<section class="vq-dimensions" aria-label="分项结论">${d.dimensions.map(x=>
    `<div><div class="vq-heading"><b>${esc(x.label)}</b>${pill(x.status, color[x.state])}</div>
      <small>${x.score == null ? '' : points(x.score) + ' · '}${esc(x.detail)}</small></div>`).join('')}</section>`;
}

function reading(row, name) {
  if (!row) return '';
  return `<details class="vq-reading"><summary>${esc(name)} · ${esc(row.topic)}</summary>
    ${row.checks.map(c=>`<div class="vq-item"><div>${pill(c.status, {ok:'green',minor:'amber',major:'red',unclear:'amber'}[c.level])}
        <b>${esc(c.label)}</b> · ${esc(c.where)}</div><p>${esc(c.reason)}${c.fix ? '　建议' + esc(c.fix) : ''}</p></div>`).join('')}
    ${row.detail ? `<p>局部复核　${esc(row.detail.observation)}</p>` : ''}
    <small>${esc(row.model.model || row.model.engine)} · ${esc(row.schema)}</small></details>`;
}

export function visualPanel(q, {viewer=true, graded=false}={}) {
  if (!q) return '';
  const v=q.modelReview, n=q.native;
  const status=!q.images.length ? '画面未测' : graded ? '待人工判读' : '仅供复核';
  return `<section class="vq-panel" aria-label="视觉质量明细">
    <div class="vq-heading"><h3>视觉质量 · ${esc(q.task.label)}</h3>
      ${q.review ? pill('人工判读 ' + q.review.percent + ' 分',color[q.state]) : pill(status,color[q.state])}</div>
    <p>${esc(q.task.context)}${q.task.goal ? '　' + esc(q.task.goal) : ''}</p>
    <p>${esc(q.note)}${q.review ? '　' + esc(q.review.actor) + ' · ' + esc(q.review.time) : ''}</p>
    <details class="vq-native" ${n.total > 0 && n.total <= 4 ? 'open' : ''}>
      <summary>原生检查 · ${n.total} 处提示</summary><p>${esc(n.note)} 文字对象 ${n.textItems} 个，取得字号 ${n.measuredFont} 个、对比度 ${n.measuredContrast} 个。</p>
      ${n.findings.map(f=>`<div class="vq-item"><b>第 ${f.page} 页　${esc(f.label)}</b> · <code>${esc(f.token)}</code>
        <p>${esc(f.reason)}。建议${esc(f.fix)}。</p></div>`).join('')}
      ${n.total > n.findings.length ? `<small>仅列前 ${n.findings.length} 条。</small>` : ''}</details>
    ${viewer && q.images.length ? `<div class="vq-viewer">
      <label>成品页图　<select data-vq-page aria-label="选择成品页图">${opts(q.images.map((_,i)=>[i,'第 '+(i+1)+' 页']),0)}</select></label>
      <small>${esc(q.renderer)} · 共 ${q.total} 页</small>
      <button type="button" aria-label="放大成品页图" hidden><img alt="成品页图"></button>
      <span role="status"></span></div>` : ''}
    <div class="vq-heading"><b>模型意见</b><small>${v.read} / ${q.total} 页　逐页均分 ${points(v.pageMean)}　
      整稿 ${q.total === 1 ? '单页不适用' : points(v.deckScore)}</small></div>
    ${v.read ? `<p>${esc(v.rule)}</p>${reading(v.deck,'整稿判读')}${v.pages.map(row=>reading(row,'第 '+row.page+' 页')).join('')}`
      : '<p>尚无本次场景的视觉模型判读记录。</p>'}
    </section>`;
}

export function mountViewer(root, fetchPage) {
  const viewer = root?.querySelector('.vq-viewer');
  if (!viewer || viewer.dataset.ready) return;
  viewer.dataset.ready = '1';
  const select = viewer.querySelector('select'), img = viewer.querySelector('img');
  const link = viewer.querySelector('button'), status = viewer.querySelector('[role=status]');
  link.onclick=()=>enlarge(img);
  let request = 0;
  async function load() {
    const current = ++request;
    status.textContent = '正在读取页图…';
    link.hidden = true;
    try {
      const response = await fetchPage(Number(select.value));
      const reader = new FileReader();
      reader.onload = () => {
        if (!viewer.isConnected || request !== current) return;
        img.src = reader.result;
        img.alt = '第 ' + (Number(select.value)+1) + ' 页成品图';
        link.hidden = false;
        status.textContent = '';
      };
      reader.onerror = () => { if (request === current) status.textContent = '页图读取失败，请重新打开报告。'; };
      reader.readAsDataURL(new Blob([await response.blob()], {type:'image/png'}));
    } catch (err) {
      if (current === request) status.textContent = err.message;
    }
  }
  select.onchange=load;
  load();
}
