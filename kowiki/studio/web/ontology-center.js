// The team's published ontologies. The server owns versions, ids, differences, maintainers and requests.
import { B, $, $$, e, ic, btn, ico, primary, select, check, input, area, hidden, form, date, pill, role,
  modal, close, notice, toast, empty, handlers, forms, watch, progress, fetchData, send } from './build-base.js';
import { centers } from './centers.js';

const types = {string:'文本', integer:'整数', number:'数值', boolean:'是或否', array:'列表', object:'对象'};
const kinds = {object:'对象', property:'属性', relation:'关系'};
const ops = {add:['新增','green'], modify:['修改','amber'], delete:['删除','red']};
const fields = {label:'名称', identity:'唯一标识', description:'含义', type:'类型', unit:'单位', qualification:'适用条件'};
const states = {open:['待处理','amber'], accepted:['已纳入','green'], returned:['已退回','gray']};
let view, serial = 0;
export function clearOntologies() { view = null; }
export const ontologyPath = (...parts) => '/builder.html#ontology' + parts.map(p => '/' + encodeURIComponent(p)).join('');
const back = (label = '全部本体') => `<a class="btn link" href="${ontologyPath()}">${ic('left',16)}${label}</a>`;

const shown = (key, v) => v == null || v === '' ? '未填写' : key === 'type' ? types[v] || v : v;
export const fieldChanges = (r, word = '改为') => r.fields.map(k => `<p><small>${fields[k]}</small> ${e(shown(k, r.before[k]))}
  <span class="on-to">${word}</span> ${e(shown(k, r.after[k]))}</p>`).join('');
export function changeRows(rows) {
  return `<ul class="on-changes">${rows.map(r => `<li>${pill(...ops[r.op])}<div>
    <b>${kinds[r.kind]} · ${e(r.title)}</b>
    ${r.op === 'modify' ? fieldChanges(r) : `<p>${e(summary(r.after || r.before))}</p>`}</div></li>`).join('')}</ul>`;
}
export const summary = d => d.type ? [types[d.type], d.unit, d.description].filter(Boolean).join(' · ') :
  [d.identity && '标识 ' + d.identity, d.description, d.qualification].filter(Boolean).join(' · ');

const count = (rows, kind) => rows.filter(r => r.kind === kind).length;
export const sizes = rows => `${count(rows,'object')} 个对象 · ${count(rows,'property')} 个属性 · ${count(rows,'relation')} 条关系`;

// Overlay the pending edits on the version that is open. Nothing is saved until the server previews them.
// An edit holds only the words that were changed, so it never carries an old value back.
function current() {
  const rows = new Map(view.rows.map(r => [r.id, {...r, mark:''}]));
  for (const [id, edit] of view.edits) {
    const old = rows.get(id);
    rows.set(id, {id, kind:id.split(':')[0], definition:{...old?.definition, ...edit.body},
      mark:edit.op === 'delete' ? 'delete' : old ? 'modify' : 'add'});
  }
  return [...rows.values()];
}
const ownerOf = id => id.slice(id.indexOf(':') + 1).split('.')[0];
// The same rows as a published difference, for the person who is about to send them.
function pending() {
  const rows = current();
  const names = Object.fromEntries(rows.filter(r => r.kind === 'object').map(r => [ownerOf(r.id), r.definition.label]));
  return rows.filter(r => r.mark).map(r => {
    const d = r.definition;
    return {id:r.id, op:r.mark, kind:r.kind, before:original(r.id), after:r.mark === 'delete' ? null : d,
      fields:Object.keys(view.edits.get(r.id).body || {}),
      title:r.kind === 'object' ? d.label : r.kind === 'property' ? names[ownerOf(r.id)] + ' · ' + d.label :
        [names[d.from], d.label, names[d.to]].join(' ')};
  });
}
const mark = r => r.mark ? pill(...ops[r.mark]) : '';

