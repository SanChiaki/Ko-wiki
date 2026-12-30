// One conversation surface for a draft or a published edition. All decisions belong to the host.
import { trialHistory } from './live-study.js';
import {
  B,
  $,
  e,
  ic,
  btn,
  ico,
  pill,
  primary,
  modal,
  close,
  toast,
  date,
  fetchData,
  send,
  handlers,
  forms,
  watch,
  progress,
  notice,
  check,
  select,
  current,
} from './build-base.js';
import { inputName, inputRows, selectedFiles } from './input-upload.js';
import { releaseRoot } from './release-context.js';
import { sourceBadge } from './ui.js';
import { request } from './session.js';
import { artwork } from './drawing.js';
import { inputCoverage, runText, steps } from './run-details.js';
import { reviewPanel, selectedEdits, withChatWait } from './harness-review.js';
import { composeInterview, interviewCanvas, interviewHistory, interviewPicker } from './harness-interview.js';
import { workspaceTabs, deskStart, restoreBrief } from './authoring-work.js';
import { onTrace, runViewer } from './run-lineage.js';
import { runActions } from './run-history.js';

const state = () => B.harness;
const page = () => state().page;
const thread = () => state().data.thread;
// A proposed deck may contain new pages that do not yet exist in the saved draft.
function chatPage() {
  return page() < thread()?.project?.pages.length ? page() : (state().preview?.returnPage ?? 0);
}
function pageHint() {
  if (['runs', 'verify'].includes(state().desk?.pane)) return '对话仍基于我的工作稿 · 第 ' + (chatPage() + 1) + ' 页';
  return state().preview
    ? `预览第 ${page() + 1} 页 · 对话基于当前稿第 ${chatPage() + 1} 页`
    : `正在看第 ${page() + 1} 页`;
}
function route(key, version = '', conversation = '') {
  if (!version) return '/?agent=' + encodeURIComponent(key) + '#work' + (conversation ? '/chat/' + conversation : '');
  return (
    '/?agent=' +
    encodeURIComponent(key) +
    '#chat/' +
    (version || 'draft') +
    (conversation ? '/' + conversation : '')
  );
}
export function chatEntry(row, version = '') {
  if (!row.canConverse) return '';
  return `<a class="btn primary h-entry" data-chat-entry href="${e(route(row.id, version))}">${ic('chat', 16)}与 Agent 对话</a>`;
}
function fresh(header = '') {
  return {
    header,
    page: 0,
    tab: 'work',
    preview: null,
    files: [],
    selection: '',
    input: '',
    scope: '',
    edits: new Map(),
  };
}

// Keep drafts in this page and account only, even while the graph uses the whole canvas.
export function parkChat() {
  if (B.harness?.desk) {
    B.parked = B.harness;
    B.harness = null;
  }
}

export async function mountDesk(pane, content, target) {
  const s = B.s;
  const h = B.harness = B.harness || B.parked || fresh();
  B.parked = null;
  // Sharing does not bump the draft revision. Recheck on return even if the
  // author visited other panes between changing access and reopening the draft.
  const returning = pane === 'draft' && h.desk?.pane !== 'draft' && h.data?.thread?.runAccess;
  h.desk = {pane, content};
  if (target) {
    return newSession(target.thread, target.trialOf, true);
  }
  if (!h.data || h.data.rev !== s.rev || returning) {
    return load({id: s.id, thread: h.data?.thread?.id || '', trialOf: h.data?.thread ? '' : h.data?.trialOf?.id || ''}, true);
  }
  render();
}

