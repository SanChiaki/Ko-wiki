import { B, e, btn, ic, opts, space, file, fetchData, send, toast, run, canEdit } from './build-base.js';
import { layerReview, selectLayer } from './layer-review.js';
import { discoveryBanner } from './discoveries.js';
import { request } from './session.js';
import { toGraph } from './build-graph.js';
import { source } from './build-study.js';
import { mountDecisions, findings, semantic, chip } from './execution.js';
import { mountPopulation } from './population.js';
import { enlarge, visualPanel, visionConsent } from './visual-quality.js';

const button=(k,label,i,pressed)=>`<button type="button" data-xr-tab="${k}" aria-pressed="${!!pressed}">${ic(i,16)}${e(label)}</button>`;
const openLink=(label, k, arg) => `<button type="button" class="xr-link" data-${k}="${e(arg)}">${e(label)}</button>`;
const artifact = (p,side,label) => `<figure><figcaption>${label}　${p?'P'+e(p.number):'未匹配'}</figcaption>
  ${p?.image ? `<button type="button" class="xr-pic" aria-label="放大${label}" data-large="${side}"><img alt="${label}实图" data-frame="${side}"></button>` :
     `<div class="xr-blank">${p?'没有登记渲染图':'没有对应页'}</div>`}<p>${e(p?.title)}</p></figure>`;