function objectCard(r, rows, editable) {
  const key = ownerOf(r.id), d = r.definition;
  const props = rows.filter(p => p.kind === 'property' && ownerOf(p.id) === key);
  const gone = r.mark === 'delete';
  return `<article class="card on-object" data-gone="${gone}" id="on-${e(key)}">
    <div class="headrow"><h3>${e(d.label)} ${mark(r)}</h3>${!editable ? '' : gone ?
      btn('ontologyUndo','恢复','left','link slim',r.id) :
      `<div class="actions">${btn('ontologyObject','修改','edit','link slim',key)}
        ${ico('ontologyRemove','trash','删除 ' + d.label,r.id)}</div>`}</div>
    ${d.identity ? `<small>唯一标识 · ${e(d.identity)}</small>` : ''}
    ${d.description ? `<p>${e(d.description)}</p>` : ''}
    ${props.length ? `<table><thead><tr><th scope="col">属性</th><th scope="col">类型</th><th scope="col">单位</th>
      <th scope="col">含义</th></tr></thead><tbody>${props.map(p => `<tr data-gone="${p.mark === 'delete'}">
        <th scope="row">${e(p.definition.label)} ${mark(p)}</th><td>${e(types[p.definition.type])}</td>
        <td>${e(p.definition.unit || '')}</td><td>${e(p.definition.description || '')}</td></tr>`).join('')}</tbody></table>` :
      '<p>还没有属性。</p>'}</article>`;
}

function definitions(editable) {
  const rows = current(), objects = rows.filter(r => r.kind === 'object');
  const names = Object.fromEntries(objects.map(r => [ownerOf(r.id), r.definition.label]));
  const lost = new Set(objects.filter(r => r.mark === 'delete').map(r => ownerOf(r.id)));
  const links = rows.filter(r => r.kind === 'relation' && !lost.has(r.definition.from) && !lost.has(r.definition.to));
  return `<div class="section-title"><h2>对象与属性 <span class="count">${objects.length}</span></h2>
      ${editable ? btn('ontologyObject','加对象','add','slim') : ''}</div>
    ${objects.map(r => objectCard(r, rows, editable)).join('') || empty('还没有对象','先加一个对象，再补属性和关系。','cube')}
    <div class="section-title"><h2>对象间关系 <span class="count">${links.length}</span></h2>
      ${editable && objects.length > 1 ? btn('ontologyRelation','加关系','add','slim') : ''}</div>
    ${links.length ? `<section class="card on-links">${links.map(r => `<div data-gone="${r.mark === 'delete'}"><span>
      <b>${e(names[r.definition.from])}</b> ${e(r.definition.label)} <b>${e(names[r.definition.to])}</b> ${mark(r)}
      ${r.definition.qualification ? `<small>${e(r.definition.qualification)}</small>` : ''}</span>
      ${!editable ? '' : r.mark === 'delete' ? btn('ontologyUndo','恢复','left','link slim',r.id) :
        `<span class="actions">${btn('ontologyRelation','修改','edit','link slim',r.id)}
          ${ico('ontologyRemove','trash','删除关系 ' + r.definition.label,r.id)}</span>`}</div>`).join('')}</section>` : '<p>还没有关系。</p>'}`;
}

function requestCard(r, canAnswer) {
  const [label, color] = states[r.status];
  return `<article class="card on-request" data-request="${e(r.status)}" data-state="${e(r.status)}"><div class="headrow">
      <b>${e(r.agent.name)} v${e(r.agent.version)} 提出</b>${pill(label, color)}</div>
    <small>${e(r.by)} · ${date(r.time)} · 基于 ${e(r.base)}</small><p>${e(r.why)}</p>${changeRows(r.changes)}
    ${r.stale ? notice(r.stale,'amber') : ''}
    ${r.answer ? `<p class="on-answer">${e(r.answer.by)} · ${r.answer.version ? '纳入 ' + e(r.answer.version) : '退回'}
      ${e(r.answer.why || '')}</p>` : ''}
    ${canAnswer && r.status === 'open' ? `<div class="actions"><label class="tick"><input type="checkbox" name="ontologyTake"
      value="${e(r.id)}" ${r.stale ? 'disabled' : view.taken.has(r.id) ? 'checked' : ''}><span>纳入新版</span></label>
      ${btn('ontologyReturn','退回','left','slim',r.id)}</div>` : ''}</article>`;
}

