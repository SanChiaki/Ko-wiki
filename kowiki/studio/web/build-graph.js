// Bind the workbench graph to a team revision. No project write handler is exposed here.
import {
  B,
  $,
  $$,
  e,
  btn,
  ic,
  pill,
  cut,
  small,
  link,
  opts,
  primary,
  modal,
  close,
  toast,
  space,
  mine,
  canEdit,
  hints,
  who,
  line,
  notice,
  empty,
  fetchData,
  handlers,
  run,
  update,
  current,
} from './build-base.js';
import { U, display } from './ui.js';
import { graph, afterGraph, graphKey } from './graph.js';
import { syncInstance } from './atlas.js';
import { canTrace, isDecision, label, questionTarget, questions, subject } from './definitions.js';
import { enterGraphView } from './projection.js';
import { focusElement } from './decision-directory.js';
import { caseFacts } from './instances.js';
import { evidenceLink } from './sources.js';
import { querySample } from './execution.js';
import { source } from './build-study.js';
import { logsFor, resumeFor } from './harness-interview.js';

const historical = () => U.s.kind === 'history';
const idFor = (kind, key) => {
  const ids = U.s.itemIds;
  if (kind === 'objects' && ids.decisions?.[key]) return ids.decisions[key];
  if (kind === 'links' && ids.dependencies?.[key]) return ids.dependencies[key];
  return ids[kind]?.[key];
};
const card = (kind, key) => space().items[idFor(kind, key)];
const pending = () => Object.values(space().changes).filter((c) => c.status === 'pending');
const openDrafts = () => Object.values(space().sessions || {}).filter((r) => r.status === 'open');
const nameList = (obj) => Object.keys(obj || {});
const checked = (item) => space().itemChecks?.[item] || {};
const options = () => Object.values(space().items).filter((r) => r.kind === 'option');
const live = () => !!(U.graphHost && $('#builder-graph') && U.s);
const activeTrial = () => space().gates.trial || '';
const caseOptions = () => [
  ...[...space().attempts].reverse().flatMap((t) => {
    const label = (t.id === activeTrial() ? '本版试做' : '旧版试做') + ' · ' + t.scope + ' · r' + t.rev;
    if (!t.variant) return [[t.id, label]];
    const variants = [...t.presentations].sort(
      (a, b) => Number(b.id === t.variant) - Number(a.id === t.variant)
    );
    return variants.map((v) => [v.id === t.variant ? t.id : t.id + '|' + v.id, label + ' · ' + v.name]);
  }),
  ...space()
    .groups.filter((g) => g.history)
    .map((g) => [g.key, '历史项目 · ' + g.case]),
];

export function resetGraph() {
  Object.assign(U, {
    s: null,
    view: 'work',
    graphHost: null,
    atlas: null,
    gMode: 'atlas',
    gEvidenceMap: false,
    gDirectory: null,
    gFlowRange: null,
    gFlowScope: 'definition',
    gLayer: '',
    gFocus: false,
    gSelected: '',
    gTransform: null,
    gMap: null,
    questionId: '',
    render() {},
  });
  B.graphRef = B.mapTarget = B.mapIssue = B.mapElement = '';
  B.graphRev = 0;
}
export function suspendGraph() {
  U.view = 'work';
  U.graphHost = null;
  U.render = () => {};
}

export function toGraph(key = '', mode = 'atlas', ref = '', issue = '') {
  B.tab = 'map';
  B.mapTarget = key;
  B.mapIssue = issue;
  B.graphRef = ref;
  enterGraphView(mode);
  U.gFlowRange = null;
  U.questionId = '';
  U.gFocus = false;
  U.gDirectory = null;
  U.atlas = null;
  U.gSelected = '';
  return B.go(2);
}

