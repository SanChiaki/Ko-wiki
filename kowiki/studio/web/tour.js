import { U, $, $$, ic, btn, ico, esc, pill, navigate, act, modal, toast } from './ui.js';
const story = [
  [
    '从交付倒推',
    '为什么要新增两根电源线？',
    '一份站点方案里，一个数字可能同时出现在材料清单、站点图和接线图。先确定客户会据此做什么，再决定系统要保留什么。',
    '先给听众看材料表。请大家想象，评审人只问一句“这两根怎么来的”。单看文字很难判断数值、范围与责任。今天沿这条问题走一遍。',
    '去看交付物',
    'work',
  ],
  [
    '保留依据',
    '需求、现网和可用量，分开核对。',
    '三份表记录了不同事实。需求来自目标设计，可用量来自勘测，客户规划决定许可和预留。每一项都保留站点范围、原文位置和版本。',
    '点开材料表的长度，再点现场勘测，展示单元格。如果只知道现场有五根，不能自动断定五根都能用。项目输入留在项目里，下一站复用字段定义和业务方法。',
    '去看数据血缘',
    'trace',
  ],
  [
    '统一表达',
    '让取舍也能被查询。',
    '先看现网电源线和目标配置的属性，沿关系找到电源线利旧评估。展开这项决策，业务方法解释怎样取舍，函数负责计算，动作说明允许做什么。',
    '从电源线利旧点进计算新增量。看它读哪些属性，再切到本次运行，核对 6 根需求、4 根利旧、2 根新增。去决策流追到 76 米。灰显的业务方法和动作缺少采用或执行记录，评审时要区分可用能力和实际结果。',
    '去看 Agent 定义',
    'agent',
  ],
  [
    '项目协作',
    '如果要多预留一根呢？',
    '在对话里试算，先看影响，再确认写入。表单、PPT、站点图和接线图使用同一份业务输入。改变条件后，下游数字同步变化。',
    '用原始示例说“预留一根备用，会怎样”。注意修改前后的差异。点击确认后查看材料表和接线图，原始数字和本次修改都能查到。演讲结束可从修订历史恢复。',
    '去工作台推演',
    'work',
  ],
  [
    '分开验收',
    '稿子错了，问题出在哪一层？',
    '先用专家要素表、页面对照和来源核查交付，再用独立问题与反例核查本体。保持两条结论，关键项失败会独立阻断。',
    '接地检测还没有证据，即便版式完全一致也不能验收。客户要求同一场景放在一起时，跨页拼答案拿不到分。开放式理由交给审核人判读。再改供电余量，看机柜和告警端点是否一起变。',
    '去看双轨评测',
    'report',
  ],
  [
    '向专家取证',
    '把一次例外沉淀为可复核的业务方法。',
    '从原始资料找到争议，带着草稿去访谈。专家确认决定、对象、约束和动作。经另一人评审后发布业务方法，项目选版后才送入下一次出稿。',
    '先打开历史评审纪要里关于告警端点的假设，发起访谈。区分原文支持和专家补充。展示退回、复核及项目采用。业务方法指导模型，数值函数变更仍需测试和发布。',
    '去看知识与访谈',
    'knowledge',
  ],
  [
    '走向复用',
    '下一类 Agent 从哪里开始？',
    '以第二个业务的真实交付问题为起点。对照已有对象的身份、单位和权限。共用定义按模块发布，各业务保留自己的判断和输出。',
    '详细设计可以复用电源线规格，还要补逐根路由与端点。采购关心料号和批准。请听众带来一条最怕做错的结论、一个反例和一份留出的验收件，先比较漏错和查证时间，再决定是否推广。',
    '去看项目选版',
    'graph',
  ],
];
const route = (names, desc) =>
  `<div class="story-route">${names.map((a, i) => `<div><i>0${i + 1}</i><strong>${a}</strong><span>${desc[i]}</span></div>`).join('<em>→</em>')}</div>`;
