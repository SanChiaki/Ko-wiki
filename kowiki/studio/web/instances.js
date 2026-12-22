import { subject, flowData } from './definitions.js';
// A projection over a specific work revision. These edges must never alter ontology definitions.
import { U, act, esc, btn, pill, modal, opts, cut, display, words, tip } from './ui.js';
import { evidenceLink } from './sources.js';
import { isDecision } from './definitions.js';

const facts = () => U.s.facts;
const value = (f) => display(f.value) + (f.value == null ? '' : f.unit || '');
const names = (id) => subject(id)?.label || id.split('.').at(-1);
// Preserve an explicit question when several answers share one object. Older
// templates record object-level evidence and have no per-question record ids.
export function caseFacts(id, question = U.questionId) {
  const decision = isDecision(id);
  const rows = Object.entries(facts()).filter(
    ([, v]) =>
      v.object === id &&
      !['method', 'note'].includes(v.kind) &&
      (v.kind !== 'input' || (!decision && (v.value != null || v.evidence?.length)))
  );
  if (!question || !rows.some(([, v]) => v.question)) return rows;
  return rows.filter(([, v]) => v.question === question);
}
export const availableCases = () =>
  Object.entries(flowData().nodes)
    .filter(([k]) => caseFacts(k, '').length)
    .sort(([a], [b]) => Number(isDecision(b)) - Number(isDecision(a)))
    .map(([k]) => [k, names(k)]);

export function projectTools() {
  const all = availableCases();
  if (U.gSelected && !all.some(([k]) => k === U.gSelected))
    all.unshift([U.gSelected, names(U.gSelected) + ' · 暂无实例']);
  return `${all.length ? `<select id="gCase" aria-label="选择项目实例">${opts(all, U.gSelected)}</select>` : ''}${U.graphHost ? '' : `<small>修订 r${U.s.rev} · 依据和页面引用</small>`}`;
}
export function instance(showValues = true) {
  if (!U.gSelected) U.gSelected = availableCases()[0]?.[0] || '';
  const id = U.gSelected;
  const visible = caseFacts(id);
  if (!id || !visible.length) return { nodes: [], edges: [], seen: new Set(), routes: new Set() };
  const decision = isDecision(id);
  const historical = U.graphHost?.historical;
  const map = new Map(),
    connected = new Map();
  const connect = (a, b) => connected.set(a + '→' + b, { a, b, links: [] });
  const add = (node) => map.set(node.id, node);
  const targets = new Set(visible.map(([k]) => k));
  const visited = new Set(),
    incoming = new Set(),
    proof = new Map();
  function visit(k) {
    if (visited.has(k)) return;
    visited.add(k);
    const v = facts()[k];
    if (!v) return;
    if (!targets.has(k) && v.kind !== 'note') incoming.add(k);
    for (const parent of v.parents || []) visit(parent);
    for (const ev of v.evidence || []) {
      const ref = ev.ref || (ev.type === 'manual' ? 'manual' : 'system');
      let pack = proof.get(ref);
      if (!pack) {
        pack = { ref, label: U.s.docs[ref]?.name || ev.name || '项目修订', rows: [] };
        proof.set(ref, pack);
      }
      if (!pack.rows.some((it) => it.ev.location === ev.location && it.k === k)) pack.rows.push({ ev, k });
    }
  }
  for (const [k] of visible) visit(k);
  add({
    id,
    type: decision ? 'decision' : 'object',
    lane: historical ? '关联对象' : showValues ? (decision ? '当前决策' : '当前对象') : '实例类型',
    label: names(id),
    sub: showValues
      ? historical
        ? visible.length + ' 处摘录'
        : visible.length + ' 项结果 · r' + U.s.rev
      : Object.keys(subject(id)?.properties || subject(id)?.results || {}).length +
        (subject(id)?.results ? ' 个结果字段' : ' 个属性'),
  });
  const metrics = Array.from(incoming).filter((k) => facts()[k].kind === 'input');
  for (const k of metrics) {
    const f = facts()[k],
      nodeId = 'in:' + k;
    add({
      id: nodeId,
      type: 'object',
      lane: showValues ? '输入值' : '输入属性',
      label: f.label,
      sub: showValues ? value(f) : names(f.object || id),
      open: 'openFact',
      arg: k,
    });
    connect(nodeId, id);
  }
  for (const pack of proof.values()) {
    const source = 'doc:' + pack.ref;
    add({
      id: source,
      type: 'source',
      lane: '项目依据',
      label: pack.label,
      sub: pack.rows.length + ' 处依据',
      open: 'gEvidence',
      pack,
    });
    for (const { k } of pack.rows) connect(source, metrics.includes(k) ? 'in:' + k : id);
  }
  const pages = new Map();
  for (const [k, v] of visible) {
    const result = 'out:' + k;
    add({
      id: result,
      type: 'result',
      lane: historical ? '已关联摘录' : showValues ? '结果与状态' : '结果定义',
      label: v.label,
      sub: !showValues
        ? names(v.object || id)
        : (v.pending ? '待核 · ' : words[v.kind] ? words[v.kind] + ' · ' : '') + value(v),
      open: 'openFact',
      arg: k,
    });
    connect(id, result);
    for (const item of Object.values(U.s.trace)) {
      if (!item.path.includes(k)) continue;
      const nodeId = 'page:' + item.pageId;
      if (!pages.has(nodeId)) {
        const name = U.s.pages[item.page - 1].title;
        pages.set(nodeId, {
          id: nodeId,
          type: 'deliver',
          lane: '工作稿',
          label: 'P' + item.page + ' ' + name,
          items: new Map(),
          open: 'gPage',
        });
      }
      pages.get(nodeId).items.set(item.id, item);
      connect(result, nodeId);
    }
  }
  for (const node of pages.values()) add({ ...node, sub: node.items.size + ' 处引用' });
  const nodes = [...map.values()],
    edges = [...connected.values()];
  return { nodes, edges, seen: new Set(map.keys()), routes: new Set(edges), proof };
}

export function inputLinks(map) {
  return Array.from(map.proof || [], ([k, v]) =>
    btn('gEvidence', v.label + ' · ' + v.rows.length, 'file', 'slim', 'doc:' + k)
  ).join('');
}

act({
  gEvidence: (id) => {
    const p = U.gMap.loc.get(id)?.pack;
    if (!p) return;
    modal(
      p.label,
      `<div class="vstack">${tip('本项目实际引用的位置。选中任一条可以返回原件或查看其产生的影响。')}
    ${p.rows.map(({ ev, k }) => `<article class="evidence-block"><div class="pushrow"><b>${esc(cut(facts()[k].label, 90))}</b>${btn('openFact', '反查引用', 'flow', 'slim', k)}</div>${evidenceLink(ev)}</article>`).join('')}</div>`
    );
  },
  gPage: (id) => {
    const n = U.gMap.loc.get(id);
    if (!n) return;
    modal(
      n.label,
      `<div class="vstack">${Array.from(n.items.values(), (v) => `<div class="pushrow"><div>${pill(words[v.status] || v.status)} <b>${esc(v.label)}</b><p>${esc(cut(v.value, 170))}</p></div>${btn('openTrace', '看血缘', 'flow', 'slim', v.id)}</div>`).join('')}
  <div class="actions end">${btn('openSlide', '打开工作稿', 'ppt', 'primary', n.items.values().next().value.id)}</div></div>`
    );
  },
});
U.changes.gCase = (id) => {
  U.questionId = '';
  U.gSelected = id;
  U.gTransform = null;
  U.render();
};
