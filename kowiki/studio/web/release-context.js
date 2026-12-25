// A release conversation keeps its own work in memory while the reader changes views.
// No authoring surface or study files are reachable through this projection.
import {B, $, e, ic, btn, fetchData, handlers, close, modal} from './build-base.js';
import {mountReleaseGraph, resetGraph} from './build-graph.js';
import {navigation, scopeButton, switchContext} from './workspace-shell.js';

function rail(active) {
  const views = Object.fromEntries(['work','graph','knowledge','report']
    .map(k=>[k,`data-act="releaseView" data-arg="${k}"`]));
  return navigation(active,views,`<button class="job-tool" data-act="releaseView" data-arg="version"
    aria-current="${active==='version'?'page':'false'}">${ic('stack',21)}<span>版本</span></button>`);
}

export function releaseRoot(h, render, evidence) {
  resetGraph();
  const root=$('#root'), d=h.data;
  root.innerHTML = h.header + `<div id="job-workbench">
    <nav id="job-rail" aria-label="工作区">${rail('work')}</nav>
    <main class="stage desk-stage" id="job-canvas"><div id="desk-host"></div></main></div>`;
  const crumb=root.querySelector('header .crumb');
  if(crumb)crumb.outerHTML=scopeButton('releaseContext',d.name,'v'+d.version,'已发布');
  h.showRelease = async (view,page) => {
    close();
    if(view==='work'){
      if(page && d.thread?.project) {h.page=page-1; h.tab='work';}
      return render();
    }
    const target=$('#job-canvas');
    if(!target)return;
    if(view==='version'){
      return modal('已锁定的 Agent 版本',`<h3>${e(d.name)} · v${e(d.version)}</h3><p>${e(d.goal)}</p>
        <p>当前对话和由此保存的项目继续使用此版本。共享建议需由团队复核。</p>
        ${btn('releaseContext','切换工作内容','stack','slim')}`,'small-dialog');
    }
    let model;
    if(view==='graph'||view==='knowledge'){
      model=await fetchData('conversationContext',{id:d.id,version:d.version,thread:d.thread?.id||'',serial:d.thread?.serial||0});
      if(h!==B.harness||d!==h.data||!target.isConnected)return;
    }
    resetGraph();
    $('#job-rail').innerHTML=rail(view);
    target.className='stage '+(view==='graph'?'map-stage':'job-stage');
    if(view==='graph'){
      target.innerHTML='<div id="builder-graph"></div>';
      return mountReleaseGraph(model,d,h.showRelease);
    }
    if(view==='report'){
      target.innerHTML=`<section class="ws-library"><div class="disc-title"><h1>评测</h1>${btn('releaseView','返回工作稿','back','slim','work')}</div>
        <article class="card pad">${d.thread?.project?evidence(d.thread.project):'当前对话还没有生成工作稿，生成后可查看成品检查和引用。'}</article></section>`;
      return;
    }
    const docs=d.thread?.project?.files||[];
    target.innerHTML=`<section class="ws-library"><h1>知识</h1>
      <div class="ws-sources"><section class="card pad"><h2>发布版决策与动作</h2>
      ${d.topics.map(r=>`<details><summary>${e(r.title)}</summary>
        ${r.actions.map(x=>`<p>${e(x.title)}</p>`).join('')}
        ${btn('hDoraStart','与 Agent 讨论','chat','slim',r.id)}</details>`).join('')}
      </section><div><section class="card pad"><h2>业务目标和适用范围</h2><p>${e(d.goal)}</p>
        ${Object.values(model.guidance||{}).map(g=>`<p>${e(typeof g==='string'?g:g.text||g.body||g.label)}</p>`).join('')}</section>
        <section class="card pad"><h2>当前输入</h2>${docs.length?docs.map(name=>`<p>${e(name)}</p>`).join('')+btn('releaseView','查看本次依据','flow','slim','report'):'本次对话尚未使用资料。'}</section>
      </div></div></section>`;
  };
  return $('#desk-host');
}

handlers({
  releaseView: view=>B.harness?.showRelease?.(view),
  releaseContext: ()=>switchContext({projects:B.projects,index:B.index,agent:B.harness.data.id,
                                    version:B.harness.data.version}),
});
