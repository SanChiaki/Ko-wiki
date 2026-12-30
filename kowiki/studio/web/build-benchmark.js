// Historical replay is available before author sign-off. It never grants a release.
import {
  B, e, btn, small, date, check, form, forms, handlers, modal, notice, progress,
  space, canEdit, fetchData, update, select, link, line,
} from './build-base.js';
import { address } from './decision-review.js';
import { sourceBadge } from './ui.js';
import { replayCard, replayRates, scorecard } from './capability.js';
import { talkButton } from './talk.js';
import { auditTitle, comparisonPanel, reflectionPanel, registerAssessment } from './assessment.js';

const status = {
  match: '值相符', mismatch: '值不符', unknown: '待核', conflict: '历史分歧',
  conditionalMatch: '条件相符', conditionalMismatch: '条件不符',
};
const tag = (key, text = status[key]) => `<span class="bk-tag bk-${e(key)}">${e(text)}</span>`;
const tracks = [['history', '历史结果'], ['constraints', '客观约束']];
const decisions = () => Object.values(space().items).filter(row => row.kind === 'decision');
const records = () => space().decisionReports || [];

export function assessmentOverview() {
  const s = space();
  const latest = s.replayOverview && records().find(r => r.id === s.replayOverview.id);
  if (!latest) return scorecard(s.scorecard, s.gates.validation && s.validation);
  return replayCard(latest, s.replayOverview.prior, s.scorecard,
    small('benchmarkReport', '查看原件与对照', latest.id, 'eye'));
}

function counts(r) {
  return `<div class="bk-stats">${tracks.map(([k, label]) => {
    const values = r.summary[k];
    return `<div><b>${label} · ${values.total}</b>${Object.keys(status).filter(s => values[s]).map(s =>
      tag(s, status[s] + ' ' + values[s])).join('')}${values.total ? '' : '<small>没有可核对项</small>'}</div>`;
  }).join('')}</div>${replayRates(r.scopeMetrics)}`;
}

