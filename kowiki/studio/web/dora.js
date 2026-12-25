import { subject, flowData, sourceFunction } from './definitions.js';
import {
  U,
  $,
  $$,
  esc,
  ic,
  ico,
  btn,
  display,
  cut,
  badge,
  pill,
  date,
  tip,
  label,
  opts,
  submit,
  modal,
  close,
  confirmDo,
  act,
  form,
  op,
  navigate,
  download,
  titlebar,
  empty,
  words,
  toast,
} from './ui.js';
import { evidenceLink, sourceName } from './sources.js';
import { isDecision } from './definitions.js';
import { sliceTabs, interviewSlice } from './interview-map.js';
import { topicRoute } from './action-view.js';
const prompt = (key) => U.s.interviewGuide[key].map(esc);
const seq = () => Object.keys(U.s.interviewGuide);
const categories = {
  both: '原文与专家一致',
  conflict: '原文与专家有差异',
  doc_only: '原文被排除',
  expert_only: '仅专家支持',
  guess_rejected: '未采纳推测',
  pending: '待确认',
};
const nameOf = (id) => subject(id)?.label || id;
const options = () =>
  Object.entries(flowData().nodes)
    .filter(([k]) => isDecision(k))
    .map(([k, v]) => [k, v.label || k]);
const current = () => U.s.conversations.find((c) => c.id === U.thread);
const developer = () => U.s.role === 'developer';
const owned = (c) => developer() && c.author === U.s.user;
const editable = (c) => owned(c) && ['draft', 'returned'].includes(c.status);
const ask = (x, notice, after) => op({ kind: 'interview', ...x }, notice, after);
const context = () => (U.doraPlan?.pid === U.pid ? U.doraPlan : {});
function newThread(id, ev) {
  if (U.s.agentRun) {
    const route = topicRoute(id) || topicRoute();
    if (route) window.open(route, '_blank', 'noopener');
    else modal('暂时无法访谈', '<p>请使用已获该 Agent 访问权限的账号。</p>');
    return;
  }
  const ledger = options();
  if (!developer()) {
    if (U.info.demoUser) {
      U.doraPlan = { pid: U.pid, id, ev };
      modal(
        '以开发者身份访谈',
        `<p>开发者可以发起访谈并评审。本次为合成演示，不能发布到业务项目。</p><div class="actions end">${btn('close', '取消')}${btn('demoDeveloper', '切换为演示开发者', 'swap', 'primary')}</div>`,
        'small'
      );
    } else
      modal(
        '需要开发者身份',
        `<p>开发者可以发起访谈、修订并逐条确认。</p>${btn('account', '账号与身份', 'user')}`,
        'small'
      );
    return;
  }
  if (!ledger.length) {
    modal(
      '没有可访谈的决策事项',
      `<p>当前项目没有已绑定的决策事项。请先核对 Agent 定义中的业务问题与对象。资料观察仍可先在知识总览记录。</p>${btn('nav', '知识总览', 'book', 'primary', 'knowledge')}`
    );
    return;
  }
  const valid = ledger.some(([k]) => k === id);
  const refs = Object.values(U.s.docs).filter((d) => ['input', 'reference', 'history'].includes(d.role));
  let ref = refs.some((d) => d.ref === ev?.ref) ? ev.ref : '';
  modal(
    '发起专家访谈',
    `<form class="vform" data-form="beginInterview">
 ${id && !valid ? tip('当前选择为业务对象，请指定此次访谈关联的决策点。', 'warn') : ''}
 ${label('决策事项', `<select name="object" required>${opts([['', '选择决策事项'], ...ledger], valid ? id : ledger[0][0])}</select>`)}
 ${label('主题', '<input name="title" maxlength="120" placeholder="默认采用决策事项名">')}
 ${label('用于核对的原文', `<select id="interview-doc" name="ref">${opts([['', '从本体定义开始'], ...refs.map((d) => [d.ref, d.name + ' · ' + d.ref])], ref)}</select>`)}
 <div id="interview-location" ${ref ? '' : 'hidden'}>${label('位置', `<input name="location" value="${esc(ref ? ev.location : '')}" placeholder="例如 工作表!C2、slide:3 或 line:1">`)}</div>
 ${tip('系统按当前定义和原文列出待核草稿。专家逐条校正，未确认的内容暂存于访谈。')}
 <div class="actions end">${btn('close', '取消')}${submit('开始访谈')}</div></form>`
  );
}
function lifecycle(c) {
  if (c?.status === 'rehearsed')
    return tip('本记录为模拟问答，仅供项目试跑。未获真实专家确认，不能发布或直接采用。', 'warn');
  const phase =
    c && ['submitted', 'approved', 'active'].includes(c.status)
      ? ['submitted', 'approved', 'active'].indexOf(c.status) + 2
      : c && Object.keys(c.answers).length === 4
        ? 1
        : 0;
  return `<div class="dora-life">${['专家访谈', '逐条核对', '评审', '项目选版', '已采用'].map((t, i) => `<span class="${i < phase ? 'done' : i === phase ? 'now' : ''}"><i>${i < phase ? ic('check', 12) : i + 1}</i>${t}</span>`).join('')}</div>`;
}
function guide() {
  const canStart = developer() || U.info.demoUser;
  return `<section class="dora-guide"><div class="guide-copy"><span class="kicker">DORA　/　知识获取</span><h2>从一次改判，问清专家怎么做选择</h2>
 <p>选一个会改变方案的决定。从原文和当前定义起草，请专家补上判断依据、边界与例外。只有经过评审、选入项目的规则定义才会被下次出稿使用。</p>
 <div class="actions">${canStart ? btn('doraNew', '发起访谈', 'add', 'primary') : ''}${btn('nav', '查看项目定义', 'graph', '', 'graph')}</div></div>
 <div class="interview-guide-grid">${seq().map((k, i) => `<article><i>${k}</i><h3>${prompt(k)[0]}</h3><p>${prompt(k)[1]}</p><small>${prompt(k)[2]}</small></article>`).join('')}</div>
 ${U.s.demo ? tip('开发者可以演练访谈与评审。模拟记录只在合成项目中生效。') : ''}</section>`;
}
function sidebar() {
  return `<div class="dora-panel card"><div class="pushrow panel-heading"><h3>访谈记录</h3>${pill(U.s.conversations.length)}</div>
 <div class="thread-list scroll" data-scroll="threads">${
   U.s.conversations
     .map(
       (
         c
       ) => `<button class="thread ${c.id === U.thread ? 'current' : ''}" data-act="doraThread" data-arg="${esc(c.id)}">
 <div class="pushrow">${badge(c.status)}<small>${Object.keys(c.answers).length} / 4</small></div>
 <b>${esc(c.title)}</b><small>${esc(c.author)} · ${date(c.time)}</small>
 </button>`
     )
     .join('') || empty('还没有可见访谈', '可以从知识条目、决策点或这里开始。', 'interview')
 }</div></div>`;
}
function stepForm(c) {
  const key = U.interviewStep,
    seed = c.prompts[key],
    answer = c.answers[key] || '',
    verdict = c.verdicts[key];
  if (!key || !seed) return '';
  const { choices, limit } = c.responseOptions[key];
  const v = verdict?.verdict;
  const q = prompt(key);
  const canCompare = seed.text && seed.basis === 'doc';
  const candidates = Object.entries(choices);
  return `<div class="current-topic"><div class="prompt"><span class="topic-letter">${key}</span><div><h3>${q[1]}</h3><p>${q[2]}</p></div></div>
 ${seed.text ? `<div class="draft-box"><div class="pushrow">${pill(canCompare ? '原文摘录' : '待核草稿', canCompare ? 'green' : 'amber')}<small>${esc(cut(seed.source, 65))}</small></div><p class="prose">${esc(seed.text)}${seed.clipped ? '…' : ''}</p></div>` : ''}
 <form data-form="answerInterview" class="vform">
 <input type="hidden" name="step" value="${key}">
 <div class="verdicts">${candidates.map(([k, t]) => `<label><input type="radio" required value="${esc(k)}" name="verdict" ${k === v ? 'checked' : ''}><span>${esc(t.label)}</span></label>`).join('')}</div>
 ${label('专家确认的表述', `<textarea id="reply-dora" name="answer" rows="4" maxlength="${limit}" required placeholder="补充适用范围、反例与判断依据">${esc(answer)}</textarea>`)}
 <div id="verdict-note" ${choices[v]?.note ? '' : 'hidden'}>${label('为什么修正或排除', `<textarea name="note" maxlength="500" rows="2" ${choices[v]?.note ? 'required' : ''} placeholder="写明原说法的适用边界，或解释冲突。">${esc(verdict?.note)}</textarea>`)}</div>
 ${key === 'R' && U.s.controls?.[c.object] ? `<div class="pushrow">${btn('trialInterview', '拿当前决策做对照', 'swap', 'slim', c.object)}<small>试改一项，追问结论何时改变。</small></div>` : ''}
 <div class="pushrow"><small>${seq().indexOf(key) + 1} / 4 · 保留每次修订</small>${submit('确认并继续')}</div>
 </form></div>`;
}
function answerCard(c, k, check = false) {
  const v = c.verdicts[k];
  if (!v) return '';
  const editableHere = editable(c);
  return `<article class="answer-card">
 <div class="pushrow"><div class="inline"><span class="topic-letter">${k}</span><b>${prompt(k)[0]}</b>${pill(c.simulation_only ? '模拟回答' : categories[v.category], v.category === 'conflict' ? 'amber' : v.category === 'both' ? 'green' : '')}</div>${editableHere ? btn('doraStep', '修改', 'edit', 'link slim', k) : ''}</div>
 ${c.questions?.[k] ? `<p class="prose"><b>访谈问题</b>　${esc(c.questions[k])}</p>` : ''}
 <p class="prose">${c.questions?.[k] ? (c.simulation_only ? '<b>模拟回答</b>　' : '<b>专家回答</b>　') : ''}${esc(c.answers[k])}</p>
 ${v.note ? `<details open><summary>${esc(c.simulation_only ? '模拟回答' : c.responseOptions[k]?.choices[v.verdict]?.label || '已保存回答')}的依据</summary><p>${esc(v.note)}</p><small>原说法　${esc(c.prompts[k]?.text)}</small></details>` : ''}
 ${check ? `<label class="check"><input type="checkbox" name="confirmed" required value="${k}">确认本条内容</label>` : ''}
 </article>`;
}
function reviewAnswers(c) {
  return `<form data-form="submitInterview" class="vform">
 ${tip('请逐条核对本次最终表述，确认原文、判断依据与适用范围。提交后进入评审。')}
 ${seq().map((k) => answerCard(c, k, true)).join('')}
 ${label('满足什么条件算做对了', `<textarea name="accept" maxlength="400" required rows="3" placeholder="列出必须说明的依据、结论和待核条件">${esc(c.accept)}</textarea>`)}
 <div class="actions end">${submit('提交评审')}</div></form>`;
}
function compose(c) {
  let next = seq().find((k) => !c.answers[k]);
  if ((!U.interviewStep || U.interviewStep === 'confirm') && next) U.interviewStep = next;
  const key = U.interviewStep || 'confirm';
  const steps = [...seq(), 'confirm'];
  return `<div class="dora-work"><div class="topic-tabs">${steps.map((k) => `<button data-act="doraStep" data-arg="${k}" class="${key === k ? 'current' : ''}" ${k === 'confirm' && next ? 'disabled' : ''}>${c.answers[k] ? ic('check', 14) : ''}${k === 'confirm' ? '逐条核对' : k + ' ' + prompt(k)[0]}</button>`).join('')}</div>
 ${key === 'confirm' ? reviewAnswers(c) : stepForm(c)}
 </div>`;
}
function right(c) {
  if (U.sliceTab === 'map')
    return `<aside class="dora-context at-slice-view">${sliceTabs()}${interviewSlice(c)}</aside>`;
  const refs = c.evidence ? [c.evidence] : [];
  const all = Object.values(U.s.knowledge?.entries || {}).filter(
    (e) =>
      e.object === c.object && e.id !== c.id && ['hypothesis', 'observed', 'open', 'method'].includes(e.basis)
  );
  return `<aside class="dora-context">${sliceTabs()}
 <div class="pushrow"><h3>决策卡</h3>${pill(Object.keys(c.answers).length + ' / 4')}</div>
 ${seq().map((k) => `<div class="mini-answer"><b>${k}　${prompt(k)[0]}</b><p>${esc(cut(c.answers[k], 140) || '尚待确认')}</p></div>`).join('')}
 <div class="actions">${btn('openObject', '查看决策图', 'graph', 'slim', c.object)}${btn('doraLog', '变更记录', 'time', 'slim', c.id)}</div>
 ${refs.length ? `<hr><h4>核对原文</h4>${refs.map(evidenceLink).join('')}` : ''}
 ${
   all.length
     ? `<hr><h4>已有知识</h4>${all
         .slice(0, 5)
         .map(
           (e) =>
             `<details><summary>${esc(e.title)}</summary><p class="prose">${esc(display(e.answer))}</p></details>`
         )
         .join('')}`
     : ''
 }
 </aside>`;
}
function reviewBlock(c) {
  let tools = '';
  if (c.status === 'submitted') {
    if (developer())
      tools = `<div class="actions">${btn('doraReview', '退回补充', 'back', '', 'return')}${btn('doraReview', '评审并发布规则定义', 'check', 'primary', 'approve')}</div>`;
  }
  if (c.status === 'approved')
    tools = U.s.selection.ontology
      ? tip('原项目保持当前发布版。请由开发者在开发工作台的新版草稿中复核这份规则定义，重新验收后发布。')
      : `${tip('规则定义已通过评审。采用后，项目会固定使用此版本，已有数值规则保持原样。')}${developer() ? btn('doraActivate', '采用到当前项目', 'check', 'primary', c.id) : ''}`;
  if (c.status === 'active')
    tools = `${tip('项目已采用 v' + c.version + '，下次生成会带入已审核的规则定义。可在对话中询问“本次采用了哪些规则定义”。', 'good')}<div class="actions">${btn('nav', '回到工作台', 'layout', '', 'work')}${btn('nav', '重新评测', 'score', '', 'report')}${sourceFunction(c.release, c.version) ? btn('graphDefinition', '查看规则定义', 'fn', '', 'fn:' + sourceFunction(c.release, c.version)[0]) : ''}</div>`;
  return `<div class="dora-work vstack">
 ${tools}
 ${c.proposal ? `<details class="review-preview"><summary>规则定义原文 · ${esc(c.digest.slice(0, 12))}</summary><pre class="prose">${esc(c.proposal)}</pre></details>` : ''}
 ${seq().map((k) => answerCard(c, k)).join('')}
 ${c.accept ? `<div><b>验收条件</b><p class="prose">${esc(c.accept)}</p></div>` : ''}
 ${c.comment ? `<div><b>审核意见 · ${esc(c.reviewer)}</b><p class="prose">${esc(c.comment)}</p></div>` : ''}
 ${developer() && !U.s.demo && ['approved', 'active'].includes(c.status) ? btn('doraMethod', '下载已发布的规则定义', 'download', '', c.id) : ''}
 </div>`;
}
function thread(c) {
  const edit = editable(c);
  return `<div class="interview-top"><div><div class="inline">${badge(c.status)}${U.s.demo || c.simulation_only ? pill('模拟访谈', 'amber') : ''}</div><h2>${esc(c.title)}</h2><small>${esc(nameOf(c.object))}　·　${esc(c.author)}　·　${date(c.time)}</small></div>${ico('doraExport', 'download', '下载访谈记录', c.id)}</div>
 ${lifecycle({ ...c, status: c.status })}
 ${c.status === 'returned' ? tip('退回意见　' + c.comment, 'warn') : ''}
 <div class="dora-body">${edit ? compose(c) : reviewBlock(c)}${right(c)}</div>`;
}
export function dora() {
  if (U.s.agentRun) return titlebar('DORA 专家访谈', '可从本体图谱选择决策或动作。对话只对本人可见。', btn('doraNew', '开始访谈', 'interview', 'primary'));
  if (!current()) {
    U.thread = U.s.conversations[0]?.id || '';
    U.interviewStep = '';
  }
  const c = current();
  return `${titlebar(
    'DORA 专家访谈',
    '确认判断依据与例外，评审通过后按版本采用。',
    developer() ? btn('doraNew', '发起访谈', 'add', 'primary') : ''
  )}
 <div class="dora-grid">${sidebar()}<div class="interview-panel card scroll" data-scroll="dora-${esc(U.thread)}-${esc(U.interviewStep)}">${c ? thread(c) : guide()}</div></div>`;
}
function review(op) {
  const c = current(),
    pass = op === 'approve';
  modal(
    pass ? '评审 · 发布规则定义' : '退回专家补充',
    `<form data-form="reviewInterview" class="vform">
 <input type="hidden" name="op" value="${op}"><input type="hidden" name="digest" value="${esc(c.digest)}">
 <div class="inline">${badge(c.status)}<b>${esc(c.title)}</b></div>
 <pre class="quote-source">${esc(c.proposal)}</pre>
 ${pass ? label('发布版本', '<input name="version" value="1.0.0" required>') : ''}
 ${label('评审意见', '<textarea name="comment" required maxlength="600" rows="3" placeholder="记录适用边界、回放情况和风险"></textarea>')}
 ${pass ? `<label class="check"><input name="checked" type="checkbox" required>已复核判断依据、反例、适用范围及脱敏结果</label>${tip(U.s.demo ? '本次模拟发布只对合成示例有效。' : '发布到本项目的版本库。需要另行选版才能进入出稿。')}` : ''}
 <div class="actions end">${btn('close', '取消')}${submit(pass ? '确认发布' : '退回')}</div></form>`
  );
}
function verdictChanged() {
  const el = $('form[data-form="answerInterview"]');
  if (!el) return;
  const key = el.elements.step.value;
  const choice = current().responseOptions[key].choices[el.elements.verdict.value];
  if (choice?.copy) el.elements.answer.value = current().prompts[key].text;
  const note = !!choice?.note;
  $('#verdict-note').hidden = !note;
  el.elements.note.required = note;
}
document.addEventListener('change', (e) => {
  if (e.target.matches('input[name="verdict"]')) verdictChanged();
});
U.inputs['reply-dora'] = (v, el) => {
  const selected = el.form.querySelector('input[name="verdict"]:checked');
  const key = el.form.elements.step.value;
  if (selected && current().responseOptions[key].choices[selected.value]?.copy && v !== current().prompts[key].text) {
    selected.checked = false;
    verdictChanged();
  }
};
U.changes['interview-doc'] = (v) => {
  $('#interview-location').hidden = !v;
  $('#interview-location input').required = !!v;
};
// Toggling the graph must not replace the interview form or its unsaved explanation.
function changeSlice(update) {
  const pane = $('.dora-context'),
    c = current();
  if (!pane || !c) return;
  const memory = $('.at-slice-ops', pane)?.scrollTop || 0;
  Object.assign(U, update);
  pane.outerHTML = right(c);
  const list = $('.at-slice-ops');
  if (list) list.scrollTop = memory;
}
act({
  sliceView: (value) => changeSlice({ sliceTab: value }),
  slicePick: (k) => changeSlice({ sliceImpl: U.sliceImpl === k ? '' : k }),
  doraNew: () => newThread(),
  askObject: (id, _, __, ev) => newThread(id, ev),
  interviewSource: (arg) => {
    const [ref, location] = JSON.parse(arg);
    newThread(null, { ref, location });
  },
  demoDeveloper: async () => {
    const { id, ev } = context();
    await U.handlers.switch('developer');
    newThread(id, ev);
  },
  doraStep: (k) => {
    U.interviewStep = k;
    U.render();
  },
  doraThread: (k) => {
    U.thread = k;
    U.sliceImpl = '';
    U.interviewStep = '';
    navigate('dora');
  },
  doraReview: review,
  doraActivate: (id) =>
    confirmDo(
      '采用审核通过的规则定义',
      '本项目会固定使用 v' + current().version + ' 的规则定义。数值计算和其他项目不会改变。',
      () => ask({ op: 'activate', id }, '已加入当前项目的选版'),
      '采用此版本'
    ),
  doraExport: (id) => download('interview', { id }),
  doraMethod: (id) => download('method', { id }),
  doraLog: () =>
    modal(
      '变更记录',
      current()
        .log.slice()
        .reverse()
        .map(
          (x) =>
            `<article class="log-line"><div class="pushrow"><b>${esc(U.s.interviewGuide[x.step]?.[0] || { submit: '提交评审', approve: '审核发布', return: '退回', activate: '项目选版' }[x.step])}</b><small>${esc(x.actor || current().author)} · ${date(x.time)}</small></div><p class="prose">${esc(x.comment || x.answer || x.accept || '')}</p></article>`
        )
        .join('') || empty('还没有保存过回答')
    ),
});
form({
  beginInterview: async (f) => {
    await ask({ op: 'start', ...f }, '已生成待核草稿', (s) => {
      U.thread = s.conversations[0].id;
      U.interviewStep = 'D';
      U.doraPlan = null;
    });
    navigate('dora');
  },
  answerInterview: (f) =>
    ask({ op: 'answer', id: U.thread, ...f }, '回答已保存', (s) => {
      const c = s.conversations.find((c) => c.id === U.thread);
      U.interviewStep = seq().find((k) => !c.answers[k]) || 'confirm';
    }),
  submitInterview: (f, el) =>
    ask(
      {
        op: 'submit',
        id: U.thread,
        accept: f.accept,
        confirmed: Object.fromEntries(
          new FormData(el).getAll('confirmed').map((k) => [k, current().answers[k]])
        ),
      },
      '已提交评审',
      () => {
        U.interviewStep = '';
      }
    ),
  reviewInterview: (f) =>
    ask(
      { ...f, id: U.thread, checked: f.checked === 'on' },
      f.op === 'approve' ? '已通过评审，等待项目选版' : '已退回补充'
    ),
});
