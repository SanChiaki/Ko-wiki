// A read-only join across the Agent contract, the selected catalog and one project revision.
// A decision card has a question id. Its anchor may be an ordinary object or a decision record.
import { U, display } from './ui.js';
import { instanceChoice } from './instance-values.js';
import {
  arc,
  dependenciesOf,
  judgements,
  relationsWithin,
  distinct,
  decisionItems,
  graphData,
  implementation,
  isFlow,
  label,
  linksOf,
  neighborhood,
  object,
  questions,
  questionTarget,
  title,
  isDecision,
} from './definitions.js';

export const capabilities = Object.keys(decisionItems);
// Only the flow has two readings. The atlas always describes definitions and
// the project always reads the selected revision, including an empty record.
export const running = () =>
  U.gMode === 'project' || (U.gMode === 'flow' && U.gFlowScope === 'run' && !U.graphHost?.noRun);

export function enterGraphView(mode, scope = 'definition') {
  if (U.gMode !== mode) U.gFlowRange = null;
  // A return from the flow follows its current decision, never the previously
  // opened function or relation on the layered map.
  if (U.gMode === 'flow' && mode === 'project') U.atlas = null;
  U.gMode = mode;
  U.gFlowScope = mode === 'flow' && scope === 'run' ? 'run' : 'definition';
  U.gEvidenceMap = false;
  U.gLayer = '';
  U.gTransform = null;
  if (U.atlas) U.atlas.big = false;
}
export const factText = (f) =>
  display(f.value) + (f.value == null ? '' : f.unit === 'm' ? '米' : f.unit || '');

// Cross-references are display context, never input to stateOf, caseFacts or link evidence.
export function objectContext(key) {
  const info = U.s.objectEvidence?.[key] || {};
  const member = U.gMode==='project' ? instanceChoice().detail : null;
  const related = rowsFor(info.related || [], U.s.facts).filter(([,f])=>{
    const targets=f.judgment.targets;
    return !member || !targets?.length || targets.includes(member.id) || member.groups.some(g=>targets.includes(g));
  });
  return {
    member, related,
    reads: rowsFor(info.reads || [], U.s.facts),
    indexed: info.indexed,
  };
}

export function resultFields(row) {
  const j = row.judgment;
  const declared = judgements()[j?.decision]?.results || {};
  return Object.entries(j?.results || {}).map(([key,value]) => {
    const field = declared[key];
    return {label:field?.label || key, value:typeof value === 'boolean' ? (value ? '是' : '否') :
      factText({value, unit:field?.unit})};
  });
}
export const statusLabel = {
  proposed: '待评审',
  unrelated: '未关联',
  conflict: '约束冲突',
  missing: '待核',
  manual: '人工修订',
  result: '有结果',
  used: '有记录',
  seen: '有引用',
  chosen: '已选择',
  absent: '无记录',
  linked: '适用',
};
export function stateOf(rows) {
  if (!rows.length) return 'absent';
  const states = U.s.factStates;
  if (!states) return 'absent';
  const present = new Set(rows.map(([id]) => states.values[id]));
  return states.priority.find((state) => present.has(state)) || 'absent';
}
const grouped = (map, k, v) => {
  if (!map.has(k)) map.set(k, []);
  map.get(k).push(v);
};
const rowsFor = (ids, rows) => ids.map((k) => [k, rows[k]]).filter(([, v]) => v);

// Index evidence, rather than treating two populated endpoints as proof of data flow.
// Include a dependency only when a value names the other value as a parent.
function indexEvidence(rows) {
  const indexes = {
    functions: new Map(),
    citedFunctions: new Map(),
    actions: new Map(),
    citations: new Map(),
    objects: new Map(),
    documents: new Map(),
    arcs: new Map(),
  };
  const values = new Map(rows);
  for (const row of rows) {
    const [, v] = row;
    if (v.fromMethod) grouped(indexes.documents, v.fromMethod, row);
    if (v.kind === 'note' || v.kind === 'method') continue;
    if (v.object) grouped(indexes.objects, v.object, row);
    if (v.function) grouped(indexes.functions, v.function, row);
    for (const id of v.judgment?.functions || []) grouped(indexes.citedFunctions, id, row);
    if (v.selectedAction) grouped(indexes.actions, v.selectedAction, row);
    const citations = new Set();
    const refs = [v.methodRefs, v.judgment?.methodRefs].flatMap((v) => v || []);
    for (const ref of refs) {
      if (typeof ref === 'string') citations.add(ref);
      else if (ref?.key && ref.version) citations.add(ref.key + '@' + ref.version);
    }
    for (const key of citations) grouped(indexes.citations, key, row);
    for (const k of v.parents || []) {
      const from = values.get(k)?.object;
      if (from && v.object && from !== v.object) grouped(indexes.arcs, from + '→' + v.object, row);
    }
  }
  return indexes;
}

