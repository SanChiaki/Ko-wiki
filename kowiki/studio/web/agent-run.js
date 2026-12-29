import {
  U,
  $,
  act,
  form,
  btn,
  ic,
  esc as e,
  pill,
  modal,
  label,
  submit,
  opts,
  titlebar,
  op,
  call,
  navigate,
  date,
  tip,
  download,
  confirmDo,
  cut,
  active,
} from './ui.js';
import { projectScope } from './project-delivery.js';
import { layerReview, sectionLink } from './layer-review.js';
import { artwork } from './drawing.js';
import { steps, driver, runText, coverage, rendered, traceText } from './run-details.js';

const statusText = { submitted: '团队待收取', working: '已进入开发工作台', closed: '已复核关闭' };
const severity = { error: ['错误', 'red'], review: ['需复核', 'amber'], notice: ['提示', 'blue'] };
const decisions = { pending: '依据待核', unused: '未引用', cited: '结果已引用' };
const categories = [
  ['delivery', '交付内容或版式'],
  ['data', '取数与单位'],
  ['ontology', '对象与关系'],
  ['function', '规则与判断逻辑'],
  ['tool', '外部工具'],
  ['test', '验收口径'],
];
export function summary(s) {
  const run = s.agentRun,
    r = s.agentReview;
  const tr = r.fileCheck.traceability;
  return `<div class="intro ar-intro">
    <div class="assistant-label"><span>${ic('spark', 16)}</span>${e(run.agent.name)}</div>
    <small>v${e(run.agent.version)} · ${e(driver(run))} · ${Object.keys(s.bindingProfile?.inputs || {}).length || Object.values(s.docs).filter((x) => x.role === 'input').length} 份项目输入</small>
    ${projectScope(s)}
    <p class="prose">${runText(cut(run.message, 230))}</p>
    ${run.message.length > 230 ? `<details><summary>展开完整说明</summary><p class="prose">${runText(run.message)}</p></details>` : ''}
    <button class="ar-summary" data-act="agentReview">
      <span>${ic('score', 17)} 交付评测 ${ic('right', 14)}</span>
      <b>${e(s.reviewLabel)}</b>
      <small>${s.reviewCurrent ? `${traceText(tr)} · ${r.fileCheck.formats.map((f) => e(f.toUpperCase())).join('、')} 已回读` : '尚未检查当前修改'}</small>
    </button>
    ${steps(run, s.facts)}
    <div class="actions">${btn('docs', '输入资料', 'stack', 'link slim')}${btn('reportIssue', '反馈问题', 'chat', 'link slim')}</div>
  </div>`;
}

export function proposalCard(m) {
  const p = m.proposal;
  if (!p || p.kind !== 'agentDraft') return '';
  const current = m.rev === U.s.rev;
  if (m.accepted) return `<div>${pill('已应用 · r' + m.accepted, 'green')}</div>`;
  if (!current) return pill('项目已更新，请重新推演');
  return `<div class="proposal ar-proposal"><b>候选改稿 · ${p.pages} 页</b>
    ${p.supplements ? `<p>本项目补证 · ${p.supplements.map(e).join('、')}</p>` : ''}
    <p>${p.count ? `${p.count} 个要素内容变化` : '调整版式或引用'}，尚未修改工作稿。</p>
    ${p.changes
      .slice(0, 3)
      .map(
        (c) =>
          `<div class="ar-change"><small>第 ${c.page} 页 · ${e(c.label)}</small><del>${e(cut(c.before, 80))}</del><strong>${e(cut(c.after, 80))}</strong></div>`,
      )
      .join('')}
    ${p.review.counts.error ? tip('成品仍有错误，可在预览中核对。', 'warn') : ''}
    ${p.by === U.s.user ? btn('agentPreview', '预览并确认', 'eye', 'primary', m.id) : pill('等待发起人确认')}
  </div>`;
}

function proof(token) {
  if (!token || !U.s.trace[token] || !U.s.reviewCurrent) return '';
  return `<div class="actions">${btn('openSlide', '定位到页面', 'ppt', 'slim', token)}
    ${btn('openTrace', '查依据', 'flow', 'slim', token)}
    ${btn('reportIssue', '反馈', 'chat', 'slim', token)}</div>`;
}
function issue(row) {
  const tr = U.s.reviewCurrent && U.s.trace[row.token];
  return `<article class="ar-row"><div>${pill(...severity[row.severity])}
    <b>${row.page ? '第 ' + row.page + ' 页　' : ''}${e(tr?.label || '')}</b></div>
    <p>${e(row.reason)}</p>${proof(row.token)}</article>`;
}

