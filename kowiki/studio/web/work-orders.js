import { sourceFunction } from './definitions.js';
import {
  U,
  call,
  esc as e,
  cut,
  btn,
  opts,
  tabbar,
  pill,
  tip,
  act,
  form,
  modal,
  op,
  submit,
  label,
  display,
  empty,
  close,
} from './ui.js';
import { sourceReview, capabilityInfo, caseReview, caseResult, pageUse, exampleUsage } from './requirements.js';

const entries = () => Object.entries(U.s.facts || {}).filter(([, v]) => v.judgment);
const bindings = () => U.s.selection?.capabilities || {};
const linked = (key) => U.s.capabilities?.some((c) => bindings()[c.capability]?.question === key);
const tabs = () => [
  ...(U.s.mappingReview || entries().length ? [['reason', '交付依据', 'flow']] : []),
  ...(U.s.capabilities?.length || U.s.workOrders?.length || Object.keys(U.s.artifacts || {}).length
    ? [['goal', '出图与计算', 'wire']]
    : []),
  ...(U.s.changeRoots?.length || U.s.impactPlans?.length ? [['change', '变更影响', 'swap']] : []),
];
const titleOf = (k) => U.s.agent?.decisions?.[k]?.label || U.s.graph?.objects?.[k]?.label || k;
const auth = (desc) =>
  `<label class="kw-check"><input type="checkbox" name="authorized" required>${e(desc)}</label>`;
const keyField = (name, key) => `<input type="hidden" name="${e(name)}" value="${e(key)}">`;
const why = () =>
  label(
    '复核说明',
    '<input name="why" required maxlength="500" placeholder="写明采用范围、依据或不采用的原因">'
  );
const tag = (t) =>
  pill(
    { preview: '待复核', adopted: '已纳入', withdrawn: '已撤下', dismissed: '未采用' }[t] || '待检查',
    t === 'adopted' ? 'green' : t === 'preview' ? 'amber' : ''
  );
const role = () => U.s.role === 'developer';
const noModel = () => tip('当前项目未获模型调用授权，仍可核对已有记录。', 'warn');

export function workButton() {
  const n =
    Object.values(U.s.artifacts || {}).filter((a) => a.status === 'preview').length +
    (U.s.impactPlans || []).filter((x) => x.state === 'preview').length;
  return tabs().length ? btn('work-open', '交付推演' + (n ? ' · ' + n : ''), 'flow', 'slim tint') : '';
}

const goToPage = (n) =>
  U.s.pages[n - 1] ? btn('page', 'P' + Number(n), '', 'slim link', U.s.pages[n - 1].id) : null;
function calculation(c) {
  const op = ['min', 'max'].includes(c.op)
    ? c.op + '(' + c.a + ', ' + c.b + ')'
    : c.a + ' ' + c.op + ' ' + c.b;
  return e(c.meaning + '　' + op + ' = ' + c.value + ' ' + c.unit);
}

function reviewHistory(j) {
  if (!j.beforeReview) return '';
  const prev = j.beforeReview;
  const missing = new Set(prev.unmatchedChecks);
  const status = { unknown: '待补证', conditional: '有条件', fact: '有数据', outside: '不适用' };
  return `<details class="kw-recheck"><summary>模型复核前后　${e(status[prev.status])} → ${e(status[j.status])}
   ${missing.size ? pill(missing.size + ' 组原算式有变化', 'amber') : ''}</summary>
  <p><b>改判原因</b>　${e(j.problem)}</p>
  <p><b>原判断</b>　${e(prev.outcome)}</p>
  <p><b>原前提</b>　${e(prev.premises)}</p>
  <p><b>原影响</b>　${e(prev.effect)}</p>
  <small>以上为模型复核前的记录，当前判断见上方。复核没有代替专家确认。</small>
  ${prev.cells?.length ? `<p><b>原依据</b>　${prev.cells.map((c) => e([U.s.docs[c.ref]?.name || c.ref, (c.location || (c.sheet + '!' + c.address)), c.value ?? c.quote ?? '空值'].join(' · '))).join('　')}</p>` : ''}
  ${prev.checks.map((c, i) => '<p>' + calculation(c) + (missing.has(i) ? ' ' + pill('现记录未列相同算式', 'amber') : '') + '</p>').join('')}
  ${missing.size ? '<small>按运算符、两项输入及单位对照。算式变化可能源于纠错或遗漏，请核实适用条件。相同算式也可能描述不同对象。</small>' : ''}
  </details>`;
}

