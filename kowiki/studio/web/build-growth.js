import { wikiPanel } from './knowledge-center.js';
import { talkButton } from './talk.js';
import { ontologyPanel } from './ontology-reference.js';
import { correctionPanel } from './correction-view.js';
import { consent, coverage, monitor, showFindings } from './study-progress.js';
import { inboxButton, openStudyInbox, studyHistory } from './study-inbox.js';
import {
  B,
  e,
  btn,
  ic,
  pill,
  primary,
  small,
  link,
  notice,
  form,
  input,
  area,
  check,
  select,
  hidden,
  modal,
  close,
  space,
  canEdit,
  handlers,
  forms,
  progress,
  current,
  fetchData,
  watch,
  send,
  update,
  toast,
} from './build-base.js';
import { outputFields, formatNames } from './adaptive.js';
import { documentRow } from './build-study.js';
import { capabilityInfo } from './requirements.js';
import { toGraph } from './build-graph.js';
import { readableSource, resumeFor } from './harness-interview.js';

const dimensions = { D: '决定什么', O: '核对哪些依据', R: '条件与例外', A: '影响和动作' };
const versions = {
  initial: '从初稿归纳',
  contrasted: '补入反例后',
  revised: '访谈后候选',
  reviewed: '补访后候选',
};

export function modePicker() {
  const idx = B.index;
  if (!idx.growthTeams?.length) return '';
  const options = [['grow', '从零学习 · dsh Flash']];
  if (idx.offerings.length) options.push(['component', '使用现有组件']);
  return (
    select('mode', '构建方式', options) + `<small>已开通模型的团队　${e(idx.growthTeams.join('、'))}</small>`
  );
}

export function growthContract() {
  const s = space(),
    c = s.contract;
  const editable = canEdit() && !s.growth;
  return `<section class="card pad growth"><div class="headrow"><h2>交付目标</h2>${pill(s.growth ? '学习已启动' : s.ontologyRef ? '引用 ' + s.ontologyRef.name + ' ' + s.ontologyRef.version : '零项预置业务定义', 'blue')}</div>

 ${
   editable
     ? form(
         'contract',
         area(
           'deliver',
           '交付目标',
           c.deliver,
           '写清输入、接收人和要交付的结果',
           4,
           'required maxlength="800"'
         ) +
           outputFields(s.outputPolicy) +
           `<details><summary>补充使用范围和验收要求</summary>${input('users', '使用者', c.users, '业务评审人', 'maxlength="800"')}${area('criteria', '验收要求', c.criteria, '关键结论可追溯，缺失和冲突显式保留', 2, 'maxlength="800"')}${area('boundary', '使用边界', c.boundary, '仅生成待复核的交付稿', 2, 'maxlength="800"')}</details>`,
         '保存交付目标'
       )
     : `<h3>${e(c.deliver || '等待填写')}</h3><p>${e(c.criteria || '')}</p><small>${e(c.boundary || '')}</small>${canEdit() && s.growth ? form('adaptiveSettings', outputFields(s.outputPolicy, s.growth.deliveryExamples) + '<small>更改表达要求后保留已学的本体与规则，需要重新试做。</small>', '保存交付要求') : `<p>${e(formatNames(s.outputPolicy))}　${e(s.outputPolicy?.expression || '')}</p>${(s.outputPolicy?.units||[]).map(u=>`<p>${e(u.name)}　${e(u.purpose)}</p>`).join('')}`}`
 }</section>`;
}

