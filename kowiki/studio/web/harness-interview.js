// Shared conversation surface for a development draft, a named preview and a release.
import { B, e, btn, pill, ic, modal, check, form, area, hidden, date, select } from './build-base.js';
import { reviewPanel, reviewWords } from './harness-review.js';

// Use page titles for reading. Original locations stay intact on the evidence record.
export function readableSource(text, names = {}) {
  return (text || '').replace(/(?:([a-z]+[0-9]+@[0-9]+)\/)?slide:?([0-9]+)/gi,
    (location, ref, page) => {
      const doc = names[ref];
      if (ref && !doc) return location;
      return (doc ? '《' + doc + '》' : '') + '第 ' + page + ' 页';
    }).replace(/[a-z]+[0-9]+@[0-9]+/gi, ref => {
      const doc = names[ref];
      return doc ? '《' + doc + '》' : ref;
    });
}

export function resumeFor(rows, key) {
  return rows?.find(r => r.focus === key && r.state === 'open' && !r.benchmark);
}

export function interviewPicker(data, focus = '', correct = false, issue = '') {
  const list = data.topics || Object.values(data.items || {})
    .filter(row => row.kind === 'decision')
    .map(row => ({ ...row, actions: Object.values(data.items).filter(a => a.kind === 'action' && a.target === row.key) }));
  const choices = list.flatMap(row => [[row.id, row.title], ...row.actions.map(a => [a.id, row.title + ' / ' + a.title])]);
  const selected = choices.find(([key]) => key === focus);
  const history = (data.myTalks || data.interviews || []).filter(row => selected && row.focus === focus);
  const label = correct ? '提出修改' : '发起访谈';
  const more = history.length ? `<div class="di-list">${history.slice(0, 4).map(row =>
    btn('hDoraRead', (row.state === 'open' ? '继续访谈' : '查看记录') + ' · ' + date(row.updated), 'history', 'slim', row.id)
  ).join('')}</div>` : '';
  modal(label, `<div class="di-start">
    ${form('hInterview',
      (selected ? hidden('focus', focus) + '<h3>' + e(selected[1]) + '</h3>'
        : select('focus', '选择决策或动作', [['', '请选择'], ...choices])) +
      hidden('issue', issue) +
      (correct
        ? area('correction', '你建议以后怎么做？', '', '写出条件、动作和例外。Agent 会整理为修改建议。', 5, 'required maxlength="2400"')
        : '<p>Agent 会从当前做法出发，一次问一个问题。可以中途离开，也可以随时整理已谈妥的内容。</p>') +
      '<small>继续即允许 dsh Flash 读取当前决策与关联动作' +
      (data.version && !data.items ? '。' : '、相关学习依据和已确认的纪要。') +
      '对话先保存到个人历史。' + (data.canShare ? '你可以选择哪些建议提交给专家。' : '确认后才会写入团队草稿。') + '</small>',
      correct ? '整理修改建议' : '开始访谈')}${more}</div>`, 'small-dialog');
}

export function logsFor(row) {
  const s = B.s, name = row.kind === 'decision' ? row.key : row.target;
  const own = (s.interviews || []).filter(r => row.kind === 'decision' ? r.decision === name : r.focus === row.id);
  const notes = (s.interviewNotes || []).filter(n => row.kind === 'decision' ? n.decision === name : n.focus === row.id);
  return { own, notes };
}

export function interviewHistory(id) {
  const row = B.s.items[id], {own, notes} = logsFor(row);
  modal('访谈记录 · ' + row.title, `<div class="di-list">
    ${notes.length ? '<h3>团队确认的纪要</h3>' : ''}
    ${notes.slice().reverse().map(note => `<article><b>${e(note.by)} · ${date(note.time)}</b>
      ${note.simulated ? pill('模拟访谈','amber') : ''}<p>${e(note.answer)}</p></article>`).join('')}
    ${own.length ? '<h3>我的对话</h3>' : ''}
    ${own.map(r => btn('hDoraRead', (r.state === 'open' ? '继续访谈' : '回看对话') + ' · ' +
        (B.s.items[r.focus]?.title || row.title) + ' · ' + date(r.updated), 'chat','slim',r.id)).join('')}
    ${B.s.canConverse ? btn('hDoraStart','另开访谈','add','slim primary',id) : ''}
  </div>`);
}

