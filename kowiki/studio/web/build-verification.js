import { sectionLink } from './layer-review.js';
import { trialRun } from './run-details.js';
import { scopePanel, scopeAnswers } from './wiki-scope.js';
import { businessView } from './business-view.js';
import { scorecard } from './capability.js';
import { reviewOptions, selectedPercent } from './ui.js';
import { request } from './session.js';
import { dimensions, visualPanel, mountViewer, modeName, visionConsent } from './visual-quality.js';
import { additionalFormats, outputData, requestField, formatNames } from './adaptive.js';
import { caseReview, caseResult, sourceReview, exampleUsage } from './requirements.js';
import {
  B,
  $,
  e,
  ic,
  btn,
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
  latest,
  handlers,
  forms,
  watch,
  fetchData,
  send,
  update,
  reason,
  progress,
} from './build-base.js';
import './build-criteria.js';
import './build-acceptance.js';
import { comparison, pageMark, changesOn } from './build-recheck.js';
import { onTrace, runViewer } from './run-lineage.js';
import { docList } from './build-study.js';
import { toGraph } from './build-graph.js';
import { editItem, startInterview } from './build-knowledge.js';

const verdicts = { pass: '通过', incomplete: '覆盖不足', blocked: '关键项阻断', failed: '未达标' };
const v = (x) => (x == null ? '待核' : typeof x === 'boolean' ? (x ? '是' : '否') : String(x));
const documents = (use) => Object.values(space().docs).filter((d) => d.use === use);
const getTrial = () => space().attempts.find((t) => t.id === B.selected) || latest();
const edition = (t) =>
  t?.presentations?.some((v) => v.id === B.trialEdition) ? B.trialEdition : t?.variant || '';
const seen = () => B.trial?.id === getTrial()?.id && B.trial?.edition === edition(getTrial());
const currentTrial = () => space().gates.trial === getTrial()?.id;
const ok = (t) => t?.replayPassed;
const ready = () => canEdit() && space().gates.canRunTrial;
const scores = (t) =>
  t.checks
    .map((c) =>
      line(
        c.passed ? 'check' : 'alert',
        c.label,
        c.reason,
        pill(c.passed ? '通过' : '失败', c.passed ? 'green' : 'red'),
        c.passed ? 'green' : 'red'
      )
    )
    .join('');
function trialInput() {
  const s = space(),
    rows = documents(s.trialSources.use),
    growth = s.mode === 'grow',
    fallback = s.trialSources.history,
    scope = s.intake?.[0]?.scope || '范围编号';
  const choice =
    s.trialSources.chooseCase
      ? select(
          'historicalCase',
          '选择试做项目',
          [['', '请选择'], ...s.trialSources.cases.map((c) => [c, c])],
          latest()?.historicalCase || ''
        )
      : '';
  const summary = s.intake.map((r) => r.sheets.join('、')).join('、');
  if (growth)
    return `<div class="trial-input">${title(s.canConverse ? '按登记输入验证版本' : '生成完整试做稿', fallback ? '使用一个项目的历史输入，原交付件和访谈原文不会交给出稿模型。' : '可以选择文件或目录。试做输入只用于本次作业和复核，不加入学习资料。', canEdit() ? btn('upload', '选择其他输入', 'upload', '', 'trial') : '')}
  ${s.canConverse ? notice('将用登记的输入重新出稿并回放历史问题。输入、要求和结果对开发团队可见，成功后替换当前验证记录，需重新确认。', 'amber') : ''}
  ${docList([s.trialSources.use], canEdit() && !fallback)}
  ${s.simulationOnly ? notice('含模拟答复，仅可试做，发布已关闭。', 'amber') : ''}
  ${ready() ? form('trial', choice + input('scope', '交付范围', latest()?.scope || '当前输入覆盖的全部范围', '交付范围或场景') + requestField(latest()?.request) + additionalFormats(s.outputPolicy?.formats, latest()?.requestedFormats) + check('consent', '允许 dsh Flash 读取本次输入和候选定义。') +
    (s.runtime ? check('allowImages', '允许本次试做按需识别图片和扫描页', false) : '') +
    (s.runtime ? '<label class="tick"><input name="investigate" type="checkbox"><span>成稿后由 Agent 自主调查。可查同案历史原件、通用资料及本次输入，不读取独立验收答案。另计模型调用。</span></label>' : ''), s.canConverse ? '生成并纳入版本验证' : latest() ? '重新生成并复验' : '生成试做稿') : ''}</div>`;
  return `<div class="trial-input">${title('用一套输入试做', '按工作表名称匹配。需要 ' + summary + '。', canEdit() ? btn('upload', '添加输入表', 'upload', '', 'trial') : '')}
 ${docList(['trial'], canEdit())}
 <details><summary>查看需要的列和单位</summary>${s.intake.map((r) => line('form', r.sheets.join('、'), [...new Set([r.scope, ...r.fields])].filter(Boolean).join('、'))).join('')}</details>
 ${ready() && rows.length ? form('trial', input('scope', scope, latest()?.scope || '', '逐字匹配各输入表中的同一范围'), s.canConverse ? '生成并纳入版本验证' : latest() ? '重新生成并复验' : '生成试做稿', '', 'class="inline"') : !ready() && canEdit() ? notice('请先核对业务定义，确认后再重新试做。', 'amber') + link('step', '去核对定义', 2) : ''}
 </div>`;
}
function art() {
  const t = getTrial();
  return runViewer(B.trial.data, {
    host:'verification', page:B.page, token:B.token, flag:canEdit() && currentTrial(),
    labels:t.functionLabels || {}, agent:!!t.agentRun,
  });
}
onTrace('verification', jump);
function jump(n, token = '') {
  if (!seen()) return;
  B.page = Math.max(0, Math.min(B.trial.data.pages.length - 1, Number(n)));
  B.token = token;
  $('#art').innerHTML = art();
}
function issueRow(i) {
  const replay = latest()?.replays[i.id];
  const passed = space().gates.trial && replay?.passed;
  const amendment = i.amendments?.at(-1);
  const pending = amendment?.status === 'pending';
  const status = pending
    ? '待复核预期'
    : i.status === 'closed'
      ? '已解决'
      : passed
        ? '可复核'
        : i.status === 'recheck'
          ? '待复验'
          : '待处理';
  const label = i.page ? '第 ' + i.page + ' 页 · ' + i.label : i.label;
  const proof =
    i.origin === 'trial'
      ? `<div class="before-after">
 ${[
   ['出错时', i.actual],
   ['期望', i.expected],
   ['最近回放', replay?.actual ?? '未回放'],
 ]
   .map(([k, v]) => `<div><small>${k}</small><b>${e(v)}</b></div>`)
   .join('')}</div>`
      : '';
  const canClose = space().gates.closable.includes(i.id);
  const open = canEdit() && i.status !== 'closed' && !pending;
  const amend =
    canEdit() && i.page
      ? pending
        ? btn('decide-amend', '复核预期更正', 'check', '', i.id)
        : link('amend', '更正预期', i.id)
      : '';
  return `<div class="issue" data-issue="${i.id}"><div class="headrow"><h3>${e(label)}</h3>${pill(status, i.status === 'closed' ? 'green' : 'amber')}</div>
 <small>${e(B.index.causes[i.cause])} · ${e(i.by)} · ${date(i.time)}</small><p class="prose">${e(i.why)}</p>${proof}
 ${i.amendments?.length ? `<details ${pending ? 'open' : ''}><summary>预期更正记录 · ${i.amendments.length}</summary>${i.amendments.map((x) => line('history', x.previous + ' → ' + x.proposed, x.by + ' · ' + x.why + (x.review ? '　' + x.review.by + ' · ' + x.review.why : ''), pill({ accept: '已采纳', reject: '已退回', cancel: '已撤回', pending: '待复核' }[x.status]))).join('')}</details>` : ''}
 ${i.response ? notice(i.response.by + ' · ' + i.response.why, 'blue', 'chat') : ''}
 ${(i.changes || []).map((c) => link('k-review', space().changes[c].after.title, c, 'edit')).join('')}
 ${i.closure ? notice(i.closure.by + ' · ' + i.closure.why, 'green', 'check') : ''}
 <div class="actions">${i.page ? small('origin', '看原稿', i.id, 'history') : ''}
 ${amend}${open ? btn('fix', '处理问题', 'edit', '', i.id) + who(i.id, '交给同事') + (canClose ? primary('issue-close', '复核并关闭', i.id, 'check') : '') : ''}</div></div>`;
}
export function incidentRows() {
  const issues = Object.values(space().issues).reverse();
  return issues.length
    ? `<section class="card pad">${title('问题回流', '每个原案例都会随新版一同回放。') + issues.map(issueRow).join('')}</section>`
    : '';
}
function trialRequirements() {
  if (!seen()) return '';
  const data = B.trial.data.mappingReview || getTrial()?.mappingReview;
  return sourceReview(data, { name: (k) => space().items['decision-' + k]?.title || k });
}