function sources(s) {
  const add = canEdit() && !s.growth;
  const html = s.groups
    .map(
      (g) =>
        `<section class="growth-source"><b>${g.history ? '历史项目 · ' + e(g.case) : '通用资料'}</b>${!g.complete ? pill('资料未配齐', 'amber') : ''}${g.docs.map((k) => documentRow(s.docs[k], add)).join('')}</section>`
    )
    .join('');
  return `<div class="card pad"><div class="headrow"><h2>学习资料</h2>${pill(Object.keys(s.docs).filter((k) => s.groups.some((g) => g.docs.includes(k))).length + ' 份')}</div>
 ${!s.growth ? '<p>同一项目的输入资料和交付件共用项目编号。PPT 可作为项目输入，请按实际用途选择。专家要素表可以补充学习重点。验收对照请单独保留。</p>' : ''}
 ${add ? `<div class="actions">${primary('upload', '添加历史项目', 'past', 'add')}${small('upload', '专家要素表', 'elements', 'form')}${small('upload', '通用资料', 'guide', 'book')}${small('library', '团队资料库', '', 'project')}</div>` : ''}
 <details><summary>参考样式（选填）</summary><p>只取配色、字体和布局，样本里的内容不会用于判断。</p>
 ${
   Object.values(s.docs)
     .filter((d) => d.use === 'template')
     .map((d) => documentRow(d, canEdit()))
     .join('') || (canEdit() ? small('upload', '添加参考 PPT', 'template', 'upload') : '未指定')
 }</details>
 ${html}${s.conflicts
   .filter((c) => c.key && !c.resolution)
   .map((c) => small('editions', '说明资料版本', c.key, 'history'))
   .join('')}
 ${s.canResetGrowth && canEdit() ? link('restartGrowth', '更换目标或学习材料', '', 'refresh') : ''}</div>`;
}

function activity(s) {
  const g = s.growth;
  const items = Object.entries(g?.steps || {});
  const pending = new Set((g?.waiting || []).map(([key]) => key)).size;
  const status = pending ? '有 ' + pending + ' 项判断待澄清'
    : !g ? '从历史样例中学习' : g.next ? g.nextLabel || '可以继续学习' : '已生成本体候选';
  const run = !g?.next && g
    ? `<div class="growth-actions">${primary('growthMap', '查看本体图谱', '', 'graph')}${s.canConverse ? btn('hWork','开始试做','ppt') : btn('step', s.attempts.length ? '查看试做稿' : '生成试做稿', 'ppt', '', 3)}</div>`
    : !pending && canEdit() && s.groups.some((group) => group.history)
      ? primary('askGrowth', !g ? '开始学习与试做' : g.next === 'improve' ? '生成补访后候选'
         : g.next === 'distill' ? '生成访谈后候选' : '继续学习', '', 'play') : '';
  return `<section class="card pad job-activity">
    <div class="job-kicker">${ic('spark', 16)} dsh Flash</div><h2>${e(status)}</h2>
    ${!g ? '<p>登记同一个项目的输入和交付件。学习中遇到影响结果的分歧，Agent 会在这里提问。</p>' : ''}
    ${run}
    ${(!g || g.next) && s.embeddedDsh && canEdit() ? `<div class="growth-actions">${talkButton('learning', '和 DSH 一起学')}</div>` : ''}
    ${inboxButton(s)}
    ${s.canConverse && pending ? `<div class="growth-actions">${primary('hWork','先试做','','ppt')}${btn('workPane','查看知识缺口','interview','','gaps')}</div>` : ''}
    ${s.gates.steps[2].view === 'preview' ? `${small('growthMap', '预览本体候选', '', 'graph')}
      <p>${s.runtime ? '选中决策或动作，即可直接访谈、修改说明并复核。' : '完成访谈并生成候选后，可在图谱中修改动作说明。'}</p>` : ''}
    ${items.length ? `<details><summary>处理记录 · ${g.done.length} 项已完成</summary>
      ${items.filter(([key]) => g.done.includes(key) || g.next === key).map(([key, name]) =>
        `<div class="job-event">${ic(g.done.includes(key) ? 'check' : 'time', 14)}${e(name)}</div>`).join('')}
    </details>` : ''}
  </section>`;
}

function decisionTitle(s, k) {
  return s.items['decision-business.' + k]?.title || k;
}
const rounds = (g) => [...(g.followUp?.sessions || []), ...(g.interview?.sessions || [])];
const canReply = (g, key) => canEdit() && g.waiting?.some(([decision]) => decision === key);

function readableLocation(s, text) {
  const names = Object.fromEntries(Object.entries(s.growth.references || {}).map(([ref, id]) => [ref, s.docs[id]?.name]));
  return readableSource(text, names);
}
const contextText = (s, text) => e(readableLocation(s, text));

