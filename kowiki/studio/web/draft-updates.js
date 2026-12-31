// A finished draft meets a new edition or a new project. The server finds the differences and decides
// what blocks a release. This view shows them and records the outcome a person chose.
import { B, e, ic, btn, primary, small, link, pill, date, notice, form, input, area, check, hidden, select,
  modal, close, toast, space, canEdit, handlers, forms, watch, fetchData, progress, current, send, update } from './build-base.js';
import { inputRows } from './input-upload.js';
import { talkButton } from './talk.js';
import { address } from './decision-review.js';
import { written, figureNotes } from './case-files.js';

const changeName = {changed:'改动', number:'行首数字改变', removed:'删除', added:'新增', moved:'换了位置', scope:'适用范围改变',
  folio:'页首页尾的数字', renumbered:'条号改变', figure:'图片或附注', term:'必查词查不到', document:'整份资料'};
const outcome = {keep:'不用修改定义', revised:'已改定义'};
const gapName = {decision:'判断', object:'对象', rule:'规则', output:'交付内容'};
const plain = {difference:'结果不同', unchecked:'没有对照', uncovered:'定义没有覆盖'};

const subject = row => {
  const card = Object.values(space().items).find(c => c.key === row.key && ['decision','object'].includes(c.kind));
  const how = row.how?.length ? ` <small>${e(row.how.join('、'))}</small>` : '';
  return `<span class="du-subject">${card ? link('growthMap', row.title, row.key, 'graph') : e(row.title)}${how}</span>`;
};
const side = (point, label) => `<div><small>${label}${point ? ' · ' + e([point.name, point.edition,
  point.location && address(point.location)].filter(Boolean).join(' · ')) : ''}</small>
  <p>${point ? e(point.text ?? point.scope) + (point.partial ? '…' : '') : '没有对应条款'}</p></div>`;

function result(row, open) {
  if (row.status === 'open' || row.kind === 'term') return open;
  const names = (row.changes || []).map(key => space().changes[key]?.after.title).filter(Boolean);
  return `<div class="du-result">${pill(outcome[row.status], 'green')}<span>${e([names.join('、'), row.why, row.by,
    row.time && date(row.time)].filter(Boolean).join(' · '))}</span>${canEdit() ? open : ''}</div>`;
}

/** An earlier account is a reminder only. The new result still needs its own. */
const lastTime = ({last}) => last ? `<p class="du-about">上次处理：${e([outcome[last.status], last.why, last.by, date(last.time)]
  .filter(Boolean).join(' · '))}。${last.changed ? '结果或依据已经变化，请重新核对。' : '改过定义后结果仍然一样，请重新核对。'}</p>` : '';

function rowFrame(row, scope, title, body, extra = '', several = false) {
  const act = JSON.stringify([scope, [row.id]]);
  const settle = !canEdit() || row.kind === 'term' ? '' : row.status === 'open'
    ? btn('duSettle', '处理', 'edit', 'slim', act) : link('duReopen', '改回待处理', act);
  const pick = canEdit() && several && row.status === 'open' && row.kind !== 'term' && !row.subjects?.length
    ? `<input type="checkbox" data-du-pick="${e(scope)}" value="${e(row.id)}" aria-label="选中这一条">` : '';
  return `<article class="du-row" data-state="${e(row.status)}" data-kind="${e(row.kind)}">
    <div class="headrow"><div class="du-title">${pick}${title}</div>
      <div class="actions">${extra}${row.status === 'open' ? settle : ''}</div></div>
    ${body}${row.subjects?.length ? `<p class="du-about">涉及 ${row.subjects.map(subject).join('')}</p>` : ''}
    ${row.status === 'open' ? lastTime(row) : result(row, settle)}</article>`;
}

const partList = row => `<details><summary>${row.kind === 'figure' ? '查看不同处' : '查看条款'}</summary><ol>${row.parts.map(part =>
  `<li>${part.after ? e(part.after) : '新版没有'}${part.before ? `<small>原文　${e(part.before)}</small>` : ''}</li>`).join('')}</ol></details>`;
