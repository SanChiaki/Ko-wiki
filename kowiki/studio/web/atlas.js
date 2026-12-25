// A single focus for the hierarchy, the layered canvas and the detail panel.
import { U, $, $$, act, btn, cut, display, esc, ic, ico, inputTag, modal, navigate, pill, search, sourceBadge } from './ui.js';
import { decisionReview } from './decision-review.js';
import {
  arc,
  canTrace,
  concepts,
  decisionItems,
  description,
  distinct,
  explanation,
  graphData as data,
  isDecision,
  isFlow,
  label,
  linkName,
  linksOf,
  object as obj,
  judgements,
  subject,
  objectForPath,
  questionTarget,
  title,
} from './definitions.js';
import {
  capabilities,
  enterGraphView,
  evidence,
  factText,
  objectContext,
  ownersOf,
  projection,
  resource,
  resultFields,
  running,
  statusLabel,
  taskFor,
} from './projection.js';
import { ontologyMap, activeKey as current, mountMap, openTask } from './ontology-map.js';

import { functionDescription } from './function-detail.js';
import { actionList, actionView, actionName, feedbackLinks } from './action-view.js';
import { decisionDirectory } from './decision-directory.js';
import { placement, mountPlacement } from './graph-settings.js';

const narrow = window.matchMedia('(max-width:760px)');
narrow.addEventListener('change', () => {
  if (U.view === 'graph' && U.gMode === 'atlas' && U.s) {
    fit();
    U.render();
  }
});
const getA = () =>
  (U.atlas ||= {
    select: '',
    task: '',
    context: '',
    link: '',
    impl: '',
    tab: 'goal',
    focus: false,
    noLabels: false,
    big: false,
    query: '',
    z: 1,
    x: 0,
    y: 0,
  });
const types = {
  goal: ['交付目标', 'target'],
  decisions: ['决策事项', 'target'],
  objects: concepts.objects,
  links: concepts.links,
  ...decisionItems,
};
const treeOpen = (type) =>
  type === 'objects' ||
  (type === 'decisions' && projection().tasks.size <= 6) ||
  (type === getA().tab && type !== 'goal');
const short = (s, n) => cut(String(s || ''), n);
const icon = (type, size = 15) => `<i class="ont-${type} at-icon">${ic(types[type][1], size)}</i>`;
const kind = (type) => `<span class="ont-${type} at-kind">${icon(type)}${types[type][0]}</span>`;
const listButtons = (ids) =>
  distinct(ids)
    .map(
      (k) =>
        `<button data-act="atPick" data-arg="${esc(k)}" class="at-tag" title="${esc(k)}">${esc(label(k))}</button>`
    )
    .join('');
const navigation = (type, key, v) => {
  if (type === 'decisions') return ['atTask', key, v.name];
  if (type === 'objects') return ['atPick', key, label(key)];
  if (type === 'links') return ['atLink', key, linkName(v)];
  if (type === 'goal') return ['atGoal', '', U.s.agent?.goal || U.s.name];
  return ['atImpl', type + ':' + key, type === 'actions' ? actionName(key) : title(v, key)];
};
const chip = (state, text = statusLabel[state]) => `<span class="lp-status is-${state}">${esc(text)}</span>`;
const rec = (t, k, task) => {
  const { state } = evidence(t, k, task);
  const note =
    state === 'linked'
      ? '稿件引用'
      : state === 'absent'
        ? t === 'actions'
          ? '未记录执行'
          : data().functions[k]?.sourceRef
            ? '未记录引用'
            : '无结果'
        : state === 'used'
          ? '有结果'
          : statusLabel[state];
  return chip(state, note);
};
const implButton = (t, k, task = null) => {
  if (!data()[t][k]) return '';
  const it = resource(t, k);
  const name = t === 'actions' ? actionName(k) : it.name;
  return `<button data-act="atImpl" data-arg="${esc(t + ':' + k)}" class="at-branch" title="${esc(name)}">${icon(t)}<span>${esc(name)}</span>${running() ? rec(t, k, task) : ic('right', 14)}</button>`;
};
function row(type, k, v) {
  const a = getA(),
    chosen = a.tab === type && (type === 'goal' || current(a) === k);
  const [action, arg, name] = navigation(type, k, v);
  const link = type === 'links',
    isTask = type === 'decisions';
  const hint = link
    ? label(v.from) + ' → ' + label(v.to)
    : type === 'objects'
      ? running()
        ? evidence('objects', k).rows.length + ' 项记录'
        : Object.keys(v.properties || {}).length + ' 属性'
      : type === 'functions' && v.version
        ? 'v' + v.version
        : '';
  const fields = Object.entries(v.properties || {}).flatMap(([p, s]) => [p, s.label]);
  const match = [
    k,
    name,
    link ? hint : '',
    v.name,
    v.as_role,
    ...(v.aliases || []),
    ...fields,
    description(v),
    v.topic,
    isTask && v.id,
    ...(isTask ? Object.entries(subject(v.id)?.results || {}).flatMap(([id, f]) => [id, f.label]) : []),
    v.q?.question,
    v.q?.acceptance,
  ].join(' ');
  return `<button data-act="${action}" data-arg="${esc(arg)}" data-filter="${esc(match)}" title="${esc(name + ' · ' + (link ? hint : k))}" class="at-tree-btn ${chosen ? 'chosen' : ''}" aria-pressed="${chosen}">${icon(type, 14)}
 <span>${esc(name)}${link ? `<small>${esc(hint)}</small>` : ''}</span>
 ${U.graphHost?.marker(type, isTask ? v.id : k) || ''}${hint && !link ? `<small>${esc(hint)}</small>` : isTask && running() ? chip(v.run.status) : ''}</button>`;
}
function tree(drawer = false) {
  const a = getA();
  const entriesByType = Object.entries(types)
    .map(([type, pair]) => [type, running() && type === 'objects' ? ['对象'] : pair])
    .filter(([type]) => type !== 'functions' && (!running() || ['objects', 'decisions'].includes(type)));
  const sections = entriesByType.map(([type, [name]]) => {
    const entries =
      type === 'goal'
        ? [['goal', {}]]
        : type === 'decisions'
          ? [...projection().tasks]
          : Object.entries(data()[type]);
    const sorted = new Map();
    for (const [k, v] of entries) {
      const group =
        type === 'decisions' ? v.topic : type === 'objects' && entries.length > 9 ? k.split('.')[0] : '';
      if (!sorted.has(group)) sorted.set(group, []);
      sorted.get(group).push(row(type, k, v));
    }
    const items = [...sorted]
      .map(([group, html]) => `${group ? `<b class="lp-topic-name">${esc(group)}</b>` : ''}${html.join('')}`)
      .join('');
    const open = treeOpen(type);
    return `<details ${open ? 'open' : ''} class="at-tree-section" data-type="${type}"><summary>${ic('down', 12)}${icon(type, 16)}${name}<small>${entries.length}</small></summary>
    <div class="at-section-list">${items || '<small class="at-none">暂无定义</small>'}</div></details>`;
  });
  return `<aside class="at-tree ${drawer ? 'card' : 'ob-directory'}">
 <div class="at-search">${search(drawer ? 'at-finder' : 'at-search', running() ? '查找对象或决策' : drawer ? '搜索对象、关系或决策' : '查找本体定义', a.query)}</div>
 <div class="at-tree-body scroll" data-scroll="at-tree-${current(a) ? 'selected' : 'overview'}">${sections.join('')}<small class="at-no-match" hidden>没有匹配的内容</small></div></aside>`;
}
const taskButton = (
  t,
  subtitle = true
) => `<button class="lp-task-link" data-type="decisions" data-id="${esc(t.key)}" data-act="atTask" data-arg="${esc(t.key)}">
 ${icon('decisions', 16)}<span><b>${esc(t.name)}</b>${subtitle && t.q ? `<small>${esc(t.q.question)}</small>` : ''}</span>${running() ? chip(t.run.status) : ''}</button>`;

