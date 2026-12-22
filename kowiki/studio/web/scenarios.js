import { subject } from './definitions.js';
import {
  U,
  $,
  act,
  form,
  call,
  btn,
  esc,
  display,
  label,
  opts,
  submit,
  modal,
  close,
  tip,
  pill,
  tabbar,
  byId,
} from './ui.js';
import { artwork } from './drawing.js';

const val = (v, u) => (v == null ? '待核' : display(v) + (u || ''));
const delta = (r) => val(r.before, r.unit) + ' → ' + val(r.after, r.unit);
function control(key) {
  const f = U.s.fields[key];
  const input =
    f.type === 'choice'
      ? `<select name="value">${opts([['', '未知'], ...f.choices], f.value)}</select>`
      : `<input name="value" type="${f.type === 'string' ? 'text' : 'number'}" step="${f.type === 'integer' ? '1' : 'any'}" placeholder="空值表示未知" value="${esc(f.value)}">`;
  return label('试算值 · 原值 ' + val(f.value, f.unit), input);
}
function setup(id, interview = false, key = null) {
  const choices = U.s.controls[id].map((k) => [k, U.s.fields[k].label]);
  key = key || choices[0][0];
  U.trial = { id, interview };
  modal(
    '试改条件 · ' + subject(id).label,
    `<form data-form="tryInput" class="vform">
 ${tip(interview ? '请先写下只改这一项时你会怎样判断，再比较系统给出的结果。试算不会更改输入和工作稿。' : '只改一个条件，检查计算、判断和交付页的变化。所有试算均在项目副本上进行。')}
 <div class="grid2">${label('变化的条件', `<select name="key" id="trial-key">${opts(choices, key)}</select>`)}<div id="trial-value">${control(key)}</div></div>
 ${interview ? label('你的预期与理由', '<textarea name="prediction" rows="3" maxlength="450" required placeholder="哪些条件不变？新结论是什么？为什么？"></textarea>') : ''}
 <div class="actions end">${btn('close', '取消')}${submit('试算影响')}</div></form>`
  );
}
U.changes['trial-key'] = (key) => {
  $('#trial-value').innerHTML = control(key);
};
function newPage(p) {
  const src = byId(p.id);
  return { ...src, items: src.items.map((it) => ({ ...it, ...p.edits.find((x) => x.id === it.id) })) };
}
function figures() {
  const t = U.trial,
    p = t.result.pages.find((v) => v.id === t.page);
  if (!p) return tip('当前幻灯片上的文字与数值没有变化，图示连接关系仍需人工确认。');
  const original = byId(p.id),
    updated = newPage(p);
  return `<div class="pushrow">${tabbar(
    'trialMode',
    [
      ['before', '当前稿'],
      ['after', '试算稿'],
    ],
    t.mode
  )}
 <select aria-label="选择受影响的页面" id="trial-page">${opts(
   t.result.pages.map((v) => [v.id, 'P' + v.number + '　' + v.title + '　· ' + v.edits.length + ' 处变化']),
   p.id
 )}</select></div>
 <div class="trial-page">${artwork(t.mode === 'before' ? original : updated)}</div>
 <details><summary>逐项核对 ${p.edits.length} 处变化</summary>${p.edits.map((x) => `<div class="trial-change"><strong>${esc(x.label)}</strong><small>${esc(U.s.trace[x.token].value)} → ${esc(x.value)}</small></div>`).join('')}</details>`;
}
function results() {
  const { result: r, interview, prediction } = U.trial;
  const changes = r.outputs.filter((v) => v.changed),
    count = r.pages.reduce((n, p) => n + p.edits.length, 0);
  const msg = r.input.label + '　' + delta(r.input);
  modal(
    '条件试算 · 临时副本',
    `<div class="vstack">
 <div class="pushrow"><h3>${esc(msg)}</h3>${pill('r' + r.rev + ' · 未写入', 'blue')}</div>
 <div class="trial-grid"><section class="vstack"><div class="inline">${pill(changes.length + ' 项结果变化', 'violet')}${pill(r.pages.length + ' 页 · ' + count + ' 处变化', 'green')}</div>
 ${r.outputs.map((row) => `<article class="trial-line ${row.direct ? 'primary-step' : ''}"><b>${esc(row.label)}</b><strong>${esc(row.changed ? delta(row) : val(row.after, row.unit) + ' · 不变')}</strong><small>${esc(row.logic)}</small></article>`).join('')}
 </section><section class="vstack" id="trial-panel">${figures()}</section></div>
 ${
   interview
     ? `<form data-form="trialNote" class="vform">${label('你的判断与系统结果是否一致？请留下决定性条件和例外。', `<textarea rows="3" name="text" required maxlength="650">${esc(prediction)}</textarea>`)}
 <small>仅将条件变化和你的解释带回关系回答。请复核项目范围，删除不宜复用的细节。</small>
 <div class="actions end">${btn('trialAgain', '更换条件', 'swap')}${submit('补充到访谈草稿')}</div></form>`
     : `<div class="pushrow"><small>项目数据保持原样。图形关系与空间约束需要另行核对。</small><div class="actions">${btn('trialAgain', '更换条件', 'swap')}${btn('close', '完成', '', 'primary')}</div></div>`
 }
 </div>`,
    'wide'
  );
}
act({
  trial: (id) => setup(id),
  trialInterview: (id) => setup(id, true),
  trialAgain: () => setup(U.trial.id, U.trial.interview, U.trial.result.input.key),
  trialMode: (mode) => {
    U.trial.mode = mode;
    $('#trial-panel').innerHTML = figures();
  },
});
U.changes['trial-page'] = (id) => {
  U.trial.page = id;
  $('#trial-panel').innerHTML = figures();
};
form({
  tryInput: async (f) => {
    const t = U.trial;
    const r = await call('trial', { rev: U.s.rev, object: t.id, key: f.key, value: f.value });
    Object.assign(t, { prediction: f.prediction, result: r, page: r.pages[0]?.id, mode: 'after' });
    results();
  },
  trialNote: (f) => {
    const editor = $('#reply-dora');
    if (!editor || U.trial.result.rev !== U.s.rev) throw Error('访谈已更新，请重新试算。');
    const v = U.trial.result.input,
      statement =
        editor.value.trim() +
        '\n条件对照　' +
        v.label +
        '由' +
        val(v.before, v.unit) +
        '改为' +
        val(v.after, v.unit) +
        '。' +
        f.text.trim();
    if (statement.length > editor.maxLength) throw Error('这段回答太长，请精简例子和判断说明。');
    editor.value = statement.trim();
    editor.dispatchEvent(new Event('input', { bubbles: true }));
    close();
    editor.focus();
  },
});
