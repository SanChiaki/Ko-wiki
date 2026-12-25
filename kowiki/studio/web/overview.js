// Draw only host-supplied aggregates and report snapshots. No grading in Studio.
import { e, btn, ic, opts, date, fetchData, space, notice } from './build-base.js';
import { replayCard, scorecard } from './capability.js';
import { sourceBadge } from './ui.js';

const dimensions = [['decisions','决策'],['objects','对象'],['relations','关系'],['functions','函数'],['actions','动作']];
const axes = [['round','评测轮次'], ['knowledge','知识数'], ['ontology','本体定义数'],
  ...dimensions.map(([k,t])=>[k,t+'数'])];
const metrics = {
  'facts.accuracy':'事实准确率', 'facts.coverage':'事实覆盖率',
  'decisions.accuracy':'决策用例通过率', 'decisions.coverage':'决策覆盖率', total:'能力总分',
};
const asText = (value,key) => value == null ? '未测' : value + (key==='total'?' 分':'%');
const valueAt = (p,key) => key.split('.').reduce((x,k)=>x?.[k],p.scores);
const open = (action, name, arg = '') => btn(action, name, 'right', 'slim plain',arg);
const names = Object.fromEntries(axes);

function distribution(values) {
  const rows = Object.entries(values.tags);
  if (values.unclassified) rows.push(['', values.unclassified]);
  return `<div class="ov-distribution">${rows.filter(([,n])=>n).map(([t,n])=>
    `<i data-tag="${e(t)}" style="flex:${n}" title="${e(t||'来源待确认')}　${n}"></i>`).join('')}</div>
    <div class="ov-tags">${rows.map(([t,n])=>`<span>${sourceBadge(t)}<b>${e(n)}</b></span>`).join('')}</div>`;
}

export function overviewPage(s) {
  const sizes=s.sizes;
  return `<section class="ov" aria-label="Agent 概览">
    <div class="ov-head"><h1>概览</h1><span>v${e(s.version)}　·　当前修订 r${s.rev}</span></div>
    <div class="ov-cards">
      <section class="card"><div class="ov-head"><h2>${ic('graph')}本体与决策</h2>
        ${open('step','查看本体',2)}</div>
        <div class="ov-counts">${dimensions.map(([key,name])=>
          `<div data-size="${key}"><span>${name}</span><b>${sizes[key]}</b></div>`).join('')}</div>
        <small>关系仅统计对象之间的关系。决策的输入和输出单独关联。</small>
      </section>
      <section class="card"><div class="ov-head"><h2>${ic('book')}知识 <b data-size="knowledge">${sizes.knowledge}</b></h2>
        ${open('library','查看知识')}</div>
        ${distribution(sizes)}
        <small>按已学习的资料原件去重，试做和独立验收资料不计入。</small>
      </section>
    </div>
    <section class="card ov-current"><div class="ov-head"><h2>${ic('score')}评测指标 <span>当前版本 · 独立验收</span></h2>
      ${open('step','查看评测',4)}</div><div data-score>${scorecard(s.scorecard,s.gates.validation?s.validation:null)}</div></section>
    <section class="card ov-trends" aria-label="指标趋势">
      <div class="ov-head"><h2>${ic('history')}指标趋势</h2><div data-series></div></div>
      <div data-trend aria-live="polite">正在读取各版评测…</div>
    </section>
  </section>`;
}

function legend(p,key) {
  const [group,field]=key.split('.');
  const score=p.scores[group];
  if(key==='total') return score==null?'两类基准齐备后计分':'满分 100 分';
  if(!score) return '无测评记录';
  if(field==='coverage')return score.required ? score.covered+' / '+score.required+' 已覆盖':'缺少可比项';
  return score.covered ? score.passed+' / '+score.covered+' 通过':'没有已覆盖项';
}

