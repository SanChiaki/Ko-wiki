import { pinText } from './version-summary.js';
import { delivery } from './build-delivery.js';
import { U } from './ui.js';
import { mountGraph, toGraph } from './build-graph.js';
import { startDora } from './harness.js';
import { origin, replayPanel } from './change-replay.js';
import {
  B,
  $,
  $$,
  e,
  ic,
  btn,
  ico,
  pill,
  opts,
  date,
  cut,
  primary,
  small,
  link,
  title,
  line,
  notice,
  empty,
  form,
  input,
  area,
  select,
  hidden,
  check,
  modal,
  space,
  canEdit,
  mine,
  who,
  hints,
  hintBy,
  finder,
  handlers,
  forms,
  watch,
  update,
  reason,
} from './build-base.js';

const kindName = (k) => (k === 'option' ? '计算选项' : B.index.types[k] || '业务定义');
const names = {
  object: 'cube',
  decision: 'target',
  action: 'bolt',
  function: 'fn',
  relation: 'link',
  dependency: 'flow',
  question: 'chat',
  guidance: 'file',
  option: 'swap',
};
const tint = (k) => ({ decision: 'violet', function: 'green', option: 'amber' })[k] || 'blue';
const forExperts = (k) => !['function', 'option'].includes(k);
const cardTable = () => Object.values(space().items).filter(r => forExperts(r.kind)).map((r) =>
  r.wording ? { ...r, title: r.wording.title || '待补充名称', body: r.wording.description } : r
);
const objects = () => cardTable().filter((x) => ['object', 'decision'].includes(x.kind));
const targets = () => objects().map((x) => [x.key, x.kind === 'decision' ? '决策 · ' + x.title : x.title]);
const objectName = (key) => finder(key)?.title || key || '没有关联对象';
const kinds = () => Object.keys(names).filter(forExperts);
const choiceText = (r) => r.options?.find(([v]) => v === r.value)?.[1] || r.value;
const relations = (r) => cardTable().filter((x) => x.target === r.key || x.start === r.key);
const pending = () => Object.values(space().changes).filter((r) => r.status === 'pending');
const described = (r) =>
  ['relation', 'dependency'].includes(r.kind)
    ? objectName(r.start) + ' → ' + objectName(r.target)
    : r.kind === 'option'
      ? choiceText(r)
      : r.target
        ? objectName(r.target)
        : r.properties?.length
          ? r.properties.length + (r.kind === 'decision' ? ' 个结果字段' : ' 项属性')
          : r.body || kindName(r.kind);
const hintStatus = (h) =>
  !h.resolution
    ? '待核对'
    : { link: '已有定义', adopt: '已合入', pending: '待复核', skip: '仅留证据' }[h.resolution.type];
