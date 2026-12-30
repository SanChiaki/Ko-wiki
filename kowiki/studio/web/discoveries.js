// A finding is a lead, not an assignment or a release blocker. The agent supplies all judgments.
import { B, e, ic, btn, date, pill, handlers, forms, fetchData, modal, update, progress, check,
  form, hidden, space, cut, area } from './build-base.js';
import { wikiPanel } from './knowledge-center.js';
import { casesPanel, rebasePanel } from './draft-updates.js';
import { ontologyPanel } from './ontology-reference.js';
import { documentRow, source } from './build-study.js';
import { addKnowledge, documentTags, studyResult } from './knowledge-intake.js';
import { evolutionPanel } from './ontology-evolution.js';
import { address } from './decision-review.js';
import { toGraph } from './build-graph.js';

import { findingPanel, proofPanel } from './investigation-view.js';
const recent = (s,key) => [...(s.investigations||[])].reverse().find(a=>!key||a.trial===key);
const last = s => s.attempts.at(-1);
const start = s => s.canInvestigate && !recent(s,last(s)?.id)
  ? btn('exploreStart',last(s)?.investigationError?'重试调查':'调查本次试做','spark','slim') : '';
const discuss = (key,n) => key+'/'+n;

function rerun(s,a){
  if(!a||a.current||!a.findings.some(x=>x.status==='merged'))return '';
  const retest=[...s.attempts].reverse().find(t=>t.retestInvestigation===a.id);
  if(retest)return btn('exploreReport','查看复验','score','slim',retest.id);
  return s.status==='draft'&&s.gates.canRunTrial&&s.canConverse
    ? btn('exploreRetest','按原输入复验','refresh','slim primary',a.id):'';
}

export function discoveryBanner(s, key) {
  const a = recent(s,key||last(s)?.id);
  const action = (!key || key===last(s)?.id) ? start(s) : '';
  if(!a&&!action)return '';
  const source=s.attempts.find(t=>t.id===(a?.trial||last(s)?.id));
  return `<div class="disc-banner">${ic('spark',19)}
    <div><b>${a?'Agent 发现 · '+a.findings.length+' 项':'让 Agent 自主调查'}　<small>版本验证 r${e(source?.rev)} · ${e(cut(source?.scope||'',55))}</small></b>
    <small>${a ? e((a.current?'':'旧版 · ')+cut(a.summary,104)) :
      e(last(s)?.investigationError||'从本次交付出发查证原因，建议由你复核。')}</small></div>
    ${a?btn('exploreShow','查看发现','right','slim',a.id):''}${rerun(s,a)}${action}</div>`;
}

function finding(s,a,f,i) {
  const id = discuss(a.id,i);
  const talk = s.interviews?.find(r=>r.focus===id);
  const notes = s.notes.filter(r=>r.investigation===a.id && r.digest===a.digest && r.finding===i);
  const done = f.status==='merged'?'已合入草稿':f.status==='recorded'?'已确认纪要':'';
  const buttons = (talk?btn('hDoraRead',talk.state==='open'?'继续访谈':'回看访谈','interview','slim',talk.id):'') +
    (a.current&&s.status==='draft'&&s.canConverse&&(!talk||talk.state!=='open')
      ?btn('exploreDiscuss',f.kind==='ask'?'回答 Agent':'与 Agent 讨论','chat','slim primary',id):'');
  return findingPanel(f, i, `${f.decisions.length?f.decisions.map(k=>{
        const item=s.items['decision-'+k];
        return item&&a.current?btn('exploreGraph',item.title,'graph','slim',item.id):'';
      }).join(''):(a.current?'<small>未绑定已有决策 · 可以直接讨论</small>':'')}
      ${btn('exploreEvidence','证据 '+f.refs.length,'flow','slim',id)}${buttons}
      ${s.status==='draft'?btn('exploreNote','补充复核意见','edit','slim',id):''}`, done, notes);
}
export function discoveryView(s) {
  const list = [...(s.investigations||[])].reverse();
  const a = B.exploration ? list.find(x=>x.id===B.exploration) : list[0];
  if (B.exploration && !a) return `<section class="discovery"><h2>未找到这次调查</h2>
    <p>请确认当前 Agent 和访问范围。</p>${btn('exploreShow','查看最近调查','history','slim')}</section>`;
  return `<section class="discovery"><div class="disc-title"><h2>调查发现</h2>${start(s)}</div>
    ${a?`<div class="disc-links">${list.map(t=>btn('exploreShow','试做 r'+t.base+' · '+t.findings.length+' 项',
      'history',t===a?'slim primary':'slim',t.id)).join('')}</div>
    <article class="disc-lead"><h3>${ic('spark')}Agent 的判断 ${a.current?'':pill('历史定义','amber')}</h3>
      <p>${e(a.summary)}</p>
      <div class="disc-links"><small>${date(a.time)} · ${a.steps} 轮主动取证</small>
      ${btn('exploreEvidence','调查过程','flow','slim',a.id)}${btn('exploreReport','对应评测','score','slim',a.trial)}${rerun(s,a)}</div>
    </article>
    ${a.findings.map((f,i)=>finding(s,a,f,i)).join('')||'<p>本次未提出新线索，仍以独立评测为准。</p>'}`:
    `<p>${e(last(s)?.investigationError||'将运行纳入版本验证后，Agent 可以自主核查交付和依据。无需先选决策。')}</p>${btn('workPane','运行记录','history','slim','runs')}`}
  </section>`;
}