// The result and all derived quantities that name that result as a parent.
// Stop at a different decision. Do not infer use from a label or a coincident number.
function runFor(objId, qid, data) {
  const facts = U.s.facts;
  let outputs = (data.byObject.get(objId) || []).filter(
    ([, v]) => !['note', 'method', 'input'].includes(v.kind)
  );
  if (qid && (data.shared.has(objId) || outputs.some(([, f]) => f.question)))
    outputs = outputs.filter(([, f]) => f.question === qid);
  const ids = new Set(outputs.map(([k]) => k));
  const derived = [];
  for (const k of ids) {
    for (const child of data.children.get(k) || []) {
      const f = facts[child];
      if (
        ids.has(child) ||
        f.kind !== 'calc' ||
        isDecision(f.object) ||
        (f.question && qid && f.question !== qid)
      )
        continue;
      ids.add(child);
      derived.push(child);
    }
  }
  const direct = new Set(ids);
  for (const k of ids) for (const parent of facts[k]?.parents || []) if (facts[parent]) ids.add(parent);
  const rows = rowsFor([...ids], facts);
  const inputs = rows.filter(([k, f]) => !direct.has(k) && (f.kind === 'input' || (f.queryId && f.evidence?.length)));
  const results = outputs.concat(rowsFor(derived, facts));
  const pages = new Map();
  for (const k of direct)
    for (const t of data.references.get(k) || []) {
      if (!pages.has(t.page)) pages.set(t.page, new Map());
      pages.get(t.page).set(t.id, t);
    }
  const status = outputs.length ? stateOf(rows) : 'absent';
  return { rows, inputs, results, outputs, pages, status, direct, index: indexEvidence(rows) };
}

let snapshot, cache;
export function projection() {
  if (snapshot === U.s) return cache;
  const g = graphData();
  const byObject = new Map(),
    children = new Map(),
    references = new Map(),
    tasks = new Map();
  for (const pair of Object.entries(U.s.facts)) {
    const [k, v] = pair;
    if (v.object) grouped(byObject, v.object, pair);
    for (const input of v.parents || []) grouped(children, input, k);
  }
  for (const t of Object.values(U.s.trace)) for (const k of t.path) grouped(references, k, t);
  const resources = new Map();
  for (const type of capabilities)
    for (const [k, v] of Object.entries(g[type] || {})) {
      const item = implementation(type, k);
      const owners = distinct([...item.owners, ...item.reads, ...item.writes]);
      resources.set(type + ':' + k, { ...item, name: title(v, k), objects: owners.filter(object) });
    }
  const declared = Object.entries(questions()).map(([key, q]) => [key, questionTarget(key), q]);
  const shared = new Set(),
    seen = new Set();
  for (const [, id] of declared) {
    if (seen.has(id)) shared.add(id);
    seen.add(id);
  }
  const model = {
    tasks,
    byObject,
    children,
    references,
    resources,
    shared,
    index: indexEvidence(Object.entries(U.s.facts)),
  };
  const anchors = new Set();
  function add(key, id, q) {
    const qid = q ? key : '';
    const local = neighborhood(id);
    const deps = dependenciesOf(id);
    const links = [...linksOf(id), ...deps].map(([, l]) => l).filter(isFlow);
    const inputs = distinct(links.filter((l) => arc(l)[1] === id).map((l) => arc(l)[0]));
    const outputs = distinct(links.filter((l) => arc(l)[0] === id).map((l) => arc(l)[1]));
    const functions = distinct([
      ...local.functions,
      ...local.actions.flatMap((k) => g.actions[k]?.criteria || []),
    ]).filter((k) => g.functions[k]);
    const items = { functions, actions: local.actions };
    const bound = capabilities
      .flatMap((t) => items[t].map((k) => resources.get(t + ':' + k)))
      .filter(Boolean);
    const name = typeof q?.decision === 'string' ? q.decision : label(id);
    const elements = U.s.reading?.reviews?.[id]?.elements || [];
    const topic = elements[0]?.group || q?.topic || (Object.keys(g.modules).length > 1 ? id.split('.')[0] : '');
    const run = runFor(id, qid, model);
    const reads = distinct([...inputs, ...bound.flatMap((b) => b.reads)]).filter(
      (k) => k !== id && object(k)
    );
    const writes = distinct([
      ...outputs,
      ...bound.filter((b) => b.tab === 'actions').flatMap((b) => b.writes),
    ]).filter((k) => k !== id && object(k));
    const objects = distinct([...local.objects, ...bound.flatMap((b) => b.objects)]);
    tasks.set(key, {
      key,
      id,
      qid,
      q,
      name,
      topic,
      elements,
      ...local,
      ...items,
      reads,
      writes,
      objects,
      links: relationsWithin(objects),
      upstream: inputs.filter((k) => judgements()[k]),
      downstream: outputs.filter((k) => judgements()[k]),
      dependencies: deps.map(([k]) => k),
      run,
    });
    anchors.add(id);
  }
  for (const [key, id, q] of declared) {
    if (id && isDecision(id, key)) add(key, id, q);
  }
  for (const id of Object.keys(judgements())) if (!anchors.has(id)) add('@' + id, id, null);
  snapshot = U.s;
  cache = model;
  return model;
}
export function taskFor(id, qid = U.questionId) {
  const { tasks } = projection();
  if (qid && tasks.get(qid)?.id === id) return tasks.get(qid);
  const matches = [...tasks.values()].filter((t) => t.id === id);
  return matches.length === 1 ? matches[0] : null;
}
export function resource(type, key) {
  return projection().resources.get(type + ':' + key);
}
// A shared rule on a decision is not proof of an action-specific check.
// Keep it discoverable without assigning it to every action in that scope.
export function decisionBasis(scope) {
  if (!scope) return [];
  const checks = new Set((scope.actions || []).flatMap((k) => resource('actions', k)?.criteria || []));
  return distinct(scope.functions || []).filter((k) => resource('functions', k) && !checks.has(k));
}
export function ownersOf(type, key) {
  return [...projection().tasks.values()].filter((task) => task[type]?.includes(key));
}