const tabList = () => [
  ...(space().mode === 'grow' && !hints().length ? [] : [['hints', '学习候选', space().gates.pending]]),
  ['definition', '业务定义', cardTable().length],
  ...(space().publication ? [['delivery', '交付定义', space().publication.confirmed ? 0 : 1]] : []),
  [
    'changes',
    '修改复核',
    pending().length + Object.values(space().sessions || {}).filter((r) => r.status === 'open').length,
  ],
];
function evidence(h) {
  return h.evidence
    .map((x) => {
      const doc = space().docs[x.doc];
      return `<div class="quote"><div class="headrow"><b>${e(doc.name)}</b>${link('source', '看原文', doc.id, 'eye')}</div>
   <small>${e([B.index.uses[doc.use], doc.edition, doc.case || doc.scope, x.where, x.label].filter(Boolean).join(' · '))}</small><p>${e(x.quote)}</p></div>`;
    })
    .join('');
}
function candidates() {
  const list = hints();
  const items = [...list.filter((h) => !h.resolution), ...list.filter((h) => h.resolution)];
  const selected = items.find((h) => h.id === B.focus) || items[0];
  if (!selected) return empty('暂无候选', '请先学习一组资料。', 'book');
  const resolved = selected.resolution,
    can = canEdit() && (!resolved || ['skip', 'link'].includes(resolved.type));
  const conflict = space().conflicts.find((c) => c.ids.includes(selected.id));
  const doc = space().docs[selected.evidence[0].doc];
  const text =
    doc.use === 'pastIn' || doc.use === 'pastOut'
      ? '输入和交付的对应只是一条线索，请核实适用条件。'
      : '先看资料版本和适用范围，再决定是否纳入本版。';
  return `<div class="split browse">
 <div class="browse-list">${items
   .map(
     (h) => `<button data-act="k-focus" data-arg="${h.id}" aria-pressed="${h === selected}">
 <small>${e(kindName(h.kind))} · ${hintStatus(h)}</small><b>${e(cut(h.title, 58))}</b></button>`
   )
   .join('')}</div>
 <div class="focus-card">
 <div class="headrow">${pill(kindName(selected.kind), tint(selected.kind))}${who(selected.id)}</div>
 <h2>${e(selected.title)}</h2><p class="prose">${e(selected.body)}</p>
 ${conflict ? notice(conflict.reason, 'amber', 'alert') : ''}
 <h4>核对依据 · ${selected.evidence.length}</h4><small>${e(text)}</small>
 <div class="evidence">${evidence(selected)}</div>
 ${resolved ? notice([hintStatus(selected), resolved.by, resolved.why, space().items[resolved.item]?.title].filter(Boolean).join(' · '), resolved.type === 'pending' ? 'amber' : 'green', 'check') : ''}
 ${can ? `<div class="actions">${primary('k-link', '关联已有定义', selected.id, 'link') + btn('k-adopt', '提炼为新定义', 'add', '', selected.id) + btn('k-skip', '仅留证据', '', '', selected.id)}</div>` : ''}
 ${resolved?.item ? link('k-item', '查看关联定义', resolved.item) + (!['option', 'guidance'].includes(space().items[resolved.item]?.kind) ? link('map-show', '在图谱中定位', resolved.item, 'graph') : '') : resolved?.change ? link('k-tab', '查看待复核修改', 'changes') : ''}
 </div></div>`;
}
function detail(r, mini = false) {
  if (r.wording) {
    const text = r.wording;
    return `<div class="card-detail">${pill(kindName(r.kind), tint(r.kind))}<h3>${e(text.title || '待补充名称')}</h3>
    <p class="prose">${e(text.description || '待补充业务说明')}</p>
    ${text.needsWording && text.description ? '<small>处置说明待核实</small>' : ''}
    ${text.outputs?.length ? `<small>影响的内容　${e(text.outputs.join('、'))}</small>` : ''}</div>`;
  }
  const desc = ['relation', 'dependency'].includes(r.kind)
    ? objectName(r.start) +
      ' → ' +
      objectName(r.target) +
      ' · ' +
      { input: '读取输入', output: '影响输出' }[r.role]
    : r.target
      ? '关联 ' + objectName(r.target)
      : r.identity;
  const props = r.properties
    ?.map(
      (x) =>
        `<tr><td>${e(x.label)}</td><td>${e(dataType(x.type))} ${e(x.unit)}</td><td>${e(x.description || '')}</td></tr>`
    )
    .join('');
  return `<div class="card-detail">${pill(kindName(r.kind), tint(r.kind))}<h3>${e(r.title)}</h3>
 ${desc ? `<small>${e(desc.replace(' · undefined', ''))}</small>` : ''}
 ${r.kind === 'option' ? `<b class="choice">${e(choiceText(r))}</b>` : ''}
 <p class="prose">${e(r.body)}</p>
 ${props ? `<div class="scroll"><table class="props"><thead><tr><th>${r.kind === 'decision' ? '结果字段' : '属性'}</th><th>类型与单位</th><th>说明</th></tr></thead><tbody>${props}</tbody></table></div>` : ''}
 ${r.reads?.length ? `<small>读取 ${e(r.reads.map((k) => attrName(r, k)).join('、'))}</small>` : ''}
 ${r.outputs?.length ? `<small>产出 ${e(r.outputs.join('、'))}</small>` : ''}
 ${!mini ? `<small>来自${r.origin === 'delivery' ? '交付组件' : r.origin === 'learned' ? '试做归纳' : '专家提炼'} · ${e(r.key)}</small>` : ''}</div>`;
}
function attrName(r, k) {
  const vals = k.split('.'),
    name = vals.pop();
  const obj = finder(vals.length === 1 ? r.key.split('.')[0] + '.' + vals[0] : vals.join('.'));
  return obj?.properties?.find((x) => x.key === name)?.label || name;
}
function cardFocus(row) {
  const pendingChange = pending().find((c) => c.item === row.id);
  const mates = relations(row);
  const sources = hints().filter((h) => h.resolution?.item === row.id);
  const issue = space().impacts?.[row.id];
  return `<div class="focus-card">${detail(row)}
 ${issue && !issue.why ? notice(issue.message || '原始资料 ' + issue.doc + ' 已撤下，需复核影响。', 'amber') + small('k-impact', '记录复核', row.id) : ''}
 <div class="actions">
 ${pendingChange ? primary('k-review', '复核这项修改', pendingChange.id, 'eye') : canEdit() ? primary('k-edit', row.kind === 'option' ? '调整计算方式' : '提出修改', row.id, 'edit') : ''}
 ${!['option', 'guidance'].includes(row.kind) ? link('map-show', '在图谱中定位', row.id, 'graph') : ''}
 ${row.kind === 'decision' ? link('map-flow', '查看决策流', row.key, 'flow') : ''}
 ${canEdit() && row.kind === 'decision' ? btn('dora', '发起 DORA 访谈', 'interview', '', row.key) : ''}${who(row.id)}</div>
 ${mates.length ? `<h4>相关定义 · ${mates.length}</h4><div class="chips">${mates.map((m) => small('k-item', m.title, m.id, names[m.kind])).join('')}</div>` : ''}
 ${sources.length ? `<h4>采用的证据</h4>${sources.map((h) => link('k-hint', cut(h.title, 42), h.id, 'book')).join('')}` : ''}</div>`;
}
function filtered() {
  const filter = B.listFilter || 'all';
  return cardTable().filter(
    (r) =>
      (filter === 'all' || filter === r.kind) &&
      [r.title, r.body, ...(r.properties || []).map((p) => p.label)].some((t) =>
        t?.toLowerCase().includes(B.query.toLowerCase())
      )
  );
}
function browserBody() {
  const list = filtered();
  if (!list.length) return empty('没有匹配的定义', '换一个属性、对象名称或分类。', 'search');
  const selected = list.find((r) => r.id === B.focus) || list[0];
  return `<div class="split browse"><div class="browse-list">${list.map((r) => `<button data-act="k-focus" data-arg="${r.id}" aria-pressed="${selected === r}"><small>${ic(names[r.kind], 14)} ${kindName(r.kind)}</small><b>${e(r.title)}</b><small>${e(cut(described(r), 32))}</small></button>`).join('')}</div>${cardFocus(selected)}</div>`;
}
function definitions() {
  const filter = kinds().map((k) => [
    k,
    kindName(k) + ' · ' + cardTable().filter((i) => i.kind === k).length,
  ]);
  return `<div class="toolbar"><label class="search">${ic('search')}<input id="query" type="search" placeholder="查找定义或属性" aria-label="查找定义或属性" value="${e(B.query)}"></label>
 <select name="filter" aria-label="定义分类">${opts([['all', '全部定义'], ...filter], B.listFilter)}</select>
 ${canEdit() ? btn('k-new', '新增定义', 'add') + btn('dora', 'DORA 访谈', 'interview') : ''}</div>
 <div id="def-list">${browserBody()}</div>`;
}
function openInterviews() {
  return Object.values(space().sessions || {})
    .filter((r) => r.status === 'open')
    .map((r) => {
      const count = ['D', 'O', 'R', 'A'].filter((k) => r.responses[k]?.text).length;
      const actions =
        who(r.id, '请同事补充') + (canEdit() ? small('resume-dora', '继续访谈', r.id, 'interview') : '');
      return line(
        'interview',
        r.responses.title?.text || r.subject,
        '访谈草稿 · ' + r.by + ' 发起 · 已答 ' + count + ' / 4 问',
        actions,
        'violet'
      );
    })
    .join('');
}
function reviewRows() {
  const all = Object.values(space().changes)
    .reverse()
    .sort((a, b) => (b.status === 'pending') - (a.status === 'pending'));
  return (
    all
      .map((c) =>
        line(
          c.interview ? 'interview' : names[c.after.kind],
          c.after.title,
          [c.removed ? '已移出当前定义' : c.interview ? 'DORA' : kindName(c.after.kind), c.by, date(c.time), c.via ? '经 DSH 提出' : '', c.why].filter(Boolean).join(' · '),
          pill(
            { merge: '已合入', return: '已退回', cancel: '已撤回', pending: '待复核' }[c.status],
            c.status === 'pending' ? 'amber' : c.status === 'merge' ? 'green' : 'gray'
          ) +
            link(
              'k-review',
              c.status === 'pending' ? '复核' : '查看',
              c.id
            ),
          tint(c.after.kind)
        )
      )
      .join('') || empty('还没有变更', '在已有定义上提出修改，或发起一次专家访谈。', 'edit')
  );
}
function definitionTools(modes = '') {
  const s = space(),
    step = s.gates.steps[2];
  if (step.view === 'preview')
    return `<div class="definition-tools">${modes}${pill((s.growth?.waiting?.length ? '待访谈' : '待生成') + (s.runtime && canEdit() ? ' · 可修订说明' : ' · 只读预览'), 'blue')}<div class="push"></div>
      ${s.runtime && s.gates.changes ? small('preview-reviews', '待复核 ' + s.gates.changes, '', 'eye') : ''}
      ${s.canConverse && s.growth?.waiting?.length
         ? small('workPane', '知识缺口', 'gaps', 'chat')
         : small('step', '回到工作台', 1, 'chat')}</div>`;
  const drafts = Object.values(s.sessions || {}).filter((r) => r.status === 'open').length;
  const archive = modes && U.s.archived;
  const sign = archive
    ? primary('map-current', '返回本版', U.gSelected, 'back')
    : step.done
      ? ''
      : s.gates.confirmable && canEdit()
        ? primary('k-confirm', '确认本版', '', 'check')
        : s.gates.pending && modes
          ? primary('k-tab', '核对候选 · ' + s.gates.pending, 'hints', 'book')
          : drafts || pending().length
            ? primary('k-tab', '查看待办 · ' + (drafts + pending().length), 'changes', 'eye')
            : s.publication && !s.publication.confirmed && B.tab !== 'delivery' && canEdit()
              ? primary('k-tab', '核对交付', 'delivery', 'ppt')
              : small('map-todo', '确认条件', '', 'check');
  const subnav = tabList()
    .map(
      ([key, label, count]) =>
        `<button data-act="k-tab" data-arg="${key}" aria-pressed="${B.tab === key}">${label}${count ? `<i>${count}</i>` : ''}</button>`
    )
    .join('');
  return `<div class="definition-tools">
   ${modes || btn('map-show', '本体图谱', 'graph', 'slim')}
   <div class="subnav">${subnav}</div>
   <div class="push"></div>
   <div class="map-actions">
    ${archive ? pill('旧版试做 · v' + U.s.version + ' · 只读', 'amber') : `${modes && canEdit() ? ico('map-add', 'add', '新增定义') : ''}${step.done ? (s.mode === 'grow' ? pill('学习候选', 'blue') : pill('已确认', 'green')) : ''}${ico('map-todo', 'guide', '本体核对清单')}`}
    ${sign}
   </div></div>`;
}
export function mountKnowledge() {
  return mountGraph(definitionTools);
}
function mapTodo() {
  const s = space(),
    r = s.gates.steps[2],
    stale = Object.entries(s.impacts || {}).filter(([, m]) => !m.why);
  modal(
    '本体核对清单',
    notice(
      r.done
        ? s.mode === 'grow'
          ? '候选已生成，仍需试做、独立验证和审核。'
          : '本版已确认。'
        : r.missing.join('。'),
      r.done ? 'green' : 'blue'
    ) +
      (s.publication
        ? line(
            'ppt',
            '交付定义',
            s.publication.confirmed ? '已确认' : '待核对版本和样式',
            small('k-tab', '核对交付', 'delivery')
          )
        : '') +
      (s.mode !== 'grow' || hints().length ? line('book', '学习候选', s.gates.pending + ' 条待核对', small('k-tab', '查阅', 'hints')) : '') +
      line(
        'graph',
        '定义与来源',
        '已核对 ' +
          Object.keys(s.itemChecks || {}).length +
          (s.mode === 'grow'
            ? ' 项。单项标记用于分工，发布以独立验证和审核为准。'
            : ' 项。单项标记用于分工，整版确认需单独完成。'),
        small('k-tab', '定义清单', 'definition')
      ) +
      stale
        .map(([key, d]) =>
          line('alert', s.items[key].title, d.message || d.doc + ' 的依据已撤下', link('k-item', '复核影响', key), 'amber')
        )
        .join('') +
      openInterviews() +
      (s.evolution ? line('graph','本体演进',s.evolution.proposals.filter(p=>p.status==='pending').length+' 组待复核',
        small('library','查看提案')) : '') +
      line('eye', '待复核的修改', s.gates.changes + ' 项', small('k-tab', '查看修改', 'changes')) +
      (s.selectable && canEdit() && (B.index.offerings.length > 1 || publishedSets())
        ? link('reselect', '重选交付组件')
        : '') +
      (canEdit() && !r.done && s.gates.confirmable ? primary('k-confirm', '确认本版', '', 'check') : '')
  );
}
function afterChange() {
  return B.step === 2 && B.tab === 'map' ? B.go(2, true) : tab('changes');
}
function issueOnMap() {
  const issue = space().issues[B.mapIssue];
  return B.step === 2 && B.tab === 'map' && issue && issue.status !== 'closed' ? B.mapIssue : '';
}