function bar() {
  const parts = [view.edits.size && view.edits.size + ' 处修改', view.taken.size && '纳入 ' + view.taken.size + ' 条建议'].filter(Boolean);
  if (!parts.length) return '';
  return `<div class="on-bar" role="status"><span>${ic('edit',17)} ${parts.join('，')}，还没有保存</span>
    <div class="actions">${btn('ontologyDiscard','放弃')}${view.agent ?
      primary('ontologySuggest','提给维护人') : primary('ontologyPreview', view.book ? '核对新版' : '核对首版')}</div></div>`;
}

function directory({ontologies, teams}) {
  const add = teams.length ? primary('ontologyNew','新建共用本体','','add') : '';
  return `<div class="welcome"><div><h1>本体中心</h1>
      <p>团队共用的对象、属性和关系。发布后由多个 Agent 引用，每个 Agent 锁定自己用的那一版。</p></div>${add}</div>
    ${ontologies.length ? `<section class="card-grid">${ontologies.map(r => `<a class="card wiki-book" href="${ontologyPath(r.book)}">
      <div class="headrow"><i>${ic('graph',23)}</i>${pill(r.version,'green')}</div><h2>${e(r.name)}</h2>
      <small>${e(r.team)} · 维护人 ${e(r.owner)}</small>
      <small>${r.objects} 个对象 · ${new Set(r.agents.map(a => a.id)).size} 个 Agent 引用</small>
      <div>${r.requests ? pill(r.requests + ' 条建议待处理','amber') : '查看定义'} ${ic('arrow',16)}</div></a>`).join('')}</section>` :
      empty('还没有共用本体','可以从已学成的 Agent 提取对象，也可以直接填写。','graph')}`;
}

function users(agents) {
  const names = {released:'发布版', draft:'草稿'};
  return agents.length ? `<ul>${agents.map(a => `<li><b>${e(a.name)}</b> v${e(a.version)} ${names[a.state]}
    <small>引用 ${e(a.ontology)}</small></li>`).join('')}</ul>` : '<p>还没有 Agent 引用。</p>';
}

function workbench() {
  const b = view.book, newest = b.versions[0].version === b.version;
  const editable = view.agent || b.canEdit && newest;
  const open = b.requests.filter(r => r.status === 'open'), closed = b.requests.filter(r => r.status !== 'open');
  return `<div class="wiki-return">${view.agent ? `<a class="btn link" href="/?agent=${encodeURIComponent(view.agent)}#work/knowledge">
      ${ic('left',16)}返回 Agent</a>` : back()}<span>${e(b.team)}</span></div>
    <div class="welcome"><div><h1>${e(b.name)} ${pill(b.version,'green')}</h1>
      <p>${sizes(b.rows)}。维护人 ${e(b.owner)}。</p></div>
      <div class="actions">${view.agent ? '' : b.canEdit ? btn('ontologyOwner','移交维护人','user') :
        b.canClaim ? btn('ontologyClaim','接手维护','user') : ''}</div></div>
    ${view.agent ? notice('直接在下面修改，再提给维护人。确认并发新版之前，本体和你的 Agent 都不变。') :
      b.canEdit && !newest ? notice('这是历史版本，只能查看。请在最新版上修改。') :
      !b.canEdit ? notice('需要改动时，请在引用它的 Agent 里提修改建议，由维护人确认后出新版。') : ''}
    <div id="on-moved"></div><div id="on-bar">${bar()}</div>
    <div class="wiki-layout"><aside class="card"><h3>版本</h3>${b.versions.map((v,i) => `<a href="${ontologyPath(b.book,v.version)}"
        aria-current="${v.version === b.version}"><b>${e(v.version)}</b>${i ? '' : pill('最新','green')}
        <small>${e(v.by)} · ${date(v.time)}</small></a>`).join('')}
        <h3>引用它的 Agent</h3><div class="on-users">${users(b.agents)}</div></aside>
      <section>${view.agent ? '' : open.length ? `<div class="section-title"><h2>修改建议 <span class="count">${open.length}</span></h2></div>
          <div data-place="requests">${open.map(r => requestCard(r, b.canEdit && newest)).join('')}</div>` : ''}
        ${b.changes.length ? `<details class="card on-since"><summary>${e(b.version)} 改了什么 · ${b.changes.length} 项 ${ic('down',16)}</summary>
          ${b.note ? `<p>${e(b.note)}</p>` : ''}${changeRows(b.changes)}</details>` : ''}
        <div id="on-definitions">${definitions(editable)}</div>
        ${closed.length && !view.agent ? `<details class="card on-since"><summary>已处理的建议 · ${closed.length} ${ic('down',16)}</summary>
          ${closed.map(r => requestCard(r, false)).join('')}</details>` : ''}</section></div>`;
}