function exampleIndex() {
  if (!seen()) return '';
  return exampleUsage(B.trial.data.exampleUsage, (n) => btn('example-page', 'P' + n, '', 'slim link', n - 1));
}

function caseSelection(data, attempt) {
  if (!data?.pool?.length) return '';
  const rows = [...data.pool].sort((a, b) => Number(!!b.topics.length) - Number(!!a.topics.length));
  return `<details class="case-audit card pad"><summary>典型案例怎么选的　${data.pool.length} 个候选 · 大纲已选 ${data.picked} 个</summary>
   ${caseReview(data, attempt, exampleIndex())}
   <p>对 ${data.total} 个原始标识按 ${data.dimensions.length} 个维度选例。标识可能重复指向同一对象。以下是确定大纲时的观测，分组行数仅用于选样，空白与错误值均显示为缺失。</p>
   <p>${e(data.rationale)}</p>
   ${
     data.audit?.criteria?.length
       ? `<details><summary>规则逻辑与分组条件　${Number(data.audit.groupHits)} / ${Number(data.audit.groupTotal)} 组有案例</summary>
     <p>按 ${e(data.audit.primary.join('、') || '已识别的列')} 复核。${Number(data.audit.unclassified)} 个标识缺少主分组信息。组合按原始读数统计。下方只展示前 36 组，预览中较长的字段会被缩短。</p>
     ${data.audit.criteria.map((v) => `<p><b>${e(v.label)}</b>　${e(v.role === 'missing' ? '缺少依据' : v.table + ' · ' + v.column)}　“${e(v.quote)}”　${e(v.reason)}</p>`).join('')}
     ${data.audit.groups.map((g) => `<p>${g.picked.length ? pill('大纲已选', 'blue') : pill('未覆盖', 'amber')}　${e(g.values.join(' / '))}　${e(g.picked.join('、') || '示例 ' + g.entity)}　共 ${Number(g.count)} 个标识</p>`).join('')}</details>`
       : ''
   }
   <div class="case-criteria">${data.dimensions.map((d) => `<small title="${e(d.sources.join(' / '))}">${e(d.label)}</small>`).join('')}</div>
   ${rows
     .map(
       (
         r
       ) => `<details><summary>${r.topics.length ? pill('大纲已选', 'blue') : pill('未选入')} ${e(r.entity)}　${e(r.topics.join('、'))}</summary>
   <dl>${data.dimensions.map((d, i) => `<dt>${e(d.label)}<small>${e(d.sources.join(' / '))}</small></dt><dd>${e(r.features[i] ?? '缺失')}</dd>`).join('')}</dl></details>`
     )
     .join('')}
  </details>`;
}

export function verificationInput() {
  return `<div class="rh-verify">
    <div class="rh-caption">${btn('workPane','返回运行记录','back','link slim','runs')}${pill('团队可见','blue')}</div>
    <section class="card pad">${trialInput()}</section>
    ${incidentRows()}</div>`;
}