function marker(type, key) {
  if (U.s.archived) return '';
  const id = idFor(type, key);
  if (!id) return '';
  if (pending().some((c) => c.item === id))
    return `<i class="map-status waiting" title="修改待复核">${ic('history', 13)}</i>`;
  const done = nameList(checked(id));
  return done.length
    ? `<i class="map-status" title="${e(done.join('、'))} 已核对">${ic('check', 14)}</i>`
    : '';
}

function tools(type, key) {
  if (U.s.archived || type === 'functions') return '';
  const s = space(),
    row = card(type, key);
  if (!row && type !== 'goal') return '';
  const any = type === 'goal';
  const decision = row?.kind === 'decision';
  const action = row?.kind === 'action';
  const preview = s.gates.steps[2].view === 'preview';
  if (preview && !s.runtime) {
    if (any) return '<p class="act-missing">学习尚未结束。可查看动作并回答访谈，学习完成后再修改本体。</p>';
    if (!decision) return '';
    const waiting = s.growth.waiting?.some(([id]) => key === 'business.' + id);
    const answered = s.growth.answers?.some((a) => 'business.' + a.decision === key);
    return waiting || answered ? `<section class="map-editor">${btn('doraGrowth',
      waiting && canEdit() ? '回答访谈' : '查看问答', 'chat', 'slim primary', key.slice(9))}</section>` : '';
  }
  if (preview && !(decision || action || any)) return '';
  const checks = any ? [] : nameList(checked(row.id));
  const mineDone = checks.includes(mine());
  const review = pending().filter(
    (c) => any || c.item === row.id || (!c.before && (c.after.target === key || c.after.start === key))
  );
  const direct = review.find((c) => c.item === row?.id);
  const drafts = openDrafts().filter((t) => any || (decision && t.target === key));
  const citations = row ? cited(row) : [];
  const origin = decisionKey(row);
  const interview =
    origin?.startsWith('business.') && s.growth?.answers?.some((a) => 'business.' + a.decision === origin);
  const issue = s.issues[B.mapIssue];
  const readOnly = !canEdit();
  const marks = nameList(s.itemChecks).length;
  let buttons = '', main = '';
  if (any) {
    buttons += `<div class="map-count"><b>${marks}</b> 项已核对</div>
    <small>${s.mode === 'grow' ? '这是归纳出的候选。选中判断可查原文和访谈，修改后请复核再合入。' : s.gates.steps[2].done ? '本版已确认。' : '选中对象、关系或动作，核对依据或提交修改。单项标记用于分工，整版确认在上方完成。'}</small>`;
    if (!readOnly && !preview) buttons += small('map-add', '新增定义', '', 'add');
    if (!preview) buttons += small('gModules', '组件与版本', '', 'stack');
  } else {
    if (s.runtime && (decision || action)) {
      const { own, notes } = logsFor(row);
      const resume = resumeFor(own, row.id);
      if (!readOnly) {
        if (s.canConverse) main += resume
          ? btn('hDoraRead', '继续访谈', 'chat', 'slim primary', resume.id)
          : btn('hDoraStart', '发起访谈', 'interview', 'slim primary', row.id);
        else main += '<small class="act-missing">接通 dsh Flash 后可发起访谈</small>';
        if (!direct) main += btn('k-edit', '修改说明', 'edit', 'slim', row.id);
      }
      if (own.length || notes.length) main += btn('hDoraLogs', '访谈记录', 'history', 'slim plain', row.id);
    }
    if (!readOnly) {
      if (decision && !s.runtime) {
        if (s.growth?.waiting?.some(([id]) => key === 'business.' + id))
          main += btn('doraGrowth', '回答访谈', 'chat', 'slim primary', key.slice(9));
        else main += btn('dora', '访谈', 'interview', 'slim', key);
        main += btn('add-action', '补充动作', 'add', 'slim', key);
      }
      if (decision && s.runtime && !preview) buttons += btn('add-action', '补充动作', 'add', 'slim', key);
      if (action && !direct && !s.runtime) main += btn('k-edit', '修改说明', 'edit', 'slim primary', row.id);
      else if (!action && !(decision && s.runtime) && !direct)
        buttons += btn('k-edit', decision ? '修改决策说明' : '提出修改', 'edit', decision ? 'slim' : 'slim primary', row.id);
      if (!preview && (!direct || mineDone))
        buttons += btn(
          'map-check',
          mineDone ? '已核对' : '标记已核对',
          'check',
          'slim' + (mineDone ? ' checked' : ''),
          row.id,
          `aria-pressed="${mineDone}" title="${mineDone ? '撤销自己的标记' : '记录本项核对，不替代修改复核或整版确认'}"`
        );
    }
    if (!readOnly && !preview) buttons += who(row.id, '分工');
    if (interview && !s.growth.answers.some(a => 'business.' + a.decision === origin && a.field === 'dialogue'))
      buttons += small('doraGrowth', '查看问答', origin.slice(9), 'chat');
    if (citations.length) buttons += small('map-proof', '证据 ' + citations.length, row.id, 'book');
    if (checks.length) buttons += `<small class="checked-by">${e(checks.join('、'))} 已核对</small>`;
    if (!readOnly && s.impacts?.[row.id] && !s.impacts[row.id].why)
      buttons += small('k-impact', '复核变更影响', row.id, 'alert');
  }
  if (any && options().length) buttons += small('map-options', '组件选项', '', 'swap');
  if (!readOnly && issue && issue.status !== 'closed')
    buttons += `<small class="map-issue">关联问题 · ${e(issue.label)} ${link('map-unlink', '取消关联')}</small>`;
  if (review.length || drafts.length) {
    const entries = [
      ...drafts.map((r) =>
        link(
          readOnly ? 'reviews' : 'resume-dora',
          (readOnly ? '访谈中' : '继续访谈') + ' · ' + cut(r.responses.title?.text || r.subject, 21),
          r.id,
          'interview'
        )
      ),
      ...review.map((c) =>
        link(
          'k-review',
          (c.by === mine() ? '待复核' : '查看修改') + ' · ' + cut(c.after.title, 22),
          c.id,
          'eye'
        )
      ),
    ];
    main += `<div class="map-awaiting">${entries.slice(0, 4).join('')}${entries.length > 4 ? link(preview && s.runtime ? 'preview-reviews' : 'reviews', '全部 ' + entries.length + ' 项') : ''}</div>`;
  }
  if ((action || decision) && buttons)
    buttons = `<details class="act-review"><summary>核对与协作</summary><div>${buttons}</div></details>`;
  return main || buttons ? `<section class="map-editor">${main}${buttons}</section>` : '';
}

