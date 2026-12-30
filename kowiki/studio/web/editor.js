import { finalButton } from './project-delivery.js';
import { feedbackEntry } from './harness-project.js';
import { withChatWait } from './harness-review.js';
import { summary as agentSummary, proposalCard } from './agent-run.js';
import { driver, steps, runText, answerSources } from './run-details.js';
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
  label,
  opts,
  tabbar,
  submit,
  display,
  empty,
  tip,
  form,
  act,
  modal,
  close,
  navigate,
  op,
  run,
  confirmDo,
  toast,
  canWrite,
  active,
  byId,
} from './ui.js';
import { deliverySummary, deliveryPrompt, planList, proposalActions } from './delivery.js';
import { extensionPanel, toolButtons } from './extensions.js';
import { workButton } from './work-orders.js';
import { artwork, tokenItem } from './drawing.js';

function localChoice(s) {
  return 'koLocalChat:' + JSON.stringify([s.user, s.id]);
}

export function initialChatMode(s) {
  if (s?.agentRun) return s.model ? 'model' : 'local';
  return s?.model && s.preferDshChat && !sessionStorage.getItem(localChoice(s)) ? 'model' : 'local';
}

function previewProposal(p) {
  if (p.kind === 'presentation') return planList(p);
  if (p.kind === 'tool')
    return `<b>${esc(U.s.tools.find((t) => t.capability === p.capability)?.label || '只读工具')}</b><p>只预览结果，不修改项目。</p>`;
  if (p.kind === 'fields')
    return Object.entries(p.values)
      .map(
        ([k, v]) =>
          `<div class="diff"><span>${esc(U.s.fields[k]?.label || k)}</span><del>${esc(display(U.s.fields[k]?.value))}</del>${ic('arrow', 13)}<b>${esc(display(v))}</b></div>`
      )
      .join('');
  if (p.kind === 'generate') return '<b>更新交付稿，保留已编辑的内容</b>';
  if (p.kind === 'edit')
    return `<small>${esc(byId(p.page)?.title)} · ${esc(tokenItem(p.page + '/' + p.item)?.label)}</small><div class="prose">${esc(p.text)}</div>`;
  if (p.kind === 'slides')
    return p.pages
      .map(
        (page) =>
          `<details><summary>${esc(page.title)}</summary>${page.points.map((i) => `<p>${esc(i.text)}</p>`).join('')}</details>`
      )
      .join('');
  return '';
}
function messages() {
  const s = U.s;
  return s.messages
    .map((m) => {
      if (m.role === 'user') return `<div class="msg user-msg"><div class="prose">${esc(m.text)}</div></div>`;
      if (m.run)
        return `<div class="msg agent-msg"><small>${ic('spark', 15)} ${esc(driver(m.run))}</small>
          <div class="prose">${runText(m.text)}</div>${answerSources(m.run)}${steps(m.run,s.facts)}${proposalCard(m)}</div>`;
      let accepted = m.accepted,
        expired = m.rev !== s.rev || (s.deliveryPlan && m.proposal?.kind === 'generate');
      let change = m.proposal
        ? `<div class="proposal">${!accepted && !expired ? previewProposal(m.proposal) : ''}
   ${accepted ? pill('已应用 · r' + (accepted.rev || accepted), 'green') : expired ? pill('项目已更新，请重新推演') : canWrite() ? (m.proposal.kind === 'presentation' ? proposalActions(m) : m.proposal.kind === 'tool' ? btn('previewTool', '运行预览', 'fn', 'primary', m.proposal.capability) : btn('accept', '确认应用', 'check', 'primary', m.id)) : ''}</div>`
        : '';
      return `<div class="msg agent-msg"><small>${ic('spark', 15)} ${esc(m.model === 'local' ? '本地助手' : m.model)}</small><div class="prose">${esc(m.text)}</div>${change}</div>`;
    })
    .join('');
}
function intro() {
  if (U.s.agentRun) return agentSummary(U.s);
  const s = U.s,
    f = s.facts,
    inputs = Object.values(s.docs).filter((d) => d.role === 'input'),
    spec = s.extension;
  const pending = Object.values(f).filter((v) => v.pending || v.value === '待核');
  const kpis = spec.metrics.filter(([key]) => Object.hasOwn(f, key));
  const inputNames = inputs.map((d) => d.name.replace(/\.xlsx$/i, '')).slice(0, 3);
  const first = `<div class="intro">
 <div class="assistant-label"><span>${ic('spark', 16)}</span>${esc(spec.assistant)}</div>
 <p>${inputs.length ? `已载入 <strong>${inputs.length}</strong> 份业务输入，当前工作稿共 <strong>${s.pages.length}</strong> 页。` : '先导入业务资料，再把原文位置绑定到项目字段。也可以直接填写参数表。'}</p>
 ${
   kpis.length && inputs.length
     ? `<div class="summary-card">
 <div class="pushrow"><h4>${esc(spec.heading)}</h4>${btn('openFact', '看依据', 'flow', 'link slim', kpis[0][0])}</div>
 <div class="kpi-row">${kpis.map(([k, caption]) => `<button data-act="openFact" data-arg="${esc(k)}" title="${esc(f[k].label)}"><span>${esc(caption)}</span><strong>${esc(display(f[k].value))}</strong><small>${f[k].value == null ? '' : esc(f[k].unit)}</small></button>`).join('')}</div>
 ${pending.length ? `<button class="attention" data-act="openFact" data-arg="${esc(Object.keys(f).find((k) => f[k].pending || f[k].value === '待核'))}">${ic('alert', 14)} ${esc(cut([...new Set(pending.map((v) => v.label.replace(/结果$/, '')))].join('、'), 21))}待确认 ${ic('right', 14)}</button>` : `<div class="attention done">${ic('check', 14)} 未发现显式待核项</div>`}
 </div>`
     : `<p class="subnote">${esc(s.announcement || s.guidance || '选择出稿范围并检查依据。')}</p>`
 }
 ${inputs.length ? `<button class="source-list" data-act="docs">${ic('stack', 15)}<span class="ellip">${esc(inputNames.join(' · '))}</span>${ic('right', 14)}</button>` : btn('docs', '查看资料', 'project', 'slim')}
 </div>`;
  return first;
}
function generationButton(compact = false) {
  if (!canWrite()) return '';
  if (!U.s.deliveryPlan)
    return compact ? ico('generate', 'refresh', '更新交付稿') : btn('generate', '生成方案', 'spark', 'tint');
  const label = U.s.canRepeatRelease ? '同版另建工作稿' : '更换输入说明';
  const icon = U.s.canRepeatRelease ? 'add' : 'info';
  return compact ? ico('replaceInputs', icon, label) : btn('replaceInputs', label, icon, 'tint');
}