export function trial({ record = null } = {}) {
  const s = space(),
    t = getTrial();
  const can = ready();
  const intake = record ? '' : `<article class="card pad">${t ? `<details ${!s.gates.trial ? 'open' : ''}><summary>${ic('form')}试做输入 · ${s.trialSources.count} 份</summary>${trialInput()}</details>` : trialInput()}</article>`;
  if (!t) return intake + incidentRows();
  const valid = currentTrial();
  const fileKey = t.id + (edition(t) && edition(t) !== t.variant ? '|' + edition(t) : '');
  const variants = t.variant
    ? `<select name="trialEdition" aria-label="预览交付版本">${opts(
        t.presentations.map((v) => [
          v.id,
          v.name + ' · ' + v.pages + ' 页' + (v.id === t.variant ? ' · 默认' : ''),
        ]),
        edition(t)
      )}</select>`
    : '';
  const reflect = valid && canEdit() && s.canReflect;
  const latestOK = valid && s.gates.canConfirmTrial;
  const labels = {pptx:record ? 'PPTX' : '下载 PPT', docx:'Word', xlsx:'Excel'};
  const docs = t.downloadFormats.map(fmt =>
    small('file', labels[fmt], (fmt === 'pptx' ? 'deck' : fmt) + '|' + fileKey, 'download')).join('') +
    small('file', '导出血缘', 'lineage|' + fileKey, 'flow');
  const analysis = (reflect ? small('inspectTrial', '复盘并补访', '', 'chat') : '') +
    small('map-trial', '查看项目实例', fileKey, 'graph');
  const preview = `<div id="art">${seen() ? art() : '正在读取要素和原始血缘…'}</div>`;
  const history = record
    ? `<div class="rh-caption"><div><h2>${e(record.name)}</h2>
        <p>${e(record.owner)} · ${date(record.time)} · 草稿 r${record.base} · ${record.pages} 页</p></div>
        <div class="actions">${analysis}</div></div>
       <div class="rh-result"><b>成品与血缘</b><div class="actions">${docs}</div></div>
       ${variants}${preview}`
    : title('试做稿 · ' + t.scope, '点击要素查看来源和处理过程。', analysis + docs);
  const picker = record ? '' : `<div class="headrow">${variants}<select name="attempt" aria-label="验证记录">${opts(
    [...s.attempts].reverse().map((r) => [r.id, 'r' + r.rev + ' · ' + date(r.time) + ' · ' + r.by]),
    t.id
  )}</select>${pill(valid ? '本版' : '历史稿', valid ? 'green' : 'amber')}</div>${preview}`;
  return (
    intake +
    caseSelection(t.caseReview, t.id) +
    (t.mappingReview
      ? `<article class="card pad"><details><summary>查看交付要求、决策依赖与字段映射</summary><div id="trial-requirements">${trialRequirements()}</div></details></article>`
      : '') +
    `<article class="card pad deck">
 ${history}
 ${
   trialRun(t, seen() ? B.trial.data : null, s.proof?.id === t.id) + (t.deliveryPlan?.formats
     ? `<details><summary>交付安排 · ${e(formatNames(t.deliveryPlan))} · ${t.deliveryCoverage?.coverage?.length || 0} 份明细</summary>
 <p>${e(t.deliveryPlan.scope)} ${e(t.request)}</p>${(t.deliveryCoverage?.coverage || []).map((r) => line('form', r.title + ' · ' + r.rows + ' 条', r.scope + (r.checked ? ' · 已核对标识集合' : ' · 范围待核'))).join('')}${(t.deliveryCoverage?.gaps || []).map((r) => notice(r.title + ' · ' + r.reason, 'amber')).join('')}</details>`
     : '')
 }
 ${picker}</article>
 ${incidentRows()}
 <article class="card pad">${title('防错检查与复验', '这些检查用于发现回归，独立验收另行进行。', s.mode === 'grow' && !t.checks.length && !Object.keys(t.replays).length ? pill('待业务核对', 'amber') : pill(ok(t) ? '全部通过' : '有未通过项', ok(t) ? 'green' : 'red'))}
 ${outputReview(t.outputReview)}
 ${variantResults(t.presentations)}
 ${scores(t) || (s.mode === 'grow' ? '<p>模型给出的业务判断仍需核实。选中出错的内容标记问题，复验将检查修改后的结果。</p>' : '<p>组件未指定额外的防错用例。</p>')}
 ${!ok(t) && can ? notice('请从试做稿标记问题，或核对计算选项、输入口径和适用范围。', 'amber') + link('k-tab', '检查业务定义', 'definition') : ''}
 ${can && valid && !s.gates.steps[3].done
   ? latestOK ? `<div class="end-row">${primary('proof', '确认试做结果', '', 'check')}</div>`
     : `<div class="end-row">试做稿已保留，签认条件见${link('step', '发布检查', 5)}</div>`
   : ''}
 ${s.proof?.id === t.id ? notice(s.proof.by + ' 已确认 · ' + s.proof.why, 'green', 'check') : ''}
 </article>`
  );
}
export async function hydrate() {
  if (B.step === 3 && $('#art') && getTrial() && !seen()) {
    const t = getTrial();
    const which = edition(t);
    const data = await fetchData('attempt', { key: t.id, variant: which });
    if (B.step !== 3 || !$('#art') || t.id !== getTrial()?.id || which !== edition(t)) return;
    B.trial = { id: t.id, edition: which, data };
    if (B.page >= B.trial.data.pages.length) B.page = 0;
    $('#art').innerHTML = art();
    const receipt = $('.ar-trial');
    if (receipt && t.agentReview) receipt.outerHTML = trialRun(t, data, space().proof?.id === t.id);
    const index = $('.case-audit .kw-case-index');
    if (index) index.innerHTML = exampleIndex();
    const requirements = $('#trial-requirements');
    if (requirements) requirements.innerHTML = trialRequirements();
  }
}
function flag(token) {
  const data = B.trial.data,
    tr = data.trace[token],
    t = getTrial();
  const keys = [...new Set([...tr.direct, ...tr.path])];
  modal(
    '从交付件标记问题',
    form(
      'issue',
      hidden('token', token) +
        hidden('attempt', t.id) +
        hidden('variant', edition(t)) +
        notice('第 ' + tr.page + ' 页 · ' + tr.label + '　' + tr.value, 'amber', 'target') +
        select(
          'fact',
          '要复验的结果',
          [
            ['', '整个要素的文字'],
            ...keys.map((k) => [
              k,
              data.facts[k].label + ' · ' + v(data.facts[k].value) + (data.facts[k].unit || ''),
            ]),
          ],
          keys[0] || '',
          ''
        ) +
        input('expected', '正确结果应当是什么？', '', '字段填数值，不加单位。完整文字需含单位。') +
        select('cause', '先从哪个方向核查？', Object.entries(B.index.causes), 'method') +
        area('why', '为什么有误？', '', '写出判断依据、影响的页面或需要补问的条件。') +
        notice('将保留本次原始输入、出错页和预期结果，后续复验会自动重放。'),
      '登记问题'
    )
  );
}
function fix(id) {
  const i = space().issues[id];
  const cards = Object.values(space().items);
  const facts = B.trial?.data.facts || {};
  const involved = new Set((i.path || []).map((k) => facts[k]?.object).filter(Boolean));
  if (i.decision) involved.add(i.decision);
  for(const key of i.decisions||[])involved.add(key);
  const target = cards.find((r) => r.kind === 'decision' && involved.has(r.key));
  const focus = target || cards.find((r) => r.kind === 'object' && involved.has(r.key));
  const related = cards.filter((r) => r.kind === 'option' || involved.has(r.key) || involved.has(r.target));
  modal(
    '处理问题 · ' + i.label,
    notice(i.why, 'amber', 'alert') +
      line(
        'graph',
        focus?.title || '本体图谱',
        '带着这条问题检查本版定义，关联修改和访谈。',
        primary('issue-map', '到图谱排查', id + '|' + (focus?.key || ''), 'graph')
      ) +
      (i.origin==='project' && (!target || i.decisions?.length>1) && space().canConverse && i.status!=='closed'
        ? form('hInterview', hidden('feedback',i.id) + '<p>允许 Flash 依据这段反馈和当前草稿发起访谈，原项目资料不进入访谈。</p>', '从反馈发起 DORA 访谈')
        : target
        ? line(
            'interview',
            '判断依据还不明确',
            '向专家追问判断、证据、取舍与例外。',
            btn('issue-dora', '发起 DORA 访谈', 'interview', '', id + '|' + target.key),
            'violet'
          )
        : '') +
      `<h3>修改可能相关的定义</h3><small>按本页依赖列出供排查的条目，根因由专家判断。变更经复核后方可复验。</small>
  ${related.map((r) => line(r.kind === 'option' ? 'swap' : 'cube', r.title, r.kind === 'option' ? r.options.find((x) => x[0] === r.value)[1] : cut(r.body || r.identity || '', 85), small('issue-edit', '修改', id + '|' + r.id, 'edit'))).join('')}
  <div class="actions">${link('k-tab', '查看全部定义', 'definition') + btn('respond', '记录其他处理方式', 'edit', '', id)}</div>`
  );
}
handlers({
  flag,
  fix,
  amend: (key) => {
    const issue = space().issues[key];
    reason(
      'amend',
      '更正试做预期',
      '提交复核',
      { key },
      notice('原预期为 ' + issue.expected + '。请复核更正，再对当时的输入重做。', 'amber') +
        input('expected', '更正后的预期', issue.expected, '保持原有单位和格式', 'required maxlength="1500"'),
      '请说明原预期的错误和更正依据。'
    );
  },
  'decide-amend': (key) => {
    const a = space().issues[key].amendments.at(-1);
    const own = a.by === mine();
    const choices = select('outcome', '处理意见', [
      ['', '请选择'],
      ['accept', '采纳并重新试做'],
      ['reject', '退回并保留原预期'],
      ...(own ? [['cancel', '撤回更正']] : []),
    ]);
    reason(
      'decideAmend',
      '复核预期更正',
      '确认复核意见',
      { key },
      notice(a.by + ' · ' + a.previous + ' → ' + a.proposed + '。' + a.why) + choices
    );
  },
  'example-page': (i) => {
    jump(i);
    $('#art')?.scrollIntoView({ block: 'center' });
  },
  trialProof: (token) => {
    const target = seen() && B.trial.data.trace[token];
    if (!target) return;
    jump(target.page-1,token);
    $('#art')?.scrollIntoView({ block:'center' });
  },
  origin: async (id) => {
    const i = space().issues[id];
    B.selected = i.attempt;
    B.trialEdition = i.variant || '';
    B.page = i.page - 1;
    B.token = i.token;
    await B.go(3);
    $('#art').scrollIntoView({ block: 'center' });
  },
  'issue-map': (value) => {
    const [issue, key] = value.split('|');
    return toGraph(key, 'atlas', '', issue);
  },
  'issue-dora': (a) => {
    const [id, key] = a.split('|');
    startInterview(key, id);
  },
  'issue-edit': (a) => {
    const [id, key] = a.split('|');
    editItem(key, id);
  },
  respond: (key) =>
    reason(
      'respond',
      '记录处理方式',
      '提交处理说明',
      { key },
      notice('请说明本次修改及影响的范围。仅补充文字不会让失败的回放通过。')
    ),
  'issue-close': (key) =>
    reason(
      'close',
      '复核修正结果',
      '确认关闭问题',
      { key },
      notice(space().issues[key].why, 'green'),
      '说明复核了哪些异常和受影响的结果。'
    ),
  proof: async () => {
    const note = notice('请核实页面、数据来源、规则逻辑和异常情况。验收需使用留出的独立资料。');
    const trial = latest();
    if (!trial?.agentRun?.wikiReview?.length)
      return reason('proof', '确认试做结果', '确认并移交验收', {}, note);
    const {wikiTrace} = await fetchData('attempt', {key:trial.id});
    if (!wikiTrace?.reviews?.length || wikiTrace.gap || wikiTrace.mustReview)
      throw Error('请先核对知识授权、原文和当前版本，再确认试做。');
    const reviews = wikiTrace.reviews.map(({confirmed, ...q}) =>
      confirmed && space().proof?.by === mine() ? {...q, previous:confirmed} : q);
    modal('确认试做结果', form('wikiProof', hidden('trial', trial.id) + note +
      scopePanel({...wikiTrace, reviews}, true) + area('why', '试做复核说明', '', '请写下判断依据或适用范围', 3, 'required maxlength="800"'),
      '确认并移交验收', btn('close', '取消')), 'project-proof-dialog');
  },
});
watch({
  attempt: (el) => {
    B.selected = el.value;
    B.trialEdition = '';
    B.page = 0;
    B.token = '';
    B.go(3, true);
  },
  trialEdition: (el) => {
    const selected = B.trial?.data.pages[B.page]?.id;
    B.trialEdition = el.value;
    const order = space().publication?.definition.variants[el.value]?.order || [];
    B.page = Math.max(0, order.indexOf(selected));
    B.token = '';
    B.go(3, true);
  },
});
forms({
  trial: (data) => {
    B.selected = '';
    B.trialEdition = '';
    progress('正在核对输入、生成交付稿并回放原问题…');
    return update('trial', space().mode === 'grow' ? outputData(data) : data, () => {
      B.selected = latest()?.id || '';
      B.page = 0;
      B.token = '';
      return B.go(3);
    });
  },
  issue: (data) => update('issue', data, () => B.go(3, true)),
});

