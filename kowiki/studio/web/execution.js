// A read-only view shared by the authoring desk and project report.
import { esc as e, cut, display, opts, ic, sourceBadge } from './ui.js';

const states = {missing:'未执行', pending:'待核', proposed:'条件结论', outside:'不适用'};
const verdicts = {same:'未见差异', different:'发现差异', review:'需复核', missing:'缺对应页',
  extra:'新增页', unpaired:'未配对', unmeasured:'视觉未测'};
const value = v => e(display(v));
export const marker = (v, label) => `<span class="xr-tag xr-${e(v)}">${e(label)}</span>`;
export const chip = k => marker(k,states[k] || k);
const inputs = {input:'原始值',mapping:'资料查询',formula:'核算',calculation:'核算',decision:'上游判断',proposal:'归纳'};
const note = v => `<p class="xr-note">${e(v)}</p>`;
const refs = (numbers, enabled) => numbers.map(n=> enabled?
  `<button type="button" class="xr-ref" data-xr-page="${e(n)}">P${e(n)}</button>`:`<span class="xr-ref">P${e(n)}</span>`).join(' ');
export const semantic = p => marker(p.semantic, verdicts[p.semantic] || '视觉未测');

export function findings(p) {
  const m=p.multimodal;
  const checks=(p.localChecks || []).map(x=>`<div class="xr-warn">${e(x.reason)}${(x.changes || []).map(q=>
    `<p>${e(q.before)}　→　${e(q.after)}</p>`).join('')}</div>`).join('');
  const reading=(v,title)=>`<div class="xr-read"><div class="xr-line"><b>${e(title)}</b>${marker(v.verdict,verdicts[v.verdict])}</div>
    ${v.reference||v.actual?`<div class="xr-pair"><p><small>原件</small>${e(v.reference)}</p><p><small>试做</small>${e(v.actual)}</p></div>`:''}
    ${v.reason?note(v.reason):''}</div>`;
  return `<div class="xr-verdict"><div class="xr-line"><h3>页面语义</h3>${semantic(p)}
    <small>${e(m?.model?.model || '')}</small></div>
    ${checks}${checks&&m?.whole?.verdict==='same'?note('整页模型未识别上述结构差异，请直接核对原件和试做稿。'):''}
    ${m?.detail ? reading(m.detail,'局部独立读取') : ''}
    ${m?.whole ? reading(m.whole,'整页判读') : m?.observation ? note(m.observation)
      : note(!p.actual?'缺少对应成品，不能做双图判读。':!p.gold?'没有配对原件。':'没有完成多模态判读。')}
    </div>`;
}

const source = (v,sourceButton) => {
  const location = [v.name, v.location, v.columns?.length ? '列 '+v.columns.join('、') : ''].filter(Boolean).join(' · ');
  return `<div class="xr-source">${v.ref ? sourceBadge(v.sourceTag) : ''}${sourceButton?.(v,location) || e(location)}
    ${v.quote ? `<p>${e(v.quote)}</p>` : ''}</div>`;
};