function replaceInputs() {
  const { agent, version, releaseHash, candidate } = U.s.selection;
  if (U.s.canRepeatRelease && agent && version && releaseHash) {
    const url = '/builder.html#use/' + [agent, version, releaseHash].map(encodeURIComponent).join('/');
    if (U.chatDraft?.trim() || Object.keys(U.fieldDraft || {}).length)
      return confirmDo(
        '离开当前工作稿',
        '未发送的对话与未保存的表单会丢失。已保存的工作稿和资料将保留。',
        () => location.assign(url),
        '继续另建'
      );
    return location.assign(url);
  }
  const explanation = U.s.wikiTrace?.mustReview
    ? '维护者已要求复核当前知识。原稿保留，请联系专家确认新版本后另建项目。'
    : releaseHash
    ? '已锁定 Agent v' + esc(version) + '。当前账号可使用本项目，另建工作稿还需相应团队的发布版授权。'
    : '这份工作稿来自候选试做' + (candidate ? '（' + esc(candidate) + '）' : '') +
      '。请由开发者在原构建任务中更换试做输入，或从原候选另行回放。';
  modal(
    '更换项目输入',
    '<p>' + explanation + '</p><p>可在「资料」中添加依据并手工绑定字段。补充资料不会替换生成时的输入。</p>' +
      btn('docs', '查看项目资料', 'project', 'primary'),
    'small'
  );
}

