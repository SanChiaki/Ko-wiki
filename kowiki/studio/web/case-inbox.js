// Cases offered by project owners. Opening a file or declining changes neither the project nor a published version.
import { B, e, btn, small, handlers, forms, canEdit, space, date, update, modal, form, hidden, area, input, notice, progress } from './build-base.js';
import { fileList } from './case-files.js';

function written(w) {
  const o = w.office;
  const parts = [w.studio ? `工作台改过 ${w.studio} 个` : '',
    o?.changed ? `Office 里改过 ${o.changed} 个` : '', o?.added ? `新增 ${o.added} 个` : '', o?.removed ? `删除 ${o.removed} 个` : ''];
  return `Agent 写成，共 ${w.items} 个要素。${parts.filter(Boolean).join('，') || '没有人工改动'}。`;
}

export function caseInbox(s) {
  const rows = s.caseInbox || [];
  if (!rows.length) return '';
  return `<div class="pushrow"><h3>项目案例 · ${rows.length}</h3>
      ${s.status === 'published' ? btn('fork', '创建下一版', 'add') : ''}</div>
    <p>项目人员已同意提供。可先下载核对，再决定是否用于学习。</p>
    ${rows.map(r => `<article class="hr-inbox" data-case="${e(r.id)}">
      <h4>${e(r.project.name)}</h4>
      <small>${e(r.scope)} · 使用 v${e(r.agent.version)}${r.wiki ? ' · 知识 K' + e(r.wiki) : ''} · ${e(r.actor)} 于 ${e(date(r.offered))} 同意</small>
      ${fileList(r, key => small('file', '下载', 'caseFile|' + r.id + '|' + key, 'download'))}
      <p>${e(written(r.written))}和独立写成的成品相比，这类案例只能说明人改了什么，不能证明其余部分正确。</p>
      ${r.final.figures.map(f => `<p>${e(f.text)}<br>项目说明：${e(f.why)}</p>`).join('')}
      ${canEdit() ? `<div class="actions">${s.canAddCase ? small('caseTake', '接收为案例', r.id, 'check') : '<small>学习和访谈完成后可以接收</small>'}
        ${small('caseDecline', '不接收', r.id)}</div>` : ''}</article>`).join('')}`;
}

handlers({
  caseTake: key => {
    const r = space().caseInbox.find(v => v.id === key);
    modal('接收为案例', form('caseTake', hidden('key', key) +
      input('case', '历史项目名称', r.project.name.slice(0, 90), '', 'required maxlength="90"') +
      '<p>以上文件会登记为追加的历史项目。已有定义不变，接收后在“知识”页用现有定义对照。</p>' +
      notice('接收后，这个项目不能再当独立验收题，项目人员也不能再撤回。', 'amber'), '确认接收', btn('close', '取消')), 'small-dialog');
  },
  caseDecline: key => modal('不接收这份案例', form('caseDecline', hidden('key', key) +
    area('why', '理由', '', '项目人员会看到这段说明'), '确认不接收')),
});
forms({
  caseTake: data => {
    progress('正在登记这个项目…');
    return update('receiveCase', {key:data.key, case:data.case}, () => B.go('knowledge'));
  },
  caseDecline: data => update('declineCase', {key:data.key, why:data.why}),
});
