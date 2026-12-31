// A draft's reference to a team ontology. The server plans every move and names what it reaches.
import { B, e, ic, btn, select, check, area, hidden, form, modal, notice, empty, close, toast, pill,
  canEdit, handlers, refresh, forms, fetchData, send, space, update } from './build-base.js';
import { changeRows, fieldChanges, ontologyPath, sizes, summary } from './ontology-center.js';

const notes = {adopt:'与本 Agent 已有的定义相同，直接沿用', replace:'采用共用定义，替换本 Agent 原来的写法',
  keep:'共用本体已移除，仍被使用，改为本 Agent 自有', recheck:'取值口径有变，请复核'};

export function ontologyPanel(s) {
  const ref = s.ontologyRef;
  if (!ref && !s.canBindOntology) return '';
  const newer = s.ontologyUpdate;
  return `<section class="wiki-bound on-bound" data-place="ontology"><i>${ic('graph',20)}</i><div>
    <strong>${ref ? '共用本体 · ' + e(ref.name) + ' ' + e(ref.version) : '引用共用本体'}</strong>
    <p>${ref ? '共用的对象、属性和关系不能在这里改。这个 Agent 可以加自己的。' :
      s.items && Object.keys(s.items).length ? '改用团队已发布的定义。换之前会列出变化和受影响的判断。' :
      '对象、属性和关系直接可用，学习只补这个 Agent 自己的判断。'}</p>
    ${newer ? `<small>已有 ${e(newer)}，当前仍用 ${e(ref.version)}。</small>` : ''}</div>
    <div class="actions">${ref ? `<a class="btn link slim" href="${ontologyPath(ref.book, ref.version)}">${ic('book',16)}查看定义</a>` : ''}
      ${ref && canEdit() && s.growth ? btn('ontologyAsk','提修改建议','chat','slim') : ''}
      ${s.canBindOntology && canEdit() ? btn('ontologyChoose', !ref ? '选择本体' : newer ? '核对新版' : '更换', 'graph', 'slim') : ''}</div></section>`;
}

/** The choices for a new Agent. Only the newest edition of each ontology is offered here. */
export async function ontologyOptions() {
  const {ontologies} = await fetchData('ontologyList');
  return ontologies.map(r => ({team:r.team, value:r.book + '|' + r.version, label:r.name + ' ' + r.version}));
}
export const ontologySelect = (options, team) => select('ontology','共用本体',
  [['','不引用，由学习归纳'], ...options.filter(r => r.team === team).map(r => [r.value, r.label])],'','');
export const ontologyChoice = value => {
  const [book, version] = (value || '').split('|');
  return book ? {ontology:{book, version}} : {};
};

async function choose() {
  const s = space(), ref = s.ontologyRef;
  const {ontologies} = await fetchData('ontologyList');
  const books = ontologies.filter(r => r.team === s.team && (!ref || !s.growth || r.book === ref.book));
  const choices = books.flatMap(r => r.versions.filter(v => ref?.book !== r.book || ref.version !== v).map(v =>
    `<button class="ws-choice" data-act="ontologyPlan" data-arg="${e(r.book + '|' + v)}">${ic('graph',18)}
      <span><b>${e(r.name)} ${e(v)}</b><small>维护人 ${e(r.owner)}</small></span>${ic('right',16)}</button>`));
  modal('选择共用本体', `<div class="vstack">${choices.join('') || empty('没有可换的版本','可以在本体中心查看或新建。','graph')}</div>
    <div class="actions footer"><a class="btn" href="${ontologyPath()}" target="_blank" rel="noopener">打开本体中心</a>
      ${ref ? btn('ontologyDetach','取消引用') : ''}</div>`, 'small-dialog');
}