function chat() {
  const s = U.s,
    write = canWrite() && (!s.agentRun || s.model);
  const prompts = s.extension.prompts;
  const choice = s.agentRun
    ? `<span class="model-choice" title="将问题、原始输入与当前稿交给 dsh"><i></i>${s.modelName === 'deepseek-flash' ? 'dsh · Flash' : esc(s.modelName)}</span>`
    : `${ico('upload', 'add', '导入项目资料', 'input')}<button class="model-choice" data-act="mode" type="button"><i></i>${U.mode === 'local' ? '本地推演' : U.s.modelName === 'deepseek-flash' ? 'dsh · Flash' : '模型对话'}${ic('down', 13)}</button>`;
  return `<aside class="chat-side ${U.mobileChat ? 'mobile-on' : ''}">
 <div class="chat-head"><div class="minirow">${ic('chat', 18)}<b>对话</b></div><div class="actions">${generationButton(true)}${ico('togglePanel', 'close', '返回画布', '', 'chat-fold')}</div></div>
 ${s.agentRun?feedbackEntry(s):deliverySummary()}
 <div class="chat-stream scroll" data-scroll="chat">${intro()}${messages()}
 ${write ? `<div class="prompts"><small>${s.messages.length ? '继续推演' : '可以这样问'}</small>${prompts.map((a) => btn('suggestChat', a, '', 'suggestion', a)).join('')}</div>` : ''}</div>
 ${
   write
     ? `<div class="compose">${s.agentRun?'':deliveryPrompt()}<form data-form="speak"><textarea rows="3" id="draft-msg" name="text" maxlength="2400" placeholder="说说你的要求，或询问当前页面…" aria-label="给方案助手发送消息" required>${esc(U.chatDraft)}</textarea>
 <div class="pushrow"><div class="minirow">${choice}</div>
 <button class="send" type="submit" aria-label="发送消息">${ic('send', 20)}</button></div></form><small>${U.mode === 'model' && s.modelName === 'deepseek-flash' ? '发送时由 dsh Flash 读取对话与项目，整理修改建议' : 'Enter 发送 · Shift + Enter 换行'}</small></div>`
     : `<div class="compose">${tip(s.agentRun && !s.model ? '此版本未启用 dsh 对话。仍可手工编辑和检查交付物。' : '当前身份只读。')}</div>`
 }
 </aside>`;
}
function fieldInput(k, v) {
  const value = Object.hasOwn(U.fieldDraft, k) ? U.fieldDraft[k] : (v.value ?? '');
  const extra = `name="${esc(k)}" data-field="${esc(k)}" aria-label="${esc(v.label)}" ${canWrite() ? '' : 'disabled'}`;
  const inp =
    v.type === 'choice'
      ? `<select ${extra}>${opts([['', '未填'], ...v.choices], value)}</select>`
      : `<input ${extra} type="${['number', 'integer'].includes(v.type) ? 'number' : 'text'}" step="${v.type === 'integer' ? '1' : 'any'}" value="${esc(value)}" placeholder="待核">`;
  const e = v.source || {};
  const n = Object.values(U.s.trace).filter((t) => t.path.includes(k)).length;
  return `<div class="field-cell ${Object.hasOwn(U.fieldDraft, k) ? 'changed' : ''}"><div class="pushrow"><b>${esc(v.label)}</b>${btn('openFact', n + ' 处引用', 'flow', 'link slim', k)}</div><div class="finput">${inp}${v.unit ? `<span>${esc(v.unit)}</span>` : ''}</div>
 ${e.ref ? `<button type="button" class="where" data-act="locate" data-arg="${esc(JSON.stringify([e.ref, e.location]))}">${ic('file', 13)} ${esc(e.location)}</button>` : `<small>${e.type === 'manual' ? '手工修订 · ' + esc(e.by) : '未绑定原文'}</small>`}</div>`;
}
function formEditor() {
  let groups = new Map();
  for (const [k, v] of Object.entries(U.s.fields)) {
    let g = v.group || '补充字段';
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push([k, v]);
  }
  return `<form data-form="fields" class="field-form"><div class="field-head pushrow"><h3>项目参数</h3><div class="actions">${btn('docs', '从原文绑定', 'link')}${canWrite() ? submit('应用修改') : ''}</div></div>
 <div data-scroll="fields" class="scroll">${Array.from(groups, ([title, items]) => `<section class="card"><div class="pushrow"><h3>${esc(title)}</h3>${pill(items.length + ' 个字段')}</div><div class="field-grid">${items.map(([k, v]) => fieldInput(k, v)).join('')}</div></section>`).join('') || empty('请先从业务输入绑定字段', '可从表格单元格、文稿页面或文本行开始。', 'form')}
 ${U.s.tools.length ? `<section class="card"><h3>工具预览</h3><p class="muteline">工具读取当前已保存的项目输入。修改表单后，请先应用修改。</p><div class="actions wrap">${toolButtons()}</div></section>` : ''}
 ${groups.size && canWrite() ? `<section class="card">${label('本次修改依据', `<input name="_reason" id="field-reason" placeholder="例如现场复测记录，手工修订会保留原值与操作人" maxlength="500" value="${esc(U.fieldReason)}">`)}</section>` : ''}
 </div></form>`;
}
function controls(p, i) {
  const drawing = U.s.extension.diagrams.some(([key]) => key === U.sub);
  const locked = !canWrite(),
    disable = locked ? 'disabled' : '';
  return `<div class="tool-strip">
 <div class="actions">
 ${ico('pageOps', 'layout', '管理页面')}<i></i>
 ${btn('addElement', '文本', 'text', 'plain slim', 'text', disable)}
 ${btn('addElement', drawing ? '设备' : '形状', 'box', 'plain slim', 'box', disable)}
 ${ico('addElement', 'oval', '圆形', 'ellipse', '', disable)}
 ${btn('connect', '连线', 'wire', 'plain slim ' + (U.connect ? 'active' : ''), '', disable)}
 <i></i>${ico('editItem', 'edit', '编辑选中要素', '', '', i && !locked ? '' : 'disabled')}${ico('removeItem', 'trash', '删除选中要素', '', '', i && !locked ? '' : 'disabled')}
 </div>
 <div class="actions">${btn('locateItem', '血缘', 'flow', 'plain slim')}${ico('full', 'zoom', '全屏预览')}</div></div>`;
}
function slides() {
  const p = active(),
    i = p.items.find((x) => x.id === U.item);
  const details = U.connect
    ? `<div class="inline">${ic('wire', 15)}${U.connect.start ? '选择终点设备' : '选择起点设备'}${btn('connect', '取消', '', 'slim')}</div>`
    : i
      ? `<div class="inline"><strong>${esc(cut(i.label, 18))}</strong>${badge(i.status)}${i.overflow ? pill('文字溢出', 'red') : ''}${canWrite() ? btn('editItem', '编辑属性', 'edit', 'link slim') : ''}</div>`
      : `<span class="muteline">${ic('info', 14)}${canWrite() ? '单击选中，拖动调整位置，双击编辑' : '选中要素后可查看血缘'}</span>`;
  return `<div class="deck-shell">${controls(p, i)}
 <div class="scene ${U.connect ? 'connecting' : ''}"><div class="scene-top pushrow"><span><b>${esc(p.title)}</b></span><span class="count">${p.number} / ${U.s.pages.length}</span></div>
 <div class="fitbox"><div class="drawing" id="drawing">${artwork(p, U.item, true)}</div></div>
 <div class="scene-bottom pushrow">${details}<div class="inline">${ico('slideStep', 'left', '上一页', '-1', '', p.number === 1 ? 'disabled' : '')}${ico('slideStep', 'right', '下一页', '1', '', p.number === U.s.pages.length ? 'disabled' : '')}</div></div></div>
 <div class="filmstrip" data-scroll="film">${U.s.pages.map((pg) => `<button class="thumb ${pg === p ? 'current' : ''}" data-act="page" data-arg="${pg.id}" aria-pressed="${pg === p}" title="第 ${pg.number} 页 · ${esc(pg.title)}"><span class="frame">${artwork(pg)}</span><span class="ellip">${String(pg.number).padStart(2, '0')}  ${esc(pg.title)}</span></button>`).join('')}${canWrite() ? ico('pageNew', 'add', '添加页面', '', 'new-slide') : ''}</div></div>`;
}
export function editor() {
  const tabs = [
    ['ppt', '方案 PPT', 'ppt'],
    ['form', '参数表', 'form'],
  ];
  for (const diagram of U.s.extension.diagrams)
    if (U.s.pages.some((p) => p.kind === diagram[0])) tabs.push(diagram);
  if (U.s.extension.panel) tabs.push(['extension', U.s.extension.panel, 'fn']);
  if (!tabs.some((t) => t[0] === U.sub)) U.sub = 'ppt';
  return `<div class="editor ${U.fold ? 'folded' : ''}">${chat()}<section class="workpane"><div class="editor-top">
 ${ico('openChat', 'panel', '展开对话', '', 'chat-open')}
 ${tabbar('viewEdit', tabs, U.sub)}
 ${U.s.wikiTrace ? btn('projectProof', U.item ? '查依据' : '依据 · K' + U.s.wikiTrace.version, 'book', 'slim proof-open',
   U.item ? active().id + '/' + U.item : '') : ''}${finalButton(U.s)}
 <div class="actions end no-mobile">${workButton()}${U.s.publication && canWrite() ? btn('dv-open', '交付设置', 'layout', 'slim') : `<span class="autosave">${ic('check', 14)} 已保存</span>`}${generationButton()}</div></div>
 ${U.sub === 'form' ? formEditor() : U.sub === 'extension' ? extensionPanel() : slides()}</section></div>`;
}

