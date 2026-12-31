import { reviewWords } from './harness-review.js';
import { accessButton } from './harness.js';
import { caseInbox } from './case-inbox.js';
import {
  B,
  e,
  btn,
  small,
  handlers,
  forms,
  role,
  modal,
  check,
  form,
  date,
  update,
  canEdit,
  notice,
  line,
} from './build-base.js';

export function agentLabel(a) {
  const text = a.runtime ? '独立 Agent · dsh Flash' : a.mode === 'grow' ? '旧版流程' : '预置组件';
  return `<span class="ar-runtime">${text}</span>`;
}

export function runtimeButton(s) {
  if (s.mode !== 'grow' || role() !== 'developer') return '';
  const count = (s.feedbackInbox?.length || 0) + (s.suggestionInbox?.length || 0) + (s.caseInbox?.length || 0);
  return btn('runtime', '运行与反馈' + (count ? ' · ' + count : ''), 'play', 'slim plain');
}

export function exportsFor(a) {
  if (!a.runtime || role() !== 'developer') return '';
  const key = '|' + a.id + '|' + a.version;
  return `<div class="actions ar-exports">${small('file', '下载运行包', 'agentZip' + key, 'download')}${small('file', '定义 JSON', 'agentJson' + key, 'file')}</div>`;
}

const reasons = {
  delivery: '交付内容或版式',
  ontology: '对象与关系',
  function: '规则与判断逻辑',
  data: '取数与单位',
  tool: '外部工具',
  test: '验收口径',
};
function inbox(s) {
  const rows = s.feedbackInbox || [];
  const suggestions = s.suggestionInbox || [];
  const proposed = suggestions.map((r) => `<article class="hr-inbox">
    <small>${e(r.version)} · ${date(r.time)} · 仅共享已选说明</small>
    ${canEdit() ? `<form data-form="hDecide">
      <input type="hidden" name="key" value="${e(r.id)}">
      ${reviewWords(r,r.canMerge)}
      ${!r.canMerge ? notice('原定义已变化、缺失或有其他修改待确认。请核对本版定义后手动处理。','amber') : ''}
      ${check('confirm','我已核对本版定义与建议适用范围。')}
      <div class="actions footer"><button type="submit" class="btn" value="dismiss">不采纳</button>
      ${r.canMerge ? '<button type="submit" class="btn primary" value="merge">确认合入草稿</button>' : ''}</div>
    </form>` : reviewWords(r,false)}</article>`).join('');
  return `<div class="ar-inbox">
    ${caseInbox(s)}
    ${suggestions.length ? `<div class="pushrow"><h3>对话修改建议 · ${suggestions.length}</h3>
      ${s.status === 'published' ? btn('fork','创建下一版','add') : ''}</div>
      <p>只修改开发草稿。已发布版本和存量项目不受影响。</p>${proposed}` : ''}
    <div class="pushrow"><h3>使用反馈 · ${rows.length}</h3>
      ${s.status === 'published' && rows.length ? btn('fork', '创建下一版', 'add') : ''}</div>
    <p>${rows.length ? '收取后进入试做稿的问题清单。请在草稿中复现、修订并复核，已发布版本保持不变。' : '暂无待收取的反馈。用户可从工作台的交付评测里提交问题。'}</p>
    ${rows.map((f) => line('chat', 'v' + f.version + ' · ' + (reasons[f.category] || '使用反馈') + (f.page ? ' · 第 ' + f.page + ' 页' : '') + ' · ' + date(f.submitted) + ' · ' + (f.decisions?.map(k=>s.items['decision-'+k]?.title||k).join('、') || '未关联决策'), f.message, canEdit() ? small('takeFeedback', '纳入草稿', f.id, 'add') : '')).join('')}
  </div>`;
}

function runtime() {
  const s = B.s;
  let controls = '';
  if (!s.runtime) {
    controls =
      notice('这份草稿使用旧版流程。已经发布的版本和使用项目不受切换影响。', 'amber') +
      (canEdit()
        ? form(
            'switchAgent',
            check('confirm', '保留已有知识，切换后重新确认定义、试做和验收。'),
            '切换到独立 Agent',
          )
        : '');
  } else if (s.status === 'published') {
    controls = exportsFor(s);
  } else if (s.gates.canExportTrial) {
    controls =
      notice(
        s.simulationOnly
          ? '含模拟答复，仅供试做，无法发布。外部运行时需显式指定 --trial。'
          : '使用当前草稿，可能包含尚待访谈或核对的内容。外部运行时需指定 --trial。试做不会代替发布检查。',
      ) +
      `<div class="actions">${s.canTryProject ? btn('useTrial', '在工作台试用', 'layout') : ''}${btn('file', '下载试做运行包', 'download', 'primary', 'trialZip')}${btn('file', '定义 JSON', 'file', '', 'trialJson')}</div>`;
  } else if (canEdit()) {
    controls = notice('学习得到可运行的候选后，即可下载试做包。') +
      btn('runtimeGo', '查看资料与定义', 'arrow', 'tint');
  } else controls = notice('当前版本正在评审。发布后可下载定版运行包。');
  modal(
    '运行与反馈',
    `<div class="ar-runtime-panel">
    <h3>${e(s.name)} · v${e(s.version)}</h3>
    <p>${s.runtime ? '本版可在 Studio 或独立宿主中运行。运行包包含定义、执行代码和说明。外部宿主需提供运行环境、模型以及项目输入。请在团队授权范围内使用。' : '旧版流程依赖 Studio。'}</p>
    ${controls}${accessButton(s)}${inbox(s)}
  </div>`,
  );
}

handlers({
  runtime,
  runtimeGo: () => B.go(Math.min(B.s.gates.step, 2)),
  takeFeedback: (key) => update('takeFeedback', { key }, () => B.go(3)),
});
forms({
  hDecide: (data, f, button) => update('decideSuggestion', {
    key:data.key, body:data.body, confirmed:!!data.confirm, outcome:button.value
  }),
  switchAgent: (data) => update('useAgentRuntime', { confirm: !!data.confirm }, () => B.go(2)),
});
