import { report as agentReport } from './agent-run.js';
import { findings, semantic, mountDecisions } from './execution.js';
import { businessView, businessLabel } from './business-view.js';
import { scorecard } from './capability.js';
import { subject, isDecision } from './definitions.js';
import { layoutChecks } from './delivery-view.js';
import { dimensions, visualPanel, mountViewer, modeName, visionConsent } from './visual-quality.js';
import {
  U,
  $,
  btn,
  ico,
  ic,
  esc,
  cut,
  pill,
  badge,
  tip,
  fmt,
  display,
  act,
  form,
  submit,
  label,
  opts,
  reviewOptions,
  selectedPercent,
  tabbar,
  empty,
  words,
  date,
  titlebar,
  modal,
  close,
  toast,
  query,
  call,
  download,
} from './ui.js';
const r = () => U.report;
const types = { elements: '专家要素', fidelity: '原稿还原度', visual: '视觉质量', evidence: '原始依据' };
const kinds = {
  field: '属性',
  link: words.link,
  object: words.object,
  discover: '反查',
  behavior: '决策回放',
  record_case: '实例验证',
  mapping_case: '映射回放',
  question: '交付问题',
  mapping: '映射',
  function: words.function,
  action: words.action,
  method: words.method,
};
const rules = {
  eq: '等于',
  number: '数值',
  excludes: '不含',
  exists: '存在',
  contains: '包含',
  anchor: '场景定位',
  judge: '专家判读',
  grounded: '有据',
  pending: '待核',
  consistent: '跨页一致',
  connect: '连线',
};
const groups = {
  review: '复看判读意见',
  input: '先核实输入',
  schema: '复查本体定义',
  behavior: '复核决策回放',
  projection: '复查应用与呈现',
  source: '复核修改来源',
  output: '检查交付位置',
  unknown: '还不能定位',
};
const review = () => U.s.role === 'developer';
const combine = () => r()?.delivery.rendering?.combined;
const current = () => r()?.rev === U.s.rev;
const tokenValid = (t) => current() && r().delivery.trusted && t && Object.hasOwn(U.s.trace, t);
const num = (v, suffix = '') => (v == null ? '未测' : fmt(v) + suffix);
const paint = (n) => (n == null ? 'muted' : n >= r().threshold ? 'ok' : 'warn');
const bar = (s, cls = '') =>
  `<div class="meter ${cls}"><div style="width:${Math.max(0, Math.min(100, s || 0))}%"></div></div>`;
const percent = (s) => (s == null ? '未测' : fmt(s) + '%');
const chooseReport = (x) =>
  `r${x.rev}　${modeName(U.s.scoringPolicy, x.deliveryMode)} ${x.alignment === 'index' ? '按页码' : x.alignment === 'content' ? '按内容' : x.alignment === 'definition' ? '按交付定义' : '评测'}　${date(x.time)}　${cut(x.target, 22)}`;
