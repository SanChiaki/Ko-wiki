// The project owner decides whether a confirmed deliverable may become a team case. Files are listed by the service.
import { fileList } from './case-files.js';
import { U, act, btn, date, esc as e, form, modal, op, submit } from './ui.js';

export function offerPanel(s) {
  const o = s.projectDelivery?.offer;
  // Consent outlives later edits. Until a developer decides, the owner can always see it and take it back.
  if (!o?.package && !o?.latest) return '';
  const last = o.latest;
  const note = !last ? '' : {
    offered: `${e(last.actor)} 于 ${e(date(last.offered))} 同意提供${last.current ? '' : '之前的定稿 ' + e(last.file)}，等待开发者接收。`
      + (last.current ? '' : o.package ? '如需改为当前定稿，请重新同意。' : '之后的修改不会提供给开发团队。'),
    received: `开发者 ${e(last.decider)} 已于 ${e(date(last.decided))} 接收为案例。`,
    declined: `开发者 ${e(last.decider)} 未接收。理由：${e(last.reason)}`,
    withdrawn: '已撤回，没有提供给开发团队。',
  }[last.status];
  const buttons = (o.disabled ? '' : btn('caseOffer', '作为团队案例', 'book'))
    + (last?.status === 'offered' ? btn('caseWithdraw', '撤回同意', 'back', '', last.id) : '');
  return `<section class="case-offer"><h3>团队案例</h3>
    <p>${note || '你可以把这份定稿提供给开发团队，用来改进 Agent。不提供也不影响使用。'}</p>
    ${buttons ? `<div class="actions">${buttons}</div>` : ''}</section>`;
}

function caseOffer() {
  const s = U.s, o = s.projectDelivery.offer;
  modal('作为团队案例 · ' + s.name, `<form class="vform" data-form="caseOffer">
    <p>同意后，“${e(s.selection.agentName)}”的开发团队可以查看和下载以下文件，并看到项目名称、定稿时写的数字说明和你的账号名。</p>
    ${fileList(o.package)}
    <p>开发者接收前可以撤回。接收后会用于学习，无法撤回，本项目也不能再当这个 Agent 的独立验收题。</p>
    <input type="hidden" name="package" value="${e(o.package.digest)}">
    <label class="proof-consent"><input type="checkbox" name="share" required> 我有权提供以上资料，同意用作团队案例。</label>
    <div class="actions end">${btn('finalReview', '返回定稿')}${submit('同意提供')}</div></form>`, 'small');
}

act({
  caseOffer,
  caseWithdraw: async key => {
    await op({kind:'withdrawCase', key}, '已撤回同意');
    await U.handlers.finalReview();
  },
});
form({
  caseOffer: async data => {
    await op({kind:'offerCase', share:!!data.share, package:data.package}, '已提供给开发团队，等待接收');
    await U.handlers.finalReview();
  },
});