const availableSets = (kind) =>
  B.index.releases.filter((r) => r.ontology && r.component === kind && r.team === space().team);
function publishedSets() {
  return B.index.offerings
    .flatMap((a) =>
      availableSets(a.id).map((r) =>
        line(
          'stack',
          r.name + ' · Agent v' + r.version,
          pinText(r.ontology),
          btn('reference-set', '引用此版本', 'link', 'slim', r.id + '|' + r.version)
        )
      )
    )
    .join('');
}
function referenceSet(arg) {
  const [id, version] = arg.split('|');
  const r = B.index.releases.find((x) => x.id === id && x.version === version);
  if (!r) return;
  modal(
    '引用本体版本',
    notice(
      '选用以下模块和计算选项。业务问题、决策、判断逻辑和交付定义由当前 Agent 单独核对，不会带入其他项目资料。'
    ) +
      `<h3>${e(r.name)} · v${e(version)}</h3><p>${e(pinText(r.ontology))}</p>
  <p>引用后仍需试做和独立验收。修改模块将在发布时另存新版本。</p>
  <div class="actions end">${btn('close', '取消')}${btn('reference-apply', '引用并核对', 'check', 'primary', arg)}</div>`
  );
}
export function knowledge() {
  const s = space(),
    g = s.gates;
  if (!s.connector && s.mode === 'grow')
    return notice('请先用历史交付完成一次试做。') + primary('step', '学习与试做', 1);
  if (!s.connector)
    return `<section class="card pad">${title('学习得到 ' + hints().length + ' 条候选', '先选用已接入的取数、计算和交付组件。系统会把组件自带定义与本次学习候选分开展示。')}
 ${B.index.offerings.map((a) => line('stack', a.label + ' · v' + a.version, a.description, canEdit() ? primary('connect', '选择组件', a.id, 'add') : '')).join('') || notice('宿主尚未注册可用的交付组件，请联系部署人员。', 'amber')}
 ${canEdit() && publishedSets() ? `<h4>复用已发布 Agent 的本体</h4>${publishedSets()}` : ''}
 <h4>来自资料的候选</h4>${hints()
   .map((h) => line(names[h.kind], h.title, cut(h.body, 95), pill(kindName(h.kind), tint(h.kind))))
   .join('')}</section>`;
  if (B.tab === 'map')
    return `<section id="builder-graph" class="v-graph" aria-label="本体图谱"><div class="loading">正在加载本版定义…</div></section>`;
  if (B.tab === 'delivery' && s.publication) return definitionTools() + delivery();
  const stale = Object.entries(s.impacts || {}).filter(([, i]) => !i.why);
  return `${definitionTools()}<section class="card work-card">
  ${stale.map(([key, d]) => line('alert', s.items[key].title, d.message || d.doc + ' 的依据已撤下', link('k-item', '复核影响', key), 'amber')).join('')}
  <div class="work-body">${B.tab === 'definition' ? definitions() : B.tab === 'changes' ? openInterviews() + reviewRows() : candidates()}</div>
  <div class="work-foot">${g.steps[2].done ? (s.mode === 'grow' ? pill('学习候选', 'blue') : pill('定义已确认', 'green')) : `<span>${e(g.steps[2].missing[0])}</span>`} ${link('map-show', '回到本体图谱', '', 'graph')}</div></section>`;
}