async function pages(root, s, report, navigate, page, side='actual') {
  const scope = {id:s.id, key:report.trial, rev:s.rev};
  let original='', data=null, pos=0, sequence=0, compare={};
  let visualProfile='general';
  async function load(op='', allowDsh=false) {
    const id=++sequence;
    const pending=op==='trialRender'?'正在生成试做稿逐页图片…':op==='trialQuality'?
      `${data.vision.label} 正在检查试做稿的视觉质量，完成的页面会自动保存。`:op==='trialVision'?
      `${data.vision.label} 正在逐页判读，完成的结果会自动保存。`:'正在读取交付件和页面对应关系…';
    root.innerHTML=`<p role="status" class="xr-empty">${e(pending)}</p>`;
    try {
      const response=op?await send({...scope,op,original,confirm:true,allowDsh,visualProfile,...compare})
        :await fetchData('trialPages',{...scope,original,visualProfile,...compare});
      if(!root.isConnected || sequence!==id)return;
      data=response;
      original=response.original||'';
      pos=Math.max(0,data.pages.findIndex(p=>p[side]?.number===page));
      paint();
    } catch(err) {
      if(!root.isConnected || sequence!==id)return;
      root.innerHTML=`<div class="xr-warn">${e(err.message)} <button type="button" data-refresh>重新读取</button></div>`;
      root.querySelector('[data-refresh]').onclick=()=>load();
    }
  }
  function paint(){
    const rowData=data.pages[pos];
    if(!rowData){root.innerHTML='<p class="xr-empty">此交付物没有可展示的幻灯片。</p>';return;}
    const selected=rowData.alternative||rowData;
    const allActual=data.pages.flatMap(v=>v.actual?[v.actual]:[]).sort((a,b)=>a.number-b.number);
    const counts=data.semantic;
    const oldScroll=root.querySelector('.xr-strip')?.scrollTop;
    const target=selected.actual?.number;
    const used=report.usage?.[target]||[];
    const rows=report.decisions.filter(v=>used.includes(v.key));
    const remaining=compare.actualPage ? !selected.multimodal :
      data.pages.some(v=>v.actual&&!v.multimodal || v.alternative&&!v.alternative.multimodal);
    const canStart=data.enabled && remaining;
    const q=data.visualQuality;
    const canCheck=data.canCheckQuality && !q.modelReview.complete;
    const remote=data.vision.remote;
    const action=compare.actualPage?'比对这两页':data.canRender?
      (original?'生成图片并判读两稿':'生成图片并判读单页内容'):original?'双图比对':'提取单页观察';
    root.innerHTML=`<div class="xr-line xr-controls">
      ${data.options.length>1?`<select data-original aria-label="同一项目原件">${opts([['','选择同项目原件'],...data.options.map(x=>[x.id,x.name])],original)}</select>`:''}
      ${original?openLink('下载原件','download','source'):''}${openLink('下载试做稿','download','deck')}
      <span>${data.regression?`历史回归 · 双图判读 ${data.comparisons} 组`:'单稿检查'}　${data.modelPages} 张试做页已读</span>
      ${data.rendering.actual?`<span>页面图 · ${e(data.rendering.actual)}</span>`:''}
      ${data.canRender?'<button type="button" class="btn slim" data-render-pages>仅生成页面图</button>':''}
      ${canStart?`<button type="button" class="btn primary slim" data-vision ${remote?'disabled':''}>${e(data.vision.label)} · ${action}</button>`:''}
      ${canStart&&remote?`<label class="xr-consent"><input type="checkbox" data-send-pages>允许将${original?'原件和试做稿':'试做稿'}的评测页图发送给 dsh Flash</label>`:''}</div>
      <div class="vq-actions">
        <label>视觉使用场景<select data-profile>${opts(data.visualProfiles,visualProfile)}</select></label>
        ${canCheck?`<button type="button" class="btn primary slim" data-quality ${remote?'disabled':''}>检查试做稿视觉质量</button>`:''}
        ${canCheck && remote?`<label class="xr-consent"><input type="checkbox" data-send-quality>${e(visionConsent(data.vision))}</label>`:''}
      </div>
      <div class="xr-summary">${!original?'无参考稿，可单独检查试做稿的视觉质量。':`<b>成功配对 ${data.matched} 页</b>　原件未匹配 ${counts.missing||0} 页　试做未匹配 ${counts.extra||0} 页
        ${data.matched?`　配对页平均相似度 ${e(data.matchedScore)}%　发现差异 ${counts.different||0} 页`:''}`}
      　${original?'<span>相似度不代表决策正确。</span>':''}</div>
      ${data.renderReason?`<p class="xr-warn">${e(data.renderReason)}</p>`:''}
      ${remaining&&data.vision.reason?`<p class="xr-warn">${e(data.vision.reason)} 未判读的页面保留未测。</p>`:''}
      ${original&&!data.referenceReady?'<p class="xr-warn">原件尚未登记实际渲染图，请离线导入对应页图，目前仅核对原生内容。</p>':''}
      <div class="xr-page-layout"><div class="xr-strip"><div class="xr-strip-head">${original?'原件　 →　 试做':'试做稿'}</div>
      ${data.pages.map((p,i)=>`<button type="button" class="xr-pick" data-pick="${i}" aria-pressed="${pos===i}">
        <span class="xr-line"><b>${original?(p.gold?'P'+p.gold.number:'—')+'　→　':''}${p.actual?'P'+p.actual.number:'—'}</b>${original?semantic(p):''}</span>
        <small>${e((p.gold||p.actual).title)}</small></button>`).join('')}</div>
      <section class="xr-pair-detail">
        ${rowData.gold && allActual.length?`<div class="xr-line xr-manual"><b>${rowData.alternative ? (selected.manual?'手选比对':'参考比对') : '自动配对'}</b>
          <select aria-label="对照试做页" data-other>${opts([['','自动选择'],...allActual.map(p=>[String(p.number),'P'+p.number+' · '+p.title])],String(selected.actual?.number||''))}</select>
          ${selected.manual?openLink('恢复自动选择','clear-other','reset'):''}</div>`:''}
        ${rowData.alternative?`<p class="xr-note">${selected.manual?'仅查看所选页面':'根据标题和正文选取相关试做页'}，不改变配对结果和得分。${rowData.actual?'原配对为 P'+rowData.actual.number+'。':'原件本页仍未匹配。'}</p>`:''}
        <div class="xr-pair ${original?'':'xr-single'}">${original?artifact(selected.gold,'gold','原件'):''}${artifact(selected.actual,'actual','试做稿')}</div>
        ${!rowData.alternative&&selected.gold&&selected.actual?`<div class="xr-summary">相似度 ${e(selected.score)}%　原生结构 ${e(selected.structural??selected.score)}%　实际画面 ${selected.visual?e(selected.visual.score)+'%':'未测'}</div>`:''}
        ${original || selected.multimodal ? findings(selected) : ''}
        <div class="xr-related"><h4>本页直接引用的决策</h4>
          ${rows.map(d=>openLink(d.label,'show-key',d.key)).join('')||'<small>没有可核对的直接引用</small>'}</div>
        ${original?`<details><summary>配对和相似度说明</summary><p>${e(rowData.why.join('。')||'本次比较维度内没有发现差异。')}</p></details>`:''}
      </section></div>
      ${visualPanel(q, {viewer:false})}`;
    const strip=root.querySelector('.xr-strip');
    strip.scrollTop=oldScroll||0;
    const row=strip.querySelector('[aria-pressed=true]');
    if(row.offsetTop+row.offsetHeight>strip.scrollTop+strip.clientHeight||row.offsetTop<strip.scrollTop+35)
      strip.scrollTop=Math.max(0,row.offsetTop-strip.clientHeight/3);
    const consent=root.querySelector('[data-send-pages]');
    if(consent)consent.onchange=()=>{root.querySelector('[data-vision]').disabled=!consent.checked;};
    const qualityConsent=root.querySelector('[data-send-quality]');
    if(qualityConsent)qualityConsent.onchange=()=>{root.querySelector('[data-quality]').disabled=!qualityConsent.checked;};
    root.querySelector('[data-profile]').onchange=ev=>{visualProfile=ev.target.value;load();};
    const select=root.querySelector('[data-original]');
    if(select)select.onchange=()=>{original=select.value;compare={};load();};
    const pair=root.querySelector('[data-other]');
    function swap(n){
      page=rowData.gold.number;
      side='gold';
      compare=n && n!==rowData.actual?.number ? {referencePage:page,actualPage:n} : {};
      load();
    }
    if(pair)pair.onchange=()=>swap(Number(pair.value));
    root.querySelectorAll('[data-frame]').forEach(async img=>{
      const key=img.dataset.frame;
      try{
        const query=new URLSearchParams({...scope,original,what:'trialPage',side:key,number:selected[key].number});
        const response=await request('/api/studio/build-file?'+query,undefined,true);
        const blob=await response.blob();
        if(!img.isConnected)return;
        const reader=new FileReader();
        reader.onload=()=>{ if(img.isConnected)img.src=reader.result; };
        reader.readAsDataURL(new Blob([blob],{type:'image/png'}));
      }catch(err){if(img.isConnected) img.alt=err.message;}
    });
    root.onclick=ev=>{
      const el=ev.target.closest('button');
      if(!el)return;
      const v=el.dataset;
      if(v.pick!=null){
        pos=+v.pick;
        side=data.pages[pos].gold?'gold':'actual';page=data.pages[pos][side].number;
        if(compare.actualPage){compare={};load();}else paint();
      }
      if(v.clearOther)swap(0);
      if(v.large){const img=el.querySelector('img');if(img?.src)enlarge(img);}
      if(v.showKey)navigate('decisions',{key:v.showKey,number:target});
      if(v.download)run(()=>file(v.download,v.download==='source'?original:report.trial));
      if(v.renderPages!=null)load('trialRender');
      if(v.vision!=null)load('trialVision',!!consent?.checked);
      if(v.quality!=null)load('trialQuality',!!qualityConsent?.checked);
    };
  }
  await load();
}