// The same field counts something else here. Only the developer can say whether the shared measure is right.
function conflicts(rows, fields, title, back) {
  const ready = rows.every(r => r.choice === 'accept');
  const list = `<ul class="on-changes">${rows.map(r => `<li>${pill('不同','amber')}<div><b>${e(r.title)}</b>
    ${fieldChanges(r, '共用为')}${r.choice === 'rename' ? '<p>请先在“本体”页给本 Agent 的属性改名，再来引用。</p>' : ready ?
      `<label class="tick"><input type="checkbox" name="accept" value="${e(r.id)}" required>
        <span>采用共用定义，随后核对读写它的规则</span></label>` : ''}</div></li>`).join('')}</ul>`;
  const text = notice('这些属性的类型或单位与本 Agent 现有定义不同，不会自动改写。共用定义不对时，请联系本体维护人。','amber');
  modal('先核对口径 · ' + title, ready ? form('ontologyAccept', fields + text + list, '继续核对', back) : text + list + `<div class="actions end">${back}</div>`, 'on-dialog');
}

async function plan(key, _, accept = []) {
  const [book, version] = key.split('|');
  const s = space(), r = await fetchData('ontologyPlan', {book, version, accept:accept.join(',')});
  if (s !== space()) return;
  const {plan, names = {}} = r, title = r.ref.name + ' ' + r.ref.version;
  const back = btn('ontologyChoose','返回选版');
  const fields = hidden('book', book) + hidden('version', version);
  if (!plan)
    return modal('引用 · ' + title, form('ontologyBind', fields + `<p>${sizes(r.rows)}</p>` +
      changeRows(r.rows.map(v => ({...v, op:'add', after:v.definition}))) +
      check('checked','学习从这一版开始，之后不会自动换版。'), '引用 ' + r.ref.version, back), 'on-dialog');
  if (plan.conflicts?.length) return conflicts(plan.conflicts, fields, title, back);
  if (plan.blocked)
    return modal('暂时不能换 · ' + title, notice(plan.blocked,'amber') + `<div class="actions end">${back}</div>`, 'on-dialog');
  const name = key => names[key] || key;
  const near = plan.affected.after.filter(key => !plan.recheck.includes(key));
  modal((r.from ? '核对变化 · ' : '首次引用 · ') + title, form('ontologyBind', fields + hidden('plan', plan.digest) +
    accept.map(id => hidden('accept', id)).join('') +
    (r.from ? `<h3>${e(r.from.version)} 到 ${e(r.ref.version)} · ${r.changes.length} 项变化</h3>${changeRows(r.changes)}` :
      `<p>${sizes(r.rows)}</p>`) +
    (plan.replaced.length ? `<h3>本 Agent 的定义会改成共用定义 · ${plan.replaced.length} 项</h3>${changeRows(plan.replaced)}` : '') +
    `<h3>对这个 Agent 的影响</h3>${plan.recheck.length ? `<p>这些判断用到了被修改或移除的定义，请重新核对。</p>
      <ul class="on-reach">${plan.recheck.map(key => `<li>${ic('flow',15)}${e(name(key))}</li>`).join('')}</ul>` :
      '<p>没有判断需要重新核对。</p>'}
    ${near.length ? `<p>${e(near.map(name).join('、'))} 只是多了可用的定义，原有依据不变。</p>` : ''}
    ${plan.notes.length ? `<details><summary>逐项处理 · ${plan.notes.length} 项</summary>${plan.notes.map(n =>
      `<p><b>${e(n.title)}</b><br><small>${notes[n.op]}</small></p>`).join('')}</details>` : ''}` +
    area('why',r.from ? '换版说明' : '引用说明','','记录核对依据',2,'required maxlength="900"') +
    check('checked','已核对变化。之后重新确认定义、试做并独立验收，才能发布。'),
    (r.from ? '换为 ' : '引用 ') + r.ref.version, back), 'on-dialog');
}

// Compare one definition with the same one as it was shown before. The ids of its parts are stable.
function difference(old, now) {
  const before = new Map(old.parts.map(p => [p.id, p])), after = new Map((now?.parts || []).map(p => [p.id, p]));
  return [...new Set([...before.keys(), ...after.keys()])].flatMap(id => {
    const a = before.get(id), b = after.get(id), row = {...(b || a), before:a?.definition, after:b?.definition};
    if (!a || !b) return [{...row, op:b ? 'add' : 'delete', fields:[]}];
    const fields = Object.keys(b.definition).filter(k => a.definition[k] !== b.definition[k]);
    return fields.length ? [{...row, op:'modify', fields}] : [];
  });
}

let offered = [];
const contents = ({parts:[first, ...props]}) => [summary(first.definition),
  props.length && '属性 ' + props.map(p => p.definition.label).join('、')].filter(Boolean).join(' · ');

