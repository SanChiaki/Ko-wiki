// Display the read-only directory projection. Navigation never recomputes a value or chooses a rule.
import { $, $$, esc as e, ic, cut } from './ui.js';

const shown = v => v == null ? '空值' : String(v);
const flag = l => `<span class="dt-flag" data-kind="${e(l.status)}">${e(l.message)}</span>`;
const badge = (n, label) => `<h3><span>${n}</span>${e(label)}</h3>`;
const noData = text => `<p class="dt-quiet">${e(text)}</p>`;
const number = (n, unit) => e(n == null ? '待核' : [String(n), unit].filter(Boolean).join(' '));
const alert = msg => msg ? `<div class="dt-alert">${ic('info',15)}<span>${e(msg)}</span></div>` : '';

function shapeStyle(o) {
  if (!o.box) return '';
  const [x,y,w,h] = o.box.map(v => v * 100);
  const color = o.color && parseInt(o.color.slice(0,2),16) < 222 ? '#' + o.color : 'var(--ink)';
  const size = o.size ? o.size * 100 : Math.min(2, h * .38);
  return `left:${x}%;top:${y}%;width:${w}%;height:${h}%;font-size:clamp(8px,${size}cqw,8cqw);
    color:${color};font-weight:${o.bold ? 700 : 450};text-align:${o.align || 'left'}`;
}
function objectButton(o, i, links) {
  const link = links[o.links[0]], label = o.text || '空单元格';
  return `<button type="button" data-object="${i}" data-native="${e(o.location)}" data-kind="${e(link?.status || '')}"
    class="dt-object ${o.kind === 'cell' ? 'dt-cell' : ''} ${link ? 'dt-bound' : ''}" style="${shapeStyle(o)}"
    title="${e(o.name)} · ${e(o.location)}" aria-label="${e((link?.label || o.name) + ' ' + label)}"><span>${e(o.text)}</span></button>`;
}

function showSource(f) {
  if (!f) return noData('选中一项有引用的结果，可在这里查看原始单元格。');
  const c = f.cell;
  const title = `<div class="dt-line"><b>${ic('form',16)}原表回读</b><code>${e(f.source)}</code></div>`;
  if (!c) return title + alert(f.issue || '缺少可定位的原表');
  const cells = (make, tag = 'td') => c.context.map(x =>
    `<${tag} class="${x.letter === c.column ? 'dt-current' : ''}">${e(make(x))}</${tag}>`).join('');
  return title + `<div class="dt-grid"><table aria-label="原表单元格及相邻列">
    <thead><tr><th></th>${cells(x => x.letter,'th')}</tr></thead>
    <tbody><tr><th>1</th>${cells(x => shown(x.name))}</tr>
    <tr><th>${c.row}</th>${cells(x => shown(x.value))}</tr></tbody></table></div>
    <div class="dt-caption">${e(c.sheet ? c.sheet + ' · ' : '')}${e(c.address)}　记录值 ${number(f.value, f.unit)}　原表值 ${e(shown(c.value))}</div>` + alert(f.issue) + alert(f.subjectIssue);
}

function decision(d, root) {
  return `<div class="dt-decision">
    <div class="dt-line"><strong>${e(d.rule?.label || d.ontology)}</strong><span>${e(d.subject)}</span></div>
    <p>${e(d.reason || '未留下判断理由')}</p>
    <div class="dt-outputs">${Object.entries(d.outputs).map(([k,v]) => {
      const field = d.fields?.[k];
      return `<span class="${d.id === root.decision && k === root.field ? 'dt-active' : ''}">${e(field?.label || k)} <b>${number(v, field?.unit)}</b></span>`;
    }).join('')}</div>
    ${alert(d.issue)}
    <details><summary>查看决策定义与引用</summary>
      <code>${e(d.ontology)}</code><p>${e(d.rule?.goal || '定义未提供或无法核对')}</p>
      <small>判断 ${e(d.id)} · 记录第 ${d.line} 行</small><br><small>依据编号　${e(d.inputs.join('、') || '无')}</small>
    </details></div>`;
}