export function executionShell() {
  return `<section id="trial-observer" class="xr card" aria-label="本次试做评测"><p class="xr-empty">正在读取要素和决策记录…</p></section>`;
}

function retestDecisions(row, a, b){
  const side=(report,key,caption)=>{
    const d=report.decisions.find(r=>r.key===key);
    return `<section><div class="xr-line"><b>${caption}</b>
      ${d?chip(d.status):'<small>当时没有这项决策</small>'}</div>
      ${(d?.cases||[]).map((item,i)=>`<details ${i===0?'open':''}>
        <summary>${e(item.scope||'判断记录 '+(i+1))}</summary>
        <p><small>处理逻辑</small>${e(item.logic||'未记录')}</p>
        <p><small>输出</small>${e(item.outcome||'未记录')}</p>
        <p><small>影响</small>${e(item.effect||'未记录')}</p>
        </details>`).join('')}</section>`;
  };
  return `<details class="disc-delta"><summary>核对修改与执行 · ${e(row.edits.map(v=>v.label).join('、'))}</summary>
    <p>${e(row.title)}　${btn('exploreShow','原调查','flow','slim plain',row.investigation)}</p>
    ${row.edits.map(r=>`<h4>${e(r.label)}${r.simulated?' · 模拟访谈':''}</h4>
      <div class="disc-sides"><section><b>原说明</b><p>${e(r.before||'无原说明')}</p></section>
        <section><b>确认后</b><p>${e(r.after||'查看当前定义')}</p></section></div>`).join('')}
    ${row.decisions.map(key=>`<h4>${e([...b.decisions,...a.decisions].find(d=>d.key===key)?.label||'相关判断')}</h4>
      <div class="disc-sides">${side(a,key,'原稿执行')}${side(b,key,'复验执行')}</div>`).join('')}
    <small>请核对引用、适用条件和结论。模型的两次回答都需要依据。</small></details>`;
}