export function benchmarkPanel() {
  const s = space();
  if (!s.runtime || !s.growth?.version || !decisions().length) return '';
  const list = records().slice().reverse();
  return `<section class="card pad bk-panel">
    <div class="headrow"><h2>决策评测</h2>${canEdit() ? btn('benchmarkAsk','回放决策','play','primary') : ''}</div>
    <p>从历史交付件提取案例，单独用项目输入试答。对照历史结果，再检查明示总量和上下限。</p>
    ${list.length ? list.slice(0, 4).map(record).join('') : '<small>可以在访谈完成前回放。结果供开发者核查，不计入独立验收。</small>'}
    ${list.length > 4 ? `<details><summary>更早的回放 · ${list.length - 4}</summary>${list.slice(4).map(record).join('')}</details>` : ''}
    </section>`;
}
function record(r) {
  return line('score', r.element || r.name, [r.case, date(r.time), r.by, r.current && auditTitle(r)].filter(Boolean).join(' · '),
    r.current ? small('benchmarkReport', '查看评测', r.id, 'eye') : '<small>版本已变更</small>',
    r.current ? 'blue' : 'amber') + (r.current ? counts(r) : '');
}
function ask(choice) {
  const keys = decisions().flatMap(v => [
    [JSON.stringify([v.key, '']), v.title + ' · 全部结果'],
    ...(v.review?.elements || []).filter(a => a.results?.length).map(a =>
      [JSON.stringify([v.key, a.name]), '　' + a.group + ' / ' + a.name]),
  ]);
  const cases = space().groups.filter(g => g.history && g.complete).map(g => [g.case, g.case]);
  modal('回放决策', form('benchmark', select('selection', '决策或单项要素', keys, choice || keys[0]?.[0]) +
    select('case', '历史项目', cases) +
    notice('仅将场景条件、决策定义和对应输入用于试答。历史结果和规则引文留在评测侧。相同请求可复用已核对的回执。') +
    check('authorized', '允许本机 dsh Flash 读取这组历史资料、适用的通用资料及已确认纪要。回放后自动复盘，提出需要专家判断的问题。全部待核时可再补查一轮。'),
    '开始回放'), 'small-dialog');
}
function sourceDoc(r, ref) {
  const doc = space().docs[space().growth.references?.[ref]];
  const src = r.sources[ref];
  if (!doc || !src?.sha256 || doc.sha !== src.sha256) return null;
  if (src.role === 'history' && (doc.use !== 'pastOut' || doc.case !== r.case)) return null;
  return {...doc, sourceTag:r.sourceTags?.[ref] ?? doc.sourceTag};
}
function originals(r) {
  return Object.entries(r.sources).filter(([, src]) => src.role === 'history').map(([ref, src]) => {
    const doc = sourceDoc(r, ref);
    return `<div class="bk-info bk-original"><span class="grow">交付物原件　${sourceBadge(doc?.sourceTag)}<b>${e(src.name)}</b></span>
      ${doc ? small('file', '下载原件', 'source|' + doc.id, 'download') : '<small>本次回放的原件版本不可用</small>'}</div>`;
  }).join('');
}
function cite(r, source) {
  const split = source.indexOf('/');
  const ref = source.slice(0, split), where = address(source.slice(split + 1));
  const doc = sourceDoc(r, ref);
  const label = [r.sources[ref]?.name, where].filter(Boolean).join(' · ');
  return doc ? sourceBadge(doc.sourceTag) + link('map-source', label, JSON.stringify([doc.id, where, source.slice(split + 1)]), 'file') : e(label);
}
const show = (v) => v == null ? '未给出' : e(v);
function example(r, row, i) {
  const answer = r.answers[row.scope];
  const name = k => e(r.outputs[k].label);
  // Explain model output ids in prose only. Keep the original quotes and query text intact.
  const explain = text => String(text || '').split(/(\b[A-Za-z][\w-]*\b)/).map((part, index) => {
    if (!(index % 2)) return e(part);
    if (Object.hasOwn(r.outputs, part)) return `<abbr title="${e(part)}">${name(part)}</abbr>`;
    const n = answer.used.indexOf(part);
    return n < 0 ? e(part) : `<abbr title="${e(r.evidence.queries[part].purpose)}">查询 ${n + 1}</abbr>`;
  }).join('');
  const value = (k, v) => show(v) + (v == null ? '' : e(r.outputs[k].unit));
  const history = row.expected.map(v => `<tr><td>${name(v.key)}</td>
    <td><b>${value(v.key, v.value)}</b><small>${e(v.quote)}</small></td>
    <td><b>${value(v.key, v.actual.value)}</b><small>${explain(v.actual.condition)}</small></td><td>${tag(v.status)}</td></tr>`).join('');
  const checks = row.constraints.map(v => `<tr><td>${v.terms.map(name).join(' ＋ ')}</td>
    <td><b>${{sum:'合计',atMost:'至多',atLeast:'至少'}[v.op]} ${value(v.terms[0], v.value)}</b>
      <small>${e(v.quote)}</small>${v.source !== row.source ? cite(r,v.source) : ''}</td>
    <td><b>${value(v.terms[0], v.actual)}</b><small>${explain(v.why)}</small></td><td>${tag(v.status)}</td></tr>`).join('');
  const table = (label, rows) => `<tr class="bk-divider"><th colspan="4">${label}</th></tr>${rows || '<tr><td colspan="4">未找到可独立核对的原文。</td></tr>'}`;
  const fields = Object.entries(answer.values).map(([k, v]) =>
    `<div><b>${name(k)}</b>　${value(k, v.value)}　${e({unknown:'待核',conditional:'条件测算',fact:'试答值'}[v.status])}
      <small>${explain(v.condition)}</small></div>`).join('');
  const caveats = Object.entries(answer.values).filter(([k, v]) =>
    v.status !== 'fact' && !row.expected.some(item => item.key === k));
  return `<details class="bk-case" ${!i ? 'open' : ''}><summary>${e(address(row.source.split('/').slice(1).join('/')))}
    <b>${e(row.title)}</b>${row.expected.map(v => tag(v.status, r.outputs[v.key].label + ' · ' + status[v.status])).join('')}</summary>
    <div class="bk-info">${cite(r, row.source)}<span>试答 ${e(row.scope)} · 同条件共用结果</span></div>
    ${caveats.length ? `<div class="bk-caveats">${caveats.map(([k, v]) =>
      `<div><b>${name(k)} · ${v.status === 'unknown' ? '待核' : '有前提'}</b>　${explain(v.condition)}</div>`).join('')}</div>` : ''}
    <table><thead><tr><th>核对项</th><th>原件依据</th><th>Agent 试答与说明</th><th>核对结果</th></tr></thead>
      <tbody>${table('历史结果', history)}${table('客观约束', checks)}</tbody></table>
    <p>${explain(answer.reason)}</p>
    <details class="bench-proof"><summary>原文、试答及输入查询</summary><blockquote>${e(row.block)}</blockquote>${fields}
      ${answer.used.map((k, n) => {
        const q = r.evidence.queries[k];
        const tables = Object.entries(q.reads || {}).map(([table, cols]) => {
          const t = r.evidence.tables[table];
          return `<div>${e(r.inputs[t.ref]?.name)} · ${e(t.sheet)} · ${e(cols.join('、'))} 列</div>`;
        }).join('');
        const rows = q.shown == null ? `${q.count} 行` : `取回 ${q.count} 行 · 试答看到 ${q.shown} 行`;
        return `<details><summary>查询 ${n + 1} · ${e(q.purpose)} · ${rows}${q.complete ? '' : ' · 有截断'}</summary>${tables}
          ${q.count > q.rows.length ? `<small>以下节选前 ${q.rows.length} 行，可按查询复核。</small>` : ''}
          <pre>${e([q.sql || JSON.stringify(q.source), q.columns.join('　'), ...q.rows.map(row => row.join('　'))].join('\n'))}</pre></details>`;
      }).join('')}</details></details>`;
}
export async function openReport(key) {
  const item = records().find(v => v.id === key);
  const [r, audit, comparison, extra, sources] = await Promise.all([
    fetchData('decisionReport', { key }),
    item.reflection?.state === 'ready' ? fetchData('decisionInvestigation',{key}) : null,
    item.previous ? fetchData('decisionComparison',{key}) : null,
    item.hasSupplement ? fetchData('decisionSupplement',{key}) : null,
    item.proposal?.status === 'pending'
      ? fetchData('decisionProposalSources',{key, proposal:item.proposal.id}) : null,
  ]);
  r.sourceTags=item.sourceTags;
  if(extra)extra.sourceTags=item.sourceTags;
  if(comparison?.prior)comparison.prior.sourceTags=records().find(v=>v.id===item.previous)?.sourceTags;
  const inputs = Object.entries(r.inputs).map(([ref,v]) => `<div>${sourceBadge(sourceDoc(r,ref)?.sourceTag)}${e(v.name)}<small>${e(Object.entries(r.evidence.tables)
    .filter(([, t]) => t.ref === ref).map(([id,t]) => id + ' · ' + t.sheet).join('　'))}</small></div>`).join('');
  modal('决策评测 · ' + (r.element || r.name), `<div class="bk-report">
    <div class="bk-info"><b>${e(r.case)}　·　${r.summary.cases} 个案例　·　${r.summary.scopes} 组条件</b>
      <div class="actions">${item.current ? talkButton('report', '和 DSH 谈这条差异', key, 'small') : ''}${small('map-show','定位决策', JSON.stringify([r.decision, r.element]), 'graph')}${canEdit() ? small('benchmarkAsk','再次回放', JSON.stringify([r.decision, r.element]),'refresh') : ''}</div></div>
    ${originals(r)}
    ${comparison ? comparisonPanel(item,comparison,counts,example,r) : counts(r)}
    ${extra ? `<section class="ar-wrap ar-supplement"><h3>Agent 自主补查</h3>
      <p>首轮各项都待核。Agent 只用当前输入和首轮取证补查一次，未看到历史答案。首轮结果保留在逐项核对中。</p>
      <p>${e(extra.supplement.reason)}</p>
      ${extra.supplement.completed ? counts(extra) + `<details><summary>逐项查看补查结果</summary>
        ${extra.cases.map(v => example(extra, v, 1)).join('')}</details>` : notice('本轮未取得新的有效证据。','amber')}
    </section>` : item.supplementError ? notice(item.supplementError,'amber') +
       (canEdit() ? small('auditSupplement', '重试补查',key,'refresh') : '') : ''}
    ${reflectionPanel(item,r,audit,sources)}
    <h3>逐项核对</h3><p>值相符只表示本项取值与原件或约束一致。请同时核对试答的前提和未确认事项。${e(r.scope)}</p>
    ${r.summary.history.conflict ? notice('相同标题条件下存在不同历史结果。请核查遗漏条件或原件差异，分歧单独列出。','amber') : ''}
    ${r.cases.map((v, i) => example(r, v, i)).join('')}
    ${r.gaps.length ? `<details class="bk-notes" ${!r.cases.length ? 'open' : ''}><summary>原件覆盖与待核项 · ${r.gaps.length}</summary>
      ${r.gaps.map(t => `<p>${e(t)}</p>`).join('')}</details>` : ''}
    <details class="bk-notes"><summary>本次试答的输入与版本</summary>${inputs}
      <small>Agent　${e(r.agent)}<br>基准　${e(r.baseline)}</small></details></div>`, 'bk-dialog');
}

registerAssessment(openReport);
handlers({ benchmarkAsk: ask, benchmarkReport: openReport });
forms({ benchmark: data => {
  progress('正在提取原文、隔离试答并复盘证据与分歧…');
  const [decision, element] = JSON.parse(data.selection);
  return update('decisionBenchmark', {decision, element, case: data.case, authorized: data.authorized}, async () => {
    const item = records().findLast(r => r.current && r.case === data.case && r.decision === decision && r.element === element);
    await B.go(B.step, true);
    if (item) await openReport(item.id);
  });
}});