const typeOptions = [
  ['string', '文本'],
  ['integer', '整数'],
  ['number', '数值'],
  ['boolean', '是或否'],
  ['array', '列表'],
  ['object', '对象'],
];
const dataType = (k) => Object.fromEntries(typeOptions)[k] || k;
function propRow(p = {}) {
  const locked = p.key && !p.key.startsWith('field-');
  return `<div class="prop-edit" data-key="${e(p.key || '')}">
 ${
   input('propLabel', '属性名', p.label, '属性名称', 'required maxlength="100"') +
   select('propType', '类型', typeOptions, p.type || 'string', locked ? 'disabled' : 'required') +
   input('propUnit', '单位', p.unit, '可选', locked ? 'readonly' : 'maxlength="40"') +
   input('propDesc', '说明', p.description, '含义和例外', 'maxlength="320"')
 }
 ${locked ? ic('lock', 15) : ico('prop-remove', 'trash', '移除属性')}</div>`;
}
const objectsSelect = (key, label, current) =>
  select(key, label, [['', '选择对象或决策'], ...targets()], current);
function relatedIssue(current) {
  const issues = Object.values(space().issues).filter((i) => i.status !== 'closed');
  return issues.length
    ? select(
        'issue',
        '关联待解决问题',
        [['', '本次与现有问题无关'], ...issues.map((i) => [i.id, i.label + ' · ' + cut(i.why, 58)])],
        current || '',
        ''
      )
    : '';
}
function fields(kind, r = {}) {
  if (kind === 'option')
    return (
      notice(r.body, 'amber', 'fn') +
      select('value', '登记的计算方式', r.options, r.value) +
      notice('选项会改变实际计算。复核合入后必须重新试做。')
    );
  const t = kind === 'question' ? '业务问题' : kind === 'function' ? '规则名称' : '名称';
  const l =
    {
      question: '验收条件',
      decision: '判断依据与例外',
      guidance: '适用边界和例外',
      relation: '关系说明',
      dependency: '依赖说明',
      action: '动作目的及影响',
      function: '规则逻辑、适用条件与例外',
    }[kind] || '业务含义';
  const isObj = ['object', 'decision'].includes(kind);
  const target =
    kind === 'relation'
      ? '终点对象'
      : kind === 'dependency'
        ? '关联对象或决策'
        : '适用对象或决策';
  const endpoints =
    kind === 'relation'
      ? (key, label, selected) =>
          select(
            key,
            label,
            objects()
              .filter((o) => o.kind === 'object')
              .map((o) => [o.key, o.title]),
            selected
          )
      : objectsSelect;
  return (
    input('title', t, r.title, '用专家熟悉的名称', 'required maxlength="180"') +
    (kind === 'function' && !r.id
      ? select(
          'functionKind',
          '规则用途',
          [
            ['logic', '判断'],
            ['check', '校验'],
            ['calculation', '计算'],
          ],
          r.functionKind || 'logic'
        )
      : '') +
    (kind === 'relation' ? hidden('objectLink', 'yes') : '') +
    (['relation', 'dependency'].includes(kind)
      ? endpoints('start', kind === 'relation' ? '起点对象' : '起点对象或决策', r.start) +
        select(
          'role',
          '用途',
          [
            ['', kind === 'relation' ? '一般关系' : '关联决策'],
            ['input', '从关联对象读取输入'],
            ['output', '影响关联对象'],
            ['context', '背景条件'],
          ],
          r.role || '',
          ''
        )
      : '') +
    (isObj || kind === 'guidance' ? '' : kind === 'action' && r.target && !r.id
      ? hidden('target', r.target) + `<small>所属决策　${e(objectName(r.target))}</small>`
      : endpoints('target', target, r.target)) +
    area(
      'body',
      l,
      r.body,
      '只填写可复用的知识，项目特例留在证据里。',
      3,
      isObj || ['relation', 'dependency'].includes(kind) ? 'maxlength="5200"' : 'required maxlength="5200"'
    ) +
    (isObj
      ? (kind === 'decision'
          ? '<p>记录判断依据和要交付的结果。通过决策依赖关联输入与影响。</p>'
          : input(
              'identity',
              '怎样区分两个实例？',
              r.identity,
              '例如，项目范围和对象编号',
              'maxlength="280"'
            )) +
        `<div class="headrow"><h3>${kind === 'decision' ? '结果字段' : '属性'}</h3>${small('prop-add', kind === 'decision' ? '增加结果字段' : '增加属性', '', 'add')}</div><div id="prop-list">${(r.properties || []).map(propRow).join('')}</div><small>锁图标表示交付组件已绑定该字段的类型与单位。</small>`
      : '') +
    (kind === 'action' && !r.key ? input('output', '动作产出', '', '本次产生的结果名称') : '') +
    (kind === 'function' ? notice('定义需要经过验证后才能使用。', 'amber') : '')
  );
}
function editWording(r, issue) {
  const action = r.kind === 'action', logic = r.functionKind === 'logic', v = r.wording;
  const method = logic ? r : Object.values(space().items).find(item => item.wikiImpact?.item === r.id);
  modal(
    action ? '修改动作说明' : logic ? '修改处理逻辑' : '修改决策说明',
    form('edit', hidden('key', r.id) + hidden('editAs', 'wording') +
      (logic ? hidden('title', r.title) : input('title', action ? '动作名称' : '决策名称', v.title, '用业务中的说法', 'required maxlength="180"')) +
      (v.needsWording ? notice('旧说明中含有技术表达。本次提交将替换说明，原始版本会保留。', 'amber') : '') +
      (logic ? notice('说明判断的条件、例外和依据。改写的条款需重新核对输入、输出和来源。') : '') +
      area('body', action ? '什么时候做，做什么' : logic ? '处理逻辑' : '需要作出什么判断', v.description,
        '用自己的话说明条件、行动和例外。', 5, 'required maxlength="5200"') +
      (v.outputs?.length ? `<p class="act-impact">影响的内容　${e(v.outputs.join('、'))}</p>` : '') +
      relatedIssue(issue) + area('why', '修改依据', '', '说明依据或举一个实际例子。', 2, 'required maxlength="1200"') +
      '<small>复核后生效。关联对象和已有计算保持不变。</small>', '提交复核',
      method?.wikiImpact ? btn('k-terms', '只调整必查词', 'book', '', method.id) : ''), 'small-dialog');
}
function edit({ item, hint, issue, kind, target } = {}) {
  const r = space().items[item],
    h = hintBy(hint);
  if (r?.wording) return editWording(r, issue);
  kind = r?.kind || kind || h?.kind || 'object';
  const seed = r || { target, title: h?.title, body: h?.body, functionKind: h?.functionKind };
  const selectType = r
    ? hidden('kind', kind)
    : target ? hidden('kind', 'action') : select('kind', '定义类别', Object.entries(B.index.types).filter(([k]) => forExperts(k)), kind);
  modal(
    r ? '修改' + kindName(kind) : target ? '补充动作' : '提炼为可复用定义',
    form(
      'edit',
      hidden('key', item || '') +
        hidden('hint', hint || '') +
        (h ? `<details><summary>查看原始证据</summary>${evidence(h)}</details>` : '') +
        selectType +
        `<div id="entry-fields">${fields(kind, seed)}</div>` +
        relatedIssue(issue) +
        area(
          'why',
          '为什么需要这项修改？',
          '',
          '说明依据、影响和需要检查的例外。',
          2,
          'required maxlength="1200"'
        ),
      '提交复核',
      btn('close', '取消')
    ),
    'wide-dialog'
  );
}
function linkCandidate(key) {
  const h = hintBy(key);
  const items = cardTable().sort((a, b) => (b.kind === h.kind) - (a.kind === h.kind));
  const selectRows = items.map((r) => [r.id, kindName(r.kind) + '　·　' + r.title]);
  const id = h.resolution?.item || '';
  modal(
    '关联已有定义',
    form(
      'intention',
      hidden('op', 'resolve') +
        hidden('outcome', 'link') +
        hidden('key', h.id) +
        notice(h.body) +
        select('item', '这条证据说明哪项定义？', [['', '请选择核实过的定义'], ...selectRows], id) +
        `<div id="match">${id ? detail(space().items[id], true) : ''}</div>` +
        area(
          'why',
          '核对意见',
          h.resolution?.why,
          '说明适用范围和与已有定义的共同点。若定义不全，请另行修改。',
          2
        ),
      '保存证据关联'
    )
  );
}
function termEdits(terms, data) {
  return terms.map(({term:original}, i) => data['remove' + i] ? {original, remove:true} :
    {original, wording:data['wording' + i].trim(), term:data['term' + i].trim()});
}