function comparison(old, current, a, b){
  const change=(x,y)=>`${e(x)} → ${e(y)}`;
  const cells = [
    ['关联要素', x=>x.catalog.mapped+' / '+x.catalog.total,
      '有结果的要素', a.catalog.withValues??'—',b.catalog.withValues??'—'],
    ['有执行记录的决策', x=>x.counts.recorded+' / '+x.counts.total,
      '待核决策',a.counts.pending||0,b.counts.pending||0],
    ['有结构化结果的决策', x=>x.counts.withValues+' / '+x.counts.total,
      '条件结论',a.counts.proposed||0,b.counts.proposed||0],
    ['成品引用的决策', x=>x.counts.displayed+' / '+x.counts.total,
      '工作稿页数',old.pages,current.pages],
  ];
  return `<details class="disc-compare" open><summary>按原输入复验 · r${e(old.rev)} → r${e(current.rev)}</summary>
    <div class="disc-metrics">${cells.map(([label,read,detail,x,y])=>`<div><small>${label}</small>
      <b>${change(read(a),read(b))}</b><small>${detail}　${change(x,y)}</small></div>`).join('')}</div>
    <small>两次使用同组输入和原要求。请展开下方记录核对修改是否生效，条件结论仍需复核。</small>
    <button class="xr-link" type="button" data-before>查看原评测</button>
    ${(b.retest||[]).map(row=>retestDecisions(row,a,b)).join('')}</details>`;
}

