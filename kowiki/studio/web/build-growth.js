import {
  B,
  e,
  btn,
  ic,
  pill,
  primary,
  small,
  link,
  notice,
  form,
  input,
  area,
  check,
  select,
  hidden,
  modal,
  close,
  space,
  expert,
  handlers,
  forms,
  progress,
  current,
  fetchData,
  watch,
  send,
  update,
  toast,
} from './build-base.js';
import { documentRow } from './build-study.js';
import { capabilityInfo } from './requirements.js';
import { toGraph } from './build-graph.js';

const stages = ['定义任务', '学习与试做', '验证能力', '发布版本'];
const landing = [0, 1, 4, 5];
const phase = (i) => [0, 1, 1, 1, 2, 3, 4][i];
const dimensions = { D: '决定什么', O: '核对哪些依据', R: '条件与例外', A: '影响和操作' };
const versions = {
  initial: '从初稿归纳',
  contrasted: '补入反例后',
  revised: '访谈后候选',
  reviewed: '补访后候选',
};

export function modePicker() {
  const idx = B.index;
  if (!idx.growthTeams?.length) return '';
  const options = [['grow', '从零学习 · dsh Flash']];
  if (idx.offerings.length) options.push(['component', '使用现有组件']);
  return (
    select('mode', '构建方式', options) + `<small>已开通模型的团队　${e(idx.growthTeams.join('、'))}</small>`
  );
}

export function growthPicker() {
  const active = phase(B.step),
    done = phase(space().gates.done);
  return `<button class="step-trigger" data-current="${B.step}" data-act="growthStages" aria-haspopup="dialog" aria-label="构建步骤，当前${stages[active]}，已完成 ${done} / 4 步">
  <span class="step-caption"><small>0${active + 1}</small><b>${stages[active]}</b>${ic('down', 15)}</span>
  <span class="mini-steps growth-dots" aria-hidden="true">${stages.map((_, i) => `<i class="${i < done ? 'done' : i === done ? 'now' : ''} ${i === active ? 'picked' : ''}"></i>`).join('')}</span></button>`;
}

export function growthStages() {
  const s = space(),
    g = s.gates,
    done = phase(g.done);
  const intro = [
    '说明交付给谁、需要什么结果。',
    '用历史材料试做，找出分歧后再请专家判断。',
    '换一组独立输入，由验收人分别检查交付与函数逻辑。',
    '审核本版定义、适用范围与证据后开放给团队。',
  ];
  modal(
    '构建步骤',
    `<div class="step-progress"><strong>已完成 ${done} / 4 步</strong>${link('gates', '发布条件')}</div><nav class="steps">${stages
      .map(
        (
          v,
          i
        ) => `<button class="step ${i < done ? 'done' : ''}" data-act="step" data-arg="${landing[i]}" aria-current="${phase(B.step) === i ? 'step' : 'false'}">
  <span class="step-no">${i < done ? ic('check', 15) : '0' + (i + 1)}</span><span><b>${v}</b><small>${e(i === done ? g.steps[g.step].missing[0] || intro[i] : intro[i])}</small></span>${pill(i < done ? '已完成' : i === done ? '待处理' : '未开始', i < done ? 'green' : i === done ? 'blue' : 'gray')}</button>`
      )
      .join('')}</nav>
  ${s.connector ? `<div class="actions footer">${small('step', '学习记录', 1, 'book')}${!s.growth?.next ? small('growthMap', '本体图谱', '', 'graph') : ''}${s.attempts.length ? small('step', '试做稿', 3, 'ppt') : ''}</div>` : ''}`,
    'small-dialog'
  );
}