function pendingEvidence(s, g) {
  const items = [...new Set([...(g.interview?.pending || []), ...(g.followUp?.pending || [])])];
  if (!items.length) return '';
  return `<details class="job-section job-evidence"><summary>待补依据 ${pill(items.length + ' 项', 'amber')}</summary>
    <div class="card pad"><small>这些内容需要原始资料或现场核实。仅有要素名称，无法确认项目事实。</small>
    <ol>${items.map(item => `<li>${contextText(s, item)}</li>`).join('')}</ol></div></details>`;
}

function sessions(s, g) {
  const sessions = rounds(g);
  if (!sessions.length) return '';
  return `<section class="card pad"><div class="headrow"><h2>专家访谈</h2>${pill(sessions.length + ' 项决策', 'blue')}</div>
 ${sessions
   .map((r) => {
     const waiting = canReply(g, r.decision);
     const answer = !waiting && g.answers?.filter((a) => a.decision === r.decision).at(-1);
     const focus = 'decision-business.' + r.decision;
     const resume = resumeFor(s.interviews, focus);
     const action = answer
       ? pill(answer.by + (answer.simulated ? ' · 模拟答复' : ' · 已答复')) +
         small('doraGrowth', answer.field === 'dialogue' ? '查看纪要' : '查看问答', r.decision, 'chat')
       : waiting && s.runtime
         ? !s.canConverse ? pill('待接通 dsh Flash', 'amber') : resume
           ? primary('hDoraRead', '继续访谈', resume.id, 'chat')
           : primary('hDoraStart', '发起访谈', focus, 'chat')
       : waiting
         ? primary('doraGrowth', '回答问题', r.decision, 'chat')
         : pill('待回答', 'amber');
     return `<div class="growth-talk"><div class="headrow"><h3>${g.followUp?.sessions.includes(r) ? '补访 · ' : ''}${e(decisionTitle(s, r.decision))}</h3><div class="actions">${s.connector ? link('growthMap', '查看决策', 'business.' + r.decision) : ''}${action}</div></div>
 ${s.canConverse && r.impact ? `<p class="gap-impact">${contextText(s, r.impact)}</p>` : ''}
 <details><summary>${s.canConverse ? '查看分歧与原始依据' : '分歧与影响'}</summary>
 <p>${contextText(s, r.case)}</p>${s.canConverse ? '' : `<small>${contextText(s, r.impact)}</small>`}</details></div>`;
   })
   .join('')}</section>`;
}

function history(s, g) {
  const counts = Object.entries(g.counts || {});
  const row = (label, body, note = '') =>
    `<div class="growth-entry"><b>${e(label)}</b><p>${e(body)}</p>${note ? `<small>${e(note)}</small>` : ''}</div>`;
  const more = (label, rows) =>
    rows?.length
      ? `<details><summary>${label}<span>${rows.length}</span></summary>${rows.join('')}</details>`
      : '';
  return `<section class="card pad growth-changes"><h2>从试做到候选</h2>
 ${s.evolution?.proposals.length ? link('library','核对本体演进提案 · '+s.evolution.proposals.length+' 组','','graph') : ''}
 ${counts.length ? `<table><thead><tr><th>候选</th><th>对象</th><th>对象属性</th><th>关系</th><th>决策</th><th>规则</th><th>动作</th></tr></thead><tbody>${counts.map(([v, x]) => `<tr><td>${versions[v]}</td>${['objects', 'properties', 'relations', 'decisions', 'functions', 'actions'].map((k) => `<td>${k === 'functions' ? (x.functions || 0) + (x.methods || 0) : (x[k] ?? '—')}</td>`).join('')}</tr>`).join('')}</tbody></table>` : ''}
 ${more(
   '试做复盘',
   g.followUp?.gaps?.map((r) => row(r.miss, r.cause, r.check))
 )}
 ${more(
   '访谈带来的修改',
   g.changes?.patches.map((r) => row(decisionTitle(s, r.id), r.change))
 )}
 ${more(
   '尚需核实',
   g.changes?.unresolved?.map((t) => row('待核', t))
 )}
 ${more(
   '自动识别的交付要求',
   g.tasks.map((r) => row(r.title, r.acceptance))
 )}
 ${more(
   '无本体时的首稿',
   g.attempt?.sections.map((r) => row(r.scope, r.draft))
 )}
 ${more(
   '与原件的差异',
   g.contrasts?.map((r) => row(r.sources.join(' · '), r.difference, r.next))
 )}
 ${more(
   '相似案例中的反例',
   g.families?.flatMap((f) => f.exceptions.map((v) => row(f.pattern, v)))
 )}
 ${more(
   '判断依据',
   Object.entries(g.evidence || {}).map(([key, refs]) =>
     row(decisionTitle(s, key.slice(9)), refs.map((r) => r.source + '　' + r.quote).join('　'))
   )
 )}
 </section>`;
}