export async function mountExecution(initial={}) {
  const root=document.querySelector('#trial-observer'),s=space();
  if(!root||!s)return;
  if (initial.missing) {
    root.innerHTML='<p class="xr-warn">所选试做记录在这个 Agent 中不可用。<button type="button" data-latest>查看当前评测</button></p>';
    root.querySelector('[data-latest]').onclick=()=>mountExecution();
    return;
  }
  const trials=[...s.attempts].reverse().filter(v=>v.agentRun);
  let key=initial.key||s.gates.trial||trials[0]?.id||'';
  let revision=0;
  async function load(focus={}) {
    const rev=++revision;
    let data;
    try {
      data=await fetchData('trialOverview',{rev:s.rev,key});
    } catch(err){
      if(root.isConnected&&rev===revision)root.innerHTML=`<p class="xr-warn">${e(err.message)}</p>`;
      return;
    }
    if(!root.isConnected||rev!==revision)return;
    const selected=trials.find(v=>v.id===data.trial);
    const old=trials.find(t=>t.id===selected?.retestOf);
    let pair='';
    if(old){
      try{
        const previous=await fetchData('trialOverview',{rev:s.rev,key:old.id});
        pair=comparison(old,selected,previous,data);
      }catch(err){pair=`<p class="xr-warn">暂不能对照原评测　${e(err.message)}</p>`;}
      if(!root.isConnected||rev!==revision)return;
    }
    const pageReview=selected && !data.pageReviewReason;
    const views = [
      { key:'decisions', label:'要素评测', icon:'score', title:'要素评测 · 取舍与执行记录', tab:true },
      { key:'population', label:'项目实例', icon:'cube', tab:!!data.population,
        title:data.population?'项目实例 · 成员、关系与取值':'本稿引用的取值与来源' },
      { key:'pages', label:'页面评测', icon:'ppt', tab:!!pageReview,
        title:pageReview?'页面评测 · 原件与逐页对照':'成品核对 · 本次原件' },
    ];
    const tabs=views.filter(v=>v.tab);
    const originals=selected && data.pageReviewReason ?
      `<div class="xr-line xr-summary">${e(data.pageReviewReason)}
        ${selected.downloadFormats.map(fmt=>btn('file','下载 '+fmt.toUpperCase(),'download','slim',fmt+'|'+selected.id)).join('')}
      </div>` : '';
    root.innerHTML=`<div class="xr-head xr-line">
      ${data.layerReview?'<h2>试做评测</h2>':`<div class="xr-tabs">${tabs.map(v=>button(v.key,v.label,v.icon,false)).join('')}</div>`}
      ${trials.length?`<select aria-label="选择试做记录" data-trial>${opts(trials.map(x=>[x.id,'r'+x.rev+' · '+x.scope+' · '+x.pages+' 页']),key)}</select>`:'<small>尚无本版试做记录</small>'}
      ${data.archived?'<span class="xr-tag xr-pending">历史版本</span>':''}
      ${selected?.agentRun?.incomplete ? `<span class="xr-tag xr-pending">${selected.agentRun.wikiReview?.length
        ? s.proof?.id === selected.id ? '适用范围已确认' : '适用范围待确认' : '未完稿'}</span>` : ''}
      ${btn('localLayerReview','查看本机报告','score','slim')}
    </div>${layerReview(data.layerReview,{tabs:views})}${originals}${data.trial?discoveryBanner(s,data.trial):""}${pair}<div data-panel></div>`;
    const before=root.querySelector('[data-before]');
    if(before)before.onclick=()=>{key=old.id;load();};
    const select=root.querySelector('[data-trial]');
    if(select)select.onchange=()=>{key=select.value;load();};
    const locate=(v,label)=>{
      const ref=v.record ? data.inputDocuments?.[v.ref] : s.docs[v.ref]?v.ref:data.documents?.[v.ref];
      return ref&&s.docs[ref] ? openLink(label,'inspect',JSON.stringify([ref,v.location])) : '';
    };
    function navigate(name,target,pick){
      if(!pick&&!tabs.some(v=>v.key===name))name='decisions';
      const slot=root.querySelector('[data-panel]');
      if(data.layerReview){
        const active=pick?.getAttribute('aria-pressed')==='true';
        const show=pick&&(!pick.dataset.xrTab||active&&pick.getAttribute('aria-expanded')!=='true');
        selectLayer(root,show?pick.dataset.lrPick:'');
        root.querySelectorAll('[data-lr-tab]').forEach(b=>b.setAttribute('aria-pressed',String(name===b.dataset.lrTab)));
        if(pick&&!pick.dataset.xrTab){slot.replaceChildren();return;}
        if(active)return; // Preserve selection, filters and scroll in the original panel.
      }else root.querySelectorAll('[data-xr-tab]').forEach(b=>b.setAttribute('aria-pressed',String(name===b.dataset.xrTab)));
      slot.innerHTML=`<div class="xr-${name}-panel"></div>`;
      const area=slot.firstChild;
      if(name==='pages')pages(area,s,data,navigate,target?.page,target?.side);
      else if(name==='population')mountPopulation(area,params=>fetchData('trialInstances',{rev:s.rev,key,...params}),
        {...(typeof target==='object'?target:{}),showDecision:true,
         link:(c,where)=>locate({...c,record:true},c.location)||where});
      else mountDecisions(area,data,{
        decision:true,record:target?.record,number:target?.number,
        target:k=>{
          const t=data.targets?.[k];
          if(!t)return '';
          const description=[t.label,...t.values.map(v=>v??'缺值'),t.count+' 项'].join(' · ');
          return `<button type="button" data-target-key="${e(k)}" class="xr-link xr-scope-link">查看实例　${e(description)}</button>`;
        },
        page:pageReview ? page=>navigate('pages',{page,side:'actual'}) : null,
        tools:d=>`<div class="xr-chips">${openLink('查看决策流','graph-key',d.key)}
          ${canEdit()&&!data.archived?btn('benchmarkAsk','发起独立回放','play','slim',JSON.stringify([d.key,''])):''}</div>`,
        source:locate,
      },typeof target==='string'?target:target?.key||'');
    }
    root.onclick=ev=>{
      const pick=ev.target.closest('button'),v=pick?.dataset;
      if(v?.lrTab)navigate(v.lrTab,null,pick);
      else if(v?.xrTab)navigate(v.xrTab);
      if(v?.targetKey)navigate('population',data.targets[v.targetKey]);
      if(v?.upstream)navigate('decisions',{key:v.upstream,record:v.record});
      if(v?.graphKey)run(()=>toGraph(v.graphKey,'flow',data.trial||''));
      if(v?.inspect)run(()=>{const [ref,where]=JSON.parse(v.inspect);return source(ref,0,'',where);});
    };
    navigate(focus.tab||'decisions',focus.target);
  }
  await load(initial);
}