export function outputReview(review) {
  if (!review) return '';
  const structure = review.unitReview;
  const consistent = review.fileConsistent ?? review.ok;
  const summary = structure?.state === 'matched' ? '同页结构符合' : structure?.state === 'blocked' ? '同页结构缺项' : '同页结构未测';
  return `<details class="proof-page" data-lr-section="files" ${!review.ok ? 'open' : ''}><summary>成品核对 · ${e(formatNames(review))}　${pill(consistent ? '导出一致' : '导出需修正', consistent ? 'blue' : 'amber')}${review.formats?.includes('pptx') ? pill(summary, structure?.state === 'matched' ? 'blue' : 'amber') : ''}</summary>
  ${Object.entries(review.files)
    .map(([name, v]) =>
      line(
        'file',
        name.toUpperCase(),
        [
          v.pages && v.pages + ' 页',
          v.tables && v.tables + ' 张表',
          v.rowsChecked && v.rowsChecked + ' 行',
          v.connectors && v.connectors + ' 条连线',
          v.notesChecked && v.notesChecked + ' 处来源备注',
        ]
          .filter(Boolean)
          .join(' · '),
        pill(v.ok ? '一致' : '不一致', v.ok ? 'green' : 'red')
      )
    )
    .join('')}
  ${structure ? structure.rows.map(r=>line('ppt', r.name + (r.page ? ' · 第 '+r.page+' 页' : ''),(r.missing.length ? r.missing.join('、') : r.tests+' 项结构检查符合') + (r.conditional?.length ? '　条件待核　'+r.conditional.join('、') : ''),pill(r.missing.length?'有缺项':'符合',r.missing.length?'red':'blue'))).join('') : ''}
  ${[...review.errors.filter(v=>!structure?.blockers.includes(v)), ...review.warnings]
    .slice(0, 8)
    .map((v) => notice(v, 'amber'))
    .join('')}
  <small>导出一致只说明成品保留了工作稿中的内容。${structure ? '同页结构只检查是否至少有一页满足所选要求。' : ''}实例是否齐全、图文是否正确和实际显示效果仍需独立核对。</small>
  </details>`;
}

