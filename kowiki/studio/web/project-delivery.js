// Display the authorized evidence of a single project revision. Confirmation never changes the Agent.
import { U, act, active, btn, call, date, download, esc as e, form, ic, label, modal, op, pill, submit, tip } from './ui.js';
import { scopeReview, scopePanel, scopeAnswers } from './wiki-scope.js';
import { inputRows } from './input-upload.js';
import { withChatWait } from './harness-review.js';
import { offerPanel } from './case-offer.js';
import { conflictAnswers, conflictPanel, returnButtons, returnScope } from './office-return.js';

function status(s) {
  const d = s.projectDelivery;
  if (d?.current) return '已定稿 · ' + (d.final.office || 'r' + d.final.rev);
  if (d?.final) return '当前为工作稿，保留定稿 ' + (d.final.office || 'r' + d.final.rev);
  return '工作稿 · 仅本项目';
}

export function projectScope(s) {
  if (!s.wikiTrace && !s.projectDelivery) return '';
  const t = s.wikiTrace;
  const version = t ? ' · 知识 K' + t.version : '';
  return `<section class="project-scope"><div><b>${s.selection.trialRev ? '试做 · 未发布' : status(s)}</b>${version}</div>
    ${t?.mustReview ? '<p class="alert">知识维护者要求复核旧版，已保留历史稿。</p>' :
      t?.latest ? `<p>已有 K${t.latest}。本稿沿用 K${t.version}。</p>` : ''}
    ${t?.gap ? '<p class="alert">交付判断缺少可核实的依据，请查看查询与依据。</p>' : ''}
    ${!t?.gap && t?.reviews?.some(q => !q.confirmed) ? '<p class="alert">有适用范围待确认，' + (s.projectDelivery ? '请在定稿时核对。' : '请核对判断依据。') + '</p>' : ''}
    ${returnScope(s)}
    <div class="actions">${t ? btn('projectProof','查询与依据','book','slim') : ''}
      ${s.projectDelivery && s.model && !t?.mustReview ? btn('supplement','补证改稿','add','slim') : ''}
      ${returnButtons(s)}</div>
  </section>`;
}

export function finalButton(s) {
  const d = s.projectDelivery;
  if (!d) return '';
  return btn('finalReview', d.current ? '查看定稿' : '定稿', d.current ? 'lock' : 'check', 'slim');
}

function query(q, filter) {
  const hits = q.hits.filter(h => !filter || h.used.some(u => filter.has(u.id)));
  if (filter && !q.records.some(id => filter.has(id))) return '';
  return `<article class="proof-query">
    <h4>${ic('book',16)} “${e(q.query)}”</h4><p>${e(q.purpose)}</p>
    ${hits.length && q.status === 'unavailable' ? tip('部分引用的原文已不可查看。','warn') : ''}
    ${hits.map(h => `<div>${pill(h.building ? '构建与运行共用' : '运行时补查','blue')}
      <b>${e(h.name)} · ${e(h.edition)}</b>
      <small>${e(h.scope)} · ${e(h.location)} +${h.offset}${h.partial ? ' · 原文片段' : ''}</small>
      ${h.matched ? `<small>拆查线索 · 命中 ${e(h.matched.join('、'))} · 未覆盖 ${e(h.missing.join('、'))}</small>` : ''}
      <blockquote>${e(h.quote)}</blockquote>
      ${h.used.filter(u => !filter || filter.has(u.id)).map(u => `<p><b>${e(u.label)}</b>　${e(u.why)}</p>`).join('')
        || (h.matched ? '<small>本次查询只提供线索，须按命中词核实后再引用。</small>' :
          '<small>已查阅，未用于本稿判断。</small>')}</div>`).join('') ||
        tip(q.status === 'unavailable' ? '原文暂不可用或当前无权查看，请核实。' : '本次查询未命中原文，不能据此推定没有额外条件。','warn')}
    </article>`;
}