function subject(s,key) {
  const direct = s.items['decision-'+key] || s.items['object-'+key] || s.items['guidance-'+key] || s.items[key];
  if (direct) return direct;
  const path = key.lastIndexOf('.'), owner = key.slice(0,path);
  const row = s.items['object-'+owner] || s.items['decision-'+owner];
  const prop = row?.properties?.find(v=>v.key===key.slice(path+1));
  return prop ? {...row,title:row.title+' · '+prop.label} : null;
}
function jumpToQuote(document,location,caption) {
  return btn('readQuote',caption.replace(location,()=>address(location)),'file','slim plain',JSON.stringify([document,location]));
}

function libraryDocuments(s) {
  const docs = s.knowledgeSources.map(id => s.docs[id]).reverse();
  return docs.map(d=>{
    const subjects = new Map();
    for(const v of s.readingIndex||[]) if(v.document===d.id) {
      if(!subjects.has(v.subject)) subjects.set(v.subject,[]);
      subjects.get(v.subject).push(v);
    }
    const manual = s.manuals?.[d.id];
    return `<article class="ws-source" data-document="${e(d.id)}">${documentRow(d,false)}${documentTags(d)}
      ${manual ? `<div class="manual-entry">${btn('manualStart','手册规格候选' + (manual.count == null ? '' : ' · ' + manual.count + ' 条'),
        'cube','slim soft',JSON.stringify({id:s.id,manualId:d.id}))}<small>对照 PDF 原页核实后，可为已发布的 Agent 版本授权。</small></div>` : ''}
      ${studyResult(d)}
      ${subjects.size?`<details><summary>查看 ${subjects.size} 项引用及原文</summary>${[...subjects].map(([k,refs])=>{
        const target = subject(s,k);
        return `<details><summary>${e(target?.title||'历史依据')} · ${refs.length} 处</summary>
        ${target?btn('exploreGraph','查看定义','graph','slim',target.id):''}
        ${refs.map(r=>`<p>${jumpToQuote(d.id,r.location,r.location)}　${e(r.excerpt)}</p>`).join('')}</details>`;
      }).join('')}</details>`:`<small>${d.added?.wiki ? '定义里的引用仍指向学习时的原版' : '暂无已合入定义的引用'}</small>`}</article>`;
  }).join('')||'<p>还没有可查看的资料。</p>';
}

function librarySubjects(s) {
  const grouped = new Map(), sources = new Set(s.knowledgeSources);
  for (const v of s.readingIndex || []) {
    if (!sources.has(v.document)) continue;
    if (!grouped.has(v.subject)) grouped.set(v.subject, []);
    grouped.get(v.subject).push(v);
  }
  if (!grouped.size) return '<p>还没有带原文引用的定义。</p>';
  return [...grouped].map(([key, refs])=>{
    const target = subject(s,key);
    const notes = (s.interviewNotes||[]).filter(r=>r.decision===key || r.decisions?.includes(key));
    return `<details class="ws-subject"><summary>${e(target?.title||'历史定义')} · ${refs.length} 处原文</summary>
      ${target?btn('exploreGraph','查看定义','graph','slim',target.id):''}
      ${notes.map(n=>`<p>${pill(n.simulated?'模拟访谈':'专家访谈','blue')} ${e(n.answer)}</p>`).join('')}
      ${refs.map(v=>`<p>${jumpToQuote(v.document,v.location,s.docs[v.document].name+' · '+v.location)}
        <br>${e(v.excerpt)}</p>`).join('')}</details>`;
  }).join('');
}