function variantResults(rows) {
  if (!rows?.length) return '';
  return `<div class="dv-variants">${rows.map((v) => line('ppt', v.name + ' · ' + v.pages + ' 页', '必答项 ' + v.passed + ' / ' + v.total + '　编排与样式 ' + v.score + ' 分' + (v.blockers?.length ? '　' + v.blockers.join('，') : ''), pill(v.ok ? '符合定义' : '待复核', v.ok ? 'green' : 'amber'))).join('')}</div>`;
}
function metrics(r, detail, review) {
  const a = r.delivery,
    b = r.ontology;
  const mode = modeName(r.policy, a.deliveryMode);
  const display = (name, v, word, score, tint) =>
    `<article class="metric ${tint}"><div class="headrow"><b>${name}</b>${pill(verdicts[v.state], v.state === 'pass' ? 'green' : 'amber')}</div><strong>${score ?? '—'}<small> / 100</small></strong><p>${v.passed} / ${v.total} ${word}</p></article>`;
  return `<div class="metrics">${display(mode ? '交付稿 · ' + e(mode) : '交付稿', a, a.referenceFormat ? '项通过 · 同格式对照' : '项通过 · ' + a.pages + ' 页对照', a.score, 'blue') + display('本体', b, '项能力验证通过', b.score, 'teal')}</div>
 <div class="factors">${[
   ['验收要素', a.factors.elements],
   ...(a.visualState ? [['视觉质量', a.factors.visual ?? (a.visualState === 'review' ? '待核' : '未测')]] : []),
   [a.referenceFormat ? '文件对照' : a.deliveryMode === 'autonomous' ? '原稿还原度（仅参考）' : '原稿还原度', a.factors.fidelity],
   ['数据依据', a.factors.evidence],
 ]
   .map(([k, n]) => `<span>${k} <b>${n ?? '未测'}</b></span>`)
   .join('')}</div>
 ${businessView(detail || r.business, !!detail, review?.layerReview, [
   sectionLink('ontology','本体能力用例'), sectionLink('elements','交付要素'), review?.outputReview ? sectionLink('files','成品核对') : '',
 ])}
 ${a.needsVisual ? notice(a.visualState === 'unmeasured' ? '请为验收稿登记成品页图或启用本机渲染后重新验收。' : '请打开报告，核对成品页图并判读视觉质量。', 'amber') : ''}
 <details><summary>分数和放行条件</summary>
 ${r.policy ? [r.policy.delivery,r.policy.visual,r.policy.ontology,r.policy.gates].filter(Boolean).map(text=>'<p>'+e(text)+'</p>').join('') : '<p>请查阅本次验收报告中的分项权重与通过线。</p>'}
 ${b.coverage.map((c) => line('score', c.name, c.passed + ' / ' + c.count + ' 项通过', pill(c.score == null ? '未测' : String(c.score), c.score != null && c.score >= r.threshold ? 'green' : 'amber'))).join('')}</details>`;
}
const reportButtons = () =>
  btn('report', space().gates.canReviewReport ? '判读报告' : '查看报告', 'score') +
  btn('file', '报告', 'download', '', 'report') +
  (Object.keys(space().validation.exports || {})
    .map((fmt) => btn('file', formatNames({ formats: [fmt] }) + ' 验收稿', 'download', '', 'checked|' + fmt))
    .join('') || btn('file', '验收稿', 'download', '', 'checked'));
const regradeNotice = '提交后用同一份独立稿重算，规则回放的输入会再次交给模型。参考稿、评分规则和期望结果不发送。';
function validationConsent() {
  return space().mode === 'grow'
    ? check('consent', '允许交给模型处理本次独立项目输入和规则回放的输入。参考稿、评分规则和期望结果将隔离。')
    : '';
}
export function validationInputs(s, r) {
  if (!s.pptEvaluation) return '';
  const p = s.scoringPolicy, task = r?.policy?.visualTask;
  return select('deliveryMode', 'PPT 交付约定', p.deliveryModes, r?.delivery.deliveryMode || p.mode) +
    notice('自主出稿要查看成品页图并判读视觉质量。指定模板还原按原稿检查缺页、布局和样式。') +
    select('visualProfile', '视觉使用场景', p.visualProfiles, task?.profile) +
    input('visualGoal', '用途补充（可选）', task?.goal, '说明读者和阅读方式', 'maxlength="240"') +
    (s.visualRenderer ? check('render', '本机渲染本次生成的验收稿，复用已登记的成品页图。', false)
      : notice('未启用本机渲染，可离线登记验收稿页图后重新验收。')) +
    (s.vision?.enabled ? check('visualQuality', visionConsent(s.vision), false)
      : notice(s.vision?.reason || '未启用视觉模型，可人工核对成品页图。'));
}
function proofPanel(sources, signable, editable, compared = null) {
  if (!sources.length) return '';
  return (
    '<h3>逐页核对来源</h3><p>对照原始资料，检查每个结论是否有依据。每一页都核对后才能签认。核对仅计入来源分，仍待确认的条件和缺失的关键项会继续保留。</p>' +
    sources
      .map(([page, v], n) => {
        const allowed = signable.includes(page);
        const digest = v.items
          .map(
            (it) =>
              `<article class="proof-item"><b>${e(it.label)}</b><p>${e(it.value)}</p><small>${e([it.status === 'pending' ? '仍待核' : '稿件改写', it.sources.length ? '来源 ' + it.sources.join('、') : '缺少来源', it.why.length ? '判断 ' + it.why.join('、') : ''].filter(Boolean).join(' · '))}</small></article>`
          )
          .join('');
        const refs = v.sources
          .map((x) => {
            const fields = [
              x.header,
              x.column,
              x.columns?.join('、'),
              x.rows?.length ? '第 ' + x.rows.join('、') + ' 行' : '',
              'value' in x ? '原值 ' + (x.value ?? '空值') : '',
            ].filter((a) => a !== undefined && a !== null && a !== '');
            return `<li>${e([x.name, x.location, ...fields].join(' · '))}</li>`;
          })
          .join('');
        const label = v.review ? '已核对' : !editable ? '只读' : allowed ? '待核对' : '暂不可签认';
        const against = compared?.pages.find((p) => p.number === v.page);
        return `<details class="proof-page" data-proof-page="${e(page)}" ${editable && allowed && !v.review ? 'open' : ''}><summary>第 ${v.page} 页 · ${e(v.title)}  ${pill(label, v.review ? 'green' : 'amber')}${pageMark(against)}</summary>
    ${against ? changesOn(against, compared.names) : ''}${digest}<h4>来源</h4><ol>${refs || '<li>缺少当前输入。</li>'}</ol>
    ${v.logic.length ? '<h4>判断与处理</h4><ol>' + v.logic.map((a) => '<li>' + e(a) + '</li>').join('') + '</ol>' : ''}
    ${v.review ? notice(v.review.by + ' 已核对 · ' + v.review.reason, 'green', 'check') : ''}
    ${editable && !allowed ? notice('本页有内容查不到来源，不能核对，也就不能签认。请补齐依据后重新验收。', 'amber') : ''}
    ${editable && allowed ? check('verified' + n, '我已逐项核对结论与资料，确认稿件列出了尚缺的条件。', false) + input('basis' + n, '本页单独说明（可选）', '', '留空则使用下方的签认说明', 'maxlength="720"') : ''}</details>`;
      })
      .join('')
  );
}