function editTerms(key) {
  const r = space().items[key];
  modal('只调整必查词', form('editTerms', hidden('key', key) + notice('保留当前判断逻辑和取值字段。请核对规范中的实际用词。') +
    `<p class="prose">${e(r.wording.description)}</p>` + reviewTerms(r, true, true) +
    relatedIssue(issueOnMap()) + area('why', '修改依据', '', '说明调整前后查库范围的变化。', 2, 'required maxlength="1200"'),
    '提交复核', btn('close', '取消')), 'project-proof-dialog');
}

function reviewTerms(change, open, editingTerms = false) {
  const terms = change.wikiImpact?.terms;
  if (!terms?.length) return '';
  if (change.proposedTerms) return `<section class="wiki-needs"><h3>仅调整必查词</h3>
    <p>${e(change.after.wording.description)}</p>${change.proposedTerms.map((t, i) =>
      !t.remove && t.term === t.original && t.wording === terms[i].wording ? '' : `<p>
      ${e(terms[i].wording)} → 查“${e(t.original)}”　改为　${t.remove ? '移除必查词' : e(t.wording) + ' → 查“' + e(t.term) + '”'}
    </p>`).join('')}</section>`;
  if (!open) return (change.wikiTerms || []).map(t =>
    `<p>${t.remove ? '移除必查词 · ' + e(t.original) : '判断用语 · ' + e(t.wording) + '　查规范原词 · ' + e(t.term)}</p>`
  ).join('');
  const stale = terms.filter(t => t.stale).map(t => t.term);
  const fields = affected => terms.map((t, i) => t.stale !== affected ? '' : `<article>
    <div class="wiki-meta">${input('wording' + i, '判断用语', t.wording, '', 'maxlength="60"')}
      ${input('term' + i, '规范原词', t.term, '', 'maxlength="60"')}</div>
    ${check('remove' + i, '移除必查词“' + t.term + '”', false)}</article>`).join('');
  return `<section class="wiki-needs"><h3>核对必查词</h3>
    ${stale.length ? notice('修改后的判断已不含原用语，请核对 ' + stale.join('、'), 'amber') : ''}
    <small>填写修改后的判断用语和查库用的规范原词。移除不再通用的必查词时，请在处理说明中注明理由。</small>
    ${fields(true)}
    ${editingTerms ? fields(false) : terms.length > stale.length ? `<details><summary>未受影响的必查词 · ${terms.length - stale.length} 项</summary>
      ${fields(false)}</details>` : ''}</section>`;
}

