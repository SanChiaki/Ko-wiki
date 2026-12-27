// Display the host's evidence and persist a team note separately from the learning request.
import { e, pill, send, toast, btn, modal, fetchData, space } from './build-base.js';

const labels = {open:'待答复', unsure:'可补充', review:'已保存，待复核', conflict:'有不同答复', retired:'旧版记录', evidence:'已找到新依据，待复核'};

function replies(q) {
  const compare = q.hasEvidence && q.replies.length ? '<p>已有新依据，请和答复一起核对。</p>' : '';
  return compare + q.replies.map(r => {
    const info = [r.channel === 'local' && '本地署名', r.simulated && '模拟答复', r.unknown && '暂不确定'];
    return `<blockquote><b>${e(r.by)}</b>${info.filter(Boolean).map(t => ' · ' + t).join('')}<p>${e(r.text)}</p></blockquote>`;
  }).join('');
}

function previousQuestions(items, view, headline = '学习期间收到的答复') {
  if (!items?.length) return '';
  return `<details class="card pad ls-questions"><summary>${e(headline)} · ${items.length} 项</summary>
    <p>此处只读。请结合当前证据复核原问题和共享纪要。</p>
    ${items.map(q => `<article><b>${e(q.focus)}</b> ${pill(e(labels[q.state]),'gray')}
      <p>${e(q.case)}</p><p>${e(q.impact)}</p>${questionProof(q, view)}${replies(q)}</article>`).join('')}</details>`;
}

export function studyHistory(s) {
  const added = new Set(s.studyLater?.map(q => q.id));
  const previous = rows => rows?.filter(q => !added.has(q.id));
  return previousQuestions(s.studyLater, s.studyLaterReview || s.studyReview, '交接后更新的问题和共享纪要') +
    previousQuestions(previous(s.studyReplies), s.studyReview) +
    previousQuestions(previous(s.studyPending), s.studyReview, '交接时的待核问题') +
    (s.studyOffline ? '<p>原学习目录暂时无法核实，仅显示交接时的记录。</p>' : '') +
    (s.studyLaterReview ? `<details class="card pad"><summary>交接后补充的核查记录</summary>${investigation(s.studyLaterReview)}</details>` : '') +
    (s.studyReview ? `<details class="card pad"><summary>交接时的核查记录</summary>${investigation(s.studyReview)}</details>` : '');
}

function results(item) {
  const cell = value => value === null ? '<i>空值</i>' :
    e(typeof value === 'object' ? JSON.stringify(value) : String(value));
  const row = values => '<tr>' + values.map(v => '<td>' + cell(v) + '</td>').join('') + '</tr>';
  return `<p>${e(item.ref)} · ${e(item.purpose)}</p><code>${e(item.sql)}</code>
    <div class="ls-query"><table><thead><tr>${item.columns.map(v => '<th>' + e(v) + '</th>').join('')}</tr></thead>
    <tbody>${item.rows.map(row).join('')}</tbody></table></div>
    <small>查询返回 ${item.rows.length} 行。请核对查询条件能否回答原问题。</small>`;
}

function proof(item) {
  return item.source ? `<blockquote>${e(item.quote)}<br><small>${e(item.source)}</small></blockquote>`
    : results(item);
}

function questionProof(q, view) {
  const item = q.origin === 'inquiry' && view?.digest === q.basis && view.evidence?.[q.support];
  return item ? `<details><summary>核对提问依据 · ${e(q.support)}</summary>${proof(item)}</details>` : '';
}

function investigation(view) {
  if (!view) return '';
  return `<section class="card ls-questions">
    <div class="ls-heading"><h2>交叉核查</h2>${pill(view.status === 'review' ? '待复核' : '未完成','amber')}</div>
    ${view.unavailable?.length ? `<p><b>核查范围不完整。</b>${e(view.unavailable.join('、'))} 未纳入复查，相关结论暂不能采用。</p>` : ''}
    ${!view.findings.length && !view.pending.length ? `<p>${Object.keys(view.evidence).length
      ? '本轮仅提出待核问题，依据见对应问题。' : '本轮未提出其他发现或待核事项。'}</p>` : ''}
    ${view.findings.map(row => `<article>${e(row.text)}<details>
      <summary>核对依据 · ${row.support.length} 条</summary>${row.support.map(k => proof(view.evidence[k])).join('')}
    </details></article>`).join('')}
    ${view.pending.length ? `<article><b>仍需核实</b>${view.pending.map(t => `<p>${e(t)}</p>`).join('')}</article>` : ''}
  </section>`;
}