function blank() {
  return `<div class="wiki-return">${back()}<span>${e(view.team)}</span></div>
    <div class="welcome"><div><h1>${e(view.name)} ${pill('未发布','amber')}</h1><p>填好对象后核对，发布为 1.0。</p></div></div>
    <div id="on-bar">${bar()}</div><div id="on-definitions">${definitions(true)}</div>`;
}

function redraw() {
  $('#on-bar').innerHTML = bar();
  $('#on-definitions').innerHTML = definitions(true);
}

/** Lay the edits of an outdated page over the version that is open now. Return what no longer has a place. */
function carry(old) {
  const known = new Set(old.rows.map(r => r.id)), titles = new Map(old.pending.map(r => [r.id, r.title])), lost = [];
  const has = key => key.startsWith('+') ? view.edits.has('object:' + key) : !!original('object:' + key);
  for (const [id, edit] of old.edits) {
    const now = original(id), kind = id.split(':')[0];
    const homeless = known.has(id) ? !now : kind === 'property' ? !has(ownerOf(id)) :
      kind === 'relation' && ![edit.body.from, edit.body.to].every(has);
    if (homeless && edit.op !== 'delete') lost.push(titles.get(id));
    if (homeless) continue;
    if (edit.op === 'delete') view.edits.set(id, edit);
    else stage(id, now, edit.body);
  }
  for (const r of view.book.requests)
    if (old.taken.has(r.id) && r.status === 'open' && !r.stale) view.taken.add(r.id);
  return lost;
}

/** The ontology moved on while this page was open. Keep what was typed and ask for another look. */
async function reopen(error) {
  if (error.status !== 409 || !view.book) throw error;
  const old = {...view, pending:pending()};
  await ontologyRoute(view.head, true);
  Object.assign(view, {why:old.why, note:old.note});
  const lost = carry(old);
  redraw();
  $('#on-moved').innerHTML = notice(error.message + '。你填的内容还在，提交前请逐项核对。' +
    (lost.length ? '这些定义在 ' + view.book.version + ' 已不存在，没有保留：' + lost.join('、') : ''), 'amber');
  for (const box of $$('[name=ontologyTake]')) box.checked = view.taken.has(box.value);
  close();
  scrollTo(0, 0);
  toast(error.message, true);
}

export async function ontologyRoute(head, newest = false) {
  const [, book, version, agent] = location.hash.split('/').map(decodeURIComponent);
  document.title = '本体中心 · Ko-wiki Studio';
  const page = body => { $('#root').innerHTML = head + `<main class="center hub">${centers('ontology')}${body}</main>`; };
  if (role() !== 'developer') return page(notice('本体由开发者维护。你可以直接使用已发布的 Agent。'));
  const state = {head, rows:[], edits:new Map(), taken:new Set(), agent:agent || ''};
  if (book === 'new' && view?.fresh) {
    view = {...state, ...view.fresh};
    return page(blank());
  }
  const listing = await fetchData('ontologyList');
  const row = book && listing.ontologies.find(r => r.book === book);
  if (!row) {
    view = {...state, listing};
    return page(book && book !== 'new' ? back() + notice('没有权限或找不到这个本体。','amber') : directory(listing));
  }
  // A suggestion is always made on the version that the Agent holds now, whatever an older link says.
  let held;
  if (agent) try {
    held = (await fetchData('ontologyExtensions', {id:agent})).ref;
    if (held.book !== book) throw Error('这个 Agent 现在引用的是另一份本体，请返回 Agent 重新打开。');
  } catch (error) {
    // An open page keeps its input. A fresh one has nothing to lose.
    if (newest) throw error;
    return page(back() + notice(error.message,'amber'));
  }
  const at = held ? held.version : newest ? '' : version;
  if ((at || '') !== (version || '')) history.replaceState(null, '', ontologyPath(...[book, at, agent].filter(Boolean)));
  const opened = await fetchData('ontologyOpen', {team:row.team, book, ...(at ? {version:at} : {})});
  view = {...state, listing, book:opened, team:row.team, rows:opened.rows};
  page(workbench());
}

