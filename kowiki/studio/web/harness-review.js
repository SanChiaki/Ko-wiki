// Shared by the draft conversation, released Agent and saved project.
import { btn, esc as e, ic, pill } from './ui.js';

const labels = { guidance: '适用说明', action: '动作', decision: '决策', question: '交付要求' };
const statuses = { pending: '等待专家评审', merge: '已合入开发草稿', dismiss: '专家未采纳' };

// Some model calls can take several minutes. Show elapsed time, never a guessed completion rate.
export async function withChatWait(request, readProgress) {
  const target =
    document.querySelector('#progress span') ||
    document.querySelector('dialog[open] .hr-panel, .chat-side .compose');
  if (!target) return request;
  const clock = document.createElement('small');
  clock.className = 'h-elapsed';
  const start = performance.now();
  let completed = '', reading = false, due = 2, unavailable = false;
  async function refresh() {
    if (!readProgress || reading || document.hidden) return;
    reading = true;
    try {
      const status = await readProgress();
      unavailable = false;
      if (status.step) {
        const summary = [`第 ${status.step} 轮`, status.label + (status.ok ? '完成' : '需修正')];
        if (status.records) summary.push(`已登记 ${status.records} 条记录`);
        if (status.pages) summary.push(`已回读 ${status.pages} 页`);
        completed = summary.join(' · ') + '\n';
      }
    } catch (err) {
      // Retry only the read after a connection change. Never replay the submission.
      if (err.expired || (err.status >= 400 && err.status < 500)) readProgress = null;
      unavailable = !!readProgress;
    } finally {
      reading = false;
    }
  }
  const interval = setInterval(() => {
    const s = Math.floor((performance.now() - start) / 1000);
    if (s >= due && !document.hidden) {
      due = s + 5;
      void refresh();
    }
    clock.textContent = completed + (unavailable ? '进度暂时不可用，正在重连 · ' : '') +
      '已等待 ' + (s >= 60 ? Math.floor(s / 60) + ' 分 ' : '') + (s % 60) + ' 秒 · 请保持页面打开';
    if (!clock.isConnected) target.append(clock);
  }, 1000);
  try {
    return await request;
  } finally {
    clearInterval(interval);
    clock.remove();
  }
}

export function reviewWords(r, editable = true) {
  const before = r.displayBefore ?? r.before;
  return `<div class="hr-words">
    <div class="hr-caption">${pill(labels[r.kind] || '说明', 'blue')}<strong>${e(r.title)}</strong></div>
    ${r.shape ? `<p>读取　${r.shape.inputs.map(o=>e(o.title)).join('、')}<br>
       写入结果　${r.shape.results.map(p=>e(p.label)+(p.unit?'（'+e(p.unit)+'）':'')).join('、')}<br>
       影响对象　${r.shape.outputs.map(o=>e(o.title)).join('、')||'仅记录判断结果'}</p>` : ''}
    ${before ? `<div class="hr-before"><b>当前说明</b><p>${e(before)}</p></div>` : ''}
    ${
      editable
        ? `<label><b>${r.target || before ? '建议改为' : '建议新增'}</b>
      <textarea name="body" aria-label="修改后的业务说明" rows="4" maxlength="5200">${e(r.body)}</textarea></label>`
        : `<p>${e(r.body)}</p>`
    }
  </div>`;
}

export function reviewPanel(t, messages, { share, write, collect, edits }) {
  const rows = t.suggestions || [];
  const submitted = t.shared || [];
  const merged = t.merged || [];
  const heading = rows.length ? 'Agent 修改建议 · ' + rows.length :
    merged.length ? '已合入的修改 · ' + merged.length :
    submitted.length ? '已提交的建议 · ' + submitted.length : 'Agent 修改建议';
  const cases = rows
    .map((r) => {
      const turns = r.evidence.map((id) => messages.find((m) => m.id === id)).filter(Boolean);
      return `<article class="hr-change" data-edit-id="${e(r.id)}">
      ${reviewWords(edits?.has(r.id) ? { ...r, body: edits.get(r.id) } : r, write)}
      <p class="hr-reason">${e(r.why)}</p>
      <p class="hr-test"><b>如何验证</b>${e(r.test)}</p>
      ${
        turns.length
          ? `<details><summary>回看原话 · ${turns.length}</summary>
        ${turns.map((m) => `<blockquote>${e(m.text)}</blockquote>`).join('')}</details>`
          : ''
      }
      ${
        write
          ? `<div class="hr-foot"><label><input type="checkbox" name="selected">选择这条修改</label>
        ${btn('hrDismiss', '忽略', '', 'link slim', r.id)}</div>`
          : ''
      }
    </article>`;
    })
    .join('');
  return `<div class="hr-panel">
    <div class="hr-toolbar"><b>${heading}</b>${collect ? btn('hrRefresh', '重新整理', 'refresh', 'slim') : ''}</div>
    ${t.problem ? `<p class="hr-warn" role="alert">${e(t.problem)}</p>` : ''}
    ${t.summary && !merged.length && !(messages.at(-1)?.role === 'assistant' && messages.at(-1)?.text === t.summary) ? `<p class="hr-note">${e(t.summary)}</p>` : ''}
    ${
      !rows.length && !t.problem && !merged.length && (!t.summary || messages.at(-1)?.text === t.summary)
        ? `<div class="hr-empty">${ic('chat', 26)}
      <b>对话中发现的改进会出现在这里</b><p>说明什么情况下应该怎样处理。只针对当前稿件的要求可以直接在对话中提出。</p></div>`
        : ''
    }
    ${
      cases
        ? `<form data-form="hrReview">
      ${cases}
      ${
        write
          ? `<div class="hr-confirm">
        ${!share && t.dora && !t.dora.resolved ? '<label><input type="checkbox" name="verifyCorrections">允许 dsh Flash 使用已确认纪要拟题，并用合成输入复测既有判断。未授权时保留待复测。</label>' : ''}
        <label><input type="checkbox" name="confirm" required>
          ${share ? '已核对脱敏。只向开发团队提交选中的标题、说明和对应定义、版本。' : '我已核对适用范围和例外，确认只修改当前草稿。'}</label>
        <button type="submit" class="btn primary">${ic(share ? 'send' : 'check', 16)} ${share ? '提交给专家' : '确认合入草稿'}</button>
        <small>${share ? '原始对话和文件留在此处。' : '未选的建议不合入。合入后，原对话和原稿可回看。'}</small>
      </div>`
          : ''
      }</form>`
        : ''
    }
    ${merged
      .map(
        (r) => `<article class="hr-record">${pill('已合入草稿 r' + t.mergedAt, 'green')}<b>${e(r.title)}</b>
      <p>${e(r.applied)}</p><p class="hr-test"><b>如何验证</b>${e(r.test)}</p></article>`
      )
      .join('')}
    ${submitted.map((r) => `<article class="hr-record">${pill(statuses[r.status] || r.status)}<b>${e(r.title)}</b><p>${e(r.body)}</p></article>`).join('')}
  </div>`;
}

export function selectedEdits(form) {
  const selected = Array.from(form.querySelectorAll('[data-edit-id]'))
    .filter((el) => el.querySelector('[name=selected]').checked)
    .map((el) => ({ id: el.dataset.editId, body: el.querySelector('[name=body]').value.trim() }));
  if (!selected.length || selected.some((row) => !row.body))
    throw Error('请选择至少一条修改，并填写完整说明。');
  return { selected, confirmed: form.elements.confirm.checked };
}
