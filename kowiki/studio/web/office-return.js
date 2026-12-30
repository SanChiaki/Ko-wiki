// Show the listing the service computed for a returned PPT. Matching, figures and approval stay on the server.
import { U, act, btn, call, date, download, esc as e, form, label, modal, op, pill, submit, tip } from './ui.js';
import { scopePanel, scopeAnswers } from './wiki-scope.js';
import { inputData } from './input-upload.js';

const names = {
  text:'改字', added:'新增', removed:'删除', copied:'复制', rows:'表格行', columns:'表格列', chart:'图表', picture:'图片',
  unknown:'无法读取', connector:'连线', pageAdded:'新增页', pageRemoved:'删除页', pageCopied:'复制页', pageHidden:'隐藏页',
  notes:'备注', comments:'批注', backdrop:'母版', move:'位置', moved:'移页', style:'格式', spacing:'空格换行',
  pageMoved:'页序', pageMatched:'页面', rowOrder:'行序', columnOrder:'列序', size:'尺寸',
};

// Mark only the part between the shared beginning and ending.
function pair(before, after) {
  let a = 0, b = 0;
  const most = Math.min(before.length, after.length);
  while (a < most && before[a] === after[a]) a++;
  while (b < most - a && before[before.length - 1 - b] === after[after.length - 1 - b]) b++;
  const show = (text, tag) => {
    const middle = text.slice(a, text.length - b);
    return e(text.slice(0, a)) + (middle ? `<${tag}>${e(middle)}</${tag}>` : '') + e(text.slice(text.length - b));
  };
  return [show(before, 'del'), show(after, 'ins')];
}

function change(c) {
  const [before, after] = c.before && c.after ? pair(c.before, c.after) : [e(c.before), e(c.after)];
  const lost = ['added', 'removed', 'unknown', 'pageAdded', 'pageRemoved'].includes(c.kind);
  return `<li class="office-change" data-kind="${e(c.kind)}">
    <div>${pill(c.figures ? '改数字' : names[c.kind] || c.kind, c.figures || lost ? 'amber' : c.content ? 'blue' : '')}
      <b>${e(c.label)}</b>${c.how === 'content' ? ' <small>名称丢失，按内容和位置对上</small>' : ''}</div>
    ${c.before ? `<p class="office-before">${before}</p>` : ''}${c.after ? `<p class="office-after">${after}</p>` : ''}
    ${c.detail ? `<small>${e(c.detail)}</small>` : ''}
    ${c.newNumbers?.length ? `<small>新写的数字 ${e(c.newNumbers.join('、'))}，系统里没有对应依据</small>` : ''}</li>`;
}

function pages(changes) {
  const groups = new Map();
  for (const c of changes) {
    const title = c.page ? '第 ' + c.page + ' 页' : c.basePage ? '原第 ' + c.basePage + ' 页' : '整份文件';
    if (!groups.has(title)) groups.set(title, []);
    groups.get(title).push(c);
  }
  return Array.from(groups, ([title, rows]) => `<h4>${e(title)}</h4><ul class="office-changes">${rows.map(change).join('')}</ul>`).join('');
}

export function conflictPanel(conflicts, where) {
  if (!conflicts?.length) return '';
  return `<section class="office-conflicts"><h3>对不上的数字 · ${conflicts.length} 处</h3>
    <p>${e(where)}，或逐项写明理由。理由随定稿保存。</p>
    ${conflicts.map((c, i) => `<article class="proof-query"><h4>${e(c.text)}</h4>
      <p>${c.places.map(p => `第 ${e(p.place.page)} 页 ${e(p.place.label)}${p.value ? '：' + e(p.value) : ''}`).join('　')}</p>
      <input type="hidden" name="conflict${i}" value="${e(c.id)}">
      ${label('理由', `<textarea name="reason${i}" rows="2" maxlength="600" required placeholder="说明为什么以稿件上的数字为准">${e(c.previous)}</textarea>`)}
    </article>`).join('')}</section>`;
}

export function conflictAnswers(data) {
  return Object.keys(data).filter(k => /^conflict[0-9]+$/.test(k)).map(k =>
    ({id:data[k], why:data['reason' + k.slice('conflict'.length)]}));
}

