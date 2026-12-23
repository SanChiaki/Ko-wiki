// A single focus for the hierarchy, the layered canvas and the detail panel.
import { U, $, $$, act, btn, cut, esc, ic, ico, modal, navigate, pill, search } from './ui.js';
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
  ownersOf,
  projection,
  resource,
  running,
  statusLabel,
  taskFor,
} from './projection.js';
import { ontologyMap, activeKey as current, mountMap, openTask } from './ontology-map.js';

import { functionDescription } from './function-detail.js';
import { decisionDirectory } from './decision-directory.js';
import { visibleBands, placement, mountPlacement } from './graph-settings.js';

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
    folded: [],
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
const kind = (type) =>
  `<span class="ont-${type} at-kind">${icon(type)}${running() && type === 'objects' ? '对象' : types[type][0]}</span>`;
const listButtons = (ids) =>
  distinct(ids)
    .map(
      (k) =>
        `<button data-act="atPick" data-arg="${esc(k)}" class="at-tag" title="${esc(k)}">${esc(label(k))}</button>`
    )
    .join('');
function relationButtons(keys) {
  return keys
    .map((key) => {
      const l = data().links[key];
      return l
        ? `<button class="at-branch" data-act="atLink" data-arg="${esc(key)}">${esc(label(l.from))} → ${esc(linkName(l))} → ${esc(label(l.to))}${ic('right')}</button>`
        : '';
    })
    .join('');
}
const navigation = (type, key, v) => {
  if (type === 'decisions') return ['atTask', key, v.name];
  if (type === 'objects') return ['atPick', key, label(key)];
  if (type === 'links') return ['atLink', key, linkName(v)];
  if (type === 'goal') return ['atGoal', '', U.s.agent?.goal || U.s.name];
  return ['atImpl', type + ':' + key, title(v, key)];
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
  return `<button data-act="atImpl" data-arg="${esc(t + ':' + k)}" class="at-branch" title="${esc(it.name)}">${icon(t)}<span>${esc(it.name)}</span>${running() ? rec(t, k, task) : ''}</button>`;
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
    .filter(([type]) => !running() || ['objects', 'decisions'].includes(type));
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
 <div class="at-search">${search(drawer ? 'at-finder' : 'at-search', running() ? '查找对象或决策' : drawer ? '搜索对象类型、链接类型或决策' : '查找本体定义', a.query)}</div>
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
 <p>${running() ? `修订 r${U.s.rev} · 查看有依据的结果和仍需核实的记录。` : '点选对象类型查看属性与链接类型。选择决策查看函数和操作类型。'}</p>
 ${btn('nav', '查看 Agent 定义', 'target', 'slim', 'agent')}</div>${U.graphHost?.tools('goal', '') || ''}
 ${
   !running() && keys.length
     ? `<section class="ob-hubs"><h3>主要对象<small>按链接数量</small></h3>
 ${keys.map(([id, degree]) => `<button class="at-branch" data-act="atPick" data-arg="${esc(id)}">${icon('objects')}<span>${esc(label(id))}</span><small>${degree} 条链接</small>${ic('right', 14)}</button>`).join('')}</section>`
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
function factList(rows) {
  const multiple = new Set(rows.map(([, f]) => f.scope).filter(Boolean)).size > 1;
  return rows
    .map(
      ([k, f]) =>
        `<button class="at-fact lp-fact" data-act="openFact" data-arg="${esc(k)}"><span>${esc(f.label)}${multiple && f.scope ? `<small> · ${esc(f.scope)}</small>` : ''}</span><b>${esc(short(factText(f), 64))}</b>${stateOfOne(f)}</button>`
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
export function runFacts(task) {
  const run = task.run;
  if (!run.results.length) return '<div class="lp-missing">本次修订没有这个问题的判断记录。</div>';
  const revisions = run.inputs.filter(([, f]) => f.source?.type === 'manual');
  const issue = run.rows.find(([, f]) => f.conflict) || run.rows.find(([, f]) => f.pending);
  const changed = Object.values(U.s.trace).filter(
    (t) => t.status === 'edited' && t.path.some((p) => run.direct.has(p))
  );
  const missing = run.results.filter(([k]) => !projection().references.has(k));
  return `<section class="lp-results"><h3>本次结果 <small>修订 r${U.s.rev}</small></h3>
 ${factList(run.results)}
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
    ? btn('atProject', '查看项目实例', 'file', 'slim')
    : '';

function taskDetail(t) {
  const v = subject(t.id);
  const project = U.gMode === 'project';
  const recorded = project && t.run.status !== 'absent';
  const conditions = t.actions
    .map((k) => resource('actions', k))
    .filter((it) => it && (it.criteria.length || it.def.applies_when || it.outputs.length));
  const impl = conditions.length
    ? `<section class="ob-actions"><h3>操作类型与提交条件</h3>
  ${conditions
    .map(
      (it) => `<div>${implButton('actions', it.key, t)}
  ${it.def.applies_when ? `<p>${esc(explanation(it.def.applies_when))}</p>` : ''}
  ${it.criteria.length ? `<div class="at-tags"><small>先校验</small>${it.criteria.map((k) => implButton('functions', k, t)).join('')}</div>` : ''}
  ${it.outputs.length ? `<p>输出　${esc(it.outputs.join('、'))}</p>` : ''}</div>`
    )
    .join('')}</section>`
    : '';
  const header = `<div class="at-ins-head"><div class="inline">${kind('decisions')}${project ? chip(t.run.status) : t.topic ? pill(t.topic) : ''}</div><h2>${esc(t.name)}</h2>
 ${t.q ? `<div class="lp-question"><small>业务问题</small><b>${esc(t.q.question)}</b></div>` : ''}
 <div class="at-tools">${recorded ? btn('openJudgment', '查看本次判断', 'flow', 'slim primary', t.id) : btn('openFlow', project ? '查看决策逻辑' : '查看决策流', 'flow', 'slim primary', t.id)}${projectLink()}${U.s.controls?.[t.id] ? btn('trial', '试算', 'swap', 'slim', t.id) : ''}${U.graphHost ? '' : btn('askObject', '发起访谈', 'interview', 'slim', t.id)}</div></div>
 ${U.graphHost?.tools(obj(t.id) ? 'objects' : 'decisions', t.id) || ''}`;
  if (project)
    return `${header}${runFacts(t)}
      ${t.run.inputs.length ? `<details open><summary>输入与出处 · ${t.run.inputs.length}</summary>${factList(t.run.inputs)}</details>` : ''}
      <div class="at-tools">${btn('gMode', '查看本体定义', 'graph', 'slim', 'atlas')}</div>`;
  return `${header}
 ${t.q?.acceptance ? `<section><h3>验收要求</h3><p>${esc(t.q.acceptance)}</p></section>` : ''}
 ${v.description ? `<section><h3>判断依据</h3><p>${esc(v.description)}</p></section>` : ''}
 ${impl}
 <section><h3>读取对象</h3><div class="at-tags">${listButtons(t.reads) || '<small>未声明</small>'}</div>
 <h3>影响对象</h3><div class="at-tags">${listButtons(t.writes) || '<small>未声明</small>'}</div>
 ${obj(t.id) ? `<h3>关联对象</h3><div class="at-tags">${listButtons([t.id])}</div>` : ''}
 ${t.upstream.length ? `<h3>前置决策</h3><div class="at-tags">${listButtons(t.upstream)}</div>` : ''}
 ${t.downstream.length ? `<h3>后续决策</h3><div class="at-tags">${listButtons(t.downstream)}</div>` : ''}
 </section>
 ${
   Object.keys(v.results || {}).length
     ? `<section><h3>结果字段</h3>${Object.entries(v.results)
         .map(
           ([k, f]) =>
             `<div class="at-field"><span>${esc(f.label || k)}</span><small>${esc(f.unit || f.type)}</small></div>`
         )
         .join('')}</section>`
     : ''
 }
 ${origin(t.id)}`;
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
 ${refs.length ? `<small>关联资料</small><p>${refs.map((ref) => esc(s.docs[ref]?.name || ref)).join('、')}</p>` : ''}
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
 ${running() ? (facts.length ? `<details open><summary>项目数据与判断 · ${facts.length}</summary>${factList(facts)}</details>` : '<div class="lp-missing">当前修订未记录该对象的取值。</div>') : ''}
 ${declared.length ? `<details open><summary>属性 · ${declared.length}</summary>${declared.map(([k, r]) => `<div class="at-field"><span title="${esc(k)}">${esc(r.label || k)}</span><small>${esc(r.unit || r.type || '未指定')}</small></div>`).join('')}</details>` : ''}
`;
}
function fields(paths, source) {
  return `<ul>${paths
    .map((path) => {
      const owner = objectForPath(path, source),
        key = path.split('.').at(-1);
      const text =
        owner === path
          ? label(path)
          : owner
            ? label(owner) +
              ' · ' +
              ((subject(owner).properties || subject(owner).results)?.[key]?.label || key)
            : path;
      return `<li title="${esc(path)}">${owner ? `<button class="lp-property" data-act="atPick" data-arg="${esc(owner)}">${esc(text)}</button>` : esc(text)}</li>`;
    })
    .join('')}</ul>`;
}
function operationDetail(it) {
  const v = it.def,
    action = it.tab === 'actions';
  const targets = action
    ? it.criteria
    : Object.keys(data().actions).filter((k) => data().actions[k].criteria?.includes(it.key));
  return `<div class="at-ins-head">${kind(it.tab)}
      <h2>${esc(title(v, it.key))}</h2><small>${esc(it.key)}</small>
      <div class="at-tags">${it.owners.length ? listButtons(it.owners) : '<small>尚未关联对象或决策</small>'}</div>
    </div>
    ${U.graphHost?.tools(it.tab, it.key) || ''}
    ${
      action
        ? `<section><h3>操作说明</h3>
      <p>${esc(description(v) || '没有补充说明')}</p>
      ${v.applies_when ? `<p>适用条件　${esc(explanation(v.applies_when))}</p>` : ''}
      ${v.exceptions?.length ? `<p>例外　${esc(explanation(v.exceptions))}</p>` : ''}</section>`
        : functionDescription(it.key, { showOwners: false })
    }
    <section>
      ${targets.length ? `<h4>${action ? '校验函数' : '用于操作类型'}</h4>${targets.map((k) => implButton(action ? 'functions' : 'actions', k)).join('')}` : ''}
    </section>
    <section class="at-rw">
      ${it.fields.length ? `<h3>读取属性${action && it.criteria.length ? '（含校验函数）' : ''}</h3>${fields(it.fields, it.key)}` : ''}
      ${it.changed.length ? `<h3>${action ? '创建或写入' : it.writes.some((k) => judgements()[k]) ? '返回结果字段' : '返回属性'}</h3>${fields(it.changed, it.key)}${!action ? '<p>函数返回计算值，写入应由操作类型声明。</p>' : ''}` : ''}
      ${it.outputs.length ? `<h3>声明的输出名称</h3><div class="at-tags">${it.outputs.map((t) => pill(t, 'amber')).join('')}</div>` : ''}
      ${action && !it.changed.length ? '<p>此操作类型未声明创建或修改对象。</p>' : ''}
    </section>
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
      ${rows.length ? factList(rows) : '<div class="lp-missing">本次没有这条链接的记录。</div>'}`;
  }
  const fields = Object.entries(v.fields || {});
  const endpoints = (a, b) =>
    `<div class="at-tags">${listButtons([a])}${ic('arrow', 15)}${listButtons([b])}</div>`;
  return `<div class="at-ins-head">${kind('links')}<h2>${esc(linkName(v))}</h2><small>${esc([v.module, v.name].filter(Boolean).join(' · '))}</small></div>
    ${U.graphHost?.tools('links', getA().link) || ''}
    <section><h3>定义方向</h3>${endpoints(v.from, v.to)}
      ${v.as_role ? `<p>链接角色　${esc(v.as_role)}</p>` : ''}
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
  const attached = ['functions', 'actions']
    .map((type) => {
      const keys = (o[type] || []).filter((k) => !task || task[type].includes(k));
      return keys.length
        ? `<details ${task ? 'open' : ''}><summary>${icon(type)}${concepts[type][0]} · ${keys.length}</summary>${keys.map((k) => implButton(type, k, task)).join('')}</details>`
        : '';
    })
    .join('');
  return `<div class="at-ins-head">
     <div class="inline">${kind('objects')}${dec ? pill('关联决策', 'blue') : ''}</div>
     <h2>${esc(label(id))}</h2><small>${esc(id)}</small>
     ${o.description ? `<p>${esc(o.description)}</p>` : ''}
     ${o.identity ? `<p>识别范围　${esc(o.identity)}</p>` : ''}
     ${o.parents?.length ? `<div class="at-tags">继承自 ${listButtons(o.parents)}</div>` : ''}
     <div class="at-tools">
     ${canTrace(id) ? btn('openFlow', '查看决策流', 'flow', 'slim primary', id) : ''}
     ${U.s.controls?.[id] ? btn('trial', '试算', 'swap', 'slim', id) : ''}
     ${dec && !U.graphHost ? btn('askObject', '发起访谈', 'interview', 'slim', id) : ''}</div>
    </div>
    ${U.graphHost?.tools('objects', id) || ''}
    ${placement(id)}
    ${linkedResults(id)}
    ${features(id)}
    ${taskRefs('objects', id)}
    ${links.length ? `<details open><summary>${icon('links')}链接类型 · ${links.length}</summary>${links.map(([k, l]) => linkItem(id, k, l)).join('')}</details>` : ''}
    ${attached}
    ${task ? reverseDeps(id, task) : ''}
    ${projectLink()}
    ${origin(id)}`;
}

function reverseDeps(id, task) {
  const list = [...projection().resources.values()].filter(
    (v) => task[v.tab].includes(v.key) && v.objects.includes(id) && !(obj(id)[v.tab] || []).includes(v.key)
  );
  const direct = list.length
    ? `<section><h3>哪些能力用到它</h3>${list.map((it) => implButton(it.tab, it.key, task)).join('')}</section>`
    : '';
  return direct;
}
function capabilityRun(it) {
  if (!running()) return '';
  const task = openTask(getA());
  const { state, rows } = evidence(it.tab, it.key, task);
  const effect = it.def.sourceRef
    ? '本次没有引用这版函数说明的记录。'
    : it.tab === 'functions'
      ? '没有引用此函数的结果记录。'
      : '当前没有操作执行记录。';
  const memo =
    state === 'absent'
      ? effect
      : state === 'linked'
        ? '稿件引用了函数说明，未记录本次是否调用。'
        : state === 'chosen'
          ? '记录明确选择了此操作，尚无执行回执。'
          : '';
  return `<section class="lp-run-evidence"><h3>项目记录 · r${U.s.rev} ${rec(it.tab, it.key, task)}</h3>
 ${memo ? `<p>${memo}</p>` : ''}
 ${rows
   .map(([k, f]) => {
     const parents = (f.parents || []).filter((p) => U.s.facts[p]).map((p) => [p, U.s.facts[p]]);
     return `${parents.length ? '<h4>实际依赖</h4>' + factList(parents) : ''}
     <h4>${it.tab === 'functions' && !it.def.sourceRef ? '关联结果' : '引用记录'}</h4>${factList([[k, f]])}
     ${f.formula ? `<div class="lp-formula">${esc(f.formula)}</div>` : ''}
     ${f.logic ? `<p>${esc(f.logic)}</p>` : ''}`;
   })
   .join('')}</section>`;
}
function capabilityDetail(it) {
  if (running())
    return `<div class="at-ins-head">${kind(it.tab)}<h2>${esc(it.name)}</h2></div>
      ${capabilityRun(it)}${taskRefs(it.tab, it.key)}
      ${U.graphHost?.tools(it.tab, it.key) || ''}
      <div class="at-tools">${btn('gMode', '查看本体定义', 'graph', 'slim', 'atlas')}</div>`;
  const id = it.owners.includes(getA().select) ? getA().select : it.owners[0];
  const trial = it.owners.find((k) => U.s.controls?.[k]);
  const full = (it.tab === 'functions' ? 'fn:' : 'action:') + it.key;
  const body = operationDetail(it);
  return `${body}<div class="at-tools lp-impl-tools">${btn('graphDefinition', '完整定义', 'stack', 'slim', full)}
 ${trial ? btn('trial', '条件试算', 'swap', 'slim', trial) : ''}
 ${projectLink()}</div>
 ${taskRefs(it.tab, it.key)}${origin(id || '')}`;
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
      'Object Type',
      '描述一类实体或事件。属性（Property）定义它的特征，项目中的具体对象具有属性值。',
    ],
    ['links', 'Link Type', '声明两类对象如何关联。具体对象之间的连接称为链接（Link）。'],
    ['functions', 'Function', '定义判断、校验或计算逻辑。模型可参考自然语言定义，自动执行需要绑定实现。'],
    ['actions', 'Action Type', '定义可以提交的变更、提交条件和影响范围。一次具体执行称为操作（Action）。'],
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
    <footer><b>决策事项</b>　由 Agent 组织输入、函数和操作类型。决策依赖单独展示，不计入链接类型。</footer>
  </div>`
  );
}
function legend(a, item) {
  const task = openTask(a);
  const basic = `<span>${icon('objects', 15)}${running() ? '项目取值' : '对象类型'}</span><span>${ic('arrow', 17)}${running() ? '实际依赖' : '链接类型'}</span>`;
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
   ${current(a) || a.cluster || a.goal || a.folded.length ? btn('atReset', project ? '清除选择' : '返回全景', 'back', 'slim ob-back') : ico('atReset', 'refresh', '还原视角')}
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
    part.hidden = !!q && !part.querySelector('[data-filter]:not([hidden])');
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
  a.nearPage = a.edgePage = 0;
  a.goal = a.hide = false;
  if (target) a.folded = [];
  Object.assign(a, {
    select: subject(id) ? id : '',
    tab: id || target ? tab : 'goal',
    link: tab === 'links' ? key : '',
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
  atFoldAll: () => {
    const a = getA();
    a.folded = a.folded.length ? [] : visibleBands().map((b) => b.index);
    fit();
    U.render();
  },
  atFold: (key) => {
    const a = getA(),
      n = Number(key);
    if ($('.lp-grouped')) {
      const band = visibleBands()[n];
      if (!band) return;
      const keys = new Set(band.ids);
      const internal = Object.entries(data().links)
        .filter(([, l]) => keys.has(l.from) && keys.has(l.to))
        .map(([k]) => k);
      modal(
        band.title + ' · ' + band.ids.length + ' 类对象',
        `<div class="at-tags">${listButtons(band.ids)}</div>${internal.length ? '<h3>层内链接</h3>' + relationButtons(internal) : ''}`
      );
      return;
    }
    a.folded = a.folded.includes(n) ? a.folded.filter((i) => i !== n) : [...a.folded, n];
    fit();
    U.render();
  },
  atRelations: (keys) => modal('汇总链接', relationButtons(JSON.parse(keys))),
  atGroups: () => {
    const a = getA();
    a.cluster = '';
    a.query = '';
    fit();
    select('');
  },
  atCluster: (key) => {
    getA().cluster = key;
    fit();
    select('');
  },
  atEdges: (step) => {
    const a = getA();
    a.edgePage = Math.max(0, (a.edgePage || 0) + Number(step));
    U.render();
  },
  atPage: (step) => {
    const a = getA();
    const key = !current(a) && !a.cluster && $('.lp-grouped') ? 'groupPage' : 'nearPage';
    a[key] = Math.max(0, (a[key] || 0) + Number(step));
    a.edgePage = 0;
    fit();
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
  atTask: (key) => {
    const task = projection().tasks.get(key);
    if (!task || unlock('decisions', key)) return;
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
    const id = [getA().select, ...item.owners].find((k) => item.owners.includes(k)) || item.objects[0] || '';
    select(id, type, key, contextFor(type, key), getA().focus);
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
    a.nearPage = a.edgePage = 0;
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