const cut = row => row.count > row.parts.length || row.parts.some(p => Math.max(p.before.length, p.after.length) >= 240);

function editionRow(row, _scope, several) {
  if (row.kind === 'term') return rowFrame(row, 'wiki', `${pill(changeName.term, row.status === 'open' ? 'amber' : 'green')}
    <b>“${e(row.term)}”</b>`, `<p>${row.status === 'open' ? '新版原文里没有这个词。请在判断里换成新版原词，或移除这项要求。' :
    '判断已经不再用这个词查库。'}</p>`);
  if (row.kind === 'figure') {
    const original = point => Object.values(space().docs).filter(d => d.wikiSource === point.page).map(d => d.id);
    return rowFrame(row, 'wiki', `${pill(changeName.figure, 'amber')}<b>${e(row.after.name)}</b>`,
      `<p>两版的图片、脚注、页眉页脚或备注不同，或无法自动比对。这些不在文字对照范围内，请打开原件核对。</p>${partList(row)}`, [[row.before, '看原版'], [row.after, '看新版']]
        .flatMap(([point, label]) => original(point).map(id => small('source', label, id, 'eye'))).join('') + (cut(row) ? small('duFull', '看完整内容', row.id, 'eye') : ''), several);
  }
  const point = row.after || row.before;
  const grouped = row.parts?.length;
  const title = `${pill(changeName[row.kind], row.kind === 'removed' ? 'amber' : 'blue')}
    <b>${e(grouped ? row.name + ' · ' + row.count + ' 处' : point.name)}</b>
    ${grouped && !row.selected && row.kind === 'document' ? '<small>没有选为构建依据，运行时可以查到</small>' : ''}`;
  const note = row.kind === 'renumbered' ? '<p>行首数字变了，其余文字相同。请确认变的是条号，不是数量。</p>' : '';
  const body = note + (grouped ? partList(row) : `<div class="du-compare">${side(row.before, '原版')}${side(row.after, '新版')}</div>`);
  const partial = grouped ? cut(row) : row.before?.partial || row.after?.partial;
  return rowFrame(row, 'wiki', title, body, partial ? small('duFull', '看完整原文', row.id, 'eye') : '', several);
}

function caseRow(row, scope, several) {
  const quote = (doc, where, text) => `<blockquote>${doc && space().docs[doc] ?
    small('readQuote', space().docs[doc].name + ' · ' + address(where), JSON.stringify([doc, where]), 'file') : ''}<p>${e(text)}</p></blockquote>`;
  const title = `${pill(plain[row.kind], row.kind === 'difference' ? 'amber' : 'blue')}<b>${e(row.title)}</b>`;
  if (row.kind === 'unchecked') {
    const owner = space().addedCases.find(c => c.id === scope);
    const again = canEdit() && !owner.stale && space().canStudyWithDsh && owner.failed.includes(row.decision)
      ? btn('duCompare', '重试', 'refresh', 'slim', scope + '|retry|' + row.decision) : '';
    const {body, full} = results(row, false);
    return rowFrame(row, scope, title, `<p>${e(row.reason)}</p>${body}`, again + full, several);
  }
  if (row.kind === 'uncovered') return rowFrame(row, scope, title,
    `<p>${e(gapName[row.type] || '')}　${e(row.reason)}</p>${quote(row.document, row.location, row.quote)}`, '', several);
  const {body, full} = results(row, true);
  return rowFrame(row, scope, title, body, full);
}