const access = review;
function setup() {
  const s = U.s;
  const blocks = [
    ['rubric', '专家要素表', '用独立的预期核对文字、数量、单位、连线和跨页一致性。'],
    ['gold', '参照 PPT', '自主出稿可选。指定模板还原时，核对缺页、布局与样式。'],
    ['probes', '本体能力用例', '声明应能查到的业务定义、输出依赖和改变结论的反例。'],
  ];
  return `<section class="setup card"><div class="setup-intro"><span class="kicker">交付与能力分别验收</span><h2>建立独立对照，再决定什么可以交付</h2><p>缺少评测材料时，仅报告已测范围和缺口。原件、专家答案与测试用例只对开发者可见。</p></div>
 <div class="grid3">${blocks
   .map(
     (
       [k, t, sub],
       i
     ) => `<article class="check-slot"><div class="pushrow"><div class="topic-letter">0${i + 1}</div>${s.checks[k] ? pill('已准备', 'green') : pill('缺少基准', 'amber')}</div><h3>${t}</h3><p>${sub}</p>
 <div class="actions">${review() ? btn('upload', '导入', 'upload', 'slim', k) : ''}${k === 'rubric' || (k === 'probes' && U.s.extension.samples) ? btn('file', '下载样表', 'download', 'slim', k) : ''}</div></article>`
   )
   .join('')}</div>
 <div class="actions">${review() ? btn('assessStart', '开始评测', 'play', 'primary') : U.info.demoUser ? btn('switch', '切换为演示开发者', 'swap', 'primary', 'developer') : ''}</div>
 </section>`;
}
function header() {
  const s = U.s,
    rep = r();
  const title = titlebar(
    '双轨评测',
    '交付稿逐项核对，本体用独立案例回放。两条结果分别判定。',
    btn('methodology', '评分说明', 'info') +
      btn('assessStart', review() ? '运行评测' : '评测设置', 'play', 'primary')
  );
  if (!rep) return title;
  const choose = `<select aria-label="选择评测记录" id="run-id">${opts(
    s.reports.map((x) => [x.id, chooseReport(x)]),
    rep.id
  )}</select>`;
  return (
    title +
    `<div class="report-nav">${tabbar(
      'rTab',
      [
        ['delivery', '交付物', 'ppt'],
        ['ontology', '本体', 'graph'],
        ['diagnose', '联合诊断', 'flow'],
        ['history', '版本对比', 'time'],
      ],
      U.reportTab
    )}
 <div class="actions">${choose}${ico('exportReport', 'download', '导出评测记录')}${ico('printReport', 'file', '下载可打印报告')}</div></div>`
  );
}
function context() {
  const a = r(),
    d = a.delivery;
  const msg = [
    modeName(a.policy, d.deliveryMode),
    a.demo ? '合成示例' : '',
    d.alignment === 'definition' ? '按所选交付定义逐页核对，无原稿还原分' : '',
    d.regression ? '初始稿版式回归，不能替代独立客户验收' : '',
    d.referenceCaution || (d.trainingOverlap ? '参照与学习或输入资料重复，只计回归观察，需另备独立对照' : ''),
    !d.trusted ? '外部文稿没有可信血缘' : '',
    ...(d.referenceNotes || []).slice(0, 2),
    !current() ? '本次为 r' + a.rev + ' 的快照，当前项目已更新至 r' + U.s.rev : '',
  ].filter(Boolean);
  return `<div class="run-meta"><span class="minirow">${ic('lock', 14)} ${esc(cut(a.target, 52))} · r${a.rev} · 通过线 ${a.threshold} 分</span><div class="actions">${btn('reportBasis', '基准与版本', '', 'link slim')}</div></div>
 ${msg.length ? `<div class="run-note">${ic('info', 15)} <span>${esc(msg.join('　·　'))}</span></div>` : ''}`;
}
function summary(kind) {
  const a = r()[kind],
    delivery = kind === 'delivery',
    percentUsed = delivery ? a.coverage : a.measured;
  const jobs = delivery
    ? Object.keys(a.weights).map((k) => ({
        k,
        score: a.factors[k],
        name: k === 'fidelity' && a.alignment === 'definition' ? '编排与样式' : types[k],
        weight: a.weights[k],
        hint:
          k === 'fidelity'
            ? a.pages.length + (a.alignment === 'definition' ? ' 页核对' : ' 组页面')
            : k === 'visual' ? a.visualQuality.task.label + ' · ' + a.visualQuality.total + ' 页'
            : a[k].passed + ' / ' + a[k].total + ' 通过',
        pending: k === 'visual' ? a.visualQuality.state === 'review' : k === 'elements' && !!a.elements.awaiting,
      }))
    : a.coverage.map((g, i) => ({ ...g, k: i, hint: g.passed + ' / ' + g.count + ' 通过' }));
  const other = r()[delivery ? 'ontology' : 'delivery'];
  let blocks = delivery ? a.blockers : a.critical;
  const waiting = delivery && a.elements.awaiting;
  let missing = delivery
    ? Object.keys(a.weights)
        .filter((k) => a.factors[k] == null)
        .map((k) =>
          k === 'elements' && waiting
            ? '专家要素尚有 ' +
              waiting +
              ' 条待判读，分项范围 ' +
              a.elements.range.map((x) => num(x)).join(' 至 ') +
              ' 分'
            : types[k] + (k === 'visual' && a.visualQuality.state === 'review' ? '待判读' : '未测')
        )
    : a.missing;
  const low = (a.below || []).map((k) => types[k] || k);
  const subtitle =
    (delivery ? '交付物得分' : '本体能力得分') +
    (percentUsed !== 100 && a.score != null ? ' · 仅已测项' : '');
  return `<div class="score-grid">
 <div class="score-hero card">
 <div class="lead-score"><div class="pushrow"><b>${subtitle}</b>${badge(a.state)}</div>
 <div class="score-value">${num(a.score)}${a.score != null ? '<small> / 100</small>' : ''}</div>
 <small>权重覆盖 ${percentUsed}% · ${blocks.length} 项阻断</small>
 </div>
 <div class="factors ${delivery ? '' : 'four'}">${jobs.map((m) => `<button class="factor" data-act="reportFactor" data-arg="${m.k}"><div class="pushrow"><b>${m.name}</b><small>${m.weight}%</small></div><strong>${m.pending ? '待核' : num(m.score)}</strong>${bar(m.score, delivery ? '' : 'violet')}<small>${m.pending ? '待人工判读' : m.score == null ? '此项未测' : m.hint}</small></button>`).join('')}</div>
 </div><button class="card other-score" data-act="rTab" data-arg="${delivery ? 'ontology' : 'delivery'}"><div class="pushrow"><b>${delivery ? '本体能力' : '交付物'}</b>${ic('next', 17)}</div><strong>${num(other.score)}</strong><span>${badge(other.state)}</span></button>
 </div>
 ${blocks.length ? tip('阻断验收　' + blocks.slice(0, 5).join('、') + (blocks.length > 5 ? ' 等 ' + blocks.length + ' 项' : ''), 'warn') : ''}
  ${low.length ? tip('未达到单项通过线 ' + r().threshold + ' 分　' + low.join('、'), 'warn') : ''}
 ${missing?.length ? tip('覆盖缺口　' + missing.join('、'), 'warn') : ''}`;
}
function valueText(row, side) {
  const v = row.reading?.[side] ?? row[side];
  if (row.op === 'number' && side === 'expected')
    return display(v) + ' ' + row.unit + (row.tolerance ? ' ± ' + row.tolerance : '');
  if (!row.op && !row.kind) return words[v] || display(v);
  if (row.kind === 'record_case') return v === true ? '接受实例' : v === false ? '拒绝实例' : display(v);
  if (v === null) return '未知（空值）';
  if (v === '') return row.op === 'exists' ? '存在即可' : '空';
  return display(v);
}
const rowBadge = (row) =>
  pill(
    row.pass === null ? '待判读' : row.pass ? '通过' : row.critical ? '关键项失败' : '未通过',
    row.pass === null ? 'amber' : row.pass ? 'green' : row.critical ? 'red' : 'amber'
  );
const reviewNote = (row) =>
  row.review ? row.review.actor + ' · ' + row.review.percent + '% · ' + row.review.reason : '';