function meta() {
  const items = [...projection().tasks.values()].filter((t) => !running() || t.run.status !== 'absent');
  const issues = Object.entries(U.s.facts).filter(([, f]) => f.pending || f.conflict);
  const degrees = new Map(Object.keys(data().objects).map((k) => [k, 0]));
  for (const l of Object.values(data().links)) {
    for (const k of new Set([l.from, l.to])) if (degrees.has(k)) degrees.set(k, degrees.get(k) + 1);
  }
  const keys = [...degrees].sort((a, b) => b[1] - a[1]).slice(0, 4);
  return `<div class="at-ins-head">${kind('goal')}<h2>${esc(U.s.agent?.goal || U.s.name)}</h2>
 <p>${running() ? `修订 r${U.s.rev} · 查看有依据的结果和仍需核实的记录。` : '点选对象查看属性与关系。选择决策查看输入、动作和影响。'}</p>
 ${btn('nav', '查看 Agent 定义', 'target', 'slim', 'agent')}</div>${U.graphHost?.tools('goal', '') || ''}
 ${
   !running() && keys.length
     ? `<section class="ob-hubs"><h3>主要对象<small>按关系数量</small></h3>
 ${keys.map(([id, degree]) => `<button class="at-branch" data-act="atPick" data-arg="${esc(id)}">${icon('objects')}<span>${esc(label(id))}</span><small>${degree} 条关系</small>${ic('right', 14)}</button>`).join('')}</section>`
     : ''
 }
 ${
   items.length
     ? `<section><h3>${running() ? '本次结果' : '决策事项'}<small>${items.length}</small></h3>${items
         .slice(0, 6)
         .map((t) => taskButton(t))
         .join(
           ''
         )}${items.length > 6 ? btn('atShelf', '查看全部决策', 'target', 'slim plain', 'decisions') : ''}</section>`
     : ''
 }
 ${running() ? `<section><h3>待核与冲突</h3>${issues.length ? factList(issues) : '<p>没有标为待核或冲突的结果。</p>'}</section>` : ''}
 ${origin('')}`;
}
function taskRefs(type, key) {
  const refs = ownersOf(type, key);
  return refs.length
    ? `<section><h3>关联决策 <small>${refs.length}</small></h3>${(type === 'objects' ? refs.slice(0, 3) : refs).map((t) => taskButton(t)).join('')}${type === 'objects' && refs.length > 3 ? btn('dnRelated', '查看全部 ' + refs.length + ' 项关联决策', 'panel', 'slim plain') : ''}</section>`
    : '';
}
function sourceMarks(rows) {
  const tags = rows.flatMap(([, f]) => (f.evidence || []).map(ev => inputTag(ev.ref)));
  return [...new Set(tags)].map(sourceBadge).join('');
}
function factList(rows) {
  const multiple = new Set(rows.map(([, f]) => f.scope).filter(Boolean)).size > 1;
  const property = f => f.field && obj(f.object)?.properties?.[f.field]?.label;
  return rows
    .map(
      ([k, f]) =>
        `<button class="at-fact lp-fact" data-act="openFact" data-arg="${esc(k)}"><span>${sourceMarks([[k, f]])}${esc(property(f) || f.label)}${(multiple || f.field) && f.scope ? `<small> · ${esc(f.scope)}</small>` : ''}</span><b>${esc(short(factText(f), 64))}</b>${stateOfOne(f)}</button>`
    )
    .join('');
}
function stateOfOne(f) {
  if (f.conflict) return chip('conflict');
  if (f.kind === 'proposal') return chip('proposed');
  if (f.pending || f.value == null || f.value === '待核') return chip('missing');
  if (f.source?.type === 'manual') return chip('manual', '修订 r' + f.source.rev);
  return '';
}
function structuredResults(f) {
  const fields = resultFields(f);
  if (!fields.length) return '';
  return `<dl class="ob-field-values">${fields.map(v => `<div><dt>${esc(v.label)}</dt><dd>${esc(v.value)}</dd></div>`).join('')}</dl>`;
}