// Applicable methods are also present on every old row as 'methods'. That field is
// deliberately ignored here. A choice is not proof of a write, nor is a return value.
export function evidence(type, key, task = null) {
  const model = projection(),
    idx = task?.run.index || model.index;
  if (type === 'links') {
    const link = graphData().links[key];
    const path = isFlow(link) ? arc(link).join('→') : '';
    const rows = idx.arcs.get(path) || [];
    return { state: rows.length ? 'used' : 'absent', rows };
  }
  const fn = type === 'functions' && graphData().functions[key];
  const cited = fn && idx.citedFunctions.get(key);
  if (cited?.length) return { state: 'seen', rows: cited };
  if (fn?.sourceRef) {
    const name = fn.sourceRef + '@' + fn.version;
    const refs = idx.citations.get(name) || [];
    if (refs.length) return { state: 'seen', rows: refs };
    const citations = (model.index.documents.get(name) || []).filter(
      ([k, f]) => model.references.has(k) && (!task || f.object === task.id)
    );
    if (citations.length) return { state: 'linked', rows: citations };
    return { state: 'absent', rows: [] };
  }
  const matched = idx[type]?.get(key) || [];
  if (type === 'actions' && matched.length) return { state: 'chosen', rows: matched };
  const status = stateOf(matched);
  return { state: status === 'result' ? 'used' : status, rows: matched };
}

export function focusOf(type, key) {
  const focus = { objects: [], links: [], functions: [], actions: [], decisions: [] };
  const model = projection();
  const task = model.tasks.get(key);
  if (type === 'decisions' && task) {
    for (const t of Object.keys(focus)) focus[t] = t === 'decisions' ? [key] : task[t];
  } else if (type === 'links') {
    const l = graphData().links[key];
    if (l) {
      focus.objects = [l.from, l.to];
      focus.links = [key];
    }
  } else if (type === 'objects' && object(key)) {
    Object.assign(focus, neighborhood(key));
    for (const item of model.resources.values())
      if (item.objects.includes(key)) focus[item.tab].push(item.key);
  } else if (capabilities.includes(type)) {
    const item = resource(type, key);
    if (item) {
      focus[type] = [key];
      focus.objects = item.objects;
      if (type === 'actions') focus.functions = item.criteria;
      if (type === 'functions')
        focus.actions = Object.keys(graphData().actions).filter((id) =>
          graphData().actions[id].criteria?.includes(key)
        );
      focus.links = distinct(
        item.owners.flatMap((id) =>
          linksOf(id)
            .filter(([, l]) => item.objects.includes(l.from) && item.objects.includes(l.to))
            .map(([k]) => k)
        )
      );
    }
  } else return null;
  if (type !== 'decisions') focus.decisions = ownersOf(type, key).map((t) => t.key);
  for (const type of Object.keys(focus)) focus[type] = distinct(focus[type]);
  return focus;
}
