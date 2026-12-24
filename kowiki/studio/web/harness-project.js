import { U, act, btn, call, form, modal, toast } from './ui.js';
import { reviewPanel, selectedEdits, withChatWait } from './harness-review.js';

export function feedbackEntry(s) {
  const t = s.conversation;
  if (!t) return '';
  const hint = t.problem ? ' · 需重试' : t.suggestions.length ? ' · ' + t.suggestions.length : '';
  return `<div class="hr-project-button">${btn('hrProject', 'Agent 修改建议' + hint, 'edit', 'slim')}</div>`;
}
function show() {
  const t = U.s.conversation;
  modal(
    '从对话改进 Agent',
    reviewPanel(t, U.s.messages, { share: true, write: true, collect: t.canSummarize }),
    'hr-dialog'
  );
}
async function update(action, params) {
  const pending = call('conversation', {
    rev: U.s.rev,
    serial: U.s.conversation.serial,
    action,
    ...params,
  });
  const next = await (action === 'summarize' ? withChatWait(pending) : pending);
  U.s = { ...U.s, conversation: next };
  U.render();
  show();
  if (action === 'share') toast('已提交选中的说明，等待专家确认');
}
act({
  hrProject: show,
  hrDismiss: (key) => update('dismiss', { key }),
  hrRefresh: () => update('summarize', { authorized: true }),
});
form({
  hrReview: (_, f) => update('share', { ...selectedEdits(f), share: true }),
});
