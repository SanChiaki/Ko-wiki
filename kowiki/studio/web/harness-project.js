import { topicRoute } from './action-view.js';
import { findingPanel, proofPanel } from './investigation-view.js';
import { U, act, btn, call, form, modal, toast, close, confirmDo, esc, navigate } from './ui.js';
import { reviewPanel, selectedEdits, withChatWait } from './harness-review.js';

export function feedbackEntry(s) {
  const t = s.conversation;
  if (!t) return '';
  const hint = t.problem ? ' · 需重试' : t.suggestions.length ? ' · ' + t.suggestions.length : '';
  const a = t.observation;
  const investigation = a ? btn('observeShow','调查发现 · '+a.findings.length,'spark','slim')
    : t.canInvestigate ? btn('observeStart', t.observationError?'重试调查':'调查本稿','spark','slim') : '';
  const interview = topicRoute();
  return `<div class="hr-project-button">${investigation}${btn('hrProject', '修改建议' + hint, 'edit', 'slim')}
    ${interview?`<a class="btn slim" data-dora-launch href="${esc(interview)}" target="_blank" rel="noopener" title="与当前项目锁定的 Agent 版本访谈">访谈</a>`:''}</div>`;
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
  const next = await (['summarize','investigate'].includes(action) ? withChatWait(pending) : pending);
  U.s = { ...U.s, conversation: next };
  U.render();
  if(action==='investigate')return observeShow();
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


function observeShow() {
  const a = U.s.conversation.observation;
  const buttons = (f,i) => btn('observeEvidence','证据 '+f.refs.length,'flow','slim',i)
    + (a.current ? (U.s.model ? btn('observeChat','在本项目讨论','chat','slim',i):'')
       + btn('observeShare','提交给开发团队','edit','primary slim',i) : '');
  modal('调查发现 · 仅自己可见',`
    <section class="disc-lead"><b>项目 r${a.rev} · ${a.current?'当前稿':'稿件已变更'}</b>
      <p>${esc(a.summary)}</p><small>调查与检查计分相互独立。仅提交你确认过的反馈。</small>
      ${!a.current&&U.s.conversation.canInvestigate?btn('observeStart','调查当前稿','spark','slim'):''}</section>
    ${a.findings.map((f,i)=>findingPanel(f,i,buttons(f,i))).join('')}
    <div class="actions">${btn('observeEvidence','查看调查记录','history')}</div>`,'wide');
}

act({
  observeShow,
  observeStart: () => {
    if(!U.s.reviewCurrent)return toast('请先到评测页重新检查当前成品',true);
    return confirmDo('自主调查本稿','允许 Flash 查阅当前项目绑定的输入、锁定的 Agent 定义和本稿，按需要自主取证。结果仅自己可见。',()=>update('investigate',{authorized:true}),'开始调查');
  },
  observeEvidence: (id) => {
    const a=U.s.conversation.observation;
    modal('调查与证据',btn('observeShow','返回调查发现','back','slim')+proofPanel(a,a.findings[id]?.refs||Object.keys(a.evidence)),'wide');
  },
  observeChat: (id) => {
    const f=U.s.conversation.observation.findings[id];
    const text='关于“'+f.title+'”，'+(f.question||f.next)+'\n我对本项目的补充是';
    if(U.chatDraft?.trim())return toast('请先处理对话输入框中未发送的文字',true);
    close();
    U.chatDraft=text;
    if(U.view!=='work')navigate('work');
    else U.render();
    requestAnimationFrame(()=>document.getElementById('draft-msg')?.focus());
  },
});