function enableTools(s) {
  const pins = s.capabilityPins || {},
    offered = s.capabilityOffers || [];
  const selected = Object.keys(pins);
  const all = [...new Set([...selected, ...offered.map((c) => c.capability)])];
  if (!all.length) return '';
  return `<section class="card pad"><h3>交付成果与工具 · ${selected.length} 项已关联</h3>
 <p>企业已登记的能力可按需关联。选定版本后，每个新项目仍须按实际权限取数和复核。</p>
 ${all
   .map((key) => {
     const spec = offered.find((x) => x.capability === key),
       p = pins[key],
       c = spec?.mappings?.find((x) => x.pin === p?.pin) || spec;
     return `<details class="kw-group"><summary>${e(c?.result || p.result)}　${p ? pill(c?.pin === p.pin ? '已关联' : '需重新核对', c?.pin === p.pin ? 'green' : 'amber') : pill('未关联')}</summary>
   ${c ? capabilityInfo(c) : notice('原实现不可用，原项目仍保留已采用记录。', 'amber')}
   ${
     p
       ? `<p>${e(s.items['question-' + p.question]?.title || p.question)}　·　${e(s.items['object-' + p.object]?.title || p.object)}</p>
   <p>${e(p.reason)}</p>`
       : ''
   }
   ${canEdit() ? `<div class="actions">${c ? small('work-bind', '核对并关联', key, 'link') : ''}${p ? link('work-unbind', '移除关联', key) : ''}</div>` : ''}
   </details>`;
   })
   .join('')}</section>`;
}
function samples({ card, projects, total, hasIdentities }) {
  return (
    capabilityInfo(card) +
    notice(
      hasIdentities
        ? '在 ' +
            total +
            ' 个历史项目中，' +
            projects.length +
            ' 个项目找到唯一的工作表和所需列。新项目将按列名重新定位。'
        : '没有匹配全套字段与标识的历史输入，请核对来源或选择其他映射。',
      hasIdentities ? 'blue' : 'amber'
    ) +
    projects
      .map(
        (p, n) => `<details ${n === 0 ? 'open' : ''}><summary>${e(p.case)} · ${p.identities} 个标识</summary>
 <p>缺少标识 ${p.missing} 行，${p.multiple} 个标识对应多行。${p.ambiguous ? '多行标识需先消除歧义。' : ''}</p>
 <small>首个可识别标识的记录</small>${Object.entries(p.sample)
   .map(([k, v]) => '<p>' + e(v.address + '　' + k + '　' + (v.value ?? '缺失')) + '</p>')
   .join('')}</details>`
      )
      .join('')
  );
}
async function pickTool(key) {
  const s = space(),
    card = s.capabilityOffers.find((x) => x.capability === key),
    p = s.capabilityPins?.[key];
  const choices = card.mappings || [card];
  const c = choices.find((x) => x.pin === p?.pin) || choices[0];
  const sample = await fetchData('sourceOptions', { key, pin: c.pin });
  const list = (kind) => [
    ['', '请选择'],
    ...Object.values(s.items)
      .filter((x) => x.kind === kind)
      .map((x) => [x.id, x.title]),
  ];
  modal(
    '核对交付成果 · ' + c.result,
    form(
      'work-binding',
      hidden('key', key) +
        (choices.length === 1
          ? hidden('pin', c.pin)
          : select(
              'sourceVariant',
              '选择已登记的输入格式',
              choices.map((x, i) => [
                x.pin,
                i + 1 + ' · ' + x.source.sheet + ' · ' + Object.values(x.source.identity).join(' / '),
              ]),
              c.pin
            )) +
        '<div class="kw-prereq" data-samples>' +
        samples(sample) +
        '</div>' +
        select('question', '解决哪项交付要求', list('question'), p ? 'question-' + p.question : '') +
        select('object', '对应哪个对象', list('object'), p ? 'object-' + p.object : '') +
        input('why', '适用依据和边界', p?.reason || '', '哪些情况可直接使用，哪些还需判断') +
        check('confirmed', '已检查标识、来源字段、单位和返回类型。更改后需重新试做和验收。'),
      '保存关联'
    )
  );
}