export function composeInterview(t, input, data) {
  const d = t.dora;
  const last = data.threads.find(row => row.trialOf === t.id);
  const retest = d.investigation && B.s?.attempts?.findLast(row=>row.retestInvestigation===d.investigation);
  if (t.problem) return `<div class="h-locked"><p role="alert">${e(t.problem)}</p>
    ${t.canWrite ? btn('hDoraRetry','重试本轮','refresh','slim primary') : ''}</div>`;
  if (!t.canWrite || d.confirmed) return `<div class="h-locked">
    <p>${t.mergedAt ? '修改已合入草稿 r' + t.mergedAt + '，原对话可在历史中回看。' :
      d.confirmed ? '纪要已确认。' + (t.suggestions.length ? '请在右侧核对修改建议。' : '本次对话已保存。') :
      '该决策或访谈计划已更新。原话已保留，请按新版本继续。'}</p>
    <div class="di-next">
      ${t.mergedAt && data.canMerge && d.investigation
        ? retest ? btn('exploreReport','查看复验','score','slim primary',retest.id) : btn('exploreRetest','按原输入复验','refresh','slim primary',d.investigation)
        : t.mergedAt && data.canMerge ? btn('hTrial', '用当前草稿试做', 'play', 'slim primary', t.id) : ''}
      ${last ? btn('hHistoryGo','查看上次试做','file','slim', last.id) : ''}
      ${data.canStart && !d.investigation && !d.feedback ? btn('hDoraAgain','另开访谈','add','slim', d.focus) : ''}
    </div></div>`;
  return `<form data-form="hTalk" class="h-compose">
    <div class="h-textbox"><textarea aria-label="回答 Agent" name="text" rows="3" maxlength="2400" required
      placeholder="${d.finding ? '继续补充或纠正刚才的结论…' : '说说你会怎么判断，也可以指出例外或暂时无法确认的部分…'}">${e(input)}</textarea>
      <div class="h-tools">${d.canSummarize ? btn('hDoraReview', '整理访谈', 'edit', 'slim plain') : ''}
      <div class="push"></div><button class="h-send" type="submit" aria-label="发送">${ic('send',20)}</button></div>
    </div>
    <small>由 dsh Flash 根据回答追问。已发送的对话自动保存。</small>
  </form>`;
}

function topic(d) {
  const lead = d.investigation || d.feedback ? {title:d.title, body:d.agenda.case} : d.items[0];
  const relatedItems = d.investigation || d.feedback ? d.items : d.items.slice(1);
  const location = text => e(readableSource(text, d.references));
  const label = d => d.role === 'input' ? '依据' : d.role === 'output' ? '影响' : '关联';
  const related = [...new Set(d.links.map(v => label(v)))];
  return `<div class="di-topic">
    <div class="di-eyebrow">${ic('target',16)}${d.investigation||d.feedback?(d.feedback?'使用反馈 · ':'自主调查 · ')+(d.decisions.length?d.decisions.length+' 项相关决策':'尚无对应决策'):'本次决策'}</div>
    <h2>${e(lead.title)}</h2>
    ${lead.body ? '<p>' + e(lead.body) + '</p>' : ''}
    ${d.investigation ? `<div class="di-issue"><b>可能的影响</b><p>${e(d.agenda.impact)}</p>${btn('exploreEvidence','查看原始依据','flow','slim',d.investigation+'/'+d.findingIndex)}</div>` : ''}
    ${d.planned || d.benchmark ? `<div class="di-issue"><b>${d.benchmark ? '评测发现 · ' + e(d.agenda.focus) : '待澄清的分歧'}</b>
      <p>${location(d.agenda.case)}</p><small>${location(d.agenda.impact)}</small></div>` : ''}
    ${d.agenda.problem ? '<p>' + e(d.agenda.problem.label) + ' ' + e(d.agenda.problem.why) + '</p>' : ''}
    ${relatedItems.length ? '<h3>相关定义</h3>' : ''}
    ${relatedItems.map(item => `<section class="di-action${item.focus ? ' current' : ''}">
      <b>${ic('bolt',15)}${e(item.title)}${item.focus ? pill('正在讨论','blue') : ''}</b>
      <p>${e(item.body || '这项动作缺少业务说明，可在对话中补充。')}</p>
      ${item.outputs.length ? '<small>影响　' + item.outputs.map(e).join('、') + '</small>' : ''}
    </section>`).join('')}
    <div class="di-related">${related.map(l => `<p><b>${l}</b>${d.links.filter(r => label(r) === l).map(r => e(r.name)).join('、')}</p>`).join('')}</div>
    ${d.prior?.length ? `<details><summary>已确认的纪要 · ${d.prior.length}</summary>
      ${d.prior.map(n => '<p>' + e(n) + '</p>').join('')}</details>` : ''}
    ${d.evidence.length ? `<details><summary>学习依据 · ${d.evidence.length}</summary>
      ${d.evidence.map((ref,i) => `<article class="di-action"><b>${location(ref)}</b>
        ${d.excerpts?.[i] ? '<p>' + e(d.excerpts[i]) + '</p>' : ''}</article>`).join('')}</details>` : ''}
  </div>`;
}