export async function mountInventory(s) {
  const panel=document.querySelector('[data-knowledge-inventory]');
  if(!panel)return;
  try {
    const c=await fetchData('knowledgeInventory',{rev:s.rev});
    if(!panel.isConnected || s!==space())return;
    const open=c.listed.filter(q=>!q.decisions.length);
    panel.innerHTML=`<h2>要素与决策</h2>
      ${c.total?`<p>识别 ${c.total} 项，已关联 ${c.mapped} 项。</p>`:''}
      ${c.unsupported.map(n=>`<p>暂时无法逐项核对 ${e(n)}</p>`).join('')}
      ${open.length?`<details class="ws-unmapped"><summary>未关联决策 · ${open.length} 项</summary>
        <p>可回看原文。直接事实、统计和表达要求也可能独立成立。</p>
        ${open.map(q=>`<article><div><small>${e(q.group)}</small><b>${e(q.name)}</b></div>
          ${q.sources.map(v=>jumpToQuote(v.ref,v.location,'原文 '+v.location)).join('')}</article>`).join('')}
        </details>`:''}`;
  } catch (err) {
    if(panel.isConnected)panel.textContent='要素关联暂不可用。'+err.message;
  }
}

export function knowledgeLibrary(s) {
  const notes = (s.interviewNotes||[]).slice().reverse();
  const guide = Object.values(s.items).filter(r=>r.kind==='guidance');
  const unresolved = (s.investigations||[]).filter(a=>a.current)
    .flatMap(a=>a.findings.filter(f=>f.status!=='merged').map(f=>({a,f})));
  return `<section class="ws-library">
    <div class="disc-title"><h1>知识</h1><div class="actions">${btn('workPane','管理学习资料','book','slim','learn')}
      ${addKnowledge(s,'slim primary')}</div></div>
    ${ontologyPanel(s)}
    ${wikiPanel(s)}
    ${rebasePanel(s)}
    ${casesPanel(s)}
    ${s.canConverse?discoveryBanner(s):''}
    ${evolutionPanel(s)}
    <div class="ws-sources"><section class="card pad"><div class="disc-title"><h2>资料与引用</h2>
      <div class="seg">${btn('libraryBy','按资料','book','slim active','docs')}
        ${btn('libraryBy','按定义','graph','slim','subjects')}</div></div>
        <p>这里只列学习资料。历史输入参与学习后可用于回放。普通作业、试做输入和独立验收资料不计入已学习资料。</p>
        <div data-library-list>${libraryDocuments(s)}</div></section>
      <div>
        ${Object.values(s.docs).some(d=>d.use==='elements')?
          '<section class="card pad" data-knowledge-inventory>正在读取要素与决策关联…</section>':''}
        ${unresolved.length?`<section class="card pad"><h2>待核实的发现 · ${unresolved.length}</h2>
          ${unresolved.map(({a,f})=>`<details><summary>${e(f.title)}</summary><p>${e(f.why)}</p>
          ${btn('exploreShow','查看调查记录','right','slim',a.id)}</details>`).join('')}</section>`:''}
        <section class="card pad"><h2>已确认的访谈纪要</h2>
        ${notes.map(r=>`<details><summary>${r.simulated?pill('模拟','amber'):''} ${e(r.question||'访谈')}</summary>
        <p>${e(r.answer)}</p><small>${date(r.time)} · ${e(r.by)}</small>
        ${r.investigation?btn('exploreShow','回看调查','flow','slim',r.investigation):''}</details>`).join('') || '<p>确认纪要后在这里查看，私人对话不会显示。</p>'}</section>
        <section class="card pad"><h2>业务经验与适用范围</h2>
        ${guide.map(r=>`<details><summary>${e(r.title)}</summary><p>${e(r.body)}</p></details>`).join('')||'<p>还没有独立的适用说明。</p>'}</section>
      </div></div>
    </section>`;
}