function replayText(x) {
  const m = x.methodReplay;
  if (!m || m.error) return x.pass ? '符合预期' : x.why || x.note || x.hint || '请核对证据';
  const versions = (m.methodRefs || []).map((a) => 'v' + a.version).join('、');
  return [
    '实际 ' + (x.actual ?? '待核') + '，期望 ' + (x.expected ?? '待核'),
    versions && '规则说明 ' + versions,
    m.reason,
  ]
    .filter(Boolean)
    .join(' · ');
}

export function archivedReport() {
  const r = space().validation;
  return `<section class="card pad">
    ${title('上一次验收 · 只读', r.by + ' · ' + date(r.time), reportButtons())}
    ${notice('可查看当时的扣分原因和验收稿。完成修订后需重新验收，旧报告不能签认或用于发布。', 'amber')}
    ${metrics(r)}${variantResults(r.delivery.variants)}
  </section>`;
}

export function acceptance() {
  const s = space(),
    r = s.validation,
    live = !!s.gates.validation,
    edit = canEdit();
  const scope = s.intake[0]?.scope || '独立项目编号';
  const rows = [
    ['blind', '项目输入', '使用没有参加学习或试做的项目。'],
    [
      'gold',
      s.mode === 'grow' ? '独立参考稿' : '独立参考 PPT',
      s.mode === 'grow'
        ? '选择与成品同格式的 PPT、Word 或 Excel。由验收方提供，不能使用当前生成件。'
        : '由验收方提供，不能使用当前生成件。',
    ],
    ['rubric', '交付要素表', '填写可核实的预期、关键项、权重和扣分原因。'],
    ['probes', '本体验收用例', '填写对象、关系与单变量行为对照。访谈修订后，还需独立核对计算、约束、决策与成品。'],
  ];
  return `<section class="card pad">
 ${title('用未参与构建的项目验收', '先按本版定义独立生成，再分别检查稿件和本体。',
   edit ? (rows.every(([k]) => documents(k).length) ? '' : primary('exam', '一页交齐并验收', '', 'form')) : '')}
 <details ${live ? '' : 'open'}><summary>验收资料与对照 · ${s.sealedCount} 份</summary>
 ${rows
   .map(([k, name, caption], i) => {
     const ready = documents(k).length;
     return `<div class="intake-row">${line(
       ready ? 'check' : 'file',
       i + 1 + '　' + name,
       caption,
       (i >= 2
         ? small('file', '空白模板', k, 'download') + (edit ? small('criteria', '网页编制', k, 'edit') : '')
         : '') +
         (edit && (!ready || k === 'blind') ? small('upload', ready ? '补充' : '上传', k, 'upload') : ''),
       ready ? 'green' : 'blue'
     )}
  ${ready ? `<div class="nested">${docList([k], edit)}</div>` : ''}</div>`;
   })
   .join('')}</details>
 ${
   edit
     ? form(
         'validate',
         input('scope', scope, documents('blind')[0]?.case || r?.scope || '', '范围须与独立输入相同') +
           validationInputs(s, r) +
           check('independent', '已核实资料来源。该项目未参与学习、试做和规则修订，参考稿独立于生成件。') +
           (space().runtime ? check('allowImages', '允许首次生成时按需识别独立输入中的图片和扫描页。复评沿用冻结稿，不能再改这项。', false) : '') +
           validationConsent(),
         r ? '重新独立验收' : '开始独立验收'
       )
     : ''
 }
 </section>
 ${
   r
     ? `<section class="card pad">
 ${title(live ? '独立验收结果' : '上一次验收', r.by + ' · ' + date(r.time), reportButtons())}
 ${!live ? notice('构建内容或验收对照已变化，这份报告不再用于本版放行。', 'amber') : ''}
 ${metrics(r)}
 ${variantResults(r.delivery.variants)}
 ${s.witness && live ? notice(s.witness.by + ' 已签认 · ' + s.witness.why, 'green', 'check') : ''}
 ${s.gates.canReviewReport ? `<div class="actions footer">${btn('feedback', '回流问题', 'chat') + (s.gates.canAttestReport ? primary('attest', '签认两项结果', '', 'check') : s.gates.needsReading ? primary('report', '核对依据与判读', '', 'eye') : '')}</div>` : ''}
 </section>`
     : ''
 }`;
}
function compareDocument(pair, edit) {
  if (!pair) return '';
  const reference = documents('gold').find((d) => d.sha === pair.reference);
  const buttons =
    (reference ? btn('file', '参考稿', 'download', '', 'source|' + reference.id) : '') +
    btn('file', formatNames({ formats: [pair.format] }) + ' 成品', 'download', '', 'checked|' + pair.format);
  const header = `<h3>同格式文件对照</h3>
    <p>请下载并核对同一验收范围内的两份文件，记录差异所在的段落、表格或单元格。工作稿的要素与依据另行核对。</p>
    <div class="actions">${buttons}</div>`;
  return (
    header +
    Object.entries(pair.items)
      .map(([key, r]) => {
        const vote = r.review;
        if (!edit)
          return line(
            'file',
            r.label,
            vote ? vote.reason + ' · ' + vote.actor : '尚未判读',
            pill(vote ? vote.percent + ' 分' : '未测')
          );
        return (
          select(
            'docVote_' + key,
            r.label,
            reviewOptions(space().scoringPolicy),
            vote?.percent ?? ''
          ) +
          area(
            'docNote_' + key,
            '判断依据',
            vote?.reason || '',
            '说明参考稿位置、实际结果和差异。',
            2,
            'required maxlength="600"'
          )
        );
      })
      .join('')
  );
}

