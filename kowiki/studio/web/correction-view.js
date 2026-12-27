/* Review a server-issued paired replay. Never calculate outcomes in the browser. */
import {
  area, canEdit, check, e, form, forms, handlers, hidden, input,
  modal, notice, pill, primary, select, small, space, update,
} from './build-base.js';

const outcomes = {
  fixed: '已修正', maintained: '保持正确', regressed: '发生退化',
  missed: '仍未命中', invalid: '输出无效',
};
const states = { fact: '有依据', conditional: '有条件', unknown: '待补证', outside: '不适用' };
const display = value => value === null ? '空值' : JSON.stringify(value);
const title = key => key === 'corrections' ? '首次访谈' : key === 'followUpCorrections' ? '试做后补访' : '主动访谈';
const stamp = record => e(record.by) + ' · ' + e(record.time);
const observation = answer => answer.error
  ? e(answer.error)
  : e([states[answer.status], display(answer.value)].join(' · ')) +
    (answer.reason ? '<details><summary>判断依据</summary><p>' + e(answer.reason) + '</p></details>' : '');

function caseView(row) {
  return `<article class="growth-talk">
    <b>${e(outcomes[row.outcome])}</b>
    <p>输入　${e(Object.entries(row.input).map(([k,v]) => k + ' = ' + display(v)).join('，'))}</p>
    <div>预期　${observation(row.expected)}</div>
    <div>修订前　${observation(row.before)}</div>
    <div>修订后　${observation(row.after)}</div></article>`;
}
function roundView(key, data, editable) {
  const s = data.summary, amendment = space().caseReviews?.[key];
  return `<h3>${title(key)} · ${s ? e(s.total) + ' 条对照' : '待复测'}</h3>
    ${data.contract.simulated ? notice('模拟访谈，仅供演练。', 'amber') : ''}
    ${data.contract.trialOnly ? notice('仅限本轮试验，不能正式签认或发布。', 'amber') : ''}
    ${s ? '<p>' + Object.entries(outcomes).map(([k,v]) => v + ' ' + e(s[k])).join('　') + '　待补题 ' + e(s.pending) + '</p>' : ''}
    ${amendment ? '<p>预期更正　' + stamp(amendment) + '　' + e(amendment.why) + '</p>' : ''}
    ${data.contract.rules.map((r,i) => `<details><summary>${e(r.decision)} · ${e(r.pending || r.rule)}</summary>
      ${r.pending ? notice(r.pending, 'amber') : `<p>答复原句　${e(r.basis)}</p>
        <p>适用范围　${e(r.scope)}</p><p>结果字段　${e(r.result)}</p>`}
      ${data.rows.filter(row => row.rule === i).map(caseView).join('')}</details>`).join('')}
    ${editable ? small('changeCase', '更正用例预期或补题', key, 'edit') : ''}`;
}

export function correctionPanel(s) {
  const r = s.correctionChecks;
  if (!r) return '';
  const editable = canEdit() && !s.growth.next;
  return `<section class="card pad growth" data-panel="corrections" style="overflow-wrap:anywhere">
    <div class="headrow"><h2>访谈修订复测</h2>
      ${pill(!r.current ? '待复测' : r.review ? '已核对' : r.passed ? '待核对预期' : '未通过',
        r.current && r.review ? 'green' : 'amber')}</div>
    <p>复测题由同一批答复拟定。请对照原话检查预期，另用未参与学习的项目验收。</p>
    ${r.blockers.map(t => notice(t,'amber')).join('')}
    ${!r.current && r.id ? notice('下列结果属于上次复测，定义或预期已经变化。') : ''}
    ${Object.entries(r.rounds).map(([key, round]) => roundView(key, round, editable && r.current)).join('')}
    ${r.current && r.review ? '<p>复核记录　' + stamp(r.review) + '　' + e(r.review.why) + '</p>' : ''}
    ${editable ? '<div class="actions">' +
        (s.canStudyWithDsh ? small('repeatCases','按当前定义复测','','refresh') : notice('请先为团队启用模型回放。','amber')) +
        (r.current && r.passed && !r.review ? primary('confirmCases','核实原答与复测预期','','check') : '') +
        '</div>' : ''}</section>`;
}

handlers({
  repeatCases: () => modal('复测访谈修订', form('retestCorrections',
    check('authorized', '允许 dsh Flash 对已合入的纪要拟题，读取两版判断定义和合成输入。相同请求沿用已核实的记录。'), '开始复测')),
  confirmCases: () => modal('逐项核对复测', form('reviewCorrections',
    hidden('report', space().correctionChecks.id) +
    area('why','核实依据','','说明核对过的条件和范围',3,'required maxlength="800"') +
    check('confirmed','已对照答复原话，核实每条规则、适用范围、预期及前后结果。'), '确认复核')),
  changeCase: key => {
    const r = space().correctionChecks, rules = r.rounds[key].contract.rules;
    const body = rules.map((rule,i) => {
      if (rule.pending) return notice(rule.pending, 'amber') +
        area('pending-' + i,'补充完整规则与单变量用例（JSON）',JSON.stringify(rule,null,2),'',6);
      return '<h3>' + e(rule.rule) + '</h3>' + rule.examples.map((v,j) =>
        '<p>' + e(display(v.input)) + '</p><div class="field-row">' +
        select('status-' + i + '-' + j,'预期状态',Object.entries(states),v.status) +
        input('value-' + i + '-' + j,'预期值（JSON）',JSON.stringify(v.value),'空值填 null，文字加双引号') + '</div>').join('');
    }).join('');
    modal('更正用例预期 · ' + title(key), form('amendCorrections',
      hidden('round',key) + hidden('report',r.id) +
      notice('原题和历史结果会保留。请依据原话修正，不能删除未通过的输入。修改后需重新复测。') +
      body + area('why','更正依据','','按专家确认的条件说明差异',3,'required maxlength="800"') +
      check('confirmed','已核实原答支持此更正。'), '保存更正'), 'wide-dialog');
  },
});
forms({
  retestCorrections: data => update('retestCorrections', data),
  reviewCorrections: data => update('reviewCorrections', data),
  amendCorrections: data => {
    const { round, report, why, confirmed } = data;
    const rules = space().correctionChecks.rounds[round].contract.rules.map((r,i) =>
      r.pending ? JSON.parse(data['pending-' + i]) : { ...r, examples: r.examples.map((v,j) => ({
        ...v, status: data['status-' + i + '-' + j], value: JSON.parse(data['value-' + i + '-' + j]),
      })) });
    return update('amendCorrections', {round,report,why,confirmed,rules});
  },
});