handlers({
  exploreNote: id=>{
    const [key,n]=id.split('/');
    const a=space().investigations.find(r=>r.id===key);
    modal('补充复核意见',form('exploreNote',hidden('investigation',key)+hidden('finding',n)+
      hidden('digest',a.digest)+`<h3>${e(a.findings[n].title)}</h3>`+
      area('why','核实结果与依据','','例如，核对后发现两个统计条件不同。',5,'required maxlength="900"')+
      '<small>意见仅在团队内共享。原调查、Agent 定义和评测结果保持不变。</small>',
      '保存复核意见'),'small-dialog');
  },
  libraryBy: key=>{
    document.querySelectorAll('[data-act="libraryBy"]').forEach(el=>{
      el.classList.toggle('active',el.dataset.arg===key);
      el.setAttribute('aria-pressed',String(el.dataset.arg===key));
    });
    document.querySelector('[data-library-list]').innerHTML=key==='subjects'?librarySubjects(space()):libraryDocuments(space());
  },
  readQuote: arg=>{const [key,where,offset=0]=JSON.parse(arg);return source(key,offset,'',where);},
  exploreGraph: id=>toGraph(id,'flow'),
  exploreShow: id=>{B.exploration=id;return B.showDesk('discoveries');},
  exploreReport: key=>{B.reviewFocus={key};return B.go(4);},
  exploreStart: ()=>{
    const t=last(space());
    modal('自主调查', form('explore',hidden('key',t.id)+
      `<p>试做 r${t.rev} · ${e(t.scope)}</p>`+
      check('authorized','允许 dsh Flash 查阅本次输入、试做稿、当前定义、同案历史原件和通用学习资料。独立验收答案保持隔离。'),
      '开始调查'), 'small-dialog');
  },
  exploreRetest: key=>{
    const s=space(), a=s.investigations.find(v=>v.id===key), t=s.attempts.find(v=>v.id===a.trial);
    modal('按原输入复验', form('exploreRetest',hidden('retestInvestigation',key)+
      `<p>版本验证 r${e(t.rev)} → 当前草稿 r${e(s.rev)}</p><p>${e(t.scope)}</p><blockquote>${e(t.request||'沿用当时的交付要求')}</blockquote>
      <p>系统会校验输入与原件一致。原稿、调查结论和本次对话不参与出稿。两次结果分别保存。</p>`+
      check('consent','允许 Flash 使用当前定义、原输入和原要求重新出稿。')+
      '<label class="tick"><input type="checkbox" name="investigate" checked><span>成稿后另行自主调查本稿、同案历史交付和通用资料。</span></label>',
      '开始复验'),'small-dialog');
  },
  exploreDiscuss: id=>{
    const [key,n]=id.split('/'), a=space().investigations.find(x=>x.id===key);
    const f=a.findings[n];
    modal('讨论这项发现', form('hInterview',hidden('investigation',key)+hidden('finding',n)+
      `<h3>${e(f.title)}</h3><p>${e(f.question||f.why)}</p><small>允许 Flash 根据调查发现和你的答复继续追问。个人对话不会随纪要共享。</small>`,
      '开始访谈'), 'small-dialog');
  },
  exploreEvidence: async id=>{
    const [key,n]=id.split('/');
    const a=await fetchData('investigation',{key});
    const selected=n!=null?a.findings[n].refs:Object.keys(a.evidence);
    modal('调查与证据',proofPanel(a,selected));
  },
});
forms({ exploreNote: data=>update('note',{...data,step:1,finding:Number(data.finding)},()=>{
  B.exploration=data.investigation;
  return B.showDesk('discoveries').then(()=>{
    const row=document.querySelectorAll('.discovery .disc-finding')[Number(data.finding)];
    if(row){row.open=true;row.scrollIntoView({block:'nearest'});}
  });
}), exploreRetest: data=>{
  progress('正在用原始输入复验，请保留此窗口…');
  return update('trial',data,()=>{
    B.exploration='';
    B.reviewFocus={key:last(space())?.id};
    return B.go(4);
  });
}, explore: data=>{
  progress('Agent 正在查阅本次资料、自主取证…');
  return update('investigate',data,()=>{B.exploration='';return B.showDesk('discoveries');});
}});