function casePicker() {
  const list = caseOptions();
  if (!list.length) return '';
  return `<select aria-label="选择历史项目或试做" name="graphCase" id="graphCase">${opts(list, U.s.ref)}</select>`;
}
function emptyCase() {
  const past = historical();
  const msg = past
    ? '先把此项目的学习候选关联到对象，图谱会按原始位置显示对应摘录。'
    : caseOptions().length
      ? '请选择有取值的对象，或切换其他项目。'
      : '学习历史输入和交付稿，或完成第一次试做后，可在这里核对原表和结果。';
  return empty(
    past ? '这个项目还没有关联到对象的证据' : '暂无匹配的项目实例',
    msg,
    'file',
    past ? link('k-tab', '查看学习候选', 'hints') : link('gMode', '返回本体全景', 'atlas')
  );
}
function historyDetail() {
  const id = U.gSelected,
    facts = caseFacts(id, '');
  return `<div class="detail-heading">${pill('历史原文')}<h2>${e(id ? label(id) : U.s.scope)}</h2>
   <p>${e(U.s.scope)} · 字段来源只说明列的含义，摘录仅代表历史原文。选取试做记录可核对实际取值。</p></div>
   <div class="g-body history-quotes">${facts.map(([k, v]) => `<button data-act="openFact" data-arg="${e(k)}"><small>${e(v.evidence[0].name)} · ${e(v.label)}</small><b>${e(cut(v.value, 140))}</b></button>`).join('')}
    ${id ? small('map-current', '回到本版定义', id, 'graph') : link('k-tab', '处理学习建议', 'hints')}</div>`;
}

