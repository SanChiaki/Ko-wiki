import {
  $, B, e, area, btn, check, fetchData, form, forms, handlers, input, line, link,
  modal, notice, opts, pill, select, values
} from './build-base.js';

const sessions = new WeakMap();
const current = () => sessions.get($('#modal .modal-body'));

export function manuals(details, target) {
  const rows = Object.entries(details.manuals || {});
  if (!rows.length) return '';
  return '<h3>PDF 手册候选</h3>' + rows.map(([manualId, doc]) =>
    line('file', doc.name, doc.edition + (doc.count == null ? ' · 已学习' : ' · ' + doc.count + ' 条候选'),
      link('manualStart', '对照原页审核', JSON.stringify({...target,manualId})))).join('');
}

function quotation({quote, targetLine}) {
  const at = targetLine ? quote.lastIndexOf(targetLine) : -1;
  if (at < 0) return e(quote);
  return e(quote.slice(0,at)) + '<mark>' + e(targetLine) + '</mark>' +
    e(quote.slice(at+targetLine.length)) + '<small>高亮为取值行，请对照原页核准列名、单位和配置。</small>';
}

function candidate(row, i, session) {
  const {selected, fields, target} = session;
  const saved = selected.get(row.id);
  const title = Object.entries(row.keys).map(([k,v])=>e(k)+' '+e(v)).join(' · ');
  return '<article class="manual-item" data-candidate="' + i + '">' +
    '<b>' + title + '</b><div class="manual-value"><strong>' + e(row.property) + '　' +
    e(row.value) + ' ' + e(row.unit) + '</strong>' +
    (row.kind === 'visual' ? pill('图像判读 · 需核图','amber') : pill('文字原文')) +
    (row.modelFromContext ? pill('型号取自正文或表题 · 请核实归属','amber') : '') +
    (row.conflict ? pill('同属性多条候选 · 请区分配置','amber') : '') + '</div>' +
    '<blockquote>' + quotation(row) + '</blockquote>' +
    (row.versionIssue ? notice(row.versionIssue,'amber') :
    target.version && !session.report.truncated ? select('property'+i, '对应本体属性', fields, saved?.path ?? row.suggested, '') +
      (row.needsSummary ? notice('原文条件较长，请核实完整引文并在 180 字内说明适用范围。','amber') : '') +
      area('basis'+i, '适用说明 · 同一属性可按配置分别说明，必填设置须一致', saved?.basis ?? (row.needsSummary ? '' : row.basis),
        '对照说明和脚注填写', 2, 'maxlength="180"') +
      area('checks'+i, '项目行核对 · 同属性多配置时必填，每行一个列名=原文值', saved?.checks || '',
        '如 工作模式=Mode A。多配置请使用相同的列名和不同的条件组合。', 2, 'maxlength="2200"') +
      (row.versionOffer ? '<div class="manual-version">' +
        check('later'+i, '允许 ' + row.versionOffer.series + ' 系列内的后续版本', false) +
        '<small>请在上方填入一行「项目列名=' +
        e(row.versionOffer.minimum) + '」。默认精确匹配。勾选前请核实原页及该系列的 R、C 升级顺序。含起始版本，其他列仍须完全一致。</small></div>' : '') +
      '<div class="actions between">' + check('keep'+i,'采纳此条',false) +
      check('required'+i,'出稿必填',false) + '</div>' : '') + '</article>';
}

function updateSelection(session) {
  const {active:i, report, selected} = session;
  if (!session.canReview || i < 0 || report.items[i].versionIssue) return;
  const data = values($('#modal form[data-form=manualExtract]'));
  const id = report.items[i].id;
  selected.set(id, {candidate:id, keep:data['keep'+i], path:data['property'+i],
    basis:data['basis'+i].trim(), required:data['required'+i],
    ...(data['later'+i] ? {allowLater:true} : {}),
    ...(data['checks'+i].trim() ? {checks:data['checks'+i].trim()} : {})});
  const option = $('#manual-jump').selectedOptions[0];
  option.textContent = jumpLabel(session, i);
  countSelection(session);
}

function countSelection({selected, report}) {
  $('#manual-count').textContent = '已选 ' + [...selected.values()].filter(r=>r.keep).length +
    ' / ' + report.items.length + ' 条';
}

