import { btn, esc as e, cut, ic, pill } from './ui.js';
import { layerReview } from './layer-review.js';
import { scopePanel } from './wiki-scope.js';
import { addrArg } from './sources.js';

export function runText(value) {
  return e(value).replace(/\*\*([^*\n]{1,200})\*\*/g, '<strong>$1</strong>');
}

export function traceText(data) {
  const extra = data.excludedTemplates == null ? '' : ` · 另有 ${e(data.excludedTemplates)} 项按版式处理`;
  return `非版式要素 ${e(data.linked)}/${e(data.elements)} 可追溯${extra}`;
}

export function answerSources(run) {
  if (run.kind !== 'answer') return '';
  if (!run.citations?.length)
    return `<small>未附记录　${e(run.unreferencedReason || '请对照工作稿核实。')}</small>`;
  return `<details class="ar-answer"><summary>回答依据 · ${run.citations.length} 项</summary>${run.citations
    .map(
      (r) => `<div>
    <strong>${e(r.label)}　${e(r.value)} ${e(r.unit)} ${r.pending ? pill('待核', 'amber') : ''}</strong>
    ${r.calculation ? `<p>${e(r.calculation)} = ${e(r.value)}</p>` : ''}
    <small>${r.sources.length ? r.sources.map((x) => btn('locate', x.location, '', 'link slim', addrArg(x.ref, x.location))).join(' · ') : '缺少可回读的原始位置'}${r.locationCount > r.sources.length ? ' 等 ' + r.locationCount + ' 处' : ''}</small></div>`,
    )
    .join('')}</details>`;
}

export function coverage(r, links = () => '') {
  const rows = r.requirements || [];
  if (!rows.length) return '';
  const n = rows.filter((row) => row.records.length).length;
  return `<details class="ar-coverage"><summary>交付要求 · ${n}/${rows.length} 项可定位</summary>
    <p>直接引用表示页内要素使用了这项判断。间接引用表示它是其他结论的依据。请逐项核对内容与适用范围。</p>
    ${rows
      .map(
        (
          row,
        ) => `<article class="ar-row"><div>${row.records.length ? pill((row.directPages?.length ? '直接引用 · ' : row.indirectPages?.length ? '间接引用 · ' : '') + '第 ' + (row.directPages?.length ? row.directPages : row.pages).join('、') + ' 页', 'blue') : pill('未定位', 'amber')}${row.pending ? pill('依据待核', 'amber') : ''}</div>
    ${row.directPages?.length && row.indirectPages?.length ? `<small>另有间接引用 · 第 ${row.indirectPages.join('、')} 页</small>` : ''}
    <p>${e(row.question)}</p>${links(row.tokens[0])}</article>`,
      )
      .join('')}</details>`;
}

export function rendered(r) {
  const check = r.renderCheck;
  if (!check || check.status === 'not_applicable') return '';
  if (check.status !== 'checked')
    return `<p class="ar-print">${e(check.reason || '未启用渲染检查，请在演示软件中核对文字位置。')}</p>`;
  return `<details class="ar-print"><summary>表格渲染 · ${check.matched}/${check.cells} 个单元格已定位 · ${check.drift.length} 处偏移</summary>
    <p>${e(check.engine)} 仅比对有文字的单元格与实际文字位置。请人工确认字体、连接关系和整体版式。</p>
    ${check.pages
      .filter((row) => row.cells)
      .map(
        (row) =>
          `<div>第 ${row.page} 页　已定位 ${row.matched}/${row.cells}　偏移 ${check.drift.filter((d) => d.page === row.page).length} 处</div>`,
      )
      .join('')}</details>`;
}

export function driver(run) {
  const r = run?.steps.find((step) => step.receipt)?.receipt;
  if (r?.driver === 'dsh') return r.model === 'deepseek-flash' ? 'dsh · Flash' : r.model;
  return r?.driver === 'stdio' ? '外部宿主' : r?.model || '测试宿主';
}

export function inputCoverage(c) {
  if (!c) return '';
  const opened = new Set(c.opened);
  const searched = c.searched.filter(ref => !opened.has(ref) && !c.unreadable[ref]).length;
  const pending = Object.keys(c.pendingImages || {}).length;
  return `共 ${c.registered} 份 · 已打开 ${opened.size} 份` +
    (searched ? ` · 仅检索 ${searched} 份` : '') +
    ` · 未查阅 ${c.unexamined} 份 · 无法读取 ${Object.keys(c.unreadable).length} 份` +
    (pending ? ` · 图片待核 ${pending} 份` : '');
}