async function review(key) {
  const proposal = space().changes[key]?.evolution;
  if (proposal) return B.handlers.evolutionDetail(proposal);
  const s = space(), c = s.changes[key];
  const replay = await replayPanel(c);
  if (s !== space()) return;
  const merges = !replay || !c.via || replay.ready;
  const isMe = c.by === mine(),
    open = c.status === 'pending' && canEdit();
  const h = hintBy(c.hint),
    issue = space().issues[c.issue];
  const changed = c.proposedTerms ? '' : `<div class="compare"><div><small>修改前</small>${c.before ? detail(c.before, true) : '<p>本版尚未定义</p>'}</div><div><small>提交内容</small>${detail(c.after, true)}</div></div>`;
  const reviewers = c.review
    ? notice(
        c.review.by + ' · ' + date(c.review.time) + '　' + c.review.why,
        c.status === 'merge' ? 'green' : 'amber'
      )
    : '';
  const button = open
    ? form(
        'review',
        hidden('key', key) +
          (merges ? reviewTerms(c, true) + (replay?.fields || '') : '') +
          area('why', '处理说明', '', '请核对证据、口径、例外与影响。', 2) +
          hidden('outcome', merges ? 'merge' : isMe ? 'cancel' : 'return'),
        merges ? '复核并合入' : isMe ? '撤回修改' : '退回修改',
        !merges ? '' : isMe
          ? '<button type="submit" value="cancel" class="btn">撤回修改</button>'
          : '<button type="submit" value="return" class="btn warn">退回修改</button>'
      )
    : '';
  modal(
    c.interview ? '复核 DORA 访谈' : '复核定义变更',
    `<div class="headrow"><b>${e(c.by)} · ${date(c.time)}</b>${c.interview?.simulation_only ? pill('模拟访谈', 'amber') : ''}</div>
 ${origin(c)}<p class="prose">${e(c.why)}</p>${issue ? notice('关联问题　' + issue.label + ' · ' + issue.why, 'amber') : ''}
 ${h ? evidence(h) : ''}${changed}${replay?.html || ''}${open ? '' : reviewTerms(c, false)}
 ${
   c.interview
     ? `<details><summary>访谈原答</summary>${Object.entries(c.interview.answers)
         .map(([k, v]) =>
           line('chat', k + ' · ' + (space().sessions?.[c.interview.session]?.responses[k]?.by || c.by), v)
         )
         .join('')}</details>`
     : ''
 }
 ${open && isMe && !c.via ? notice('这是你提交的修改。请核对依据后合入，也可以撤回或请其他开发者复核。') : ''}${reviewers + button}`,
    'wide-dialog'
  );
}
function doraHints(key) {
  const r = finder(key),
    links = relations(r);
  const list = (kind, role) =>
    links
      .filter(
        (t) =>
          (t.kind === kind || (kind === 'relation' && t.kind === 'dependency')) && (!role || t.role === role)
      )
      .map((t) => (['relation', 'dependency'].includes(t.kind) ? objectName(t.target) : t.title))
      .join('、');
  const notes = [
    list('question'),
    list('relation', 'input'),
    list('function'),
    list('relation', 'output') || list('action'),
  ];
  return `<div class="dora-refs">${['要回答', '读取', '核对', '影响'].map((label, i) => `<div><small>${label}</small><b>${e(notes[i] || '待补充')}</b></div>`).join('')}</div>`;
}
function dora(target = '', issue = '', session = '') {
  const record = space().sessions?.[session];
  const responses = record?.responses || {};
  const decisions = objects().filter((o) => o.kind === 'decision');
  if (!decisions.length) return edit({ kind: 'decision' });
  if (!record && space().runtime) return startDora(decisions.find(o => o.key === target)?.id || '', issue);
  if (!decisions.some((o) => o.key === target)) target = decisions[0].key;
  const problem = space().issues[issue];
  const rs = [
    ['D', '要做出哪个判断？', '哪些情形会改变结论？'],
    ['O', '要看哪些对象和证据？', '所用资料、字段、范围、单位和可信条件。'],
    ['R', '如何权衡，有哪些例外？', '对照正例和反例，说明信息缺失时如何处理。'],
    ['A', '判断会影响哪些输出或动作？', '指出受影响的交付内容、下游工作或需要的补证。'],
  ];
  modal(
    'DORA 专家访谈',
    form(
      'interview',
      hidden('session', session) +
        (space().lab ? notice('本次记录会标为模拟访谈，只用于演练。', 'amber', 'interview') : '') +
        (problem ? notice(problem.label + ' · ' + problem.why) : '') +
        (record
          ? hidden('doraTarget', record.target) +
            notice(record.by + ' 发起 · ' + record.subject + '。只改你负责的问题，其他答复会保留。')
          : select(
              'doraTarget',
              '需要厘清的决策',
              decisions.map((o) => [o.key, o.title]),
              target
            )) +
        `<div id="dora-map">${doraHints(target)}</div>` +
        input(
          'title',
          '经验主题',
          responses.title?.text,
          '例如，核对这项判断的适用范围',
          'required maxlength="110"'
        ) +
        rs
          .map(
            ([k, l, p], i) =>
              `<div class="dora-answer"><i>${k}</i>${area(k, l + (responses[k]?.by ? '　·　' + responses[k].by + ' 已答' : ''), responses[k]?.text, p, 2, 'required maxlength="' + (i ? 1000 : 300) + '"')}</div>`
          )
          .join('') +
        area(
          'accept',
          '怎样算判断完成？',
          responses.accept?.text,
          '描述可观察、可复核的结果。',
          2,
          'required maxlength="360"'
        ) +
        (record ? hidden('issue', record.issue) : relatedIssue(issue)) +
        area('why', '建议采纳的依据', responses.why?.text, '说明资料依据或经验范围，不写入原项目答案。', 2),
      '提交访谈供复核',
      (record?.by === mine() ? btn('discard-dora', '结束访谈', '', 'warn', session) : '') +
        '<button class="btn" type="submit" formnovalidate value="draft">保存草稿</button>'
    ),
    'wide-dialog'
  );
}
function confirm() {
  const items = cardTable();
  modal(
    '确认本版业务理解',
    form(
      'intention',
      hidden('op', 'confirm') +
        notice('此确认用于发布复核。后续变更会触发重新核对。') +
        (space().publication
          ? line(
              'ppt',
              '交付定义',
              Object.values(space().publication.catalog.variants)
                .map((v) => v.name + ' ' + v.pages.length + ' 页')
                .join('、')
            )
          : '') +
        items
          .filter((r) => ['question', 'option'].includes(r.kind))
          .map((r) => line(names[r.kind], r.title, r.kind === 'option' ? choiceText(r) : r.body))
          .join('') +
        `<small>${e(
          kinds()
            .map((k) => kindName(k) + ' ' + items.filter((r) => r.kind === k).length)
            .join('　')
        )}</small>` +
        check('checked', '已核对全部定义、引用证据、适用范围和组件实际可执行的能力。') +
        area('why', '确认依据', '', '说明适用条件、已核实的规则，以及需要在试做中验证的内容。', 3),
      '确认业务定义'
    )
  );
}
function tab(name, focus = '') {
  B.mapIssue = '';
  B.tab = name;
  B.focus = focus;
  B.listFilter = 'all';
  B.query = '';
  return B.go(2, true);
}
export const editItem = (item, issue) => edit({ item, issue });
export const startInterview = (target, issue) => dora(target, issue);
handlers({
  reselect: () =>
    modal(
      '重选交付组件',
      notice(
        '更换后使用另一套初始定义，已登记的资料和学习记录保留。开始关联证据或提出修改后将锁定组件。',
        'amber'
      ) +
        B.index.offerings
          .filter((a) => a.id !== space().connector.id || space().ontologySource)
          .map((a) => line('stack', a.label, a.description, btn('connect', '换用此组件', 'swap', '', a.id)))
          .join('') +
        publishedSets()
    ),
  'reference-set': referenceSet,
  'reference-apply': (arg) => {
    const [id, version] = arg.split('|');
    const r = B.index.releases.find((x) => x.id === id && x.version === version);
    return update('connect', { kind: r.component, source: { id, version } }, () => toGraph());
  },
  connect: (key) => update('connect', { kind: key }, () => toGraph()),
  'map-add': () => edit({ issue: issueOnMap() }),
  'add-action': (target) => edit({ kind: 'action', target, issue: issueOnMap() }),
  'map-todo': mapTodo,
  'k-tab': (k) => tab(k),
  'k-item': (id) => tab('definition', id),
  'k-hint': (id) => tab('hints', id),
  'k-focus': (key) => {
    const box = $('.browse-list'),
      scroll = box?.scrollTop || 0;
    B.focus = key;
    if (B.tab === 'hints') $('.work-body').innerHTML = candidates();
    else $('#def-list').innerHTML = browserBody();
    if ($('.browse-list')) $('.browse-list').scrollTop = scroll;
  },
  'k-link': linkCandidate,
  'k-skip': (key) =>
    reason(
      'resolve',
      '仅保留在证据记录',
      '保留证据，不纳入定义',
      { key, outcome: 'skip' },
      notice(hintBy(key).title),
      '例如，仅适用于某个项目，或当前交付范围不采用。'
    ),
  'k-impact': (key) =>
    reason(
      'impact',
      '复核变更影响',
      '记录复核意见',
      { key },
      notice(space().impacts?.[key]?.message || space().items[key].title),
      '核对当前依据是否足够，必要时先提出修改。'
    ),
  'k-adopt': (hint) => edit({ hint }),
  'k-edit': (item) => edit({ item, issue: issueOnMap() }),
  'k-terms': editTerms,
  'k-new': () => edit(),
  'prop-add': () => $('#prop-list').insertAdjacentHTML('beforeend', propRow()),
  'prop-remove': (_, el) => el.closest('.prop-edit').remove(),
  'resume-dora': (id) => {
    const r = space().sessions[id];
    dora(r.target, r.issue, id);
  },
  'discard-dora': (key) =>
    reason(
      'discardInterview',
      '结束未提交的访谈',
      '确认结束',
      { key },
      notice('答复将归档，不会生成本版规则定义。', 'amber')
    ),
  'preview-reviews': () => modal('复核修改', reviewRows()),
  'k-review': review,
  'k-confirm': confirm,
  dora: (key) => dora(key, issueOnMap()),
});
forms({
  editTerms: data => update('change', {
    editAs:'wikiTerms', key:data.key, why:data.why, issue:data.issue,
    wikiTerms:termEdits(space().items[data.key].wikiImpact.terms, data),
  }, afterChange),
  edit: async (data) => {
    if (data.editAs === 'wording') return update('change', data, afterChange);
    data.properties = $$('.prop-edit').map((row) => ({
      key: row.dataset.key,
      label: $('[name=propLabel]', row).value,
      type: $('[name=propType]', row).value,
      unit: $('[name=propUnit]', row).value,
      description: $('[name=propDesc]', row).value,
    }));
    return update('change', data, afterChange);
  },
  interview: ({ doraTarget, session, issue, ...data }, _, submitter) => {
    if (submitter?.value === 'draft') {
      const prior = space().sessions?.[session]?.responses || {};
      const fields = Object.fromEntries(
        Object.entries(data).filter(([k, v]) => (prior[k]?.text || '') !== v.trim())
      );
      return update('saveInterview', { target: doraTarget, key: session, issue, fields }, afterChange);
    }
    return update('interview', { target: doraTarget, session, issue, ...data }, afterChange);
  },
  review: (data, _, submitter) => {
    const {key, why} = data, outcome = submitter?.value || data.outcome;
    const payload = {key, why, outcome, ...(outcome === 'merge' && data.replay ? {replay:data.replay,
      ...(data.acceptRegressions ? {acceptRegressions:true, regressionWhy:data.regressionWhy} : {})} : {})};
    const change = space().changes[key], terms = change.wikiImpact?.terms;
    if (outcome === 'merge' && terms && !change.proposedTerms) payload.wikiTerms = termEdits(terms, data);
    return update('review', payload, afterChange);
  },
});
watch({
  filter: (el) => {
    B.listFilter = el.value;
    $('#def-list').innerHTML = browserBody();
  },
  kind: (el) => {
    if ($('#entry-fields')) {
      const f = el.form;
      const seed = {
        title: f.elements.namedItem('title')?.value,
        body: f.elements.namedItem('body')?.value,
      };
      $('#entry-fields').innerHTML = fields(el.value, seed);
    }
  },
  item: (el) => {
    if ($('#match')) $('#match').innerHTML = el.value ? detail(space().items[el.value], true) : '';
  },
  doraTarget: (el) => ($('#dora-map').innerHTML = doraHints(el.value)),
});
document.addEventListener('input', (ev) => {
  if (ev.target.id === 'query') {
    B.query = ev.target.value;
    $('#def-list').innerHTML = browserBody();
  }
});