/** What the definition answers, next to the delivered value where there is one, and what it was read from. */
function results(row, delivered) {
  if (!row.differences?.length) return {body:'', full:''};
  const value = (v, unit) => v == null ? '没有给出' : e(v) + e(unit || '');
  const live = space().decisionReports?.some(r => r.id === row.report && r.current);
  const table = `<table class="du-table"><thead><tr><th>核对项</th>${delivered ? '<th>历史交付</th>' : ''}<th>按现有定义</th></tr></thead><tbody>
    ${row.differences.map(d => `<tr><td>${e(d.label)}<small>${e(delivered ? d.note : d.condition)}</small></td>
      ${delivered ? `<td>${value(d.expected, d.unit)}<small>${e(d.quote)}</small></td>` : ''}<td>${value(d.actual, d.unit)}${d.given ? `<small>${e(d.given)}</small>` : ''}</td></tr>`).join('')}</tbody></table>
    ${row.count > row.differences.length ? `<small>另有 ${row.count - row.differences.length} 项没有列出，${live ? '处理前请看完整对照' : '按新定义重新对照后可以看完整对照'}。</small>` : ''}`;
  const grounds = row.grounds?.length ? `<p class="du-about">依据 ${row.grounds.map(g =>
    e([g.purpose, ...g.places].join('，'))).join('；')}</p>` : '';
  return {body:table + grounds, full:live ? (delivered ? talkButton('report', '和 DSH 谈这条差异', row.report, 'slim') : '') +
    small('benchmarkReport', '看完整对照', row.report, 'eye') : ''};
}

function list(rows, scope, draw) {
  const open = rows.filter(r => r.status === 'open'), done = rows.filter(r => r.status !== 'open');
  const loose = canEdit() ? open.filter(r => !r.subjects?.length && r.kind !== 'term').length : 0;
  const several = loose > 1;
  return `${open.map(r => draw(r, scope, several)).join('')}
    ${several ? `<div class="du-batch">${btn('duPicked', '一起处理选中的条目', 'check', 'slim', scope)}
      <small>没有对应判断的条目可以共用一个理由。涉及判断的要逐条处理。</small></div>` : ''}
    ${done.length ? `<details class="du-done"><summary>已处理 · ${done.length}</summary>${done.map(r => draw(r, scope)).join('')}</details>` : ''}`;
}

export function rebasePanel(s) {
  const r = s.wikiRebase;
  if (!r) return '';
  return `<section class="card pad du-panel" data-du="wiki" data-place="edition"><div class="disc-title">
      <h2>${r.from ? `K${r.from.version} 换到 K${r.to.version}` : `绑定 K${r.to.version}`} · ${r.open ? r.open + ' 处待处理' : '已全部处理'}</h2>
      ${canEdit() && r.canUndo ? link('duUndo', '撤回这次更换', '', 'left') : ''}</div>
    <p>定义和学习记录没有改动。${r.open ? '下面是两版规范的差异，处理完才能确认定义。' : ''}${r.renumbered ? `其中 ${r.renumbered} 条只改了条号。${link('duFull', '查看', 'renumbered')}` : ''}</p>
    ${r.rows.length ? list(r.rows, 'wiki', editionRow) : notice('选用的规范内容没有变化。', 'green', 'check')}
    <small>${e(r.name)} · ${e(r.by)} · ${date(r.time)}</small></section>`;
}

