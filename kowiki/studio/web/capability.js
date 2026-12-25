// Render frozen evaluator results. No score computation or eligibility rules in the browser.
import { date, esc as e, words } from './ui.js';

const percent = n => n == null ? '未测' : e(n) + '%';
const kinds = {object:'对象',field:'属性',link:'关系',record_case:'实例校验',mapping_case:'取值回放'};

function rate(title, value, hits, count, label) {
  return `<div class="ac-rate"><span>${title}</span><strong>${percent(value)}</strong>
    <small>${count ? e(hits) + ' / ' + e(count) + ' ' + label : '暂无可计分项'}</small></div>`;
}

export function scorecard(card, report, past = false) {
  if (!card) return '';
  const f = card.facts, d = card.decisions;
  const scope = Object.entries(card.factKinds).map(([key,n]) => e(kinds[key]) + ' ' + e(n)).join('、');
  return `<section class="ac-panel" aria-label="Agent 能力总分">
    <div class="ac-grid">
      <div class="ac-total"><span>${past ? '报告快照 · ' : ''}Agent 能力总分</span>
        <strong>${card.total == null ? '未测' : e(card.total)} <small>/ 100</small></strong><small>独立用例 · 本次范围</small></div>
      ${rate('事实覆盖率',f.coverage,f.covered,f.required,'项已覆盖')}
      ${rate('事实准确率',f.accuracy,f.passed,f.covered,'项正确')}
      ${rate('决策覆盖率',d.coverage,d.covered,d.required,'例已作答')}
      ${rate('决策用例通过率',d.accuracy,d.passed,d.covered,'例通过')}
    </div>
    ${card.reasons.length ? `<p class="ac-reason">${card.reasons.map(e).join('，')}。请核对独立验收中的本体验收用例。</p>` : ''}
    ${scope ? `<p class="ac-reason">事实核对范围　${scope}</p>` : ''}
    <div class="ac-footer">
      <span>${report ? `交付稿 · ${e(words[report.delivery.state])}　 本体验收 · ${e(words[report.ontology.state])}`
        : '历史回放仅用于诊断，发布仍须独立验收。'}</span>
      <details><summary>总分怎么算</summary><p>${e(card.rule)}</p>
      <p>定义检查只验证对象、属性与关系。项目取值需用独立输入另行对照。</p>
      <p>同一决策、结果和输入只计一次。对照里明确要求保留未知时，如实回答未知可以通过。</p>
      </details></div></section>`;
}

function replayRate(title, current, prior, key, hits, count, unit) {
  const label = result => result.required ? '无完整作答' : '无可比条件';
  const value = result => result[key] == null ? '—' : percent(result[key]);
  const tally = result => result[count] ? `${e(result[hits])} / ${e(result[count])} ${unit}` : label(result);
  return `<div class="ac-rate"><span>${title}</span><strong>${value(current)}</strong>
    <small>${tally(current)}</small>
    ${prior ? `<small class="ac-prior">上次回放　${value(prior)} · ${tally(prior)}</small>` : ''}</div>`;
}

export function replayCard(item, prior, card, action, scope = '') {
  const s = item.scopeMetrics;
  return `<section class="ac-panel ac-replay" aria-label="最近一次历史回放">
    <div class="ac-heading"><div><b>${e(item.element || item.name)}</b>
      <span>${e(scope || '当前版本 · 最近一次历史回放　' + item.case)} · ${date(item.time)}</span></div>${action}</div>
    <div class="ac-grid">
      <div class="ac-total"><span>Agent 能力总分</span><strong>未测</strong><small>尚无有效的独立验收</small></div>
      <div class="ac-rate"><span>事实覆盖率</span><strong>—</strong><small>回放未核对输入事实</small></div>
      <div class="ac-rate"><span>事实准确率</span><strong>—</strong><small>无可核对的事实项</small></div>
      ${replayRate('决策覆盖率', s, prior, 'coverage', 'covered', 'required', '组完整作答')}
      ${replayRate('决策用例通过率', s, prior, 'accuracy', 'passed', 'covered', '组通过')}
    </div>
    <p class="ac-reason">仅统计本次自主试答。${e(s.required)} 组条件可比，${e(s.unanswered)} 组待核。${s.excluded ? `另有 ${e(s.excluded)} 组因原件分歧或缺少对照未计入。` : ''}
    历史回放不计入 Agent 能力总分。</p>
    <div class="ac-footer"><details><summary>回放指标与总分怎么算</summary>
      <p>决策覆盖率按可比条件中完整作答的比例计算。用例通过率只统计完整作答中结果与约束均明确相符的比例。补查和固定取证单独列出。</p>
      <p>${card.reasons.map(e).join('，')}。${e(card.rule)}</p>
    </details></div></section>`;
}

export function replayRates(s) {
  if (!s) return '';
  return `<details class="ac-scope"><summary>本次回放 · 决策覆盖率 ${s.required ? percent(s.coverage) : '无可比条件'}　用例通过率 ${s.covered ? percent(s.accuracy) : '无完整作答'}</summary>
    <p>${e(s.required)} 组可比条件，完整作答 ${e(s.covered)} 组，明确相符 ${e(s.passed)} 组。
    条件相符 ${e(s.conditional)} 组，待核 ${e(s.unanswered)} 组，不符 ${e(s.mismatch)} 组。另有 ${e(s.excluded)} 组因原件分歧或缺少对照未计入。</p>
    <p>同条件合并。覆盖率按完整作答占可比条件的比例计算。用例通过率只计完整作答中所有分项与约束都明确相符的组，条件相符保留待核。历史回放不计入 Agent 能力总分。</p>
  </details>`;
}