export function steps(run, facts = {}) {
  if (!run) return '';
  const failed = run.steps.filter((step) => !step.ok).length;
  const revisions = run.steps.filter((step) => step.preview).length;
  const duration = run.steps.reduce((sum, step) => sum + (step.receipt?.seconds || 0), 0);
  return `<details class="ar-steps"><summary>${ic('flow', 16)} 运行记录 <span>${e(driver(run))} · ${run.steps.length} 步${revisions ? ' · ' + revisions + ' 次成品检查' : ''}</span></summary>
    <div class="ar-meta">Agent v${e(run.agent.version)} · 定义 ${e(run.agent.digest.slice(0, 12))}${duration ? ' · 模型用时 ' + Math.round(duration) + ' 秒' : ''}${failed ? ' · ' + failed + ' 次请求未采用' : ''}</div>
    ${run.inputCoverage ? `<div class="ar-meta">${inputCoverage(run.inputCoverage)}。已打开仅表示可供取证，实际引用请核对依据。</div>` : ''}
    <ol>${run.steps
      .map((step) => {
        const labels = (step.records || []).map((k) => facts[k]?.label || k);
        const preview = step.preview;
        const text =
          step.error ||
          (preview
            ? `${preview.pages} 页 · ${traceText(preview)} · ${preview.counts.error} 项错误${preview.counts.review ? ' · ' + preview.counts.review + ' 项需复核' : ''}`
            : labels.length
              ? labels.slice(0, 8).join('、') + (labels.length > 8 ? ' 等 ' + labels.length + ' 项' : '')
              : '');
        return `<li class="${!step.ok || preview?.counts.error ? 'attention-step' : ''}">
        <b>${e(step.label)}</b>${text ? `<p>${e(text)}</p>` : ''}
        ${
          preview?.issues
            ?.filter((row) => row.severity === 'error')
            .slice(0, 3)
            .map((row) => `<p>${e(row.reason)}</p>`)
            .join('') || ''
        }
        ${step.receipt?.input_sha256 ? `<small title="${e(step.receipt.input_sha256)}">调用记录 ${e(step.receipt.input_sha256.slice(0, 10))}</small>` : ''}
      </li>`;
      })
      .join('')}</ol>
    </details>`;
}

export function trialRun(t, view, confirmed = false) {
  const r = t?.agentReview,
    run = t?.agentRun;
  if (!r || !run) return '';
  const tr = r.fileCheck.traceability;
  const facts = view?.facts;
  function locate(token) {
    const target = view?.trace?.[token];
    if (!target) return '';
    return `<button type="button" data-act="trialProof" data-arg="${e(token)}" class="btn slim link">第 ${target.page} 页 · 核对依据</button>`;
  }
  const partial = run.incomplete && !run.wikiReview?.length;
  const status = r.counts.error ? r.counts.error + ' 项错误' : partial ? '交付未完成' : confirmed ? '结果已确认'
    : run.wikiReview?.length ? '适用范围待确认' : '待人工复核';
  return `<section class="ar-trial"><div class="pushrow"><b>Agent 交付检查</b><div class="actions">${pill(status, r.counts.error || partial ? 'red' : confirmed ? 'green' : 'amber')}
  ${btn('file', '下载原始回执', 'download', 'slim', 'trialReview|' + t.id)}
  ${t.hasOriginalScene ? btn('file', '离线复核包', 'download', 'slim', 'trialResult|' + t.id) : ''}</div></div>
  ${t.hasOriginalScene ? '<small>复核包包含本次交付、工作稿、事实、血缘与评测，请按项目资料管理。</small>' : ''}
  <p>${runText(cut(run.message, 200))}</p><small>${traceText(tr)} · ${r.decisions.filter((d) => d.records.length).length}/${r.decisions.length} 个决策有直接或间接引用，其中 ${r.decisions.filter((d) => d.status === 'pending').length} 个待核</small>
  ${layerReview(view?.layerReview)}${coverage(r, locate)}${rendered(r)}
  ${confirmed && view?.wikiTrace ? `<details><summary>查看试做的适用范围确认</summary>${scopePanel(view.wikiTrace)}</details>` : ''}
  ${r.decisions.some((d) => d.wordingReview) ? `<p>另有 ${r.decisions.filter((d) => d.wordingReview).length} 项判断的文字含有限制条件，请对照待核状态。</p>` : ''}
  ${r.issues.length ? `<details class="ar-findings"><summary>${r.counts.error} 项错误 · ${r.counts.review} 项需核对 · ${r.counts.notice} 项提示</summary>${r.issues.map((i) => `<p>${e(i.reason)} ${locate(i.token)}</p>`).join('')}${r.omitted ? `<p>另有 ${r.omitted} 项未展开，优先处理错误。</p>` : ''}</details>` : ''}
  ${steps(run, facts)}</section>`;
}