export async function openChat(id, header) {
  const [, target, session, focus] = location.hash.split('/');
  const selectTopic = ['select', 'correct'].includes(session);
  B.harness = fresh(header);
  const trialOf = session === 'try' ? focus : '';
  await load({ id, version: target === 'draft' ? '' : target, thread: selectTopic || trialOf ? '' : session || '', trialOf });
  if (selectTopic) interviewPicker(state().data, decodeURIComponent(focus || ''), session === 'correct');
}
async function load(params, mounting = false) {
  const h = state();
  const data = await fetchData('conversation', params);
  if (h !== state()) return;
  h.data = data;
  h.traceToken = '';
  for (const key of h.edits.keys()) {
    if (!data.thread?.suggestions.some((r) => r.id === key)) h.edits.delete(key);
  }
  h.preview = null;
  h.page = Math.min(h.page, (data.thread?.project?.pages.length || 1) - 1);
  h.finding = null;
  const dora = data.thread?.dora;
  if (dora) h.tab = dora.finding || dora.confirmed ? 'review' : 'work';
  else if (!data.thread?.project) h.tab = data.thread ? 'review' : 'work';
  if (h.desk && !mounting) {
    if (B.s.rev !== data.rev || dora) await current();
    return B.showDesk('draft');
  }
  if (!h.desk) document.title = '工作台 · ' + data.name + ' | Ko-wiki';
  render();
}
function scope(t = thread()) {
  const d = state().data;
  return { id: d.id, version: d.version, rev: d.rev, ...(t ? { thread: t.id, serial: t.serial } : {}) };
}
export function accessButton(data) {
  if (!data.previewAccess) return '';
  const n = data.previewAccess.active.length;
  return btn('hInvite', n ? '管理试用 · ' + n : '邀请试用', 'user', 'slim');
}
function access() {
  const d = state()?.data || B.s;
  const { members, active } = d.previewAccess;
  modal(
    '管理用户试用',
    `<div class="hr-panel">
    <b>${e(d.name)} · 当前 r${d.rev}</b>
    <p>指定用户可与这份快照对话、用自己的输入生成并下载试用稿、提交修改建议。不会开放团队的历史资料、访谈、其他人的对话或合入权限。后续修订需要另行开放。</p>
    ${
      members.length
        ? `<form data-form="hAccess">
      ${select('member', '团队用户', [['', '请选择账号'], ...members.map((m) => [m, m])])}
      ${check('confirm', '我已核对草稿内容和可试用范围。')}
      <button type="submit" class="btn primary">开放草稿 r${d.rev} 试用</button>
    </form>`
        : ''
    }
    ${
      active.length
        ? `<h3>正在试用</h3>
      ${active.map((r) => `<div class="hr-toolbar"><span>${e(r.member)} · r${r.rev}</span>${btn('hRevoke', '收回权限', 'lock', 'slim', r.id)}</div>`).join('')}`
        : ''
    }
    <small>收回后无法再打开该次试用，已下载的副本仍由对方保管。</small>
  </div>`,
    'hr-dialog'
  );
}
async function accessChange(action, params) {
  const d = state()?.data || B.s;
  const result = await send({ op: 'previewAccess', id: d.id, rev: d.rev, action, ...params });
  close();
  if (state()) {
    const fresh = await fetchData('conversation', scope());
    state().data = fresh;
    const previous = $('[data-act=hInvite]');
    if (previous) previous.outerHTML = accessButton(fresh);
  } else await current();
  toast(result.message);
}
function historyPanel() {
  const data = state().data;
  modal(
    '我的对话',
    `<div class="h-history">${
      data.threads
        .map(
          (s) =>
            `<button type="button" data-act="hHistoryGo" data-arg="${e(s.id)}">${ic('chat')}<span>${e(s.name)}</span>
      <small>${data.checkpoint ? e(data.checkpoint) + ' · 阶段试用' : data.previewRev ? '受邀试用 r' + data.previewRev : data.version ? 'v' + e(data.version) : '草稿 r' + e(s.base)} · ${date(s.updated)}</small></button>`
        )
        .join('') || '还没有对话。'
    }</div>${trialHistory(data.id,data.previousTrials)}`,
    'small-dialog'
  );
}
function turn(m) {
  const p = m.proposal;
  if (m.role === 'user') return `<div class="h-turn h-mine"><div>${e(m.text)}</div></div>`;
  return `<div class="h-turn"><b>${ic('spark', 16)}Agent</b><div>${runText(m.text)}</div>
   ${
     p
       ? `<div class="h-version"><b>${ic('ppt', 16)}本次改稿 · ${p.pages} 页</b>
   ${
     m.accepted
       ? pill('已应用到本稿', 'green')
       : m.canAccept
         ? btn('hPreview', '查看改稿', 'eye', 'slim', m.id)
         : pill('旧提案')
   }</div>`
       : ''
   }</div>`;
}
function compose(d, t) {
  if (t?.dora) return composeInterview(t, state().input, d);
  if (t?.rowStudy) return `<div class="h-locked">
    <p>逐行试算 · ${t.rowStudy.version === 'revised' ? '访谈后' : '原件对照'}快照。工作表已锁定，口径仍需复核。
       ${t.stale ? '快照或草稿已更新，请新建对话。' : '本次试算不会合入草稿。'}</p>
    ${t.canRepeat ? primary('hRepeat', '用原输入重跑', '', 'refresh') : ''}
    ${d.canStart ? btn('hNew', '新对话', 'add', 'slim') : ''}</div>`;
  if (t?.saved) return `<a class="btn primary" href="/?project=${e(t.saved)}#work">进入项目继续对话</a>`;
  if (!d.canStart || (t && !t.canWrite))
    return `<div class="h-locked">
    <p>${
      t?.mergedAt
        ? '修改已合入草稿 r' + t.mergedAt + '。本次记录保留原版本。'
        : t?.stale
          ? 'Agent 已更新。可查看原有记录，或按新版本重新生成。'
          : '当前版本未开放模型对话。'
    }</p>
    ${t?.canRepeat ? primary('hRepeat', '用原输入重跑', '', 'refresh') : d.canStart ? primary('hNew', '新对话', '', 'add') : ''}</div>`;
  const first = !t?.project;
  return `<form data-form="hTalk" class="h-compose">
    ${first ? `<div class="h-selected" id="h-selected">${selections()}</div>` : ''}
    <div class="h-textbox">
      <textarea aria-label="与 Agent 对话" name="text" rows="3" maxlength="${first ? 1600 : 2400}" required
        placeholder="${first ? d.checkpoint ? '添加新输入并说明交付要求…' : '直接提问，或添加资料并说明交付要求…' : d.checkpoint ? '说明本次工作稿需要调整的地方…' : '指出哪里需要改，告诉我以后应该怎样处理…'}">${e(state().input)}</textarea>
      <div class="h-tools">${
        first
          ? `<button type="button" class="h-plus" data-act="hPick" aria-label="添加输入资料">${ic('add', 16)}添加资料</button>
          <input type="file" id="h-attachments" name="hAttachments" multiple hidden>
          <button type="button" class="h-plus" data-act="hFolder" aria-label="添加输入目录">${ic('upload', 16)}添加目录</button>
          <input type="file" id="h-folder" name="hFolderFiles" multiple webkitdirectory hidden>
          ${d.cases.length ? btn('hCase', '历史输入', 'history', 'link slim') : ''}`
          : `<small data-chat-page aria-live="polite">${pageHint()}</small>`
      }
        <div class="push"></div><button class="h-send" type="submit" aria-label="发送">${ic('send', 20)}</button>
      </div>
    </div>
    <div class="h-image-option">${check('allowImages', '允许本次按需识别图片和扫描页', false)}</div>
    ${first && d.rowStudy ? `<div class="h-image-option h-row-option">
      ${check('rowStudy', '用' + (d.rowStudy.version === 'revised' ? '访谈后' : '原件对照') +
          '快照逐行试算 XLSX，仅用新输入，不含后续手工改稿', false)}
      <input type="text" name="columns" maxlength="900" aria-label="工作表列头"
             placeholder="可选，按顺序填写表头，用顿号分隔">
    </div>` : ''}
    <small>发送即允许 dsh Flash 读取所选资料与对话，输入保留在本次作业。${d.checkpoint ? '本次仅供试用。' : '自动整理的建议需确认才会合入草稿。'}</small>
  </form>`;
}
function selections() {
  const h = state();
  const picked = h.data.cases.find((c) => c.id === h.selection);
  const list = picked?.files || h.files.map(inputName);
  if (!list.length) return '';
  return `<small>已选 ${list.length} 份 · 请将验收答案和评分资料单独存放</small><div class="h-chips">${list
    .map(
      (name, i) => `<span title="${e(name)}">${ic('file', 14)}
    <span>${e(name)}</span>${!picked ? ico('hRemove', 'close', '移除此资料', i) : ''}</span>`
    )
    .join('')}
    ${picked ? btn('hClear', '取消选用', 'close', 'link slim') : ''}</div>
    <input class="h-scope" name="scope" maxlength="96" aria-label="项目名称或交付范围" placeholder="项目名称或交付范围（可选）" value="${e(h.scope)}">`;
}
function welcome(d) {
  const trial = d.trialOf;
  if (state().desk && !trial) return deskStart(d);
  return `<div class="h-welcome">
    <div class="h-sample">${ic('chat', 28)}<span>${ic('spark', 16)}</span></div>
    <h2>${d.checkpoint ? '用新输入试做' : trial ? '用草稿 r' + d.rev + ' 验证修改' : '从一句话或一份输入开始'}</h2>
    <p>${d.checkpoint ? '本次试做使用 ' + e(d.checkpoint) + '。学习会继续，当前工作稿保留原版本。' : trial ? '选择输入并说明交付要求。只使用当前草稿，不把访谈原话或旧稿带入本次生成。'
      : '可以先讨论 Agent 该怎么做，也可以提供项目资料，让它交一份工作稿。'}</p>
    <div class="h-quick">
      ${trial && d.threads.some(row => row.hasOutput) ? `<button type="button" data-act="hPrior">${ic('refresh', 21)}
        <span><b>用我的原输入重跑</b><small>选择以前的工作稿，复用当时的资料和出稿要求</small></span>${ic('right')}</button>` : ''}
      <button type="button" data-act="hPick">${ic('upload', 21)}
        <span><b>用新资料生成</b><small>选择表格、文档或 PPT，在对话里说明要求</small></span>${ic('right')}</button>
      ${
        d.cases.length
          ? `<button type="button" data-act="hCase">${ic('history', 21)}
        <span><b>沿用历史输入</b><small>只使用原输入，不读取历史交付件</small></span>${ic('right')}</button>`
          : ''
      }
      ${trial || d.checkpoint ? '' : `<button type="button" data-act="hFocus">${ic('edit', 21)}
        <span><b>讨论 Agent 的做法</b><small>说清适用条件和例外，查看可复用的修改建议</small></span>${ic('right')}</button>`}
      ${!trial && d.topics?.length ? `<button type="button" data-act="hDoraStart">${ic('interview', 21)}
        <span><b>发起 DORA 访谈</b><small>选中一个决策或动作，让 Agent 根据回答追问</small></span>${ic('right')}</button>` : ''}
    </div>
  </div>`;
}
function evidence(p) {
  const usage = new Map();
  for (const [token, tr] of Object.entries(p.trace)) {
    for (const key of tr.path) {
      if (!usage.has(key)) usage.set(key, []);
      usage.get(key).push([token, tr]);
    }
  }
  function links(key) {
    const matches = usage.get(key);
    if (!matches) return '<small>本稿没有要素引用此项</small>';
    return '<div class="actions">' + matches.map(([token,tr]) =>
      btn('hTrace','P' + tr.page + ' · ' + tr.label, 'flow','slim link',token)).join('') + '</div>';
  }
  const r = p.review;
  return `<div class="h-evidence">
    <div class="hr-toolbar"><b>成品检查</b>${pill(p.scopePending ? '适用范围待确认' : p.run.incomplete ? '工作稿未完成' : '待业务复核', 'amber')}</div>
    <p>${r.pages} 页 · ${r.linked} / ${r.elements} 个要素有依据 · ${r.counts.error} 项错误</p>
    <small>${e(r.note)}</small>
    ${r.issues.map((it) => `<div class="h-fact">${it.page ? '第 ' + it.page + ' 页 · ' : ''}${e(it.reason)}</div>`).join('')}
    <h3>当前成品依据</h3>
    ${Object.entries(p.facts)
      .map(
        ([key,f]) => `<details class="h-fact">
      <summary>${e(f.label)} · ${e(f.value)} ${e(f.unit)}</summary>
      <p>${e(f.logic || f.formula || '')}</p>
      ${(f.parents || []).map((id) => `<small>上游 · ${e(p.facts[id]?.label || id)}</small>`).join('')}
      ${(f.evidence || []).map((v) => `<small>${sourceBadge(p.sourceTags?.[v.ref])}${e(v.ref || v.file)} ${e(v.location || v.cell)}</small>`).join('')}
      ${links(key)}
    </details>`
      )
      .join('')}
    ${steps(p.run, p.facts)}</div>`;
}
function chatViewer() {
  const h = state();
  return runViewer(thread().project, {host:'chat', page:h.page, token:h.traceToken});
}
onTrace('chat', (index, token) => {
  const h = state();
  h.page = index;
  h.traceToken = token;
  $('#h-art').innerHTML = chatViewer();
  const hint = $('[data-chat-page]');
  if (hint) hint.textContent = pageHint();
  const title = $('.h-deckbar b');
  if (title) title.textContent = '当前稿 · ' + thread().project.pages[index].title;
});
function deck(t) {
  const h = state(),
    p = t.project,
    preview = h.preview;
  const pages = preview?.pages || p.pages;
  const index = Math.min(page(), pages.length - 1);
  const current = pages[index];
  const proposal = t.messages.find((m) => m.id === preview?.turn)?.proposal;
  return `<div class="h-deck">
    ${!preview && t.runAccess ? `<div class="rh-sharing">${runActions(t.runAccess)}
        ${t.runAccess.reason ? `<small>${e(t.runAccess.reason)}</small>` : ''}</div>` : ''}
    <div class="h-deckbar"><b>${preview ? '候选改稿' : '当前稿'} · ${e(current.title)}</b><span class="push"></span>
      ${preview ? btn('hCancelPreview', '返回当前稿', 'back', 'slim') : p.review.formats.map((fmt) => btn('hDownload', fmt.toUpperCase(), 'download', 'slim', fmt)).join('') + btn('hDownload','导出血缘','flow','slim','lineage')}
    </div>
    ${!preview && p.run.incomplete ? notice(p.scopePending
      ? '条款适用范围待确认。' + (t.runAccess ? '纳入版本验证后，请在确认试做结果时填写理由。' : '')
      : '这份工作稿尚未完成。请核对左侧说明，在对话中补充缺失内容。', 'amber') : ''}
    ${
      proposal
        ? `<form data-form="hAccept" class="h-accept">
      <div><b>只应用到本次工作稿</b><small>本次有 ${proposal.count} 处改动，可在页面下方逐项核对。</small>
      ${proposal.replacesEdits ? check('replace', '确认用此稿替换已有编辑') : ''}
      ${proposal.review.counts.error ? notice('改稿仍有待修正的错误，请核对。', 'amber') : ''}</div>
      <button type="submit" class="btn primary">确认应用到本稿</button></form>`
        : ''
    }
    ${preview ? `<div class="h-artwork">${artwork(current)}</div>
    <div class="h-paging">${ico('hPrev', 'left', '上一页', '', '', index === 0 ? 'disabled' : '')}
      <span>${index + 1} / ${pages.length}</span>${ico('hNext', 'right', '下一页', '', '', index === pages.length - 1 ? 'disabled' : '')}</div>` : `<div id="h-art">${chatViewer()}</div>`}
    ${
      proposal
        ? `<section class="h-compare"><b>修改前后${proposal.count > proposal.changes.length ? ' · 仅列出前 ' + proposal.changes.length + ' 处' : ''}</b>
      ${proposal.changes
        .map(
          (c) => `<div>第 ${c.page} 页 · ${e(c.label)}
        <del>${e(c.before)}</del><strong>${e(c.after)}</strong></div>`
        )
        .join('')}
      </section>`
        : `<div class="h-origin">${ic('stack', 16)}${inputSummary(p)}
       ${t.repeatFrom ? btn('hHistoryGo', '查看上次结果', 'back', 'slim', t.repeatFrom) : ''}</div>`
    }
  </div>`;
}
function inputSummary(p) {
  const c = p.run?.inputCoverage;
  if (!c) return `<span>${p.files.map(e).join(' · ')}</span>`;
  const names = Object.entries(p.sourceTags);
  const opened = new Set(c.opened), searched = new Set(c.searched);
  return `<details><summary>${inputCoverage(c)}</summary>
    <ul>${p.files.map((file, i) => {
      const ref = names[i]?.[0];
      const state = c.unreadable[ref] || c.pendingImages?.[ref] || (opened.has(ref) ? '已打开' : searched.has(ref) ? '已检索' : '未查阅');
      return `<li>${e(file)} · ${e(state)}</li>`;
    }).join('')}</ul></details>`;
}
function tabs() {
  const h = state(),
    t = thread();
  const names = [
    ['work', h.desk ? '预览' : '工作稿', 'ppt'],
    ...(h.data.checkpoint ? [] : [['review', 'Agent 修改建议', 'edit']]),
    ...(t?.project ? [['evidence', '检查与依据', 'flow']] : []),
  ];
  return `<div class="h-tabs">${names
    .map(
      ([
        key,
        label,
        icon,
      ]) => `<button type="button" data-act="hTab" data-arg="${key}" aria-pressed="${h.tab === key}">
      ${ic(icon, 16)}${label}${key === 'review' && t?.suggestions.length ? `<em>${t.suggestions.length}</em>` : ''}</button>`
    )
    .join('')}
    <div class="push"></div>
    ${t?.canSave && !h.preview ? btn('hSave', '保存为项目', 'project', 'slim') : ''}</div>`;
}
function canvas() {
  const h = state(),
    d = h.data,
    t = thread();
  if (h.desk?.content) return `<div class="desk-content" tabindex="0">
    ${h.desk.content}</div>`;
  if (t?.dora) return interviewCanvas(h);
  if (h.desk && !t) return `<div class="h-content">${welcome(d)}</div>`;
  const review = t
    ? reviewPanel(t, t.messages, {
        share: d.canShare,
        write: t.canWrite,
        collect: t.canWrite,
        edits: h.edits,
      })
    : `<div class="hr-empty">${ic('edit', 30)}<b>开始对话后，Agent 将自动整理可复用的建议</b>
    <p>本次工作稿和 Agent 定义分别确认。${d.canShare ? '你可以选择哪些内容提交给专家。' : '确认合入草稿后仍需验收和发布。'}</p></div>`;
  return (
    tabs() +
    `<div class="h-content">${
      h.tab === 'review'
        ? review
        : h.tab === 'evidence' && t?.project
          ? evidence(t.project)
          : t?.project
            ? deck(t)
            : welcome(d)
    }</div>`
  );
}
function render() {
  const h = state(),
    d = h.data,
    t = thread();
  const label = d.checkpoint ? d.checkpoint + ' · 阶段试用 · 未发布' : d.previewRev
    ? '受邀试用 r' + d.previewRev + ' · 未发布'
    : d.version
      ? '已发布 v' + d.version
      : '草稿 r' + (t?.dora ? d.rev : t?.base || d.rev) + ' · 未发布';
  const interview = t?.dora;
  const badge = !interview && d.waiting ? `<small>仍有 ${d.waiting} 组 DORA 访谈待答复，不影响试用</small>` : '';
  const review = t && !interview && (t.problem || t.suggestions.length || t.shared.length || t.merged.length);
  const from = interview || d.trialOf;
  const path = route(d.id, d.version, t?.id || (d.trialOf ? 'try/' + d.trialOf.id : ''));
  const selected = B.exploration ? '/' + encodeURIComponent(B.exploration) : '';
  if (h.desk?.pane !== 'runs') history.replaceState(null, '', h.desk?.pane==='discoveries' ? '/?agent='+encodeURIComponent(d.id)+'#work/discoveries'+selected : path);
  const released = !h.desk && d.version && !d.previewRev && !d.checkpoint && d.canStart;
  const top = h.desk || released ? '' : `<div class="h-title"><div><h1>${interview ? 'DORA 访谈 · ' + e(interview.title) : e(d.name)}</h1>${pill(label, d.version && !d.previewRev && !d.checkpoint ? 'green' : 'amber')}${badge}</div>
    <div class="actions">${d.checkpoint ? `<a class="btn slim" href="/?agent=${e(d.id)}#work">查看 Agent</a>` : ''}${btn('home', 'Agent 中心', 'cube', 'slim')}</div></div>`;
  const context = released && interview ? `<div class="desk-context"><b>${e(interview.title)}</b>${btn('releaseView','查看本体','graph','slim','graph')}</div>`
    : h.desk && from ? `<div class="desk-context"><b>${e(from.title)}</b>
      ${interview && !interview.confirmed ? btn('hPauseDora', h.lastWork?.id ? '返回工作稿' : '先试做', 'ppt', 'slim') : ''}
      ${interview?.investigation ? btn('exploreShow','查看原发现','spark','slim',interview.investigation) :
        `<button type="button" class="btn slim" data-back-graph data-act="growthMap" data-arg="${e(from.focus)}">${ic('graph',15)}返回图谱</button>`}</div>`
    : h.desk && h.pausedTalk ? `<div class="desk-context"><b>${e(h.pausedTalk.title)}</b>
      ${btn('hDoraRead', '继续访谈', 'interview', 'slim', h.pausedTalk.id)}</div>` : '';
  const root = h.desk ? $('#desk-host') : released ? releaseRoot(h,render,evidence) : $('#root');
  root.innerHTML = (released ? '' : h.header) +
    `<div class="h-workspace${interview ? ' h-interview' : ''}">${top}
    <div class="h-layout"><aside class="h-chat">
      <div class="h-chatbar"><b>${ic(interview ? 'interview':'chat')}${interview ? 'DORA 访谈' : '与 Agent 对话'}</b>${btn('hHistory', '历史', 'history', 'link slim')}${btn('hNew', '新对话', 'add', 'slim')}</div>
      ${context}
      ${d.trialOf ? `<div class="h-trial"><div><b>试做 · ${e(d.trialOf.title)}</b>
        <small>${d.trialOf.unchanged ? '修改合入 r' + d.trialOf.mergedAt : '合入后说明有更新'} · 试用 r${t?.base || d.rev}</small></div>
        ${btn('hHistoryGo','回看访谈','history','slim', d.trialOf.id)}</div>` : ''}
      <div class="h-stream">
        <div class="h-assistant"><span>${ic('spark', 18)}</span><b>dsh · Flash</b></div>
        ${!interview ? `<p>${e(d.goal)}</p>` : ''}
        ${
          t
            ? t.messages.map(turn).join('')
            : `<p class="h-info">改稿只影响本次结果。${d.checkpoint ? '阶段试用不会修改学习资料或发布 Agent。' : d.canShare ? '你可以选择将可复用的做法提交给专家。' : '你可以核对并合入可复用的做法。'}</p>`
        }
        ${
          review
            ? `<button class="h-suggestions" data-act="hTab" data-arg="review">
          ${ic('edit')}${t.problem ? '整理失败 · 重试' : t.merged.length ? '已合入草稿' : t.suggestions.length ? '查看 ' + t.suggestions.length + ' 项修改建议' : '查看已提交的建议'}${ic('right')}</button>`
            : ''
        }
      </div>
      ${compose(d, t)}
    </aside><section class="h-canvas">${h.desk ? workspaceTabs(h.desk.pane, d, interview) : ''}
      <div class="desk-view">${canvas()}</div></section></div></div>`;
  if (h.desk) restoreBrief();
  const stream = $('.h-stream');
  stream.scrollTop = stream.scrollHeight;
}
function canvasOnly() {
  if (state().desk?.content) return B.showDesk('draft');
  $('.desk-view').innerHTML = canvas();
  const hint = $('[data-chat-page]');
  if (hint) hint.textContent = pageHint();
}