function historyPreview(g) {
  if (!g?.previews) return '';
  const hint = notice(
    '历史资料较长，部分步骤使用了抽样原文。请核对未覆盖的例外，不能依据样本认定全量。',
    'amber'
  );
  const sections = Object.entries(g.previews).map(([step, report]) => {
    const rows = report.sources.map(
      (r) => `<p>${e(r.source)}　${e(r.sampled)} / ${e(r.visible)} 处，节选 ${e(r.shortened)} 处</p>`
    );
    return `<h4>${e(step === 'references' ? '通用资料' : g.steps[step] || step)}</h4>${rows.join('')}`;
  });
  return hint + `<details><summary>查看各步骤的抽样范围</summary>${sections.join('')}</details>`;
}

async function compareRecords() {
  const s = space();
  const info = await send({op:'recordSpec',id:s.id,rev:s.rev});
  const review = info.review;
  const changes = review.decisions.map(d => '<li>' + (d.pending ? '<b>待单独核实　</b>' : '') +
    e(d.title) + '　' + e(d.changed.length ? '已改动' + d.changed.join('、') : '保留原判断') + '</li>');
  modal('核对成品与学习快照', form('checkRecords',
    hidden('pin',info.pin) + hidden('revision',s.rev) +
    notice(e(info.notice)) + '<p>' + e(versions[info.version]) + ' · ' + e(info.pin.slice(0,12)) +
    '。只使用获准核对的材料。这次核对不调用模型，不写入学习记录。</p>' +
    '<details data-panel="record-method"><summary>查看本次核对使用的推导</summary>' +
    '<p>仅作试用。须另行确认适用范围、类别和数量边界。</p>' +
    (info.untested ? '<p>待单独核实的判断共 ' + e(info.untested) + ' 项。</p>' : '') +
    '<div style="white-space:pre-wrap;overflow-wrap:anywhere">' + e(info.method) + '</div></details>' +
    '<details data-panel="record-review"><summary>核对历史限制与修订范围</summary>' +
    '<p>' + e(review.notice) + '</p><ul>' + changes.join('') + '</ul>' +
    '<p>验收说明有 ' + e(review.acceptanceChanges) + ' 项改动。</p></details>' +
    area('source','项目输入 CSV，首行含标识列和字段名','',[info.key,...Object.keys(info.inputs)].join(','),4,'required') +
    area('delivery','成品 JSON，使用记录数组或含 rows 的对象','',
      '每行须含标识列 ' + info.key + ' 和待核对的各列',5,'required') +
    area('mapping','字段对应表，左边为复算列，右边为对应的成品列', JSON.stringify(info.mapping,null,2),'',4,'required'),
    '逐行核对'), 'wide-dialog');
}