function filters(records) {
  if (!records.length) return '';
  const revised = records.filter(([, r]) => r.judgment.beforeReview);
  const missing = revised.filter(([, r]) => r.judgment.beforeReview.unmatchedChecks.length);
  return `<div class="kw-filters">
   <input type="search" aria-label="按范围或判断名称查找" placeholder="查找标识、判断名称或内容">
   <select aria-label="按模型复核结果筛选">
     <option value="all">全部判断 · ${records.length}</option>
     <option value="changed">模型改判 · ${revised.length}</option>
     <option value="missing">原算式有变化 · ${missing.length}</option>
   </select>
   <span role="status">共 ${records.length} 条</span>
  </div>`;
}

function bindFilters() {
  const bar = document.querySelector('#modal .kw-filters');
  if (!bar) return;
  const input = bar.querySelector('input'),
    select = bar.querySelector('select');
  const groups = Array.from(bar.parentElement.querySelectorAll('details.kw-group'), (group) => ({
    group,
    label: group.querySelector('summary span').textContent.toLowerCase(),
    count: group.querySelector('summary small'),
    items: Array.from(group.querySelectorAll('article'), (item) => ({
      item,
      text: item.textContent.toLowerCase(),
    })),
  }));
  const update = () => {
    const query = input.value.trim().toLowerCase();
    let total = 0;
    for (const { group, label, count, items } of groups) {
      let visible = 0;
      for (const { item, text } of items) {
        const ok =
          select.value === 'all' ||
          (select.value === 'changed' ? item.dataset.review !== 'same' : item.dataset.review === 'missing');
        item.hidden = !ok || !(label.includes(query) || text.includes(query));
        if (!item.hidden) visible++;
      }
      count.textContent = (visible === items.length ? '' : visible + ' / ') + items.length + ' 条';
      group.hidden = !visible;
      total += visible;
    }
    bar.querySelector('[role=status]').textContent = total ? '共 ' + total + ' 条' : '未找到匹配判断';
    const shown = groups.filter(({ group }) => !group.hidden);
    if (query && shown.length === 1) shown[0].group.open = true;
  };
  input.addEventListener('input', update);
  select.addEventListener('change', update);
}