async function ask(_, __, kept = {picked:[], why:''}) {
  const s = space(), r = await fetchData('ontologyExtensions');
  if (s !== space()) return;
  const {ref, extensions} = r;
  offered = extensions;
  // A tick stands for the definition that was shown. It does not pass on to a definition that has changed since.
  const same = new Set(extensions.map(v => v.digest));
  const ticked = new Set(kept.picked.filter(v => same.has(v.digest)).map(v => v.id));
  const moved = kept.picked.filter(v => !same.has(v.digest));
  modal('提修改建议 · ' + ref.name, (moved.length ? `<div id="on-changed">
      ${notice('你勾选后，这些定义已有变化，勾选已取消：' + moved.map(v => v.title).join('、') + '。请核对新内容，需要时重新勾选。','amber')}
      ${changeRows(moved.flatMap(v => difference(v, extensions.find(x => x.id === v.id))))}</div>` : '') + `<p>由维护人 ${e(r.owner)} 确认后出新版。这个 Agent 仍用 ${e(ref.version)}，直到你自己换版。</p>
    ${extensions.length ? form('ontologyAsk', hidden('base', ref.digest) + `<fieldset class="wiki-retain"><legend>把这个 Agent 补充的定义加进共用本体</legend>
      ${extensions.map(v => `<label class="tick"><input type="checkbox" name="item" value="${e(v.id)}" ${ticked.has(v.id) ? 'checked' : ''}>
        <span>${e(v.title)}<small>${e(contents(v))}</small></span></label>`).join('')}
      </fieldset>` + area('why','理由',kept.why,'说明为什么其他 Agent 也需要',2,'required maxlength="1200"'), '提交建议') :
      '<p>这个 Agent 还没有自己补充的对象、属性或关系。</p>'}
    <div class="on-other"><b>要改共用定义本身</b><p>例如改名称、单位，或加一个全新的属性。</p>
      <a class="btn" href="${ontologyPath(ref.book, ref.version, s.id)}">${ic('edit',16)}打开定义并修改</a></div>`, 'on-dialog');
}

/** A learning proposal reached a shared definition. Pass it to the maintainer instead of merging it here. */
export const sharedProposal = key => form('ontologyFromProposal', hidden('evolution', key) + hidden('base', space().ontologyRef.digest) +
  '<p>整组提交对象、属性和关系的改动。判断和规则留在这个 Agent。</p>' +
  area('why','提给本体维护人的理由','','说明哪里不够用',2,'required maxlength="1200"'), '提给本体维护人');

handlers({
  ontologyChoose: choose, ontologyPlan: plan, ontologyAsk: ask,
  ontologyDetach: () => modal('取消引用', form('ontologyDetach',
    notice('已有定义保留，改为这个 Agent 自有，以后可以自行修改。') + check('checked','已核对，取消引用。'), '取消引用'), 'small-dialog'),
});
const suggest = async body => {
  const saved = await send({op:'suggestOntology', id:B.s.id, ...body});
  close();
  toast('已提给维护人 ' + saved.owner + (saved.kept.length ? '。没有提交判断和规则的改动：' + saved.kept.join('、') : ''));
};
forms({
  ontologyAccept: (data, f) => plan(data.book + '|' + data.version, null, new FormData(f).getAll('accept')),
  ontologyBind: (data, f) => update('bindOntology', {...data, accept:new FormData(f).getAll('accept')}),
  ontologyDetach: () => update('bindOntology', {clear:true}),
  ontologyAsk: (data, f) => {
    const chosen = new FormData(f).getAll('item'), picked = offered.filter(v => chosen.includes(v.id));
    if (!picked.length) throw Error('请勾选要提的定义');
    return suggest({items:picked.map(({id, digest}) => ({id, digest})), base:data.base, why:data.why}).catch(async error => {
      if (error.status !== 409) throw error;
      // The Agent or its own definitions changed meanwhile. Show the choice again, with what was already filled in.
      await refresh();
      await ask('', null, {picked, why:data.why});
      toast(error.message, true);
    });
  },
  ontologyFromProposal: data => suggest({evolution:data.evolution, base:data.base, why:data.why}),
});