function contextualValues(id, direct) {
  const {examples, related, indexed, reads} = objectContext(id);
  if (!examples.length && !related.length && !indexed)
    return direct ? '' : '<div class="lp-missing">当前修订未记录该对象的取值。</div>';
  const samples = examples.map(v => `<button class="ob-sample" data-act="locate" data-arg="${esc(JSON.stringify([v.ref,v.location]))}">
    <span>${esc(v.header)}<strong>${esc(display(v.value))}</strong></span>
    <small>${esc(Object.values(v.properties).join('、'))}</small><small>${esc(v.location)}</small></button>`);
  return `<section class="ob-evidence">
    ${indexed ? '<button class="at-go" data-pop="list" type="button">查看实例清单中的各项取值</button>' : ''}
    ${reads.length ? `<details open class="ob-reads"><summary>本次取数 · ${reads.length} 条</summary>
      <p>相关判断引用的记录读过对应列，可能用于筛选或汇总。点击查看依据。</p>
      ${factList(reads.slice(0, 2))}
      ${reads.length > 2 ? `<details><summary>其余 ${reads.length-2} 条</summary>${factList(reads.slice(2))}</details>` : ''}
      </details>` : ''}
    ${examples.length ? `<details open><summary>本次输入样例 · ${examples.length} 列</summary>
      <p>按定义指向的原表列展示首个非空值。各列可能来自不同行，点击可核对原文。</p>
      ${samples.slice(0, 2).join('')}
      ${samples.length > 2 ? `<details><summary>其余 ${samples.length-2} 列</summary>${samples.slice(2).join('')}</details>` : ''}
      </details>` : ''}
    ${related.length ? `<h3>相关判断 · ${related.length} 条</h3>
      <p>这些决策的定义涉及此对象。结果保留原判断范围，不能直接当作单个对象的属性值。</p>
      ${related.map(([key,f],i) => `<details ${i===0?'open':''}><summary>${esc(f.judgment.title || f.label)}　${f.judgment.applicability==='outside'?'不适用':f.pending || f.judgment.status==='unknown'?'待核':'有结果'}</summary>
        <small>${esc(f.scope || f.judgment.entity || '')}</small>
        <button class="ob-outcome" data-act="openFact" data-arg="${esc(key)}">${esc(factText(f))}${ic('right',14)}</button>
        ${structuredResults(f)}
      </details>`).join('')}` : ''}
    ${!direct ? '<small>本次未单独登记该对象的属性值。</small>' : ''}
  </section>`;
}
export function runFacts(task) {
  const run = task.run;
  if (!run.results.length) return '<div class="lp-missing">本次修订没有这个问题的判断记录。</div>';
  const revisions = run.inputs.filter(([, f]) => f.source?.type === 'manual');
  const issue = run.rows.find(([, f]) => f.conflict) || run.rows.find(([, f]) => f.pending);
  const changed = Object.values(U.s.trace).filter(
    (t) => t.status === 'edited' && t.path.some((p) => run.direct.has(p))
  );
  const missing = run.results.filter(([k]) => !projection().references.has(k));
  const sources = sourceMarks(run.rows);
  const review = U.s.reading?.reviews?.[task.id];
  const proofs = [...(review?.logic || []).flatMap(rule=>rule.sources || []),
    ...Object.values(review?.actionSources || {}).flat()];
  const basis = [...new Set(proofs.filter(v=>v.ref).map(v=>v.sourceTag))].map(sourceBadge).join('');
  return `<section class="lp-results"><h3>本次结果 <small>修订 r${U.s.rev}</small></h3>
 ${sources ? `<p class="lp-sources">输入来源　${sources}</p>` : ''}
 ${basis ? `<p class="lp-basis">定义依据　${basis}</p>` : ''}
 ${factList(run.results)}
 ${run.outputs.map(([, f]) => resultFields(f).length ?
   `<details open><summary>结果字段${f.scope ? ' · ' + esc(f.scope) : ''}</summary>${structuredResults(f)}</details>` : '').join('')}
 ${run.outputs
   .filter(([, f]) => f.kind !== 'calc' && f.logic)
   .map(([, f]) => `<p>${esc(short(f.logic, 260))}</p>`)
   .join('')}
 ${issue ? `<div class="lp-missing ${issue[1].conflict ? 'conflict' : ''}">${issue[1].conflict ? '约束冲突' : '依据待核'} · ${esc(issue[1].label)}</div>` : ''}
 ${revisions.length ? `<p>${chip('manual')} ${esc(revisions.map(([, f]) => f.label).join('、'))}</p>` : ''}
 ${changed.length ? `<p>${chip('manual', '稿件改写')} ${changed.length} 个引用有人工修改</p>` : ''}
 ${missing.length ? `<div class="lp-missing">工作稿未引用 · ${esc(missing.map(([, v]) => v.label).join('、'))}</div>` : ''}
 <div class="lp-pages">${run.pages.size ? '<small>稿件引用</small>' : ''}${[...run.pages]
   .sort(([a], [b]) => a - b)
   .map(
     ([n, refs]) =>
       `<button data-act="openTrace" data-arg="${esc(refs.keys().next().value)}" title="${esc(U.s.pages[n - 1]?.title)} · ${refs.size} 处引用">P${n}</button>`
   )
   .join('')}</div>
 </section>`;
}
const projectLink = () =>
  U.gMode === 'atlas' && (!U.graphHost || U.graphHost.hasCases())
    ? btn('atProject', '项目实例', 'file', 'slim plain')
    : '';

