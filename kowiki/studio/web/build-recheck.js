// After an edit: list what changed, rerun once, show only the differences, then sign.
// The host decides what can be kept. This page only shows its comparison and sends the person's answer.
import { scopePanel, scopeAnswers } from './wiki-scope.js';
import { B, e, btn, pill, date, primary, link, notice, form, area, select, hidden, check, modal, space, canEdit,
  handlers, forms, fetchData, update, progress } from './build-base.js';

const states = { same: ['与上次签认时相同', 'green'], reworded: ['只有措辞变化', 'amber'], changed: ['有变化', 'red'] };
const edits = { added: '新增', removed: '删除', edited: '修改' };
const mark = state => pill(...states[state]);
const pair = (name, before, after, why = '') => `<div class="rc-pair"><b>${e(name)}</b>
  ${before === after ? `<span>${e(after || '无')}<small>文字没变，${e(why || '其他内容')}变了</small></span>` :
    `<del>${e(before || '无')}</del><ins>${e(after || '无')}</ins>`}</div>`;
const about = (row, names) => (row.kinds || []).filter(k => k !== 'text').map(k => names[k]).join('、');

export function recheckBar(s) {
  const r = canEdit() && s.recheck;
  if (!r?.next) return '';
  const row = {
    trial: [(r.changes.length ? `上次签认后有 ${r.changes.length} 处改动${r.input.changed ? '，试做输入也换过' : ''}` :
      r.input.changed ? '上次签认后换过试做输入' : '上次签认后内容有变化') + '，试做和验收还没有重跑', primary('recheck', '核对改动并重跑')],
    sign: ['重跑后的试做稿与上次签认的不一样，请核对后签认', primary('recheckSign', '核对变化')],
    validate: ['试做已签认，独立验收还没有按这一版重跑', primary('recheckExam', '重跑独立验收')],
    exam: ['试做已签认，请补齐独立验收资料', primary('exam', '一页交齐并验收', '', 'form')],
    start: ['独立验收资料已经登记，还没有按这一版验收', primary('exam', '开始验收', '', 'check')],
    images: ['验收稿没有成品页图，请登记页图或启用本机渲染后重新验收', link('step', '去验收区', 4)],
    signoff: ['独立验收已重跑，请逐页核对后签认', primary('signSheet', '核对并签认')],
  }[r.next];
  return `<div class="draft-note rc-bar" id="recheck" data-next="${e(r.next)}"><span>${e(row[0])}</span>${row[1]}</div>`;
}

// Each new round shows whether the model may look at pictures, starting from the choice behind the last report.
const looks = { yes: '允许模型按需识别', no: '不识别，只读取文字和表格' };
const look = (name, label, chosen) => select(name, label, [...(chosen == null ? [['', '请选择']] : []), ...Object.entries(looks)],
  chosen == null ? '' : chosen ? 'yes' : 'no');
const sight = (r, chosen = r?.sight?.allowed) => r?.exam && r.sight.pictures ?
  (chosen == null ? notice('上次的验收报告没有记录是否允许识别图片，请重新选择。', 'amber') : '') +
  look('images', '重跑独立验收时，独立输入中的图片和扫描页', chosen) : '';
// Name every file that would be sent and what for. Files other than the signed ones carry no earlier permission.
const uses = { draft: ['本次出稿', 'blue'], replay: ['仅用于原问题回放', 'amber'], '': ['不再使用', 'gray'] };
const swapped = { added: '新增', edited: '内容已换', same: '没有变化', earlier: '登记问题时的版本' };
function inputs({ input: f, signed }) {
  const known = typeof f.allowed === 'boolean', replay = f.files.some(v => v.use === 'replay');
  const list = f.changed || replay ? `<section class="rc-card" data-input>
    <h3>试做输入 ${f.changed ? pill('和上次签认时不同', 'amber') : pill('和上次签认时相同', 'green')}</h3>
    ${f.files.map(v => `<p>${e(v.name)} ${pill(...uses[v.use])}${swapped[v.state] ? ' ' + pill(swapped[v.state], 'gray') : ''}</p>`).join('')}</section>` : '';
  const again = (replay ? '标为“仅用于原问题回放”的文件也会交给模型，用来核对登记过的问题。' : '') +
    (replay && f.replayPictures ? '回放只读取文字和表格，不识别图片。' : '');
  return list + (f.changed ? notice('确认后，标为“本次出稿”的文件会交给模型。' + again +
      `仍按上次的交付范围“${signed.scope}”和要求出稿，试做需要重新签认。范围或要求也要改的，请到试做页重新试做。`, 'amber') +
      link('step', '到试做页核对输入', 3) :
    notice('用上次签认的那份输入重新出稿' + (f.pictures && known ? `，沿用上次的选择，${f.allowed ? '允许模型按需识别其中的图片' : '不识别其中的图片'}` : '') +
      '。结果完全一致就沿用试做签认。' + again)) +
    (f.pictures && !known ? look('trialImages', '重跑试做时，试做输入中的图片和扫描页', null) : '');
}
const allowed = (d, name = 'images') => d[name] ? d[name] === 'yes' : undefined;
const dialogTitle = { trial: '核对改动并重跑', sign: '核对重跑后的变化' };
function changed() {
  const r = space().recheck;
  modal(dialogTitle.trial, `<p>${e(r.signed.by)} 在 ${date(r.signed.time)} 签认了 r${r.signed.rev}。之后的改动都在下面。</p>
    ${r.changes.map(c => `<section class="rc-card" data-change><h3>${e(c.title)} ${pill(edits[c.state], 'blue')}</h3>
      ${c.fields.map(f => pair(f.field, f.before, f.after)).join('')}</section>`).join('') || notice('定义没有改动。')}
    ${r.blocked.length ? r.blocked.map(t => notice(t, 'amber')).join('') + link('step', '去处理', 2) :
      r.input.problem ? notice('试做输入和上次签认时不同。' + r.input.problem, 'amber') + link('step', '到试做页处理', 3) :
      form('recheck', hidden('basis', r.basis) + inputs(r) +
        (r.exam ? notice('试做签认后，接着用封存的独立输入重跑验收。参考稿和期望结果不发给模型。') + sight(r) : '') + check('checked', `以上改动${r.input.changed ? '和试做输入' : ''}符合预期，按改动后的定义重跑。`),
      '允许模型处理并重跑', btn('close', '取消'))}`, 'wide-dialog');
}