function showOptions() {
  if (U.s.archived) return;
  modal(
    '组件选项',
    notice('这些选项作用于整个交付组件。修改需要复核，并重新验证受影响的结果。') +
      options()
        .map((row) => {
          const c = pending().find((x) => x.item === row.id);
          return line(
            'swap',
            row.title,
            '当前 · ' + row.options.find((o) => o[0] === row.value)?.[1],
            c
              ? small('k-review', '查看修改', c.id, 'eye')
              : canEdit()
                ? small('k-edit', '提出修改', row.id, 'edit')
                : ''
          );
        })
        .join('')
  );
}
import { versionStrip } from './version-summary.js';
function versionInfo() {
  const s = U.s,
    g = s.graph;
  modal(
    '组件与版本',
    notice(s.name + ' · v' + s.version + ' · 修订 r' + s.rev) +
      (space().ontologySource
        ? notice('初始本体引用自 ' + space().ontologySource.name + ' v' + space().ontologySource.version)
        : '') +
      versionStrip(g.selection?.ontology, space().status === 'published' ? '锁定本体' : '拟引用本体') +
      Object.entries(g.modules)
        .map(([k, v]) => line('stack', g.selection?.ontology?.modules[k]?.name || k, k + ' · 版本 ' + v))
        .join('') +
      (s.guidance ? `<p class="prose">${e(s.guidance)}</p>` : '')
  );
}
function showQuestions() {
  if(U.graphHost?.release)return U.graphHost.navigate('agent');
  const s = U.s;
  modal(
    'Agent 定义',
    notice(s.agent.goal) +
      Object.entries(questions())
        .map(([k, q]) => {
          const id = questionTarget(k);
          return line(
            'chat',
            q.question,
            q.acceptance,
            (id ? small('agentQuestion', '图谱', k, 'graph') : '') +
              (id && canTrace(id) ? small('agentDecision', '决策流', k, 'flow') : '') +
              (!s.archived && canEdit() && space().gates.steps[2].view === 'open' && idFor('questions', k)
                ? small('k-edit', '修改', idFor('questions', k), 'edit')
                : '')
          );
        })
        .join('') +
      (s.guidance ? `<h3>适用范围</h3><p class="prose">${e(s.guidance)}</p>` : '')
  );
}
function decisionKey(row) {
  return row?.kind === 'decision' ? row.key : ['action', 'function'].includes(row?.kind) ? row.target : null;
}
function cited(row) {
  const s = space(),
    key = decisionKey(row);
  const entries = hints().filter((h) => h.resolution?.item === row.id);
  const nodes = [[row.id,row.title],[row.key,row.title],...(row.properties || []).map(p=>[row.key+'.'+p.key,p.label])];
  for(const [id,title] of nodes) {
    const evidence = (U.s.ontologySources?.[id] || []).map(p=>({
      doc:s.growth?.references?.[p.ref] || p.ref, where:p.location || p.where, quote:p.quote,
      by:p.by, simulated:p.simulated, offset:p.offset
    }));
    if(evidence.length) entries.push({title:'本体演进 · '+title, resolution:{why:'本版定义采用的学习依据。'}, evidence});
  }
  const refs = key && s.growth?.evidence?.[key];
  if (!refs?.length) return entries;
  for (const ref of refs) {
    const [alias, loc] = ref.source.split('/');
    const id = s.growth.references?.[alias];
    const [kind, n] = (loc || '').split(':');
    const unit = { slide: '页', page: '页', line: '行', paragraph: '段' }[kind];
    if (!id || !s.docs[id] || !unit || !/^\d+$/.test(n)) continue;
    const where = '第 ' + n + ' ' + unit;
    entries.push({
      title: '历史依据 · ' + where,
      resolution: { why: '该片段支持判断的提出，适用范围及因果关系仍需复核。' },
      evidence: [{ doc: id, where, quote: ref.quote }],
    });
  }
  return entries;
}

