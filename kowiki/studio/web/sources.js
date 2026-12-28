import { inputData, inputName, selectedFiles } from './input-upload.js';
import {
  U,
  $,
  $$,
  btn,
  ico,
  ic,
  pill,
  sourceBadge,
  inputTag,
  badge,
  empty,
  display,
  esc,
  cut,
  opts,
  canWrite,
  words,
  label,
  submit,
  act,
  form,
  call,
  query,
  download,
  op,
  close,
  modal,
  toast,
  tip,
} from './ui.js';
const sizes = (n) =>
  n > 1024 * 1024 ? (n / (1024 * 1024)).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';
const roles = () =>
  U.s.role === 'developer'
    ? ['input', 'reference', 'history', 'rubric', 'probes', 'gold', 'submission']
    : canWrite()
      ? ['input', 'reference']
      : [];
const spec = {
  input: ['', '业务输入可绑定字段。导入后，打开原文选择单元格、文稿页或文本行。'],
  reference: ['', '可作为项目参考依据，需明确指定引用位置。'],
  history: ['', '用于知识梳理和访谈，工作稿与出稿模型不能直接使用历史答案。'],
  gold: ['.pptx', '按页对比的参考原稿。文件只进入评测区。'],
  submission: ['.pptx', '外部交付件。可按页比对并按可解析的锚点评分，不推断外部文件的原始证据。'],
  probes: ['.json,.xlsx', '独立于本体定义的能力用例，支持存在性、关系、边界和行为检查。'],
  rubric: ['.xlsx,.csv', '上传符合导入模板的专家要素表，按列名读取权重、目标、期望和判定方式。'],
};
export const sourceName = (r) => U.s.docs[r]?.name || r;
export const addrArg = (r, l) => JSON.stringify([r, l]);
// Show the authorized cells that established this match. Never guess a model from the project name.
export function catalogIdentity(receipt) {
  const match = receipt.action === 'match' ? receipt : U.s.facts[receipt.parents[0]]?.catalog;
  if (match?.action !== 'match' || match.subject !== receipt.subject) return receipt.subject;
  const cells = match.parents.map(key=>U.s.facts[key]?.evidence?.[0]);
  return cells.length && cells.every(c=>c && c.value != null && c.header)
    ? cells.map(c=>c.header + ' ' + display(c.value)).join(' · ') : receipt.subject;
}

export function factLabel(fact) {
  const receipt = fact.catalog;
  if (!receipt) return fact.label;
  if (receipt.action === 'match') return '匹配共享实例';
  const path = receipt.field, at = path.lastIndexOf('.');
  return U.s.graph.objects[path.slice(0,at)]?.properties?.[path.slice(at+1)]?.label || path;
}