async function showRecordCheck({pin,revision,source,delivery,mapping}) {
  const report = await send({op:'checkRecords',id:space().id,rev:Number(revision),pin,source,delivery,mapping});
  const differences = report.differences.map(row => '<article class="growth-talk"><b>' + e(row.key) + '</b>' +
    row.differences.map(d => '<p>' + e(d.column) + '　推导 ' + e(JSON.stringify(d.proposed)) +
      '　成品 ' + e(JSON.stringify(d.actual)) + '</p>').join('') + '</article>');
  const outside = report.unmatched.map(r => '<p>' + e(r.key) + '　需核实 ' + e(r.fields.join('、')) + '</p>');
  modal('学习快照核对结果', '<div data-panel="record-check"><p>共 ' + e(report.rows) + ' 行，一致 ' +
    e(report.matched) + ' 行，有差异 ' + e(report.different) + ' 行，未覆盖 ' + e(report.uncovered) + ' 行。</p>' +
    notice(e(report.notice)) +
    (report.pendingDecisions.length ? '<p>仍需单独核实的判断　' + e(report.pendingDecisions.join('、')) + '</p>' : '') +
    differences.join('') + outside.join('') +
    (report.uncheckedColumns.length ? '<p>未核对的列　' + e(report.uncheckedColumns.join('、')) + '</p>' : '') +
    '<p>学习快照　' + e(report.pin.slice(0,12)) + '</p></div>', 'wide-dialog');
}

function recordPanel(g) {
  if (!g?.recordLearning) return '';
  const rows = Object.entries(g.recordLearning).map(([version, r]) => {
    const match = r.applied
      ? `逐项吻合 ${e(r.matchedRows)} 行，共 ${e(r.matchedCells)} 个结果。`
      : `保留原判断。${e(r.reason)}`;
    const coverage = r.conditionRows
      ? `<p>${e(r.combinations)} 种逻辑组合已核对，整理成 ${e(r.conditionRows)} 行条件表。</p>`
      : '';
    const untested = r.untested
      ? `<p>另有 ${e(r.untested)} 项未形成可复测的判断，须单独核实。</p>`
      : '';
    const probes = r.probes
      ? `<p>只改变一项输入的 ${e(r.probes)} 种假想情况中，${e(r.changed)} 种推导结果有变化。</p>`
      : '';
    return `<article class="growth-talk"><h3>${e(versions[version])}</h3>
      <p>配对 ${e(r.pairedRows)} 行。${match}</p>
      ${r.columns?.length ? `<p>${e(r.columns.join('、'))}</p>` : ''}${coverage}${probes}${untested}</article>`;
  });
  return `<section class="card pad"><h2>历史结果复算</h2>${rows.join('')}
    <p>${e(Object.values(g.recordLearning)[0].notice)}</p>
    ${canEdit() && g.recordLearning[g.recordCheckVersion || g.version]?.applied
      ? small('compareRecords', '核对成品与学习快照', '', 'check') : ''}</section>`;
}

export function gaps() {
  const s = space(), g = s.growth;
  return `<div class="desk-gaps growth">
    <div class="headrow"><div><h2>知识缺口</h2><p>按影响选择议题，也可以先试做。现场缺值单独列在待补依据中。</p></div>
      ${primary('hDoraStart','主动访谈','','interview')}</div>
    ${s.assessmentQuestions?.length ? `<section class="card pad"><h2>评测发起的访谈</h2>
      ${s.assessmentQuestions.map(q => `<article class="growth-talk"><h3>${e(q.subject)}</h3><p>${e(q.question)}</p>
        <div class="actions">${primary('auditTalk','回应访谈', JSON.stringify([q.benchmark,q.index]),'chat')}
        ${link('benchmarkReport','查看评测',q.benchmark)}</div></article>`).join('')}</section>` : ''}
    ${inboxButton(s)}
    ${studyHistory(s)}
    ${g && rounds(g).length ? sessions(s,g) : s.assessmentQuestions?.length ? '' : notice('暂时没有推荐的访谈。可从任意决策或动作开始。')}
    ${recordPanel(g)}
    ${correctionPanel(s)}
    ${g ? pendingEvidence(s,g) : ''}
  </div>`;
}