function sceneResults(scenes) {
  if (!scenes?.length) return '';
  return `<section class="scene-summary"><div class="pushrow"><h3>同一场景是否交代完整</h3><small>先定位，再核对 · 不跨页借分</small></div>
 <div class="scene-list">${scenes
   .map(
     (s, i) => `<button type="button" data-act="sceneInfo" data-arg="${i}">
 <div class="pushrow"><b>${esc(s.name)}</b>${pill(s.passed + ' / ' + s.rows.length + ' 通过', s.passed === s.rows.length ? 'green' : 'amber')}</div>
 <small>${s.candidates.length === 1 ? 'P' + s.candidates[0] : s.candidates.length ? '匹配多页' : '无法定位'}　·　${esc(cut(s.anchors.join(' ＋ '), 64))}</small></button>`
   )
   .join('')}</div></section>`;
}
function sceneInfo(index) {
  const group = r().delivery.elements.scenes[+index],
    rows = r().delivery.elements.rows;
  modal(
    group.name + ' · 同页核查',
    `<div class="vstack"><div><h4>同时满足以下条件</h4><p>${esc(group.anchors.join(' ＋ '))}</p>
 ${group.candidates.length === 1 ? tip('定位到第 ' + group.candidates[0] + ' 页。本组所有判断只看这一页。') : tip(group.candidates.length ? '有多个候选页，请继续补充识别条件。 ' + group.candidates.map((n) => 'P' + n).join('、') : '没有一页同时满足所有定位条件。', 'warn')}</div>
 ${group.rows
   .map((i) => {
     const row = rows[i];
     return `<button class="scene-item" data-act="rowInfo" data-arg="elements/${i}"><div class="pushrow"><b>${esc(row.label)}</b>${rowBadge(row)}</div><p>${esc(row.why || cut(valueText(row, 'actual'), 120))}</p></button>`;
   })
   .join('')}
 <small>点开条目查看判定明细。这里汇总已有要素，不重复计分。</small></div>`
  );
}
function withReading(group, row, index) {
  const reading = group === 'ontology' && r().probeReadings?.[index];
  return reading ? { ...row, reading } : row;
}
function ruleTable(group) {
  let data = group === 'ontology' ? r().ontology : r().delivery[group];
  const ontology = group === 'ontology',
    all = data.rows;
  if (!all.length)
    return empty(
      group === 'ontology'
        ? '未配置本体能力用例'
        : group === 'evidence'
          ? '未取得可信原始依据'
          : '未导入专家要素表',
      '当前分项不计为满分，请补齐对照再验收。',
      'score'
    );
  const rows = all
    .map((v, i) => ({ ...withReading(group, v, i), i }))
    .filter((v) => !U.family || !ontology || v.family === U.family)
    .filter((v) => !U.onlyFail || !v.pass)
    .sort((a, b) => (a.pass ?? -1) - (b.pass ?? -1) || b.critical - a.critical || b.deduction - a.deduction);
  const tools =
    sceneResults(data.scenes) +
    `<div class="pushrow rule-tools">
 <div class="inline">${ontology ? `<select id="family" aria-label="能力分组">${opts([['', '全部能力'], ...data.coverage.map((g) => g.name)], U.family)}</select>` : ''}
 <span>${data.passed} / ${data.total} 通过</span>${data.awaiting ? pill(data.awaiting + ' 条待判读', 'amber') : ''}${data.critical?.length ? pill('关键失败 ' + data.critical.length, 'red') : ''}</div>
 <label class="check"><input type="checkbox" id="only-fail" ${U.onlyFail ? 'checked' : ''}>只看未通过</label></div>`;
  return (
    tools +
    (!rows.length
      ? empty('当前筛选没有失败项', '可取消筛选查看全部判定。', 'check')
      : `<div class="report-table-wrap"><table class="simple-table rules">
 <thead><tr><th>${ontology ? '能力用例' : '要素与位置'}</th><th>期望</th><th>实际</th><th>结论与扣分原因</th><th>${ontology ? '本体扣分' : '分项扣分'}</th><th></th></tr></thead>
 <tbody>${rows
   .map(
     (row) => `<tr data-result="${row.pass ? 'pass' : 'fail'}">
 <td><button data-act="rowInfo" data-arg="${group}/${row.i}"><b>${esc(cut(row.label, 80))}</b><small>${esc(ontology ? kinds[row.kind] : [row.group, row.pageNumber ? 'P' + row.pageNumber : row.page === '*' ? '待定位' : row.page, row.row ? '表内第 ' + row.row + ' 行' : '', rules[row.op]].filter(Boolean).join(' · '))}</small></button></td>
 <td>${esc(cut(valueText(row, 'expected'), 60))}</td><td>${esc(cut(valueText(row, 'actual'), 80))}</td>
 <td><div class="inline">${rowBadge(row)}</div>
 ${row.review ? `<p>${esc(cut(reviewNote(row), 100))}</p>` : !row.pass ? `<p>${esc(row.why)}</p>${row.hint ? `<small>${esc(row.hint)}</small>` : ''}` : ''}</td>
 <td class="deduct">${row.pass === null ? '待定' : row.pass ? '—' : '−' + num(row.deduction)}</td>
 <td>${ico('rowInfo', 'right', '查看判定明细', group + '/' + row.i)}</td></tr>`
   )
   .join('')}</tbody></table></div>`)
  );
}
function judging(row) {
  if (!review()) return tip('请使用开发者身份判读。');
  if (!current()) return tip('项目已经更新，请先运行新评测。');
  return `<form data-form="judge" class="vform judge-form">
 <input type="hidden" name="row" value="${row.row}"><input type="hidden" name="report" value="${esc(r().id)}">
 <div class="pushrow"><h3>${row.review ? '重新判读' : '按要素表判读'}</h3>${pill('P' + row.pageNumber + ' · 第 ' + row.row + ' 行')}</div>
 <small>明确指出依据和缺口。每次判读都生成新报告。</small>
 ${label('满足程度', `<select required name="percent">${opts(reviewOptions(U.s.scoringPolicy), '')}</select>`)}
 ${label('判读理由', '<textarea required name="reason" rows="3" maxlength="900" placeholder="引用页面证据，说明哪些条件已满足、哪些还缺失。"></textarea>')}
 <div class="actions end">${submit('记录判读并复算')}</div></form>`;
}
function rowInfo(arg) {
  const [g, id] = arg.split('/');
  const data = g === 'ontology' ? r().ontology : r().delivery[g];
  const row = withReading(g, data.rows[+id], +id);
  const out = row.object || row.start || row.decision;
  modal(
    row.label,
    `<div class="vstack">
 <div class="actions">${rowBadge(row)}${pill(kinds[row.kind] || rules[row.op] || '可核对来源')}${pill('权重 ' + row.weight)}${row.critical ? pill('关键项', 'red') : ''}${row.pass === false ? pill('扣 ' + num(row.deduction) + ' 分', 'red') : ''}</div>
 ${
   row.input
     ? `<div><h4>独立输入</h4><div class="operand">${Object.entries(row.input)
         .map(([k, v]) => `<span>${esc(U.s.facts[k]?.label || k)} <b>${esc(cut(display(v), 240))}</b></span>`)
         .join('')}</div></div>`
     : ''
 }
 <div class="grid2"><div><h4>期望</h4><div class="formula">${esc(valueText(row, 'expected'))}</div></div><div><h4>实测</h4><div class="formula">${esc(valueText(row, 'actual'))}</div></div></div>
 ${row.review ? tip(reviewNote(row)) : row.why ? tip(row.why, 'warn') : row.note ? tip(row.note) : ''}
 ${row.truncated ? tip('这里只显示前 3000 字，请核对完整原件。', 'warn') : ''}
 ${row.op === 'judge' && (row.pass === null || row.review) ? judging(row) : ''}
 ${row.hint ? `<p>${esc(row.hint)}</p>` : ''}
 ${row.token ? `<code>${esc(row.token)}</code>` : ''}
 <div class="actions">
 ${tokenValid(row.token) ? btn('openTrace', '查看证据', 'flow', '', row.token) + btn('openSlide', '回到画布', 'edit', 'primary', row.token) : ''}
 ${out && subject(out) ? btn('openObject', '查看当前定义', 'graph', '', out) : ''}
 ${g === 'elements' && row.pass === false ? btn('rTab', '联合诊断', 'target', '', 'diagnose') : ''}
 </div><details><summary>原始判定记录</summary><pre class="prose">${esc(JSON.stringify(row, null, 2))}</pre></details></div>`
  );
}
function pageComparison() {
  const d = r().delivery;
  const diagnostic = d.deliveryMode === 'autonomous';
  if (d.alignment === 'definition') return layoutChecks(d.composition, current());
  if (!d.pages.length) return empty('未登记参考原稿', '导入一份独立的 PPTX 后，可逐页核对差异。', 'ppt');
  const missed = d.pages.filter((x) => !x.actual).length,
    extra = d.pages.filter((x) => !x.gold).length;
  const rows = d.pages.map((p, i) => ({ ...p, i })).filter((v) => !U.pageFailures || v.score < 100 || ['different','review'].includes(v.semantic));
  if (U.pageOrder) rows.sort((a, b) => a.score - b.score);
  return `<div class="page-check-header"><div><h3>${combine() ? '原稿与实际渲染对照' : '文稿结构对照'}</h3><p>${diagnostic ? '自主出稿只把差异用于排查。' : ''}${combine() ? esc(r().policy?.rendering || '请查看当次评分规则。') + '点击查看差异图。' : '当前仅核对原生文字、布局与图形。示意缩略图没有还原实际字体和图片。'}</p></div><div class="actions">${pill((diagnostic ? '原稿未配对 ' : '缺页 ') + missed, missed && !diagnostic ? 'red' : '')}${pill((diagnostic ? '成品未配对 ' : '额外页 ') + extra, extra && !diagnostic ? 'amber' : '')}</div></div>
 <div class="pushrow rule-tools"><span>${d.alignment === 'content' ? '按内容一对一匹配' : '按页序比较'} · ${d.pages.length} 组</span><div class="actions"><label class="check"><input id="only-page-diff" type="checkbox" ${U.pageFailures ? 'checked' : ''}>只看差异</label>${btn('pageOrder', U.pageOrder ? '恢复页序' : '低分优先', 'filter', 'slim')}</div></div>
 <div class="page-scores">${
   rows
     .map(
       (p) => `<button class="page-score" data-act="comparePage" data-arg="${p.i}">
 <div class="number-pair"><b>${p.gold ? 'P' + p.gold.number : '—'}</b>${ic('arrow', 14)}<b>${p.actual ? 'P' + p.actual.number : '—'}</b></div>
 <div class="page-changes"><b>${esc(cut((p.gold || p.actual).title, 84))}</b><small>${diagnostic && !(p.gold && p.actual) ? pill('未配对') : p.semantic ? semantic(p) : ''} ${esc(p.why.join(' · ') || '在本次比较维度内一致')}</small></div>
 ${bar(p.score, paint(p.score))}<strong class="txt-${paint(p.score)}">${num(p.score)}</strong>${ic('right', 16)}</button>`
     )
     .join('') || empty('本次没有检测到差异', '', 'check')
 }</div>`;
}
function firstMeasured({ delivery: d }) {
  if (!d.elements.total && d.visualQuality && d.deliveryMode === 'autonomous') return 'visual';
  return d.elements.total
    ? 'elements'
    : d.pages.length
      ? 'fidelity'
      : d.evidence.total
        ? 'evidence'
        : 'elements';
}
function visualReview(d) {
  const q = d.visualQuality;
  if (!q) return '';
  const editable = review() && current() && d.deliveryMode === 'autonomous' && q.images.length;
  return visualPanel(q, {graded:d.deliveryMode === 'autonomous'}) + (editable ? `<form class="vform vq-vote" data-form="judgeVisual">
    <h3>人工判读视觉质量</h3>
    ${label('满足程度', `<select name="percent" required>${opts(reviewOptions(r().policy), '')}</select>`)}
    ${label('判读依据', '<textarea name="reason" maxlength="600" required placeholder="说明页码、可读性和对使用场景的影响"></textarea>')}
    <div class="actions end">${submit('保存判读并重算')}</div></form>` : '');
}
function delivery() {
  const sub = U.reportSection || 'elements';
  const d = r().delivery;
  const tabs = [
    ['elements', '专家要素 ' + d.elements.total],
    ...(d.visualQuality ? [['visual', '视觉质量 ' + d.visualQuality.total]] : []),
    ['fidelity', (d.alignment === 'definition' ? '编排与样式 ' : d.deliveryMode === 'autonomous' ? '原稿对照 · 仅参考 ' : '逐页还原 ') + d.pages.length],
    ['evidence', '证据覆盖 ' + d.evidence.total],
  ];
  return (
    summary('delivery') + dimensions(d) +
    `<article class="card check-rows"><div class="check-tabs">${tabbar('rSection', tabs, sub)}${btn('assessStart', '管理基准', 'filter', 'slim')}</div>
 ${sub === 'fidelity' ? pageComparison() : sub === 'visual' ? visualReview(d) : ruleTable(sub)}</article>`
  );
}
function ontology() {
  const o = r().ontology;
  return (
    summary('ontology') +
    `<div class="card decision-tests"><div class="pushrow"><h3>决策测试覆盖</h3>${btn('diagList', '结构提醒 ' + o.diagnostics.length, 'info', 'slim')}</div>
 <div class="test-slices">${o.decisions.map((d) => `<article><div class="pushrow"><b>${esc(d.name)}</b>${ico('openObject', 'next', '查看当前定义', d.id)}</div>${bar(d.count ? (100 * d.passed) / d.count : 0, 'violet')}<small>${d.count ? d.passed + ' / ' + d.count + ' 回放通过 · ' + d.outcomes + ' 种期望结果' : '缺少决策回放'}</small>${d.pairs?.length ? btn('pairTests', '条件对照 · ' + d.pairs.length + ' 组', 'swap', 'slim', d.id) : ''}</article>`).join('') || '<small>未声明决策事项，核对独立映射或实例用例。</small>'}</div></div>
 <article class="card check-rows">${ruleTable('ontology')}</article>`
  );
}
function diagnosis() {
  const rep = r(),
    d = rep.delivery,
    o = rep.ontology,
    items = rep.diagnosis || [];
  const verdict = rep.business && rep.business.state !== 'pass'
    ? '独立业务验收' + businessLabel(rep.business) + '。'
    : '';
  const currentNote = d.elements.awaiting
    ? '还有 ' + d.elements.awaiting + ' 项需要按要素表判读。'
    : !items.length
      ? d.elements.total
        ? '交付要素表所列项均已通过。'
        : rep.business ? '可在下方回查本稿的业务判据。' : '没有可用于联合定位的专家要素表。'
      : '按每条交付失败项，交叉查看原始证据、引用路径与独立用例。';
  return `<article class="card diagnose-intro"><div class="inline">${pill('交付物 · ' + words[d.state], d.state === 'pass' ? 'green' : 'amber')}${ic('arrow', 15)}${pill('本体 · ' + words[o.state], o.state === 'pass' ? 'green' : 'amber')}</div><h2>${esc(verdict + currentNote)}</h2>
 <p>检查顺序由可见证据决定。未观察到的模型思路无法倒推。相关用例通过只说明这些条件已测，仍需要保留失败案例做回放。</p></article>
 ${businessView(rep.business, true, rep.layerReview, [
    btn('rTab','查看本体用例','graph','slim','ontology'),
    btn('rSection','查看原始依据','flow','slim','evidence'),
    btn('rSection','查看文件对照','ppt','slim','fidelity'),
  ])}
 ${items
   .map(
     (
       q
     ) => `<article class="card diagnose-row"><div class="pushrow"><div class="inline">${pill(groups[q.group], q.group === 'schema' ? 'violet' : 'blue')}<h3>${esc(q.label)}</h3></div><small>要素表第 ${q.row} 行</small></div><p>${esc(q.why)}</p>
 <div class="actions">${tokenValid(q.token) ? btn('openTrace', '当前证据路径', 'flow', 'slim', q.token) : ''}
 ${q.objects
   .filter((k) => subject(k))
   .map((k) => btn('openObject', subject(k).label || k, 'graph', 'slim', k))
   .join('')}
 ${q.objects
   .filter((k) => isDecision(k))
   .slice(0, 1)
   .map((k) => btn('askObject', '访谈补证', 'interview', 'slim', k))
   .join('')}</div>
 ${q.tests.length ? `<details><summary>${q.tests.length} 条关联用例，${q.failed.length} 条未通过</summary><p>${esc(q.tests.join('　·　'))}</p></details>` : ''}</article>`
   )
   .join('')}
 ${d.blockers.length ? tip('本次交付的全部阻断项包括 ' + d.blockers.join('、'), 'warn') : ''}
 <div class="actions">${btn('rSection', '核对逐页差异', 'ppt', '', 'fidelity')}${btn('rTab', '核对本体能力', 'graph', '', 'ontology')}</div>`;
}

