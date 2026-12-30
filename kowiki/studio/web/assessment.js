// Present the Agent's original question and reviewed changes. Only the host can apply and replay.
import {
  B, e, btn, canEdit, check, date, form, forms, handlers, hidden,
  area, modal, notice, pill, progress, small, space, update,
} from './build-base.js';
import { address } from './decision-review.js';

const record = key => (space().decisionReports || []).find(r => r.id === key);
const selected = key => (space().interviewNotes || []).filter(n => n.benchmark === key);
const thread = (key, i) => space().interviews?.find(t => t.benchmark === key && t.finding === i && t.state === 'open');
const label = {ask:'请专家判断', evidence:'需补资料', revise:'修订建议'};
const tone = {ask:'blue', evidence:'amber', revise:'green'};
const valueLabel = {fact:'事实', conditional:'条件值', unknown:'待核'};

export function auditTitle(item) {
  const count = space().assessmentQuestions?.filter(r => r.benchmark === item.id).length;
  return [item.previous && '复测对照', count && count + ' 项待访谈',
    item.proposal?.status === 'pending' && '待审修订', item.reflection?.state === 'failed' && '待重试']
    .filter(Boolean).join(' · ');
}

function response(key, index) {
  const own = thread(key, index);
  return own ? small('hDoraRead','继续对话',own.id,'chat') :
    btn('auditTalk','回应访谈','chat','slim primary', JSON.stringify([key,index]));
}

function ask(serialized) {
  const [key, i] = JSON.parse(serialized), r = record(key);
  const own = thread(key,i);
  if (own) return B.handlers.hDoraRead(own.id);
  const issue = r.reflection.findings[i];
  modal('评测发起的 DORA 访谈', form('hInterview',
    hidden('focus','decision-' + r.decision) + hidden('benchmark', key) + hidden('finding', i) +
    `<h3>${e(r.element || r.name)}</h3><p>${e(issue.question)}</p>
      <small>进入后可继续对话。允许 dsh Flash 根据当前决策、评测分歧、已确认纪要和你的回答追问。
      只有确认的纪要会交给团队。</small>`, '进入访谈'), 'small-dialog');
}

function citations(finding, report, audit) {
  if (!audit) return '';
  return `<details class="bench-proof"><summary>核查依据 · ${finding.refs.length}</summary>
    ${finding.refs.map(ref => {
      const q = audit.queries[ref] || audit.verified[ref];
      if (q?.error) return `<div>${e(ref)}　${e(q.error)}</div>`;
      if (q) return `<details><summary>${e(ref)} · ${e(q.purpose || q.id)}</summary>
        <small>${q.truncated || q.count > q.rows?.length ? '以下仅为节选' : '本次可见结果'}</small>
        <pre>${e([q.sql || JSON.stringify(q.source || q.request), q.columns?.join('　'),
          ...(q.rows || []).map(line => line.map(cell => cell && typeof cell === 'object'
            ? JSON.stringify(cell) : cell).join('　'))].join('\n'))}</pre></details>`;
      const d = audit.definition;
      const v = d.inputs[ref] || d.logic[ref];
      if (v) return `<div><b>${e(ref)}</b>　${e(v.text || v.object + '.' + v.property)}
        ${v.sources.map(x => `<small>${e(x.location || x.by)}　${e(x.quote)}</small>`).join('')}</div>`;
      const pages = report.cases.filter(r => r.scope === ref).map(r => address(r.source.split('/').slice(1).join('/')));
      return `<div>${e(ref)}　${e(report.outputs[ref]?.label || audit.notes[ref]?.answer || pages.join('、'))}</div>`;
    }).join('')}</details>`;
}

function note(row) {
  const own = space().interviews?.some(t=>t.id === row.thread);
  return `<div class="ar-note"><b>${row.simulated ? '模拟访谈' : '已确认纪要'} · ${e(row.by)} · ${date(row.time)}</b>
    <p>${e(row.answer)}</p>${own ? small('hDoraRead','回看我的访谈',row.thread,'chat') : ''}</div>`;
}