function jumpLabel({report, selected}, i) {
  const r = report.items[i];
  return (selected.get(r.id)?.keep ? '✓ ' : '') + (i+1) + ' / ' + report.items.length +
    '　' + Object.values(r.keys).join(' · ') + '　' + (r.conflict ? r.value + ' ' + r.unit + ' · ' : '') +
    r.property + '　· 第 ' + r.page + ' 页';
}

function zoom(event) {
  const host = $('#manual-pdf'), img = host.querySelector('img');
  if (!img) return;
  const x = event.target === img ? event.offsetX / img.clientWidth : 0.5;
  const y = event.target === img ? event.offsetY / img.clientHeight : 0.5;
  const enlarged = host.classList.toggle('zoomed');
  $('#manual-zoom').textContent = enlarged ? '查看整页' : '放大原页';
  host.scrollLeft = img.clientWidth*x - host.clientWidth/2;
  host.scrollTop = img.clientHeight*y - host.clientHeight/2;
}

async function original(session, pageNo) {
  const {report, target, manualId} = session;
  const host = $('#manual-pdf'), button = $('#manual-zoom');
  host.innerHTML = '<p>正在读取原页…</p>';
  host.classList.remove('zoomed');
  button.disabled = true;
  button.textContent = '放大原页';
  try {
    const result = await fetchData('catalogManualPage', {...target, manualId, page:pageNo, manualDigest:report.digest});
    if (current() !== session || Number($('#manual-page').value) !== pageNo) return;
    host.innerHTML = '<img alt="手册第 ' + pageNo + ' 页，点击切换大小" src="' + e(result.image) + '">';
    host.scrollTop = host.scrollLeft = 0;
    host.querySelector('img').onclick = button.onclick = zoom;
    button.disabled = false;
  } catch (err) {
    if (current() === session && Number($('#manual-page').value) === pageNo) host.textContent = err.message;
  }
}

function page(session, pageNo, index) {
  const {report, selected, canReview} = session;
  const i = index ?? report.items.findIndex(r=>r.page === pageNo);
  const row = report.items[i], target = $('#manual-candidates');
  const issues = report.issues.filter(r=>!r.page || r.page===pageNo).map(r=>notice(r.reason,'amber')).join('');
  $('#manual-page').value = pageNo;
  const changed = pageNo !== session.page || !$('#manual-pdf img');
  session.page = pageNo;
  session.active = i;
  target.innerHTML = issues + (row ? candidate(row,i,session) : '<p>本页没有可提取的规格。</p>');
  target.scrollTop = 0;
  if (report.items.length) {
    $('#manual-jump').value = i;
    const next = i < 0 ? report.items.findIndex(r=>r.page > pageNo) : i+1;
    const prev = i >= 0 ? i-1 : (next < 0 ? report.items.length : next)-1;
    for (const [name,n] of [['prev',prev],['next',next]]) {
      const button = $('#manual-'+name);
      button.disabled = !report.items[n];
      button.onclick = () => page(session,report.items[n].page,n);
    }
  }
  if (row && canReview && !row.versionIssue) {
    const saved = selected.get(row.id);
    target.querySelector('[name=keep'+i+']').checked = !!saved?.keep;
    target.querySelector('[name=required'+i+']').checked = !!saved?.required;
    if (row.versionOffer) target.querySelector('[name=later'+i+']').checked = !!saved?.allowLater;
    target.oninput = () => {
      $('#modal [name=authorized]').checked = false;
      updateSelection(session);
    };
    updateSelection(session);
  } else if (canReview) countSelection(session);
  if (changed) return original(session,pageNo);
}