export function growthContract() {
  const s = space(),
    c = s.contract;
  const editable = expert() && !s.growth;
  return `<section class="card pad growth"><div class="headrow"><h2>需要交付什么？</h2>${pill(s.growth ? '学习已启动' : '零项预置业务定义', 'blue')}</div>
 <p>给出交付目标。系统会读历史输入与成品，先尝试回答，再从差异里找出需要稳定区分的对象与判断。</p>
 ${
   editable
     ? form(
         'contract',
         area(
           'deliver',
           '交付目标',
           c.deliver,
           '写清输入、接收人和要交付的结果',
           4,
           'required maxlength="800"'
         ) +
           `<details><summary>补充使用范围和验收要求</summary>${input('users', '使用者', c.users, '业务评审人', 'maxlength="800"')}${area('criteria', '验收要求', c.criteria, '关键结论可追溯，缺失和冲突显式保留', 2, 'maxlength="800"')}${area('boundary', '使用边界', c.boundary, '仅生成待复核的交付稿', 2, 'maxlength="800"')}</details>`,
         '保存并添加资料'
       )
     : `<h3>${e(c.deliver || '等待填写')}</h3><p>${e(c.criteria || '')}</p><small>${e(c.boundary || '')}</small>`
 }</section>`;
}

function sources(s) {
  const add = expert() && !s.growth;
  const html = s.groups
    .map(
      (g) =>
        `<section class="growth-source"><b>${g.key.startsWith('case-') ? '历史项目 · ' + e(g.key.slice(5)) : '通用资料'}</b>${g.docs.map((k) => documentRow(s.docs[k], add)).join('')}</section>`
    )
    .join('');
  return `<div class="card pad"><div class="headrow"><h2>学习资料</h2>${pill(Object.keys(s.docs).filter((k) => s.groups.some((g) => g.docs.includes(k))).length + ' 份')}</div>
 ${!s.growth ? '<p>同一项目的输入表和交付件使用相同项目编号。产品文档、方案包和手册可以另加。独立验证材料由验收人另行保管。</p>' : ''}
 ${add ? `<div class="actions">${primary('upload', '添加历史项目', 'past', 'add')}${small('upload', '补充通用资料', 'guide', 'book')}${small('library', '团队资料库', '', 'project')}</div>` : ''}
 ${html}${s.conflicts
   .filter((c) => c.key && !c.resolution)
   .map((c) => small('editions', '说明资料版本', c.key, 'history'))
   .join('')}
 ${s.growth && expert() && !Object.keys(s.changes || {}).length && !Object.keys(s.issues).length && !Object.keys(s.sessions || {}).length ? link('restartGrowth', '更换目标或学习材料', '', 'refresh') : ''}</div>`;
}

function timeline(s) {
  const g = s.growth;
  const items = g?.steps ? Object.entries(g.steps) : [];
  return `<aside class="card pad growth-status"><div class="headrow"><b>处理进度</b>${pill('dsh Flash', 'blue')}</div>
 ${items.length ? `<ol>${items.map(([key, name], i) => `<li class="${g.done.includes(key) ? 'complete' : g.next === key ? 'current' : ''}"><i>${g.done.includes(key) ? ic('check', 14) : i + 1}</i>${e(name)}</li>`).join('')}</ol>` : '<p>从历史成品提取交付要求，独立试做，再比较候选与真实结果。只有未决判断需要访谈。</p>'}
 ${
   !g?.next && g
     ? `<div class="growth-actions">${primary('growthMap', '查看本体图谱', '', 'graph')}${btn('step', s.attempts.length ? '查看试做稿' : '生成试做稿', 'ppt', '', 3)}</div>`
     : g?.waiting?.length
       ? notice('有 ' + new Set(g.waiting.map((x) => x[0])).size + ' 个判断需要回答。', 'amber')
       : expert() && s.groups.some((g) => g.key.startsWith('case-'))
         ? primary(
             'askGrowth',
             !g
               ? '开始学习与试做'
               : g.next === 'improve'
                 ? '生成补访后候选'
                 : g.next === 'distill'
                   ? '生成访谈后候选'
                   : '继续学习',
             '',
             'play'
           )
         : ''
 }
 </aside>`;
}

function decisionTitle(s, k) {
  return s.items['decision-business.' + k]?.title || k;
}
const rounds = (g) => [...(g.followUp?.sessions || []), ...(g.interview?.sessions || [])];