export function changesOn(page, names) {
  const rows = [...page.changes, ...page.reworded];
  return rows.length ? `<div class="rc-diff">${rows.map(c => pair(c.label, c.before, c.after, about(c, names))).join('')}</div>` : '';
}
export const pageMark = page => page ? mark(page.state) : '';

export function comparison(found) {
  const list = (name, rows) => rows.length ? `<h4>${name}</h4>${rows.map(t => `<p>${e(t)}</p>`).join('')}` : '';
  const pages = found.pages.filter(p => p.state !== 'same');
  const same = found.pages.length - pages.length;
  return `<div class="rc-result"><p>${mark(found.state)} ${same ? `另有 ${same} 页与上次签认时相同。` : ''}</p>
    ${[...found.decisions, ...found.reworded].map(d => pair(d.label, d.before, d.after, about(d, found.names))).join('')}
    ${pages.map(p => `<section class="rc-card"><h3>第 ${p.number} 页 · ${e(p.title)} ${mark(p.state)}</h3>${changesOn(p, found.names)}</section>`).join('')}
    ${list('少了的页面', found.removed.map(p => `第 ${p.number} 页 · ${p.title}`))}
    ${list('新出现的缺口', found.notes.added)}${list('不再出现的缺口', found.notes.dropped)}</div>`;
}

async function signTrial(images) {
  const key = space().gates.trial;
  const found = space().recheck?.trial ? await fetchData('recheck', { part: 'trial' }) : null;
  const wiki = space().attempts.find(t => t.id === key)?.agentRun?.wikiReview?.length
    ? (await fetchData('attempt', { key })).wikiTrace : null;
  if (wiki && (!wiki.reviews?.length || wiki.gap || wiki.mustReview)) throw Error('请先核对知识授权、原文和当前版本，再确认试做。');
  modal(dialogTitle.sign, (found ? comparison(found) : notice('这份试做稿还没有签认，请打开核对。')) +
    link('step', '打开整份试做稿', 3) +
    (space().gates.canConfirmTrial ? form('recheckSign', hidden('trial', key) + (wiki ? scopePanel(wiki, true) : '') +
      area('why', '核对说明', '', '写下变化是否符合预期', 2, 'required maxlength="800"') +
      (space().recheck?.exam ? notice('签认后接着用封存的独立输入重跑验收，输入交给模型处理。') + sight(space().recheck, images) : ''),
    space().recheck?.exam ? '签认并重跑独立验收' : '签认试做', btn('close', '取消')) :
      notice('这份稿子有未通过的检查，暂时不能签认。请先处理问题。', 'amber')), 'wide-dialog');
}

async function regrade(allowImages) {
  progress('正在用封存的独立输入重跑验收…');
  await update('recheck', { stage: 'validate', consent: true, ...(allowImages === undefined ? {} : { allowImages }) }, () => B.go(4));
  await B.handlers.signSheet();
}
// The host names the next step after every save. Stop as soon as it needs a person.
async function next(images) {
  const step = space().recheck?.next;
  if (step === 'validate') await regrade(images);
  else if (step === 'sign') await signTrial(images);
}

const startExam = () => modal('重跑独立验收', form('recheckExam',
  notice('用封存的独立输入重新出稿，输入交给模型处理。参考稿和期望结果不发给模型。') + sight(space().recheck),
  '允许模型处理并重跑', btn('close', '取消')));

handlers({ recheck: changed, recheckSign: () => signTrial(), recheckExam: startExam });
forms({
  recheckExam: d => regrade(allowed(d)),
  recheck: async d => {
    progress('正在按改动重新出稿，并与签认过的稿子对照…');
    const trialImages = allowed(d, 'trialImages');
    await update('recheck', { stage: 'trial', basis: d.basis, checked: d.checked, consent: true,
      ...(trialImages === undefined ? {} : { trialImages }) });
    await next(allowed(d));
  },
  recheckSign: async d => {
    if (d.trial !== space().gates.trial) throw Error('请重新打开当前试做稿');
    const wikiDecisions = scopeAnswers(d);
    await update('proof', { why: d.why, ...(wikiDecisions.length ? { wikiDecisions } : {}) });
    await next(allowed(d));
  },
});
