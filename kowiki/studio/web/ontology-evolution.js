// Render only the server's proposal, dependency diff, evidence and examiner's comparison.
import { B, area, btn, canEdit, check, date, e, fetchData, form, forms, handlers, hidden,
  modal, notice, pill, progress, space, update } from './build-base.js';
import { talkButton } from './talk.js';
import { address } from './decision-review.js';
import { sharedProposal } from './ontology-reference.js';

const states = { pending:'待复核', stale:'定义已变', merge:'已合入草稿', dismiss:'已拒绝',
  passed:'回放未发现退化', structural:'仅结构验证', blocked:'回放有阻塞' };
const ops = {add:'新增', modify:'修改', delete:'删除', merge:'合并', split:'拆分'};
const kinds = {object:'对象', property:'属性', relation:'关系', decision:'决策',
  function:'规则', action:'动作', question:'交付问题'};
const modes = {same:'自主取证与原查询一致',autonomous:'自主取证',fixed:'原查询对照',new:'新增结果'};
const judgments = {match:'一致', mismatch:'不一致', unknown:'待核', conditionalMatch:'有条件一致',
  conditionalMismatch:'有条件不一致', conflict:'原件冲突'};
const labels = {identity:'身份', label:'名称', description:'说明', role:'用途', type:'类型', unit:'单位',
  owner:'归属', start:'起点', target:'目标', reads:'读取', writes:'写入', outputs:'产出',
  functionKind:'类型', bindings:'逐句读写'};
const badge = status => pill(states[status], ['blocked','stale'].includes(status) ? 'amber' :
  ['merge','passed'].includes(status) ? 'green' : 'blue');

function row(v) {
  const titles = v.operations.slice(0,2).map(e).join('<br>');
  return `<div class="ev-row" data-ev="${e(v.status)}"><div><b>${titles}${v.operations.length>2 ? ' 等 '+v.operations.length+' 项' : ''}</b>
    <small>${e(v.source)} · ${v.count} 处依据</small></div>
    ${badge(v.status === 'pending' && v.replay ? v.replay.status : v.status)}
    ${btn('evolutionDetail','查看提案','eye','slim',v.id)}</div>`;
}

