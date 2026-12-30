// A conversation with DSH beside the workbench. The server keeps the record and every decision; this file shows them.
import {
  B, $, $$, area, btn, canEdit, check, close, current, date, e, fetchData, form, forms, handlers, hidden, ic, ico,
  line, modal, pill, run, send, space, toast,
} from './build-base.js';

const kinds = { report:'谈评测差异', ontology:'谈本体', learning:'一起学习' };
const states = { running:['DSH 正在处理', 'blue'], asking:['等你回答', 'amber'], working:['后台进行中', 'blue'],
  idle:['轮到你了', 'green'], stopped:['已停止', 'gray'], failed:['已中断', 'amber'], dropped:['已放弃', 'gray'] };
const steps = { read_definition:'读当前定义', read_difference:'读评测差异', read_source:'查原文', read_ontology:'读本体',
  propose_change:'起草修改', propose_ontology:'起草本体修改', start_replay:'启动重跑', replay_status:'看重跑结果',
  learning_status:'看学习进度', continue_learning:'继续学习', draft_answer:'整理纪要', compare_case:'对照追加的项目' };
// These already leave their own mark in the record. Only a refusal is worth a line.
const marked = ['propose_change', 'propose_ontology', 'start_replay', 'continue_learning', 'draft_answer', 'compare_case'];
const works = { replay:'重跑历史案例', learning:'学习资料', compare:'对照追加的项目' };
const dimensions = { D:'D · 判断什么', O:'O · 有哪些选择', R:'R · 依据什么规则', A:'A · 之后怎么做', dialogue:'访谈纪要' };
const outcomes = { pending:'待你复核', merge:'已合入', return:'已退回', cancel:'已撤回', dismiss:'已撤回', stale:'定义已变，需重新提出' };
const live = state => ['running', 'asking', 'working'].includes(state);
const T = { id:null, agent:null, view:null, last:0, timer:null, asked:'', typing:false };
const memory = () => 'koTalk:' + T.agent;
const panel = () => $('#talk');

function words(text) {
  return e(text).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').split(/\n{2,}/).map(part => `<p>${part.replaceAll('\n', '<br>')}</p>`).join('');
}

// Records arrive in order and are never edited, so the log only grows.

function settle({ proposals, interviews }) {
  for (const card of $$('[data-draft]', panel())) if ($('form', card) && interviews[card.dataset.draft] !== card.dataset.plan)
    retire(card.dataset.draft, '这份纪要没有记录。访谈已答复，或问题已更新');
  for (const card of $$('[data-proposal]', panel())) {
    const status = proposals[card.dataset.proposal];
    card.dataset.status = status || '';
    $('.tk-status', card).textContent = outcomes[status] || '';
    $('[data-act=talkReview]', card).lastChild.textContent = status === 'pending' ? '看重跑结果并决定' : '查看';
  }
}
function retire(decision, text) {
  for (const card of $$('[data-draft]', panel())) if (card.dataset.draft === decision && $('form', card))
    card.innerHTML = `<b>访谈纪要</b><small>${e(text)}</small>`;
}
function entry(row) {
  if (row.kind === 'user') return `<div class="tk-me">${words(row.text)}</div>`;
  if (row.kind === 'assistant') return `<div class="tk-dsh">${words(row.text)}</div>`;
  if (row.kind === 'question') return `<div class="tk-dsh">${row.questions.map(q => `<p>${e(q.question)}</p>`).join('')}</div>`;
  if (row.kind === 'answer') return `<div class="tk-me">${row.answers.map(a =>
    `<p>${e([...a.selected, a.custom].filter(Boolean).join('。'))}</p>`).join('')}</div>`;
  if (row.kind === 'work') return `<div class="tk-event" data-work="${e(row.state)}">${row.state === 'started' ? '开始' + works[row.label]
    : row.ok ? works[row.label] + '已结束' : works[row.label] + '没有完成。' + e(row.error || '')}</div>`;
  if (row.kind === 'note') return `<div class="tk-event" data-note="${e(row.state || '')}">${e(row.text)}</div>`;
  if (row.kind === 'proposal') return `<section class="tk-card" data-proposal="${e(row.key)}">
    <b>${row.about === 'ontology' ? '一组本体修改' : '一处说明修改'}</b><small class="tk-status"></small>
    ${btn('talkReview', '查看', 'eye', 'slim', JSON.stringify([row.about, row.key]))}</section>`;
  if (row.kind === 'draft') return `<section class="tk-card" data-draft="${e(row.decision)}" data-plan="${e(row.plan)}">${form('talkConfirm',
    `<b>请核对这份访谈纪要</b><small>可以直接改。确认之后才会记录。</small>` + hidden('decision', row.decision) + hidden('draft', row.n) +
    Object.entries(row.fields).map(([key, text]) =>
      area('field-' + key, (dimensions[key] || key) + '　' + row.questions[key], text, '', 3, 'required maxlength="4000"')).join('') +
    `<details><summary>你的原话</summary>${row.quotes.map(q => `<blockquote>${e(q)}</blockquote>`).join('')}</details>`,
    '确认记录并继续')}</section>`;
  return '';
}
function append(rows) {
  const log = $('#talk-log');
  const near = log.scrollHeight - log.scrollTop - log.clientHeight < 90;
  for (const row of rows) {
    if (row.kind === 'step' && row.ok && marked.includes(row.tool)) continue;
    if (row.kind === 'step') {
      let list = log.lastElementChild;
      if (!list?.matches('.tk-steps')) {
        log.insertAdjacentHTML('beforeend', '<div class="tk-steps"></div>');
        list = log.lastElementChild;
      }
      const label = steps[row.tool] || '其他操作';
      const text = row.ok ? label : label + '，被退回';
      if (list.lastElementChild?.textContent !== text) list.insertAdjacentHTML('beforeend', `<span ${row.ok ? '' : 'data-refused'}>${e(text)}</span>`);
      continue;
    }
    if (row.kind === 'draft') retire(row.decision, '已有更新的纪要');
    if (row.kind === 'confirmed') retire(row.decision, '已按你确认的内容记录');
    log.insertAdjacentHTML('beforeend', entry(row));
  }
  if (near) log.scrollTop = log.scrollHeight;
}