function goPage(id, stay = false, item = '') {
  const p = byId(id);
  if (!p) return;
  U.page = id;
  U.item = item;
  U.connect = null;
  U.sub = stay && U.s.extension.diagrams.some(([key]) => key === p.kind) ? p.kind : 'ppt';
  U.mobileChat = false;
  if (U.view !== 'work') navigate('work');
  else {
    close();
    U.render();
  }
}
export function afterEditor() {
  const film = $('.filmstrip'),
    activeThumb = $('.thumb.current');
  if (film && activeThumb) {
    const r = film.getBoundingClientRect(),
      cur = activeThumb.getBoundingClientRect();
    if (cur.left < r.left || cur.right > r.right)
      film.scrollLeft += cur.left + cur.width / 2 - r.left - r.width / 2;
  }
  const msg = $('.chat-stream');
  if (msg && (U.sent || U.chatLen !== U.s.messages.length)) {
    msg.scrollTop = msg.scrollHeight;
    U.sent = false;
  }
  U.chatLen = U.s.messages.length;
  const d = $('#drawing');
  if (d) {
    d.addEventListener('pointerdown', begin);
  }
  const f = $('.field-form');
  if (f)
    f.addEventListener('input', (e) => {
      const k = e.target.dataset.field;
      if (!k) return;
      const changed = String(U.s.fields[k].value ?? '') !== e.target.value;
      if (changed) U.fieldDraft[k] = e.target.value;
      else delete U.fieldDraft[k];
      e.target.closest('.field-cell').classList.toggle('changed', changed);
    });
}
function repaint(page = active()) {
  const d = $('#drawing');
  if (d) d.innerHTML = artwork(page, U.item, true);
}
let lastTap = null;
function begin(e) {
  if (e.button !== 0 || U.busy) return;
  const target = e.target.closest('.element'),
    id = target?.dataset.id;
  const p = active(),
    i = p.items.find((x) => x.id === id);
  if (U.connect) {
    if (!i || i.kind === 'line') {
      toast('请选择文本、设备或圆形');
      return;
    }
    const start = U.connect.start;
    if (!start) {
      U.connect.start = id;
      U.item = id;
      U.render();
      return;
    }
    if (start === id) {
      toast('请选另一个节点');
      return;
    }
    let name = p.items.find((v) => v.id === start).label + ' → ' + i.label;
    U.connect = null;
    run(() =>
      deck({ op: 'connect', start, end: id, label: cut(name, 115) }, '已连接两个节点', () => {
        U.item = active().items.at(-1).id;
      })
    );
    return;
  }
  if (!i) {
    if (U.item) {
      U.item = '';
      U.render();
    }
    return;
  }
  const selected = U.item === id;
  const resizing = e.target.classList.contains('resize') && selected;
  const canvas = e.currentTarget;
  const ratio = 1280 / canvas.getBoundingClientRect().width;
  const ox = e.clientX,
    oy = e.clientY;
  const page = structuredClone(p),
    moved = page.items.find((x) => x.id === id);
  let pending = null;
  U.item = id;
  canvas.setPointerCapture(e.pointerId);
  const move = (evt) => {
    if (!canWrite() || i.kind === 'line') return;
    const dx = Math.round((evt.clientX - ox) * ratio),
      dy = Math.round((evt.clientY - oy) * ratio);
    if (!pending && Math.abs(dx) + Math.abs(dy) < 4) return;
    if (resizing)
      pending = {
        w: Math.min(1280 - i.x, Math.max(22, i.w + dx)),
        h: Math.min(720 - i.y, Math.max(15, i.h + dy)),
      };
    else
      pending = {
        x: Math.max(0, Math.min(1280 - i.w, i.x + dx)),
        y: Math.max(0, Math.min(720 - i.h, i.y + dy)),
      };
    Object.assign(moved, pending);
    repaint(page);
  };
  const up = (evt) => {
    canvas.removeEventListener('pointermove', move);
    canvas.removeEventListener('pointerup', up);
    canvas.removeEventListener('pointercancel', up);
    if (evt.type === 'pointercancel') {
      lastTap = null;
      repaint();
      return;
    }
    if (pending) {
      lastTap = null;
      run(async () => {
        try {
          await deck({ op: 'edit', item: id, props: pending });
        } finally {
          if ($('#drawing')) repaint();
        }
      });
      return;
    }
    const second =
      selected &&
      lastTap?.element === i.token &&
      evt.timeStamp - lastTap.time < 420 &&
      Math.hypot(evt.clientX - lastTap.x, evt.clientY - lastTap.y) < 9;
    lastTap = second ? null : { element: i.token, time: evt.timeStamp, x: evt.clientX, y: evt.clientY };
    if (second && canWrite()) editItem();
    else if (!selected) U.render();
  };
  canvas.addEventListener('pointermove', move);
  canvas.addEventListener('pointerup', up);
  canvas.addEventListener('pointercancel', up);
}
const deck = (data, msg, after) => op({ kind: 'deck', page: active().id, ...data }, msg, after);
function editItem(kind) {
  let v = kind
    ? {
        label: kind === 'text' ? '补充说明' : kind === 'box' ? '设备' : '端点',
        kind,
        x: 500,
        y: 300,
        w: 245,
        h: 76,
        text: '',
        size: 24,
        fill: kind === 'text' ? '' : '#EAF1FC',
        color: '#142E4C',
        stroke: '',
        bold: false,
        align: 'center',
        deps: [],
      }
    : active().items.find((x) => x.id === U.item);
  if (!v || !canWrite()) return;
  const isLine = v.kind === 'line';
  const facts = Object.entries(U.s.facts),
    available = facts.map(([k, o]) => [k, o.label + ' · ' + cut(display(o.value), 25) + (o.unit || '')]);
  const color = (k, n) =>
    label(
      n,
      `<div class="minirow"><input type="color" name="${k}" value="${v[k] || '#FFFFFF'}">${k !== 'color' && !(isLine && k === 'stroke') ? `<label class="check"><input type="checkbox" name="${k}-none" ${v[k] ? '' : 'checked'}>无</label>` : ''}</div>`
    );
  modal(
    kind ? '添加要素' : '编辑要素',
    `<form class="vform" data-form="editShape"><input type="hidden" name="shape" value="${esc(kind || '')}">
 ${label('要素名称', `<input name="label" value="${esc(v.label)}" required maxlength="160">`)}
 ${
   isLine
     ? color('stroke', '连线颜色')
     : `<div class="control"><div class="pushrow"><span class="flabel">内容</span><div class="minirow">${available.length ? `<select id="insert-key" aria-label="选择绑定字段">${opts(available)}</select>${btn('insertField', '插入字段', 'link', 'slim')}` : ''}</div></div>
 <textarea name="text" id="element-text" rows="3" maxlength="3200" placeholder="输入内容，或插入与表单联动的字段">${esc(v.text)}</textarea>
 <small>双大括号中的字段会随业务输入更新。直接填写文字会保留人工修改记录。</small></div>
 <div class="grid3">${label('字号', `<input name="size" type="number" min="10" max="90" value="${v.size}" required>`)}
 ${label(
   '对齐',
   `<select name="align">${opts(
     [
       ['left', '左对齐'],
       ['center', '居中'],
       ['right', '右对齐'],
     ],
     v.align
   )}</select>`
 )}
 ${label(
   '字重',
   `<select name="bold">${opts(
     [
       ['false', '常规'],
       ['true', '加粗'],
     ],
     v.bold
   )}</select>`
 )}</div>
 <div class="grid3">${color('color', '文字颜色')}${color('fill', '填充')}${color('stroke', '边框')}</div>
 <details><summary>位置与尺寸</summary><div class="grid4">${['x', 'y', 'w', 'h'].map((k, i) => label(['左', '上', '宽', '高'][i], `<input name="${k}" type="number" step="any" min="${i < 2 ? 0 : 1}" value="${v[k]}" required>`)).join('')}</div></details>`
 }
 ${facts.length ? `<details><summary>关联其他依据 · 已选 ${v.deps.length} 项</summary><div class="grid2">${available.map(([k, t]) => `<label class="check"><input type="checkbox" name="deps" value="${esc(k)}" ${v.deps.includes(k) ? 'checked' : ''}>${esc(t)}</label>`).join('')}</div></details>` : ''}
 ${label('修订说明', '<input name="reason" maxlength="500" placeholder="补充这次更改的依据">')}
 <div class="actions end">${btn('close', '取消')}${submit(kind ? '放入画布' : '保存修改')}</div></form>`
  );
  const form = $('form', $('#modal'));
  form.addEventListener('input', (e) => {
    if (['fill', 'stroke'].includes(e.target.name)) {
      const f = form.elements[e.target.name + '-none'];
      if (f) f.checked = false;
    }
  });
  if (kind) $('#element-text')?.focus();
}
function pageOps() {
  const p = active();
  modal(
    '页面管理',
    `<div class="actions">${canWrite() ? btn('pageNew', '空白页', 'add', 'primary') + btn('pageCopy', '复制当前页', 'copy') + btn('pageTrash', '删除当前页', 'trash', 'danger') : ''}</div>
 <div class="history-list">${U.s.pages
   .map(
     (
       pg,
       i
     ) => `<div class="history-row"><small>${i + 1}</small><div><button class="btn ${pg === p ? 'active' : 'plain'}" data-act="page" data-arg="${pg.id}">${esc(cut(pg.title, 20))}</button></div>
 ${canWrite() ? ico('pageMove', 'up', '上移', pg.id, '', i === 0 ? 'disabled' : '') + ico('pageDown', 'down', '下移', pg.id, '', i === U.s.pages.length - 1 ? 'disabled' : '') : ''}</div>`
   )
   .join('')}</div>`
  );
}
const movePage = async (id, d) => {
  await deck({ op: 'movePage', page: id, index: byId(id).number - 1 + d }, '顺序已更新');
  pageOps();
};
async function chatSend(text) {
  if (!canWrite() || !text.trim()) return;
  U.sent = true;
  const pending = op({ kind: 'chat', text, page: active().id, model: !!U.s.agentRun || U.mode === 'model' }, '', () => {
    U.chatDraft = '';
  });
  await (U.s.agentRun ? withChatWait(pending) : pending);
}
function showFull() {
  const p = active();
  modal(
    '预览 · ' + p.title,
    `<div class="present">${artwork(p)}</div><div class="actions end">${btn('prevFull', '上一页', 'left', '', '', p.number === 1 ? 'disabled' : '')}${pill(p.number + ' / ' + U.s.pages.length)}${btn('nextFull', '下一页', 'right', '', '', p.number === U.s.pages.length ? 'disabled' : '')}</div>`,
    'huge'
  );
}
function step(n, full = false) {
  const page = U.s.pages[active().number - 1 + n];
  if (!page) return;
  if (full) {
    U.item = '';
    U.page = page.id;
    U.sub = 'ppt';
    U.render();
    showFull();
  } else goPage(page.id);
}
function generate() {
  if (U.s.deliveryPlan) return replaceInputs();
  modal(
    '生成方案',
    `<p>将根据当前输入和项目采用的规则说明生成 ${U.s.pages.length} 页工作稿。已绑定要素会自动同步数值。</p><div class="action-list">
 <button data-act="updateDeck">${ic('refresh', 22)}<div><b>更新工作稿</b><small>保留手工编排，补入适用的新字段或已采用的规则说明。</small></div>${ic('right')}</button>
 <button data-act="resetDeck">${ic('layout', 22)}<div><b>从模板重建</b><small>替换当前页面，旧稿保留在修订历史。</small></div>${ic('right')}</button></div>`,
    'small'
  );
}
act({
  viewEdit: (target) => {
    U.item = '';
    U.connect = null;
    U.sub = target;
    if (U.s.extension.diagrams.some(([key]) => key === target))
      U.page = U.s.pages.find((p) => p.kind === target).id;
    U.render();
  },
  page: (id) => goPage(id),
  openSlide: (token) => goPage(token.split('/')[0], false, token.split('/')[1]),
  slideStep: (n) => step(+n),
  pageOps,
  full: showFull,
  nextFull: () => step(1, true),
  prevFull: () => step(-1, true),
  pageMove: (id) => movePage(id, -1),
  pageDown: (id) => movePage(id, 1),
  generate,
  replaceInputs,
  pageNew: () =>
    modal(
      '添加空白页',
      `<form data-form="pageNew" class="vform">${label('页面标题', '<input name="title" required maxlength="100">')}${label(
        '页面类型',
        `<select name="pageType">${opts([['slide', 'PPT 页面'], ...U.s.extension.diagrams])}</select>`
      )}${submit('添加')}</form>`,
      'small'
    ),
  pageCopy: () =>
    deck({ op: 'copyPage' }, '副本已创建', (s) => {
      U.item = '';
      U.page = s.pages[active().number].id;
    }),
  pageTrash: () =>
    confirmDo(
      '删除当前页',
      '将移除本页全部要素及连接线。已保存的修订仍可恢复。',
      () =>
        deck({ op: 'removePage' }, '已删除页面', (s) => {
          U.item = '';
          U.page = s.pages[0].id;
          U.sub = 'ppt';
        }),
      '删除'
    ),
  editItem: () => editItem(),
  addElement: (k) => editItem(k),
  connect: () => {
    U.item = '';
    U.connect = U.connect ? null : {};
    U.render();
  },
  removeItem: () =>
    confirmDo(
      '移除要素',
      '相连的连接线也会一起移除。',
      () => deck({ op: 'remove', item: U.item }, '已移除', () => (U.item = '')),
      '移除'
    ),
  insertField: () => {
    const ta = $('#element-text');
    ta.setRangeText('{{' + $('#insert-key').value + '}}', ta.selectionStart, ta.selectionEnd, 'end');
    ta.focus();
  },
  locateItem: () => {
    const p = active();
    U.handlers.openTrace(
      p.id + '/' + (U.item || p.items.find((x) => x.status !== 'template')?.id || p.items[0]?.id || '')
    );
  },
  updateDeck: () => op({ kind: 'generate' }, '已按当前输入更新工作稿'),
  resetDeck: () =>
    confirmDo(
      '重建当前工作稿',
      '所有页面将按当前模板重新生成，手工编辑内容仅在旧修订中保留。',
      () =>
        op({ kind: 'generate', reset: true }, '已重新生成工作稿', (s) => {
          U.item = '';
          U.page = s.pages[0].id;
          U.sub = 'ppt';
        }),
      '重建工作稿'
    ),
  suggestChat: chatSend,
  accept: (turn) => {
    const m = U.s.messages.find((x) => x.id === turn);
    return op({ kind: 'accept', turn }, '已应用，修改记录进入修订历史', (s) => {
      U.sent = true;
      U.mobileChat = false;
      U.fieldDraft = {};
      if (m.proposal.kind === 'slides') {
        U.sub = 'ppt';
        U.page = s.pages[s.pages.length - m.proposal.pages.length].id;
      }
    });
  },
  mode: () =>
    modal(
      '对话方式',
      `<div class="action-list"><button data-act="chatMode" data-arg="local">${ic('bolt', 20)}<div><b>本地推演</b><small>离线查看依据、修改参数、按模板出稿。支持有限的问法。</small></div>${U.mode === 'local' ? ic('check') : ''}</button>
 <button data-act="chatMode" data-arg="model" ${U.s.model ? '' : 'disabled'}>${ic('spark', 20)}<div><b>${U.s.modelName === 'deepseek-flash' ? 'dsh · Flash' : '模型对话'}</b><small>${U.s.model ? (U.s.modelName === 'deepseek-flash' ? '由本机 dsh 调用 DeepSeek Flash。将当前事实、页面、已选知识与近期对话发送到模型服务。提案需手工确认。' : '将当前事实、页面、已选知识与近期对话发往配置的模型服务。提案需要手工确认。') : '此项目未开启模型，当前可使用本地推演。'}</small></div>${U.mode === 'model' ? ic('check') : ''}</button></div>`,
      'small'
    ),
  chatMode: (mode) => {
    if (mode === 'model' && !U.s.model) return;
    if (U.s.preferDshChat) {
      if (mode === 'local') sessionStorage.setItem(localChoice(U.s), '1');
      else sessionStorage.removeItem(localChoice(U.s));
    }
    U.mode = mode;
    close();
    U.render();
  },
  openChat: () => {
    U.mobileChat = true;
    U.fold = false;
    U.render();
  },
  togglePanel: () => {
    if (matchMedia('(max-width: 900px)').matches) U.mobileChat = false;
    else U.fold = !U.fold;
    U.render();
  },
});
form({
  speak: (f) => chatSend(f.text),
  fields: (f) => {
    if (!Object.keys(U.fieldDraft).length) {
      toast('没有需要保存的改动');
      return;
    }
    return op(
      { kind: 'fields', values: U.fieldDraft, reason: f._reason },
      '参数已更新，关联页面已同步',
      () => {
        U.fieldDraft = {};
        U.fieldReason = '';
      }
    );
  },
  pageNew: (f) =>
    deck({ op: 'page', title: f.title, pageType: f.pageType }, '已添加页面', (s) => {
      U.page = s.pages.at(-1).id;
      U.item = '';
      U.sub = 'ppt';
    }),
  editShape: (f, el) => {
    const props = {
      label: f.label,
      stroke: f['stroke-none'] ? '' : f.stroke,
      deps: new FormData(el).getAll('deps'),
    };
    if (f.size)
      Object.assign(props, {
        x: +f.x,
        y: +f.y,
        w: +f.w,
        h: +f.h,
        align: f.align,
        size: +f.size,
        color: f.color,
        fill: f['fill-none'] ? '' : f.fill,
        text: f.text,
        bold: f.bold === 'true',
      });
    return deck(
      { op: f.shape ? 'add' : 'edit', shape: f.shape, item: U.item, reason: f.reason, props },
      '要素已保存',
      () => {
        if (f.shape) U.item = active().items.at(-1).id;
      }
    );
  },
});
U.inputs['draft-msg'] = (v) => {
  U.chatDraft = v;
};
U.inputs['field-reason'] = (v) => {
  U.fieldReason = v;
};
export function editorKey(e) {
  if (e.isComposing) return;
  if (e.target.id === 'draft-msg' && e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    e.target.form.requestSubmit();
    return;
  }
  if (e.target.matches('input,textarea,select,[contenteditable]') || e.metaKey || e.ctrlKey) return;
  if (e.key === 'Escape') {
    U.connect = null;
    U.item = '';
    U.render();
    return;
  }
  if (U.sub === 'form') return;
  if (!U.item) {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      step(e.key === 'ArrowLeft' ? -1 : 1);
    }
    return;
  }
  if (!canWrite()) return;
  if (e.target.closest('button,a')) return;
  if (['Delete', 'Backspace'].includes(e.key)) {
    e.preventDefault();
    U.handlers.removeItem();
  }
  if (e.key === 'Enter') editItem();
}