export function returnScope(s) {
  const r = s.projectDelivery?.returned;
  if (!r?.waiting) return '';
  return `<p class="alert">已传回 ${e(r.name)}，${r.counts.content + r.counts.layout} 处改动待核对。</p>`;
}

export function returnButtons(s) {
  const d = s.projectDelivery;
  if (!d) return '';
  return (d.returned && !d.returned.done ? btn('officeReview', '核对改稿', 'check', 'slim') : '')
    + btn('officeReturn', '传回改稿', 'upload', 'slim');
}

function officeReturn() {
  const s = U.s;
  modal('传回 Office 改稿 · ' + s.name, `<form class="vform" data-form="officeReturn">
    <p>先下载本稿，在 PowerPoint 里修改并保存，再选择改好的文件。系统逐处列出改动，核对后才能定稿。</p>
    <div class="actions">${btn('officeSource', '下载本稿 PPT', 'download')}</div>
    ${label('改好的 PPT', '<input type="file" name="file" accept=".pptx" required>')}
    <small>工作稿和 Agent 都不会改动。</small>
    <div class="actions end">${btn('close', '取消')}${submit('传回并列出改动')}</div></form>`, 'small');
}

async function officeReview() {
  // Evidence quotes and the listing are read again under the viewer's current grants.
  const s = await call('state');
  if (s.rev !== U.s.rev || s.id !== U.s.id) throw Error('修订已变化，请刷新后核对本稿。');
  const r = s.projectDelivery.returned;
  if (!r) return officeReturn();
  const content = r.changes.filter(c => c.content), layout = r.changes.filter(c => !c.content);
  const listing = `${content.length ? `<h3>内容改动 · ${content.length} 处</h3>${pages(content)}` : '<p>没有改动文字、数字或图表。</p>'}
    ${layout.length ? `<details class="office-layout"><summary>只涉及版式的改动 · ${layout.length} 处</summary>${pages(layout)}</details>` : ''}
    <small>${e(r.scope)}</small>`;
  const tools = btn('officeFile', '下载这份文件', 'download') + btn('officeDrop', '撤下这份文件', 'trash', '', r.id) + btn('officeReturn', '重新传回', 'upload');
  modal('核对传回的改稿', `<section class="project-proof office-review">
    <div class="proof-header">${e(r.name)} · ${e(r.actor)} 于 ${e(date(r.time))} 传回 · 与 r${r.from} 对比</div>
    ${r.stamped ? '' : tip('文件里没有版本标记，已按当前工作稿对比。请确认它确实由本稿修改而来。', 'warn')}
    ${r.done ? `<div class="proof-receipt">这份文件已定稿。<div class="actions">${btn('finalDownload', '下载定稿 PPT', 'download', 'primary')}</div></div>${listing}`
      : r.disabled ? tip(r.disabled, 'warn') + listing + `<div class="actions end">${tools}</div>`
        : `<form class="vform" data-form="officeFinal"><input type="hidden" name="returned" value="${e(r.id)}">
        ${conflictPanel(r.conflicts, '请在 PowerPoint 里改正后重新传回')}${listing}${scopePanel(s.wikiTrace, true)}
        <label class="proof-consent"><input type="checkbox" name="checked" required> 我已核对内容改动 ${content.length} 处、版式改动 ${layout.length} 处，同意以这份文件定稿。</label>
        <div class="actions end">${tools}${submit('确认定稿')}</div></form>`}
  </section>`, 'project-proof-dialog');
}

act({
  officeReturn, officeReview,
  officeSource: () => download('pptx'),
  officeFile: () => download('officeReturn'),
  officeDrop: key => op({kind:'officeReturn', drop:key}, '已撤下传回的文件'),
});
form({
  officeReturn: async (_, f) => {
    const file = f.elements.file.files[0];
    if (!file) throw Error('请选择改好的 PPT');
    await op({kind:'officeReturn', name:file.name, base64:await inputData(file)});
    await officeReview();
  },
  officeFinal: async data => {
    await op({kind:'finalize', checked:!!data.checked, returned:data.returned,
      figures:conflictAnswers(data), wikiDecisions:scopeAnswers(data)}, '已保存定稿');
    await officeReview();
  },
});
