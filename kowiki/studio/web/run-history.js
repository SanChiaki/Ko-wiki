// Visibility and verification are separate host operations on an immutable run.
import {
  $, B, btn, close, current, date, e, fetchData, handlers, ic, ico, modal,
  pill, primary, progress, send, space, toast,
} from './build-base.js';
import { runViewer, onTrace } from './run-lineage.js';
import { layerReview } from './layer-review.js';
import { steps } from './run-details.js';

const filters = [
  ['all', '全部', () => true],
  ['mine', '我发起的', r => r.mine],
  ['private', '仅自己', r => !r.shared],
  ['team', '团队可见', r => r.shared],
  ['verification', '版本验证', r => r.attempt],
];

export function resetHistory() {
  B.runList = [];
  B.runFilter = 'all';
  B.runDetail = null;
  B.runPage = 0;
  B.runToken = '';
  B.runModal = null;
}

export function historyPath() {
  const current = B.runList.find(r => (r.attempt || r.id) === B.selected);
  return '/runs' + (current ? '/' + encodeURIComponent(current.id) : '');
}

export async function readHistory() {
  const s = space();
  const history = await fetchData('runHistory');
  if (space() !== s) return;
  if (history.rev !== s.rev) await current();
  B.runList = history.entries;
  B.runDetail = null;
  const key = B.selected;
  if (!key) return;
  const row = B.runList.find(r => r.id === key || r.attempt === key);
  if (!row) {
    B.selected = '';
    toast('此运行不可用或已停止共享。', true);
  } else if (row.attempt) {
    B.selected = row.attempt;
  } else {
    B.runDetail = await fetchData('runDetail', {key:row.id});
  }
}

function visibility(shared) {
  return `<span class="rh-visibility${shared ? ' rh-team' : ''}">${ic(shared ? 'user' : 'lock',14)}${shared ? '团队可见' : '仅自己'}</span>`;
}

function verification(row) {
  if (!row.attempt) return '<span class="rh-na">未纳入</span>';
  if (!row.current) return pill('历史验证');
  return row.confirmed ? pill('已确认','green') : pill('本版待确认','amber');
}

export function runActions(access) {
  if (!access) return '';
  const verify = access.offer ? btn('hOffer','纳入版本验证','check','slim primary',access.id)
    : access.attempt ? btn('openRun','查看版本验证','check','slim',access.attempt) : '';
  return `<div class="rh-actions">
    ${visibility(access.shared)}
    ${access.canShare ? btn('shareRun','共享运行','user','slim',access.id) : ''}
    ${access.canWithdraw ? btn('withdrawRun','停止共享','','slim',access.id) : ''}
    ${verify}
  </div>`;
}

function runItem(r) {
  return `<button type="button" data-act="openRun" data-arg="${e(r.id)}" class="rh-row">
    <span class="rh-identity"><i>${ic('ppt',18)}</i><span>
      <b>${e(r.name)}</b>
      <small>${e(r.owner)} · ${date(r.time)} · 草稿 r${r.base} · ${r.pages} 页${r.revision > 1 ? ' · 稿件 r' + r.revision : ''}</small>
    </span></span>
    <span>${visibility(r.shared)}</span><span>${verification(r)}</span>${ic('right',16)}
  </button>`;
}

function runRows() {
  const entries = B.runList;
  const groups = filters.map(([key,label,select]) => ({key,label,rows:entries.filter(select)}));
  const shown = groups.find(g => g.key === B.runFilter);
  return `<div class="rh-filters" role="group" aria-label="筛选运行">
    ${groups.map(g => `<button type="button" data-act="filterRuns" data-arg="${g.key}" aria-pressed="${shown === g}">${g.label}<span>${g.rows.length}</span></button>`).join('')}
    </div>
    ${shown.rows.length ? `<section class="rh-list">
      <div class="rh-columns"><span>运行与发起人</span><span>可见范围</span><span>版本验证</span></div>
      ${shown.rows.map(runItem).join('')}</section>`
    : `<div class="rh-empty">${ic('history',26)}<b>${entries.length ? '此范围暂无运行' : '还没有运行记录'}</b>
       <p>${entries.length ? '切换筛选条件，或新建一次试做。' : '生成工作稿后，可以在这里查看成品、血缘和共享范围。'}</p></div>`}`;
}