async function report() {
  const { report: r, signable, canReview, current, wikiTrace } = await fetchData('reportReview', { key: space().validation.id });
  const d = r.delivery,
    o = r.ontology;
  const sources = Object.entries(r.sourceReview || {}).sort((a, b) => a[1].page - b[1].page);
  B.reportSources = sources;
  B.reportId = r.id;
  B.documentComparison = d.documentComparison;
  B.visualHash = canReview && d.deliveryMode === 'autonomous' && d.visualQuality?.images.length
    ? d.visualQuality.hash : null;
  const visualVote = B.visualHash ? '<h3>人工判读视觉质量</h3>' +
    select('visualVote', '满足程度（留空沿用当前记录）', reviewOptions(r.policy), '', '') +
    area('visualReason', '判读依据', '', '请说明页码、可读性和对使用场景的影响。', 2, 'maxlength="600"') : '';
  const pending = d.elements.rows.filter((v) => v.op === 'judge');
  const failures = [...d.blockers, ...o.missing, ...o.critical, ...(d.below || []), ...(o.below || [])];
  const rows = (arr) =>
    arr
      .map((x) =>
        line(
          x.pass ? 'check' : 'alert',
          x.label,
          replayText(x),
          pill(x.pass ? '通过' : x.pass === null ? '待判读' : '未通过', x.pass ? 'green' : 'amber'),
          x.pass ? 'green' : 'amber'
        )
      )
      .join('');
  const found = canReview && space().recheck?.validation ? await fetchData('recheck', { part: 'validation' }) : null;
  const votes =
    canReview
      ? form(
          'votes',
          visualVote + pending
            .map(
              (x) =>
                `<h3>${e(x.label)}</h3><p>${e(x.expected)}</p><div class="quote">${e(x.actual)}</div>` +
                select('vote' + x.row, '判读结果', reviewOptions(space().scoringPolicy)) +
                area('reason' + x.row, '判断理由', '', '引用实际证据，说明差异。', 2)
            )
            .join('') +
            compareDocument(d.documentComparison, true) +
            proofPanel(sources, signable, true, found) +
            scopePanel(wikiTrace, true) +
            `<h3>签认独立验收</h3>${area('why', '签认说明', '', '写明核对了什么、还有哪些风险。没有单独说明的页面使用这段理由', 3, 'maxlength="900"')}
            ${check('checked', '已核对独立性、扣分原因、例外和使用边界。', false)}
            ${notice(regradeNotice)}`,
          '保存判读并签认',
          '<button class="btn" type="submit" name="only" value="1">只保存判读</button>'
        )
      : compareDocument(d.documentComparison, false) + proofPanel(sources, signable, false) + scopePanel(wikiTrace);
  B.reportPending = pending.map((v) => v.row);
  modal(
    canReview ? '独立验收报告' : '验收报告 · 只读',
    (current ? '' : notice('这份报告仅供追溯，不再用于本版放行。', 'amber')) +
      (canReview && space().validation.delivery.unreviewed ? notice('还有 ' + space().validation.delivery.unreviewed + ' 页来源没有核对，全部核对后才能签认。', 'amber') : '') +
      (found ? '<h3>和上次签认的验收稿对照</h3>' + comparison(found) : '') +
      scorecard(o.capability, r, !current) + metrics(space().validation, r.business, r) + dimensions(d) +
      outputReview(r.outputReview) +
      failures.map((t) => notice(t, 'amber')).join('') +
      (d.referenceNotes || []).map(t => notice(t)).join('') +
      visualPanel(d.visualQuality, {graded:d.deliveryMode === 'autonomous'}) +
      votes +
      (d.documentComparison
        ? ''
        : `<details open><summary>逐页比对</summary>${d.pages.map((p, i) => line('ppt', '第 ' + (i + 1) + ' 页', p.why.join('。') || '一致', pill(p.score + ' 分', p.score >= r.threshold ? 'green' : 'amber'))).join('')}</details>`) +
      `<details data-lr-section="elements"><summary>交付要素 · ${d.elements.total}</summary>${rows(d.elements.rows)}</details>
  <details data-lr-section="ontology"><summary>本体能力 · ${o.total}</summary>${rows(o.rows)}</details>
  <div class="actions footer">${btn('file', '下载详细报告', 'download', '', 'report') + (canReview ? btn('feedback', '回流问题', 'chat') : '')}</div>`,
    'wide-dialog'
  );
  mountViewer($('#modal'), index => request('/api/studio/build-file?' + new URLSearchParams({
    id:space().id, rev:space().rev, section:'validation', what:'visualPage', reportId:r.id, index,
  }), undefined, true));
}
function reviewEvidence() {
  const s = space(),
    r = s.validation;
  const merged = Object.values(s.changes).filter((c) => c.status === 'merge');
  return `<details class="review-basis"><summary>核对交付约定、定义变更与验收依据</summary>
 <h4>适用边界</h4><p>${e(s.contract.boundary)}</p><h4>验收约定</h4><p>${e(s.contract.criteria)}</p>
 ${s.ack ? line('cube', '业务定义 · ' + s.ack.by, s.ack.why, link('step', '查阅', 2)) : ''}
 ${merged.map((c) => line(c.interview ? 'interview' : 'edit', c.after.title, c.by + ' 提交，' + c.review.by + ' 复核', link('k-review', '查阅', c.id))).join('')}
 ${s.proof ? line('ppt', '试做 · ' + s.proof.by, s.proof.why, link('step', '原稿', 3)) : ''}
 ${s.witness ? line('score', '独立验收 · ' + s.witness.by, s.witness.why, link('step', '查阅', 4)) : ''}
 ${r && s.gates.validation ? metrics(r) : ''}</details>`;
}
import { versionStrip } from './version-summary.js';
import { checklistLink } from './authoring-work.js';

function releaseChecks(s, row, index) {
  const view = checklistLink(s, row, index);
  const g = s.gates;
  if (!s.runtime || row.done || !canEdit()) return view;
  if (row.key === 'definition' && g.confirmable && !g.prepared)
    return view + small('k-confirm', '确认本体', '', 'check');
  if (row.key === 'trial' && g.canConfirmTrial)
    return view + small('proof', '确认试做结果', '', 'check');
  if (row.key === 'validation' && g.canAttestReport)
    return view + small('attest', '签认独立验收', '', 'check');
  return view;
}