function fact(id, s) {
  const f = s.facts[id];
  if (!f) return '';
  const records = f.evidence || [];
  const quoted = records.some(r => r.quote);
  const calc = s.wikiTrace.calculations[id];
  return `<li class="${quoted ? 'proof-quote' : ''}"><div><b>${e(f.label)}</b>
    ${quoted ? '' : `<strong>${calc ? e(calc) + ' = ' : ''}${e(f.value ?? '待核')} ${e(f.unit || '')}</strong>`}</div>
    ${f.logic && !f.formula && !records.length ? `<p>${e(f.logic)}</p>` : ''}
    ${records.map(r => `${r.quote ? `<p>${e(r.quote)}</p>` : ''}<small>${e(r.name)} · ${e(r.location || r.address || '')}</small>`).join('')}
    </li>`;
}

async function currentEvidence() {
  // Quotes are always read under the viewer's current grants, even if the tab was left open.
  const s = await call('state');
  if (s.rev !== U.s.rev || s.id !== U.s.id) throw Error('修订已变化，请刷新后核对本稿。');
  return s;
}

async function projectProof(token) {
  const s = await currentEvidence();
  const t = s.wikiTrace;
  const target = token && s.trace[token];
  const filter = target ? new Set(target.path) : null;
  const rows = t.queries.map(q => query(q, filter)).join('');
  const checks = t.checks.filter(c => !filter || filter.has(c.id)).map(c => {
    const q = t.reviews?.find(r => r.record === c.id && r.fact === c.fact);
    const status = q ? (q.confirmed ? '已确认范围' : q.available ? '待确认范围' : '无法查证') : c.covered ? '有原文' : '待核';
    return `<p>${pill(status, q ? q.confirmed ? 'green' : 'amber' : c.covered ? 'green' : 'amber')}
      ${e(c.label)} · ${e(c.condition)}</p>${q ? scopeReview(q, t.queries) : ''}`;
  }).join('');
  const refs = filter && new Set(target.path.flatMap(k => (s.facts[k]?.evidence || []).map(row => row.ref)));
  const supplements = (s.projectDelivery?.supplements || []).map(v =>
    ({...v, refs: v.refs.filter(ref => !refs || refs.has(ref))})).filter(v => v.refs.length);
  modal(target ? '第 ' + target.page + ' 页 · ' + target.label : '本次知识查询与引用',
    `<div class="project-proof">
      <div class="proof-header">${e(s.name)} · r${s.rev}　${e(s.selection.agentName)} v${e(s.selection.version)}　${pill('K' + t.version,'blue')}</div>
      ${t.mustReview ? tip('维护者已要求复核旧版，原文仅用于查看历史判断。','warn') : ''}
      ${target ? `<h3>项目事实与计算</h3><ol class="proof-facts">${target.path.map(k => fact(k,s)).join('')}</ol>` : ''}
      ${supplements.map(v => `<p class="proof-receipt">${v.refs.map(ref => e(s.docs[ref]?.name || ref)).join('、')}
        · ${e(v.actor)} 于 ${e(date(v.time))} 补交 · ${v.inherited ? '原项目 ' : ''}r${v.rev} 采用</p>`).join('')}
      ${checks ? '<h3>必查条件</h3>' + checks : ''}
      <h3>${target ? '这个要素引用的条款' : '实际查阅的条款'}</h3>
      ${rows || '<p>没有可展示的引用记录。请核实该项是否需要补证。</p>'}
      <div class="actions end">${target ? btn('projectProof','查看本次全部查询','book','slim') : ''}
      ${btn('close','返回原稿','left','primary')}</div></div>`, 'project-proof-dialog');
}