// Numeric axes are true scatter plots. Never interpolate missing results or
// shift coincident points to make an unchanged knowledge count look different.
function drawGraph(rows,key,axis,selected) {
  const timeline=axis==='round', xValues=rows.map((p,i)=>timeline?i:p.sizes[axis]);
  const lo=Math.min(...xValues), hi=Math.max(...xValues);
  const left=52, right=692, top=22, bottom=164;
  const x=i=>hi===lo?(left+right)/2:left+(right-left)*(xValues[i]-lo)/(hi-lo);
  const y=v=>bottom-(bottom-top)*v/100;
  const dots=rows.map((p,i)=>({i, v:valueAt(p,key), px:x(i)}));
  const labels=[...new Set(xValues)].sort((a,b)=>a-b);
  const chosen=dots[selected];
  const formats=values=>values.map(v=>v==null?'未测':asText(v,key)).join('、');
  const ordered=dots.filter(d=>d.v!=null&&d.i!==selected);
  if(chosen.v!=null)ordered.push(chosen);
  const ticks=labels.filter((v,i)=>!i || i===labels.length-1 ||
    (v-lo)/(hi-lo)>.09 && (hi-v)/(hi-lo)>.09 && (v-labels[i-1])/(hi-lo)>.085);
  const line=timeline?dots.slice(1).map((d,i)=>d.v==null||dots[i].v==null?'':
    `<path d="M${dots[i].px} ${y(dots[i].v)} L${d.px} ${y(d.v)}" class="ov-line"/>`).join(''):'';
  return `<svg viewBox="0 0 730 199" class="ov-plot" role="img" aria-label="${metrics[key]}随${names[axis]}变化，${e(formats(dots.map(d=>d.v)))}">
    ${[0,25,50,75,100].map(v=>`<line x1="${left}" x2="${right}" y1="${y(v)}" y2="${y(v)}"/>
      <text x="${left-10}" y="${y(v)+4}" text-anchor="end">${v}${key==='total'?'':'%'}</text>`).join('')}
    ${ticks.map(v=>`<text x="${x(xValues.indexOf(v))}" y="187" text-anchor="middle">${timeline?'第 '+(v+1)+' 次':v}</text>`).join('')}
    ${line}<path class="ov-guide" d="M${chosen.px} ${top}V${bottom}"/>
    ${ordered.map(({i,v,px})=>`<g data-dot="${i}" class="${i===selected?'selected':''}">
      <title>r${rows[i].rev} · ${metrics[key]} ${asText(v,key)}</title>
      <circle class="ov-target" cx="${px}" cy="${y(v)}" r="12"/>
      <circle class="ov-dot" cx="${px}" cy="${y(v)}" r="${i===selected?5:4}"/>
    </g>`).join('')}
    ${!ordered.length?'<text text-anchor="middle" x="370" y="95">该组暂无可计分项</text>':''}
  </svg>`;
}

function point(p,key,axis) {
  return `<aside class="ov-point"><div>r${p.rev} · ${e(date(p.time))}</div>
    <b>${asText(valueAt(p,key),key)}</b><span>${legend(p,key)}</span>
    <dl><dt>已学习资料</dt><dd>${p.sizes.knowledge} 份</dd>
      <dt>本体定义</dt><dd>${p.sizes.ontology} 项</dd><dt>决策</dt><dd>${p.sizes.decisions} 项</dd>
      ${dimensions.slice(1).some(([k])=>k===axis)?`<dt>${names[axis]}</dt><dd>${p.sizes[axis]}</dd>`:''}</dl></aside>`;
}