function sessions(s, g) {
  const sessions = rounds(g);
  if (!sessions.length) return '';
  return `<section class="card pad"><div class="headrow"><h2>需要专家说明的判断</h2>${pill(sessions.length + ' 次 DORA', 'blue')}</div>
 ${sessions
   .map((r) => {
     const answered = g.answers?.some((a) => a.decision === r.decision);
     return `<div class="growth-talk"><div class="headrow"><h3>${g.followUp?.sessions.includes(r) ? '补访 · ' : ''}${e(decisionTitle(s, r.decision))}</h3><div class="actions">${!g.next ? link('growthMap', '查看判断', 'business.' + r.decision) : ''}${answered ? small('doraGrowth', '查看问答', r.decision, 'chat') : expert() ? primary('doraGrowth', '回答问题', r.decision, 'chat') : pill('待回答', 'amber')}</div></div>
 <p>${e(r.case)}</p><small>${e(r.impact)}</small></div>`;
   })
   .join('')}</section>`;
}

function history(s, g) {
  const counts = Object.entries(g.counts || {});
  const row = (label, body, note = '') =>
    `<div class="growth-entry"><b>${e(label)}</b><p>${e(body)}</p>${note ? `<small>${e(note)}</small>` : ''}</div>`;
  const more = (label, rows) =>
    rows?.length
      ? `<details><summary>${label}<span>${rows.length}</span></summary>${rows.join('')}</details>`
      : '';
  return `<section class="card pad growth-changes"><h2>从试做到候选</h2>
 ${counts.length ? `<table><thead><tr><th>候选</th><th>对象类型</th><th>链接类型</th><th>决策</th><th>函数</th><th>操作类型</th></tr></thead><tbody>${counts.map(([v, x]) => `<tr><td>${versions[v]}</td>${['objects', 'relations', 'decisions', 'functions', 'actions'].map((k) => `<td>${k === 'functions' ? (x.functions || 0) + (x.methods || 0) : x[k]}</td>`).join('')}</tr>`).join('')}</tbody></table>` : ''}
 ${more(
   '试做复盘',
   g.followUp?.gaps?.map((r) => row(r.miss, r.cause, r.check))
 )}
 ${more(
   '访谈带来的修改',
   g.changes?.patches.map((r) => row(decisionTitle(s, r.id), r.change, r.method))
 )}
 ${more(
   '尚需核实',
   g.changes?.unresolved?.map((t) => row('待核', t))
 )}
 ${more(
   '自动识别的交付要求',
   g.tasks.map((r) => row(r.title, r.acceptance))
 )}
 ${more(
   '无本体时的首稿',
   g.attempt?.sections.map((r) => row(r.scope, r.draft))
 )}
 ${more(
   '与原件的差异',
   g.contrasts?.map((r) => row(r.sources.join(' · '), r.difference, r.next))
 )}
 ${more(
   '相似案例中的反例',
   g.families?.flatMap((f) => f.exceptions.map((v) => row(f.pattern, v)))
 )}
 ${more(
   '判断依据',
   Object.entries(g.evidence || {}).map(([key, refs]) =>
     row(decisionTitle(s, key.slice(9)), refs.map((r) => r.source + '　' + r.quote).join('　'))
   )
 )}
 </section>`;
}