function decisions() {
  const records = entries();
  const groups = Map.groupBy
    ? Map.groupBy(records, ([, v]) => v.scope)
    : records.reduce((m, r) => m.set(r[1].scope, [...(m.get(r[1].scope) || []), r]), new Map());
  return (
    caseReview(U.s.caseReview, '', exampleUsage(U.s.exampleUsage, goToPage)) +
    sourceReview(U.s.mappingReview, { name: titleOf, canRequest: linked, onPage: goToPage }) +
    `<h3>本次判断</h3>` +
    filters(records) +
    Array.from(
      groups,
      ([
        scope,
        records,
      ]) => `<details class="kw-group"><summary><span>${e(scope)}</span>　<small>${records.length} 条</small></summary>
 ${records
   .map(([id, r]) => {
     const j = r.judgment,
       used = U.s.judgmentPages?.[id] || {};
     const review = j.beforeReview ? (j.beforeReview.unmatchedChecks.length ? 'missing' : 'changed') : 'same';
     return `<article data-review="${review}"><strong>${e(r.label)}</strong> ${pill(r.staleBy ? '前提已变' : { unknown: '待补证', fact: '有数据', conditional: '有条件', outside: '不适用' }[j.status] || '待核', r.pending ? 'amber' : 'blue')}
  <p>${e(r.value)}</p>
  <p><b>成立前提</b>　${e(j.premises)}</p><p><b>交付影响</b>　${e(j.effect)}</p>
  ${j.warnings.map((t) => tip(t, 'warn')).join('')}
  ${reviewHistory(j)}
  ${j.inputs?.length || j.outputs?.length ? `<p><b>输入</b>　${e((j.inputs || []).map(titleOf).join('、') || '—')}　<b>影响</b>　${e((j.outputs || []).map(titleOf).join('、') || '—')}</p>` : ''}
  ${j.checks?.length ? `<details><summary>算式核验 · ${j.checks.length} 项</summary><small>只校验算术，仍需复核取数口径和适用条件。</small>${j.checks.map((c) => '<p>' + calculation(c) + '</p>').join('')}</details>` : ''}
  ${j.cells?.length ? `<details><summary>原始输入 · ${j.cells.length} 个位置</summary>${j.cells.map((c) => '<p>' + e((U.s.docs[c.ref]?.name || c.ref) + ' · ' + (c.location || (c.sheet + '!' + c.address)) + '　' + (c.header || '') + '　' + (c.value ?? c.quote ?? '空值')) + '</p>').join('')}</details>` : ''}
  <small>${e(j.methodRefs.map((m) => (sourceFunction(m.key, m.version)?.[1].label || m.key) + ' @' + m.version).join('、') || '项目依据')}</small>
  ${pageUse(used.direct, used.via, goToPage, used.context)}
  <div class="actions">${btn('openFact', '查看来源', 'flow', 'slim link', id)}${U.s.changeRoots?.includes(id) ? btn('work-impact', '改变前提', 'swap', 'slim', id) : ''}</div></article>`;
   })
   .join('')}</details>`
    ).join('')
  );
}

function outcome(a) {
  const v = a.value,
    c = a.card,
    names = new Map((v?.nodes || []).map((n) => [n.id, n.label]));
  const result =
    c.format === 'graph'
      ? `<div class="kw-paths">${v.edges.map(([x, y]) => `<div><span>${e(names.get(x))}</span> → <span>${e(names.get(y))}</span></div>`).join('')}</div>`
      : `<h2>${e(display(v))} ${e(c.unit)}</h2>`;
  const allowed =
    role() && (a.status === 'adopted' || (a.status === 'preview' && a.sourceCurrent));
  return `<article><div class="pushrow"><b>${e(c.result)}</b>${tag(a.status)}</div>
 <p>${e(Object.values(a.scope).join(' / '))}　·　${e(a.by)} </p>
 ${result}${!a.sourceCurrent ? tip('输入来源已更新，不能继续使用本次结果。', 'warn') : ''}
 <details><summary>查看输入与工具回执</summary>
 <p>${e(c.capability)}　${e(a.receipt)}</p><small>${e(a.digest)}</small>
 ${a.evidence
   .slice(0, 48)
   .map((v) => `<p>${e(v.location)}　${e(v.header)}　<b>${e(display(v.value))}</b></p>`)
   .join('')}
 ${a.evidence.length > 48 ? '仅显示前 48 条，完整信息在血缘中。' : ''}</details>
 ${a.review ? `<small>复核人　${e(a.review.by)}　${e(a.review.why)}</small>` : ''}
 ${a.withdrawn ? `<p>撤下　${e(a.withdrawn.by)}　${e(a.withdrawn.why)}</p>` : ''}
 ${a.status === 'adopted' ? btn('work-page', '查看成果页', 'ppt', 'link slim', a.key) : ''}
 ${allowed ? `<form class="kw-review" data-form="work-adopt">${keyField('key', a.key)}${why()}${submit(a.status === 'preview' ? '核对并纳入工作稿' : '撤下这项成果')}</form>` : a.status === 'preview' ? '<small>由开发者确认后加入工作稿。</small>' : ''}
 </article>`;
}

