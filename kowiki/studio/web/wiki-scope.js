// The same case-local decision accompanies a trial, a held-out report or a project.
import { esc as e, label, pill, tip } from './ui.js';

export function scopeReview(q, queries, index, group = [q]) {
  const editing = index !== undefined && !q.confirmed;
  const missing = q.kind === 'missing';
  const choices = q.options.filter(h => h.cited);
  const confirmed = q.confirmed?.choice;
  const option = (value, title) => `<option value="${e(value)}"${value === q.previous?.choice ? " selected" : ""}>${e(title)}</option>`;
  const title = h => h.name + ' · ' + h.location + ' +' + h.offset;
  const none = '已核实本次无额外条件';
  const cited = new Map();
  for (const query of queries) {
    for (const h of query.hits) {
      if (h.used.some(u => u.id === q.record) && !choices.some(c => c.ref === h.ref)) cited.set(h.ref, h);
    }
  }
  const source = choices.find(h => h.ref === confirmed) || cited.get(confirmed);
  const others = q.otherRefs.map(ref => cited.get(ref)).filter(Boolean);
  return `<article class="proof-query scope-question">
    <h4>${group.length > 1 ? group.length + ' 项共用' : e(q.scope)} · ${e(q.condition)}</h4>
    <p>${e(q.label)}${q.pending ? ' · 本项仍待核，确认范围不改变判断结果。' : ''}</p>
    ${group.length > 1 ? `<p>${e(group.map(v => v.scope).join('、'))}</p>` : ''}
    ${!q.available ? tip('当前无法查证，请先核对知识授权和原文。', 'warn') :
      `<p>${missing ? '已查，未找到明确条款。请核对相近表述和通用依据。' : '检索到多个位置，请核实本判断适用哪一条。'}</p>
       ${cited.size ? `<details><summary>本判断引用的其他依据 · ${cited.size} 处</summary>
          ${Array.from(cited.values(), h => `<b>${e(title(h))}</b><blockquote>${e(h.quote)}</blockquote>`).join('')}</details>` : ''}
       ${q.options.map(h => `<div><b>${e(title(h))}</b>　${pill(h.cited ? '已引用' : '候选', h.cited ? 'blue' : 'gray')}
         <blockquote>${e(h.quote)}</blockquote></div>`).join('')}
       ${q.options.some(h => !h.cited) ? '<small>若未引用的候选适用，请先补查并改稿。</small>' : ''}
       ${confirmed ? `<p><b>${e(source ? title(source) : none)}</b> · ${e(q.confirmed.why)}</p>` :
         editing ? `<input type="hidden" name="ticket${index}" value="${e(group.map(v => v.id).join(','))}">` +
           (q.previous ? '<small>已带入上次选择，请核对本次适用范围和理由。</small>' : '') +
           label('本次适用范围', `<select name="scope${index}" required><option value="">请选择</option>
           ${choices.map(h => option(h.ref, '适用 ' + title(h))).join('')}${missing ? option('none', none) : ''}
           ${others.length ? `<optgroup label="本判断引用的其他依据">${others.map(h => option(h.ref, '适用 ' + title(h))).join('')}</optgroup>` : ''}</select>`) +
           label('确认理由', `<textarea name="why${index}" rows="2" maxlength="600" required placeholder="说明核对的事实和适用范围">${e(q.previous?.why)}</textarea>`) : ''}`}
    </article>`;
}

export function scopePanel(trace, editable = false) {
  if (!trace?.reviews?.length) return '';
  const groups = new Map();
  for (const question of trace.reviews) {
    const key = JSON.stringify([question.group || question.id, question.previous,
      question.confirmed?.choice, question.confirmed?.why]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(question);
  }
  const render = (rows, index) => scopeReview(rows[0], trace.queries, editable ? index : undefined, rows);
  const panels = Array.from(groups.values(), (rows, i) => {
    if (!editable || rows.length === 1 || rows[0].confirmed) return render(rows, i);
    return `<section class="scope-group">
      <label class="proof-consent"><input type="checkbox" data-scope-split> 逐项确认这 ${rows.length} 项</label>
      <fieldset>${render(rows, i)}</fieldset>
      <fieldset hidden disabled>${rows.map((q, j) => render([q], i + '_' + j)).join('')}</fieldset>
    </section>`;
  });
  return `<section class="project-proof"><h3>条款适用范围 · K${e(trace.version)}</h3>
    <p>确认仅用于本稿，不会改变 Agent 规则。</p>${panels.join('')}</section>`;
}

document.addEventListener('change', event => {
  if (!event.target.matches('[data-scope-split]')) return;
  const fields = event.target.closest('.scope-group').querySelectorAll(':scope > fieldset');
  fields.forEach((el, i) => { el.hidden = el.disabled = i !== Number(event.target.checked); });
});

export function scopeAnswers(data) {
  return Object.keys(data).filter(k => /^ticket[0-9]+(_[0-9]+)?$/.test(k)).flatMap(k => {
    const n = k.slice('ticket'.length);
    return data[k].split(',').map(id => ({id, choice:data['scope' + n], why:data['why' + n]}));
  });
}