function taskDetail(t) {
  const recorded = t.run.status !== 'absent';
  const project = U.gMode === 'project';
  const choice = U.gDirectory?.focus;
  const group = (choice?.id === t.id && t.elements.find(v => v.name === choice.name)?.group) || t.topic;
  const header = `<div class="at-ins-head action-heading">
    <div class="inline">${kind('decisions')}${project ? chip(t.run.status) : group ? pill(group) : ''}</div>
    <h2>${esc(t.name)}</h2></div>`;
  if (project) {
    const selected = t.actions.filter(k => evidence('actions', k, t).state !== 'absent');
    return `${header}${feedbackLinks(t.id)}${runFacts(t)}
      ${selected.length ? `<h3>已选动作</h3>${actionList({ actions: selected })}` : ''}
      ${t.run.inputs.length ? `<details><summary>输入与出处 · ${t.run.inputs.length}</summary>${factList(t.run.inputs)}</details>` : ''}
      <div class="at-tools">${recorded ? btn('openJudgment', '查看本次判断', 'flow', 'slim primary', t.id) : ''}${btn('gMode', '查看定义', 'graph', 'slim', 'atlas')}</div>`;
  }
  const wording = U.s.reading?.decisions?.[t.id];
  const groups = [['输入', t.reads], ['影响', t.writes], ['前置决策', t.upstream], ['后续决策', t.downstream]];
  return `${header}
    ${U.graphHost?.tools(obj(t.id) ? 'objects' : 'decisions', t.id) || feedbackLinks(t.id)}
    ${decisionReview(t.id)}
    ${actionList(t)}
    <div class="at-tools decision-links">${btn('openFlow', '决策流', 'flow', 'slim plain', t.id)}${projectLink()}
      ${U.s.controls?.[t.id] ? btn('trial', '试算', 'swap', 'slim', t.id) : ''}
      ${U.graphHost || U.s.agentRun || U.s.role !== 'developer' ? '' : btn('askObject', '发起访谈', 'interview', 'slim', t.id)}</div>
    <details class="decision-more"><summary>决策说明与关联</summary>
      ${wording ? `<p>${esc(wording)}</p>` : ''}
      ${groups.filter(([, ids]) => ids.length).map(([name, ids]) =>
        `<h4>${name}</h4><div class="at-tags">${listButtons(ids)}</div>`).join('')}
      ${origin(t.id)}
    </details>`;
}

function origin(id) {
  if (U.graphHost) return '';
  const s = U.s,
    g = data(),
    sel = s.selection || {},
    own = Object.values(s.knowledge?.entries || {}).filter((x) => x.object === id);
  const refs = distinct(own.flatMap((x) => (x.evidence || []).map((e) => e.ref)));
  const rows = (s.conversations || []).filter((v) => v.object === id);
  return `<section class="at-origin"><h3>来源与状态</h3><button class="at-line-link" data-act="gModules">${ic('stack', 15)}${esc(sel.candidate ? '候选 · ' + sel.candidate : sel.lock ? '版本锁 · ' + sel.lock : '项目选版')}${ic('right', 14)}</button>
 ${id ? `<p>${esc(id.split('.')[0])} · ${esc(g.modules[id.split('.')[0]] || '当前定义')}</p>` : ''}
 ${rows.length ? `<p>关联访谈 ${rows.length} 条，其中 ${rows.filter((v) => v.simulation_only).length} 条为模拟记录。</p>` : ''}
 ${refs.length ? `<small>关联资料</small><p>${refs.map((ref) => sourceBadge(s.docs[ref]?.sourceTag) + esc(s.docs[ref]?.name || ref)).join('、')}</p>` : ''}
 ${id ? btn('libraryObject', '查看相关知识', 'book', 'slim', id) : ''}</section>`;
}