function goals(requirement = '') {
  const s = U.s,
    cards = s.capabilities || [],
    reqs = s.mappingReview?.needs || {};
  const options = Object.entries(reqs)
    .filter(([k]) => linked(k))
    .map(([k, r]) => [k, r.question]);
  const prior = Object.values(s.artifacts || {}).reverse();
  return (
    (cards.length
      ? s.model
        ? `<form class="vform" data-form="work-plan">
 ${options.length ? label('关联交付要求', `<select name="requirement">${opts([['', '按任务识别'], ...options], requirement)}</select>`) : ''}
 ${label('要交付什么', `<textarea name="goal" rows="3" maxlength="900" required placeholder="描述需要的成果，写明范围和版本">${e(reqs[requirement]?.question || U.chatDraft || '')}</textarea>`)}
 <small>请写明　${e([...new Set(cards.flatMap((c) => Object.values(c.source.identity)))].join('、'))}。不需要填写工具名称或表格位置。</small>
 ${auth('授权模型分析本次目标、能力说明和范围匹配情况，并按需请求已获准的只读工具。')}
 <div class="actions end">${submit('查找并预览成果')}</div>
 </form>`
        : noModel()
      : '') +
    `<details class="kw-group"><summary>可用能力 · ${cards.length}</summary>${cards.map((c) => `<article><strong>${e(c.result)}</strong>${capabilityInfo(c)}</article>`).join('')}</details>` +
    (s.workOrders || [])
      .slice()
      .reverse()
      .map(
        (p, i) => `<details class="kw-group" ${!i ? 'open' : ''}><summary>${e(cut(p.goal, 64))}</summary>
  ${p.items.map((t) => `<p><b>${e(t.name)}</b>　${e(t.reason)} ${t.reused ? pill('复用原回执', 'green') : ''}</p>${t.bindingReason ? '<small>专家关联依据　' + e(t.bindingReason) + '</small>' : ''}${t.blocked ? tip(t.blocked, 'warn') : ''}`).join('')}
  ${p.gaps.map((t) => tip(t, 'warn')).join('')}</details>`
      )
      .join('') +
    (prior.length ? `<h3>成果记录 · ${prior.length}</h3>${prior.map(outcome).join('')}` : '')
  );
}

function changeCard(p, i) {
  const actionable = role() && p.state === 'preview';
  const expired = p.rev + 1 !== U.s.rev;
  const comparison = p.items
    .map((t) => {
      const applied = p.review?.tokens?.includes(t.token);
      return `<article><div class="pushrow">
    <strong>P${t.page}　${e(t.label)}</strong>
    <div class="actions">${pill(t.explicit ? '直接依赖' : '语义关联', t.explicit ? 'blue' : '')}${applied ? pill('已纳入', 'green') : ''}
    ${actionable && !expired && !t.protect ? `<label class="kw-check"><input type="checkbox" name="include" value="${e(t.token)}">采用</label>` : ''}</div></div>
    <div class="kw-compare"><div><small>原文</small><p>${e(t.before)}</p></div><div><small>拟改为</small><p>${e(t.after)}</p></div></div>
    <p>${e(t.reason)}</p>
    ${t.missing ? `<p class="kw-risk">待确认　${e(t.missing)}</p>` : ''}
    ${t.protect ? tip(t.protect, 'warn') : ''}</article>`;
    })
    .join('');
  return `<details class="kw-group" ${i === 0 ? 'open' : ''}><summary>${e(p.scope + ' · ' + p.before.label)}　${tag(p.state)}　${p.items.length} 项</summary>
 <p>${e(p.before.value)} → <b>${e(p.reason)}</b></p>
 <small>${e(p.by)}　基于 r${Number(p.rev)}　检查 ${p.scanned} 处　显式依赖 ${p.dependencies.length} 处　范围外 ${p.excluded} 处</small>
 ${(p.basis || []).map((v) => `<p>${e(v.name + ' · ' + v.location)}　${e(display(v.value))}</p>`).join('')}
 ${p.kept?.length ? `<details><summary>建议保留 · ${p.kept.length}</summary>${p.kept.map((v) => `<p>P${v.page}　${e(v.before)}　${e(v.reason)}</p>`).join('')}</details>` : ''}
 <form data-form="work-review">${keyField('id', p.id)}${comparison || empty('未检出需要改写的段落', '请复核影响范围。')}
 ${
   actionable
     ? `${expired ? tip('项目已更新，这份建议只可关闭。', 'warn') : tip('仅把勾选项写入待核稿。未勾选的段落保持原样。全部不选将关闭这份建议。')}
 <div class="kw-review">${why()}${submit('提交复核意见')}</div>`
     : p.review
       ? `<p>复核人　${e(p.review.by)}　${e(p.review.why)}</p>`
       : tip('由开发者逐项复核。提交前工作稿保持不变。')
 }
 </form></details>`;
}

