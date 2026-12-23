import {
  U,
  act,
  btn,
  date,
  esc,
  form,
  ic,
  label,
  modal,
  navigate,
  op,
  opts,
  pill,
  roleNames,
  submit,
  tip,
} from './ui.js';

const paths = {
  author: {
    label: '使用 Agent',
    goal: '从项目输入到一份可复核的交付件',
    icon: 'layout',
    steps: [
      ['确认交付范围', '在 Agent 定义里核对项目目标、业务问题和验收要求。', 'agent', '查看定义'],
      [
        '导入本次资料',
        '选择业务输入，确认版本、范围、字段及单位。不要混入用于验收的原件。',
        'docs',
        '导入资料',
      ],
      [
        '检查计算和判断',
        '对话提出要求，在参数表里核对输入。试算或运行工具后，先看影响再应用修改。',
        'work',
        '打开工作台',
      ],
      [
        '核对交付稿',
        '从页面要素反查原文、版本和计算过程。补齐待核项，必要时请开发者澄清。',
        'trace',
        '追溯要素',
      ],
      [
        '提交审核',
        '导出工作稿和证据清单，交给审核人独立验收。根据扣分原因修订后重测。',
        'exports',
        '导出工作稿',
      ],
    ],
  },
  expert: {
    label: '开发 Agent',
    goal: '从历史案例到可复用的函数定义',
    icon: 'graph',
    steps: [
      [
        '准备候选',
        '在受控环境导入历史输入和交付件，留出验收案例。将学习候选导入工作区，逐份核对证据。',
        'knowledge',
        '查阅知识',
      ],
      [
        '核对本体',
        '从业务问题回看对象类型、链接类型、函数和操作类型，核对决策的输入、判断依据与影响。',
        'graph',
        '查看图谱',
      ],
      [
        '记录确认意见',
        '用专家身份记录核对结果。有疑点时注明对象、冲突和缺失信息，先补证。',
        'agent',
        '核对定义',
      ],
      [
        '进行 DORA 访谈',
        '围绕一个判断，问清决策、对象、规则和操作。核实原文，补充反例，确认适用边界。',
        'dora',
        '打开访谈',
      ],
      [
        '提交独立评审',
        '请另一位审核人选择函数版本。项目采用后重新核对定义，在留出案例上回放。',
        'agent',
        '检查选版',
      ],
    ],
  },
  reviewer: {
    label: '独立审核',
    goal: '分别验证函数逻辑与最终交付',
    icon: 'score',
    steps: [
      [
        '复核候选与依据',
        '查看专家意见、定义范围和未决问题。候选本体需经过独立回放及发布流程。',
        'agent',
        '查阅确认',
      ],
      [
        '审核访谈',
        '核对依据、反例和脱敏状态。退回补充或发布函数定义。不可审批自己提交的访谈。',
        'dora',
        '查看提案',
      ],
      [
        '明确采用版本',
        '发布和项目采用分开进行。采用后重生成工作稿，重新检查旧项目适用范围。',
        'work',
        '查看工作稿',
      ],
      [
        '验收并回传',
        '导入独立对照，分别检查交付件和本体。将要素问题交给使用者，将定义和判断问题交给开发者。',
        'report',
        '双轨评测',
      ],
    ],
  },
};

function journey(tab) {
  const role = U.s.role;
  const key = Object.hasOwn(paths, tab) ? tab : role in paths ? role : 'author';
  const path = paths[key];
  modal(
    '使用指南',
    `<section class="journey">
    <nav>${Object.entries(paths)
      .map(
        ([k, v]) =>
          `<button data-act="pathTab" data-arg="${k}" aria-pressed="${key === k}">${ic(v.icon, 17)} ${v.label}</button>`
      )
      .join('')}</nav>
    <header><h3>${path.goal}</h3>${pill('当前身份 · ' + roleNames[role], 'blue')}</header>
    <ol>${path.steps
      .map(
        ([name, text, route, action], i) =>
          `<li><span>${String(i + 1).padStart(2, '0')}</span><div><b>${name}</b><p>${text}</p></div>
      ${btn('journeyGo', action, 'next', 'slim link', route)}</li>`
      )
      .join('')}</ol>
    ${
      role === key
        ? tip(
            U.s.demo
              ? '当前是合成演练。流程可体验，记录不作为正式发布或客户验收。'
              : '流程使用个人工作区权限，重要操作保留记录。'
          )
        : `<div class="journey-role"><span>${esc(path.label)}通常使用“${esc(roleNames[key])}”身份。查看指南不会更改权限。</span>${U.info.demoUser ? btn('switch', '切换演示身份', 'swap', 'slim', key) : btn('account', '查看账户', 'user', 'slim')}</div>`
    }
    </section>`,
    'wide'
  );
}