function features(id) {
  const v = obj(id);
  if (!v) return '';
  const declared = running() ? [] : Object.entries(v.properties || {});
  const facts = (!running() ? [] : projection().byObject.get(id) || []).filter(
    ([, v]) => !U.questionId || !v.question || U.questionId === v.question
  );
  const keys = new Set(facts.map(([k]) => k));
  const affected = Object.values(U.s.trace).filter((r) => r.path.some((k) => keys.has(k)));
  const pageCount = new Set(affected.map((t) => t.page)).size;

  return `${affected.length ? `<button class="at-go" data-act="traceObject" data-arg="${esc(id)}">${ic('flow', 16)}影响 ${pageCount} 页 · ${affected.length} 个要素${ic('arrow', 14)}</button>` : ''}
 ${facts.length ? `<details open><summary>项目数据与判断 · ${facts.length}</summary>${factList(facts)}</details>` : ''}
 ${running() ? contextualValues(id, facts.length) : ''}
 ${declared.length ? `<details open><summary>属性 · ${declared.length}</summary>${declared.map(([k, r]) => `<div class="at-field"><span title="${esc(k)}">${esc(r.label || k)}</span><small>${esc(r.unit || r.type || '未指定')}</small></div>`).join('')}</details>` : ''}
`;
}
function linkItem(id, key, v) {
  const forward = v.from === id;
  return `<button class="at-branch" data-act="atLink" data-arg="${esc(key)}">${icon('links')}
    <span>${esc(linkName(v))}<small>${forward ? '→' : '←'} ${esc(label(forward ? v.to : v.from))}</small></span>${ic('right', 13)}</button>`;
}
function linkDetail(v) {
  const [a, b] = arc(v);
  if (running()) {
    const { rows } = evidence('links', getA().link, openTask(getA()));
    return `<div class="at-ins-head">${pill('项目记录 · r' + U.s.rev, 'green')}
      <h2>${esc(label(a))} → ${esc(label(b))}</h2></div>
      ${rows.length ? factList(rows) : '<div class="lp-missing">本次没有这条关系的记录。</div>'}`;
  }
  const fields = Object.entries(v.fields || {});
  const endpoints = (a, b) =>
    `<div class="at-tags">${listButtons([a])}${ic('arrow', 15)}${listButtons([b])}</div>`;
  return `<div class="at-ins-head">${kind('links')}<h2>${esc(linkName(v))}</h2><small>${esc([v.module, v.name].filter(Boolean).join(' · '))}</small></div>
    ${U.graphHost?.tools('links', getA().link) || ''}
    <section><h3>定义方向</h3>${endpoints(v.from, v.to)}
      ${v.as_role ? `<p>关系角色　${esc(v.as_role)}</p>` : ''}
      ${['qualification', 'cardinality', 'takes'].map((key, i) => (v[key] ? `<p>${['限定条件', '基数', '取值'][i]}　${esc(explanation(v[key]))}</p>` : '')).join('')}
    </section>
    ${
      isFlow(v)
        ? `<section><h3>信息流向 · ${v.role === 'input' ? '输入' : '输出'}</h3>${endpoints(a, b)}
      ${v.role === 'input' ? '<p>输入依赖指向被读取的对象。决策流从提供数据的对象画向使用者。</p>' : ''}
      ${canTrace(v.from) ? btn('openFlow', '查看决策流', 'flow', 'slim', v.from) : ''}</section>`
        : ''
    }
    ${taskRefs('links', getA().link)}
    ${fields.length ? `<section><h3>关联属性 · ${fields.length}</h3>${fields.map(([k, u]) => `<div class="at-field"><span title="${esc(k)}">${esc(obj(v.to)?.properties?.[k]?.label || k)}</span><small>${esc(u || '')}</small></div>`).join('')}</section>` : ''}`;
}
function linkedResults(id) {
  if (U.graphHost) return '';
  const rows = Object.entries(U.s.selection?.capabilities || {}).filter(([, c]) => c.object === id);
  if (!rows.length) return '';
  const card = ([key, c]) => {
    const allowed = U.s.capabilities?.some((t) => t.capability === key);
    return `<p>${esc(c.result)} · ${esc(c.sheet)}</p><small>${esc(c.reason)}</small>
      ${allowed ? btn('work-goal', '查看取数与执行', 'play', 'slim', c.question) : '<p>当前未授权或绑定版本不可用</p>'}`;
  };
  return `<section><h3>关联交付成果</h3>${rows.map(card).join('')}</section>`;
}

function inspector(a, item) {
  if (a.task) return taskDetail(projection().tasks.get(a.task));
  if (item) return capabilityDetail(item);
  if (a.link) return linkDetail(data().links[a.link]);
  const id = a.select,
    o = obj(id);
  if (!o) return meta();
  if (running())
    return `<div class="at-ins-head">${kind('objects')}<h2>${esc(label(id))}</h2>
      <div class="at-tools">${btn('gMode', '查看本体定义', 'graph', 'slim', 'atlas')}</div></div>
      ${features(id)}${taskRefs('objects', id)}${U.graphHost?.tools('objects', id) || ''}`;
  const links = linksOf(id);
  const dec = isDecision(id);
  const task = openTask(a);
  const attached = (o.actions || []).filter((k) => !task || task.actions.includes(k));
  return `<div class="at-ins-head">
     <div class="inline">${kind('objects')}${dec ? pill('关联决策', 'blue') : ''}</div>
     <h2>${esc(label(id))}</h2><small>${esc(id)}</small>
     ${o.description ? `<p>${esc(o.description)}</p>` : ''}
     ${o.identity ? `<p>识别范围　${esc(o.identity)}</p>` : ''}
     ${o.parents?.length ? `<div class="at-tags">继承自 ${listButtons(o.parents)}</div>` : ''}
     <div class="at-tools">
     ${canTrace(id) ? btn('openFlow', '查看决策流', 'flow', 'slim primary', id) : ''}
     ${U.s.controls?.[id] ? btn('trial', '试算', 'swap', 'slim', id) : ''}
     ${dec && !U.graphHost && U.s.role === 'developer' ? btn('askObject', '发起访谈', 'interview', 'slim', id) : ''}</div>
    </div>
    ${U.graphHost?.tools('objects', id) || ''}
    ${placement(id)}
    ${linkedResults(id)}
    ${features(id)}
    ${taskRefs('objects', id)}
    ${links.length ? `<details open><summary>${icon('links')}关系 · ${links.length}</summary>${links.map(([k, l]) => linkItem(id, k, l)).join('')}</details>` : ''}
    ${attached.length ? `<details ${task ? 'open' : ''}><summary>动作 · ${attached.length}</summary>${attached.map((k) => implButton('actions', k, task)).join('')}</details>` : ''}
    ${task ? reverseDeps(id, task) : ''}
    ${projectLink()}
    ${origin(id)}`;
}

