// A question can name a decision, a regular object, a mapped property, or nothing.
// Use the declared reference throughout Studio. Display labels are never join keys.
import { U, cut, words } from './ui.js';

export const graphData = () => U.s.graph;
export const questions = () => (U.s.agent || graphData()).questions || {};
export const object = (k) => graphData().objects[k];
export const judgements = () => U.s.agent?.decisions || {};
export const subject = (k) => object(k) || judgements()[k];
export const functionType = (v) => ({ logic: '判断', check: '校验', calculation: '计算' })[v.kind] || '规则';

// Text has an immutable source/version. A citation never resolves by label or
// by a same-named native function, nor through a different released revision.
export function sourceFunction(ref, version) {
  return Object.entries(graphData().functions).find(([, v]) => v.sourceRef === ref && v.version === version);
}
// Flow and evidence can reference decisions and objects. This union is never
// used to enumerate the ontology or count business objects and relationships.
let flowSnapshot, flow;
export function flowData() {
  if (flowSnapshot !== U.s) {
    const g = graphData();
    flow = {
      nodes: { ...g.objects, ...judgements() },
      edges: { ...g.links, ...U.s.agent?.dependencies },
    };
    flowSnapshot = U.s;
  }
  return flow;
}
export const label = (k) => subject(k)?.label || k?.split('.').at(-1) || '未命名';
export const distinct = (items) => [...new Set(items.filter(Boolean))];
export const concepts = {
  objects: [words.object, 'cube'],
  links: [words.link, 'link'],
  functions: [words.function, 'fn'],
  actions: [words.action, 'bolt'],
};
export const decisionItems = {
  functions: concepts.functions,
  actions: concepts.actions,
};
// The acquisition adapter emits these two verbs for unnamed links.
export const linkName = (l) =>
  l.label ||
  (l.role === 'input' && l.as_role ? '读取' + l.as_role : l.as_role) ||
  (l.name === 'informs' ? '影响' : l.name === 'assesses' ? '评估' : l.name);
// Preserve free-form knowledge as human-readable text in the inspector.
export function explanation(value) {
  if (Array.isArray(value)) return value.map(explanation).join('、');
  if (value && typeof value === 'object')
    return Object.entries(value)
      .map(([k, v]) => k + ' · ' + explanation(v))
      .join('，');
  return String(value ?? '');
}
export const title = (v, key) =>
  v?.label || v?.title || cut((v?.does || v?.statement || key.split('.').at(-1)).split(/[，。；]/)[0], 36);
export const description = (v) => v?.statement || v?.does || v?.description || '';
export const arc = (l) => (l.role === 'input' ? [l.to, l.from] : [l.from, l.to]);
export const isFlow = (l) => l.role === 'input' || l.role === 'output';
export const linksOf = (id) =>
  Object.entries(graphData().links).filter(([, l]) => l.from === id || l.to === id);

export function objectForPath(path, owner) {
  if (!path) return '';
  const key = path.slice(0, path.lastIndexOf('.'));
  const qualified = owner && owner.split('.')[0] + '.' + key;
  return subject(path) ? path : subject(key) ? key : subject(qualified) ? qualified : '';
}
export function questionTarget(id) {
  const q = questions()[id];
  if (!q) return '';
  if (q.decisionRef) return judgements()[q.decisionRef] ? q.decisionRef : '';
  if (q.object) return object(q.object) ? q.object : '';
  return objectForPath(q.query?.property, id);
}
// A question can require a business judgement even when its result is an ordinary object.
// A mapped fact, a name match or an unbound question is not enough to create a card.
let indexedQuestions, decisionsByTarget;
export function isDecision(id, qid = '') {
  if (!id || !subject(id)) return false;
  if (judgements()[id]) return true;
  if (indexedQuestions !== U.s) {
    indexedQuestions = U.s;
    decisionsByTarget = new Map();
    for (const [k, q] of Object.entries(questions())) {
      const anchor = questionTarget(k);
      if (!anchor || !q.decision) continue;
      if (!decisionsByTarget.has(anchor)) decisionsByTarget.set(anchor, new Set());
      decisionsByTarget.get(anchor).add(k);
    }
  }
  return qid ? !!decisionsByTarget.get(id)?.has(qid) : decisionsByTarget.has(id);
}
// Build a reachability index once per snapshot. A neutral link and a
// sibling sharing the same input do not by themselves imply a decision path.
let indexed, traced;
export function canTrace(id) {
  const g = flowData();
  if (indexed !== U.s) {
    indexed = U.s;
    traced = new Set();
    const decisions = Object.keys(g.nodes).filter((k) => isDecision(k));
    for (const index of [0, 1]) {
      const adjacent = new Map();
      for (const l of Object.values(g.edges).filter(isFlow)) {
        const pair = arc(l),
          k = pair[index];
        if (!adjacent.has(k)) adjacent.set(k, []);
        adjacent.get(k).push(pair[1 - index]);
      }
      const visited = new Set(decisions);
      for (const k of visited) {
        traced.add(k);
        for (const next of adjacent.get(k) || []) visited.add(next);
      }
    }
  }
  return traced.has(id);
}
export function dependenciesOf(id) {
  return Object.entries(U.s.agent?.dependencies || {}).filter(([, l]) => l.from === id || l.to === id);
}
export function neighborhood(id) {
  const links = linksOf(id),
    o = subject(id);
  const peers = judgements()[id] ? dependenciesOf(id) : links;
  const objects = distinct([id, ...peers.flatMap(([, l]) => [l.from, l.to])]).filter(object);
  return {
    objects,
    links: judgements()[id] ? relationsWithin(objects) : links.map(([k]) => k),
    functions: distinct(o?.functions || []),
    actions: distinct(o?.actions || []),
  };
}

export function relationsWithin(ids) {
  const scope = new Set(ids);
  return Object.entries(graphData().links)
    .filter(([, l]) => scope.has(l.from) && scope.has(l.to))
    .map(([k]) => k);
}
export function implementation(tab, key) {
  const g = graphData(),
    def = g[tab]?.[key];
  if (!def) return null;
  const owners = Object.keys(flowData().nodes).filter((k) => subject(k)[tab]?.includes(key));
  const criteria = (def.criteria || []).filter((k) => g.functions[k]);
  const checks = criteria.map((k) => g.functions[k]);
  const fields = distinct([
    ...(def.reads || []),
    ...(def.uses || []),
    ...checks.flatMap((c) => c.reads || []),
  ]);
  const changed = distinct([
    ...(def.edits || []), ...(def.creates || []), ...(def.result_fields || []), def.returns,
  ]);
  const resolve = (path) => objectForPath(path, key);
  const outputs = (def.outputs || []).filter((v) => typeof v === 'string');
  return {
    key,
    tab,
    def,
    owners,
    fields,
    changed,
    outputs,
    criteria,
    reads: distinct(fields.map(resolve)),
    writes: distinct(changed.map(resolve)),
  };
}
