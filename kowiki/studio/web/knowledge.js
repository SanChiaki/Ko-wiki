import { functionType, subject } from './definitions.js';
import {
  U,
  $,
  $$,
  esc,
  display,
  cut,
  ic,
  ico,
  btn,
  badge,
  pill,
  tip,
  act,
  form,
  op,
  opts,
  label,
  submit,
  search,
  words,
  titlebar,
  empty,
  navigate,
  modal,
  close,
} from './ui.js';
import { catalogEvidence, catalogIdentity, factLabel, evidenceLink, sourceName, addrArg } from './sources.js';
export { dora } from './dora.js';
const category = {
  ...words,
  observed: '案例观察',
  hypothesis: '待验证假设',
  open: '未决问题',
  fact: '输入事实',
  function: '规则定义',
  record: '决定记录',
  interview: '访谈记录',
  mapping: '映射统计',
  shared: '共享事实',
  selection: '选用关系',
};
const typeLabel = (t) =>
  pill(
    category[t] || t,
    ['fact', 'record', 'observed'].includes(t)
      ? 'green'
      : ['function', 'interview'].includes(t)
        ? 'violet'
        : ['open', 'pending', 'hypothesis'].includes(t)
          ? 'amber'
          : 'blue'
  );
const lib = () => U.s.knowledge;
const title = (k) =>
  ({ shared: '共享实例目录', functions: '已选规则定义', interviews: '专家访谈', all: '全部资料', orphan: '未绑定原件' })[k] ||
  sourceName(k);
const allRefs = () =>
  Object.keys(lib().index).sort(
    (a, b) => Number(U.s.docs[b]?.role === 'history') - Number(U.s.docs[a]?.role === 'history')
  );