function reverseDeps(id, task) {
  const list = [...projection().resources.values()].filter(
    (v) =>
      v.tab === 'actions' &&
      task.actions.includes(v.key) &&
      v.objects.includes(id) &&
      !(obj(id)[v.tab] || []).includes(v.key)
  );
  const direct = list.length
    ? `<section><h3>哪些动作用到它</h3>${list.map((it) => implButton(it.tab, it.key, task)).join('')}</section>`
    : '';
  return direct;
}
function capabilityDetail(it) {
  const task = openTask(getA());
  const back = task ? btn('atTask', '返回决策', 'back', 'slim plain ob-up', task.key) : '';
  if (it.tab === 'actions')
    return back + actionView(it.key, running() ? rec('actions', it.key, task) : '', task?.id || getA().select);
  // Audit-only lookups remain separate from the expert action editor.
  return back + functionDescription(it.key);
}

function ontologyTerms() {
  const g = data();
  const examples = (kind) => {
    const items = Object.entries(g[kind]);
    return items
      .slice(0, 2)
      .map(([id, v]) => (kind === 'links' ? linkName(v) : title(v, id)))
      .join('、');
  };
  const rows = [
    [
      'objects',
      'Object',
      '表示业务中的实体或事件。属性（Property）描述它的特征，选中项目实例可查看具体取值。',
    ],
    ['links', 'Link', '描述对象之间的关联。选择一条关系可查看起点、终点和关联的含义。'],
    ['functions', 'Function', '定义判断、校验或计算逻辑。模型可参考自然语言定义，自动执行需要绑定实现。'],
    ['actions', 'Action', '定义允许提交的变更、提交条件和影响范围。动作是否执行，以项目中的执行记录为准。'],
  ];
  const list = rows
    .map(([key, english, meaning]) => {
      const names = examples(key);
      return `<section>
      <h3>${kind(key)}<span lang="en">${english}</span></h3>
      <p>${meaning}</p>
      ${names ? `<small>本版示例　${esc(names)}</small>` : ''}
    </section>`;
    })
    .join('');
  modal(
    '本体术语',
    `<div class="ontology-terms">${list}
    <footer><b>决策事项</b>　由 Agent 组织输入、规则和动作。决策依赖单独展示，不计入对象间的关系。</footer>
  </div>`
  );
}
function legend(a, item) {
  const task = openTask(a);
  const basic = `<span>${icon('objects', 15)}${running() ? '项目取值' : '对象'}</span><span>${ic('arrow', 17)}${running() ? '实际依赖' : '关系'}</span>`;
  const direct = item?.objects?.length;
  const effect =
    direct && item.tab === 'functions' ? '返回' : direct && item.tab === 'actions' ? '写入' : '影响';
  const flow =
    direct && item.def.sourceRef
      ? '<span><i class="lp-key scope"></i>适用范围</span>'
      : `<span><i class="lp-key read"></i>读取</span><span><i class="lp-key effect"></i>${effect}</span>`;
  return `<div class="at-legend"><div class="lp-lines">${task ? flow : basic}${projection().tasks.size ? `<span>${icon('decisions', 15)}决策路径</span>` : ''}</div>
 <span class="lp-hover" aria-live="polite"></span>
 ${running() ? '' : btn('atTerms', '术语', 'info', 'slim plain lp-terms')}
 ${btn('atGoal', '交付目标', 'target', 'slim plain lp-goal')}
 ${ico('atBrowse', 'panel', '打开结构目录')}
 <div class="at-zooms">${ico('atZoom', 'minus', '缩小图谱', '0.85')}<button id="at-zoom-pct" data-act="atFit" title="适应画布">100%</button>${ico('atZoom', 'add', '放大图谱', '1.2')}</div></div>`;
}
export function atlas() {
  const a = getA();
  if (current(a) && !(a.task ? projection().tasks.has(a.task) : data()[a.tab]?.[current(a)])) {
    U.atlas = null;
    return atlas();
  }
  const item = a.impl && resource(a.tab, a.impl);
  const inspect = (current(a) || a.goal) && !a.hide;
  const project = U.gMode === 'project';
  const directory = decisionDirectory(a.context, a.tab === 'objects' ? a.select : '');
  const tools = `${project ? btn('gEvidenceMap', '依据与引用', 'flow', 'slim') : ''}
   ${current(a) ? btn('atFocus', a.focus ? '显示全部' : '只看关联', 'filter', 'slim ' + (a.focus ? 'active' : '')) : ''}
   ${a.hide && current(a) ? btn('atDetails', '详情', 'panel', 'slim') : ''}
   ${current(a) || a.goal ? btn('atReset', project ? '清除选择' : '返回全景', 'back', 'slim ob-back') : ico('atReset', 'refresh', '还原视角')}
   ${ico('atWide', a.big ? 'close' : 'zoom', a.big ? '退出大图' : '展开大图')}`;
  return `<div class="atlas ob-atlas ${directory.panel ? 'with-decisions' : ''} ${a.big ? 'is-wide' : ''} ${inspect ? 'has-details' : ''}">
   ${directory.panel}<section class="at-center card">
   ${project && U.graphHost ? `<div class="ob-case">${U.graphHost.casePicker()}</div>` : ''}
   <div class="at-stage">${ontologyMap(a, tree(), tools, directory)}</div>${legend(a, item)}</section>
   ${
     inspect
       ? `<aside class="at-inspector card scroll" data-scroll="at-info-${running()}-${a.tab}-${esc(current(a))}">
   ${ico('atDetails', 'close', '收起详情', '', 'ob-close')}${inspector(a, item)}</aside>`
       : ''
   }</div>`;
}
function pan() {
  const a = getA(),
    v = $('#lp-svg .at-viewport');
  if (!v) return;
  v.closest('svg').classList.toggle('magnified', a.z !== 1);
  v.setAttribute('transform', `translate(${a.x} ${a.y}) scale(${a.z})`);
  $('#at-zoom-pct').textContent = Math.round(a.z * 100) + '%';
  $('#at-graph')?.dispatchEvent(new Event('positions'));
}
function zoom(k, p) {
  const a = getA(),
    el = $('#lp-svg');
  if (!el) return;
  const z = Math.min(10, Math.max(0.45, a.z * k));
  p = p || { x: el.viewBox.baseVal.width / 2, y: el.viewBox.baseVal.height / 2 };
  a.x = p.x - ((p.x - a.x) * z) / a.z;
  a.y = p.y - ((p.y - a.y) * z) / a.z;
  a.z = z;
  pan();
}
function fit() {
  Object.assign(getA(), { x: 0, y: 0, z: 1 });
  pan();
}
function searchKey(e) {
  if (e.key === 'Escape') e.target.blur();
  if (e.key === 'Enter') {
    e.preventDefault();
    e.target.closest('.at-tree').querySelector('details[open] [data-filter]:not([hidden])')?.click();
  }
}
function filter(value) {
  const q = value.trim().toLowerCase();
  for (const el of $$('.at-tree [data-filter]'))
    el.hidden = !!q && !el.dataset.filter.toLowerCase().includes(q);
  for (const part of $$('.at-tree-section')) {
    part.hidden = q ? !part.querySelector('[data-filter]:not([hidden])') : part.dataset.type === 'functions';
    part.open = q ? !part.hidden : treeOpen(part.dataset.type);
    for (const header of $$('.lp-topic-name', part)) header.hidden = !!q;
  }
  for (const note of $$('.at-no-match'))
    note.hidden = !!$('.at-tree-section:not([hidden])', note.closest('.at-tree'));
}