function caseCard(s, c) {
  const rows = c.rows || [];
  const steps = c.total ? `${c.done} / ${c.total}` : '还没有开始';
  const status = !c.compared ? pill('对照 ' + steps, 'amber') : c.open ? pill(c.open + ' 处待处理', 'amber') : pill('已全部处理', 'green');
  const act = !canEdit() ? '' : !c.compared ? s.canStudyWithDsh ? btn('duCompare', c.done ? '继续对照' : '用现有定义对照', 'play', 'primary slim', c.id) : ''
    : c.stale && s.canStudyWithDsh ? btn('duCompare', '按新定义重新对照', 'refresh', 'slim', c.id + '|again') : '';
  return `<section class="du-case" data-case="${e(c.id)}" data-place="case/${e(c.id)}"><div class="headrow"><h3>${e(c.case)}　${status}</h3>
      <div class="actions">${act}${c.compared && !c.open ? '' : talkButton('learning', '和 DSH 一起看', '', 'slim')}${canEdit() ? link('duDrop', '撤下', c.id) : ''}</div></div>
    ${c.origin ? `<small>${e(c.origin.label)}</small><p>${e(written(c.origin.written))}</p>${figureNotes(c.origin.figures)}` : ''}
    <small>${c.docs.map(k => s.docs[k]?.name).filter(Boolean).map(e).join('、')} · ${e(c.by)} · ${date(c.time)}</small>
    ${c.compared ? `<p>${c.same ? c.same + ' 项判断结果一致' + (c.conditional ? `，其中 ${c.conditional} 项带有成立条件。` : '。') : ''}${c.stale ? '定义已经改过，下面是改之前的对照结果。' : ''}</p>` : ''}
    ${c.failed.length && !c.compared ? notice(c.failed.length + ' 项判断没有跑完。先继续，做完后可以单独重试。', 'amber') : ''}
    ${list(rows, c.id, caseRow)}</section>`;
}

export function casesPanel(s) {
  const cases = s.addedCases || [];
  if (!cases.length && !s.canAddCase) return '';
  return `<section class="card pad du-panel" data-du="cases"><div class="disc-title"><h2>追加的历史项目${cases.length ? ' · ' + cases.length : ''}</h2>
      ${canEdit() && s.canAddCase ? btn('duAdd', '追加历史项目', 'add', 'slim') : ''}</div>
    <p>原来的学习记录和定义保持不变。新项目用现有定义重跑，只看哪里不一样。</p>
    ${cases.map(c => caseCard(s, c)).join('')}</section>`;
}

export const rebaseButton = s => canEdit() && s.canRebaseWiki
  ? btn('duEditions', s.wiki ? '换知识版本' : '绑定知识版本', 'swap', 'slim') : '';

async function editions() {
  const s = space();
  const {books} = await fetchData('wikiList');
  const items = books.filter(r => r.team === s.team && !r.mustReview && r.digest !== s.wiki?.digest)
    .sort((a, b) => (b.book === s.wiki?.book) - (a.book === s.wiki?.book));
  const latest = new Set(items.map(r => r.book).map(key => items.find(r => r.book === key).digest));
  modal(s.wiki ? '换知识版本' : '绑定知识版本', notice('已有定义和学习记录不变。系统逐句对照两版规范，列出变化和受影响的判断。') +
    `<div class="vstack">${items.map(r => `<button class="ws-choice" data-act="duEdition" data-arg="${e(r.digest)}">${ic('book', 18)}
      <span><b>${e(r.name)} · K${r.version}</b><small>${date(r.time)}${latest.has(r.digest) ? ' · 最新' : ''}</small></span>${ic('right', 16)}</button>`).join('')
      || notice('本团队没有其他可用的知识版本。', 'amber')}</div>`, 'small-dialog');
}

async function edition(digest) {
  const s = space();
  const book = await fetchData('wikiOpen', {digest, team:s.team});
  const docs = book.sources.filter(d => d.audience === 'team');
  const used = Object.values(s.docs).filter(d => !d.superseded);
  // Suggest only what the draft already relies on. The server refuses a choice that drops a cited manual.
  const before = new Set(used.filter(d => d.wikiSource || !s.wiki).flatMap(d => [d.wikiSource, d.name]));
  modal(`${s.wiki ? '换到' : '绑定'} ${book.name} K${book.version}`, form('duRebase', hidden('digest', digest) +
    '<p>选择继续作为构建依据的规范。没有选的，运行时仍可按权限查到。</p>' +
    (docs.map(d => `<label class="tick"><input type="checkbox" name="source" value="${e(d.id)}" ${before.has(d.id) || before.has(d.name) ? 'checked' : ''}>
      <span><strong>${e(d.name)}</strong><small>${e(d.edition)} · ${e(d.scope)}</small></span></label>`).join('') || '<p>没有面向全团队开放的资料。</p>') +
    check('authorized', '确认所选资料可供本 Agent 学习，允许在运行时按当前授权查询该库。'),
    '对照并更换', btn('duEditions', '返回选版')), 'wiki-dialog');
}