function record(d) {
  const first = U.s.reviewCurrent && U.s.facts[d.records[0]];
  const token = d.tokens[0];
  return `<article class="ar-row"><div>${pill(decisions[d.status], d.status === 'cited' ? 'blue' : 'amber')}${d.wordingReview ? pill('核对措辞', 'amber') : ''}
    <b>${e(d.label)}</b></div>
    ${
      first
        ? `<p>${e(first.value)}</p><small>${e(first.logic)}</small>`
        : d.status === 'unused'
          ? '<small>当前交付没有引用此判断，请确认本项目是否适用。</small>'
          : ''
    }
    ${proof(token)}</article>`;
}

function readback(r) {
  return Object.entries(r.artifacts)
    .map(([fmt, a]) => {
      // Reuse L3's existing per-format readback, including its version check.
      const record = U.s.layerReview?.layers[2].rows.find(row =>
        !row.check && row.label === fmt.toUpperCase() && row.basis === a.sha256);
      const status = !U.s.reviewCurrent ? pill('待复查','amber')
        : record?.state === 'matched' ? pill('回读一致','blue')
        : record?.state === 'different' ? pill('有差异','red') : pill('缺证未判','amber');
      return `<div class="ar-file">${ic(fmt === 'pptx' ? 'ppt' : fmt === 'xlsx' ? 'form' : 'file', 20)}<div><b>${e(fmt.toUpperCase())}</b>
      <small title="${e(a.sha256)}">r${r.evaluatedRevision} · ${Math.ceil(a.bytes / 1024)} KB · ${e(a.sha256?.slice(0, 10) || '无摘要')}</small></div>
      ${status}${U.s.reviewCurrent ? btn('file', r.evaluatedRevision === U.s.rev ? '下载' : '下载当前版', 'download', 'link slim', fmt) : ''}</div>`;
    })
    .join('');
}