function proof(link, item, nodes, facts) {
  const main = link ? nodes.get(link.decision) : null;
  const trace = (link?.chain || []).map(id => nodes.get(id)).filter(Boolean);
  const title = item?.text || (item ? '空单元格' : '位置未找到');
  const top = `${badge(1, '成品内容')}<div class="dt-result">
    <div class="dt-line"><span>${e(link?.label || link?.field || item?.name || '页面对象')}</span>
    ${link ? flag(link) : '<span class="dt-flag" data-kind="gap">无引用</span>'}</div>
    <strong>${e(title)}</strong>
    ${link && 'expected' in link ? `<span class="dt-expect">判断记录　${number(link.expected, link.unit)}</span>` : ''}
    <small>${e(link?.location || item?.location)}${link ? '　·　记录第 ' + link.line + ' 行' : ''}</small>
    </div>`;
  if (!link) return top + noData('选中的位置没有出件引用。仅凭相同的数值，无法确认它使用了哪条业务判断。');
  const blocks = trace.filter(n => n.type === 'decision');
  if (!blocks.length && main?.type === 'decision') blocks.push(main);
  return top + badge(2, '业务判断') + (blocks.map(d => decision(d, link)).join('') || alert('缺少判断 ' + link.decision)) +
    badge(3, '原始依据') + (facts.length ? `<div class="dt-facts">${facts.map((f,i) =>
      `<button type="button" data-source="${i}" class="dt-fact"><span><b>${e(f.field)}</b>
        <small>${e(f.source)}　·　${e(f.id)}${f.issue ? '　需核对' : f.pending || f.subjectIssue ? '　待核' : ''}</small>
        </span><strong>${number(f.value, f.unit)}</strong>${ic('right',15)}</button>`).join('')}</div>` :
       noData('未找到可以回读的原始依据。'));
}