export function studyPanel({findings, inbox}) {
  const evidence = findings?.length ? `<section class="card ls-questions">
    <div class="ls-heading"><h2>已核片段</h2>${pill('尚未读完整份资料','blue')}</div>
    <p>已核对引文与位置。以下解读还可能随新证据修正。</p>
    ${findings.map(({name, blocks, point}) => `<article><b>${e(name)}</b> · 已核 ${blocks} 块
      <p>${e(point.finding)}</p><blockquote>${e(point.quote)}</blockquote><small>${e(point.source)}</small>
    </article>`).join('')}</section>` : '';
  const rows = inbox?.items.filter(q => q.state !== 'retired') || [];
  const history = investigation(inbox?.inquiry) + previousQuestions(inbox?.items.filter(q => q.state === 'retired' && q.replies.length));
  if (!rows.length) return evidence + history;
  return evidence + `<section class="card ls-questions"><div class="ls-heading"><h2>学习中的问题</h2>
      ${pill(inbox.open + ' 项待答复','blue')}</div>
    <p>可以稍后回答。其他已获准的资料继续学习。提交的纪要供团队复核，不自动送给模型或改写候选。</p>
    ${rows.map(q => `<article data-study-question="${e(q.id)}">
      <div class="ls-heading"><b>${e(q.focus)}</b>${pill(e(labels[q.state]),'gray')}</div>
      <p>${e(q.case)}</p><p>${e(q.impact)}</p>${questionProof(q, inbox.inquiry)}${replies(q)}
      <div class="ls-answer">
        <label>团队可见的答复<textarea rows="2" maxlength="4000" placeholder="回答这个问题，或说明还缺哪些资料"></textarea></label>
        <div class="ls-heading"><label><input type="checkbox"> 暂时不能确定</label>
          <button type="button" class="btn primary">提交共享纪要</button></div>
      </div>
    </article>`).join('')}</section>` + history;
}

function requestId() {
  return Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16).padStart(8,'0')).join('');
}

// Preserve in-progress edits across progress and receipt changes. Never transfer them to a new question.
export function updatePanel(root, html, id) {
  const active = document.activeElement;
  const fields = new Map(Array.from(root.querySelectorAll('[data-study-question]'),
    item => [item.dataset.studyQuestion, item.querySelector('.ls-answer')]));
  root.innerHTML = html;
  for (const row of root.querySelectorAll('[data-study-question]')) {
    const question = row.dataset.studyQuestion;
    const old = fields.get(question);
    if (old) {
      row.querySelector('.ls-answer').replaceWith(old);
      if (old.contains(active)) active.focus({preventScroll:true});
    } else {
      const text = row.querySelector('textarea');
      const later = row.querySelector('input');
      const save = row.querySelector('button');
      let key, previous;
      save.onclick = async () => {
        const answer = text.value.trim();
        if (!answer) return text.focus();
        const value = JSON.stringify([answer,later.checked]);
        if (previous !== value) key = requestId();
        previous = value;
        save.disabled = text.disabled = later.disabled = true;
        try {
          await send({op:'replyStudy', id, question, answer, request:key, unknown:later.checked, share:true});
          text.value = '';
          later.checked = false;
          previous = null;
          toast('已保存，等待复核');
        } catch (err) {
          if (!err.expired) toast(err.message,true);
        } finally {
          save.disabled = text.disabled = later.disabled = false;
        }
      };
    }
  }
}

export async function acknowledge(root, id, inbox) {
  if (document.hidden || !root?.isConnected || !inbox || !root.getClientRects().length) return;
  const pending = new Set(inbox.items.filter(q => !q.delivered && q.state === 'open').map(q => q.id));
  for (const node of root.querySelectorAll('[data-study-question]')) {
    const question = node.dataset.studyQuestion;
    if (!node.isConnected || !pending.has(question)) continue;
    await send({op:'receiveStudy', id, question});
  }
}

// This surface is independent of the long-running build request. Closing it never cancels learning.
export function inboxButton(s) {
  if (!s.studyPanel) return '';
  const count = s.studyPanel.inbox?.open;
  return btn('openStudyInbox', '片段、提问与核查' + (count ? ' · ' + count + ' 项待答复' : ''), 'chat', 'slim');
}

export async function displayPanel(root, id, data, empty = '') {
  const html = studyPanel(data || {}) || empty;
  if (root.previous !== html) {
    updatePanel(root, html, id);
    root.previous = html;
  }
  await acknowledge(root, id, data?.inbox);
}

export function openStudyInbox() {
  const id = space().id;
  modal('片段与提问', '<div class="ls-panel" id="study-panel"></div>');
  const root = document.querySelector('#study-panel');
  const open = () => root.isConnected && root.closest('dialog')?.open && space()?.id === id;
  async function refresh() {
    if (!open()) return;
    try {
      const {studyPanel} = await fetchData('studyProgress', {id});
      if (!open()) return;
      await displayPanel(root,id,studyPanel,'<p>目前没有需要你处理的问题。</p>');
    } catch (err) {
      if (!open() || err.expired) return;
      if (err.status >= 400 && err.status < 500) {
        root.replaceChildren();
        root.previous = null;
      }
      toast(err.message,true);
    }
    if (open()) setTimeout(refresh, 2200);
  }
  return refresh();
}