const reportBy = (id) => call('report?' + query({ id }));
function delta(current, old) {
  if (current == null || old == null) return pill('无法比较');
  let d = +(current - old).toFixed(2);
  return pill((d > 0 ? '+' : '') + d + ' 分', d > 0 ? 'green' : d < 0 ? 'red' : '');
}
function comparison() {
  const prev = U.previous,
    rep = r();
  const allowed = U.s.reports.filter((x) => x.id !== rep.id && x.basis === rep.basis);
  const sideBySide = prev?.basis === rep.basis && prev.id !== rep.id;
  const coverageChanged =
    sideBySide &&
    (prev.delivery.coverage !== rep.delivery.coverage || prev.ontology.measured !== rep.ontology.measured);
  const axes = ['delivery', 'ontology'];
  return `<article class="card boxed vstack"><div class="pushrow"><h3>对比两次评测</h3>${pill(allowed.length + ' 次可比记录')}</div>
 <p>相同的要素表、参照稿、能力集、评分版本、渲染方式、对齐策略和阈值才可比较。差异反映观测结果，输入与输出版本可能同时变化。</p>
 ${allowed.length ? `<select id="compare-run" aria-label="选取基线记录">${opts([['', '选择对比基线'], ...allowed.map((a) => [a.id, chooseReport(a)])], prev?.id)}</select>` : tip('当前记录没有同口径的其他结果。更改输入或方案后用同一组对照重测。')}
 ${
   sideBySide
     ? `<div class="grid2">${axes.map((k, i) => `<article class="delta-card"><b>${i ? '本体能力' : '交付物'}</b><div class="inline">${num(prev[k].score)} ${ic('arrow', 16)} ${num(rep[k].score)}${coverageChanged ? pill('覆盖不同') : delta(rep[k].score, prev[k].score)}</div></article>`).join('')}</div>
 <div class="vstack">${axes
   .map((k, i) => {
     const before = i ? prev.ontology.rows : prev.delivery.elements.rows,
       after = i ? rep.ontology.rows : rep.delivery.elements.rows;
     return `<div><h4>${i ? '能力用例' : '专家要素'}判定变化</h4>${after.map((v, j) => (before[j] && v.pass !== before[j].pass ? `<div class="def-line"><span>${esc(v.label)}</span>${rowBadge(v)}</div>` : '')).join('') || '<small>没有判定变化。</small>'}</div>`;
   })
   .join('')}</div>`
     : ''
 }</article>
 <article class="card boxed"><div class="pushrow"><h3>评测历史</h3>${pill('仅显示最近 60 次')}</div>
 ${U.s.reports
   .map(
     (
       v
     ) => `<button class="run-row" data-act="switchRun" data-arg="${v.id}"><span><b>${esc(chooseReport(v))}</b><small>${esc(v.actor)} · ${esc(v.id)}</small></span>
 ${pill(v.id === rep.id ? '当前报告' : v.basis === rep.basis ? '同口径' : '口径不同', v.id === rep.id ? 'blue' : '')}<b>交付 ${num(v.delivery)}</b><b>本体 ${num(v.ontology)}</b>${ic('right', 15)}</button>`
   )
   .join('')}</article>`;
}
function appChecks(rep) {
  if (!rep.applicationChecks?.length) return '';
  const track = U.reportTab;
  const rows = rep.applicationChecks.filter((x) => x.track === track);
  if (!rows.length) return '';
  return `<section class="card boxed app-checks"><h3>应用补充验收</h3>${rows
    .map(
      (x) =>
        `<div class="history-row">${x.pass === null ? pill('待核', 'amber') : x.pass ? pill('通过', 'green') : pill('阻断', 'red')}<div><b>${esc(x.label)}</b><small>${esc(x.reason)}</small></div></div>`
    )
    .join('')}<small>单独判定，不重复计分。</small></section>`;
}
const agentBoard = () => U.s.agentRun && (U.s.role !== 'developer' || !U.referenceScore);
export function report() {
  if (agentBoard()) return agentReport();
  if (!access())
    return `${titlebar('双轨评测', '对照与报告由开发者保管。')}<div class="blocked">${empty('需要审核权限', '提交当前工作稿后，请由开发者对照独立验收资料。', 'lock')}${btn('account', '账号与身份', 'user')}</div>`;
  const rep = r();
  let body = !rep
    ? U.s.reports.length
      ? empty('正在读取评测记录…')
      : setup()
    : context() + scorecard(rep.ontology.capability, rep, !current()) +
      (U.reportTab === 'diagnose' ? '' : rep.layerReview
        ? `<div class="card lr-entry pushrow"><b>${rep.business ? '独立业务验收 · ' + esc(businessLabel(rep.business)) : '本稿证据'}</b>${btn('rTab','按环节查看联合诊断','flow','slim','diagnose')}</div>`
        : businessView(rep.business, true)) +
      { delivery, ontology, diagnose: diagnosis, history: comparison }[U.reportTab]() +
      appChecks(rep);
  return (
    header() +
    (U.s.agentRun ? `<div class="ar-back">${btn('leaveReference','返回交付评测','back','link slim')}</div>` : '') +
    `<div class="report-body scroll"  data-scroll="report-${U.reportTab}-${rep?.id || 'start'}"><div class="report-limit">${body}</div></div>`
  );
}
export function afterReport() {
  if (agentBoard()) {
    const root = $('#project-execution');
    if (root && U.s.execution) mountDecisions(root, U.s.execution);
    return;
  }
  if (r()) mountViewer($('.report-body'), index => call('image?' + query({id:r().id, index, side:'visual'}), null, true));
  const key = U.s.reports[0]?.id;
  if (!access() || r() || !key || U.reportLoading) return;
  const pid = U.pid;
  U.reportLoading = key;
  reportBy(key)
    .then((x) => {
      if (U.pid === pid && U.reportLoading === key && access()) {
        U.report = x;
        U.reportSection = firstMeasured(x);
        if (U.view === 'report') U.render();
      }
    })
    .catch((e) => toast(e.message, true))
    .finally(() => (U.reportLoading = null));
}
function setupRun() {
  if (!review()) {
    modal(
      '评测资料由开发者管理',
      `<p>开发者可单独导入专家要素表、参考文稿、独立能力用例和外部作品，运行并保存报告。</p><div class="actions end">${U.info.demoUser ? btn('reviewMode', '切换为演示开发者', 'swap', 'primary') : btn('account', '登录开发者账号', 'lock', 'primary')}</div>`,
      'small'
    );
    return;
  }
  const selected = U.s.checks,
    policy = U.s.scoringPolicy,
    task = r()?.delivery.visualQuality?.task,
    external = Object.values(U.s.docs).filter((d) => d.role === 'submission');
  modal(
    '运行双轨评测 · r' + U.s.rev,
    `<form data-form="assess" class="vform">
 <div><h3>独立对照</h3>${['rubric', 'gold', 'probes']
   .map((k) => {
     const v = selected[k];
     return `<div class="history-row"><div><b>${words[k]}</b><small>${v ? esc(v.name + ' · ' + (v.pages ? v.pages + ' 页' : v.count + ' 项')) : k === 'gold' ? '自主出稿及按交付定义核对时可不提供原件' : '未导入，本项会标为缺少覆盖'}</small></div>
  ${k === 'rubric' || (k === 'probes' && U.s.extension.samples) ? btn('sample', '样表', 'download', 'link slim', k) : ''}${v ? ico('downloadDoc', 'file', '下载当前对照', v.ref) : ''}${btn('upload', v ? '换一版' : '导入', 'upload', 'slim', k)}</div>`;
   })
   .join('')}</div>
 <div class="pushrow"><small>要在同一页交代条件、动作和结果，可用同页组定位。</small>${U.s.extension.samples ? btn('sample', '同页组样表', 'download', 'slim', 'scenes') : ''}</div>
 <div class="pushrow"><h3>受测文稿</h3>${btn('upload', '导入外部 PPTX', 'upload', 'slim', 'submission')}</div>
 <select name="submission" id="run-target" aria-label="受测文稿">${opts([['', '当前工作稿 · r' + U.s.rev], ...external.map((d) => [d.ref, d.name + ' · ' + d.ref])], U.submission || '')}</select>
 <div class="pushrow"><small>目录列出标题、代号、表格单元格和实际值，不预填标准答案。</small>${btn('targetCatalog', '要素定位表', 'download', 'slim')}</div>
 <div class="grid2">
 ${label('交付约定', `<select name="deliveryMode" required>${opts(policy.deliveryModes, r()?.delivery.deliveryMode || policy.mode)}</select>`)}
 ${label(
   '页面匹配',
   `<select name="alignment" id="run-alignment">${opts(
     [
       ...(U.s.publication?.bound ? [['definition', '按交付定义 · 编排与样式']] : []),
       ['content', '按内容一对一匹配'],
       ['index', '按原始页码 · 仅诊断'],
     ],
     U.submission || !U.s.publication?.bound
       ? 'content'
       : r()?.delivery.alignment || (selected.gold ? 'content' : 'definition')
   )}</select>`
 )}
 ${label('视觉使用场景', `<select name="visualProfile">${opts(policy.visualProfiles, task?.profile)}</select>`)}
 ${label('通过线（两轨分别适用）', `<input type="number" name="threshold" min="1" max="100" step="0.1" value="${r()?.threshold ?? policy.threshold}" required>`)}</div>
 ${label('用途补充（可选）', `<input name="visualGoal" maxlength="240" placeholder="例如，给业务负责人投屏汇报，优先突出关键结论" value="${esc(task?.goal || '')}">`)}
 ${tip('自主出稿由审核人看成品页图判读视觉质量。指定模板还原还要核对原稿、布局和样式。')}
 ${U.info.canRender ? `<label class="check"><input type="checkbox" name="render" id="render-local" ${U.submission ? 'disabled' : 'checked'}>使用本机渲染当前工作稿（已有页面图会复用）</label>` : ''}
 ${U.s.vision?.enabled ? `<label class="check"><input type="checkbox" name="visualQuality">${esc(visionConsent(U.s.vision))}</label>` : '<small>' + esc(U.s.vision?.reason || '未启用视觉模型，可人工判读已登记的页图。') + '</small>'}
 ${U.s.vision?.enabled && selected.gold ? `<label class="check"><input type="checkbox" name="multimodal">${U.s.vision.remote ? '允许将参考稿与受测稿的页图发送给 dsh Flash 进行双图比对' : '使用本机 MLX 双图比对'}（需先登记参考稿渲染图）</label>` : ''}
 ${tip('外部 PPTX 直接核对文稿结构。已登记两侧页面图时，自动增加渲染相似度。外部文件不会由网页服务启动 Office 打开。')}
 <div class="actions end">${btn('close', '取消')}${submit('开始评测')}</div><div id="run-feedback" role="status" hidden>正在解析文稿、核对依据并回放用例…</div></form>`
  );
  syncAlignment();
}
function syncAlignment() {
  const f = $('#run-alignment').form.elements;
  const definition = f.alignment.value === 'definition';
  f.deliveryMode.disabled = definition;
  if (f.multimodal) {
    f.multimodal.disabled = definition;
    if (definition) f.multimodal.checked = false;
  }
}
function basis() {
  const a = r();
  modal(
    '基准与版本',
    `<div class="vstack">
 ${tip('每份报告固定记录这次使用的文稿、定义和对照摘要。历史报告不随工作稿改变。')}
 <h3>${esc(a.target)} · r${a.rev}</h3><p>${date(a.time)} · ${esc(a.actor)} · ${esc(a.engine)} · 通过线 ${a.threshold}</p>
 ${Object.entries({ ...a.sources, output: a.fileDigest, ontology: a.ontologyDigest, basis: a.basis })
   .map(
     ([k, v]) =>
       `<div><b>${words[k] || { output: '受测 PPTX', ontology: '本体和规则', basis: '评测口径' }[k]}</b><div class="mono">${esc(v)}</div></div>`
   )
   .join('')}
 <details><summary>本次项目选版</summary><pre class="prose">${esc(JSON.stringify(a.selection, null, 2))}</pre></details>
 </div>`
  );
}
function methodology() {
  const policy = r() ? r().policy : U.s.scoringPolicy;
  const details = (rows) => rows.filter(Boolean).map((v) => '<p>' + esc(v) + '</p>').join('');
  modal(
    '评分方法',
    '<article class="scoring-note">' +
      (policy
        ? '<h3>交付物</h3>' +
          details([policy.delivery, policy.visual, policy.alignment, policy.structure, policy.rendering]) +
          '<h3>本体</h3>' + details([policy.ontology]) +
          '<h3>放行条件</h3>' + details([policy.gates])
        : details(['这份旧报告没有附带评分说明。请查看当次记录的分项权重与通过线。'])) +
      tip('结构和还原度仅用于定位差异。请独立核实业务结论和原始依据。', 'warn') +
      '</article>'
  );
}
function sketch(p) {
  if (!p) return empty('缺少对应页', '', 'ppt');
  return `<svg viewBox="0 0 480 270" class="sketch" role="img" aria-label="原生要素位置示意"><rect width="480" height="270" fill="white"/>
 ${p.shapes
   .map(([k, x, y, w, h, c, t]) => {
     const color = /^[0-9A-Fa-f]{6}$/.test(c) ? '#' + c : '#9fb3d4';
     return k === 'line'
       ? `<path d="M${480 * x} ${270 * y} l${480 * w} ${270 * h}" stroke="${color}" fill="none"/>`
       : `<rect x="${x * 480}" y="${y * 270}" width="${Math.max(0.5, w * 480)}" height="${Math.max(0.5, h * 270)}" fill="${color}" opacity=".22" stroke="#7186ae" stroke-width=".4"/>${t ? `<text x="${x * 480 + 2}" y="${(y + h / 2) * 270 + 3}" font-size="8" fill="#1a3659">${esc(cut(t, Math.max(1, Math.floor(w * 57))))}</text>` : ''}`;
   })
   .join('')}</svg>`;
}
let blobUrls = [];
function revoke() {
  blobUrls.forEach((url) => URL.revokeObjectURL(url));
  blobUrls = [];
}
$('#modal').addEventListener('close', revoke);
function comparePage(index) {
  const i = +index,
    p = r().delivery.pages[i],
    diff = !!p.visual;
  const frame = (
    k,
    title
  ) => `<article class="compare-side"><div class="pushrow"><b>${title}</b><small>${p[k] ? '第 ' + p[k].number + ' 页 · ' + p[k].count + ' 个要素' : '未匹配'}</small></div>
 ${p[k]?.image ? `<img id="img-${k}" alt="${title}">` : sketch(p[k])}
 <p>${esc(p[k]?.title || '')}</p></article>`;
  const scores = p.factors.map((s, j) => [['文字与数字', '位置与尺寸', '类型与图像'][j], s]);
  if (diff) scores.push(['渲染相似度', p.visual.score]);
  revoke();
  modal(
    '页面对照 · ' +
      num(p.score) +
      ' 分　' +
      ({ index: '按页码', content: '内容匹配', anchor: '稳定页标', unmatched: '缺少对应页', extra: '额外页' }[
        p.match
      ] || ''),
    `<div class="vstack compare-panel"><div class="compare-grid">${frame('gold', '参照稿')}${frame('actual', '受测稿')}</div>
 ${p.semantic?findings(p):''}
 ${
   diff
     ? `<details class="diff-box"><summary>显示实际渲染差异 · 红色为变化像素</summary><img id="img-diff" alt="像素差异图"><small>前景颜色 ${percent(p.visual.ink)} · 轮廓 ${percent(p.visual.edge)} · 画布 ${percent(p.visual.canvas)} · 长宽比 ${percent(p.visual.ratio)}</small></details>`
     : !p.gold || !p.actual
       ? tip(r().delivery.deliveryMode === 'autonomous' ? '未配对只影响原稿对照。请用验收要素核对业务完整性。' : '未找到可靠的对应页，原稿还原度按零分计入。请核对交付范围。', 'warn')
       : tip('未登记双方渲染图。没有页面图的一侧使用形状位置示意。')
 }
 <div class="grid4">${scores.map(([label, v]) => `<div class="score-mini"><small>${label}</small><b>${percent(v)}</b>${bar(v, paint(v))}</div>`).join('')}</div>
 <p>${esc(p.why.join('。') || '在当前比较范围内没有检测到差异。')}</p>
 <div class="actions end">${current() && r().delivery.trusted && p.actual && U.s.pages.some((g) => g.id === p.actual.id) ? btn('openSlide', '打开页面', 'next', '', p.actual.id) : ''}
 ${btn('comparePage', '上一组', 'left', '', i - 1, i === 0 ? 'disabled' : '')}${btn('comparePage', '下一组', 'right', '', i + 1, i === r().delivery.pages.length - 1 ? 'disabled' : '')}</div></div>`,
    'huge'
  );
  // Decoding a diff can outlive this dialog. Keep report switching available.
  for (const side of ['gold', 'actual', 'diff']) {
    const img = $('#img-' + side);
    if (img) loadComparisonImage(img, {id:r().id, index:i, side});
  }
}
async function loadComparisonImage(img, params) {
  try {
    const response = await call('image?' + query(params), null, true);
    const blob = await response.blob();
    if (!img.isConnected || !$('#modal').open || r()?.id !== params.id) return;
    img.src = URL.createObjectURL(blob);
    blobUrls.push(img.src);
  } catch (err) {
    if (img.isConnected && $('#modal').open) img.alt = err.message;
  }
}
async function openRun(id) {
  const picker = $('#run-id');
  if (picker) picker.disabled = true;
  try {
    U.report = await reportBy(id);
    U.previous = null;
    U.family = '';
    U.onlyFail = false;
    U.reportSection = firstMeasured(U.report);
    U.render();
  } finally {
    if (picker?.isConnected) {
      picker.value = r().id;
      picker.disabled = false;
    }
  }
}
function tab(name) {
  close();
  U.reportTab = name;
  U.render();
}
act({
  rTab: tab,
  rSection: (k) => {
    U.reportSection = k;
    U.onlyFail = false;
    tab('delivery');
  },
  switchRun: openRun,
  reportBasis: basis,
  methodology,
  exportReport: () => download('report', { id: r().id }),
  printReport: () => download('reportHtml', { id: r().id }),
  assessStart: setupRun,
  reviewMode: async () => {
    await U.handlers.switch('developer');
    setupRun();
  },
  sceneInfo,
  sample: (k) => download(k),
  targetCatalog: () => download('locations', { ref: $('#run-target').value }),
  rowInfo,
  comparePage,
  reportFactor: (k) => {
    if (U.reportTab === 'delivery') U.reportSection = k;
    else U.family = r().ontology.coverage[k].name;
    U.onlyFail = false;
    U.render();
    $('.check-rows')?.scrollIntoView({ block: 'nearest' });
  },
  pageOrder: () => {
    U.pageOrder = !U.pageOrder;
    U.render();
  },
  diagList: () =>
    modal(
      '结构提醒',
      `<div class="vstack">${tip('结构提醒用于指导补证。并非所有对象都需要决策或动作，因此不按提醒数量扣分。')}
 ${
   r()
     .ontology.diagnostics.map(
       (v) =>
         `<div class="pushrow"><div><b>${esc(subject(v.key)?.label || v.key)}</b><p>${esc(v.detail)}</p></div>${subject(v.key) ? ico('openObject', 'graph', '查看当前对象', v.key) : ''}</div>`
     )
     .join('') || empty('没有结构提醒', '', 'check')
 }</div>`
    ),
});
U.changes['run-alignment'] = syncAlignment;
U.changes['run-target'] = (v) => {
  const opt = $('select[name=alignment] option[value=definition]');
  if (opt) {
    opt.disabled = !!v;
    if (v && opt.selected) opt.parentElement.value = 'content';
  }
  const el = $('#render-local');
  syncAlignment();
  if (el) {
    el.disabled = !!v;
    if (v) el.checked = false;
  }
};
U.changes['run-id'] = openRun;
U.changes['compare-run'] = async (id) => {
  U.previous = id ? await reportBy(id) : null;
  U.render();
};
U.changes['only-fail'] = (v, el) => {
  U.onlyFail = el.checked;
  U.render();
};
U.changes['only-page-diff'] = (v, el) => {
  U.pageFailures = el.checked;
  U.render();
};
U.changes.family = (v) => {
  U.family = v;
  U.render();
};
async function saveJudgment(f, form, visual) {
    if (!f.percent || !f.reason.trim()) throw Error('请选择满足程度并说明理由');
    const button = $('button[type=submit]', form);
    button.disabled = true;
    try {
      const vote = {percent: selectedPercent(f.percent), reason: f.reason};
      U.report = await call('assess', {
        rev: U.s.rev,
        adjudicate: visual
          ? {report:r().id, visual:{hash:r().delivery.visualQuality.hash, ...vote}}
          : {report:f.report, row:+f.row, ...vote},
      });
      U.previous = null;
      U.onlyFail = false;
      U.s = await call('state');
      close();
      U.render();
      toast('已保存独立判读，原报告可在版本对比中查看');
    } finally {
      button.disabled = false;
    }
}
form({
  judge: (f, form) => saveJudgment(f, form, false),
  judgeVisual: (f, form) => saveJudgment(f, form, true),
  assess: async (f, form) => {
    $('#run-feedback').hidden = false;
    const button = $('button[type=submit]', form);
    button.disabled = true;
    button.textContent = '正在评测…';
    try {
      const result = await call('assess', {
        rev: U.s.rev,
        alignment: f.alignment,
        deliveryMode: f.deliveryMode,
        visualProfile: f.visualProfile,
        visualGoal: f.visualGoal,
        visualQuality: f.visualQuality === 'on',
        submission: f.submission || null,
        threshold: +f.threshold,
        render: f.render === 'on',
        multimodal: f.multimodal === 'on',
        allowDsh: (f.multimodal === 'on' || f.visualQuality === 'on') && U.s.vision?.remote,
      });
      U.report = result;
      U.previous = null;
      U.reportTab = 'delivery';
      U.family = '';
      U.onlyFail = false;
      U.reportSection = firstMeasured(U.report);
      U.s = await call('state');
      close();
      U.render();
      toast('评测已完成，报告已保存');
    } finally {
      button.disabled = false;
      button.textContent = '开始评测';
      if ($('#run-feedback')) $('#run-feedback').hidden = true;
    }
  },
});