function findings(item, report, audit, readonly = false) {
  const review = item.reflection, notes = selected(item.id);
  const explain = text => e(text.replace(/\b[OC]\d+\b/g, key =>
    report.outputs[key]?.label || report.cases.filter(c => c.scope === key)
      .map(c => address(c.source.split('/').slice(1).join('/'))).join('、') || key));
  const list = review.findings.map((v,i) => {
    const answered = notes.filter(n => n.findingIndex === i);
    return `<details class="ar-entry" ${v.kind === 'ask' && !readonly ? 'open' : ''}>
      <summary>${pill(answered.length ? '已确认纪要' : label[v.kind],answered.length ? 'green' : tone[v.kind])}
        <b>${explain(v.title)}</b></summary>
      <p>${explain(v.why)}</p><p><strong>影响　</strong>${explain(v.impact)}</p>
      ${v.kind === 'ask' ? `<div class="ar-question">${e(v.question)}
        ${readonly || !space().canConverse ? '' : response(item.id,i)}</div>` : ''}
      ${answered.map(note).join('')}<p><strong>建议　</strong>${explain(v.next)}</p>
      ${citations(v,report,audit)}</details>`;
  });
  const ordered = ['ask','evidence','revise'].flatMap(kind =>
    list.filter((_, i) => review.findings[i].kind === kind));
  return `<details class="ar-notes"><summary>查看 Agent 复盘原文</summary><p>${e(review.summary)}</p></details>
    ${ordered.join('')}`;
}

function revisionSources(row, sources, report, audit) {
  if (!row.basis?.length) return '';
  return `<details class="ar-notes ar-sources"><summary>修改依据 · ${row.basis.length} 条</summary>
    ${row.basis.map(ref => {
      const src = sources?.[ref];
      if (!src) return '<p>未找到对应依据，请重新核对修订。</p>';
      const caption = src.kind === 'interview'
        ? [src.simulated ? '模拟访谈' : '已确认纪要',src.by,date(src.time)].join(' · ') : 'Agent 复盘建议';
      return `<div class="ar-note"><b>${e(caption)}</b><p>${e(src.quote)}</p>${
        src.refs?.length ? citations(src,report,audit) : ''}</div>`;
    }).join('')}</details>`;
}

function revision(edit, sources, report, audit) {
  return `<div class="ar-patch">
    ${edit.feedback ? `<p><strong>复核意见　</strong>${e(edit.feedback)}</p>` : ''}
    <p>${e(edit.summary)}</p>
    ${edit.simulated ? notice('含模拟判断，仅用于候选验证，不能用于发布。','amber') : ''}
    ${edit.unusedNotes?.length ? notice('有 ' + edit.unusedNotes.length +
      ' 份确认纪要尚未被修订引用。请核对原因，必要时退回修订。','amber') +
      `<details><summary>查看未引用的纪要</summary>${edit.unusedNotes.map(v=>`<p>${e(v)}</p>`).join('')}</details>` : ''}
    ${edit.preview.map(v => `<article><div class="ar-heading">${pill(v.kind,'blue')}<b>${e(v.title)}</b>${v.unit ? ' · ' + e(v.unit) : ''}</div>
      ${v.before ? `<div class="ar-old"><b>原来</b>${e(v.before)}</div>` : ''}
      <div class="ar-new"><b>修订</b>${e(v.after)}</div>
      ${v.priorReads || v.priorWrites ? `<details><summary>原来的属性关联</summary>
        <small>读取　${e(v.priorReads?.join('、') || '未指定')}</small>
        <small>写入　${e(v.priorWrites?.join('、') || '未指定')}</small></details>` : ''}
      ${v.reads?.length ? `<small>读取　${e(v.reads.join('、'))}</small>` : ''}
      ${v.writes?.length ? `<small>写入　${e(v.writes.join('、'))}</small>` : ''}
      ${revisionSources(v,sources,report,audit)}</article>`).join('')}
    ${edit.pending.length ? `<h4>仍待核实</h4>${edit.pending.map(v => `<p>${e(v)}</p>`).join('')}` : ''}
    <p>按原基准复测 ${edit.references.length} 组评测。${edit.uncovered.length ?
      '下列关联决策缺少可复测的现行基准　' + e(edit.uncovered.join('、')) : ''}</p></div>`;
}

function reviewForm(item, sources, report, audit) {
  if (!canEdit()) return '';
  const p = item.proposal;
  const options = item.reflection.findings.map((v,i) => v.kind === 'revise'
    ? check('use' + i, v.title, false) : '').join('');
  const notes = selected(item.id);
  if (!options && !notes.length) return '';
  const action = btn('auditPrepare',p?.status === 'pending' ? '重新整理修订' : '整理修订建议',
    'edit','slim', item.id);
  if (!p || p.status !== 'pending') return `${p?.reason ? notice('已退回 · ' + p.reason,'amber') : ''}
    <div class="ar-line"><span>${notes.length} 份已确认纪要 · 建议需另行核对</span>${action}</div>`;
  return `<section class="ar-approval"><div class="ar-line"><h3>待审修订 · ${p.preview.length} 处</h3>${action}</div>
    ${revision(p,sources,report,audit)}
    ${p.stale ? notice('依据已变化，请重新整理。','amber') :
      form('auditAccept',hidden('key',item.id) + hidden('proposal',p.id) +
        check('confirmed','我已核对修改及其影响，同意仅合入当前草稿。') +
        check('authorized','允许 dsh Flash 用相同历史输入和固定基准重新回放并复盘。全部待核时可再补查一轮。'),
      '确认修改并复测', small('auditReject','退回修订',item.id))}
    </section>`;
}