export function catalogEvidence(receipt, grouped = false) {
  if (!receipt) return '';
  const {lock, input, subject, action, basis, edition, location, assertion} = receipt;
  const identity = catalogIdentity(receipt);
  const source = action === 'read' ? '<p>' + esc(basis) + ' · 来源 ' + esc(edition) +
    ' · ' + esc(location) + (receipt.rawUnit ? ' · 原值 ' + esc(receipt.rawValue) + ' ' + esc(receipt.rawUnit) : '') + '</p>' : '';
  const title = grouped ? '' : '<b>' + esc(identity) + '</b><p>' + esc(lock.id) + ' v' + esc(lock.version) +
    ' · ' + esc(sourceName(input.ref)) + ' / ' + esc(input.sheet) + ' 第 ' + esc(input.row) + ' 行</p>';
  const ids = (grouped ? '' : '共享实例 · ' + esc(subject)) +
    (assertion ? (grouped ? '' : '　') + '事实 ' + esc(assertion.slice(0,16)) : '') +
    (receipt.variant ? '　配置 ' + esc(receipt.variant.slice(0,12)) : '');
  return '<section class="prose catalog-evidence">' + title + source +
    (receipt.checks?.length ? '<p class="catalog-checks">' +
      (receipt.variant ? '<b>按本行自动匹配</b>　' : '') + '已核对 ' + receipt.checks.map(r =>
      esc(r.address) + ' ' + esc(r.header) + '=' + esc(r.value) +
      (r.minimum ? '<br>同系列版本下限　' + esc(r.minimum) + '（含）' : '')).join('，') + '</p>' : '') +
    '<small>' + ids + '</small></section>';
}
export function evidenceLink(e) {
  const value = e.value ?? e.quote;
  const has = e.ref && Object.hasOwn(U.s.docs, e.ref);
  const location = e.location || e.loc;
  const rowSet = has && e.rows?.length > 0 && e.query?.op !== 'single';
  const traceIndex = rowSet
    ? Object.values(U.s.facts)
        .flatMap((f) => f.evidence || [])
        .indexOf(e)
    : -1;
  const content = `<span class="doc-icon ${has ? esc(U.s.docs[e.ref].ext.slice(1)) : ''}">${ic(e.type === 'manual' ? 'edit' : e.type === 'method' ? 'book' : 'file', 17)}</span>
 <div>${sourceBadge(inputTag(e.ref))}<b>${esc(e.name || sourceName(e.ref) || e.by || '人工输入')}</b>
 <small>${esc([location, e.header, e.reason].filter(Boolean).join(' · '))}</small>
 ${value != null ? `<span class="ev-value">${esc(cut(display(value), 320))}</span>` : ''}
 ${e.rows ? `<span class="ev-value">选中 ${e.rows.length} 行${e.column ? ' · 列 ' + esc(e.column) : ''} · 缺失 ${e.missing?.length || 0}${traceIndex >= 0 ? ' · 查看命中行' : ''}</span>` : ''}</div>${has ? ic('next', 15) : ''}`;
  return has
    ? `<button class="ev-link" data-act="${traceIndex >= 0 ? 'showRows' : 'locate'}" data-arg="${traceIndex >= 0 ? traceIndex : esc(addrArg(e.ref, location))}">${content}</button>`
    : `<div class="ev-link">${content}</div>`;
}
function docs() {
  const fields = Object.values(U.s.fields);
  const groups = Object.values(U.s.docs);
  modal(
    '项目资料',
    `<div class="vstack">${U.s.demo ? tip('合成示例可在本机切换身份查看。请勿在演示空间导入内部资料。', 'warn') : ''}
 ${U.s.deliveryPlan ? tip('新增资料可供手工核对和字段绑定，不会替换生成时的输入。更换输入后重新出稿，请另建工作稿。') : ''}
 <div class="actions">${roles().length ? btn('upload', '导入文件', 'upload', 'primary', roles()[0]) : ''}${U.s.extension.exports
   .filter((x) => x.area === 'inputs')
   .map((x) => btn('file', x.label, 'download', '', x.key))
   .join('')}
 ${canWrite() ? btn('mapping', '跨表取数', 'link') : ''}
 ${U.s.deliveryPlan ? btn('replaceInputs', U.s.canRepeatRelease ? '同版另建工作稿' : '更换输入说明', U.s.canRepeatRelease ? 'add' : 'info') : ''}
 ${btn('nav', '知识总览', 'book', '', 'knowledge')}</div>
 ${
   ['input', 'reference', 'history', 'gold', 'rubric', 'probes', 'submission']
     .map((role) => {
       let group = groups.filter((d) => d.role === role);
       if (!group.length) return '';
       return `<div><div class="pushrow"><h3>${words[role]}</h3>${pill(group.length + ' 份')}</div>
  ${group
    .map((d) => {
      const count = fields.filter((f) => f.source?.ref === d.ref).length;
      return `<div class="doc-row"><span class="doc-icon ${esc(d.ext.slice(1))}">${ic('file', 20)}</span><div><b>${esc(d.name)}</b><small>${esc(d.ref)}　${sizes(d.size)}　${d.count ? d.count + (d.ext === '.pptx' ? ' 页' : ' 行') : Object.keys(d.sheets).length ? Object.keys(d.sheets).length + ' 张表' : ''} ${count ? '· 已绑 ' + count + ' 项' : ''}${d.unreadable ? ' · 无法读取 · ' + esc(d.unreadable) : ''}</small></div>
   ${['input', 'reference', 'history'].includes(role) ? btn('preview', '查看原文', 'eye', 'slim', d.ref) : ''}
   ${ico('downloadDoc', 'download', '下载此版本', d.ref)}</div>`;
    })
    .join('')}</div>`;
     })
     .join('') || empty('项目还没有原始资料', '选择文件或目录，保留原件和版本。', 'project')
 }
 </div>`
  );
}
function upload(role) {
  let r = roles();
  if (!r.includes(role)) {
    modal(
      '导入权限',
      `<p>此类资料需要对应的操作身份。</p>${U.info.demoUser ? btn('switch', '切换为演示开发者', 'swap', 'primary', 'developer') : ''}`,
      'small'
    );
    return;
  }
  modal(
    '导入资料',
    `<form data-form="upload" class="vform">
 ${label(
   '用途',
   `<select id="upload-role" name="role">${opts(
     r.map((k) => [k, words[k]]),
     role
   )}</select>`
 )}<div id="upload-help">${tip(spec[role][1])}</div>
 ${U.s.deliveryPlan ? tip('这里添加的是补充材料。已生成的结论和原始输入保持不变。') : ''}
 <label id="upload-directory" class="tick" ${spec[role][0] ? 'hidden' : ''}><input id="choose-directory" type="checkbox">选择整个目录，包含子目录</label>
 <label class="upload-zone">${ic('upload', 28)}<b>选择本机资料</b><small id="format">${esc(spec[role][0] || '支持多选，无法解析的文件会单独标明')}</small><input type="file" name="raw" id="upload-raw" accept="${spec[role][0]}" required multiple></label>
 ${U.s.demo ? tip('示例项目允许切换身份，请只使用合成数据。', 'warn') : ''}
 <small>同名文件会保留新版本。已有绑定继续指向旧版本，选择新位置后才会变更。</small>
 <div class="actions end">${btn('close', '取消')}${submit('导入')}</div></form>`,
    'small'
  );
}
U.changes['choose-directory'] = (_, el) => {
  $('#upload-raw').webkitdirectory = el.checked;
  $('#upload-raw').value = '';
};
U.changes['upload-role'] = (r) => {
  $('#upload-help').innerHTML = tip(spec[r][1]);
  $('#format').textContent = spec[r][0] || '支持多选，无法解析的文件会单独标明';
  $('#upload-directory').hidden = !!spec[r][0];
  $('#choose-directory').checked = false;
  $('#upload-raw').webkitdirectory = false;
  $('#upload-raw').accept = spec[r][0];
  $('#upload-raw').value = '';
};
function position(doc, loc) {
  let m = String(loc || '').match(/^(.+)!([A-Z]+)(\d+)$/);
  if (m) {
    let c = 0;
    for (const a of m[2]) c = c * 26 + a.charCodeAt(0) - 64;
    return { sheet: m[1], start: Math.max(1, +m[3] - 3), left: Math.max(1, c - 2) };
  }
  const line = String(loc || '').match(/^(slide|line|paragraph|page):(\d+)(?:\/|$)/);
  return { sheet: Object.hasOwn(doc.sheets, loc) ? loc : '', start: line ? +line[2] : 1, left: 1, ...(line && /^slide:\d+\/(?:shape|table):\d+(?:-\d+)?(?:\/R\d+C\d+)?$/.test(loc) ? {location: loc} : {}) };
}
async function preview(ref, loc = null, extend = {}) {
  const doc = U.s.docs[ref];
  if (!doc) {
    toast('当前身份无此原件的读取权限');
    return;
  }
  const params = (U.previewParams = { ref, ...position(doc, loc), ...extend });
  const data = (U.previewData = await call('preview?' + query(params)));
  params.sheet = data.sheet;
  U.location = loc;
  const canBind = canWrite() && ['input', 'reference'].includes(doc.role);
  const table = data.kind === 'table',
    n = data.rows.at(-1)?.row || data.start;
  const columns = table ? Math.min(12, Math.max(0, data.columns - data.left + 1)) : 1;
  const tables = data.sheets || Object.keys(doc.sheets);
  const sheets = tables.length ? tables : [['','原始文稿'], ...(data.grids || Object.keys(doc.grids || {})).map((key) => [key, '提取表格 · ' + key])];
  const selector = sheets.length > 1 || table ? `<select id="preview-sheet" aria-label="工作表">${opts(sheets, data.sheet)}</select>` : '';
  const sel = table
    ? selector +
      ico('prevCol', 'left', '前一组列', '', '', data.left <= 1 ? 'disabled' : '') +
      pill(data.headings[0] + ' – ' + (data.headings[columns - 1] || '')) +
      ico('nextCol', 'right', '后一组列', '', '', data.left + 11 >= data.columns ? 'disabled' : '')
    : selector;
  modal(
    doc.name,
    `<div class="vstack">
 <div class="pushrow"><div class="inline">${badge(doc.role)}${pill(ref)}<small class="mono" title="SHA-256 ${doc.sha}">${doc.sha.slice(0, 12)}…</small></div>${ico('downloadDoc', 'download', '下载原件', ref)}</div>
 ${data.focused ? `<div class="quote-source"><b>${esc(data.focused.header || '原文位置')}</b> · ${esc(data.focused.location)}<br><button data-act="chooseCell" data-arg="${esc(data.focused.location)}">${esc(data.focused.value) || '空值'}</button></div>` : ''}
 <div class="pushrow source-tools"><div class="inline">${sel}</div><form class="inline" data-form="findSource"><input type="search" name="q" placeholder="搜索原文" value="${esc(params.query)}" aria-label="搜索原文">${submit('搜索', 'slim')}</form></div>
 ${
   data.rows.length
     ? `<div class="data-grid scroll"><table class="source-table ${table ? '' : 'copy-table'}"><thead><tr><th>${table ? '行' : data.kind === 'slide' ? '页码' : '行号'}</th>${(table ? data.headings.slice(0, columns) : ['原文']).map((k, i) => `<th>${esc(k)}${data.headers?.[i] ? `<div title="${esc(data.headers[i])}">${esc(cut(data.headers[i], 32))}</div>` : ''}</th>`).join('')}</tr></thead>
 <tbody>${data.rows.map((r) => `<tr><th>${canBind && table && !doc.grids && r.row > 1 ? `<button data-act="bulk" data-arg="${r.row}" title="匹配整行字段">${r.row} ${ic('link', 13)}</button>` : r.row}</th>${r.cells.map((c) => `<td class="${loc === c.location ? 'found' : ''}"><button data-act="chooseCell" data-arg="${esc(c.location)}" title="${esc(c.location)}">${esc(c.value) || '　'}</button></td>`).join('')}</tr>`).join('')}</tbody></table></div>`
     : empty('未找到符合条件的原文')
 }
 <div class="pushrow source-tools"><small>${data.rows.length ? data.rows[0].row + ' – ' + n : '0'} / ${data.total} ${data.kind === 'slide' ? '页' : '行'}</small>
 <form class="inline" data-form="jumpSource">${ico('prevRow', 'left', '前一组', '', '', data.start === 1 ? 'disabled' : '')}<input type="number" name="target" min="1" max="${data.total}" placeholder="位置" aria-label="行或页" style="width:90px" required>${submit('跳转', 'slim')}${ico('nextRow', 'right', '后一组', '', '', n >= data.total || !data.rows.length ? 'disabled' : '')}</form></div>
 ${tip(canBind ? (table && !doc.grids ? '点单元格绑定单项。点击行号旁的按钮，预览与表头同名的整行字段。' : '点击原文行选取依据并绑定字段。') : '点击内容查看具体位置。历史交付仅供学习与核查。')}
 <div class="actions end">${btn('docs', '全部资料', 'back')}${btn('close', '完成', '', 'primary')}</div></div>`,
    'wide'
  );
  $('.found')?.scrollIntoView({ block: 'nearest', inline: 'center' });
}
const turn = (delta) => preview(U.previewParams.ref, U.location, { ...U.previewParams, location: '', ...delta });
function chooseCell(loc) {
  const ref = U.previewParams.ref,
    d = U.s.docs[ref];
  U.location = loc;
  const v = U.previewData.focused?.location === loc ? U.previewData.focused : U.previewData.rows.flatMap((r) => r.cells).find((v) => v.location === loc);
  const edit = canWrite() && d.role !== 'history',
    developer = U.s.role === 'developer';
  const fields = Object.entries(U.s.fields).map(([k, v]) => [k, v.label + (v.unit ? ' · ' + v.unit : '')]);
  const obj = Object.entries(U.s.graph.objects).map(([k, v]) => [k, v.label || k]);

  modal(
    '原文位置',
    `<div class="vstack"><div><b>${esc(d.name)}</b><p>${esc(loc)} · ${esc(ref)}</p></div>
 <div class="quote-source">${esc(v?.value || '空值')}</div>
 ${
   edit
     ? `<form data-form="bindSource" class="vform">
 ${label('绑定到', `<select name="key" id="binding-key">${opts([['', '新建业务字段'], ...fields])}</select>`)}
 <div id="new-binding" class="vstack"><div class="grid2">${label('字段名称', '<input name="label" maxlength="120" placeholder="默认采用表头">')}${label('单位', '<input name="unit" maxlength="16">')}</div>${label('关联本体对象', `<select name="object">${opts([['', '暂无关联'], ...obj])}</select>`)}</div>
 <div id="binding-old"></div><div class="actions end">${submit('确认绑定')}</div></form>`
     : ''
 }
 <div class="actions">${btn('prevSource', '返回原文', 'back')}${developer ? btn('noteSource', '记录知识', 'book', '', addrArg(ref, loc)) : ''}
 ${developer ? btn('interviewSource', '就此访谈', 'interview', '', addrArg(ref, loc)) : ''}</div></div>`
  );
}
async function bulk(row) {
  const { ref, sheet } = U.previewParams;
  const matches = (U.matches = await call('suggest?' + query({ ref, sheet, row })));
  modal(
    '按表头匹配 · 第 ' + row + ' 行',
    `<form data-form="bulk" class="vform">${tip('仅匹配同名且唯一的表头。请确认对象、范围、单位和版本后勾选。')}
 ${
   matches.length
     ? `<div class="data-grid scroll"><table><thead><tr><th><input type="checkbox" id="match-all" aria-label="全选"></th><th>字段</th><th>当前值</th><th>原文值</th><th>位置</th></tr></thead>
 <tbody>${matches.map((v, i) => `<tr><td><input type="checkbox" aria-label="${esc(v.label)}" name="pairs" value="${i}"></td><td>${esc(v.label)}</td><td>${esc(display(v.old))}</td><td>${esc(display(v.value))}</td><td>${esc(v.location)}</td></tr>`).join('')}</tbody></table></div>`
     : empty('没有自动匹配项', '点击单个单元格仍可手工绑定。')
 }
 <div class="actions end">${btn('prevSource', '返回原文', 'back')}${matches.length ? submit('应用选中项') : ''}</div></form>`
  );
}
act({
  docs,
  upload,
  preview: (r) => preview(r),
  locate: (a) => preview(...JSON.parse(a)),
  downloadDoc: (ref) => download('document', { ref }),
  chooseCell,
  prevSource: () => turn({}),
  nextCol: () => turn({ left: U.previewData.left + 12 }),
  prevCol: () => turn({ left: Math.max(1, U.previewData.left - 12) }),
  nextRow: () => turn({ start: U.previewData.rows.at(-1).row + 1 }),
  prevRow: () => turn({ start: Math.max(1, U.previewData.start - 22) }),
  bulk,
});
U.changes['preview-sheet'] = (sheet) => turn({ sheet, start: 1, left: 1, query: '' });
U.changes['binding-key'] = (v) => {
  $('#new-binding').hidden = !!v;
  $('#binding-old').innerHTML = v
    ? tip('现有值为 ' + display(U.s.fields[v].value) + '。绑定后会同步更新所有关联要素。')
    : '';
};
U.changes['match-all'] = (v, el) => {
  for (const f of $$('input[name="pairs"]')) f.checked = el.checked;
};
form({
  upload: async (f, el) => {
    const files = selectedFiles(el.elements.raw.files);
    if (!files.length) throw Error('请至少选择一份资料');
    if (['rubric', 'probes', 'gold'].includes(f.role) && files.length > 1)
      throw Error('一轮仅支持一份同类验收基准');
    let n = 0;
    try {
      for (const file of files) {
        const data = await inputData(file);
        U.s = await call('op', { rev: U.s.rev, kind: 'upload', name: inputName(file), role: f.role, base64: data });
        n++;
      }
    } catch (e) {
      if (n) {
        close();
        U.render();
        e.message = '已导入 ' + n + ' 份。' + e.message;
      }
      throw e;
    }
    if (f.role === 'submission') U.submission = Object.keys(U.s.docs).at(-1);
    close();
    U.render();
    toast('已保存 ' + n + ' 份资料');
    if (['input', 'reference', 'history'].includes(f.role)) {
      if (n === 1) await preview(Object.keys(U.s.docs).at(-1));
      else docs();
    } else if (U.view === 'report') U.handlers.assessStart();
  },
  findSource: (f) => turn({ query: f.q, start: 1 }),
  jumpSource: (f) => turn({ start: +f.target }),
  bindSource: (f) =>
    op(
      { kind: 'bind', ref: U.previewParams.ref, location: U.location, ...f },
      '字段已绑定，可在参数表和血缘中查看'
    ),
  bulk: (f, el) =>
    op(
      { kind: 'bulk', entries: new FormData(el).getAll('pairs').map((i) => U.matches[+i]) },
      '选中字段已按原文更新'
    ),
});