export function release() {
  const s = space(),
    g = s.gates,
    status = s.status,
    done = status === 'published';
  let button = '';
  const can = (action) => s.releaseActions.includes(action);
  if (can('submit')) button = primary('submit', '固定版本并送审', '', 'send');
  if (can('withdraw')) button += btn('withdraw', '撤回送审', 'back');
  if (can('return')) button += btn('return', '退回并登记问题', 'back', 'warn');
  if (can('approve')) button += primary('approve', '审核通过', '', 'check');
  if (can('publish')) button += primary('publish', s.lab ? '发布到演练团队' : '发布给本团队', '', 'play');
  if (can('fork')) button = btn('fork', '创建下一版', 'add');
  const text = done
    ? '已开放给 ' + s.team + '。可在 Agent 中心用这一版创建项目，已有项目保持原版本。'
    : g.steps[g.step].key !== 'release'
      ? s.canConverse && g.canRunTrial
        ? '以下事项需在送审前完成。可继续在工作台试做、访谈或改稿，也可先进行独立评测。'
        : g.steps[g.step].missing[0]
      : status === 'draft'
        ? '验收已完成。请固定送审内容。'
        : status === 'review'
          ? '内容已经冻结，请复核证据与适用范围。'
          : '审核通过，等待授权发布。';
  return `<section class="card pad"><div class="release-title">${ic(done ? 'check' : 'lock', 30)}<div>
 <small>${e(s.team)}　·　v${e(s.version)}</small><h2>${e(s.name)}</h2></div>${pill(g.label, done ? 'green' : 'blue')}</div>
 <p class="prose">${e(text)}</p>
 ${versionStrip(s.ontologyLock || s.submission?.ontology || s.plannedOntology, done ? '锁定本体' : s.submission ? '送审选版' : '拟引用本体')}
 ${s.lab ? notice('演练版只在本机演练团队生效，不能带入生产环境。', 'amber', 'lock') : ''}
 ${g.steps
   .slice(0, 5)
   .map((r, i) =>
     line(
       r.done ? 'check' : 'alert',
       r.title,
       r.done ? r.criterion : r.missing.join('。'),
       releaseChecks(s, r, i),
       r.done ? 'green' : 'amber'
     )
   )
   .join('')}
 ${reviewEvidence()}
 ${s.submission ? line('send', '送审 · ' + s.submission.by, s.submission.why, pill('r' + s.submission.rev)) : ''}
 ${s.approval ? line('check', '审核 · ' + s.approval.by, s.approval.why, pill('已批准', 'green'), 'green') : ''}
 ${
   s.published
     ? line('play', '发布 · ' + s.published.by, s.published.why, pill('v' + s.version, 'green'), 'green') +
       `<small class="hash">版本摘要　${e(s.published.hash)}</small>`
     : ''
 }
 <div class="actions footer">${done ? btn('home', '返回 Agent 中心', 'home') : ''}${button}</div>
 </section>`;
}
handlers({
  report,
  signSheet: async () => {
    if (B.step !== 4) await B.go(4);
    await report();
  },
  feedback: () =>
    modal(
      '将验收问题送回试做环节',
      form(
        'intention',
        hidden('op', 'feedback') +
          notice('只描述错误类型、影响和复核方向。不要包含保留项目的数字或参考原答。', 'amber', 'lock') +
          select('cause', '排查方向', Object.entries(B.index.causes)) +
          area('why', '脱敏后的反馈', '', '建议补充哪一类输入、反例或取舍？'),
        '登记并回流'
      )
    ),
  attest: () =>
    reason(
      'attest',
      '签认独立验收',
      '签认两项结果',
      {},
      check('checked', '已核对独立性、扣分原因、例外和使用边界。'),
      '确认两项结果和仍需关注的风险。'
    ),
  submit: () =>
    reason(
      'submit',
      '固定送审版本',
      '提交审核',
      {},
      notice('送审后冻结当前定义、试做记录和验收依据。修改前需撤回或退回。')
    ),
  return: () =>
    reason(
      'return',
      '退回并登记问题',
      '退回修改',
      {},
      notice('将生成待办。处理后须重新确认试做，重新独立验收。', 'amber'),
      '指出要补齐的内容，不要写入独立验收答案。'
    ),
  withdraw: () => reason('withdraw', '撤回送审', '撤回版本'),
  approve: () =>
    reason(
      'approve',
      '批准本版',
      '审核通过',
      {},
      check('checked', '已复核适用范围、授权、脱敏、取舍和两项验收记录。'),
      '写明准予开放的范围和限制。'
    ),
  publish: () =>
    reason(
      'publish',
      '确认发布 v' + space().version,
      '确认发布',
      { version: space().version, team: space().team },
      notice('版本会固定并开放给 ' + space().team + '。已创建的项目保持原有版本。', 'green', 'lock'),
      '发布说明和使用注意事项。'
    ),
  fork: () => {
    const ver = space().version.split('.').map(Number);
    ver[2]++;
    modal(
      '以当前版本为起点',
      form(
        'intention',
        hidden('op', 'fork') +
          notice('保留已发布版和项目，复用已核对的业务定义。新版需要重新确认、试做和独立验收。') +
          input('version', '新的版本号', ver.join('.')),
        '创建新草稿'
      ),
      'small-dialog'
    );
  },
});
forms({
  'case-evidence': async ({ key, entity }, f) =>
    caseResult(await send({ op: 'caseEvidence', id: space().id, key, entity }), f),
  wikiProof: d => {
    if (d.trial !== latest()?.id) throw Error('请重新打开当前试做稿');
    return update('proof', {why:d.why, wikiDecisions:scopeAnswers(d)});
  },
  validate: (v) => {
    progress('正在生成独立稿，核对成品并执行本体用例…');
    return update('validate', {...v, allowDsh: v.visualQuality && space().vision?.remote});
  },
  votes: (d, f, submitter) => {
    const r = space().validation;
    if (r.id !== B.reportId) throw Error('请重新打开最新报告');
    const signing = submitter?.name !== 'only';
    const why = d.why?.trim();
    if (signing && !why) throw Error('请填写签认说明');
    if (signing && !d.checked) throw Error('请核对独立性、扣分原因、例外和使用边界');
    if (d.visualVote && !d.visualReason?.trim() && !why) throw Error('请填写视觉质量判读依据');
    if (!d.visualVote && d.visualReason?.trim()) throw Error('请选择视觉质量判读结果');
    const support = {};
    B.reportSources.forEach(([pg, v], n) => {
      if (!d['verified' + n]) return;
      const reason = d['basis' + n]?.trim() || why;
      if (!reason) throw Error('请说明第 ' + v.page + ' 页的核对依据');
      support[pg] = { hash: v.hash, checked: true, reason };
    });
    progress('正在按同一份独立稿重算…');
    const wikiDecisions = scopeAnswers(d);
    return update(signing ? 'signoff' : 'validate', {
      ...(signing ? {checked:d.checked, why} : {}),
      support,
      ...(wikiDecisions.length ? {wikiDecisions} : {}),
      ...(d.visualVote ? {visualReview: {
        hash:B.visualHash, percent:selectedPercent(d.visualVote), reason:d.visualReason?.trim() || why,
      }} : {}),
      ...(B.documentComparison
        ? {
            documentReview: {
              hash: B.documentComparison.hash,
              items: Object.fromEntries(
                Object.keys(B.documentComparison.items).map((k) => [
                  k,
                  { percent: selectedPercent(d['docVote_' + k]), reason: d['docNote_' + k] },
                ])
              ),
            },
          }
        : {}),
      consent: true,
      scope: r.scope,
      independent: true,
      validation: r.id,
      reviews: Object.fromEntries(
        B.reportPending.map((i) => [i, { percent: selectedPercent(d['vote' + i]), reason: d['reason' + i] }])
      ),
    });
  },
});