function showCitations(id) {
  const row = space().items[id];
  const sources = cited(row);
  modal(
    row.title + ' · 采用的证据',
    sources
      .map(
        (h) => `<article class="card pad"><h3>${e(h.title)}</h3>
    <p class="prose">${e(h.resolution.why)}</p>${h.evidence
      .map(
        (
          ev
        ) => `<div class="quote"><small>${e((space().docs[ev.doc]?.name || (ev.simulated?'模拟访谈':'访谈')+' · '+ev.by) + ' · ' + ev.where)}</small><p>${e(ev.quote)}</p>
    ${space().docs[ev.doc] ? link('map-source', '看原文', JSON.stringify([ev.doc, ev.where, ev.where, ev.offset || 0]), 'file') : ''}</div>`
      )
      .join('')}</article>`
      )
      .join('')
  );
}

function showFact(key) {
  const f = U.s.facts[key];
  if (!f) return;
  const traces = Object.values(U.s.trace).filter((v) => v.path.includes(key));
  modal(
    f.label,
    `<div class="fact-detail"><h2>${e(display(f.value))}${e(f.unit)}</h2>
    ${f.logic ? `<p>${e(f.logic)}</p>` : ''}
    ${f.sample ? `<div class="xr">${querySample(f.sample, true)}</div>` : ''}
    ${(f.parents || [])
      .map((k) => {
        const p = U.s.facts[k];
        return p
          ? line('cube', p.label, display(p.value) + (p.unit || ''), link('openFact', '上游依据', k))
          : '';
      })
      .join('')}
    ${(f.evidence || []).map(evidenceLink).join('')}
    ${f.hint ? small('k-hint', '查看学习候选', f.hint, 'book') : ''}
    ${traces.length ? `<h3>引用页面</h3>${traces.map((t) => line('ppt', '第 ' + t.page + ' 页 · ' + t.label, cut(display(t.value), 120), link('openTrace', '看试做稿', t.id))).join('')}` : ''}</div>`
  );
}
function traceObject(id) {
  const rows = Object.values(U.s.trace).filter((t) => t.path.some((k) => U.s.facts[k]?.object === id));
  modal(
    label(id) + ' · 试做引用',
    rows
      .map((t) =>
        line(
          'ppt',
          '第 ' + t.page + ' 页 · ' + t.label,
          cut(display(t.value), 120),
          link('openTrace', '定位要素', t.id)
        )
      )
      .join('')
  );
}
async function openTrace(token) {
  const t = U.s.trace[token];
  if (!t || U.s.kind !== 'trial') return;
  if(U.graphHost?.release)return U.graphHost.navigate('work',t.page);
  B.selected = U.s.ref.split('|')[0];
  B.trialEdition = U.s.variant || '';
  B.page = t.page - 1;
  B.token = token;
  await B.go(3);
  $('#art')?.scrollIntoView({ block: 'start' });
}
function locate(arg) {
  const [ref, where] = JSON.parse(arg);
  const d = U.s.docs[ref];
  if (d && space().docs[d.id]) return source(d.id, 0, '', where || '');
  toast('原文件已撤下，仅保留当时的取值依据。');
}

function setRef(mode) {
  // The atlas always loads the current draft. Only a trial can back a
  // judgement. Historical excerpts are deliberately confined to the project.
  if (mode === 'atlas') return '';
  const options = caseOptions();
  const current = activeTrial();
  const selected = options.find(([k]) => k === B.graphRef)?.[0];
  if (mode === 'flow') return selected && !selected.startsWith('case-') ? selected : current;
  B.graphRef = selected || current || options[0]?.[0] || '';
  return B.graphRef;
}