const rowsOf = scope => scope === 'wiki' ? space().wikiRebase.rows : space().addedCases.find(c => c.id === scope).rows;

function settle(scope, ids) {
  const rows = rowsOf(scope).filter(r => ids.includes(r.id));
  const options = rows[0].candidates || [];
  const shared = options.filter(c => rows.every(r => r.candidates?.some(v => v.id === c.id)));
  const first = rows[0];
  const about = rows.length > 1 ? `<p>共 ${rows.length} 处</p>` : first.kind === 'figure' ? `<p><b>${e(first.after.name)}</b> 的图片或附注</p>` : first.before || first.after
    ? `<div class="du-compare">${side(first.before, '原版')}${side(first.after, '新版')}</div>` : `<p><b>${e(first.title)}</b></p>`;
  modal('处理变化', form('duSettle', hidden('scope', scope) + hidden('rows', JSON.stringify(ids)) + about +
    (first.subjects?.length ? `<p class="du-about">涉及 ${first.subjects.map(v => e(v.title)).join('、')}</p>` : '') +
    select('outcome', '怎么处理', [['keep', '不用修改定义'], ...(shared.length ? [['revised', '已经改过定义']] : [])]) +
    (shared.length ? `<fieldset class="du-changes" hidden><legend>选择据此合入的修改</legend>${shared.map(c =>
      `<label class="tick"><input type="checkbox" name="change" value="${e(c.id)}"><span><strong>${e(c.title)}</strong><small>${e(c.why)} · ${date(c.time)}</small></span></label>`).join('')}</fieldset>`
      : '<small>要改定义，先到图谱里提出修改并合入，再回到这里选“已经改过定义”。</small>') +
    area('why', '理由', '', '写明为什么不用修改，或还有哪些影响已经核对', 3, 'maxlength="600"') +
    check('confirmed', '我已对照原文核对。'), '保存处理结论', btn('close', '取消')), 'wiki-dialog');
}

async function compare(key, mode, decision) {
  const again = mode === 'again', retry = mode === 'retry' ? decision : undefined;
  let round = 0;
  const first = space().addedCases.find(c => c.id === key);
  const limit = (first.total || Object.values(space().items).filter(c => c.kind === 'decision').length + 1) + 2;
  close();
  while (round < limit) {
    const s = space(), c = s.addedCases.find(v => v.id === key);
    if (c.compared && !((again || retry) && !round)) break;
    progress(c.total && round ? `正在对照“${c.case}” · ${c.done} / ${c.total}` : `正在用现有定义对照“${c.case}”…`);
    await send({op:'compareCase', id:s.id, rev:s.rev, key, authorized:true, ...(again && !round ? {again} : {}), ...(retry && !round ? {retry} : {})});
    await current();
    round++;
  }
  await B.go('knowledge', true);
  const c = space().addedCases.find(v => v.id === key);
  toast(c.compared ? `对照完成，${c.open} 处待处理` : '对照还没有做完，可以继续');
}