export function reflectionPanel(item, report, audit, sources) {
  const review = item.reflection;
  if (!review || review.state !== 'ready') return `<div class="ar-line">
    <span>${e(review?.summary || '这份评测还没有复盘。')}</span>
    ${canEdit() && review?.state !== 'empty' ? small('auditReflect','让 Agent 复盘',item.id,'spark') : ''}</div>`;
  const count = Object.keys(audit.verified).length;
  const missed = Object.keys(audit.failed).length;
  const known = Object.values(audit.notes || {});
  const status = {supported:'有改善证据',remains:'仍存在',open:'尚无法验证'};
  return `<section class="ar-wrap"><div class="ar-line"><h3>Agent 复盘 · ${review.findings.length} 项</h3>
    <small>补查成功 ${count} 项　未取得结果 ${missed} 项</small></div>
    ${audit.recheck ? `<details class="ar-entry"><summary><b>原问题复核 · ${Object.keys(audit.recheck).length} 项</b></summary>
      <small>由 Agent 逐项说明复测表现，仅供复核。</small>
      ${Object.entries(audit.recheck).map(([key,v])=> `<article>
        ${pill(status[v.state],v.state === 'supported' ? 'green' : 'amber')}
        <b> ${e(audit.priorIssues[key].title)}</b><p>${e(v.why)}</p>${citations(v,report,audit)}
      </article>`).join('')}</details>` : ''}
    ${missed ? `<details class="ar-notes"><summary>未完成的查询</summary>${Object.entries(audit.failed).map(([id,reason]) =>
      `<p>${e(audit.plan.queries.find(v=>v.id===id)?.purpose || id)}　${e(reason)}</p>`).join('')}</details>` : ''}
    ${known.length && review.findings.some(v => v.kind === 'ask')
      ? `<details class="ar-notes ar-prior"><summary>复盘时已有的纪要 · ${known.length} 份</summary>
        <small>回应前可对照已有结论，补充新证据或澄清适用条件。</small>
        ${known.map(n => `<div class="ar-note"><b>${n.simulated ? '模拟访谈' : '已确认纪要'}</b><p>${e(n.answer)}</p></div>`).join('')}
        </details>` : ''}
    ${findings(item, report, audit)}
    ${item.evolution ? small('evolutionDetail','查看纪要产生的本体提案',item.evolution,'graph') : ''}
    ${reviewForm(item,sources,report,audit)}</section>`;
}

export function comparisonPanel(item, comparison, counts, example, report) {
  if (!comparison) return '';
  const prior = comparison.prior, original = record(comparison.proposal.references[0]);
  const scopes = Object.keys(prior.answers);
  const present = row => `<span class="ar-state">${valueLabel[row.status]}</span> ${e(row.value ?? '—')}
    ${row.condition ? `<small>${e(row.condition)}</small>` : ''}`;
  return `<section class="ar-wrap ar-compare"><div class="ar-line"><h3>同一基准 · 修订前后</h3>
    ${pill(comparison.proposal.simulated ? '模拟复测' : '草稿复测','blue')}</div>
    <div class="ar-score"><div><b>修订前 · 自主取证</b>${counts(prior)}</div><div><b>修订后 · 自主取证</b>${counts(report)}</div></div>
    <small>只对照同一份输入与原始基准。数值、证据状态或成立条件有变化的结果按条件各列一次。未自动判定问题已解决。</small>
    ${comparison.unlinked?.length ? notice('这些结果在修订后失去了原有判断依据，请复核　' +
      comparison.unlinked.join('、'),'amber') : ''}
    <details class="ar-entry"><summary><b>结果变化 · ${comparison.changed.length} 项</b></summary>
      ${scopes.map(scope => {
        const rows = comparison.changed.filter(d => d.scope === scope);
        const where = prior.cases.filter(c => c.scope === scope).map(r => address(r.source.split('/').slice(1).join('/'))).join('、');
        return rows.length ? `<details class="ar-scope"><summary>${e(where)} · ${e(prior.cases.find(c=>c.scope===scope).condition)}
          <span>${rows.length} 项</span></summary>
          <table><thead><tr><th>结果</th><th>修订前</th><th>修订后</th></tr></thead>
            <tbody>${rows.map(d=>`<tr><td>${e(d.label)}</td><td>${present(d.before)}</td><td>${present(d.after)}</td></tr>`).join('')}</tbody>
          </table></details>` : '';
      }).join('')}</details>
    ${original ? `<details class="ar-entry"><summary><b>原始复盘与访谈</b></summary>
      ${findings(original, comparison.origin || prior, comparison.audit,true)}</details>` : ''}
    <details class="ar-entry"><summary><b>已确认的修订 · ${comparison.proposal.preview.length} 处</b></summary>
      ${revision(comparison.proposal,comparison.sources,comparison.origin || prior,comparison.audit)}</details>
    ${comparison.control ? `<div class="ar-control"><b>修订后 · 固定原取证</b>
      <p>重跑原查询并校验结果后，仅让修订版重新判断。用于排查取数差异，单独保留自主试答。</p>
      ${counts(comparison.control.run)}
      <details><summary>逐项查看固定取证对照</summary>
        ${comparison.control.run.cases.map(row=>example(comparison.control.run,row,1)).join('')}</details></div>`
      : canEdit() ? small('auditControl','固定原取证再对照',item.id,'refresh') : ''}
    <small>基准　${e(comparison.baseline)}</small></section>`;
}