export function report() {
  const s = U.s,
    r = s.agentReview,
    t = r.fileCheck.traceability;
  const open = r.issues.filter((i) => i.severity !== 'notice'),
    notices = r.issues.filter((i) => i.severity === 'notice');
  const runs = [...s.messages].reverse().filter((m) => m.run && m.run.id !== s.agentRun.id);
  const feedback = s.agentFeedback || [];
  const evidence = Object.entries(s.trace).filter(([, x]) => x.path.length);
  const selected = evidence.find(([, t]) => t.path.some((k) => s.facts[k]?.judgment)) || evidence[0];
  return (
    titlebar(
      '交付评测',
      s.name + ' · r' + s.rev + '　Agent v' + s.selection.version,
      btn('agentCheck', '重新检查', 'refresh', 'primary') +
        btn('reportIssue', '反馈问题', 'chat') +
        btn('reviewFile', '导出报告', 'download') +
        (s.role === 'developer' ? btn('referenceScore', '独立对照', 'score') : ''),
    ) +
    `<section class="report-body scroll ar-board" data-scroll="agent-review"><div class="report-limit">
      ${s.conversation?.observation ? `<div class="disc-banner">${ic('spark')}
        <div><b>调查发现 · ${s.conversation.observation.findings.length} 项${s.conversation.observation.current?'':' · 旧稿'}</b>
        <small>${e(cut(s.conversation.observation.summary,150))}</small></div>${btn('observeShow','查看发现','right','slim')}</div>` :
        s.conversation?.canInvestigate&&s.reviewCurrent ? btn('observeStart','让 Agent 自主调查本稿','spark','slim') : ''}
      ${!s.reviewCurrent ? tip('当前稿已经改变。下面是上次结果，重新检查后才能定位当前页面。', 'warn') : ''}
      <div class="ar-head card">
        <div><small>${s.reviewCurrent ? '当前工作稿' : '上次检查'}</small><h2>${e(s.reviewLabel)}</h2><p>${e(r.scope)}</p></div>
        <div><small>文件回读</small><b>${Object.keys(r.artifacts).length} 份</b><small>${r.layout.pages} 个页面</small></div>
        <div><small>非版式要素可追溯</small><b>${t.linked} / ${t.elements}</b><small>${t.excludedTemplates == null ? '不计版式要素' : '另有 ' + e(t.excludedTemplates) + ' 项按版式处理'}</small></div>
        <div><small>错误 · 需复核 · 提示</small><b>${r.counts.error} · ${r.counts.review} · ${r.counts.notice}</b><small>按问题分别处理</small></div>
      </div>
      ${layerReview(s.layerReview, { actions:s.reviewCurrent ? [
        s.execution?.counts.total ? sectionLink('choices','查看要素评测') : '',
        selected ? sectionLink('source','回查原始资料') : '',
        sectionLink('files','查看成品与记录'),
      ] : [] })}
      ${s.execution?.counts.total?'<section class="xr card" data-lr-section="choices"><div class="xr-head xr-line"><h2>要素评测</h2><span>按当前项目的执行记录核对</span></div><div id="project-execution"></div></section>':''}
      <div class="ar-columns"><div>
        <section class="card ar-block"><h2>检查发现</h2>
          ${open.map(issue).join('') || `<p>未发现需要修正的结构错误。请核对业务判断与适用条件。</p>`}
          ${notices.length ? `<details><summary>展开 ${notices.length} 条附加提示</summary>${notices.map(issue).join('')}</details>` : ''}
          ${r.omitted ? `<p>另有 ${r.omitted} 项未列出，优先显示错误与待核内容。</p>` : ''}
          ${
            selected && s.reviewCurrent
              ? `<div class="ar-inspect" data-lr-section="source"><small>从交付物回查原始资料</small>
            <select id="ar-target" aria-label="选择交付要素">${opts(
              evidence.map(([k, t]) => [k, '第 ' + t.page + ' 页 · ' + t.label + ' · ' + cut(t.value, 45)]),
              selected[0],
            )}</select>
            <div class="actions">${btn('elementProof', '打开血缘', 'flow', 'tint') + btn('elementReport', '反馈该要素', 'chat')}</div></div>`
              : ''
          }
        </section>
        <section class="card ar-block"><details><summary>决策在本稿中的使用</summary>
          <p>引用表示交付物用到了该判断，具体条件与结论仍需核对。</p>
          ${r.decisions.map(record).join('') || '<small>这份交付定义没有指定决策。</small>'}
          </details>
        </section>
      </div><div>
        <section class="card ar-block" data-lr-section="files"><h2>成品与运行记录</h2>
          ${r.evaluatedRevision !== s.rev ? `<p>文件摘要来自 r${r.evaluatedRevision} 的检查快照。重新检查可更新到当前修订。</p>` : ''}
          ${readback(r)}${rendered(r)}${coverage(r, proof)}${steps(s.agentRun, s.facts)}
          ${s.initialAgentRun && s.initialAgentRun.id !== s.agentRun.id ? `<details class="ar-older"><summary>首次生成记录</summary>${steps(s.initialAgentRun)}</details>` : ''}
          ${
            runs.length
              ? `<details class="ar-older"><summary>其他对话记录 · ${runs.length}</summary>${runs
                  .slice(0, 15)
                  .map((m) => steps(m.run, s.facts))
                  .join('')}</details>`
              : ''
          }
          <details><summary>检查范围</summary>${r.fileCheck.limitations.map((t) => `<p>${e(t)}</p>`).join('')}</details></section>
        <section class="card ar-block"><div class="pushrow"><h2>问题回流</h2>${btn('reportIssue', '反馈问题', 'chat', 'slim')}</div>
          ${feedback.map((f) => `<article class="ar-row"><div>${pill(statusText[f.status], f.status === 'closed' ? 'green' : 'blue')}<small>r${f.rev} · ${e(date(f.submitted))}</small></div><p>${e(f.message)}</p></article>`).join('') || '<p>反馈会送到这个 Agent 的开发团队。只有经过评审、验收和发布的修改，才能用于新版项目。</p>'}
        </section>
      </div></div></div></section>`
  );
}