function changes(key) {
  const s = U.s;
  const roots = (s.changeRoots || []).map((k) => [k, s.facts[k]]).filter(([, v]) => v);
  const docs = Object.entries(s.docs).filter(([, d]) => ['input', 'reference'].includes(d.role));
  return (
    (s.model && roots.length
      ? `<form data-form="work-analyze" class="vform">
 ${label(
   '要复核的项目判断',
   `<select name="key" required>${opts(
     roots.map(([k, v]) => [k, cut(v.scope + ' · ' + v.label + ' · ' + v.value, 93)]),
     key
   )}</select>`
 )}
 <div class="kw-cols">${label(
   '变更类型',
   `<select name="mode">${opts([
     ['premise', '判断前提改变'],
     ['constraint', '增加业务约束'],
   ])}</select>`
 )}
 ${label('补充证据（可选）', `<select name="ref">${opts([['', '无补充证据'], ...docs.map(([k, v]) => [k, v.name + ' · ' + k])])}</select>`)}
 ${label('原文位置', '<input name="location" placeholder="工作表!B7 或 line:1" maxlength="220">')}</div>
 ${label('新的前提或约束', '<textarea name="change" rows="2" maxlength="900" placeholder="说明发生了什么变化，哪些事实仍然成立。" required></textarea>')}
 ${auth('授权模型读取本次选定的判断、依据和相关文稿，生成逐项建议。已发布的规则定义保持原版本。')}
 <div class="actions end">${submit('分析变更影响')}</div></form>`
      : !s.model
        ? noModel()
        : '') + (s.impactPlans || []).slice().reverse().map(changeCard).join('')
  );
}

function open(key = '', arg = '') {
  const options = tabs();
  if (!options.length) return;
  const active = options.some((x) => x[0] === key) ? key : options[0][0];
  modal(
    '交付推演',
    `<div class="kw-work"><div class="kw-bar">${tabbar('work-open', options, active)}<small>${e(U.s.name)}　r${U.s.rev}</small></div>
 ${active === 'goal' ? goals(arg) : active === 'change' ? changes(arg) : decisions()}</div>`,
    'wide kw-modal'
  );
  if (active === 'reason') bindFilters();
}

act({
  'work-open': (k) => open(k),
  'work-goal': (k) => open('goal', k),
  'work-impact': (k) => open('change', k),
  'work-page': (id) => {
    close();
    U.handlers.page(id);
  },
});
async function commit(data, tab) {
  await op(data, '已保存至项目修订');
  open(tab);
}
form({
  'case-evidence': async ({ entity }, f) =>
    caseResult(await call('caseEvidence', { entity, rev: U.s.rev }), f),
  'work-plan': (v) => commit({ kind: 'planResult', ...v, authorized: !!v.authorized }, 'goal'),
  'work-analyze': (v) => commit({ kind: 'analyzeImpact', ...v, authorized: !!v.authorized }, 'change'),
  'work-adopt': ({ key, why }) => {
    const a = U.s.artifacts[key];
    return commit(
      {
        kind: a.status === 'preview' ? 'adoptResult' : 'withdrawResult',
        key,
        receipt: a.receipt,
        digest: a.digest,
        why,
      },
      'goal'
    );
  },
  'work-review': ({ id, why }, form) =>
    commit({ kind: 'reviewImpact', id, why, tokens: new FormData(form).getAll('include') }, 'change'),
});
