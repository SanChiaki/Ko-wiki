// A wording change and its replay on past projects. The server decides whether it can be merged.
import { B, area, check, date, e, fetchData, form, forms, hidden, notice, pill, progress, update } from './build-base.js';

const origins = { expert:'专家原话', source:'原文', report:'评测原句' };
const outcome = { match:'相符', mismatch:'不符', conditionalMatch:'有条件相符', conditionalMismatch:'有条件不符', unknown:'待核', conflict:'历史冲突' };

export function origin(change) {
  if (!change.via) return '';
  return `<div class="cr-origin">${pill('经 DSH 提出', 'blue')}<span>${e(change.by)} 在对话中确认口径，DSH 起草</span></div>
    ${(change.via.basis || []).map(row => `<blockquote class="cr-basis"><small>${origins[row.from]}${
      row.name ? ' · ' + e(row.name) : ''}${row.location ? ' · ' + e(row.location) : ''}</small><p>${e(row.quote)}</p></blockquote>`).join('')}`;
}

function rows(replay) {
  return replay.rows.map(row => `<section class="cr-case"><b>${e(row.name)}</b><small>${e(row.case)}</small>
    ${row.changed.length ? `<table><thead><tr><th scope="col">结果</th><th scope="col">修改前</th><th scope="col">修改后</th></tr></thead>
      <tbody>${row.changed.map(v => `<tr><th scope="row">${e(v.name)}${v.where ? `<small>${e(v.where)}</small>` : ''}</th>
        <td>${e(v.before)}</td><td>${e(v.after)}${v.conditionOnly ? '<small>数值没变，条件或待核原因变了</small>' : ''}</td></tr>`).join('')}</tbody></table>` : '<p>结果没有变化。</p>'}
    ${row.regressions.map(v => notice(`变差 · ${v.name}${v.where ? '（' + v.where + '）' : ''} · ${outcome[v.before]} → ${outcome[v.after]}`, 'amber', 'alert')).join('')}
  </section>`).join('');
}

// Returns the panel for the review dialog, and what the merge form must carry.
export async function replayPanel(change) {
  if (!change.wordingOnly || !(change.via || change.replay)) return null;
  const view = await fetchData('changeReplay', { key: change.id });
  const replay = view.replay, open = change.status === 'pending';
  const verdict = !replay ? notice('还没有重跑过。重跑之后才能合入。', 'amber')
    : open && !replay.current ? notice('重跑之后草稿、案例或修改有变化，请重新重跑。', 'amber')
    : notice(`第 ${replay.number} 次重跑：${replay.changed} 处变化，${replay.regressions ? replay.regressions + ' 处变差' : '没有变差'}。草稿未变。`,
        replay.regressions ? 'amber' : 'green', replay.regressions ? 'alert' : 'check') + (replay.conditions ?
      notice(`${replay.conditions} 处只有条件或待核原因变了。程序看不出意思是否相反，请逐条核对。`, 'amber') : '');
  const again = open ? form('replayChange', hidden('key', change.id) +
    check('authorized', '允许 dsh Flash 用修改后的说明重跑历史案例，另计模型调用。'), replay ? '重新重跑' : '按修改重跑历史案例') : '';
  return {
    ready: !!replay?.current,
    html: `<section class="cr-panel"><h3>历史案例重跑</h3>${verdict}${replay ? rows(replay) : ''}
      ${replay?.uncovered.length ? notice('这些判断没有历史案例可比：' + replay.uncovered.join('、'), 'amber') : ''}
      ${replay ? `<small>${e(replay.by)} · ${date(replay.time)}。同几个案例反复重跑，不能代替独立验收。</small>` : ''}
      ${replay?.current ? `<details><summary>再跑一次</summary>${again}</details>` : again}</section>`,
    fields: !replay?.current ? '' : hidden('replay', replay.id) + (replay.regressions ?
      check('acceptRegressions', `我已核对 ${replay.regressions} 处变差，仍要合入`, false) +
      area('regressionWhy', '接受变差的理由', '', '说明为什么变差的结果可以接受', 2, 'maxlength="900"') : ''),
  };
}

forms({
  replayChange: data => {
    progress('正在按修改重跑历史案例…');
    return update('replayChange', data, () => B.handlers['k-review'](data.key));
  },
});
