// The server owns versions, eligible sources and all grants. This view only selects and displays them.
import { B, $, e, ic, btn, primary, select, check, input, area, hidden, form, date, pill,
  modal, close, notice, toast, empty, handlers, forms, progress, fetchData, send, update } from './build-base.js';
import { inputRows } from './input-upload.js';
import { centers } from './centers.js';
import { rebaseButton } from './draft-updates.js';

const audience = [['team', '全团队'], ['developers', '仅开发者'], ['off', '暂停引用']];
const audienceLabel = Object.fromEntries(audience);
const pointLabel = {fact:'事实', rule:'规则', exception:'例外', conflict:'冲突', uncertain:'待核'};
let view;
export function clearLibrary() { view = null; }
const path = digest => '/builder.html#knowledge' + (digest ? '/' + digest : '');
const open = ({team, digest}) => fetchData('wikiOpen', {team, digest});
const back = `<a class="btn link" href="${path()}">${ic('left',16)}全部知识库</a>`;

function passage(doc) {
  return `${(doc.notes || []).map(note => `<div class="wiki-notes"><strong>${e(note.summary)}</strong>
    ${note.evidence.map(item => `<p>${pill(pointLabel[item.kind] || '摘录')} ${e(item.finding)}</p>
      <blockquote>${e(item.quote)}<small>${e(item.source.split('/').slice(1).join('/'))} · +${item.offset}</small></blockquote>`).join('')}</div>`).join('')}
    <div class="wiki-text">${doc.passages.map(p => `<p><code>${e(p.location)}</code><span>${e(p.text)}</span></p>`).join('')}</div>`;
}

function sourceRows(docs, {manage=false, preview=false}={}) {
  return docs.map((d, n) => `<details class="wiki-source" ${n === 0 || preview ? 'open' : ''}>
    <summary>${ic('file',17)}<span><b>${e(d.name)}</b><small>${e(d.edition)} · ${e(d.scope)}</small></span>
      ${pill(audienceLabel[d.audience], d.audience === 'team' ? 'green' : 'amber')} ${ic('down',16)}</summary>
    <div class="wiki-body"><div class="headrow"><small>${d.notes?.length ? '通读摘录与原文' : '原文'} · ${d.passages.length} 个位置</small>
      ${manage ? btn('wikiAccess', '调整使用权限', 'lock', 'link slim', d.id) : ''}</div>${passage(d)}</div>
    </details>`).join('');
}

function directory(listing) {
  const latest = new Map();
  for (const item of listing.books) if (!latest.has(item.book)) latest.set(item.book, item);
  const canStart = listing.canEdit && listing.teams.length;
  return `<div class="welcome"><div><h1>知识中心</h1>
      <p>用 LLM Wiki 维护团队共用的规范与出处。不同 Agent 可以引用同一份知识，形成各自的判断方法。</p></div>
      ${canStart ? primary('wikiNew', '新建知识库', '', 'add') : ''}</div>
    ${latest.size ? `<div class="section-title"><h2>团队知识库 <span class="count">${latest.size}</span></h2></div>
    <section class="card-grid">${[...latest.values()].map(r => `<a class="card wiki-book" href="${path(r.digest)}">
      <div class="headrow"><i>${ic('book',23)}</i>${pill('K' + r.version, 'green')}</div>
      <h2>${e(r.name)}</h2><small>${e(r.team)} · ${date(r.time)}</small>
      <div>查看规范与原文 ${ic('arrow',16)}</div></a>`).join('')}</section>` :
      empty('还没有可用的知识库', canStart ? '从一份获准使用的手册开始。建库无需先创建 Agent 或项目。' : '团队向你开放的规范和出处会显示在这里。', 'book')}`;
}

function reviewNotice(book, canEdit) {
  const log = book.withdrawal;
  if (log) return notice(`K${book.version} 的强制复核已由 ${log.actor} 于 ${date(log.time)} 撤销。原因为${log.reason}`);
  if (!book.reviewPrevious) return '';
  return notice('维护者要求复核之前的版本，旧项目仍保留历史稿。', 'amber') +
    (canEdit ? btn('wikiWithdrawReview','撤销本版强制复核','left','slim') : '');
}