async function preview(turn) {
  const s = U.s,
    m = s.messages.find((m) => m.id === turn);
  const candidate = await call('previewAgent', { rev: s.rev, turn });
  const card = m.proposal;
  modal(
    '核对 Agent 改稿',
    `<div class="ar-actions"><div>${card.pages} 页 · ${card.count} 个可见内容变化 · r${s.rev} 原稿已保留</div>
       ${btn('applyAgent', '确认应用', 'check', 'primary', turn)}</div>` +
      (card.review.counts.error ? tip('本稿仍有错误。应用后请重新修改并检查。', 'warn') : '') +
      `<div class="ar-compare">${candidate.pages
        .map((page, i) => {
          const old = s.pages.find((v) => v.id === page.id);
          return `<section><small>第 ${i + 1} 页 · ${e(page.title)}</small><div><figure><figcaption>当前稿</figcaption>${old ? artwork(old) : '此页为新增'}</figure>
        <figure><figcaption>候选改稿</figcaption>${artwork(page)}</figure></div></section>`;
        })
        .join('')}${s.pages
        .filter((old) => !candidate.pages.some((p) => p.id === old.id))
        .map((p) => tip('将移除页面 · ' + p.title, 'warn'))
        .join('')}</div>`,
    'wide ar-dialog',
  );
}

function feedback(token, index) {
  const a = U.s.conversation?.observation;
  const finding = a?.findings[index];
  const tr = U.s.trace[token];
  modal(
    '向 Agent 开发团队反馈',
    `<form class="vform" data-form="agentFeedback">
    <input type="hidden" name="token" value="${e(tr?.id || '')}">
    ${tip('反馈关联 Agent v' + U.s.selection.version + '、当前修订' + (tr ? '和第 ' + tr.page + ' 页的判断。' : '。') + '只发送你填写的说明及定位信息，不附带项目文件和原始数值。')}
    ${finding?`<input type="hidden" name="index" value="${esc(index)}"><input type="hidden" name="digest" value="${esc(a.digest)}">
      <p>仅供你参考　${e(finding.title)}。提交时将关联 ${finding.decisions.length} 项决策，不传调查原文和证据。</p>`:''}
    ${label('问题方向', `<select name="cause">${opts(categories)}</select>`)}
    ${label('实际问题与预期结果', '<textarea name="why" maxlength="900" rows="5" placeholder="说明在什么条件下应该得到什么结果，请先去掉客户和项目敏感信息。" required></textarea>')}
    <label><input type="checkbox" name="share" required> 确认可向该团队共享以上说明</label>
    <div class="actions end">${btn('close', '取消')}${submit('提交反馈')}</div></form>`,
    'small',
  );
}

act({
  agentReview: () => {
    U.referenceScore = false;
    navigate('report');
  },
  agentPreview: preview,
  applyAgent: (turn) => {
    const p = U.s.messages.find((m) => m.id === turn)?.proposal;
    const accept = () =>
      op({ kind: 'accept', turn, replace: !!p.replacesEdits }, '已应用改稿，原稿可从修订历史恢复', (s) => {
        U.item = '';
        U.sub = 'ppt';
        U.page = active()?.id || s.pages[0]?.id;
        U.sent = true;
      });
    if (p.replacesEdits || p.review.counts.error)
      return confirmDo(
        '确认采用候选稿',
        '请确认已对照原稿检查改动，原稿将保留在修订历史。',
        accept,
        '应用改稿',
      );
    return accept();
  },
  referenceScore: () => {
    U.referenceScore = true;
    U.render();
  },
  leaveReference: () => {
    U.referenceScore = false;
    U.render();
  },
  agentCheck: () => op({ kind: 'agentCheck' }, '已重新读取当前成品并检查'),
  reportIssue: (token)=>feedback(token),
  observeShare: (i)=>feedback('',i),
  elementProof: () => U.handlers.openTrace($('#ar-target').value),
  elementReport: () => feedback($('#ar-target').value),
  reviewFile: () => download('agentReview', { rev: U.s.rev }),
});
form({
  agentFeedback: (f) =>
    op(
      { kind: 'agentFeedback', token: f.token, cause: f.cause, why: f.why, share: !!f.share,
        ...(f.digest?{observation:{digest:f.digest,index:Number(f.index)}}:{}) },
      '反馈已提交，当前 Agent 定义不变',
    ),
});