function enableTools(s) {
  const pins = s.capabilityPins || {},
    offered = s.capabilityOffers || [];
  const selected = Object.keys(pins);
  const all = [...new Set([...selected, ...offered.map((c) => c.capability)])];
  if (!all.length) return '';
  return `<section class="card pad"><h3>交付成果与工具 · ${selected.length} 项已关联</h3>
 <p>企业已登记的能力可按需关联。选定版本后，每个新项目仍须按实际权限取数和复核。</p>
 ${all
   .map((key) => {
     const spec = offered.find((x) => x.capability === key),
       p = pins[key],
       c = spec?.mappings?.find((x) => x.pin === p?.pin) || spec;
     return `<details class="kw-group"><summary>${e(c?.result || p.result)}　${p ? pill(c?.pin === p.pin ? '已关联' : '需重新核对', c?.pin === p.pin ? 'green' : 'amber') : pill('未关联')}</summary>
   ${c ? capabilityInfo(c) : notice('原实现不可用，原项目仍保留已采用记录。', 'amber')}
   ${
     p
       ? `<p>${e(s.items['question-' + p.question]?.title || p.question)}　·　${e(s.items['object-' + p.object]?.title || p.object)}</p>
   <p>${e(p.reason)}</p>`
       : ''
   }
   ${expert() ? `<div class="actions">${c ? small('work-bind', '核对并关联', key, 'link') : ''}${p ? link('work-unbind', '移除关联', key) : ''}</div>` : ''}
   </details>`;
   })
   .join('')}</section>`;
}
function samples({ card, projects, total }) {
  const eligible = projects.some((p) => p.identities);
  return (
    capabilityInfo(card) +
    notice(
      eligible
        ? '在 ' +
            total +
            ' 个历史项目中，' +
            projects.length +
            ' 个项目找到唯一的工作表和所需列。新项目将按列名重新定位。'
        : '没有匹配全套字段与标识的历史输入，请核对来源或选择其他映射。',
      eligible ? 'blue' : 'amber'
    ) +
    projects
      .map(
        (p, n) => `<details ${n === 0 ? 'open' : ''}><summary>${e(p.case)} · ${p.identities} 个标识</summary>
 <p>缺少标识 ${p.missing} 行，${p.multiple} 个标识对应多行。${!card.source.many && p.multiple ? '多行标识需先消除歧义。' : ''}</p>
 <small>首个可识别标识的记录</small>${Object.entries(p.sample)
   .map(([k, v]) => '<p>' + e(v.address + '　' + k + '　' + (v.value ?? '缺失')) + '</p>')
   .join('')}</details>`
      )
      .join('')
  );
}
async function pickTool(key) {
  const s = space(),
    card = s.capabilityOffers.find((x) => x.capability === key),
    p = s.capabilityPins?.[key];
  const choices = card.mappings || [card];
  const c = choices.find((x) => x.pin === p?.pin) || choices[0];
  const sample = await fetchData('sourceOptions', { key, pin: c.pin });
  const list = (kind) => [
    ['', '请选择'],
    ...Object.values(s.items)
      .filter((x) => x.kind === kind)
      .map((x) => [x.id, x.title]),
  ];
  modal(
    '核对交付成果 · ' + c.result,
    form(
      'work-binding',
      hidden('key', key) +
        (choices.length === 1
          ? hidden('pin', c.pin)
          : select(
              'sourceVariant',
              '选择已登记的输入格式',
              choices.map((x, i) => [
                x.pin,
                i + 1 + ' · ' + x.source.sheet + ' · ' + Object.values(x.source.identity).join(' / '),
              ]),
              c.pin
            )) +
        '<div class="kw-prereq" data-samples>' +
        samples(sample) +
        '</div>' +
        select('question', '解决哪项交付要求', list('question'), p ? 'question-' + p.question : '') +
        select('object', '对应哪个对象', list('object'), p ? 'object-' + p.object : '') +
        input('why', '适用依据和边界', p?.reason || '', '哪些情况可直接使用，哪些还需判断') +
        check('confirmed', '已检查标识、来源字段、单位和返回类型。更改后需重新试做和验收。'),
      '保存关联'
    )
  );
}

export function learning() {
  const s = space(),
    g = s.growth;
  return `<div class="growth-grid growth"><section class="growth-content">
 ${s.simulationOnly ? notice('本候选含模拟专家答复，仅供试做。需由真实专家重新评审，当前记录不能用于生产发布。', 'amber') : ''}
 ${g ? sessions(s, g) + history(s, g) : ''}${enableTools(s)}${sources(s)}
 </section>${timeline(s)}</div>`;
}