function draw() {
  if (!live()) return;
  const root = $('#builder-graph');
  const old = new Map($$('[data-scroll]', root).map((n) => [n.dataset.scroll, n.scrollTop]));
  root.innerHTML = graph();
  for (const el of $$('[data-scroll]', root))
    if (old.has(el.dataset.scroll)) el.scrollTop = old.get(el.dataset.scroll);
  afterGraph();
  const bar = $('#graphCase');
  if (bar)
    bar.addEventListener('change', () =>
      run(async () => {
        B.graphRef = bar.value;
        if (historical() || bar.value.startsWith('case-')) U.gSelected = U.questionId = '';
        U.atlas = null;
        U.gDirectory = null;
        U.gTransform = null;
        await snapshot();
      })
    );
}

async function switchMode(mode, object, question, scope) {
  if (!['atlas', 'flow', 'project'].includes(mode)) return;
  close();
  if (mode === 'flow' && U.gMode === 'atlas') B.graphRef = activeTrial();
  if (mode === 'project' && U.s.kind === 'trial') B.graphRef = U.s.ref;
  enterGraphView(mode, scope);
  U.gSelected = object;
  U.questionId = question;
  U.gFocus = mode === 'flow' && Boolean(question || isDecision(object));
  if (mode === 'atlas' && (!U.atlas || U.atlas.select !== object)) B.mapTarget = object;
  await snapshot();
}

function focus(key) {
  if (!key) return draw();
  const item = space().items[key];
  if (U.gMode === 'atlas' && item && !U.s.archived) {
    if (['relation', 'dependency'].includes(item.kind)) {
      const k = Object.entries(U.s.itemIds.links).find(([, id]) => id === item.id)?.[0];
      if (k) return U.handlers.atLink(k);
      const anchor = [item.start, item.target].find((id) => U.s.agent.decisions[id]);
      if (anchor) return U.handlers.atExplore(anchor);
    }
    if (['function', 'action'].includes(item.kind)) {
      const tab = item.kind + 's';
      const entry = Object.entries(U.s.itemIds[tab]).find(([, id]) => id === item.id);
      if (entry) {
        // An interview deep link has no previous selection. Restore the
        // declared parent first so the action opens with its input/output paths.
        if (item.kind === 'action' && U.s.agent?.decisions?.[item.target]) syncInstance(item.target);
        return U.handlers.atImpl(tab + ':' + entry[0]);
      }
    }
    if (item.kind === 'question' && questionTarget(item.key)) return U.handlers.agentQuestion(item.key);
  }
  const id = item?.key || key;
  if (!U.s.graph.objects[id] && !U.s.agent?.decisions?.[id]) return draw();
  U.gSelected = id;
  if (U.gMode !== 'atlas') return draw();
  return U.handlers.atExplore(id);
}
async function snapshot() {
  const root = $('#builder-graph'),
    s = space();
  if (!root || !U.graphHost) return;
  const ref = setRef(U.gMode);
  if (B.graphRev !== s.rev || U.s?.ref !== ref || U.s?.id !== s.id) {
    let model;
    try {
      model = await fetchData('graph', { rev: s.rev, ref });
    } catch (err) {
      // A colleague can save between the detail and graph requests. Read them
      // again as a pair. Never silently resubmit a write or discard an open form.
      if (
        err.status !== 409 ||
        B.retryingGraph ||
        $('#modal').open ||
        s !== space() ||
        root !== $('#builder-graph')
      )
        throw err;
      B.retryingGraph = true;
      try {
        await current();
        if (root === $('#builder-graph') && space()?.id === s.id) await B.go(2, true);
        return;
      } finally {
        B.retryingGraph = false;
      }
    }
    if (s !== space() || root !== $('#builder-graph')) return;
    // An edge number is only meaningful within the exact ordinal table that produced it.
    if (U.atlas?.link) {
      const id = U.s?.itemIds.links[U.atlas.link];
      const k = Object.keys(model.itemIds.links).find((x) => model.itemIds.links[x] === id);
      if (k) U.atlas.link = k;
      else U.atlas = null;
    }
    U.s = model;
    B.graphRev = s.rev;
  }
  U.graphHost.noRun = U.s.kind !== 'trial';
  U.graphHost.historical = historical();
  if (U.graphHost.noRun) U.gFlowScope = 'definition';
  // A declared decision with no record must stay selected (and show "无记录").
  if (U.gSelected && !subject(U.gSelected)) {
    U.gSelected = U.questionId = '';
    U.atlas = null;
  }
  if (U.questionId && !questionTarget(U.questionId)) U.questionId = '';
  if (U.gMode === 'flow' && !canTrace(U.gSelected)) U.gSelected = '';
  const target = B.mapTarget;
  const element = B.mapElement;
  B.mapElement = '';
  B.mapTarget = '';
  if (target && element) {
    const id = space().items[target]?.key || target;
    if (U.s.reading?.reviews?.[id]?.elements.some(v => v.name === element)) focusElement(id, element);
  }
  if (target) U.atlas = null;
  focus(target);
}