function open(session) {
  const {report, target, manualId, saved} = session;
  const counts = new Map();
  for (const row of report.items) counts.set(row.page, (counts.get(row.page)||0)+1);
  const warnings = new Set(report.issues.map(r=>r.page));
  const pages = Array.from({length:report.pages},(_,i)=>[i+1,'第 '+(i+1)+' 页 · '+(counts.get(i+1)||0)+' 条' +
    (warnings.has(i+1) ? ' · 有提示' : '')]);
  const first = saved?.page || report.items[0]?.page || 1;
  const canReview = Boolean(target.version && report.items.length && !report.truncated);
  session.canReview = canReview;
  const jump = report.items.length ? '<div class="manual-nav">' +
    '<button class="btn slim" type="button" id="manual-prev">上一条</button>' +
    '<select id="manual-jump" aria-label="按标识和属性定位候选"><option disabled value="-1">本页没有候选，选择其他页</option>' +
    opts(report.items.map((r,i)=>[i,jumpLabel(session,i)])) + '</select>' +
    '<button class="btn slim" type="button" id="manual-next">下一条</button></div>' : '';
  const body = '<div class="manual-head"><b>'+e(report.name)+' · '+e(report.edition)+'</b>' +
    '<span>'+report.pages+' 页中有 '+counts.size+' 页包含候选 · 共 '+report.items.length+' 条</span></div>' +
    '<div class="manual-grid"><div><div class="manual-nav"><select id="manual-page" aria-label="查看原页">'+opts(pages,first)+'</select>' +
    '<button class="btn slim" type="button" id="manual-zoom">放大原页</button></div><div id="manual-pdf"></div></div>' +
    '<div>'+jump+'<div id="manual-candidates"></div></div></div>';
  const versions = (B.index.releases || []).filter(r=>r.id===target.id && r.catalogs);
  const action = !target.version && versions.length ? versions.map(r=>
    btn('manualStart','在 v'+r.version+' 审核发布','cube','',JSON.stringify({...target,version:r.version,manualId}))).join('') :
    notice(!target.version ? '草稿只供核对。有可用的 Agent 发布版后，可在共享实例目录审核并授权。' :
      '暂无可发布的完整候选。请先查看原页及缺口。','amber');
  modal(target.version ? '审核共享规格 · v' + target.version : '手册规格候选',
    canReview ? form('manualExtract',body +
      '<div class="catalog-pair">'+input('catalogId','目录标识',saved?.catalogId || '','如 radio-products') +
      input('revision','目录版本',saved?.revision || '','如 1.0.0') + '</div>' +
      check('authorized','已核对所选条目的型号、版次、单位和适用条件，并获准共享。未勾选的条目保留在候选区。'),
      '预览已选规格','<b id="manual-count"></b>') : body+'<div class="actions footer">'+action+'</div>',
    'manual-dialog');
  sessions.set($('#modal .modal-body'),session);
  $('#manual-page').onchange = evt => page(session,Number(evt.target.value));
  if (report.items.length) $('#manual-jump').onchange = evt => {
    const i = Number(evt.target.value);
    return page(session,report.items[i].page,i);
  };
  session.page = null;
  return page(session,Number(first),saved?.active);
}

export function mountManuals(preview, activePreview) {
  handlers({
    manualStart: async arg => {
      const {manualId, ...target} = JSON.parse(arg);
      const report = await fetchData('catalogManual', {...target, manualId});
      report.items.sort((a,b)=>a.page-b.page);
      const fields = [['','请选择本体属性'], ...Object.values(report.fields||{}).map(f=>
        [f.path, f.object+' · '+f.label+(f.unit?' ('+f.unit+')':'')+' · '+f.path])];
      await open({target, manualId, report, fields, selected:new Map(), key:target.id+'|'+target.version});
    },
    manualBack: () => open(activePreview()),
  });
  forms({
    manualExtract: async data => {
      const session = current();
      updateSelection(session);
      const selected = [...session.selected.values()].filter(row=>row.keep).map(({keep,...r})=>r);
      const {manualId, report} = session;
      const missing = report.items.findIndex(r => {
        const item = session.selected.get(r.id);
        return item?.keep && (!item.path || !item.basis);
      });
      if (missing >= 0) {
        const row = report.items[missing];
        const field = !session.selected.get(row.id).path ? 'property' : 'basis';
        page(session,row.page,missing);
        $('#manual-candidates [name='+field+missing+']').focus();
        throw Error('请补全第 '+row.page+' 页所选规格的本体属性和适用条件');
      }
      const saved = {active:session.active, catalogId:data.catalogId, revision:data.revision, page:$('#manual-page').value};
      await preview({...session,saved},{manualId, manualRevision:report.revision, manualDigest:report.digest,
        authorized:data.authorized, mapping:{id:data.catalogId,version:data.revision,selected}});
    },
  });
}