function question(view) {
  const box = $('#talk-ask'), key = view.question?.request || '';
  if (key === T.asked) return;
  T.asked = key;
  box.innerHTML = !key ? '' : form('talkAnswer', hidden('request', key) + view.question.questions.map((q, i) => `<fieldset>
    <legend>${q.header ? `<small>${e(q.header)}</small>` : ''}${e(q.question)}</legend>
    ${q.options.map(o => `<label class="tk-option"><input type="${q.many ? 'checkbox' : 'radio'}" name="pick-${i}" value="${e(o.label)}">
      <span><b>${e(o.label)}</b>${o.description ? `<small>${e(o.description)}</small>` : ''}</span></label>`).join('')}
    <label class="field"><span>${q.options.length ? '或者自己写' : '你的答复'}</span>
      <textarea name="own-${i}" rows="2" maxlength="4000"></textarea></label></fieldset>`).join(''), '回答');
}

function render(view) {
  const [label, tone] = states[view.state];
  const speaking = live(view.state);
  $('#talk-head').innerHTML = `<div><b>${kinds[view.kind]}</b>${pill(view.work ? '正在' + works[view.work] : label, tone)}</div>
    <div class="tk-tools">${ico('talkList', 'history', '我的对话')}${ico('talkHide', 'close', '收起')}</div>`;
  question(view);
  // A later page of the record may already say what became of a card.
  if (!view.more) settle(view);
  const closed = view.state === 'dropped' || !view.available && !speaking;
  $('#talk-ask').hidden = closed;
  $('#talk-say').hidden = closed || !!view.question;
  $('#talk-say [type=submit]').disabled = speaking && view.state !== 'working';
  $('#talk-foot').innerHTML = [
    speaking ? btn('talkStop', '停止', 'close', 'slim') : '',
    !['dropped'].includes(view.state) && !speaking ? btn('talkDrop', '放弃这次对话', 'trash', 'slim plain') : '',
    closed ? `<small>${view.state === 'dropped' ? '这次对话已放弃，记录保留。' : e(view.closed) + '。'}</small>` : '',
  ].join('');
  panel().dataset.state = view.state;
}

async function catchUp() {
  // DSH works on the same draft. Follow once it rests, unless the person is in the middle of something.
  if (B.busy || $('#modal').open || T.typing) return;
  await current();
  await B.go(B.overview ? 'overview' : B.library ? 'knowledge' : B.step, true);
}

async function poll() {
  clearTimeout(T.timer);
  const id = T.id;
  if (!id || !panel() || space()?.id !== T.agent) return;
  let wait = document.hidden ? 5000 : 1200;
  try {
    const view = await fetchData('talk', { talk:id, after:T.last });
    if (id !== T.id || space()?.id !== T.agent) return;
    T.view = view;
    T.last = view.last;
    append(view.events);
    render(view);
    if (view.more) return poll();
    const resting = !live(view.state) || view.state === 'asking';
    if (resting && view.rev > space().rev) await catchUp();
    if (!live(view.state) && view.rev <= space().rev) return;
  } catch (err) {
    if (err.status === 403) {
      sessionStorage.removeItem(memory());
      return hide();
    }
    wait = 5000;
  }
  T.timer = setTimeout(poll, wait);
}

function hide() {
  clearTimeout(T.timer);
  T.id = null;
  panel()?.remove();
  document.body.classList.remove('talking');
}
function show(id) {
  hide();
  Object.assign(T, { id, agent:space().id, view:null, last:0, asked:'' });
  sessionStorage.setItem(memory(), id);
  document.body.insertAdjacentHTML('beforeend', `<aside id="talk" aria-label="和 DSH 对话"><header id="talk-head"></header>
    <div id="talk-log" role="log" aria-live="polite" tabindex="0"></div><div id="talk-ask"></div>
    <form id="talk-say" data-form="talkSay"><textarea name="text" rows="3" maxlength="4000" required aria-label="对 DSH 说"
      placeholder="说明哪里不对，或者接着问"></textarea><button class="btn primary" type="submit">${ic('send', 16)}发送</button></form>
    <footer id="talk-foot"></footer></aside>`);
  document.body.classList.add('talking');
  return poll();
}