function workbench(book, listing) {
  const all = listing.books.filter(r => r.book === book.book);
  const current = all[0].digest === book.digest;
  return `<div class="wiki-return">${back}<span>${e(book.team)}</span></div>
    <div class="welcome"><div><h1>${e(book.name)} ${pill('K' + book.version, 'green')}</h1>
      <p>知识工作台 · 只读版本。新版本单独保存，已发布的 Agent 和项目保留原版。</p></div>
      ${listing.canEdit && current ? primary('wikiNext', '更新知识', '', 'add') : ''}</div>
    <div class="wiki-layout">
      <aside class="card"><h3>知识版本</h3>${all.map((r, i) => `<a href="${path(r.digest)}" aria-current="${book.digest === r.digest}">
        <b>K${r.version}</b>${i ? '' : pill('最新可见', 'green')}<small>${date(r.time)}</small></a>`).join('')}</aside>
      <section><div class="headrow"><h2>规范与原文 <span class="count">${book.sources.length}</span></h2>
        <input id="wiki-filter" type="search" placeholder="查找标题或原文" aria-label="查找标题或原文"></div>
        ${book.mustReview ? notice('此版本已暂停用于新任务，仅供核对原稿。','amber') : ''}
        ${reviewNotice(book, listing.canEdit)}
        <div id="wiki-pages">${sourceRows(book.sources, {manage:listing.canEdit})}</div>
        <p id="wiki-none" hidden>当前可见资料中没有找到匹配项。</p>
      </section>
    </div>`;
}

export async function libraryRoute(head) {
  const digest = location.hash.split('/')[1];
  document.title = '知识中心 · Ko-wiki Studio';
  const listing = await fetchData('wikiList');
  const selected = digest && listing.books.find(r => r.digest === digest);
  const book = selected ? await open(selected) : null;
  view = {head, listing, book};
  $('#root').innerHTML = head + `<main class="center hub">${centers('knowledge')}${
    !digest ? directory(listing) : book ? workbench(book, listing) :
      back + notice('没有权限或找不到该版本。请回到知识中心重新选择。', 'amber')
  }</main>`;
  $('#wiki-filter')?.addEventListener('input', event => {
    const term = event.target.value.toLowerCase().trim();
    const rows = [...document.querySelectorAll('#wiki-pages details')];
    for (const row of rows) {
      row.hidden = !row.textContent.toLowerCase().includes(term);
      if (!row.hidden && term) row.open = true;
    }
    $('#wiki-none').hidden = rows.some(r => !r.hidden);
  });
}

function intake(book) {
  const {listing} = view;
  const team = book?.team || listing.teams[0];
  const retained = book ? `<fieldset class="wiki-retain"><legend>沿用 K${book.version} 的资料</legend>
    ${book.sources.map(d => `<label class="tick"><input type="checkbox" name="keep" value="${e(d.id)}" checked>
      <span>${e(d.name)} · ${e(d.edition)} · ${e(audienceLabel[d.audience])}</span></label>`).join('')}</fieldset>` : '';
  modal(book ? '更新知识 · K' + (book.version + 1) : '新建知识库',
    form('wikiImport',
      (book ? hidden('team', team) + hidden('base', book.digest) : select('team', '所属团队', listing.teams.map(t => [t,t])) +
        input('name', '知识库名称', '', '按领域或用途命名', 'required maxlength="72"')) +
      retained +
      `<label class="field"><span>导入规范与附录 · 可多选</span><input type="file" name="manuals" multiple accept=".txt,.md,.pdf,.docx"></label>
        <small>每份不超过 8 MB。仅提取文字，扫描件请先提供文字版。历史案例、项目事实和验收答案请保留在原处。</small>` +
      `<details class="wiki-paste"><summary>或直接粘贴一段原文</summary>${input('title','标题','','','maxlength="150"')}
        ${area('text','原文','','',4,'maxlength="80000"')}</details>` +
      `<div class="wiki-meta">${input('edition','资料版次','1.0','','maxlength="80"')}${select('audience','新增资料可用于',audience)}</div>` +
      input('scope','适用范围','','适用业务、地域或生效条件','maxlength="200"') +
      `<div id="wiki-model">${check('analyze','允许 dsh Flash 通读新增资料，提取带原文位置的条件与例外。',false)}</div>` +
      (book ? check('reviewPrevious','本次包含强制变更。暂停基于该库旧版本的新运行与定稿，保留历史成品供复核。',false) : '') +
      check('authorized','已获授权在此团队使用这些资料，并已核对共享范围。'),
      '预览并核对', btn('close','取消')) + '<div id="wiki-preview"></div>', 'wiki-dialog');
  modelOption(team);
}

export function wikiLink(row) {
  const arg = row === B.s ? '' : row.id + '|' + row.version;
  return btn('wikiRead', '构建依据 · K' + row.wiki.version, 'book', 'link slim', arg);
}