function supplement() {
  const s = U.s;
  modal('补证改稿 · ' + s.name,
    `<form class="vform" data-form="projectSupplement">
      ${tip('只用于本项目。资料与说明交给 dsh Flash 改稿，预览并确认后才写入工作稿。')}
      ${label('补充事实', '<textarea name="facts" rows="4" maxlength="6000" placeholder="填写已核实的项目事实、来源和适用范围"></textarea>')}
      ${label('或补交证明文件', '<input type="file" name="evidence" multiple>')}
      ${label('改稿要求', '<textarea name="text" rows="2" required maxlength="2400">请按新增证据复核当前判断，同步更新摘要和明细，缺证据处保留待核。</textarea>')}
      <label class="proof-consent"><input type="checkbox" required name="authorizedFacts"> 我有权提供本次资料，同意在此项目内使用。</label>
      <div class="actions end">${btn('close','取消')}${submit('生成改稿提案')}</div>
    </form>`, 'small');
}

async function finalReview() {
  const s = U.s.wikiTrace?.reviews?.length ? await currentEvidence() : U.s, d = s.projectDelivery;
  const reviews = s.wikiTrace?.reviews || [];
  const confirm = `<form class="vform" data-form="confirmProject">
          ${conflictPanel(d.conflicts, '请在工作稿里改正并重新检查')}
          ${scopePanel(s.wikiTrace, true)}
          <p>确认后保存本次核对的 PPT。定稿不会提交反馈、追加案例或改动 Agent。</p>
          <label class="proof-consent"><input type="checkbox" name="checked" required> 已检查本稿内容和业务依据，同意将此修订定稿。</label>
          <div class="actions end">${btn('close','返回核对')}${submit('确认定稿')}</div></form>`;
  modal(d.current ? '已确认的定稿' : '核对本次定稿',
    `<section class="project-proof">
      <h3>${e(s.name)} · r${s.rev}</h3>
      <p>${e(s.selection.agentName)} v${e(s.selection.version)}${s.wikiTrace ? ' · K' + s.wikiTrace.version : ''} · ${s.pages.length} 页</p>
      ${d.final ? `<div class="proof-receipt">${e(d.final.actor)} 于 ${e(date(d.final.time))} 确认了${d.final.office ? '传回的 ' + e(d.final.office) : ' r' + d.final.rev}
         ${d.final.figures.map(f => `<p>${e(f.text)}<br>理由：${e(f.why)}</p>`).join('')}
         <div class="actions">${btn('finalDownload','下载定稿 PPT','download','primary')}
         ${d.returned?.done ? btn('officeReview','查看改动清单','eye') : ''}</div></div>` : ''}
      ${d.current ? offerPanel(s) : ''}
      ${d.returned?.waiting ? `<p class="alert">有一份传回的改稿还没核对。</p><div class="actions">${btn('officeReview','核对改稿','check')}</div>` : ''}
      ${d.current ? (d.disabled ? scopePanel(s.wikiTrace) : `<details><summary>改用系统里的工作稿定稿</summary>${confirm}</details>`) +
        '<p>定稿仅保存在本项目。继续编辑会产生新修订，已确认的文件仍可下载。</p>' :
        d.disabled ? tip(d.disabled, 'warn') + `<div class="actions">${btn('agentReview','查看成品检查','score')}
        ${s.model && !s.wikiTrace?.mustReview ? btn('supplement','补证改稿','add') : ''}</div>` : confirm}
    </section>`, reviews.length || d.conflicts.length ? 'project-proof-dialog' : 'small');
}

act({ projectProof, supplement, finalReview, finalDownload: () => download('finalPptx') });
form({
  projectSupplement: async (data, f) => {
    const files = [...f.elements.evidence.files];
    if (data.facts.trim()) files.push(new File([data.facts.trim()], '项目补证-r' + U.s.rev + '.txt', {type:'text/plain'}));
    if (!files.length) throw Error('请先填写事实或提供证明文件');
    const supplements = await inputRows(files);
    await withChatWait(op({kind:'chat', text:data.text, page:active().id, model:true,
      supplements, authorizedFacts:!!data.authorizedFacts}, '已生成改稿提案，请预览后确认', () => { U.sent = true; }));
  },
  confirmProject: async data => {
    const wikiDecisions = scopeAnswers(data);
    await op({kind:'finalize', checked:!!data.checked, figures:conflictAnswers(data), wikiDecisions}, '已保存定稿');
    await finalReview();
  },
});