export function interviewCanvas(h) {
  const t = h.data.thread, d = t.dora, share = h.data.canShare;
  const tab = h.tab === 'review' ? 'review' : 'work';
  const header = `<div class="h-tabs">
    <button type="button" data-act="hTab" data-arg="work" aria-pressed="${tab === 'work'}">${ic('graph',16)}访谈依据</button>
    <button type="button" data-act="hTab" data-arg="review" aria-pressed="${tab === 'review'}">${ic('edit',16)}纪要与修改${t.suggestions.length ? '<em>' + t.suggestions.length + '</em>' : ''}</button>
    <span class="push"></span>${pill(d.simulated ? '模拟访谈' : d.confirmed ? '纪要已确认' : d.finding ? '待核对' : '访谈中', d.simulated || !d.confirmed ? 'blue' : 'green')}
  </div>`;
  let review = '';
  if (d.confirmed) {
    const retest = d.benchmark && B.s?.decisionReports?.find(r=>r.current && r.previous === d.benchmark);
    review = `<article class="di-saved"><b>${ic('check',16)}${share ? '个人纪要' : '已确认的访谈纪要'}
        ${d.planned ? pill(d.resolved ? '待办已完成' : '待办已保留', d.resolved ? 'green' : 'amber') : ''}</b><p>${e(d.accepted)}</p></article>` +
      (t.suggestions.length || t.merged.length || t.shared.length ?
        reviewPanel(t, t.messages, {share, write:t.canWrite, collect:false, edits:h.edits}) :
        retest ? `<p class="di-none">本次纪要已进入修订评审。可回看修改依据和复测表现。</p>${btn('benchmarkReport','查看复测对照','score','primary',retest.id)}` :
        d.benchmark && !t.stale
          ? `<p class="di-none">纪要已回到原评测。核对修订后，可按相同输入和基准复测。</p>${btn('benchmarkReport', '查看复盘与修订', 'score', 'primary', d.benchmark)}`
          : d.benchmark ? '<p class="di-none">原评测所用版本已变化，访谈记录已保留。</p>' :
            '<p class="di-none">没有待合入的定义修改。</p>');
  } else if (d.finding) {
    const note = h.finding ?? [d.finding, ...d.pending.map(v => '待核　' + v)].join('\n');
    review = `<div class="di-summary">
      ${t.canWrite ? `<form data-form="hDoraConfirm">
        ${area('finding','访谈纪要', note, '', 5, 'required maxlength="4000"')}
        <p>${share ? '纪要只对你可见。之后可选择提交脱敏建议。' :
          '只向团队保存你核对的纪要。'} 定义修改需要另行确认。</p>
        ${d.planned ? check('resolve','本次已澄清计划中的分歧，完成这一项访谈待办。留空可保留待办。', false) : ''}
        ${!share ? check('trialOnly','本条答复仅限本轮试验，不能据此发布。',false) : ''}
        ${check('confirmed','我已核对适用范围、例外和仍需补证的事项。')}
        <button class="btn primary" type="submit">${ic('check',16)}确认访谈纪要</button>
        </form>` : '<p>' + e(note) + '</p>'}
      ${t.suggestions.length ? '<h3>拟修改的说明 · ' + t.suggestions.length + '</h3>' : '<p>暂无可复用的修改建议。</p>'}
      ${t.suggestions.map(r => `<article class="hr-change">${reviewWords(r,false)}<p class="hr-test"><b>如何验证</b>${e(r.test)}</p></article>`).join('')}
    </div>`;
  } else {
    review = `<div class="hr-empty">${ic('chat',30)}<b>先谈清影响判断的条件</b>
      <p>回答后可以随时整理纪要，继续补充会更新建议。</p>
      ${d.canSummarize && t.canWrite && !t.problem ? btn('hDoraReview','整理访谈','edit','primary') : ''}</div>`;
  }
  return header + '<div class="h-content">' + (tab === 'review' ? review : topic(d)) + '</div>';
}