function runList() {
  const s = space();
  return `<div class="rh-history">
    <div class="rh-caption"><div><h2>运行记录</h2><p>新试做仅自己可见。共享后可单独选择是否纳入版本验证。</p></div>
      <div class="actions">${ico('reloadRuns','refresh','刷新运行记录')}
        ${s.canConverse ? primary('hNew','新试做','','add') : ''}</div>
    </div>
    <div id="rh-rows">${runRows()}</div>
    ${s.canConverse && s.gates.canRunTrial ? `<div class="rh-footer">${ic('refresh',15)}<span>需要回放历史问题或指定验证输入？</span>${btn('workPane','按登记输入验证版本','next','link slim','verify')}</div>` : ''}
  </div>`;
}

function renderSnapshot() {
  const {entry:r, project:p} = B.runDetail;
  const access = r.actions;
  const info = access?.reason || (!r.mine ? '共享快照仅供查看，后续对话和改稿由发起人单独管理。'
    : !r.shared ? '共享后可将符合条件的首稿纳入版本验证。' : '这次运行可以纳入版本验证，确认后才会更新本版验证记录。');
  return `<article class="card pad rh-detail">
    <div class="rh-caption"><div><h2>${e(r.name)}</h2><p>${e(r.owner)} · ${date(r.time)} · 草稿 r${r.base} · 稿件 r${r.revision}</p></div>
      ${access ? runActions(access) : visibility(r.shared)}</div>
    <div class="rh-notice">${ic('info',15)}<span>${e(info)}</span></div>
    <div class="rh-result"><b>成品与血缘</b><div class="actions">
      ${p.review.formats.map(fmt => btn('file',fmt.toUpperCase(),'download','slim','runFile|'+r.id+'|'+fmt)).join('')}
      ${btn('file','导出血缘','flow','slim','runLineage|'+r.id)}
    </div></div>
    ${layerReview(p.layerReview)}
    <div id="rh-art">${snapshotViewer()}</div>
    <div class="rh-summary"><b>成品检查</b>
      ${pill(p.scopePending ? '适用范围待确认' : p.run.incomplete ? '未完成' : p.review.counts.error ? '有错误' : '待业务复核','amber')}
      <span>${p.review.linked} / ${p.review.elements} 个要素有依据</span>
    </div>
    ${p.review.issues.map(i => `<p class="rh-issue">${i.page ? '第 ' + i.page + ' 页 · ' : ''}${e(i.reason)}
      ${p.trace[i.token] ? btn('historyProof','查看血缘','flow','link slim',i.token) : ''}</p>`).join('')}
    ${steps(p.run, p.facts)}
  </article>`;
}

function snapshotViewer() {
  return runViewer(B.runDetail.project, {host:'snapshot',page:B.runPage,token:B.runToken});
}
onTrace('snapshot', jump);
function jump(page, token = '') {
  B.runPage = page;
  B.runToken = token;
  $('#rh-art').innerHTML = snapshotViewer();
}

export function records(trial, incidentRows) {
  if (!B.selected) return runList() + incidentRows();
  const row = B.runList.find(r => (r.attempt || r.id) === B.selected);
  return `<div class="rh-history">
    <div class="rh-back">${btn('listRuns','运行记录','back','link slim')}
      ${row?.attempt ? visibility(row.shared) + verification(row) : ''}
      ${row?.thread && space().canConverse ? btn('hHistoryGo','打开我的对话','chat','link slim',row.thread) : ''}</div>
    ${B.runDetail ? renderSnapshot() : trial({record:row})}
  </div>`;
}

function target(key) {
  const h = B.harness;
  if (B.workPane === 'runs' && B.runDetail?.entry.id === key) {
    const {entry, project, rev} = B.runDetail;
    return {key, rev, name:entry.name, project, access:entry.actions, inHistory:true};
  }
  const t = h.data.thread;
  if (t?.runAccess?.id !== key) throw Error('请重新打开要操作的运行。');
  return {key, rev:h.data.rev, name:t.name, project:t.project, access:t.runAccess};
}