const labels = { pending: '尚未核对', confirmed: '已确认', changes: '需补充', outdated: '定义已变化' };
const badge = (key) => pill(labels[key], key === 'confirmed' ? 'green' : key === 'pending' ? '' : 'amber');
export function reviewCard() {
  const review = U.s.definitionReview;
  if (!review) return '';
  const can = U.s.role === 'expert';
  return `<section class="card definition-review">
    <h2>${ic('check', 18)}本体确认 ${badge(review.status)}</h2>
    <p>${
      review.status === 'outdated'
        ? '本体或函数定义已更新，请重新核对。'
        : '核对业务问题、结构与决策依据。确认只作用于当前项目。'
    }</p>
    <div class="pushrow"><small>${review.count} 条核对记录</small>
    ${can || U.s.role === 'reviewer' ? btn('confirmDefinition', can ? '核对当前版本' : '查看记录', 'next', 'slim') : btn('pathTab', '了解流程', 'next', 'link slim', 'expert')}</div>
  </section>`;
}
function reviewDialog() {
  const data = U.s.definitionReview;
  const rows = [...(data.records || [])].reverse();
  const history = rows
    .map(
      (row) => `<article class="definition-record">
    <div class="inline">${badge(row.status)}<strong>${esc(row.by)}</strong><small>r${row.rev} · ${date(row.time)}</small>
    ${row.simulation_only ? pill('演练', 'amber') : ''}</div>
    <p class="prose">${esc(row.note)}</p><small>版本摘要 ${esc(row.digest.slice(0, 12))} · 核对 ${row.items.length} 项</small></article>`
    )
    .join('');
  const review = U.s.role === 'expert';
  modal(
    '本体确认',
    `<div class="definition-content">
    <div class="pushrow">${badge(data.status)}<small>当前版本摘要 ${esc(data.digest.slice(0, 12))}</small></div>
    ${tip('意见绑定当前业务问题、本体和函数定义。确认不会发布版本或改变交付结果。')}
    ${
      review
        ? `<form class="vform" data-form="definitionReview">
      <div class="definition-checklist">${Object.entries(data.items)
        .map(
          ([key, name]) => `<label class="check"><input name="${key}" type="checkbox">${esc(name)}</label>`
        )
        .join('')}</div>
      ${label('核对结论', `<select name="status">${opts([['changes', '需补充'], ...(!U.s.issues?.length ? [['confirmed', '确认当前定义']] : [])])}</select>`)}
      ${label('核对意见', '<textarea name="note" rows="3" required maxlength="1200" placeholder="说明适用范围、核对过的反例或尚待补充的依据"></textarea>')}
      <div class="actions end">${btn('journeyGo', '查看本体', 'graph', 'plain', 'graph')}${submit('保存核对记录')}</div>
    </form>`
        : ''
    }
    ${history ? '<h3>历次核对</h3>' + history : review ? '' : '<p>尚无核对记录。请开发者使用专家身份核对。</p>'}
  </div>`
  );
}
act({
  journey: () => journey(''),
  pathTab: journey,
  journeyGo: (target) => (['exports', 'docs'].includes(target) ? U.handlers[target]() : navigate(target)),
  confirmDefinition: reviewDialog,
});
form({
  definitionReview: (f) => {
    const review = U.s.definitionReview;
    return op(
      {
        kind: 'definitionReview',
        digest: review.digest,
        status: f.status,
        note: f.note,
        items: Object.keys(review.items).filter((key) => f[key]),
      },
      '核对记录已保存'
    );
  },
});