function pairTests(key) {
  const o = r().ontology,
    d = o.decisions.find((doc) => doc.id === key);
  const label = (k) => (current() ? U.s.facts[k]?.label || k : k);
  const val = (value) => (value == null ? '待核' : display(value));
  modal(
    '条件对照 · ' + d.name,
    `<div class="vstack">
 ${tip('每组复用两条独立用例，固定其他输入，只改变一个条件。对照能验证已列出的边界，不额外加分。最多显示 100 组。')}
 ${d.pairs
   .map((p) => {
     const a = o.rows[p.a],
       b = o.rows[p.b];
     const fixed = Object.entries(a.input).filter(([k]) => k !== p.key);
     return `<article class="card pair-check"><div class="pushrow"><h3>${esc(label(p.key))}　${esc(val(a.input[p.key]))} → ${esc(val(b.input[p.key]))}</h3>${badge(p.pass ? 'pass' : 'failed')}</div>
  <div class="actions">${fixed.map(([k, v]) => pill(label(k) + '  ' + val(v))).join('')}</div>
  <div class="data-grid scroll"><table><thead><tr><th>独立用例</th><th>${esc(label(p.key))}</th><th>期望 · ${esc(label(p.result))}</th><th>实际</th></tr></thead>
  <tbody>${[a, b].map((x, i) => `<tr><td>${btn('rowInfo', x.label, 'next', 'slim link', 'ontology/' + (i ? p.b : p.a))}</td><td>${esc(val(x.input[p.key]))}</td><td>${esc(val(x.expected))}</td><td>${pill(val(x.actual), x.pass ? 'green' : 'red')}</td></tr>`).join('')}</tbody></table></div></article>`;
   })
   .join('')}</div>`,
    'wide'
  );
}
act({ pairTests });