function showRows(arg) {
  const [idx, start = '0'] = arg.split(':');
  const e = Object.values(U.s.facts).flatMap((f) => f.evidence || [])[+idx],
    size = 60;
  if (!e || !e.query || !e.rows) return;
  const col = e.column || 'A',
    n = +start;
  modal(
    '参与计算的原始行',
    `<div class="vstack">
 <div class="pushrow"><h3>${esc(sourceName(e.ref))}</h3>${pill(e.ref)}</div>
 <p>${esc(e.query.sheet)} · ${esc(e.query.field || '整行')} · ${esc(e.query.op)}</p>
 <div class="actions">${Object.entries(e.query.where || {})
   .map(([x, y]) => pill(x + ' = ' + display(y === '$scope' ? e.scope : y)))
   .join('')}</div>
 ${tip('点击行号查看原文。命中 ' + e.rows.length + ' 行，缺失 ' + (e.missing?.length || 0) + ' 行。缺失单元格用橙色标记。')}
 <div class="actions">${e.rows
   .slice(n, n + size)
   .map((row) =>
     btn(
       'locate',
       col + row,
       '',
       'slim ' + (e.missing?.includes(row) ? 'warn' : ''),
       addrArg(e.ref, e.query.sheet + '!' + col + row)
     )
   )
   .join('')}</div>
 <div class="pushrow">${btn('showRows', '上一组', 'left', 'slim', idx + ':' + (n - size), n === 0 ? 'disabled' : '')}<small>${n + 1} – ${Math.min(n + size, e.rows.length)} / ${e.rows.length}</small>${btn('showRows', '下一组', 'right', 'slim', idx + ':' + (n + size), n + size >= e.rows.length ? 'disabled' : '')}</div></div>`
  );
}
function mapping() {
  modal(
    '按同一范围跨表取数',
    `<form data-form="readProfile" class="vform">
 ${tip('同一项目可从多份表格按主键取数。先导入业务资料，再选择映射方案，确认范围和版本后预览。')}
 <div class="actions">${btn('file', '下载映射方案', 'download', '', 'profile')}</div>
 <label class="upload-zone">${ic('file', 25)}<b>选择映射方案</b><small>JSON · ko-bindings/1</small><input type="file" name="data" accept=".json" required></label>
 <p>映射方案只定义取哪一列和如何汇总。资料版本、命中行和取数逻辑会保存在每项血缘中。</p>
 <div class="actions end">${btn('docs', '返回资料')}${submit('选择范围')}</div></form>`,
    'small'
  );
}
function mapSources() {
  const p = U.mapping,
    docs = Object.values(U.s.docs).filter(
      (d) => ['input', 'reference'].includes(d.role) && Object.keys(d.sheets).length
    );
  if (!docs.length) throw Error('请先导入需要绑定的业务表格。');
  modal(
    '选择输入与范围',
    `<form class="vform" data-form="mapSources">
 ${label('范围标识 · 对应 $scope', `<input required name="scope" maxlength="150" value="${esc(p.scope)}" placeholder="例如批次号或订单号">`)}
 ${Object.entries(p.inputs)
   .map(([alias, ref], i) =>
     label(
       alias,
       `<select name="source-${i}" required>${opts([['', '选择已登记的版本'], ...docs.map((d) => [d.ref, d.name + ' · ' + d.ref])], ref)}</select>`
     )
   )
   .join('')}
 ${tip('将执行 ' + p.rules.length + ' 条规则。列名和单位需要一致。任一规则无法匹配时将整体停止。')}
 <div class="actions end">${btn('mapping', '更换方案')}${submit('预览取数')}</div></form>`
  );
}
act({
  mapping,
  mapSources,
  showRows,
  applyBindings: () =>
    op({ kind: 'profile', profile: U.mapping }, '当前输入和所有引用位置已更新', () => {
      U.mapping = null;
      U.fieldDraft = {};
    }),
});
form({
  readProfile: async (f, el) => {
    const file = el.elements.data.files[0];
    if (file.size > 262144) throw Error('映射方案须小于 256 KB');
    let data;
    try {
      data = JSON.parse(await file.text());
    } catch {
      throw Error('映射方案 JSON 格式错误');
    }
    if (
      data?.format !== 'ko-bindings/1' ||
      !Array.isArray(data.rules) ||
      !data.inputs || typeof data.inputs !== 'object' || Array.isArray(data.inputs)
    )
      throw Error('请选择符合格式的映射方案');
    U.mapping = data;
    mapSources();
  },
  mapSources: async (f) => {
    const p = U.mapping;
    p.scope = f.scope.trim();
    Object.keys(p.inputs).forEach((k, i) => (p.inputs[k] = f['source-' + i]));
    const rows = await call('previewBindings', { rev: U.s.rev, profile: p });
    modal(
      '核对取数预览',
      `<div class="vstack">${tip('范围 ' + p.scope + ' · ' + rows.length + ' 项，' + rows.filter((r) => r.pending).length + ' 项原文为空。应用后将覆盖对应字段。')}
  <div class="data-grid scroll"><table><thead><tr><th>业务字段</th><th>当前值</th><th>取数结果</th><th>来源与处理</th></tr></thead>
  <tbody>${rows.map((r) => `<tr><td>${esc(r.label)}</td><td>${esc(display(r.before))}</td><td>${pill(display(r.after) + ' ' + (r.unit || ''), r.pending ? 'amber' : 'green')}</td><td>${esc(r.source + ' · ' + r.location)}<br><small>${esc(r.reason)}</small></td></tr>`).join('')}</tbody></table></div>
  <div class="actions end">${btn('mapSources', '更换版本')}${btn('applyBindings', '确认应用', 'check', 'primary')}</div></div>`,
      'wide'
    );
  },
});