function figure(i) {
  return [
    `<div class="hero-number"><div><span>电源线 · 工程量清单</span><strong>2<em>根</em></strong></div>
 <div class="math"><span>6 根需求 − 4 根计入利旧</span><b>2 × 38 米 = 76 米</b><small>还要知道这 4 根为什么可以用。</small></div></div>`,
    `<div class="inputs-diagram">${[
      ['客户规划', '允许利旧', '预留 0 根'],
      ['产品配置', '目标需求', '6 根'],
      ['现场勘测', '现有 5 根', '核实 4 根'],
    ]
      .map(([t, a, b]) => `<div><span>${t}</span><b>${a}</b><strong>${b}</strong></div>`)
      .join('')}</div>`,
    route(
      ['资源与目标', '利旧评估', '工程量估算'],
      ['许可 · 数量 · 范围', '取舍 · 条件 · 例外', '补线数量 · 长度']
    ),
    `<div class="what-if"><div><span>现场核实</span><strong>4 → 4</strong></div><div><span>计入利旧</span><strong>4 → 3</strong></div><div><span>新增数量</span><strong>2 → 3</strong></div><div><span>预计总长</span><strong>76 → 114 <small>米</small></strong></div></div>`,
    `<div class="two-tests"><div><span>交付物</span><strong>接地待核，拦下交付</strong><small>要素表　·　逐页还原　·　血缘</small></div><div><span>本体能力</span><strong>改变条件，回放判断</strong><small>定义　·　接口　·　反查　·　反例</small></div></div>`,
    route(
      ['原件与访谈', '评审与发布', '项目采用'],
      ['观察 · 冲突 · 例外', '确认边界 · 独立评审', '指定版本 · 重做回放']
    ),
    `<div class="reuse-stack"><div><b>站点方案</b><b>单站设计</b><b>采购</b></div><p>按业务扩展业务方法、输出格式与验收用例</p><strong>共享定义　/　站点身份、电源线规格</strong><p>项目隔离　/　授权数据、证据位置和修订历史</p></div>`,
  ][i];
}
function stage(i, expand = false) {
  const [tag, title, sub, note] = story[i];
  return `<article class="story-sheet s${i}"><header><div><i></i> KO-WIKI　 /　 ${tag}</div><span>${String(i + 1).padStart(2, '0')}　/　07</span></header>
 <div class="story-copy"><h2>${title}</h2><p>${sub}</p></div><div class="story-figure">${figure(i)}</div>
 <footer><span>站点方案 LLD　·　合成示例</span><span>${['交付约定', '可核对原文', '决策流向', '多视图联动', '独立对照', '人工评审', '模块版本'][i]}</span></footer></article>
 ${expand ? `<aside class="story-notes"><b>讲解提示</b><p>${note}</p></aside>` : ''}`;
}
export function tour() {
  const i = U.talkStep || 0;
  return `<div class="talk-page scroll"><div class="talk-heading pushrow"><div><h1>从两根电源线讲起</h1><p>七步演示 · 约 8 分钟 · 左右方向键翻页</p></div><div class="actions">${btn('storyFile', '离线讲解稿', 'download')}${btn('present', '全屏', 'zoom')}</div></div>
 <div class="story-main"><div class="story-nav">${story.map(([title], j) => `<button data-act="storyStep" class="${i === j ? 'current' : ''}" data-arg="${j}"><i>0${j + 1}</i>${title}</button>`).join('')}</div>
 <div class="story-container">${stage(i)}
 <div class="pushrow story-keys"><div class="actions">${ico('storyPrev', 'left', '上一节', '', '', !i ? 'disabled' : '')}${ico('storyNext', 'right', '下一节', '', '', i === 6 ? 'disabled' : '')}${btn('notes', U.talkNotes ? '收起提示' : '讲解提示', 'book', 'plain slim')}</div>
 ${U.s.demo && U.s.kind === 'station' ? btn('goLive', story[i][4], 'next', 'primary') : pill('当前项目与讲解示例相互独立')}</div>
 ${U.talkNotes ? `<aside class="story-notes"><b>讲解提示</b><p>${story[i][3]}</p></aside>` : ''}
 </div></div></div>`;
}
function move(i) {
  U.talkStep = Math.max(0, Math.min(story.length - 1, i));
  U.render();
}
async function downloadStory() {
  const style = await (await fetch('/tour.css')).text();
  const title = 'Ko-wiki · 从两根电源线讲起';
  const body = story
    .map(
      (s, i) =>
        `<section class="lesson" id="part${i}">${stage(i, true)}<nav><a href="#part${Math.max(0, i - 1)}">← 上一节</a><a href="#part${Math.min(6, i + 1)}">下一节 →</a></nav></section>`
    )
    .join('');
  const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>${title}</title><style>${style}</style></head><body class="story-offline"><main>${body}</main></body></html>`;
  const a = document.createElement('a'),
    url = URL.createObjectURL(new Blob([html], { type: 'text/html;charset=utf-8' }));
  a.href = url;
  a.download = 'Ko-wiki-从两根电源线讲起.html';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
function live() {
  const i = U.talkStep;
  if (i === 0 && U.s.pages.some((p) => p.id === 'materials')) return U.handlers.openSlide('materials/meters');
  if (i === 1) return U.handlers.openTrace('materials/meters');
  if (i === 2) U.agentQuery = U.agentReturn = '';
  if (i === 3) {
    U.chatDraft = '预留一根备用，会怎样？';
    U.mobileChat = true;
    U.fold = false;
    U.sub = 'ppt';
    U.page = 'power';
  }
  if (i === 4) {
    U.reportTab = 'delivery';
    U.reportSection = 'elements';
  }
  if (i === 5) {
    U.doc = 'history@1';
    U.entry = 'case-4';
    U.libBasis = U.libObject = U.librarySearch = '';
  }
  if (i === 6) return U.handlers.agentMap();
  navigate(story[i][5]);
}
act({
  storyStep: (i) => move(+i),
  storyNext: () => move(U.talkStep + 1),
  storyPrev: () => move(U.talkStep - 1),
  notes: () => {
    U.talkNotes = !U.talkNotes;
    U.render();
  },
  present: async () => {
    if (document.fullscreenElement) await document.exitFullscreen();
    else if (document.documentElement.requestFullscreen) await document.documentElement.requestFullscreen();
    else toast('当前浏览器未启用全屏');
  },
  storyFile: downloadStory,
  goLive: live,
});
document.addEventListener('keydown', (e) => {
  if (U.view !== 'tour' || $('#modal').open || e.metaKey || e.ctrlKey) return;
  if (['ArrowLeft', 'ArrowRight'].includes(e.key)) {
    e.preventDefault();
    move(U.talkStep + (e.key === 'ArrowLeft' ? -1 : 1));
  }
});