const op = scope => scope === 'wiki' ? ['settleWiki', {}] : ['settleCase', {key:scope}];
handlers({
  duEditions: editions,
  duEdition: edition,
  duSettle: arg => settle(...JSON.parse(arg)),
  duPicked: scope => {
    const ids = [...document.querySelectorAll(`[data-du-pick="${CSS.escape(scope)}"]:checked`)].map(el => el.value);
    if (!ids.length) throw Error('请先勾选要一起处理的条目');
    settle(scope, ids);
  },
  duReopen: arg => {
    const [scope, rows] = JSON.parse(arg);
    const [name, fields] = op(scope);
    return update(name, {...fields, rows, outcome:'reopen', confirmed:true});
  },
  duUndo: () => modal('撤回这次更换', form('duUndo', notice('回到更换前的知识版本。已经填写的处理结论会一并撤回。', 'amber'), '确认撤回',
    btn('close', '取消')), 'small-dialog'),
  duFull: async key => {
    const {changes} = await fetchData('wikiChange', {key});
    modal(key === 'renumbered' ? '只改了条号的条款' : '完整原文', changes.map(c => `<article class="du-row">${pill(changeName[c.kind])}
      <div class="du-compare">${side(c.before, '原版')}${side(c.after, '新版')}</div></article>`).join(''), 'wiki-dialog');
  },
  duAdd: () => modal('追加历史项目', form('duAdd',
    input('case', '历史项目编号', '', '例如 2026 年城东站', 'required maxlength="90"') +
    input('edition', '资料版本或日期', '', '如 2026-07', 'required maxlength="80"') +
    input('scope', '适用范围', '', '可不填', 'maxlength="200"') +
    '<label class="field"><span>当时的原始输入 · 可多选</span><input type="file" name="inputs" multiple required></label>' +
    '<label class="field"><span>当时认可的交付件 · 可多选</span><input type="file" name="outputs" multiple required></label>' +
    notice('用来学习的项目不能再当独立验收题。历史项目不多时，请先留一个作验收。') +
    check('authorized', '资料已获授权用于团队学习，其中没有独立验收答案。'), '追加', btn('close', '取消')), 'wiki-dialog'),
  duCompare: arg => {
    const [key, mode = '', decision = ''] = arg.split('|');
    const c = space().addedCases.find(v => v.id === key);
    modal('用现有定义对照“' + c.case + '”', form('duCompare', hidden('key', key) + hidden('mode', mode) + hidden('decision', decision) +
      `<p>${mode === 'retry' ? '只重跑这一项判断。' : '逐项判断重跑一遍，再检查新项目里有没有定义没提到的内容。中途停下可以接着做。'}</p>` +
      check('authorized', '允许 dsh Flash 读取这个项目的输入和交付件。'), '开始对照', btn('close', '取消')), 'small-dialog');
  },
  duDrop: key => modal('撤下追加的历史项目', form('duDrop', hidden('key', key) +
    notice('原件快照仍会保留，也不能再当独立验收题。', 'amber') + area('why', '撤下原因', '', '', 2, 'required maxlength="400"'),
    '确认撤下', btn('close', '取消')), 'small-dialog'),
});
forms({
  duRebase: (data, f) => {
    progress('正在逐句对照两版规范…');
    return update('rebaseWiki', {digest:data.digest, authorized:data.authorized, sources:new FormData(f).getAll('source')},
      () => B.go('knowledge'));
  },
  duSettle: (data, f) => {
    const [name, fields] = op(data.scope);
    return update(name, {...fields, rows:JSON.parse(data.rows), outcome:data.outcome, why:data.why, confirmed:data.confirmed,
      ...(data.outcome === 'revised' ? {changes:new FormData(f).getAll('change')} : {})});
  },
  duUndo: () => update('undoWiki'),
  duDrop: data => update('dropCase', data),
  duAdd: async (data, f) => {
    progress('正在读取并登记这个项目…');
    const inputs = await inputRows([...f.elements.inputs.files]);
    const outputs = await inputRows([...f.elements.outputs.files]);
    return update('addCase', {case:data.case, edition:data.edition, scope:data.scope, authorized:data.authorized, inputs, outputs},
      () => B.go('knowledge'));
  },
  duCompare: data => {
    if (!data.authorized) throw Error('请先确认允许读取');
    return compare(data.key, data.mode, data.decision);
  },
});
watch({
  outcome: el => {
    const box = el.form.querySelector('.du-changes');
    if (box) box.hidden = el.value !== 'revised';
  },
});