export function querySample(s, open=false) {
  if (!s?.rows?.length) return '';
  const columns=s?.columns || [];
  return `<details ${open?'open':''}><summary>${s.partial?'查看摘录（非全量）':'查看取值'}</summary>
    <div class="xr-over"><table class="xr-sample"><thead><tr>${columns.map(c=>`<th>${e(c)}</th>`).join('')}</tr></thead>
    <tbody>${s.rows.map(r=>`<tr>${r.map(c=>`<td>${value(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details>`;
}

function evidenceInput(x, hooks) {
  const origin=x.sources?.filter(Boolean).join('、');
  return `<div class="xr-input"><b>${e(x.label)}</b>　${value(x.value)}${x.pending?' · 待核':''}
    <small>${(x.sourceTags || []).map(sourceBadge).join('')}${e([inputs[x.kind]||'引用记录',origin].filter(Boolean).join(' · '))}</small>
    ${x.decision&&hooks.decision?`<button type="button" class="xr-link" data-upstream="${e(x.decision)}" data-record="${e(x.key)}">查看上游判断</button>`:''}
    ${querySample(x.sample)}</div>`;
}

function example(d, row, hooks) {
  const keys=Object.entries(row.results);
  return `<section class="xr-case"><div class="xr-line">${chip(row.status)}<strong>${e(row.scope)}</strong>
    ${row.targets.length ? marker('scope',row.targets.length+' 个实例或组') : marker('neutral','未绑定单项或组')}
    ${refs(row.pages,hooks.page)}</div>
    ${row.targets.map(t=>hooks.target?.(t)||'').join('')}
    <div class="xr-triplet"><div><h4>实际输入</h4>${row.inputs.map(x=>evidenceInput(x,hooks)).join('') || note('没有引用可追溯的输入')}
      ${row.evidenceCount ? `<details><summary>查看来源 · ${row.evidenceCount}</summary>
        ${row.evidence.map(v=>`<p>${v.direct?'直接':'上游'} · ${e(v.label)}${v.complete===false?'（截取）':''}</p>`+source(v,hooks.source)).join('')}
        ${row.evidenceCount>row.evidence.length?note('此处仅显示前 '+row.evidence.length+' 个来源。'):''}</details>`:''}</div>
     <div><h4>本次判断逻辑</h4><p>${e(row.logic || '没有记录判断依据')}</p>
       ${row.effect && row.effect!==row.outcome?`<h4>对交付的影响</h4><p>${e(row.effect)}</p>`:''}
       ${row.indirect.length ? `<p>下游引用　${refs(row.indirect,hooks.page)}</p>` : ''}</div>
     <div><h4>本次输出</h4><p>${value(row.outcome)}</p>${keys.map(([k,v])=>
        `<div class="xr-field"><span>${e(d.results[k]||k)}</span><b>${value(v)}</b></div>`).join('') || note('未登记结构化结果值。')}</div>
    </div></section>`;
}

function detail(d,hooks) {
  const i=Math.max(0,d.cases.findIndex(x=>x.key===hooks.record||x.pages.includes(hooks.number)));
  const label=(c,n)=>`${n+1}. ${c.pages.length?'直接引用 P'+c.pages.join('、P'):'无直接引用'} · ${c.scope||''} · ${cut(c.outcome||'',55)}`;
  return `<div class="xr-detail">
    <div class="xr-line"><b>${e(d.label)}</b>${hooks.tools?.(d) || ''}</div>
    <div class="xr-chips">${d.elements.map(q=>marker(q.listed?'scope':'neutral',q.group+' · '+q.name)).join('')}</div>
    ${d.cases.length>1?`<label class="xr-switch">共 ${d.cases.length} 条判断，按适用范围和实际引用页查看
       <select aria-label="选择判断记录" data-case-switch>${opts(d.cases.map((c,n)=>[String(n),label(c,n)]),String(i))}</select></label>`:''}
    <div data-case-panel>${d.cases.length?example(d,d.cases[i],hooks):note('本次没有该决策的执行记录。以下为版本定义，仅供核对。')}</div>
    <details class="xr-definitions"><summary>定义与学习依据 · ${d.reads.length} 个输入属性 · ${d.basis.length} 条逻辑来源</summary>
      <div class="xr-triplet"><div><h4>声明读取</h4>${d.reads.map(r=>`<details><summary>${e(r.name)}</summary>
        ${r.sources.map(v=>source(v,hooks.source)).join('')||note('无已关联的来源')}</details>`).join('')}</div>
        <div><h4>判断意图</h4><p>${e(d.goal)}</p>${d.basis.map(v=>source(v,hooks.source)).join('')}
          ${d.actionSources?.length ? '<h4>动作修订依据</h4>' + d.actionSources.map(v=>source(v,hooks.source)).join('') : ''}</div>
        <div><h4>声明的结果</h4>${d.elements.map(q=>`<p><b>${e(q.name)}</b><br>${e(q.fields.map(k=>d.results[k]||k).join('、')||'未绑定结果字段')}</p>`).join('')}</div>
      </div></details></div>`;
}

function decisionRow(d, i, hooks, open) {
  const row=d.cases[0];
  const inputs=[...new Set(d.cases.flatMap(x=>x.evidence.map(v=>v.name)).filter(Boolean))];
  const badges = list => [...new Set(list.filter(v=>v.ref).map(v=>v.sourceTag))].map(sourceBadge).join('');
  const origin = badges(d.cases.flatMap(x=>x.evidence));
  const basis = badges([...d.basis, ...(d.actionSources || [])]);
  const line=(a,b='')=>`<span class="xr-clamp" title="${e(a)}">${e(a||'—')}</span>${b?`<small>${e(b)}</small>`:''}`;
  const pages=d.pages.length?('P'+d.pages.slice(0,4).join('、P')+(d.pages.length>4?' 等':'')):d.indirect.length?'仅下游引用':'无直接引用';
  return `<tr class="xr-row" data-key="${e(d.key)}" aria-expanded="${open}">
    <td><button class="xr-key" type="button">${ic(open?'down':'right',14)}<span>${e(d.label)}</span></button>
      <small>${e(cut(d.elements.map(x=>x.name).join(' · '),45))}</small></td>
    <td>${chip(d.status)}${d.cases.length>1?`<small>${d.cases.length} 条判断</small>`:''}
      ${d.cases.length&&Object.keys(d.results).length?`<small>已填 ${d.reported?.length||0} / ${Object.keys(d.results).length} 字段</small>`:''}</td>
    <td>${origin}${line(inputs.join('、'),row?row.inputs.length+' 项直接输入':'')}</td>
    <td>${basis ? '<small>定义依据　' + basis + '</small>' : ''}${line(row?.logic,d.cases.length>1?'展示一条判断，展开可切换范围':'')}</td><td>${line(row?.outcome,row?pages:'')}</td></tr>
    ${open?`<tr class="xr-expand"><td colspan="5">${detail(d,hooks)}</td></tr>`:''}`;
}

function elementRows(data, filter, term, selected, hooks) {
  const c=data.catalog;
  const rows=(filter==='more'?c.additional:filter==='unknown'?c.unresolved:c.listed)
    .filter(q=>filter!=='gap'||!q.decisions.length)
    .filter(q=>[q.group,q.name,...q.decisions.map(k=>data.decisions.find(d=>d.key===k)?.label)].join(' ').toLowerCase().includes(term));
  return `<table class="xr-elements"><thead><tr><th>要素分组</th><th>要素</th><th>直接回答的决策</th><th>本次结果</th></tr></thead><tbody>${rows.map(q=>{
    const decisions=data.decisions.filter(d=>q.decisions.includes(d.key));
    return `<tr><td>${e(q.group)}</td><td><b>${e(q.name)}</b>${q.sources?.map(x=>`<small>${sourceBadge(x.sourceTag)}${hooks.source?.(x,x.location)||e(x.location)}</small>`).join('')}</td>
      <td>${decisions.map(d=>`<button class="xr-link" data-jump="${e(d.key)}">${e(d.label)} ${ic('arrow',13)}</button>`).join('')||marker('pending','未关联决策')}</td>
      <td>${decisions.map(d=>{
        const item=q.answers?.find(x=>x.decision===d.key);
        return `<div>${chip(d.status)} ${item?.values.length ? item.values.map(x=>`<p>${d.cases.length>1?`<button class="xr-link" data-jump="${e(d.key)}" data-record="${e(x.case)}">${e(d.cases.find(c=>c.key===x.case)?.scope||'查看判断')}</button><br>`:''}${e(d.results[x.field]||x.field)}　${value(x.value)}</p>`).join('')
           : d.cases.length ? '没有对应的结果值' : ''}</div>`;
      }).join('')||'待确认取值方式'}</td></tr>`;
  }).join('')}</tbody></table>${rows.length?'':note('当前筛选没有记录')}`;
}

export function mountDecisions(root,data,hooks={},initial='') {
  const c=data.catalog, counts=data.counts;
  let view='all', term='', selected=initial;
  const catalog=!!(c.total || c.additional.length || c.unresolved.length || c.unsupported.length);
  root.innerHTML=`<div class="xr-line xr-controls"><select aria-label="查看决策或要素" data-layout>${opts([['all','按决策 · '+counts.total],
     ...(catalog?[['elements','按要素表 · '+c.total],['gap','未关联决策 · '+(c.total-c.mapped)],['more','表外补充 · '+c.additional.length]]:[]),
     ...(c.unresolved.length?[['unknown','已声明，未核原表 · '+c.unresolved.length]]:[])],view)}</select>
    <select data-filter aria-label="按执行状态筛选">${opts([['','所有状态'],...Object.entries(states).map(([k,t])=>[k,t+' · '+(counts[k]||0)])],'')}</select>
    <input type="search" aria-label="搜索决策或要素" placeholder="搜索要素、决策或结论"><span class="xr-note">展开任一行查看依据与结果</span></div>
    <div class="xr-summary"></div><div class="xr-over" data-list></div>`;
  const mode=root.querySelector('[data-layout]'), filter=root.querySelector('[data-filter]'), field=root.querySelector('input');
  const list=root.querySelector('[data-list]');
  function draw(){
    view=mode.value;
    filter.hidden=view!=='all';
    root.querySelector('.xr-summary').innerHTML=view==='all' ?
      `<b>${counts.recorded} / ${counts.total} 项已记录</b>　${counts.pending||0} 项待核　${counts.displayed} 项被成品直接引用　${counts.withValues||0} 项填入结果字段　${counts.targeted} 项有明确实例或组　<span>已记录不代表通过</span>` :
      `<b>已关联 ${c.mapped} / ${c.total} 项</b>　${c.total-c.mapped} 项未直接关联　${c.withValues||0} 项有结果字段值　<span>同名要素按分组区分，表外补充单列</span>
        ${c.unsupported.length?note('尚未识别清单格式，数量不计入统计 · '+c.unsupported.join('、')):''}`;
    const found=data.decisions.filter(d=>(!filter.value||filter.value===d.status)&&
      [d.label,d.goal,...d.elements.map(q=>q.group+q.name),...d.cases.map(x=>x.outcome)].join(' ').toLowerCase().includes(term));
    list.innerHTML=view==='all' ? `<table class="xr-decisions"><thead><tr><th>决策与要素</th><th>执行状态</th><th>输入来源</th><th>判断逻辑</th><th>输出与去向</th></tr></thead>
      <tbody>${found.map((d,i)=>decisionRow(d,i,hooks,d.key===selected)).join('')}</tbody></table>${found.length?'':note('当前筛选没有记录')}` :
      elementRows(data,view,term,selected,hooks);
  }
  mode.onchange=filter.onchange=draw;
  list.onchange=ev=>{
    if(!ev.target.matches('[data-case-switch]'))return;
    const d=data.decisions.find(v=>v.key===selected);
    if(d)list.querySelector('[data-case-panel]').innerHTML=example(d,d.cases[+ev.target.value],hooks);
  };
  field.oninput=()=>{term=field.value.trim().toLowerCase();draw();};
  list.onclick=ev=>{
    const btn=ev.target.closest('[data-xr-page],[data-jump],tr[data-key]');
    if(!btn)return;
    if(btn.dataset.xrPage)return hooks.page?.(+btn.dataset.xrPage);
    if(btn.dataset.jump){
      hooks={...hooks,record:btn.dataset.record,number:undefined};
      mode.value='all';term=field.value=filter.value='';selected=btn.dataset.jump;
    }
    else selected=selected===btn.dataset.key?'':btn.dataset.key;
    draw();
    list.querySelector('[aria-expanded=true]')?.scrollIntoView({block:'nearest'});
  };
  draw();
  if(selected)list.querySelector('[aria-expanded=true]')?.scrollIntoView({block:'nearest'});
}