export function afterAtlas() {
  const a = getA(),
    el = $('#lp-svg'),
    input = $('#at-search');
  if (input) {
    input.value = a.query;
    filter(a.query);
    input.addEventListener('keydown', searchKey);
  }
  if (!el) return;
  mountPlacement();
  mountMap(a, pan);
  const selected = current(a) && $('.at-tree-btn.chosen');
  if (selected && !selected.hidden && selected.offsetParent && !narrow.matches)
    selected.scrollIntoView({ block: 'nearest' });
  const coords = (e) => new DOMPoint(e.clientX, e.clientY).matrixTransform(el.getScreenCTM().inverse());
  el.addEventListener(
    'wheel',
    (e) => {
      if (narrow.matches && !e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      zoom(Math.exp(-e.deltaY * 0.0015), coords(e));
    },
    { passive: false }
  );
  el.addEventListener('pointerdown', (e) => {
    if (
      e.target.closest('[data-act]') ||
      e.button !== 0 ||
      (narrow.matches && e.pointerType === 'touch' && a.z === 1)
    )
      return;
    const start = coords(e),
      x = a.x,
      y = a.y;
    el.setPointerCapture(e.pointerId);
    el.onpointermove = (f) => {
      const p = coords(f);
      a.x = x + p.x - start.x;
      a.y = y + p.y - start.y;
      pan();
    };
    el.onpointerup = el.onpointercancel = () => {
      el.onpointermove = null;
    };
  });
}

function select(id, tab = 'objects', key = '', question = '', focus = false) {
  const a = getA();
  const target = tab === 'objects' ? id : key;
  // A direct lookup of an object never implies a decision. Keep a chosen
  // decision only while drilling through its own definitions.
  const previous = openTask(a);
  const context =
    tab === 'decisions'
      ? key
      : question && projection().tasks.has(question)
        ? question
        : previous && !U.questionId && previous[tab]?.includes(target)
          ? previous.key
          : '';
  const changed = focus !== a.focus || focus || context !== a.context || a.select !== id;
  a.goal = a.hide = false;
  Object.assign(a, {
    select: subject(id) ? id : '',
    tab: id || target ? tab : 'goal',
    link: tab === 'links' ? key : '',
    via:
      tab === 'functions' &&
      a.tab === 'actions' &&
      context === a.context &&
      (previous?.functions.includes(key) || resource('actions', a.impl)?.criteria.includes(key))
        ? a.impl
        : '',
    impl: capabilities.includes(tab) ? key : '',
    task: tab === 'decisions' ? key : '',
    context,
    focus: focus && !!target,
    ...(changed ? { x: 0, y: 0, z: 1 } : {}),
  });
  U.questionId = question;
  U.gSelected = a.select;
  if (U.gMode !== 'atlas' && (U.gMode !== 'project' || U.gMap)) enterGraphView('atlas');
  U.gTransform = null;
  U.gFocus = false;
  U.gLayer = '';
  return navigate('graph');
}
export function syncInstance(id) {
  if (!id || getA().select === id) return;
  const task = taskFor(id);
  U.atlas = null;
  if (!obj(id) && !task) return;
  const a = getA();
  Object.assign(a, {
    select: id,
    tab: task ? 'decisions' : 'objects',
    task: task?.key || '',
    context: task?.key || '',
  });
}
export function showAtlas(id, question = '') {
  enterGraphView('atlas');
  const a = getA();
  a.big = false;
  a.query = '';
  a.z = 1;
  a.x = 0;
  a.y = 0;
  const task = question ? projection().tasks.get(question) : judgements()[id] ? taskFor(id) : null;
  if (task) return select(id, 'decisions', task.key, question);
  if (judgements()[id]) return chooseDecision(id);
  select(id, 'objects', '', question);
}
function chooseDecision(id) {
  const task = taskFor(id);
  if (task) return U.handlers.atTask(task.key);
  const options = [...projection().tasks.values()].filter((t) => t.id === id);
  modal('选择决策事项', options.map((t) => taskButton(t)).join(''));
}
function contextFor(type, key) {
  const task = projection().tasks.get(U.questionId);
  return task?.[type].includes(key) || questionTarget(U.questionId) === key ? U.questionId : '';
}
function unlock(tab, key) {
  const a = getA();
  if (U.view === 'graph' && !U.gMap && a.tab === tab && current(a) === key) {
    const task = openTask(a);
    if (task && tab !== 'decisions') select(task.id, 'decisions', task.key, task.qid, a.focus);
    else select('');
    return true;
  }
  return false;
}
act({
  atTerms: ontologyTerms,
  atGoal: () => {
    const a = getA();
    const show = !a.goal;
    close();
    const { big, noLabels } = a;
    U.atlas = null;
    Object.assign(getA(), { big, noLabels, goal: show });
    U.gSelected = U.questionId = '';
    U.render();
  },
  atLabels: () => {
    const a = getA();
    a.noLabels = !a.noLabels;
    U.render();
  },
  atShelf: (type) => {
    const tree = $('.at-tree');
    if (type === 'decisions' || !tree?.clientWidth) U.handlers.atBrowse();
    const pane = $('#modal[open] .at-tree') || tree;
    const section = pane?.querySelector(`[data-type="${type}"]`);
    if (!section) return;
    U.inputs['at-search']('');
    if (type === 'decisions') {
      for (const row of $$('.at-tree-section', pane)) row.open = false;
    }
    section.open = true;
    section.scrollIntoView({ block: 'nearest' });
    section.querySelector('button')?.focus({ preventScroll: true });
  },
  atProject: () => U.handlers.gMode('project'),
  atTask: (key, origin) => {
    const task = projection().tasks.get(key);
    if (!task || (origin !== 'element' && unlock('decisions', key))) return;
    const keepQuestion = U.questionId === task.qid || projection().shared.has(task.id);
    select(task.id, 'decisions', key, keepQuestion ? task.qid : '', getA().focus);
  },
  atExplore: (id) => {
    const task = taskFor(id);
    if (task) U.handlers.atTask(task.key);
    else U.handlers.atPick(id);
  },
  atPick: (id) => {
    if (U.view !== 'graph') return showAtlas(id);
    if (judgements()[id]) return chooseDecision(id);
    if (unlock('objects', id)) return;
    select(id, 'objects', '', contextFor('objects', id), !!id && getA().focus);
  },
  atLink: (key) => {
    const l = data().links[key];
    if (!l || unlock('links', key)) return;
    const id = [l.from, l.to].includes(getA().select) ? getA().select : l.from;
    select(id, 'links', key, contextFor('links', key), getA().focus);
  },
  atImpl: (value) => {
    const i = value.indexOf(':'),
      type = value.slice(0, i),
      key = value.slice(i + 1);
    const item = resource(type, key);
    if (!item || unlock(type, key)) return;
    const a = getA();
    const task = openTask(a);
    const id = task?.[type].includes(key)
      ? task.id
      : item.owners.includes(a.select)
        ? a.select
        : item.owners[0] || item.objects[0] || '';
    select(id, type, key, contextFor(type, key), a.focus);
  },
  atZoom: (k) => zoom(+k),
  atFit: fit,
  atDetails: () => {
    const a = getA();
    a.hide = !a.hide;
    U.render();
  },
  atBrowse: () => {
    modal('结构目录', tree(true), 'at-side-browser');
    filter(getA().query);
    $('#at-finder').addEventListener('keydown', searchKey);
    $('#at-finder').focus();
  },
  atWide: () => {
    const a = getA();
    a.big = !a.big;
    fit();
    U.render();
  },
  atFocus: () => {
    const a = getA();
    a.focus = !a.focus;
    fit();
    U.render();
  },
  atReset: () => {
    const big = getA().big;
    U.atlas = null;
    getA().big = big;
    select('');
  },
});
U.inputs['at-search'] = U.inputs['at-finder'] = (q) => {
  getA().query = q;
  for (const el of $$('#at-finder,#at-search')) if (el.value !== q) el.value = q;
  filter(q);
};