function askGrowth() {
  modal(
    '使用 dsh Flash',
    form(
      'continueGrowth',
      notice('每一步都会保存。遇到影响结果的分歧会暂停，等你回答后再修订。') +
        check(
          'authorized',
          '允许将当前学习材料、相关输入记录和已提交的访谈答复交由配置的模型服务处理。独立验收对照不会交给它。'
        ),
      '开始处理'
    ),
    'small-dialog'
  );
}
async function continueGrowth({ authorized }) {
  close();
  for (let i = 0; i < 8; i++) {
    const s = space();
    progress((s.growth?.nextLabel || '从历史交付识别要求') + ' · 正在等待 dsh Flash，已完成的步骤会保留');
    await send({ op: 'grow', id: s.id, rev: s.rev, authorized });
    await current();
    await B.go(1, true);
    const g = space().growth;
    if (!g?.next || g.waiting?.length) break;
  }
  toast(space().growth?.next ? '请核对重要分歧' : '候选已生成，可查阅图谱和试做');
}
function doraGrowth(key) {
  const s = space(),
    g = s.growth,
    row = rounds(g).find((r) => r.decision === key);
  const answers = g.answers?.filter((a) => a.decision === key) || [];
  const prompt = notice(row.case) + `<p>${e(row.impact)}</p>`;
  const parts = Object.entries(dimensions)
    .map(([dim, label]) => {
      const a = answers.find((a) => a.field === dim);
      return `<section class="growth-prompt"><b>${dim}　${label}</b>${a ? `<p>${e(row.questions[dim])}</p><div>${e(a.answer)}</div><small>${e(a.by)} · ${a.simulated ? '模拟答复' : '已记录'}</small>` : area(dim, row.questions[dim], '', '说明依据。不确定时写清需补取的资料。', 3, 'required maxlength="4000"')}</section>`;
    })
    .join('');
  modal(
    'DORA · ' + decisionTitle(s, key),
    prompt + (answers.length ? parts : form('replyGrowth', hidden('key', key) + parts, '提交四项答复'))
  );
}
handlers({
  'work-bind': pickTool,
  'work-unbind': (key) =>
    modal(
      '移除成果关联',
      form(
        'work-unbind',
        hidden('key', key) + notice('本版将不再提供此能力，原项目与历史记录保持不变。'),
        '确认移除'
      ),
      'small-dialog'
    ),
  growthStages,
  askGrowth,
  inspectTrial: () =>
    modal(
      '复盘试做稿',
      form(
        'reflectGrowth',
        notice(
          '将复查本次试做的选例、数量、条件与原件的差异。补访完成后产生新候选，旧稿保留。独立验收对照不参与。'
        ) + check('authorized', '允许将学习材料、试做稿和已提交的访谈答复交由配置的 dsh Flash 处理。'),
        '复盘并查找分歧'
      ),
      'small-dialog'
    ),
  doraGrowth,
  growthMap: (key) => toGraph(key || ''),
  restartGrowth: () =>
    modal(
      '重新学习',
      form(
        'resetGrowth',
        notice('清空本版学习进度和候选。历史修订仍保留，当前上传材料可重新选择。', 'amber') +
          input('why', '重新学习的原因'),
        '重新开始'
      ),
      'small-dialog'
    ),
});
watch({
  sourceVariant: async (el) => {
    const pin = el.value,
      f = el.form,
      key = f.elements.key.value;
    f.elements.confirmed.checked = false;
    const node = f.querySelector('[data-samples]');
    node.innerHTML = notice('正在核对各项目中的表头与样本…');
    const submit = f.querySelector('[type=submit]');
    submit.disabled = true;
    try {
      const res = await fetchData('sourceOptions', { key, pin });
      if (el.isConnected && el.value === pin) {
        node.innerHTML = samples(res);
        submit.disabled = false;
      }
    } catch (err) {
      if (el.isConnected && el.value === pin) node.innerHTML = notice(err.message, 'amber');
    }
  },
});
forms({
  'work-binding': ({ sourceVariant, pin, ...v }) =>
    update('bindCapability', { ...v, pin: sourceVariant || pin }),
  'work-unbind': (v) => update('bindCapability', { ...v, remove: true }),
  continueGrowth,
  reflectGrowth: (v) => update('reflectGrowth', v, () => B.go(1)),
  replyGrowth: ({ key, ...fields }) => update('replyGrowth', { key, fields }),
  resetGrowth: (v) => update('resetGrowth', v),
});