export async function mountGraph(toolbar) {
  if (!$('#builder-graph')) return;
  U.graphHost = {
    user: mine(),
    citation(ref, where, location, offset = 0) {
      const doc = space().docs[ref] || space().docs[U.s.documents?.[ref]];
      return doc ? link('map-source', doc.name + ' · ' + where, JSON.stringify([doc.id, where, location, offset]), 'file') : '';
    },
    logicTools(id) {
      if (!canEdit() || U.s.archived || !space().runtime) return '';
      const items = Object.values(space().items).filter(r => r.functionKind === 'logic' && r.target === id);
      return items.map(r => {
        const change = pending().find(c => c.item === r.id);
        return change ? btn('k-review', '待复核', 'eye', 'slim', change.id)
          : btn('k-edit', items.length > 1 ? '修改 ' + r.title : '修改逻辑', 'edit', 'slim', r.id);
      }).join('');
    },
    benchmark(id, element = '') {
      if (U.s.archived || !space().runtime) return '';
      const r = space().decisionReports?.findLast(v => v.current && v.decision === id && (!element || v.element === element));
      if (r) return btn('benchmarkReport', '查看评测', 'score', 'slim', r.id);
      return canEdit() ? btn('benchmarkAsk', element ? '评测本要素' : '评测决策', 'score', 'slim',
        JSON.stringify([id, element])) : '';
    },
    toolbar,
    tools,
    marker,
    hasCases: () => caseOptions().length > 0,
    population: params=>fetchData('trialInstances',{key:U.s.trialId, rev:space().rev, variant:U.s.variant||'', ...params}),
    casePicker,
    historyDetail,
    emptyCase,
    mode: switchMode,
    navigate(name) {
      if (name === 'agent') return showQuestions();
      if (name !== 'graph') return;
      if (U.s.ref !== setRef(U.gMode)) return refreshGraph();
      draw();
    },
  };
  U.view = 'graph';
  U.render = draw;
  return refreshGraph();
}

async function refreshGraph() {
  try {
    await snapshot();
  } catch (err) {
    const root = $('#builder-graph');
    if (root)
      root.innerHTML = `<div class="card pad map-error">${notice(err.message, 'amber', 'alert')}
      <div class="actions">${primary('reload', '读取新版', '', 'refresh')}${btn('k-tab', '检查业务定义', 'stack', '', 'definition')}</div></div>`;
  }
}