export function wikiPanel(s) {
  if (!s.wiki && !s.canBindWiki && !s.canRebaseWiki) return '';
  const lock = s.wiki;
  const change = s.wikiUpdate;
  return `<section class="wiki-bound" data-place="wiki"><i>${ic('book',20)}</i><div>
    <strong>${lock ? '知识引用 · K' + lock.version : '从知识中心引用规范'}</strong>
    <p>${lock ? '构建选用 ' + lock.sources.length + ' 份资料。运行时可按权限查询同一版本中的其他条款。' :
       s.canBindWiki ? '选择可复用的手册或条款。只影响这个 Agent 草稿。' :
       '还没有绑定知识版本。绑定后运行时可以按权限查库，已有定义不变。'}</p>
    ${change?.mustReview ? notice('知识维护者要求复核旧版本，请核实新版后再发布。','amber') :
       change?.latest ? '<small>已有 K' + change.latest + '，当前仍沿用 K' + lock.version + '。</small>' : ''}
    </div><div class="actions">${lock ? wikiLink(s) : ''}
    ${rebaseButton(s)}
    ${s.canBindWiki ? btn('wikiChoose', lock ? '调整引用' : '选择知识版本', 'book', 'slim') : ''}</div></section>`;
}

async function choose() {
  const {books} = await fetchData('wikiList');
  const items = books.filter(r => r.team === B.s.team && !r.mustReview);
  const rows = items.map(r => `<button class="ws-choice" data-act="wikiSelect" data-arg="${e(r.digest)}">
    ${ic('book',18)}<span><b>${e(r.name)} · K${r.version}</b><small>${date(r.time)} · ${e(r.team)}</small></span>${ic('right',16)}</button>`).join('');
  modal('选择知识版本', notice('选择构建时要核对的资料，运行时仍可按权限补查。学完以后也能换版本，已有定义不变。') +
    `<div class="vstack">${rows || empty('本团队还没有可用的知识库','可以在知识中心单独建库。','book')}</div>
    <div class="actions footer"><a class="btn" href="${path()}" target="_blank" rel="noopener">打开知识中心</a>
    ${B.s.wiki ? btn('wikiDetach','取消本次引用') : ''}</div>`, 'small-dialog');
}

async function selectBook(digest) {
  const book = await open({digest, team:B.s.team});
  if (book.mustReview) throw Error('维护者已要求复核此版本，请重新选择知识。');
  const active = B.s.wiki?.digest === digest ? B.s.wiki.sources : [];
  const rows = book.sources.filter(d => d.audience === 'team');
  modal('构建引用 · ' + book.name + ' K' + book.version,
    form('wikiBind', hidden('digest',digest) +
      notice('只勾选本次构建需要的资料。仅团队可用的资料能进入学习。无需上传副本。') +
      (rows.map(d => `<section class="wiki-select">
        <label class="tick"><input name="source" type="checkbox" value="${e(d.id)}" ${active.includes(d.id) ? 'checked' : ''}>
        <span><strong>${e(d.name)}</strong><small>${e(d.edition)} · ${e(d.scope)}</small></span></label>
        <details><summary>核对原文</summary>${passage(d)}</details></section>`).join('') || '<p>没有面向全团队开放的资料。</p>') +
      check('authorized','确认所选资料可供本 Agent 学习，允许在运行时按当前授权查询该库。'),
      '引用 K' + book.version, btn('wikiChoose','返回选版')), 'wiki-dialog');
}

async function references(key) {
  const [id, version] = key.split('|');
  const r = await fetchData('wikiReferences', key ? {id, version} : {rev:B.s.rev});
  const docs = new Map(r.sources.map(d => [d.id,d]));
  const needs = r.needs.map(n => {
    const proof = n.sources.map(item => {
      const d = docs.get(item.page);
      const part = d?.passages.find(p => p.location === item.location);
      if (!part) return '';
      return `<blockquote>${e(part.text)}<small>${e(d.name)} · ${e(d.edition)} · ${e(item.location)}</small></blockquote>`;
    }).join('');
    return `<article><b>${e(n.title)}</b><p>${e(n.goal)}</p>
      ${n.checks?.terms.length ? '<p>必查术语 · ' + e(n.checks.terms.join('、')) + '</p>' : ''}
      ${Object.entries(n.checks?.aliases || {}).map(([term, word]) =>
        `<small>判断用语“${e(word)}”查询规范原词“${e(term)}”</small>`).join('')}
      ${n.checks?.fields.length ? '<p>按本次取值补查 · ' + e(n.checks.fields.join('、')) + '</p>' : ''}
      ${proof || '<small>当前没有可展示的条款引用，判断依据仍需核实。</small>'}</article>`;
  }).join('');
  modal('构建依据 · ' + r.name + ' K' + r.version,
    (r.mustReview ? notice('知识维护者已要求复核此版本。','amber') : '') +
    (r.restricted ? notice('部分构建资料已暂停使用或无查看权限。','amber') : '') +
    `<div class="wiki-needs"><h3>知识需求与判断</h3>${needs || '<p>完成学习后可从判断查看实际引用。</p>'}</div>
      <h3>构建所用的原文</h3>${r.sources.map(d => `<details class="wiki-select"><summary>${e(d.name)} · ${e(d.scope)}</summary>
      ${passage(d)}</details>`).join('')}<div class="actions end">${btn('close','返回原处')}</div>`, 'wiki-dialog');
}

