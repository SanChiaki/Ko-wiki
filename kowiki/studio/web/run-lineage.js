// The same saved scene and evidence path are used in the chat, history and verification.
import { $, B, btn, e, ic, ico, opts, pill, cut, watch, handlers } from './build-base.js';
import { artwork } from './drawing.js';
import { display, words } from './ui.js';

const hosts = new Map();
export function onTrace(host, select) {
  hosts.set(host, select);
}

function visit(control, page, token = '') {
  const root = control.closest('[data-lineage]');
  if (!root) return;
  const host = root.dataset.lineage;
  hosts.get(host)?.(Number(page ?? root.dataset.page), token);
  const current = $('[data-lineage="' + host + '"]');
  if (token) {
    current?.querySelector('.mini-trace')?.scrollIntoView({block:'nearest'});
  } else if (control.closest('[data-act=traceClear]')) {
    current?.querySelector('.trace-select')?.focus();
  }
  if (control.tagName === 'SELECT') current?.querySelector('[name="' + control.name + '"]')?.focus({preventScroll:true});
}
document.addEventListener('click', ev => {
  const item = ev.target.closest('[data-lineage] .h-artwork [data-id]');
  if (item && !B.busy) {
    const page = item.closest('[data-page-id]').dataset.pageId;
    visit(item, null, page + '/' + item.dataset.id);
  }
});
handlers({
  tracePage: (i, el) => visit(el, i),
  traceClear: (_, el) => visit(el),
});
watch({
  trialPage: el => visit(el, el.value),
  trialToken: el => visit(el, null, el.value),
});

function fact(view, key, direct, labels, agent) {
  const row = view.facts[key];
  if (!row) return '<li>缺少该项记录</li>';
  const refs = agent ? (row.judgment?.functions || []).map(id => labels[id] || id)
    : (row.methods || []).map(m => m.title);
  const logic = [...new Set([row.formula, row.logic, row.judgment?.premises, row.judgment?.effect].filter(Boolean))];
  const parents = (row.parents || []).map(k => {
    const parent = view.facts[k];
    return parent ? parent.label + ' ' + display(parent.value) + (parent.unit || '') : k;
  });
  const value = display(row.value) + (row.unit ? ' ' + row.unit : '');
  return `<li>
    <div class="rv-fact"><b>${e(row.label)}</b><strong>${e(value)}</strong>
      ${row.pending ? pill('待核','amber') : ''}</div>
    <div class="rv-type">${direct ? '直接引用' : '上游依据'} · ${e(words[row.kind] || row.kind)}
      ${parents.length ? '　来自 ' + parents.map(e).join('、') : ''}</div>
    ${logic.map(text => `<p>${e(text)}</p>`).join('')}
    ${refs.length ? '<p>本次引用 · ' + refs.map(e).join('、') + '</p>' : ''}
    ${(row.evidence || []).map(ev => {
      const source = ev.name || ev.file || ev.ref;
      const location = ev.location || ev.cell || ev.address;
      return `<div class="rv-source">${ic('file',14)}<span>${e(source)}${location ? ' · ' + e(location) : ''}</span></div>`;
    }).join('')}
  </li>`;
}

function traceBadge(view, tr) {
  if (tr.status === 'edited') {
    const reason = view.editReasons?.[tr.id];
    if (reason === 'unverified') return pill('依据待核', 'amber');
    if (reason !== 'modified') return pill('待复核', 'amber');
  }
  return pill(words[tr.status] || tr.status, tr.status === 'linked' ? 'green' : tr.status === 'pending' ? 'amber' : '');
}

function inspector(view, tr, opts) {
  const {flag, labels, agent} = opts;
  const direct = new Set(tr.direct);
  const rows = [...tr.direct, ...tr.path.filter(key => !direct.has(key))];
  return `<aside class="mini-trace" tabindex="0" aria-label="要素血缘">
    <div class="rv-head">${ic('flow',17)}<b>要素血缘</b>
      ${traceBadge(view, tr)}
      ${ico('traceClear','close','关闭血缘')}</div>
    <div class="rv-label"><b>${e(tr.label)}</b>${flag ? btn('flag','标记有误','alert','warn slim',tr.id) : ''}</div>
    <p class="rv-value">${e(tr.value || (tr.endpoints?.length ? '连接关系' : '此要素没有文本'))}</p>
    ${rows.length ? `<div class="rv-count">直接引用 ${direct.size} 项　上游依据 ${rows.length - direct.size} 项</div>
      <ol>${rows.map(key => fact(view,key,direct.has(key),labels,agent)).join('')}</ol>`
      : `<p class="rv-count">${tr.status === 'template' ? '模板要素未绑定业务数据。' : '本次运行没有记录该要素的取值依据。'}</p>`}
  </aside>`;
}

export function runViewer(view, {host, page = 0, token = '', flag = false, labels = view.functionLabels || {}, agent = true}) {
  const p = view.pages[page];
  if (!p) return '<p>此稿没有可预览的页面。</p>';
  const selected = p.items.find(item => item.token === token);
  const tr = selected && view.trace[token];
  const chat = host === 'chat';
  const picks = p.items.map(row => [row.token, row.label + '　' + cut(row.value || '', 32)]);
  return `<section data-lineage="${host}" data-page="${page}" data-page-id="${e(p.id)}" class="rv-view${tr ? ' rv-open' : ''}">
    <div class="rv-main">
      <div class="rv-controls">
        <div class="h-paging">${ico(chat ? 'hPrev' : 'tracePage','left','上一页',page-1,'',page ? '' : 'disabled')}
          <span>${page+1} / ${view.pages.length}</span>
          ${ico(chat ? 'hNext' : 'tracePage','right','下一页',page+1,'',page+1 < view.pages.length ? '' : 'disabled')}</div>
        <select id="trial-page" aria-label="查看试做页" name="trialPage">${opts(view.pages.map((v,i) => [i, 'P' + (i+1) + '　' + v.title]), page)}</select>
      </div>
      <div class="h-artwork" id="paper">${artwork(p,selected?.id || '',true)}</div>
      <div class="rv-selector">${ic('flow',16)}
        <select name="trialToken" class="trace-select" aria-label="选择要素查看血缘">
          ${opts([['','点击稿件或选择要素查看血缘'],...picks],selected?.token || '')}</select></div>
      ${view.pages.length > 1 && !chat ? `<div class="strip">${view.pages.map((pg,i) => `<button type="button" data-act="tracePage" data-arg="${i}" title="${e(pg.title)}" aria-label="第 ${i+1} 页 ${e(pg.title)}" aria-pressed="${i === page}">${artwork(pg)}<span>${i+1}</span></button>`).join('')}</div>` : ''}
    </div>
    ${tr ? inspector(view,tr,{flag,labels,agent}) : ''}
  </section>`;
}