function changesTable(title, counts) {
  return `<table class="ev-counts"><caption>${title} · 按提案中的操作统计</caption>
    <thead><tr><th scope="col">类型</th>${Object.values(ops).map(op=>`<th scope="col">${op}</th>`).join('')}</tr></thead>
    <tbody>${Object.entries(counts).map(([kind,row])=>
      `<tr><th scope="row">${kinds[kind]}</th>${Object.keys(ops).map(op=>
        `<td>${row[op] ? `<b>${row[op]}</b>` : '0'}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}

export function evolutionPanel(s) {
  if (!s.evolution) return '';
  const {proposals,ready,scan,counts} = s.evolution;
  const pending = proposals.filter(v=>v.status==='pending');
  const other = proposals.filter(v=>v.status!=='pending');
  return `<section class="card pad ev-home" data-place="evolution"><div class="disc-title"><h2>本体演进 · ${pending.length} 组待复核</h2>
    ${ready ? talkButton('ontology', '和 DSH 谈本体', '', 'slim') : ''}
    ${ready && s.canStudyWithDsh ? btn('evolutionScan','复查已有知识','refresh','slim') : ''}</div>
    <p>学习时可提出新增、修改、删除、合并和拆分。复核前保留当前定义。${ready ? '' : '完成学习并处理待复核修改后，可在草稿回放。'}</p>
    ${scan ? `<small>上次复查　${date(scan.time)} · ${scan.passages} 处原文 · ${scan.count} 组提案</small>` : ''}
    ${pending.length ? changesTable('待复核',counts.pending) : ''}
    ${pending.map(row).join('')}
    ${other.length ? `<details><summary>已处理及需重新提议 · ${other.length}</summary>
      ${other.some(v=>v.status==='merge') ? changesTable('已合入',counts.merge) : ''}
      ${other.map(row).join('')}</details>` : ''}
  </section>`;
}

function quote(point, s) {
  const doc = s.docs[point.ref] || s.docs[s.growth.references?.[point.ref]];
  const where = point.location || point.where;
  const source = doc && point.kind!=='interview' ?
    btn('readQuote',doc.name+' · '+address(where),'file','slim plain',JSON.stringify([doc.id,where,point.offset||0])) :
    where?.startsWith('talk:') ? e('对话中的原话 · ' + point.by) :
    e([point.simulated?'模拟访谈':'访谈',point.trialOnly?'仅限本轮试验':'',point.by,where].filter(Boolean).join(' · '));
  return `<blockquote>${source}<p>${e(point.quote)}</p></blockquote>`;
}

function diff(change, name) {
  const describe = v => v ? Object.keys(labels).filter(k=>v[k]?.length)
    .map(k=>`<div><small>${labels[k]}</small> ${e(k==='bindings' ?
      v[k].map((p,i)=> (i+1)+' · '+p.reads.map(name).join('、')+' → '+p.writes.map(name).join('、')).join('；') :
      Array.isArray(v[k]) ? v[k].map(name).join('、') : name(v[k]))}</div>`).join('') : '—';
  return `<article><b>${ops[change.op]}${kinds[change.kind]}　${e(change.id)}</b>
    <div class="ev-diff"><div>${describe(change.before)}</div><div>${describe(change.after)}</div></div></article>`;
}

function migration(preview,name) {
  if (preview.blocked) return notice(preview.blocked,'amber');
  const impact = keys=>keys.map(name).join('、') || '无';
  const routes = Object.entries(preview.migrations);
  return `<h3>定义与依赖迁移</h3>
    <p>原有受影响决策　${e(impact(preview.affected.before))}<br>候选受影响决策　${e(impact(preview.affected.after))}</p>
    ${routes.map(([from,to])=>`<p class="ev-route">${e(name(from))} → ${e(to.length ? to.map(name).join('、') : '移出当前定义')}</p>`).join('')}
    <details open><summary>原定义与候选对照 · ${preview.changes.length} 项</summary>
      ${preview.changes.map(c=>diff(c,name)).join('')}</details>`;
}

function replayReport(data,name) {
  const report = data.replay;
  if (!report) return '';
  const score = v=>v ? Object.keys(judgments).filter(k=>v[k]).map(k=>judgments[k]+' '+v[k]).join('，') || '无' : '新增';
  return `<h3>回放验证　${badge(report.status)}</h3>
    ${!data.replayCurrent && !data.review ? notice('此回放已过期，请按当前版本重新回放。','amber') : ''}
    <p>${report.status==='structural' ? '没有关联决策，已核对结构和可执行定义，未验证业务效果。' :
      '对照学习使用的历史项目和约束。仅用于排查退化，仍需独立验收。'}</p>
    ${report.issues.map(v=>notice(v,'amber')).join('')}
    ${report.unsupported?.length ? notice('单值回放未覆盖的复合结果 · '+report.unsupported.map(name).join('、'),'amber') : ''}
    ${report.runs.map((r,i)=>`<details class="ev-run"><summary>${e(r.case || '历史项目')} · ${e(r.name)} ${e(r.element)} · ${modes[r.mode]} · ${r.compared} 个可比结果</summary>
      <p>历史结果　${e(score(r.before?.history))} → ${e(score(r.after.history))}<br>
      独立约束　${e(score(r.before?.constraints))} → ${e(score(r.after.constraints))}</p>
      ${Object.entries(r.tested).map(([key,fields])=>
        `<p>实测字段 · ${e(name(key))}<br>${e(fields.map(name).join('、') || '未取得可比结果')}</p>`).join('')}
      ${r.changes.map(c=>`<p>案例 ${c.case} · ${e(c.key)}　${judgments[c.before]||'新增'} → ${judgments[c.after]}
        <br>${e(c.old?.value ?? c.old?.status ?? c.old ?? '—')} → ${e(c.new?.value ?? c.new?.status ?? c.new ?? '—')}</p>`).join('')}
      ${r.gaps.map(v=>`<p>${e(v)}</p>`).join('')}<small>基准　${e(r.baseline)}</small>
      <div class="ev-cases">${btn('evolutionCases','逐案核对原文和作答','eye','slim',
        JSON.stringify([data.proposal.id,report.id,i+1]))}</div></details>`).join('')}
    <details><summary>版本与回放摘要</summary><p>原版　${e(report.before)}<br>候选　${e(report.after)}
    <br>回放　${e(report.id)}</p></details>`;
}

function casesPanel(data,s) {
  const source = location=>{
    const pos = location.indexOf('/');
    const doc = s.docs[s.growth.references?.[location.slice(0,pos)]];
    const where = location.slice(pos+1);
    return doc ? btn('readQuote',doc.name+' · '+address(where),'file','slim plain',JSON.stringify([doc.id,where,0]))
      : e(location);
  };
  const result = entry=>{
    if (!entry) return '新增';
    const v = entry.actual;
    return e([judgments[entry.status],v?.value ?? v?.status ?? v ?? '—',v?.condition].filter(x=>x!=='' && x!=null).join(' · '));
  };
  const limits = {sum:'合计',atMost:'上限',atLeast:'下限'};
  const line = (v,row)=>{
    const field = data.fields[v.key];
    const label = field ? v.key+' · '+field.label : limits[v.op]+' · '+v.terms.join(' + ');
    return `<blockquote><b>${e(label)}　${e(v.value)}${e(field?.unit)}</b>　${source(v.source || row.source)}
      <p>“${e(v.quote)}” ${e(v.why)}</p><div>原版　${result(v.previous)}<br>候选　${result(v)}</div></blockquote>`;
  };
  return data.cases.map((row,i)=>`<article><b>案例 ${i+1} · ${e(row.title)}</b>
    ${[...row.expected,...row.constraints].map(v=>line(v,row)).join('') || '<p>此范围无新增结果或关联约束。</p>'}
    </article>`).join('') || '<p>未取得可对照的案例。</p>';
}

function controls(data, s) {
  if (data.review) return `<h3>复核结论　${badge(data.review.outcome)}</h3>
    <p>${e(data.review.why)}</p><small>${e(data.review.by)} · ${date(data.review.time)}</small>`;
  if (!canEdit()) return '';
  const key = hidden('key', data.proposal.id);
  const replay = data.canReplay ? form('replayEvolution', key +
    check('authorized','允许 dsh Flash 对受影响的决策提取历史对照、自主取证回放，必要时复测原查询。独立验收件保持隔离。'),
    data.replay ? '重新回放' : '验证迁移并回放') : '';
  return replay + (data.preview.shared ? sharedProposal(data.proposal.id) : '') + (!data.canReplay && !data.preview.blocked ? notice(
    s.canStudyWithDsh ? '学习完成且无待处理修改后可回放。' : '启用 dsh Flash 后可回放。','amber') : '') +
    form('reviewEvolution', key + hidden('replay',data.replay?.id||'') +
      area('why','复核理由','','记录适用范围与复核依据',2,'required maxlength="900"') +
      check('confirmed',data.canMerge ? '已核对原文、迁移去向和验证范围。合入仅更新草稿，需重新试做和独立验收。' :
        '确认拒绝本组提案，保留当前定义。'),
      data.canMerge ? '整组合入草稿' : '拒绝提案',
      data.canMerge ? '<button class="btn" type="submit" value="dismiss">拒绝提案</button>' : '',
      `data-merge="${!!data.canMerge}"`);
}

async function show(key) {
  const s = space(), data = await fetchData('evolution',{key});
  if (s!==space()) return;
  const {proposal,names} = data;
  const name = key=>Object.hasOwn(names,key) ? names[key]+'（'+key+'）' : key;
  const forms = proposal.operations.map((r,i)=>`<article><b>${e(data.operations[i])}</b>
    ${r.from.length ? `<small>${e(r.from.join('、'))}</small>` : ''}
    <p>${e(r.why)}</p><p>复验预期　${e(r.test)}</p>${r.evidence.map(i=>quote(proposal.evidence[i-1],s)).join('')}
    ${Object.entries(r.routes || {}).map(([from,to])=>`<p class="ev-route">${e(name(from))} → ${e(r.to.find(t=>t.id===to)?.label || name(to))}</p>`).join('')}
    <details><summary>提案原始字段与去向</summary><pre>${e(JSON.stringify({to:r.to,routes:r.routes},null,2))}</pre></details></article>`);
  modal('本体演进提案', `<section class="ev-content">${forms.join('')}${migration(data.preview,name)}
    ${replayReport(data,name)}${controls(data,s)}</section>`, 'ev-dialog');
}

handlers({
  evolutionDetail: show,
  evolutionCases: async (arg,button)=>{
    const s = space(), [key,replay,run] = JSON.parse(arg);
    const data = await fetchData('evolutionCases',{key,replay,run});
    if (s===space() && button.isConnected) button.parentElement.innerHTML = casesPanel(data,s);
  },
  evolutionScan: ()=>modal('复查已有知识',form('proposeEvolution',
    notice('按当前定义重新检查全部可用的学习文字、输入表头、访谈答复和增量知识。每组提案都需单独回放和复核。') +
    check('authorized','允许 dsh Flash 读取这些学习材料和当前本体。'),'开始复查'),'small-dialog')
});
forms({
  proposeEvolution: data=>{
    progress('正在逐段核对原件与本体定义…');
    return update('proposeEvolution',data);
  },
  replayEvolution: data=>{
    progress('正在核对迁移并按相同历史输入回放…');
    return update('replayEvolution',data, async ()=>{ await B.go('knowledge'); await show(data.key); });
  },
  reviewEvolution: (data,f,submitter)=>update('reviewEvolution',{
    ...data,outcome:f.dataset.merge==='true' && submitter?.value!=='dismiss' ? 'merge' : 'dismiss'
  })
});