handlers({
  wikiChoose: choose, wikiSelect: selectBook, wikiRead: references,
  wikiDetach: () => modal('取消构建引用',form('wikiClear',
    check('authorized','从当前未学习的草稿移除引用，知识库原件保持不变。'), '确认移除'), 'small-dialog'),
});
forms({
  wikiBind: (data, f) => update('bindWiki', {authorized:data.authorized, digest:data.digest,
    sources:new FormData(f).getAll('source')}),
  wikiClear: data => update('bindWiki', {clear:true, authorized:data.authorized}),
});

function modelOption(team) {
  const group = $('#wiki-model');
  if (!group) return;
  group.hidden = !view.listing.studyTeams.includes(team);
  group.querySelector('input').disabled = group.hidden;
}

async function prepare(data, f) {
  const files = [...f.elements.manuals.files];
  if (data.text.trim()) {
    if (!data.title.trim()) throw Error('请为粘贴的原文填写标题');
    files.push(new File([data.text], data.title.trim() + '.txt', {type:'text/plain'}));
  }
  if (files.length && (!data.edition.trim() || !data.scope.trim())) throw Error('请填写新增资料的版次和适用范围');
  if (!files.length && !data.base) throw Error('请先选择资料或粘贴原文');
  const keep = new FormData(f).getAll('keep');
  const analyze = data.analyze && !f.elements.analyze.disabled;
  progress(analyze ? '正在通读规范并定位原文…' : '正在读取原文与位置…');
  const sources = (await inputRows(files)).map(row => ({...row, edition:data.edition, scope:data.scope, audience:data.audience}));
  const r = await send({op:'wikiPreview', team:data.team, name:data.name, base:data.base, keep, sources,
    authorized:data.authorized, analyze, reviewPrevious:data.reviewPrevious});
  f.hidden = true;
  $('#wiki-preview').innerHTML = form('wikiPublish',
    hidden('token',r.token) + `<h2>${e(r.name)} · K${r.version}</h2><p>核对原文、版次与适用范围。保存后团队可按权限引用。</p>` +
    (r.reviewPrevious ? notice('将暂停旧版用于后续运行与定稿。请确认这是强制变更。','amber') : '') +
    sourceRows(r.sources,{preview:true}) + check('checked','已核对原文和适用范围，同意保存这个版本。'),
    '保存 K' + r.version, btn('wikiBack','返回修改'));
  $('#modal').scrollTop = 0;
}

handlers({
  wikiNew: () => intake(null),
  wikiNext: () => intake(view.book),
  wikiBack: () => {
    $('#wiki-preview').replaceChildren();
    $('form[data-form=wikiImport]').hidden = false;
  },
  wikiWithdrawReview: () => {
    const {digest, team, version} = view.book;
    modal('撤销 K' + version + ' 发起的强制复核', form('wikiWithdrawReview',
      hidden('digest',digest) + hidden('team',team) +
      notice('此前版本可能恢复运行和定稿。其他版本的复核要求、资料权限和历史稿件保持不变。', 'amber') +
      area('reason','撤销理由','','说明为何可以取消本次要求',3,'required maxlength="500"') +
      check('checked','已核实影响范围，确认撤销本版要求并留存记录。'), '确认撤销'), 'small-dialog');
  },
  wikiAccess: id => {
    const d = view.book.sources.find(d => d.id === id);
    modal('调整使用权限', form('wikiAccess', hidden('page', id) + hidden('before', d.audience) +
      notice('只改变 K' + view.book.version + ' 中这份资料的访问权限。已交付文件和已下载的内容无法收回。','amber') +
      select('audience',d.name,audience,d.audience) + check('checked','已核对授权变更。'), '保存权限'), 'small-dialog');
  },
});
forms({
  wikiImport: prepare,
  wikiPublish: async data => {
    progress('正在生成可引用的知识版本…');
    const saved = await send({op:'wikiPublish', token:data.token, checked:data.checked});
    close();
    location.hash = 'knowledge/' + saved.digest;
  },
  wikiWithdrawReview: async data => {
    await send({op:'wikiWithdrawReview', digest:data.digest, team:data.team, reason:data.reason, checked:data.checked});
    close();
    await libraryRoute(view.head);
    toast('已撤销本版发起的强制复核');
  },
  wikiAccess: async data => {
    const {digest, team} = view.book;
    await send({op:'wikiAccess', ...data, digest, team});
    close();
    await libraryRoute(view.head);
    toast('权限已更新');
  },
});
document.addEventListener('change', event => {
  if (event.target.name === 'team' && event.target.form?.dataset.form === 'wikiImport') modelOption(event.target.value);
});