export function registerAssessment(openReport) {
  const reload = async (key) => {
    await B.go(B.step, true);
    await openReport(key);
  };
  handlers({
    auditTalk:ask,
    auditSupplement(key) {
      modal('重试补查',form('auditSupplement',hidden('key',key) +
        check('authorized','允许 dsh Flash 只用本次输入及先前的取证再次核查。'),'重试补查'),'small-dialog');
    },
    auditControl(key) {
      modal('固定原取证再对照',form('auditControl',hidden('key',key) +
        notice('保留自主复测。单独重跑修订前的只读查询，逐条校验取证结果后，仅让当前版本重新做判断。') +
        check('authorized','允许 dsh Flash 使用相同输入和原查询结果，另存一份对照。'),
      '开始对照'),'small-dialog');
    },
    auditPrepare(key) {
      const item = record(key);
      const choices = item.reflection.findings.map((v,i) => v.kind === 'revise'
        ? check('use' + i, v.title + '　' + v.next, false) : '').join('');
      modal('整理修订建议',form('auditPrepare',hidden('key',key) +
        selected(key).map(note).join('') + (choices ? '<h3>选择有依据的建议</h3>' + choices : '') +
        check('authorized','允许 dsh Flash 读取以上确认纪要、选中的建议、当前定义和输入表头，生成修订草案。涉及本体迁移的提案需单独回放和复核。'),
      '生成待审修订'),'bk-dialog');
    },
    auditReflect(key) {
      modal('复盘已有评测',form('auditReflect',hidden('key',key) +
        check('authorized','允许 dsh Flash 复核评测记录、定义、依据与相关纪要，并按需只读补查本项目输入。'),
      '开始复盘'),'small-dialog');
    },
    auditReject(key) {
      modal('退回修订',form('auditReject', hidden('key', key) + hidden('proposal',record(key).proposal.id) +
        area('reason','哪些内容需要重新核对？','','意见会用于下一次整理。',4,'required maxlength="1000"'),
        '保留意见并退回'),'small-dialog');
    },
  });
  forms({
    auditSupplement:data=> update('decisionSupplement',data,()=>reload(data.key)),
    auditControl:data=> {
      progress('正在重新执行原查询并核对取证结果…');
      return update('decisionControl',data,()=>reload(data.key));
    },
    auditReject:data=> update('decisionReject', data,()=>reload(data.key)),
    auditReflect:({key,authorized}) => {
      progress('Agent 正在核查原试答和证据…');
      return update('decisionReflect',{key,authorized},()=>reload(key));
    },
    auditPrepare(data) {
      const {key,authorized} = data;
      const refs = record(key).reflection.findings.flatMap((_,i) => data['use' + i] ? [i] : []);
      if (!refs.length && !selected(key).length) throw Error('请先确认访谈纪要或勾选一条有依据的建议。');
      progress('正在整理属性、判断和动作的修改建议…');
      return update('decisionPropose',{key,authorized,selected:refs},()=>reload(key));
    },
    auditAccept(data) {
      progress('正在用原输入和冻结的基准复测，并核查新的分歧…');
      return update('decisionAccept',data,()=>reload(record(data.key).proposal.results[0]));
    },
  });
}