export function learning() {
  const s = space(), g = s.growth;
  const active = g?.waiting?.length;
  const samples = g?.deliveryExamples?.filter(v => v.unit).length || 0;
  const details = (name, body, open = false) => body
    ? `<details class="job-section" ${open ? 'open' : ''}><summary>${e(name)}</summary>${body}</details>` : '';
  return `<div class="growth-grid growth">
    <section class="growth-content">
      ${s.simulationOnly ? notice(g?.answers?.some(a => a.simulated) ? '含模拟答复，只能用于试做。发布前需要真实专家评审。' : '当前为演练工作区，候选仅供试做。', 'amber') : ''}
      ${g && active && !s.canConverse ? sessions(s, g) : ''}
      ${g && !s.canConverse ? pendingEvidence(s, g) : ''}
      ${recordPanel(g)}
      ${correctionPanel(s)}
      ${ontologyPanel(s)}
      ${wikiPanel(s)}
      ${!g ? sources(s) : coverage(s,g)}
      ${samples && canEdit() ? `<div class="card pad headrow"><b>样例中有 ${samples} 项编排建议</b>${small('brief', '查看交付要求', '', 'form')}</div>` : ''}
      ${g ? details('历史资料与参考样式', sources(s)) : ''}
      ${g && !active && !s.canConverse ? details('访谈记录', sessions(s, g)) : ''}
      ${g ? details('试做和学习记录', historyPreview(g) + history(s, g)) : ''}
      ${enableTools(s)}
    </section>
    <aside class="job-side">${activity(s)}${studyHistory(s)}</aside>
  </div>`;
}