export async function mountOverview(s) {
  const area=document.querySelector('.ov-trends');
  if(!area)return;
  const root=area.querySelector('[data-trend]');
  let result;
  try {
    result=await fetchData('overview',{rev:s.rev});
  } catch(err) {
    root.innerHTML=notice(err.message,'amber')+open('overview','重试');
    return;
  }
  if(!area.isConnected||s!==space())return;
  const {series,missing}=result;
  const replay=series.find(v=>v.kind==='history');
  if(replay && !s.gates.validation && s.scorecard && s.scorecard.total==null) {
    const latest=replay.points.at(-1), prior=replay.points.at(-2);
    const section=area.closest('.ov').querySelector('.ov-current');
    section.querySelector('h2 span').textContent='历史回放 · '+(latest.current?'适用于当前定义':'旧版记录');
    const item=space().decisionReports.find(x=>x.id===latest.id);
    if(item) section.querySelector('[data-score]').innerHTML=replayCard(
      {...item,scopeMetrics:latest.scores.decisions},prior?.scores.decisions,s.scorecard,
      latest.current?open('benchmarkReport','查看原件与对照',item.id):'',
      'r'+latest.rev+' · '+item.case);
  }
  const missingMsg=missing ? `<p>${missing} 份旧报告缺少评测基准、版本快照或得分，未计入趋势。</p>`:'';
  if(!series.length) {
    root.innerHTML=`<p class="ov-empty">尚无可比较的评测。完成首次独立验收或历史回放后，这里会保留当次的本体和知识数量。</p>${missingMsg}`;
    return;
  }
  area.querySelector('[data-series]').innerHTML=`<select aria-label="评测基准">${opts(series.map((v,i)=>
    [String(i),v.label+' · '+v.points.length+' 次 · r'+v.points.at(-1).rev]),'0')}</select>`;
  const selector=area.querySelector('[data-series] select');
  let axis='round';
  function selectSuite() {
    const suite=series[Number(selector.value)], rows=suite.points;
    let selected=rows.length-1;
    const replay=suite.kind==='history';
    const choices=Object.entries(metrics).filter(([k])=>!replay||k.startsWith('decisions.'));
    let key=replay?'decisions.coverage':'facts.accuracy';
    root.innerHTML=`<div class="ov-options"><label>指标<select aria-label="趋势指标">${opts(choices,key)}</select></label>
      <label>横轴<select aria-label="趋势横轴">${opts(axes,axis)}</select></label>
      <small>${replay?'同一基准的历史回放，独立验收总分不受影响。':'仅对比相同验收材料和评分规则。'}</small></div>
      <div class="ov-charts"></div><div class="ov-rows"></div><p class="ov-foot"></p>${missingMsg}`;
    const [metric,dimension]=root.querySelectorAll('select');
    function redraw() {
      root.querySelector('.ov-charts').innerHTML=drawGraph(rows,key,axis,selected)+point(rows[selected],key,axis);
      root.querySelector('.ov-rows').innerHTML=rows.map((p,i)=>
        `<button data-point="${i}" aria-pressed="${selected===i}">r${p.rev}　${asText(valueAt(p,key),key)}
          ${p.current?'<small>当前</small>':''}</button>`).join('');
      const missing=rows.filter(p=>valueAt(p,key)==null).length;
      root.querySelector('.ov-foot').textContent=[
        rows.length===1?'仅有一次评测，暂不能判断变化。':'',
        axis==='round'?'按实际评测顺序展示。':new Set(rows.map(p=>p.sizes[axis])).size===1?
          '这组评测的'+names[axis]+'没有变化。':'同一数量可有多次评测，不能由此判断因果。',
        axis==='ontology'?'本体定义数为对象、关系、函数和动作之和。':'',
        missing?'有 '+missing+' 次未测，保留空值。':'',
        '点击图中的点或修订号，查看当次数据。'
      ].join('');
    }
    metric.onchange=()=>{key=metric.value;redraw();};
    dimension.onchange=()=>{axis=dimension.value;redraw();};
    root.onclick=event=>{
      const hit=event.target.closest('[data-dot],[data-point]');
      if(!hit)return;
      selected=Number(hit.dataset.point??hit.dataset.dot);
      redraw();
      const target=root.querySelector('[data-point][aria-pressed=true]');
      target.focus({preventScroll:true});
      target.scrollIntoView({block:'nearest',inline:'nearest'});
    };
    redraw();
  }
  selector.onchange=selectSuite;
  selectSuite();
}