export function mountTrace(host, view, root, replace) {
  const {agent, job, links, pages} = view, nodes = new Map(Object.entries(view.nodes));
  const where = new Map();
  pages.forEach((p,n) => p.objects.forEach((v,i) => where.set(v.location, [n,i])));
  const metadata = `<details class="dt-meta"><summary>作业信息与文件摘要</summary>
      <p>${e(agent ? agent.name + ' · v' + agent.version : '未核对 Agent 定义')}　${e(job.scope ? '范围 ' + job.scope : '未登记作业范围')}</p>
      ${job.request ? `<p>${e(job.request)}</p>` : ''}
      ${job.id ? `<p>作业编号　${e(job.id)}</p>` : ''}
      ${agent ? `<small>Agent 定义摘要</small><code>${e(agent.digest)}</code>` : ''}
      ${Object.entries(view.digests).map(([name, hash]) => `<small>${e(name)}</small><code>${e(hash)}</code>`).join('')}
      <p>摘要来自本次读取。未核验历史版本或交付时的文件，也未复算业务规则。</p></details>`;
  host.innerHTML = `<div class="dt-view">
    <div class="dt-toolbar"><div class="dt-file">${ic('ppt',25)}<div>
      <strong>${e(view.artifact)}</strong><small>${e([root, agent && agent.name + ' v' + agent.version, job.scope, view.log || '无记录'].filter(Boolean).join('　/　'))}</small>
      </div></div><button type="button" class="btn slim" data-another>${ic('swap',15)}更换目录</button></div>
    ${view.warnings.length ? `<div class="dt-warnings">${alert(view.warnings.slice(0,3).join(' · ') + (view.warnings.length>3 ? ' …共 ' + view.warnings.length + ' 项' : ''))}</div>` : ''}
    <div class="dt-columns">
      <div class="dt-left"><div class="dt-line dt-pager"><b>原生文字与位置</b>
        <div><button type="button" data-page="-1" aria-label="上一页">${ic('left',15)}</button>
        <span data-counter></span><button type="button" data-page="1" aria-label="下一页">${ic('right',15)}</button></div></div>
        <div class="dt-stage" style="--dt-ratio:${view.ratio}"><div class="dt-art" style="aspect-ratio:var(--dt-ratio)"></div></div>
        <div class="dt-caption">点击页内文字查看依据。描边标出已有引用，图片和图表未渲染。</div>
        <div class="dt-offboard"></div><div class="dt-links"></div>
        <section class="dt-original" aria-live="polite"></section>${metadata}</div>
      <aside class="dt-right"><div class="dt-aside-head"><b>结果追溯</b><small>只读 · 未作业务验收</small></div>
        <div class="dt-proof" aria-live="polite"></div></aside></div></div>`;
  const rootEl = $('.dt-view', host), panel = $('.dt-proof',rootEl);
  let page = 0, facts = [];
  function source(i) {
    $('.dt-original', rootEl).innerHTML = showSource(facts[i]);
    $$('[data-source]', panel).forEach(b => b.setAttribute('aria-pressed', +b.dataset.source === i));
  }
  function select(index, linkNumber) {
    const item = pages[page].objects[index];
    const id = linkNumber ?? item?.links[0], link = links[id];
    $$('[data-object]',rootEl).forEach(b => b.setAttribute('aria-pressed', +b.dataset.object === index));
    $$('[data-result]',rootEl).forEach(b => b.setAttribute('aria-pressed', +b.dataset.result === id));
    facts = (link?.chain || []).map(k => nodes.get(k)).filter(n => n?.type === 'fact');
    panel.innerHTML = link || item ? proof(link,item,nodes,facts) : noData('本页没有可读取的文字对象。');
    source(0);
    $('.dt-right',rootEl).scrollTop = 0;
  }
  function render(index) {
    const target = where.get(links[index]?.native);
    if (target) page = target[0];
    const items = pages[page].objects;
    $('[data-counter]', rootEl).textContent = '第 ' + (page+1) + ' / ' + pages.length + ' 页';
    $('[data-page="-1"]',rootEl).disabled = page === 0;
    $('[data-page="1"]',rootEl).disabled = page === pages.length-1;
    $('.dt-art',rootEl).innerHTML = items.map((o,i) => o.box ? objectButton(o,i,links) : '').join('') ||
      noData('本页没有可定位的原生文字。');
    $('.dt-offboard',rootEl).innerHTML = items.some(o => !o.box)
      ? `<details open><summary>无独立页坐标的原生文字</summary>${items.map((o,i) => !o.box ? objectButton(o,i,links) : '').join('')}</details>` : '';
    $('.dt-links',rootEl).innerHTML = links.map((r,i) =>
      `<button type="button" data-result="${i}" data-kind="${e(r.status)}" title="${e(r.message)}">
        ${ic('link',13)}${e(cut(r.label || r.field,20))}　${e(cut(r.actual ?? r.location,28))}</button>`).join('');
    const first = items.findIndex(o => o.links.length);
    select(target?.[1] ?? (index == null ? (first < 0 ? 0 : first) : -1), index);
  }
  rootEl.addEventListener('click', event => {
    const b = event.target.closest('button');
    if (!b) return;
    const k = b.dataset;
    if ('another' in k) replace();
    if ('object' in k) {
      select(+k.object);
      if (matchMedia('(max-width:950px)').matches)
        $('.dt-right', rootEl).scrollIntoView({block:'start'});
    }
    if ('source' in k) {
      source(+k.source);
      $('.dt-original',rootEl).scrollIntoView({block:'nearest'});
    }
    if ('result' in k) render(+k.result);
    if ('page' in k) { page += +k.page; render(); }
  });
  render(links.length ? 0 : undefined);
}