function askGrowth() {
  const s = space(), docs = s.groups.flatMap(group => group.docs.map(key => s.docs[key])).filter(Boolean);
  modal(
    '使用 dsh Flash',
    form(
      'continueGrowth',
      notice(`资料逐份通读，较长内容自动分块，最多 ${s.studyWorkers} 路并发。已校验的请求可以续用。${s.growth ? '' : '分歧留待访谈。'}`) +
        (!s.growth ? consent(s, docs) : '') +
        (s.studyPanel ? notice('将沿用本轮的片段阅读与提问试点。') :
          !s.growth ? check('studyPilot', '试用片段阅读与提问。已核实输入和参考资料的用途，允许只读查证项目输入，团队可查看片段、问题和核查依据。等待答复时继续学习其他资料。', false) : '') +
        check(
          'authorized',
          '允许模型读取本轮学习材料、输入和访谈答复。修订时将用合成输入分别回放两版判断。独立验收对照不会交给模型。'
        ),
      '开始处理'
    ),
    'small-dialog'
  );
}
async function continueGrowth({ authorized, allowImages, studyPilot }) {
  close();
  let panel;
  if (studyPilot || space().studyPanel) {
    panel = document.createElement('div');
    panel.className = 'ls-panel';
    document.querySelector('#progress').append(panel);
  }
  try {
    await advanceGrowth(authorized, allowImages, panel);
  } finally {
    panel?.remove();
  }
}
async function advanceGrowth(authorized, allowImages, panel) {
  for (let i = 0; i < 8; i++) {
    const s = space();
    progress((s.growth?.nextLabel || '从历史交付识别要求') + ' · 正在等待 dsh Flash，已完成的步骤会保留');
    const show = !s.growth || ['families','reconcile'].includes(s.growth.next);
    const stop = panel || show ? monitor(s.id, panel, show) : null;
    try {
      await send({ op: 'grow', id: s.id, rev: s.rev, authorized, allowImages, studyPilot: !!panel });
    } finally {
      stop?.();
    }
    await current();
    await B.go(1, true);
    const g = space().growth;
    if (!g?.next || g.waiting?.length) break;
  }
  toast(space().growth?.next ? '知识缺口已记录，可先试做或选择访谈。' : '候选已生成，可查阅图谱和试做');
}
function doraGrowth(key) {
  const s = space(),
    g = s.growth,
    row = rounds(g).find((r) => r.decision === key);
  const answers = g.answers?.filter((a) => a.decision === key) || [];
  if (!row || (!answers.length && !canReply(g, key))) return toast('访谈已变化，请读取新版', true);
  const questionContext = `<details class="interview-evidence"><summary>查看分歧与影响</summary>
    <p>${contextText(s, row.case)}</p><p>${contextText(s, row.impact)}</p></details>`;
  const note = answers.findLast(a => a.field === 'dialogue');
  if (note) return modal('访谈纪要 · ' + decisionTitle(s, key), questionContext +
    `<section class="di-saved"><b>${e(note.by)} · ${note.simulated ? '模拟答复' : '已确认'}</b><p>${e(note.answer)}</p>
    ${btn('hDoraLogs','访谈记录','history','slim','decision-business.' + key)}</section>`);
  if (row.focus && !answers.length) {
    return modal('登记已核对的访谈纪要', questionContext +
      form('replyGrowth', hidden('key', key) + hidden('revision', s.rev) +
        area('dialogue', readableLocation(s, row.focus), '', '填写专家核对的结论、例外和待补事项。', 5, 'required maxlength="4000"') +
        check('trialOnly','本条答复仅限本轮试验，不能据此发布。', false),
        '确认纪要并答复'));
  }
  const parts = Object.entries(dimensions)
    .map(([dim, label]) => {
      const a = answers.find((a) => a.field === dim);
      return `<section class="growth-prompt"><b>${dim}　${label}</b>${a ? `<p>${contextText(s, row.questions[dim])}</p><div>${e(a.answer)}</div><small>${e(a.by)} · ${a.simulated ? '模拟答复' : '已记录'}</small>` : area(dim, readableLocation(s, row.questions[dim]), '', '说明依据。不确定时写清需补取的资料。', 3, 'required maxlength="4000"')}</section>`;
    })
    .join('');
  modal(
    'DORA · ' + decisionTitle(s, key),
    questionContext +
      (answers.length
        ? parts
        : form(
            'replyGrowth',
            hidden('key', key) +
              hidden('revision', s.rev) +
              '<small>多人可以同时回答不同判断。同一判断的四项答复由一人提交，保存后无法覆盖。</small>' +
              parts + check('trialOnly','本条答复仅限本轮试验，不能据此发布。', false),
            '提交四项答复'
          ))
  );
}
handlers({
  compareRecords,
  studyFindings: showFindings,
  'work-bind': pickTool,
  'work-unbind': (key) =>
    modal(
      '移除成果关联',
      form(
        'work-unbind',
        hidden('key', key) + notice('本版将不再提供此能力，原项目与历史记录保持不变。'),
        '确认移除'
      ),
      'small-dialog'
    ),
  askGrowth,
  openStudyInbox,
  inspectTrial: () =>
    modal(
      '复盘试做稿',
      form(
        'reflectGrowth',
        notice(
          '将复查本次试做的选例、数量、条件与原件的差异。补访完成后产生新候选，旧稿保留。独立验收对照不参与。'
        ) + check('authorized', '允许将学习材料、试做稿和已提交的访谈答复交由配置的 dsh Flash 处理。'),
        '复盘并查找分歧'
      ),
      'small-dialog'
    ),
  doraGrowth,
  growthMap: (key) => toGraph(key || ''),
  restartGrowth: () =>
    modal(
      '重新学习',
      form(
        'resetGrowth',
        notice('清空本版学习进度和候选。历史修订仍保留，当前上传材料可重新选择。', 'amber') +
          input('why', '重新学习的原因'),
        '重新开始'
      ),
      'small-dialog'
    ),
});
watch({
  sourceVariant: async (el) => {
    const pin = el.value,
      f = el.form,
      key = f.elements.key.value;
    f.elements.confirmed.checked = false;
    const node = f.querySelector('[data-samples]');
    node.innerHTML = notice('正在核对各项目中的表头与样本…');
    const submit = f.querySelector('[type=submit]');
    submit.disabled = true;
    try {
      const res = await fetchData('sourceOptions', { key, pin });
      if (el.isConnected && el.value === pin) {
        node.innerHTML = samples(res);
        submit.disabled = false;
      }
    } catch (err) {
      if (el.isConnected && el.value === pin) node.innerHTML = notice(err.message, 'amber');
    }
  },
});
forms({
  checkRecords: showRecordCheck,
  'work-binding': ({ sourceVariant, pin, ...v }) =>
    update('bindCapability', { ...v, pin: sourceVariant || pin }),
  'work-unbind': (v) => update('bindCapability', { ...v, remove: true }),
  continueGrowth,
  reflectGrowth: (v) => update('reflectGrowth', v, () => B.go(1)),
  replyGrowth: ({ key, revision, trialOnly, ...fields }) => update('replyGrowth', { key, rev: Number(revision), fields, trialOnly }),
  resetGrowth: (v) => update('resetGrowth', v),
});