function changeVisibility(key, share) {
  const current = target(key);
  B.runModal = current;
  const {name, project} = current;
  modal(share ? '共享这次运行' : '停止共享这次运行',
    `<div class="rh-dialog"><h3>${e(name)}</h3>
      <p>稿件 r${project.revision} · ${project.pages.length} 页 · ${e(space().team)}</p>
      ${share ? `<p>本团队开发者可查看和下载本版成品与血缘，包括引用的文件名、位置、取值和计算逻辑，并可查看运行步骤摘要。血缘不附带查询样例行。</p>
        <p>原始输入文件、私人对话、修改建议和后续改稿保持私有。请先核对成品及引用中的敏感内容。</p>
        <p class="rh-notice">${ic('info',16)}共享仅改变可见范围，保留原有验证和签认。</p>`
      : '<p>团队成员将无法再通过运行记录查看或下载此稿。已经下载的副本仍由对方保管。</p>'}
      <div class="actions">${btn('close','取消')}${primary('confirmRunVisibility',share ? '确认共享' : '停止共享',share ? 'shareRun':'withdrawRun',share ? 'user':'lock')}</div>
    </div>`, 'small-dialog');
}

async function change(op) {
  const {key,inHistory} = B.runModal;
  const result = await send({op, id:space().id, key, confirmed:true});
  close();
  B.runModal = null;
  // Keep the row visible when its new visibility no longer matches the previous filter.
  if (['private','team'].includes(B.runFilter)) B.runFilter = 'all';
  if (inHistory) await B.go(3,true);
  else await B.reloadChat();
  toast(result.message);
}

function offer(key) {
  const row = B.runModal = target(key);
  const {access:{offer},project} = row;
  modal('纳入版本验证',
    `<div class="rh-dialog"><h3>${e(row.name)}</h3>
      <p>历史输入 · ${e(offer.case)} · ${project.pages.length} 页</p>
      <p>以下出稿要求和原始回执将随首稿、完整依据（包括查询样例）和检查结果一同提供给开发团队。</p>
      <blockquote>${e(offer.request)}</blockquote>
      <p>直接复用已生成的文件。此次运行将替换当前版本验证记录，原确认失效，仍需单独确认和独立验收。</p>
      <p>纳入后需保留团队复核依据，无法再停止共享。</p>
      <label class="tick"><input id="record-investigate" type="checkbox">
        <span>另行授权 Flash 调查本稿、本次输入、同案原件和通用学习资料。调查记录对团队可见，另计模型调用。</span></label>
      <div class="actions">${btn('close','取消')}${primary('hRecordTrial','确认纳入','','check')}</div>
    </div>`, 'small-dialog');
}

async function verify() {
  const {key,rev,access:{offer}} = B.runModal;
  const investigate = !!$('#record-investigate')?.checked;
  progress(investigate ? '正在纳入验证并调查本次交付…' : '正在核对原始成品与运行回执…');
  await send({op:'conversation',action:'recordTrial',id:space().id,rev,key,
    thread:offer.thread,serial:offer.serial,confirmed:true,investigate});
  close();
  B.runModal = null;
  await current();
  B.runFilter = 'all';
  await openRun(key);
  toast('已纳入版本验证，仍需单独确认结果。');
}

function openRun(key) {
  B.selected = key;
  B.page = B.runPage = 0;
  B.token = B.runToken = B.trialEdition = '';
  return B.go(3,true);
}
handlers({
  openRun,
  listRuns: () => openRun(''),
  reloadRuns: () => B.go(3,true),
  filterRuns: filter => {
    B.runFilter = filter;
    $('#rh-rows').innerHTML = runRows();
    $('[data-act=filterRuns][aria-pressed=true]')?.focus({preventScroll:true});
  },
  historyProof: token => {
    jump(B.runDetail.project.trace[token].page-1,token);
    $('#rh-art')?.scrollIntoView({block:'nearest'});
  },
  shareRun: key => changeVisibility(key,true),
  withdrawRun: key => changeVisibility(key,false),
  confirmRunVisibility: change,
  hOffer: offer,
  hRecordTrial: verify,
});