const hasRights = () => U.s.role === 'developer';
const entries = () => Object.values(lib().entries);
const items = (ref) => {
  const ids = lib().index[ref] || [];
  return ref === 'all'
    ? entries()
    : ref === 'orphan'
      ? entries().filter((e) => !allRefs().some((r) => lib().index[r].includes(e.id)))
      : ids.map((id) => lib().entries[id]).filter(Boolean);
};
const visible = (e) => {
  const o = subject(e.object);
  return (
    (!U.libBasis || e.basis === U.libBasis) &&
    (!U.libObject || e.object === U.libObject) &&
    (!U.librarySearch ||
      [
        e.title,
        e.answer,
        e.limits,
        e.question,
        e.object,
        o?.label,
        ...(e.evidence || []).map((v) => v.name + ' ' + v.location),
      ]
        .join(' ')
        .toLowerCase()
        .includes(U.librarySearch.toLowerCase().trim()))
  );
};
const objName = (k) => subject(k)?.label || k;
function docCard(ref) {
  const d = U.s.docs[ref],
    n = items(ref).filter(visible).length;
  const kind = d?.ext?.slice(1) || (ref === 'functions' ? 'method' : ref === 'interviews' ? 'interview' : '');
  return `<button class="flink ${ref === U.doc ? 'current' : ''}" data-act="libDoc" data-arg="${esc(ref)}"><span class="doc-icon ${kind}">${ic(ref === 'functions' ? 'book' : ref === 'interviews' ? 'interview' : ref === 'all' ? 'stack' : 'file', 18)}</span><div><b>${esc(title(ref))}</b><small>${d ? esc(words[d.role] + ' · ' + ref) : esc(ref === 'all' ? '按记录去重' : '项目知识')}</small></div>${pill(n, ref === U.doc ? 'blue' : '')}</button>`;
}
function docList() {
  const refs = allRefs(),
    groups = [
      ['原始文档', refs.filter((k) => U.s.docs[k])],
      ['规则与记录', refs.filter((k) => !U.s.docs[k])],
    ];
  if (items('orphan').length) groups[1][1].push('orphan');
  return `${docCard('all')}${groups.map(([t, refs]) => (refs.length ? `<div class="lib-cat">${t}</div>${refs.map(docCard).join('')}` : '')).join('')}`;
}
function entryList() {
  const current = items(U.doc).filter(visible),
    doc = U.s.docs[U.doc];
  if (!current.some((e) => e.id === U.entry)) U.entry = current[0]?.id || '';
  return `<div class="lib-title"><div class="pushrow"><h3>${esc(title(U.doc))}</h3>${doc ? ico('preview', 'eye', '查看原文', U.doc) : ''}</div><small>${current.length} 条匹配 · ${items(U.doc).length} 条记录</small></div>
 <div class="entry-scroll scroll" data-scroll="entries-${esc(U.doc)}">${
   current
     .map(
       (
         e
       ) => `<button class="lib-entry ${e.id === U.entry ? 'current' : ''}" data-act="libEntry" data-arg="${esc(e.id)}">
 <div class="inline">${typeLabel(e.basis)}${e.counterevidence?.length ? pill('有反例', 'red') : ''}</div>
 <strong>${esc(cut(e.title, 60))}</strong>
 <p>${esc(cut(display(e.answer).replace(/[#\n]+/g, ' '), 80))}</p></button>`
     )
     .join('') || empty('暂无匹配知识', '文档已导入时仍可能没有关联记录。', 'book')
 }</div>`;
}
function article() {
  const e = lib().entries[U.entry];
  if (!e) return empty('选择一条记录', '可以从原始文档、规则定义或访谈开始。', 'book');
  const evid = e.evidence || [],
    counter = e.counterevidence || [],
    o = e.object,
    isFunction = e.basis === 'function',
    interview = e.basis === 'interview';
  const fact = U.s.facts[e.fact];
  const limits = interview ? words[U.s.conversations.find((c) => c.id === e.id)?.status] : e.limits;
  const similar = entries().filter((x) => o && x.object === o && x.id !== e.id);
  return `<article class="library-article"><div class="actions">${typeLabel(e.basis)}${isFunction && e.functionKind ? pill(functionType({ kind: e.functionKind })) : ''}${e.version ? pill('v' + e.version) : ''}${e.author ? pill(e.author) : ''}${e.basis === 'hypothesis' || e.basis === 'open' ? pill('未采纳', 'amber') : ''}</div>
 <h2>${esc(e.title)}</h2>
 ${e.question && e.question !== e.title ? `<p class="question">${esc((U.s.agent || U.s.graph).questions[e.question]?.question || e.question)}</p>` : ''}
 ${o && subject(o) ? btn('openObject', objName(o), 'graph', 'link slim', o) : ''}
 <section><h4>${isFunction ? '采用的规则定义' : interview ? '访谈摘要' : fact ? '项目记录' : '从材料中学到的内容'}</h4>
 <div class="prose ${isFunction ? 'method-note' : ''}">${esc(display(e.answer))
   .trim()
   .replace(/^#+ (.+)$/gm, '<b>$1</b>')}</div></section>
 ${limits ? `<section><h4>${interview ? '评审状态' : '依据与适用边界'}</h4><p class="prose">${esc(display(limits))}</p></section>` : ''}
 ${catalogEvidence(fact?.catalog)}
 ${evid.length ? `<section><h4>原始依据　${evid.length}</h4>${evid.map(evidenceLink).join('')}</section>` : !fact?.catalog && !isFunction && !interview ? tip('没有可以直接打开的原文位置，请结合项目记录复核。', 'warn') : ''}
 ${counter.length ? `<section><h4>反例与冲突　${counter.length}</h4>${counter.map(evidenceLink).join('')}</section>` : ''}
 <div class="actions">${fact ? btn('openFact', '查看影响', 'flow', '', e.fact) : ''}${interview ? btn('doraThread', '打开访谈', 'interview', '', e.id) : ''}
 ${!interview && o ? btn('askEntry', '就此访谈', 'interview', '', e.id) : ''}
 ${o ? btn('traceObject', '关联页面', 'ppt', '', o) : ''}</div>
 ${
   similar.length
     ? `<section><h4>与「${esc(objName(o))}」关联的其他记录</h4>${similar
         .slice(0, 8)
         .map(
           (v) =>
             `<button class="fact-row" data-act="libJump" data-arg="${esc(v.id)}"><span>${esc(v.title)}</span>${typeLabel(v.basis)}${ic('right', 14)}</button>`
         )
         .join('')}</section>`
     : ''
 }
 </article>`;
}
function sharedEntries() {
  const lock = U.s.selection?.catalog;
  if (!lock) return '';
  const groups = new Map(), firstCells = new Map();
  for (const [id, row] of Object.entries(U.s.facts)) {
    // Only show a row label already verified in this project. The first column
    // is display context, never a match key or a substitute for a selector.
    const cell = row.kind === 'input' && row.verified && !row.pending &&
      !row.staleBy && !row.supersededBy && row.evidence?.[0];
    if (cell?.header && /^A\d+$/.test(cell.address) && cell.value != null)
      firstCells.set(JSON.stringify([cell.ref,cell.sheet,cell.address]), cell);
    const proof = row.catalog;
    if (proof?.action !== 'read') continue;
    const key = JSON.stringify([proof.subject, proof.input.ref, proof.input.sheet, proof.input.row]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push([id,row]);
  }
  const cards = [...groups.values()].map(items => {
    const proof = items[0][1].catalog;
    const {ref, sheet, row} = proof.input;
    const first = firstCells.get(JSON.stringify([ref, sheet, 'A'+row]));
    const label = first ? first.header + ' ' + display(first.value) : '';
    const identity = catalogIdentity(proof);
    const checks = new Map();
    for (const [,fact] of items)
      for (const check of fact.catalog.checks || []) checks.set(check.address, check.value);
    return '<article class="card boxed catalog-group"><div class="pushrow"><h3>' +
      esc(label && identity !== label ? label + ' · ' + identity : identity) + '</h3>' + pill(items.length+' 条规格') + '</div><p>' +
      esc(sourceName(ref)) + ' / ' + esc(sheet) + ' 第 ' + esc(row) + ' 行</p>' +
      (checks.size ? '<p class="catalog-selection">' + [...checks.values()].map(v=>esc(v)).join(' · ') + '</p>' : '') +
      items.map(([id,fact]) => '<section class="catalog-spec"><div class="pushrow"><b>' +
        esc(factLabel(fact)) + '</b>' + btn('openFact', '反查影响', 'flow', 'slim', id) + '</div>' +
        '<strong>' + esc(display(fact.value)) + ' ' + esc(fact.unit) + '</strong>' +
        catalogEvidence(fact.catalog,true) + '</section>').join('') +
      '<small>共享实例 · ' + esc(proof.subject) + '</small></article>';
  });
  return '<h3>共享实例目录 · ' + esc(lock.id) + ' v' + esc(lock.version) + '</h3>' +
    (cards.length ? '<div class="catalog-groups">'+cards.join('')+'</div>' : '<p>此稿尚未读取目录属性。</p>');
}

export function knowledge() {
  const t = U.s.wikiTrace;
  const title = t ? '本项目的知识依据' : '知识总览';
  const queries = t ? btn('projectProof', '查询与依据 · K' + t.version, 'book', 'slim') : '';
  if (!lib())
    return `${titlebar(title, '当前身份可查看项目采用的规则和获准共享的规格。', queries + btn('nav', '去本体图谱', 'graph', '', 'graph'))}
 <div class="scroll vstack" style="padding:0 var(--pad) var(--pad)"><div>${tip('历史原件与学习记录仅开发者可查看。')}</div>${sharedEntries()}${
   Object.entries(U.s.graph.functions)
     .map(
       ([k, m]) =>
         `<article class="card boxed"><div class="pushrow"><h3>${esc(m.label || k)}</h3>${pill(functionType(m))}${m.version ? pill('v' + m.version) : ''}</div><hr><div class="prose">${esc(m.statement)}</div></article>`
     )
     .join('') || empty('当前项目没有已采用的规则定义')
 }</div>`;
  if (![...allRefs(), 'orphan', 'all'].includes(U.doc)) U.doc = allRefs()[0] || 'all';
  const n = allRefs().filter((k) => U.s.docs[k]).length;
  const kinds = Array.from(new Set(entries().map((e) => e.basis)));
  const objects = Array.from(
    new Set(
      entries()
        .map((e) => e.object)
        .filter(Boolean)
    )
  );
  return `${titlebar(
    title,
    n +
      ' 份原始文档 · ' +
      entries().length +
      ' 条去重记录 · ' +
      entries().filter((e) => ['open', 'hypothesis', 'pending'].includes(e.basis)).length +
      ' 条待核或假设',
    queries + (U.s.issues?.length ? btn('studyIssues', U.s.issues.length + ' 项学习问题', 'alert') : '') +
      btn('file', '离线阅读版', 'download', '', 'knowledgeHtml')
  )}
 <div class="library-toolbar"><div class="inline">${search('lib-search', '搜索知识、对象、文档和位置', U.librarySearch)}
 <select id="lib-basis" aria-label="知识类型">${opts([['', '全部类型'], ...kinds.map((k) => [k, category[k] || k])], U.libBasis)}</select>
 <select id="lib-object" aria-label="按对象筛选">${opts([['', '全部对象'], ...objects.map((k) => [k, objName(k)])], U.libObject)}</select>
 ${btn('libClear', '重置', '', 'link slim')}</div><div class="actions">${btn('docs', '查看资料', 'project')}${hasRights() ? btn('upload', '导入历史资料', 'upload', 'primary', 'history') : ''}</div></div>
 <div class="library-grid">
 <aside id="lib-docs" class="lib-panel card scroll" data-scroll="library-docs">${docList()}</aside>
 <section id="lib-list" class="lib-panel card">${entryList()}</section>
 <div id="lib-content" class="card scroll" data-scroll="lib-${esc(U.entry)}">${article()}</div></div>`;
}
export function afterLibrary() {
  if (U.view === 'knowledge') {
    const current = $('.lib-entry.current'),
      parent = $('.entry-scroll');
    if (current && parent) {
      const r = current.getBoundingClientRect(),
        p = parent.getBoundingClientRect();
      if (r.top < p.top || r.bottom > p.bottom) parent.scrollTop += r.top - p.top - 15;
    }
  }
}
function filter() {
  $('#lib-docs').innerHTML = docList();
  $('#lib-list').innerHTML = entryList();
  $('#lib-content').innerHTML = article();
  $('#lib-content').scrollTop = 0;
}
function noteSource(arg) {
  const [ref, location] = JSON.parse(arg),
    objects = Object.entries(U.s.graph.objects);
  modal(
    '在原文处记录知识',
    `<form data-form="addNote" class="vform">
 <input type="hidden" name="ref" value="${esc(ref)}"><input type="hidden" name="location" value="${esc(location)}">
 ${tip(sourceName(ref) + ' · ' + location)}
 ${label('标题', '<input name="title" maxlength="120" required>')}
 ${label('观察与判断', '<textarea name="answer" maxlength="2000" rows="4" required></textarea>')}
 <div class="grid2">${label(
   '依据性质',
   `<select name="basis">${opts(
     ['observed', 'hypothesis', 'open'].map((k) => [k, category[k]]),
     'hypothesis'
   )}</select>`
 )}
 ${label('关联对象', `<select name="object">${opts([['', '暂不关联'], ...objects.map(([k, v]) => [k, v.label || k])])}</select>`)}</div>
 ${label('边界、反例或待核条件', '<textarea name="limits" maxlength="500" rows="2"></textarea>')}
 <small>只写入本项目学习记录。要让智能体采用新的规则定义，请先完成访谈和人工评审。</small>${submit('保存项目记录')}</form>`
  );
}
const clear = () => {
  U.libObject = U.libBasis = U.librarySearch = '';
  U.doc = 'all';
  U.entry = '';
};
U.inputs['lib-search'] = (v) => {
  U.librarySearch = v;
  filter();
};
U.changes['lib-object'] = (v) => {
  U.libObject = v;
  U.doc = 'all';
  U.render();
};
U.changes['lib-basis'] = (v) => {
  U.libBasis = v;
  U.doc = 'all';
  U.render();
};
act({
  libClear: () => {
    clear();
    U.render();
  },
  libDoc: (k) => {
    U.doc = k;
    U.entry = '';
    U.render();
  },
  libEntry: (k) => {
    U.entry = k;
    U.render();
    if (matchMedia('(max-width:760px)').matches) $('#lib-content')?.scrollIntoView({ block: 'start' });
  },
  libJump: (k) => {
    clear();
    U.entry = k;
    U.render();
  },
  libraryObject: (k) => {
    clear();
    U.libObject = k;
    navigate('knowledge');
  },
  noteSource,
  askEntry: (k) => {
    const e = lib().entries[k],
      ev = e.evidence?.find((v) => v.ref && v.location);
    U.handlers.askObject(e.object, null, null, ev);
  },
  studyIssues: () => modal('学习记录中的待核问题', U.s.issues.map((v) => tip(display(v), 'warn')).join('')),
});
form({
  addNote: async (f) => {
    await op({ kind: 'knowledge', ...f }, '已保存到本项目的知识总览', (s) => {
      clear();
      U.doc = f.ref;
      U.entry = s.knowledge.index[f.ref].findLast((k) => k.startsWith('finding-'));
    });
    navigate('knowledge');
  },
});