function fieldRow(id = '', d = {}) {
  return `<fieldset class="on-field" data-id="${e(id)}"><legend>${e(d.label || '新属性')}</legend>
    ${input('fieldLabel','属性名',d.label,'','required maxlength="100"')}
    ${select('fieldType','类型',Object.entries(types),d.type || 'string')}
    ${input('fieldUnit','单位',d.unit,'可选','maxlength="40"')}
    ${input('fieldDescription','含义',d.description,'可选','maxlength="320"')}
    ${ico('ontologyFieldRemove','trash','移除属性')}</fieldset>`;
}

function stage(id, before, body) {
  const words = before ? Object.fromEntries(Object.entries(body).filter(([k, v]) => (before[k] || '') !== v)) : body;
  if (Object.keys(words).length) view.edits.set(id, {op:'set', body:words});
  else view.edits.delete(id);
}
const original = id => view.rows.find(r => r.id === id)?.definition;
const fresh = () => '+' + ++serial;
const listed = kind => current().filter(r => r.kind === kind && r.mark !== 'delete');

function objectForm(key) {
  const rows = current(), d = rows.find(r => r.id === 'object:' + key)?.definition || {};
  const props = rows.filter(r => r.kind === 'property' && r.mark !== 'delete' && ownerOf(r.id) === key);
  modal(key ? '修改对象 · ' + d.label : '加对象', form('ontologyObject', hidden('key', key) +
    input('label','对象名称',d.label,'','required maxlength="180"') +
    input('identity','唯一标识',d.identity,'靠什么区分每一条记录','required maxlength="280"') +
    area('description','含义',d.description,'说明它是什么，不包括什么',2,'required maxlength="5000"') +
    `<h3>属性</h3><div id="on-fields">${props.map(p => fieldRow(p.id, p.definition)).join('')}</div>
    ${btn('ontologyFieldAdd','加属性','add','slim')}`, '确定', btn('close','取消')), 'on-dialog');
}

function relationForm(id) {
  const d = current().find(r => r.id === id)?.definition || {};
  const ends = listed('object').map(r => [ownerOf(r.id), r.definition.label]);
  modal(id ? '修改关系' : '加关系', form('ontologyRelation', hidden('id', id) +
    select('from','起点对象',ends,d.from) + input('label','关系名称',d.label,'例如 属于、供电','required maxlength="180"') +
    select('to','终点对象',ends,d.to) + area('qualification','适用条件',d.qualification,'可选',2,'maxlength="5000"'),
    '确定', btn('close','取消')), 'small-dialog');
}

// The key of a new row is local. The server allocates every stored address.
const packed = () => [...view.edits].map(([id, edit]) => ({id:id.startsWith('relation:+') ? 'relation:' : id, ...edit}));

async function preview(source) {
  progress('正在比较版本…');
  const r = await send({op:'ontologyPreview', team:view.team, ...source}).catch(reopen);
  if (!r) return;
  const reach = new Set((view.book?.agents || []).map(a => a.id)).size;
  modal('核对 · ' + r.name + ' ' + r.version, form('ontologyPublish', hidden('token', r.token) +
    (r.breaking ? notice('含修改或删除，所以升大版本。','amber') : '') +
    (reach ? notice(reach + ' 个 Agent 引用旧版。发布后它们不变，由各自的开发者决定何时换。') : '') +
    (view.book ? `<h3>变化 · ${r.changes.length} 项</h3>` : `<p>${sizes(r.rows)}</p>`) + changeRows(r.changes) +
    area('note','版本说明',view.note || '','可选，告诉引用方为什么改',2,'maxlength="600"') +
    check('checked','已核对这些定义，同意发布。'), '发布 ' + r.version, btn('close','返回修改')), 'on-dialog');
}