// Route only common graph gestures. The builder supplies its own review, source and document actions.
const shared = [
  'dnChoose',
  'dnToggle',
  'dnRelated',
  'gFlowRange',
  'atPick',
  'atLabels',
  'atLayers',
  'atRestoreLayers',
  'atShelf',
  'gEvidenceMap',
  'gEvidenceDecision',
  'atTask',
  'atExplore',
  'atImpl',
  'reviewDecision',
  'atLink',
  'atGoal',
  'atTerms',
  'atProject',
  'atZoom',
  'atFit',
  'atDetails',
  'atBrowse',
  'atWide',
  'atFocus',
  'atReset',
  'locateQuestion',
  'exitQuestion',
  'agentQuestion',
  'agentDecision',
  'gScope',
  'gMode',
  'gPick',
  'openObject',
  'openFlow',
  'openJudgment',
  'gEdge',
  'graphDefinition',
  'gZoom',
  'gReset',
  'gEvidence',
  'gPage',
  'runCapability',
];
handlers(Object.fromEntries(shared.map((k) => [k, (arg, el) => live() && U.handlers[k](arg, el)])));
handlers({
  'map-show': (arg) => {
    const [id, element] = arg.startsWith('[') ? JSON.parse(arg) : [arg];
    B.mapElement = element;
    return toGraph(id);
  },
  'map-flow': (id) => toGraph(id, 'flow'),
  'map-trial': (ref) => toGraph('', 'project', ref),
  'map-current': (id) => toGraph(id),
  'map-unlink': () => {
    B.mapIssue = '';
    draw();
  },
  'map-proof': showCitations,
  'map-options': showOptions,
  'map-source': (arg) => {
    const [id, q, location, offset = 0] = JSON.parse(arg);
    return source(id, offset, q, location);
  },
  'map-check': (key) => update('checkItem', { key, checked: !Object.hasOwn(checked(key), mine()) }),
  'map-version': versionInfo,
  gModules: versionInfo,
  nav: showQuestions,
  returnAgent: showQuestions,
  openFact: showFact,
  traceObject,
  openTrace,
  openSlide: openTrace,
  locate,
  showRows: (i) => {
    const ev = Object.values(U.s.facts).flatMap((f) => f.evidence || [])[Number(i)];
    if (ev) return locate(JSON.stringify([ev.ref, ev.query?.sheet || '']));
  },
});
document.addEventListener('input', (ev) => {
  if (live() && ['at-search', 'at-finder', 'graph-query'].includes(ev.target.id))
    U.inputs[ev.target.id]?.(ev.target.value, ev.target);
});
document.addEventListener('change', (ev) => {
  if (live() && ['gModule', 'gCase', 'run-task'].includes(ev.target.id))
    U.changes[ev.target.id]?.(ev.target.value, ev.target);
});
document.addEventListener('keydown', graphKey);

// Reuse the graph gestures without installing authoring permissions in a release conversation.
export function mountReleaseGraph(view, data, go) {
  resetGraph();
  U.s = view;
  U.view = 'graph';
  U.render = draw;
  const topics = new Map(data.topics.flatMap(d=>[d,...d.actions]).map(d=>[d.id,d]));
  U.graphHost = {
    release: true, noRun: view.kind !== 'trial', historical: false,
    user: mine(), hasCases: ()=>view.kind==='trial',
    marker: ()=>'', casePicker: ()=>'', logicTools: ()=>'', benchmark: ()=>'', citation: ()=>'',
    toolbar: modes=>`<div class="ws-map-bar">${modes}<small>v${e(data.version)} · 已锁定</small></div>`,
    emptyCase: ()=>'<div class="xr-empty">本次对话还没有工作稿。生成后可以查看对象取值和判断依据。</div>',
    tools(kind,key) {
      const id = (kind==='actions'?'action-':'decision-') + key;
      return topics.has(id)?btn('hDoraStart','发起访谈','interview','slim',id):'';
    },
    mode(mode,id,question,scope) {
      close();
      enterGraphView(mode,scope);
      U.gSelected=id;
      U.questionId=question;
      U.gFocus=mode==='flow' && Boolean(question||isDecision(id));
      draw();
    },
    navigate: (dest, page) => dest==='graph'?draw():go(dest==='agent'?'version':'work',page),
  };
  draw();
}
