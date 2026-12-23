// Replay only dependencies present in the chosen revision. Facts remain clickable
// links to the original evidence, including manual revisions and pending values.
import { U, act, esc, btn, ic, opts, pill, cut } from './ui.js';
import { decisionItems, graphData, title } from './definitions.js';
import {
  capabilities,
  evidence,
  factText,
  projection,
  statusLabel,
  taskFor,
  ownersOf,
} from './projection.js';
import { runFacts } from './atlas.js';

export function observed() {
  const tasks = projection().tasks;
  const first = tasks.values().next().value;
  const id = U.gSelected;
  let task = U.questionId ? tasks.get(U.questionId) : id ? taskFor(id) : first;
  if (!task && !U.questionId) {
    const owners = ownersOf('objects', id);
    if (owners.length === 1) task = owners[0];
  }
  const nodes = [],
    edges = [];
  if (task) {
    U.gSelected = task.id;
    const { run } = task,
      keys = new Set(run.rows.map(([k]) => k));
    for (const [key, v] of run.rows) {
      const input = v.kind === 'input';
      const fn = graphData().functions[v.function];
      const note = v.conflict
        ? '约束冲突'
        : v.pending
          ? '待核'
          : v.source?.type === 'manual'
            ? '人工修订'
            : '';
      const name = fn ? title(fn, v.function) : v.label;
      nodes.push({
        id: key,
        label: name,
        sub: (note ? note + ' · ' : '') + (fn ? v.label + ' ' : '') + factText(v),
        type: input ? 'object' : v.kind === 'decision' ? 'decision' : 'result',
        open: 'openFact',
        arg: key,
        flag: note,
      });
      for (const k of v.parents || [])
        if (keys.has(k)) edges.push({ a: k, b: key, links: [], input: U.s.facts[k].kind === 'input' });
    }
  }
  return {
    observed: true,
    task,
    nodes,
    edges,
    seen: new Set(nodes.map((n) => n.id)),
    routes: new Set(edges),
  };
}

export function observedTools(m) {
  const tasks = [...projection().tasks.values()];
  return `<div class="lp-run-tools">${tasks.length ? `<select id="run-task" aria-label="选择决策事项">${opts([...(m.task ? [] : [['', '选择决策事项']]), ...tasks.map((t) => [t.key, t.name + (t.q && tasks.some((v) => v.key !== t.key && v.name === t.name) ? ' · ' + t.q.question : '')])], m.task?.key || '')}</select>` : ''}
 <span>${U.graphHost ? '试做 ' + esc(U.s.scope) + ' · ' : ''}修订 r${U.s.rev}</span></div>`;
}
U.changes['run-task'] = (key) => {
  const t = projection().tasks.get(key);
  if (!t) return;
  U.gSelected = t.id;
  U.questionId = t.qid;
  U.gTransform = null;
  U.render();
};
export function observedDetails(m) {
  const t = m.task;
  if (!t) return `<p>当前对象没有匹配的决策记录。</p>${btn('gMode', '浏览本体', 'graph', 'slim', 'atlas')}`;
  const rows = capabilities
    .map((type) => {
      const [name, icon] = decisionItems[type];
      if (!t[type].length) return '';
      const list = t[type].map((k) => [k, evidence(type, k, t)]);
      return `<section class="lp-run-list"><h3>${name}</h3>
   ${list
     .map(([k, ev]) => {
       const why =
         {
           absent:
             type === 'actions'
               ? '未记录执行'
               : graphData().functions[k]?.sourceRef
                 ? '未记录引用'
                 : '无结果',
           used: '有结果',
           linked: '稿件引用',
         }[ev.state] || statusLabel[ev.state];
       return `<button data-act="runCapability" data-arg="${esc(type + ':' + k)}">${ic(icon, 15)}<span>${esc(cut(title(graphData()[type][k], k), 42))}</span><small class="lp-status is-${ev.state}">${esc(why)}</small></button>`;
     })
     .join('')}</section>`;
    })
    .join('');
  return `<div class="detail-heading"><div class="pushrow">${pill('本次判断', 'green')}${btn('gMode', '核对项目实例', 'file', 'slim', 'project')}</div>
 <h2>${esc(t.name)}</h2>${t.q ? `<p>${esc(t.q.question)}</p>` : ''}
 <div class="actions">${U.s.controls?.[t.id] ? btn('trial', '试改条件', 'swap', 'slim primary', t.id) : ''}${U.graphHost ? '' : btn('askObject', '发起访谈', 'interview', 'slim', t.id)}</div></div>
 ${U.graphHost?.tools('objects', t.id) || ''}
 <div class="g-body lp-run-info">${runFacts(t)}${rows}
 ${t.run.pages.size ? btn('traceObject', '核对页面血缘', 'flow', 'slim', t.id) : ''}</div>`;
}
act({
  runCapability: async (value) => {
    // Inspect the recorded use in the same project, never as part of a definition.
    await U.handlers.gMode('project');
    if (U.gMode === 'project' && !U.gMap) return U.handlers.atImpl(value);
  },
});