async function sources() {
  const pick = $('dialog [name=source]'), box = $('#on-pick');
  box.replaceChildren();
  if (!pick.value) return;
  const [id, version] = pick.value.split('|');
  const agent = version ? await fetchData('edition', {id, version}) : await fetchData('detail', {id});
  const objects = Object.values(agent.items).filter(c => c.kind === 'object');
  if (!box.isConnected || $('dialog [name=source]')?.value !== pick.value) return;
  box.innerHTML = `<fieldset class="wiki-retain"><legend>放进共用本体的对象</legend>${objects.map(c => `<label class="tick">
    <input type="checkbox" name="object" value="${e(c.key)}" checked><span>${e(c.title)}
    <small>${(c.properties || []).map(p => e(p.label)).join('、')}</small></span></label>`).join('')}</fieldset>
    <small>判断、规则、动作和案例留在原 Agent。所选对象之间的关系一起带上。</small>
    ${hidden('rev', version ? '' : agent.rev)}`;
}

function sourceOptions(team) {
  const own = B.index.agents.filter(a => a.team === team && a.mode === 'grow' && !a.learning && !a.tracking);
  const released = B.index.releases.filter(r => r.team === team && r.mode === 'grow');
  return [['','直接填写'], ...own.map(a => [a.id, a.name + ' · 当前草稿']),
    ...released.map(r => [r.id + '|' + r.version, r.name + ' v' + r.version])];
}

const reply = (title, id, text, fieldsHtml, caption, label = '说明') => modal(title, form(id, notice(text) + fieldsHtml +
  area('why',label,'','',2,'required maxlength="600"') + check('checked','已核对，确认提交。'), caption, btn('close','取消')), 'small-dialog');
async function act(body, message) {
  await send({team:view.team, book:view.book.book, ...body});
  close();
  await ontologyRoute(view.head);
  toast(message);
}

handlers({
  ontologyNew: () => {
    const {teams} = view.listing;
    modal('新建共用本体', form('ontologyNew', input('name','名称','','按业务领域命名，例如 站点与电源','required maxlength="72"') +
      select('ontologyTeam','所属团队',teams.map(t => [t,t])) +
      select('source','内容来自',sourceOptions(teams[0]),'','') + '<div id="on-pick"></div>',
      '下一步', btn('close','取消')), 'on-dialog');
  },
  ontologyObject: key => objectForm(key),
  ontologyRelation: id => relationForm(id),
  ontologyFieldAdd: () => {
    $('#on-fields').insertAdjacentHTML('beforeend', fieldRow());
    $('#on-fields fieldset:last-child input').focus();
  },
  ontologyFieldRemove: (_, button) => button.closest('fieldset').remove(),
  ontologyRemove: id => {
    // Dropping a new row leaves nothing to delete. Its own properties go with it.
    if (original(id)) view.edits.set(id, {op:'delete'});
    else view.edits.delete(id);
    if (id.startsWith('object:')) {
      const gone = ownerOf(id);
      for (const r of current())
        if (view.edits.has(r.id) && (r.kind === 'property' && ownerOf(r.id) === gone ||
          r.kind === 'relation' && [r.definition.from, r.definition.to].includes(gone))) view.edits.delete(r.id);
    }
    redraw();
  },
  ontologyUndo: id => { view.edits.delete(id); redraw(); },
  ontologyDiscard: () => {
    view.edits.clear();
    view.taken.clear();
    view.why = '';
    for (const box of $$('[name=ontologyTake]')) box.checked = false;
    redraw();
  },
  ontologyPreview: () => preview(view.book ? {book:view.book.book, base:view.book.digest, edits:packed(), requests:[...view.taken]} :
    {name:view.name, edits:packed()}),
  ontologySuggest: () => modal('提给维护人 ' + view.book.owner, form('ontologySuggest',
    `<h3>基于 ${e(view.book.version)} · ${view.edits.size} 项修改</h3>` + changeRows(pending()) +
    area('why','修改理由',view.why,'说明哪里不够用，依据是什么',3,'required maxlength="1200"'), '提交建议', btn('close','取消')), 'on-dialog'),
  ontologyReturn: id => reply('退回建议','ontologyReturn','提出人会看到退回理由。',hidden('key',id),'退回','退回理由'),
  ontologyOwner: () => view.book.heirs.length ? reply('移交维护人','ontologyOwner','移交后只有新的维护人能处理建议和发布新版。',
    select('owner','交给谁',view.book.heirs.map(n => [n,n])),'确认移交') : toast('团队里还没有其他开发者', true),
  ontologyClaim: () => reply('接手维护','ontologyOwner','原维护人已离开团队。接手后由你处理建议和发布新版。',
    hidden('owner',B.index.actor),'确认接手'),
});