// The page rebuilds itself after every step. The panel lives outside it and returns after a refresh.
export function mountTalk() {
  const s = space();
  T.typing = false;
  if (!s || T.id && T.agent !== s.id) hide();
  // Deciding on a proposal rebuilds the page, so ask the server what became of it.
  if (T.id) return live(T.view?.state) || !T.view ? undefined : poll();
  if (!s?.embeddedDsh) return;
  T.agent = s.id;
  const id = sessionStorage.getItem(memory());
  if (id) return show(id);
}
export function talkButton(kind, name, report = '', extra = '') {
  return space().embeddedDsh && canEdit() ? btn('talkAsk', name, 'chat', extra, JSON.stringify({ kind, report })) : '';
}

const hints = { report:'例如：客户只有口头许可，这里应该写待核', ontology:'例如：合同和借据是两样东西，要分开登记',
  learning:'例如：帮我从已上传的项目学一个能交付的 Agent' };
function begin(kind, report) {
  modal(kinds[kind], form('talkBegin', hidden('kind', kind) + hidden('report', report) +
    area('text', '先说一句', '', hints[kind], 3, 'required maxlength="4000"') +
    check('authorized', '允许在这次对话里把用到的定义、评测差异和学习资料发给 DeepSeek。对话、重跑和学习都会调用模型，独立验收资料不会发送。') +
    '<small>DSH 只能提出修改，合入由你决定。对话只有你能看。</small>', '开始'), 'small-dialog');
}
async function list() {
  const { talks } = await fetchData('talks');
  modal('我的对话', talks.map(t => line('chat', t.title, kinds[t.kind] + ' · ' + date(t.updated),
    pill(states[t.state][0], states[t.state][1]) + btn('talkOpen', '打开', '', 'slim', t.id))).join('') || '<p>还没有对话。</p>', 'small-dialog');
}
const act = async (op, data = {}) => {
  try {
    const reply = await send({ id:T.agent, op, talk:T.id, ...data });
    await poll();
    return reply;
  } catch (err) {
    if (!err.expired) await poll();  // A refusal usually means that this page is behind. Show what replaced it.
    throw err;
  }
};

handlers({
  talkAsk: async arg => {
    const { kind, report } = JSON.parse(arg);
    const { talks } = await fetchData('talks');
    const prior = talks.find(t => t.kind === kind && (t.report || '') === report && t.state !== 'dropped');
    if (!prior) return begin(kind, report);
    close();
    return show(prior.id);
  },
  talkOpen: id => { close(); return show(id); },
  talkList: list,
  talkHide: () => { sessionStorage.removeItem(memory()); hide(); },
  talkStop: () => act('talkStop'),
  talkDrop: () => modal('放弃这次对话', form('talkDrop', '<p>没有合入的修改会撤回，草稿不变。对话记录保留。</p>', '放弃'), 'small-dialog'),
  talkReview: async arg => {
    const [about, key] = JSON.parse(arg);
    await current();
    return B.handlers[about === 'ontology' ? 'evolutionDetail' : 'k-review'](key);
  },
});
forms({
  talkBegin: async data => {
    const { talk } = await send({ id:space().id, op:'talkStart', kind:data.kind, report:data.report || undefined,
      text:data.text, authorized:data.authorized });
    close();
    await show(talk);
  },
  talkSay: async (data, f) => {
    await act('talkSend', { text:data.text });
    f.reset();
  },
  talkAnswer: (data, f) => act('talkAnswer', { request:data.request, answers:T.view.question.questions.map((q, i) => ({
    id:q.id, selected:$$(`[name="pick-${i}"]:checked`, f).map(el => el.value), custom:f.elements['own-' + i].value })) }),
  talkConfirm: async (data, f) => {
    const fields = Object.fromEntries([...new FormData(f)].filter(([k]) => k.startsWith('field-')).map(([k, v]) => [k.slice(6), v]));
    const reply = await act('talkConfirm', { decision:data.decision, draft:Number(data.draft), fields });
    toast(reply.message);
    await act('talkSend', { text:'纪要已确认，请继续。' });
  },
  talkDrop: async () => {
    const reply = await act('talkDrop');
    close();
    toast(reply.message);
  },
});
document.addEventListener('input', ev => {
  if (ev.target.closest('#root')) T.typing = true;
});
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && T.id && live(T.view?.state)) poll();
});
document.addEventListener('keydown', ev => {
  if (ev.key !== 'Enter' || ev.shiftKey || ev.isComposing || !ev.target.matches?.('#talk-say textarea')) return;
  ev.preventDefault();
  if (!$('#talk-say [type=submit]').disabled && ev.target.value.trim()) ev.target.form.requestSubmit();
});