async function submit(action, extra = {}, tab) {
  const h = state();
  progress(
    extra.investigate ? '正在保存工作稿并调查本次交付，请保留窗口…' : ['send', 'repeat','retryInterview'].includes(action)
      ? thread()?.dora ? 'dsh Flash 正在结合本轮回答和当前决策继续访谈…' : 'dsh Flash 正在处理本次输入和对话…'
      : action === 'summarize'
        ? '正在整理对话中可复用的修改…'
        : '正在保存…'
  );
  const trialOf = h.data.trialOf && (!thread() || action === 'repeat') ? h.data.trialOf.id : '';
  const request = { op: 'conversation', ...scope(), action, ...(trialOf ? {trialOf} : {}), ...extra };
  let readProgress;
  if (action === 'repeat' || (action === 'send' && (extra.inputs?.length || extra.case || thread()?.project))) {
    request.progressId = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('');
    const {id, version, progressId} = request;
    readProgress = () => fetchData('conversationProgress', {id, version, progressId});
  }
  const pending = send(request).catch((err) => {
    if (readProgress && !err.expired && !err.status)
      throw Error('未收到完整响应。生成可能仍在继续，请恢复连接后先查看原对话或历史工作稿，避免重复提交。');
    throw err;
  });
  const result = await (extra.investigate || ['send', 'summarize', 'repeat','retryInterview'].includes(action)
    ? withChatWait(pending, readProgress) : pending);
  if (result.saved) return location.assign('/?project=' + encodeURIComponent(result.saved) + '#work');
  close();
  if (action === 'send' || action === 'repeat') {
    h.input = '';
    h.selection = '';
    h.files = [];
    h.scope = '';
  }
  if (tab) h.tab = tab;
  if (action === 'repeat') h.page = 0;
  await load({ id: result.id, version: result.version, thread: result.thread });
  if (action === 'confirmInterview') toast(h.data.canShare ? '已保存个人纪要' : '已保存纪要，定义修改需单独确认');
  if (action === 'merge') toast('已合入草稿，原工作稿与发布版保持不变');
  if (action === 'share') toast('已提交选中的说明，等待专家确认');
}
B.reloadChat = () => load(scope());
function inputUI() {
  $('#h-selected').innerHTML = selections();
  $('.h-textbox textarea')?.focus();
}
function newSession(id = '', trialOf = '', mounting = false) {
  const h = state(),
    d = h.data;
  close();
  Object.assign(h, {
    tab: 'work',
    files: [],
    input: '',
    page: 0,
    selection: '',
    scope: '',
    edits: new Map(),
  });
  return load({ id: d?.id || B.s.id, version: d?.version || '', thread: id, trialOf }, mounting);
}