forms({
  ontologyNew: (data, f) => {
    view.team = data.ontologyTeam;
    if (!data.source) {
      view.fresh = {name:data.name.trim(), team:data.ontologyTeam};
      close();
      location.hash = 'ontology/new';
      return;
    }
    const [id, version] = data.source.split('|');
    const objects = new FormData(f).getAll('object');
    if (!objects.length) throw Error('请至少选择一个对象');
    return preview({name:data.name, agent:{id, objects, ...(version ? {version} : {rev:Number(data.rev)})}});
  },
  ontologyObject: (data, f) => {
    const key = data.key || fresh();
    const at = 'object:' + key, body = {label:data.label.trim(), identity:data.identity.trim(), description:data.description.trim()};
    const rows = $$('.on-field', f).map(row => {
      const value = name => row.querySelector(`[name=${name}]`).value.trim();
      return [row.dataset.id || 'property:' + key + '.' + fresh(), {label:value('fieldLabel'), type:value('fieldType'),
        unit:value('fieldUnit'), description:value('fieldDescription')}];
    });
    stage(at, original(at), body);
    const kept = new Set(rows.map(([id]) => id));
    for (const r of current())
      if (r.kind === 'property' && ownerOf(r.id) === key && !kept.has(r.id))
        if (original(r.id)) view.edits.set(r.id, {op:'delete'});
        else view.edits.delete(r.id);
    for (const [id, value] of rows) stage(id, original(id), value);
    close();
    redraw();
  },
  ontologyRelation: data => {
    if (data.from === data.to) throw Error('关系的两端要选不同的对象');
    const body = {from:data.from, to:data.to, label:data.label.trim(), qualification:data.qualification.trim()};
    stage(data.id || 'relation:' + fresh(), original(data.id), body);
    close();
    redraw();
  },
  ontologyPublish: async data => {
    progress('正在发布…');
    view.note = data.note;
    const saved = await send({op:'ontologyPublish', token:data.token, checked:data.checked, note:data.note}).catch(reopen);
    if (!saved) return;
    close();
    const at = '#ontology/' + saved.book;
    if (location.hash === at) await ontologyRoute(view.head);
    else location.hash = at;
    toast('已发布 ' + saved.name + ' ' + saved.version);
  },
  ontologySuggest: async data => {
    view.why = data.why;
    const saved = await send({op:'suggestOntology', id:view.agent, base:view.book.digest, edits:packed(), why:data.why}).catch(reopen);
    if (!saved) return;
    close();
    toast('已提给维护人 ' + view.book.owner);
    location.assign('/?agent=' + encodeURIComponent(view.agent) + '#work/knowledge');
  },
  ontologyReturn: data => act({op:'ontologyReturn', key:data.key, why:data.why, checked:data.checked}, '已退回建议'),
  ontologyOwner: data => act({op:'ontologyOwner', owner:data.owner, why:data.why, checked:data.checked}, '维护人已更新'),
});
watch({
  source: el => { if (el.form?.dataset.form === 'ontologyNew') sources().catch(err => toast(err.message, true)); },
  ontologyTeam: el => {
    const pick = el.form.elements.source;
    pick.replaceChildren(...sourceOptions(el.value).map(([value, label]) => new Option(label, value)));
    $('#on-pick').replaceChildren();
  },
  ontologyTake: el => {
    view.taken[el.checked ? 'add' : 'delete'](el.value);
    $('#on-bar').innerHTML = bar();
  },
});
