// The first page after signing in: only what waits for this person, with the place that settles it.
// The host reads every item from the live release checks. This page neither adds nor hides any.
import { B, $, e, ic, btn, ico, pill, cut, line, empty, fetchData } from './build-base.js';
import { centers, recent } from './centers.js';

const target = (draft, item) => JSON.stringify([draft.id, item.act, item.arg, item.step]);
const row = (draft, item, main) => line(item.owner ? 'user' : main ? 'target' : 'check', item.title,
  [item.owner && (draft.book ? '由 ' + item.owner + ' 维护' : '已分给 ' + item.owner), cut(item.detail || '', 120)].filter(Boolean).join(' · '),
  btn('todoGo', '去处理', 'arrow', main ? 'small primary' : 'small', target(draft, item)), main ? 'amber' : 'gray', 'data-todo');

function card(draft) {
  const now = draft.now.filter(i => !i.owner), rest = [...draft.now.filter(i => i.owner), ...draft.later];
  return `<section class="card pad todo-card" data-draft="${e(draft.id)}">
    <div class="headrow"><h2>${e(draft.name)}　<small>${draft.book ? e(draft.version) : `v${e(draft.version)} · r${draft.rev}`}</small></h2>${pill(draft.label, 'blue')}</div>
    ${now.map((item, i) => row(draft, item, i === 0)).join('')}
    ${rest.length ? `<details ${now.length ? '' : 'open'}><summary>${now.length ? '之后还有' : '还差'} ${rest.length} 项</summary>
      ${rest.map(item => row(draft, item, false)).join('')}</details>` : ''}</section>`;
}

function fill(drafts) {
  const mine = drafts.filter(d => d.mine), others = drafts.filter(d => !d.mine);
  const count = mine.reduce((n, d) => n + d.now.filter(i => !i.owner).length, 0);
  $('#todo-count').textContent = count ? count + ' 件' : '';
  $('#todo-list').innerHTML = (mine.map(card).join('') ||
    empty('现在没有等你处理的事', B.index.role === 'user' ? '可以打开已有项目，或用发布版新建一份。' : '新的反馈、改动和验收会出现在这里。', 'check')) +
    (B.index.previews?.length ? `<p>有 ${B.index.previews.length} 份草稿邀请你试用，<a href="/builder.html#agents">到 Agent 中心打开</a>。</p>` : '') +
    (others.length ? `<details class="todo-others"><summary>团队其他草稿 · ${others.length}</summary>${others.map(card).join('')}</details>` : '');
}

export async function todoPage(head, create) {
  document.title = '待办 · Ko-wiki Studio';
  $('#root').innerHTML = head + `<main class="center hub">${centers('todo')}
    <div class="welcome"><div><h1>等你处理 <span class="count" id="todo-count"></span></h1>
      <p>点开就到能处理的位置，处理完会自动消失。</p></div>
      <div class="actions">${create}${ico('todo', 'refresh', '刷新')}</div></div>
    <div id="todo-list"><p>${ic('refresh', 16)} 正在汇总…</p></div>
    ${recent()}</main>`;
  const list = $('#todo-list');
  const { drafts } = await fetchData('inbox');
  if (list.isConnected) fill(drafts);
}