// A work request and an interview are separate inputs. Keep an unsent draft only
// in this browser, scoped to the current account, Agent, revision and thread.
async function openInterview(id) {
  const h = state() || B.parked;
  if (h?.desk && !h.data.thread?.dora) {
    h.lastWork = {
      id: h.data.thread?.id || '', trialOf: h.data.trialOf?.id || '', rev: h.data.rev,
      input: h.input, files: h.files, selection: h.selection, scope: h.scope, page: h.page,
    };
  }
  if (h?.data.thread?.id === id && h.desk) return B.showDesk('draft');
  await (state() ? newSession(id) : B.showDesk('draft', {thread: id}));
  if (h && state() === h && h.pausedTalk?.id === id && thread()?.id === id) {
    if (h.pausedTalk.serial === thread().serial && thread().canWrite) h.input = h.pausedTalk.input;
    h.pausedTalk = null;
    render();
  }
}

async function pauseInterview() {
  const h = state(), t = thread(), prior = h.lastWork;
  h.pausedTalk = { id: t.id, serial: t.serial, title: t.dora.title, input: h.input };
  await newSession(prior?.id || '', prior?.id ? '' : prior?.trialOf);
  if (state() !== h) return;
  if (prior && prior.rev === h.data.rev && (!thread() || thread().canWrite)) {
    const {input, files, selection, scope, page} = prior;
    Object.assign(h, {input, files, selection, scope, page});
    render();
  }
  h.lastWork = null;
}
function rerun(source) {
  state().repeatSource = {thread: source.id, serial: source.serial};
  modal(
    '用原输入重新生成',
    `<p>使用当前版本、原输入和首次出稿要求（含出稿前最近 6 条讨论）。不带入旧稿和出稿后的修改指令。</p>
      <p>${e(source.project.files.join(' · '))}</p>${primary('hRunAgain', '交给 dsh Flash 重新生成')}`,
    'small-dialog'
  );
}
export function startDora(focus = '', issue = '') {
  const d = state()?.data || B.s;
  if (!state() && !d.canConverse) return toast('当前草稿暂未接通 dsh Flash，仍可查看已确认的纪要。', true);
  interviewPicker(d, focus, false, issue);
}
handlers({
  hDoraStart: (focus) => startDora(focus, state() ? '' : B.mapIssue || ''),
  hDoraRead: openInterview,
  hPauseDora: pauseInterview,
  hWork: () => thread()?.dora ? pauseInterview() : B.showDesk('draft'),
  hDoraLogs: interviewHistory,
  hDoraAgain: (focus) => startDora(focus),
  hDoraReview: () => state().input.trim()
    ? toast('还有未发送的回答，请先发送或清空输入框。', true)
    : submit('summarize', { authorized: true }, 'review'),
  hDoraRetry: () => submit('retryInterview', { authorized: true }),
  hInvite: access,
  hRevoke: (key) =>
    modal(
      '收回试用权限',
      `<p>该账号将无法再打开这份试用快照和关联的对话。</p>${primary('hRevokeNow', '确认收回', key)}`,
      'small-dialog'
    ),
  hRevokeNow: (key) => accessChange('revoke', { key, confirmed: true }),
  hHistory: historyPanel,
  hHistoryGo: id => newSession(id),
  hTrial: id => newSession('', id),
  hNew: () => newSession(),
  hPick: () => $('#h-attachments')?.click(),
  hFolder: () => $('#h-folder')?.click(),
  hFocus: () => $('.h-textbox textarea')?.focus(),
  hCase: () =>
    modal(
      '选择一组历史输入',
      `<div class="h-history">${state()
        .data.cases.map(
          (c, i) =>
            `<button data-act="hSelect" data-arg="${i}"><span>${e(c.id)}<small>${c.files.map(e).join(' · ')}</small></span>${ic('right')}</button>`
        )
        .join('')}</div>`
    ),
  hSelect: (i) => {
    state().files = [];
    state().selection = state().data.cases[Number(i)].id;
    close();
    inputUI();
  },
  hRemove: (i) => {
    state().files.splice(Number(i), 1);
    inputUI();
  },
  hClear: () => {
    state().selection = '';
    inputUI();
  },
  hTrace: token => {
    const trace = thread()?.project?.trace[token];
    if (!trace) return;
    Object.assign(state(), {page:trace.page - 1, traceToken:token, tab:'work', preview:null});
    if ($('.desk-view')) canvasOnly();
    else render();
    $('#h-art .mini-trace')?.scrollIntoView({block:'nearest'});
  },
  hTab: (key) => {
    state().tab = key;
    canvasOnly();
  },
  hPrev: () => {
    state().traceToken = '';
    state().page--;
    canvasOnly();
  },
  hNext: () => {
    state().traceToken = '';
    state().page++;
    canvasOnly();
  },
  hCancelPreview: () => {
    state().page = state().preview.returnPage;
    state().preview = null;
    canvasOnly();
  },
  hPreview: async (turn) => {
    if (state().desk?.content) await B.showDesk('draft');
    const h = state();
    const proposal = thread().messages.find(m => m.id === turn && m.canAccept)?.proposal;
    if (!proposal) throw Error('此改稿已更新，请重新选择。');
    const p = await fetchData('conversationPreview', { ...scope(), turn });
    h.preview = { pages: p.pages, turn, returnPage: h.preview?.returnPage ?? h.page };
    h.tab = 'work';
    const focus = proposal.changes[0]?.page || 1;
    h.page = Math.max(0, Math.min(p.pages.length, focus) - 1);
    canvasOnly();
  },
  hDownload: async (format) => {
    const path =
      '/api/studio/build-file?' + new URLSearchParams({ what: 'conversation', ...scope(), format });
    const result = await request(path, undefined, true);
    const link = document.createElement('a');
    link.href = URL.createObjectURL(await result.blob());
    link.download = decodeURIComponent(
      result.headers.get('Content-Disposition')?.split("''")[1] || '交付件.' + format
    );
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  },
  hPrior: () => modal('选择我的工作稿', `<div class="h-history">${state().data.threads
    .filter(r => r.hasOutput).map(r => `<button data-act="hPriorPick" data-arg="${e(r.id)}">
      <span>${e(r.name)}</span><small>草稿 r${r.base} · ${date(r.updated)}</small></button>`).join('')}</div>`, 'small-dialog'),
  hPriorPick: async id => {
    const d = state().data;
    const prior = await fetchData('conversation', {id:d.id, version:d.version, thread:id});
    if (!prior.thread.canRepeat || prior.rev !== d.rev) throw Error('草稿已更新，请刷新后重新选择。');
    rerun(prior.thread);
  },
  hRepeat: () => rerun(thread()),
  hRunAgain: () => submit('repeat', { ...state().repeatSource, authorized: true }, 'work'),
  hSave: () =>
    modal(
      '将当前稿保存为项目',
      `<p>以本次锁定的发布版创建项目，保留原输入、已应用的修改和对话。未分享的建议留在个人会话中。</p>
        <label class="tick"><input type="checkbox" id="project-investigate" checked>
        <span>允许 Flash 自主调查本次输入和工作稿。调查仅自己可见，另计模型调用。</span></label>
        ${primary('hProject', '保存并打开项目')}`,
      'small-dialog'
    ),
  hProject: () => submit('save', { confirmed: true, investigate: !!$('#project-investigate')?.checked }),
  hrDismiss: (key) => submit('dismiss', { key }, 'review'),
  hrRefresh: () => submit('summarize', { authorized: true }, 'review'),
});
forms({
  hInterview: async (data) => {
    if (!data.focus && !data.investigation && !data.feedback) throw Error('请先选择决策或动作。');
    const d = state()?.data || B.s;
    progress(data.investigation || data.feedback ? 'Flash 正在根据本次发现准备访谈…' :
      data.benchmark ? '正在打开评测提出的问题…' :
      data.correction ? '正在核对你提出的修改…' : 'dsh Flash 正在阅读决策和动作，准备第一个问题…');
    const result = await withChatWait(send({
      op: 'conversation', action: 'interview', id: d.id, rev: d.rev, version: state() ? d.version : '',
      authorized: true, focus: data.focus, issue: data.issue, feedback:data.feedback, correction: data.correction,
      ...(data.investigation ? {investigation:data.investigation, finding:Number(data.finding)} : {}),
      ...(data.benchmark ? {benchmark:data.benchmark, finding:Number(data.finding)} : {}),
    }));
    close();
    if (!state()) await current();
    return openInterview(result.thread);
  },
  hDoraConfirm: (data) => state().input.trim()
    ? toast('还有未发送的补充，请先发送或清空输入框。', true)
    : submit('confirmInterview', { finding: data.finding, confirmed: !!data.confirmed, resolve: !!data.resolve, trialOnly: !!data.trialOnly }, 'review'),
  hAccess: (data) => accessChange('invite', { member: data.member, confirmed: !!data.confirm }),
  hTalk: async (data) => {
    const h = state();
    h.input = data.text;
    if (thread()?.dora) return submit('send', { text: data.text, authorized: true });
    if (data.rowStudy && (!h.files.length || h.selection))
      return toast('逐行试算请添加本次新输入。', true);
    if (!thread() && h.data.checkpoint && !h.files.length)
      return toast('请先添加本次试做的新输入。', true);
    if (!thread() && h.data.trialOf && !h.files.length && !h.selection)
      return toast('请先添加试做资料，或选用原输入。', true);
    if (h.files.length) progress(`正在登记 ${h.files.length} 份输入…`);
    const inputs = await inputRows(h.files);
    await submit(
      'send',
      {
        text: data.text,
        inputs,
        allowImages: !!data.allowImages,
        ...(data.rowStudy ? {
          rowStudy: h.data.rowStudy.pin, formats: ['xlsx'],
          columns: data.columns?.trim() ? data.columns.split('、').map(s => s.trim()) : []
        } : {}),
        case: h.selection,
        name: data.scope?.trim() || (inputs.length || h.selection ? '本次输入的全部范围' : '业务讨论'),
        page: chatPage() + 1,
        authorized: true,
      },
      'work'
    );
  },
  hAccept: (data) =>
    submit('accept', { turn: state().preview.turn, confirmed: true, replace: !!data.replace }, 'work'),
  hrReview: (_, f) =>
    submit(
      state().data.canShare ? 'share' : 'merge',
      { ...selectedEdits(f), share: state().data.canShare, verifyCorrections: !!f.elements.verifyCorrections?.checked },
      'review'
    ),
});
function addInputs(el) {
  if (!el.files.length) return;
  const h = state();
  for (const file of selectedFiles(el.files)) h.files.push(file);
  h.selection = '';
  el.value = '';
  inputUI();
}
watch({hAttachments:addInputs, hFolderFiles:addInputs});
document.addEventListener('input', ({ target }) => {
  if (!state() || !target.closest?.('.h-workspace')) return;
  if (target.matches('.h-textbox textarea')) state().input = target.value;
  if (target.matches('[name=finding]')) state().finding = target.value;
  if (target.matches('.h-scope')) state().scope = target.value;
  const row = target.closest('[data-edit-id]');
  if (row && target.name === 'body') state().edits.set(row.dataset.editId, target.value);
});
document.addEventListener('keydown', (ev) => {
  if (ev.target.closest?.('.h-textbox textarea') && ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) {
    ev.preventDefault();
    ev.target.form.requestSubmit();
  }
});
