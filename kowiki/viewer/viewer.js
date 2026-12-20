(() => {
"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("snapshot").textContent);
const {objects, links, functions, actions, methods, questions, records} = data;
const items = o => Object.entries(o || {});
const keys = o => Object.keys(o || {});
const list = array => Array.isArray(array) ? array : [];
const icons = {
  flow: '<path d="M3 5h4v4H3zM3 15h4v4H3zM17 10h4v4h-4zM7 7h2q3 0 3 3v4q0 3-3 3H7m5-5h5"/>',
  graph: '<circle cx="12" cy="5" r="3"/><circle cx="5" cy="18" r="3"/><circle cx="19" cy="18" r="3"/><path d="M10.5 8 6.5 15m7-7 4 7M8 18h8"/>',
  library: '<path d="M3 4h4v16H3zM9 4h4v16H9zM15 5l3-1 4 15-3 1z"/>',
  cube: '<path d="m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5m-9 5v10M8 4.5l9 5"/>',
  link: '<path d="m10 13 4-4m-6 2-2 2a4 4 0 0 0 6 6l3-3a4 4 0 0 0 0-6M16 13l2-2a4 4 0 0 0-6-6L9 8a4 4 0 0 0 0 6"/>',
  fn: '<path d="M4 9h7m1-5C9 3 8 4 7.4 7L6 17q-.6 4-4 3m11-10 7 8m0-8-7 8"/>',
  bolt:'<path d="M14 2 4 14h7l-1 8 10-12h-7z"/>',
  target:'<circle cx="11" cy="13" r="8.5"/><circle cx="11" cy="13" r="4.5"/><path d="m11 13 6-6 1-4 1 2 3 1-5 1"/>',
  layers:'<path d="m12 3 10 5-10 5L2 8zm-10 9 10 5 10-5M2 16l10 5 10-5"/>',
  clipboard: '<rect x="5" y="4" width="14" height="18" rx="2"/><rect x="9" y="2" width="6" height="4" rx="1"/><path d="m8.5 13.5 2.5 2.5 4.5-5"/>',
  shield:'<path d="M12 2c3 2 6 3 9 3v6c0 5-5 9-9 11-4-2-9-6-9-11V5q4 0 9-3zm-4 10 3 3 5-6"/>',
  lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/>',
  file:'<path d="M6 2h8l5 5v15H5V2zm7 0v6h6M8 12h8m-8 4h6"/>',
  compare:'<path d="M3 7h16l-4-4m6 14H5l4 4M3 7v4m18 6v-4"/>',
  history:'<path d="M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v6l4 2"/>',
  sliders:'<path d="M3 7h4m4 0h10M3 17h10m4 0h4"/><circle cx="9" cy="7" r="2.4"/><circle cx="15" cy="17" r="2.4"/>',
  diamond:'<path d="M10 3a3 3 0 0 1 4 0l7 7a3 3 0 0 1 0 4l-7 7a3 3 0 0 1-4 0l-7-7a3 3 0 0 1 0-4zm2 13v-4m0 0-3-3m3 3 3-3"/>',
  route:'<circle cx="6" cy="18" r="3"/><circle cx="6" cy="5" r="2.5"/><circle cx="18" cy="5" r="2.5"/><path d="M6 15V8m0 7q0-4 6-4t6-3"/>',
  person:'<circle cx="10" cy="7" r="4"/><path d="M3 21v-2a7 6 0 0 1 11-5m0 4 2 2 5-6"/>',
  book:'<path d="M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5Q17 3 12 6zm0 0v14"/>',
  project:'<path d="M2 6a2 2 0 0 1 2-2h5l3 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zm0 4h20"/>',
  db:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
  check:'<path d="m5 12 5 5L20 7"/>',
  done:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  right:'<path d="m9 6 6 6-6 6"/>',
  down:'<path d="m6 9 6 6 6-6"/>',
  arrow:'<path d="M3 12h17m-6-6 6 6-6 6"/>',
  upRight:'<path d="M5 19 19 5M6 5h13v13"/>',
  close:'<path d="M6 6 18 18M6 18 18 6"/>',
  back:'<path d="M20 12H4m7-7-7 7 7 7"/>',
  search:'<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.2"/>',
  flask:'<path d="M9 3h6M10 3v6L3.5 18Q2 21 5 21h14q3 0 1.5-3L14 9V3m-6 11h8"/>',
  expand:'<path d="M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6"/>',
  collapse:'<path d="M9 3v6H3m18 0h-6V3M3 15h6v6m6 0v-6h6"/>',
  grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>'
};

const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const icon = (name, size=18) => `<svg class="icon" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24">${Object.hasOwn(icons, name) ? icons[name] : icons.cube}</svg>`;
const run = (op, ref="") => `data-do="${op}" data-ref="${esc(ref)}"`;
const raw = value => (value === undefined || value === null || value === "") ? "待核" :
  typeof value === "object" ? JSON.stringify(value) : typeof value === "boolean" ? (value ? "是" : "否") : String(value);
const pretty = value => esc(raw(value));
const shortId = key => String(key || "").split(".").pop();
const owner = key => String(key || "").split(".")[0];
const root = property => String(property || "").split(".").slice(0, -1).join(".");
const definition = (group, id) => Object.hasOwn(data[group] || {}, id) ? data[group][id] : {};
const field = name => {
  const fields=definition("objects",root(name)).properties || {};
  return Object.hasOwn(fields,shortId(name)) ? fields[shortId(name)] : {};
};
const fieldLabel = name => field(name).label || shortId(name);
const label = (group,id) => {
  const entry = definition(group,id);
  if (group==="links") return entry.label || (entry.role==="input" ? "读取" : entry.role==="output" ? "影响" : entry.name);
  return entry.label || entry.aliases?.[0] || entry.does || entry.title || shortId(id);
};
const objName = id => label("objects",id);
const statusNames = {current:"已确认",draft:"草稿",retired:"已替代",revoked:"已撤销",stale:"需复核",
                     pending:"待核",proposal:"未审批建议",replay:"回放结果",trial:"条件推演",definition:"定义",candidate:"候选"};
const scopeName = scope => scope ? `${({site:"站点",scenario:"场景",project:"项目",batch:"批次",source:"来源"})[scope.kind] || scope.kind} ${scope.id}` : "";
const tag = state => `<span class="state ${state}">${state==="current"?icon("done",15):""}${statusNames[state]}</span>`;
const groups = {
  objects:["对象","cube","blue","业务中需要识别或引用的事物，包含需要追溯的决策。"],
  links:["链接","link","teal","连接两个对象，注明方向和关系所表达的含义。"],
  functions:["函数","fn","violet","声明可检查的约束、可复算的数量及其读取的属性。"],
  actions:["动作","bolt","orange","描述可以采取的处理、前提条件和交付内容。"]
};
const tabs = {flow:["决策流","flow"], graph:["本体图谱","graph"], library:["概念目录","library"]};
const isDecision = id => objects[id]?.role === "decision";
const related = id => items(links).filter(([,l]) => [l.from,l.to].includes(id));
const methodsFor = id => items(methods).filter(([,m]) => m.applies_to.includes(id));
const decisionIds = keys(objects).filter(isDecision);
const structural = decisionIds.map(id => ({
  id:"definition:"+id, decision:id, state:data.selection.candidate?"candidate":"definition"
}));
const rank = r => ["current","proposal","replay","pending","draft","stale","revoked","retired"].indexOf(r.state);
const rows = [...records].sort((a,b) => rank(a)-rank(b));
const choices = [...rows, ...structural.filter(r => !rows.some(v=>v.decision===r.decision))];
const state = {tab:choices.length?"flow":keys(objects).length?"graph":"library",
               row:choices[0], node:choices[0]?.decision || keys(objects)[0], trial:-1, compare:false,
               group:"objects", query:""};
const current = () => data.trials?.[state.trial] || state.row;
const previous = () => rows.find(r => r.id===state.row?.supersedes);
const questionFor = r => questions[r?.question] || {};
const rowTitle = r => questionFor(r).question || objName(r.decision) || r.id;
const equal = (a,b) => JSON.stringify(a) === JSON.stringify(b);
const moduleVersion = m => data.modules[m] === "candidate" ? "候选" : `v${data.modules[m] || "—"}`;
const typeNames = {integer:"整数",number:"数值",string:"文本",boolean:"布尔",array:"列表",object:"对象"};
const isStructural = r => ["candidate","definition"].includes(r.state);
const adviceFor = r => data.guidance[owner(r.question || r.decision)];
const dependents = r => r.state==="trial" ? [] : rows.filter(other=>list(other.premises).includes(r.id));
const operations = {distinct:"去重计数",count:"统计行数",single:"读取唯一值",sum:"求和",histogram:"分组计数"};
const queryName = q => [q.field,operations[q.op]].filter(Boolean).join(" · ");
const predicates = e => items(e.query.where).map(([k,v])=>
  k+" = "+(v==="$scope" && e.scope? e.scope.slice(e.scope.indexOf(":")+1) : v===null?"空值":raw(v))).join("，");
const versionLabel = r => {
  const position = rows.filter(x=>x.decision===r.decision && equal(x.scope,r.scope) && x.status==="confirmed");
  const named = data.example && r.status==="confirmed" && position.length===2;
  return named ? (r.state==="current" ? "修订版" : "初版") : data.example && r.status==="draft" ? "草稿" : r.id;
};

function bar() {
  $("navigation").innerHTML = items(tabs).filter(([id])=>id!=="flow"||choices.length).map(([id,[name,glyph]]) =>
    `<button ${run("tab",id)} ${id===state.tab?'aria-current="page"':''}>${icon(glyph)}${name}</button>`).join("");
  const source = data.example?"合成示例":data.run?"回放 · "+data.run:data.selection.candidate?"候选 · "+data.selection.candidate:
                 data.project?"项目 · "+data.project:"版本锁 · "+data.selection.lock;
  $("source-tools").innerHTML = `<button class="source-btn" ${run("source")} aria-label="查看版本和来源">
    ${icon(data.example?"flask":data.selection.lock?"lock":"db",16)}<span>${esc(source)}</span>${icon("down",14)}</button>
    <button class="round" aria-label="阅读说明" ${run("help")}>${icon("info",19)}</button>`;
}

const btn = (op, ico, name, on=false) => `<button class="btn ${on?"selected":""}" ${run(op)}
  aria-pressed="${on}">${icon(ico,17)}${name}</button>`;
const crumb = (...words) => `<div class="crumb">${icon("project",15)}${words.filter(Boolean).map(esc).join(icon("right",13))}</div>`;
const project = data.title || data.project || (data.selection.lock ? "版本锁 " + data.selection.lock : "候选 " + data.selection.candidate);

function heading() {
  const row = current();
  const parent = previous();
  const compare = parent && !(data.example && parent.status==="draft") && state.trial<0;
  const choose = choices.length>1 && state.trial<0;
  const title = rowTitle(row);
  const text = questionFor(row).acceptance || objects[row.decision]?.description;
  const pickerLabel = data.example ? `${versionLabel(state.row)} · ${state.row.state==="current"?"当前":"历史"}` :
                      records.length ? "切换记录" : "切换决策";
  return `<div class="page-head">
    <div class="title-block">
      ${crumb(project,scopeName(row.scope),data.run?"评审稿":null)}
      <div class="title-line"><h1>${esc(title)}</h1>${tag(row.state)}</div>
      ${text?`<p>${esc(text)}</p>`:""}
    </div>
    <div class="actions">
      ${choose ? `<button class="btn" ${run("pick")}>${icon(data.example?"history":"layers",17)}${esc(pickerLabel)}${icon("down",14)}</button>`:""}
      ${compare ? btn("compare","compare",state.compare?"退出对比":"对比修订",state.compare) : ""}
      ${data.trials?.length && state.row.id===data.trials[0].id ? `<button class="btn primary" ${run("trialMode")} aria-pressed="${state.trial>=0}">${icon(state.trial>=0?"back":"sliders",17)}${state.trial>=0?"返回记录":"条件推演"}</button>`:""}
    </div>
  </div>`;
}

function inputRows(row) {
  if (!isStructural(row)) return row.evidence || [];
  const oid=row.decision, fields=new Map();
  const add=(prop, ref, name) => {
    if (!fields.has(prop)) fields.set(prop,{property:prop,label:name,link:ref,definition:true});
  };
  for (const [id,l] of related(oid)) {
    if (l.role==="input" && l.from===oid || l.role==="output" && l.to===oid) {
      const target = l.from===oid ? l.to : l.from;
      const reads = target===l.to ? keys(l.fields) : [];
      if (reads.length) reads.forEach(k=>add(target+"."+k,id,fieldLabel(target+"."+k)));
      else fields.set("link:"+id,{object:target,label:l.as_role||objName(target),link:id,definition:true});
    }
  }
  for (const fn of boundFunctions(row)) {
    for (const prop of functions[fn].reads) if (root(prop)!==oid) add(prop,null,fieldLabel(prop));
  }
  return Array.from(fields.values());
}

const inputValue = e => Object.hasOwn(e,"value")?e.value:e.quote;
const inputName = e => e.label || e.header || (e.query && queryName(e.query)) || fieldLabel(e.property) || e.source || e.ref || "输入依据";
const sourceText = e => e.hypothetical ? "推演条件" : e.definition ? objName(root(e.property) || e.object) :
  [e.sourceLabel || e.ref || (e.source ? e.source+"@"+e.version : ""), e.location].filter(Boolean).join(" · ");
const identity = e => e.property || [e.ref||e.source,e.location,e.label].join("|");
const changeOld = (a,b) => state.compare && a!==undefined && !equal(a,b) ?
  `<span class="old">${pretty(a)}${icon("arrow",14)}</span>` : "";
const measure = (val,unit) => `<strong>${pretty(val)}</strong>${unit && val!=null?`<small>${esc(unit)}</small>`:""}`;

function inputCard(e,i) {
  const val=inputValue(e), src=sourceText(e);
  const note=typeof val==="string" && val.length>8;
  const matched=e.query && !Object.hasOwn(e,"value") && !e.pending;
  const prior=state.compare ? previous().evidence.find(entry=>identity(entry)===identity(e)) : null;
  const changed=prior && !equal(e,prior);
  return `<button class="node input-card ${changed?"changed":""} ${note?"text-value":""}" ${run("input",i)} data-input="${i}">
      <span class="tile blue">${icon(e.icon || (e.definition?"cube":"file"),20)}</span>
      <span class="input-text"><b>${esc(inputName(e))}</b><small>${esc(src)}</small></span>
      ${e.definition ? icon("right",16):`<span class="value ${val==null&&!matched?"missing":""}">
         ${prior?changeOld(inputValue(prior),val):""}${matched?measure(e.matched,"行"):measure(val,e.unit)}</span>`}
    </button>`;
}

const empty = line => `<div class="empty">${esc(line)}</div>`;
function boundFunctions(r) {
  const obj=objects[r.decision] || {};
  const aids=r.action ? [r.action] : list(obj.actions);
  return [...new Set([...list(obj.functions), ...aids.flatMap(id=>list(actions[id]?.criteria))])];
}

function logicCard(r) {
  const ids=boundFunctions(r);
  const checks=ids.filter(id=>functions[id].kind==="check");
  const calcs=ids.filter(id=>functions[id].kind==="calculation");
  const advice = adviceFor(r);
  const methodsHere=methodsFor(r.decision);
  const section = (ico,name,detail,op,ref="",body="") =>
    `<button class="logic-step" ${run(op,ref)}>
      <span class="step-glyph">${icon(ico,17)}</span>
      <span class="step-copy"><b>${esc(name)}</b>${detail?`<span>${esc(detail)}</span>`:""}${body}</span>
      ${icon("right",15)}</button>`;
  const steps = [];
  for(const id of checks) {
    steps.push(section("shield",label("functions",id),r.check || functions[id].statement,"functions",id));
  }
  const source=list(r.evidence).find(e=>e.query);
  if (r.kind==="mapping" && source) {
    const where=predicates(source);
    steps.push(section("db",queryName(source.query),
      (where?"筛选条件为 "+where+"。":"")+`匹配 ${source.matched} 行，缺值 ${source.missing} 行。`,"input",r.evidence.indexOf(source)));
  } else if (r.kind==="fact") {
    steps.push(section("file","引用原值","直接引用所选版本中的原文或表格值。","input",0));
  }
  if(r.choice||r.rationale) {
    steps.push(section("route",r.state==="pending"?"待核原因":r.kind==="proposal"?"建议理由":r.state==="trial"?"推演取舍":"本次取舍",
                       r.choice || r.rationale,"reason"));
  } else if (!steps.length && (advice || methodsHere.length)) {
    steps.push(section("book","判断思路",advice || methodsHere[0][1].title,"reason"));
  }
  if(isStructural(r)) {
    const relatedQuestions=items(questions).filter(([,q])=>q.object===r.decision);
    relatedQuestions.forEach(([id,q]) => steps.push(section("clipboard","验收条件",q.acceptance,"question",id)));
  }
  for(const id of calcs) {
    const trace = r.working?.function===id ? r.working : null;
    if(r.state==="trial" && !trace) {
      steps.push(section("fn","暂停计算","前提未确认，无法确定新增量。","functions",id));
    } else {
      const working = trace ? `<span class="working">${esc(trace.expression)}</span>` : "";
      steps.push(section("fn",label("functions",id),trace?.label || functions[id].statement,"functions",id,working));
    }
  }
  if(!steps.length) steps.push(empty("未绑定判断方法或计算函数"));
  const unbound = isDecision(r.decision) && !ids.length && keys(functions).length;
  const reference = methodsHere.length || advice;
  return `<div class="logic-card node" id="logic">
     <div class="logic-banner">
       ${icon("diamond",24)}<b>${isDecision(r.decision)?"决策点":"交付依据"}</b>
       ${reference ? `<button ${run("reason")}>${icon("book",15)}查看方法${icon("right",13)}</button>`:""}
     </div>
     <div class="logic-steps">${steps.join("")}</div>
     ${unbound?`<button class="unbound" ${run("objects",r.decision)}>${icon("info",15)}此决策点未绑定函数${icon("right",14)}</button>`:""}
   </div>`;
}

function resultCard(row) {
  const obj=objects[row.decision] || {};
  const pairs = items(row.result);
  const heading = row.parts && pairs.find(([name])=>!row.parts.includes(name));
  const values = pairs.filter(pair=>pair!==heading);
  const quantity = (key, v) => {
    const old = state.compare ? previous().result?.[key] : undefined;
    return `<span class="metric" data-field="${esc(key)}"><span class="field-label">${esc(row.labels?.[key]||obj.properties?.[key]?.label||key)}</span>
      <span class="measure">${changeOld(old,v)}${measure(v,obj.properties?.[key]?.unit || row.unit)}</span></span>`;
  };
  let bar="";
  if(row.parts) {
    const [a,b] = row.parts.map(k=>row.result[k]);
    if (Number.isInteger(a+b) && a+b>0 && a+b<31) {
      bar=`<span class="parts" aria-hidden="true">${Array.from({length:a+b},(_,i)=>`<i class="${i<a?"taken":"added"}"></i>`).join("")}</span>`;
    }
  }
  const summary = heading ? heading[1] : row.state==="pending" || row.state==="trial" && !values.length ? "待确认" :
                  isStructural(row)?"结果属性":row.state==="revoked"?"已撤销":row.state==="proposal"?"建议结果":
                  row.kind==="mapping"?"统计结果":row.kind==="fact"?"引用结果":"决策结果";
  let content = values.map(([key,v])=>quantity(key,v)).join("");
  if (!values.length) {
    const fields = keys(obj.properties).map(name=>obj.properties[name].label || name);
    content = `<span class="notice">${esc(isStructural(row) ? fields.join(" · ") || "尚未定义结果属性" :
      list(row.uncertainties)[0] || (row.state==="revoked" ? "该记录没有生效结果。" : "依据不足，暂不形成确定值。"))}</span>`;
  }
  const warning=!values.length && !isStructural(row);
  return `<button class="result-card node ${warning?"warning":""}" id="result" ${run("result")}>
    <span class="result-title">${icon(warning?"info":isStructural(row)?"cube":row.state==="current"?"done":"layers",19)}
      <b>${esc(summary)}</b>${icon("upRight",16)}</span>
    <span class="metrics ${row.parts?"split":""}">${content}</span>${bar}
  </button>`;
}

function downstream(id) {
  const queue = [id], seen = new Set(), paths = [];
  for (const at of queue) {
    if (seen.has(at)) continue;
    seen.add(at);
    for (const [key,link] of items(links)) {
      if (link.from!==at || link.role!=="output") continue;
      paths.push([key,link]);
      queue.push(link.to);
    }
  }
  return paths;
}

// A reads B is drawn as B → A only in the flow. Record dependencies use
// explicit premise IDs, never a guess based on matching object types.
const readers = id => related(id).filter(([,l]) =>
  l.role==="input" && l.to===id && l.from!==id && isDecision(l.from));
const parallel = (heading,buttons) => buttons.length ? `<div class="parallel">
    <span>${esc(heading)}</span>${buttons.join("")}</div>` : "";

function outputColumn(row) {
  const chosen = actions[row.action];
  const paths=downstream(row.decision);
  const delivered = list(row.sections);
  const extras=[];
  if(chosen) extras.push(`<button class="node output-step" ${run("actions",row.action)}>
    <span class="tile orange">${icon("bolt",19)}</span><span><small>${row.state==="trial"?"拟采取动作":"所选动作"}</small>
    <b>${esc(chosen.does || label("actions",row.action))}</b></span>${icon("right",15)}</button>`);
  if(delivered.length || paths.length || chosen?.outputs?.length) {
    const showPaths = !row.trialOnlyOutput && !delivered.length;
    const preview = delivered.length ? delivered : showPaths && paths.length ?
      paths.slice(0,2).map(([,l]) => objName(l.to)) : list(chosen?.outputs);
    extras.push(`<button class="node output-step" ${run("outputs")}>
      <span class="tile teal">${icon("file",19)}</span><span>
      <small>${delivered.length?"引用章节":row.trialOnlyOutput?"待核输出":row.state==="current"?"影响交付":"可能影响"}</small>
      <b>${preview.map(esc).join(showPaths && paths.length===2 && paths[0][1].to===paths[1][1].from ? icon("arrow",15):" · ")}${showPaths && paths.length>2?" …":""}</b></span>${icon("right",15)}</button>`);
  }
  const nextRows=dependents(row).map(next=>
    `<button class="node output-step" ${run("record",next.id)}>
      <span class="tile teal">${icon("diamond",19)}</span><span>
      <small>${esc(scopeName(next.scope))} · ${statusNames[next.state]}</small>
      <b>${esc(rowTitle(next))}</b></span>${icon("right",15)}</button>`);
  const alternatives=isStructural(row) ? list(objects[row.decision].actions).map(aid=>
    `<button class="node output-step" ${run("actions",aid)}>
      <span class="tile orange">${icon("bolt",19)}</span><span>
      <b>${esc(label("actions",aid))}</b></span>${icon("right",15)}</button>`) : [];
  const uses=isStructural(row) ? readers(row.decision).map(([id,l])=>
    `<button class="node output-step" ${run("links",id)}>
      <span class="tile teal">${icon("diamond",19)}</span><span>
      <b>${esc(objName(l.from))}</b></span>${icon("right",15)}</button>`) : [];
  return resultCard(row)+extras.map(step=>`<div class="join" aria-hidden="true"></div>${step}`).join("")+
    parallel("下游决策",nextRows)+parallel("读取此结果的决策点",uses)+parallel("可选动作",alternatives);
}

function categoryButtons(active=false) {
  return items(groups).map(([key,[name,glyph,color]]) =>
    `<button ${run("group",key)} class="category ${color} ${active && key===state.group?"is-active":""}">
      ${icon(glyph,18)}${name}<strong>${keys(data[key]).length}</strong></button>`).join("");
}

function footer() {
  return `<div class="canvas-foot"><div class="categories">${categoryButtons()}</div>
    <button class="plain" ${run("source")}>${icon(data.selection.lock?"lock":"layers",15)}
    ${esc(data.selection.lock ? "版本锁 · "+data.selection.lock : "候选 · "+data.selection.candidate)}${icon("right",14)}</button></div>`;
}

function renderFlow() {
  const row=current(), inputs=inputRows(row);
  const stages = [["决策输入","inputs"],["判断逻辑","center"],["决策输出","outputs"]];
  let mode="";
  if(state.trial>=0) {
    mode=`<div class="mode-bar"><b>${icon("sliders",17)}切换条件</b>
      <div class="options">${data.trials.map((t,i)=>`<button ${run("trial",i)} aria-pressed="${state.trial===i}">${esc(t.title)}</button>`).join("")}</div>
      <span>仅作演示，不改变记录</span></div>`;
  } else if (state.compare) {
    mode=`<div class="mode-bar"><b>${icon("history",17)}${esc(versionLabel(previous()))}${icon("arrow",17)}${esc(versionLabel(row))}</b>
      <span>旧值以灰色显示，突出显示本次变化。</span><button class="plain" ${run("diff")}>查看全部差异${icon("right",14)}</button></div>`;
  }
  const before = inputs.map(inputCard);
  for(const id of list(row.premises)) {
    const parent=rows.find(r=>r.id===id);
    if(parent) before.push(`<button class="node input-card" ${run("record",parent.id)}>
      <span class="tile teal">${icon("diamond")}</span><span class="input-text"><b>${esc(rowTitle(parent))}</b><small>上游决策 · ${esc(id)} · ${statusNames[parent.state]}</small></span>${icon("right",15)}</button>`);
  }
  for (const [index,node] of list(row.chain).entries()) {
    before.push(`<button class="node input-card" ${run("chain",index)}>
      <span class="tile teal">${icon("diamond")}</span><span class="input-text"><b>${esc(node.id)}</b><small>前提记录 · ${node.evidence.length} 条依据</small></span>${icon("right",15)}</button>`);
  }
  if (row.outside) before.push(empty(`另有 ${row.outside} 条前提不在本次快照中`));
  const columns = [before.join("") || empty("尚未关联输入依据"),logicCard(row),outputColumn(row)];
  const content=stages.map(([name,cl],i)=>`<div class="stage ${cl}">
      <div class="stage-title"><span>0${i+1}</span><h2>${name}</h2></div>
      <div class="stack">${columns[i]}</div>
    </div>`).join("");
  return `${heading()}${mode}
    <section class="canvas" aria-label="从输入到结果">
      <div class="board" id="board"><svg id="wires" aria-hidden="true"></svg>${content}</div>
      ${footer()}
    </section>`;
}

function wires() {
  if ($("map")) return mapWires();
  const board = $("board");
  if(!board) return;
  const svg=$("wires");
  const rect=board.getBoundingClientRect();
  const less=board.querySelector(".stage.inputs").getBoundingClientRect();
  const mid=$("logic").getBoundingClientRect();
  const after=$("result").getBoundingClientRect();
  const before=Array.from(board.querySelectorAll(".inputs .node"));
  const wires=[];
  if (less.right > mid.left) {
    svg.innerHTML="";
    return;
  }
  const path=(start,end,y1,y2,side,idx) => {
    const x=start-rect.left, x2=end-rect.left;
    const a=y1-rect.top, b=y2-rect.top, h=(x2-x)*.48;
    const d=`M${x},${a} C${x+h},${a} ${x2-h},${b} ${x2-6},${b}`;
    return `<g class="wire ${side}" data-wire="${idx}"><path d="${d}"/><circle cx="${x}" cy="${a}" r="3.4"/>
            <path class="arrow" d="M${x2-9} ${b-4.7} L${x2-1} ${b} L${x2-9} ${b+4.7}Z"/></g>`;
  };
  const center=mid.top+mid.height/2;
  before.forEach((el,i)=>{
    const {right,top,height} = el.getBoundingClientRect();
    const y=top+height/2-rect.top, target=center-rect.top;
    const x=right-rect.left, end=mid.left-rect.left, joint=x+(end-x)*.48;
    const bend=Math.min(16, (end-x)*.22, Math.abs(target-y)/2);
    const step=Math.sign(target-y)*bend;
    const d=`M${x},${y} H${joint-bend} Q${joint},${y} ${joint},${y+step}
      V${target-step} Q${joint},${target} ${joint+bend},${target} H${end-5}`;
    wires.push(`<g class="wire wire-input" data-wire="${i}"><path d="${d}"/><circle cx="${x}" cy="${y}" r="3.4"/></g>`);
  });
  if (before.length) {
    const x=mid.left-rect.left-1, y=center-rect.top;
    wires.push(`<g class="wire"><path class="arrow" d="M${x-8} ${y-5} L${x} ${y} L${x-8} ${y+5}Z"/></g>`);
  }
  wires.push(path(mid.right,after.left,center,after.top+after.height*.54,"wire-output","out"));
  svg.innerHTML=wires.join("");
}

// The map keeps ontology link directions, including reads from a decision to its resource.
const relationName = l => l.label || (l.role==="input" ? "读取" : l.role==="output" ? "影响" : l.name);

// Bend only the part closest to the center, so the label stays on its own line.
// On narrow screens all cards connect to a vertical rail below the focus.
function mapWires() {
  const map=$("map"), bounds=map.getBoundingClientRect();
  const center=map.querySelector(".focus-node").getBoundingClientRect();
  const compact=getComputedStyle(map).display==="flex";
  const paths=[], rail=center.left-bounds.left+10;
  const groups=Array.from(map.querySelectorAll(".graph-column"));
  let endY=0;
  for(const group of groups) {
    const nodes=Array.from(group.querySelectorAll(".neighbor"));
    const rects=nodes.map(node=>node.querySelector(".neighbor-card").getBoundingClientRect());
    const offset=rects.some(box=>box.top+box.height/2<center.top+12 || box.top+box.height/2>center.bottom-12);
    nodes.forEach((node,i)=>{
      const box=rects[i];
      const left=!compact && node.classList.contains("left");
      const d=left?-1:1;
      const x1=compact?rail:(left?center.left:center.right)-bounds.left;
      const x2=(left?box.right:box.left)-bounds.left;
      const y2=box.top+box.height/2-bounds.top;
      const y1=compact || !offset ? y2 : center.top-bounds.top+center.height*(i+1)/(nodes.length+1);
      const bend=(x2-x1)*.28;
      const toNeighbor=node.dataset.out==="true";
      const tip=toNeighbor?x2:x1, y=toNeighbor?y2:y1, back=tip+(toNeighbor?-d:d)*8;
      paths.push(`<g><path d="M${x1},${y1} C${x1+bend},${y1} ${x1},${y2} ${x1+bend},${y2} H${x2}"/>
        <path class="arrow" d="M${back},${y-4.5} L${tip},${y} L${back},${y+4.5}Z"/></g>`);
      endY=Math.max(endY,y2);
    });
  }
  if (compact && endY) paths.push(`<path d="M${rail} ${center.bottom-bounds.top} V${endY}"/>`);
  $("map-wires").innerHTML=paths.join("");
}

function neighbor(id,link) {
  const fromFocus = link.from===state.node;
  const other=fromFocus ? link.to : link.from;
  const side=link.role==="input" ? (fromFocus?"left":"right") : (fromFocus?"right":"left");
  return {id,other,link,side,fromFocus};
}

function objectTile(n) {
  const obj=objects[n.other];
  const desc=keys(obj.properties).map(k=>obj.properties[k].label || k).join(" · ") || obj.description || obj.identity;
  return `<div class="neighbor ${n.side}" data-out="${n.fromFocus}">
    <button class="node neighbor-card" ${run("focus",n.other)}>
      <span class="tile ${isDecision(n.other)?"teal":"blue"}">${icon(isDecision(n.other)?"diamond":"cube",20)}</span>
      <span><small>${esc(n.link.as_role && n.link.as_role!==objName(n.other) ? n.link.as_role : owner(n.other))}</small><b>${esc(objName(n.other))}</b></span>
      ${icon("right",16)}
      ${desc?`<span class="n-desc">${esc(desc)}</span>`:""}
    </button>
    <button class="edge" ${run("links",n.id)} aria-label="${esc(objName(n.link.from)+" "+relationName(n.link)+" "+objName(n.link.to))}">
      <span>${esc(relationName(n.link))}</span>
    </button>
  </div>`;
}

function renderGraph() {
  if (!keys(objects).length) return `<div class="page-head"><h1>本体图谱</h1></div>${empty("当前版本未定义对象，可在概念目录中查看其余定义。")}`;
  const id=state.node;
  const obj=objects[id];
  const neighbors=related(id).map(([key,l])=>neighbor(key,l));
  const left=neighbors.filter(n=>n.side==="left"), right=neighbors.filter(n=>n.side==="right");
  const decision = state.row?.decision===id ? state.row : choices.find(r=>r.decision===id);
  const extra=keys(objects).filter(k=>k!==id&&!neighbors.some(n=>n.other===k));
  const properties=items(obj.properties).map(([name,spec])=>`<div class="graph-field">
    <span>${esc(spec.label||name)}</span><small>${esc([typeNames[spec.type]||spec.type,spec.unit].filter(Boolean).join(" · ") || "未注明")}</small></div>`).join("");
  const refs=[...obj.functions.map(f=>["functions",f]),...obj.actions.map(a=>["actions",a])];
  const core=`<article class="node focus-node">
    <button class="focus-title" ${run("objects",id)}>
      <span class="tile">${icon(isDecision(id)?"diamond":"cube",24)}</span>
      <span><small>${isDecision(id)?"决策对象":"对象"} · ${esc(owner(id))}</small><b>${esc(objName(id))}</b></span>
      ${icon("upRight",17)}
    </button>
    ${obj.description||obj.identity ? `<p>${esc(obj.description||obj.identity)}</p>`:""}
    ${properties?`<div class="graph-fields">${properties}</div>`:""}
    ${refs.length?`<div class="graph-refs">${refs.map(([kind,k])=>`<button class="related-chip ${groups[kind][2]}" ${run(kind,k)}>${icon(groups[kind][1],15)}${esc(label(kind,k))}</button>`).join("")}</div>`:""}
  </article>`;
  const column=(nodes,desc)=>`<div class="graph-column">${nodes.map(objectTile).join("") || `<p class="no-edge">${desc}</p>`}</div>`;
  return `<div class="page-head">
      <div class="title-block">${crumb(project,"本体定义")}<h1>本体图谱</h1>
        <p>箭头从链接的起点指向终点。选择相邻对象，展开它的关系。</p></div>
      <div class="actions">
        <button class="btn" ${run("nodeList")}>${icon("graph",17)}选择中心对象${icon("down",14)}</button>
        ${decision?`<button class="btn primary" ${run("record",decision.id)}>${icon("flow",17)}查看决策流</button>`:""}
      </div>
    </div>
    <section class="graph-board" aria-label="对象与直接链接">
      <div class="graph-area" id="map">
        <svg id="map-wires" aria-hidden="true"></svg>
        ${column(left,"暂无其他输入或入向链接")}
        ${core}
        ${column(right,"暂无其他出向链接")}
      </div>
      ${extra.length?`<div class="adjacent"><small>其他对象</small>${extra.map(k=>`<button ${run("focus",k)}>${icon(isDecision(k)?"diamond":"cube",15)}${esc(objName(k))}</button>`).join("")}</div>`:""}
      ${footer()}
    </section>`;
}

function libraryEntries() {
  const term=state.query.trim().toLowerCase();
  const group=state.group;
  const entries=items(data[group]).filter(([id,entry])=>[id,label(group,id),entry.name,entry.description,
      entry.statement,entry.aliases,...(group==="links"?[objName(entry.from),objName(entry.to)]:[]),
      ...items(entry.properties).flatMap(([name,spec])=>[name,spec.label])].join(" ").toLowerCase().includes(term));
  if(!entries.length) return empty(term?"没有符合条件的定义。":"当前版本没有此类定义。");
  const rows=entries.map(([key,entry])=>{
    const meta=groups[group];
    const fields=items(entry.properties).map(([name,spec])=>spec.label || name);
    const summary={
      objects:fields.join(" · ") || entry.description || entry.identity || "无属性",
      links:objName(entry.from)+" → "+objName(entry.to),
      functions:entry.statement || list(entry.reads).map(fieldLabel).join(" · ") || "未声明读取属性",
      actions:list(entry.outputs).join(" · ") || entry.does || "未声明输出"
    }[group];
    const caption=group==="links"?entry.name:shortId(key);
    const name=label(group,key);
    return `<button class="definition-row" ${run(group,key)}>
      <span class="tile ${meta[2]}">${icon(meta[1],19)}</span>
      <span><b>${esc(name)}</b>${group==="objects" && isDecision(key)?'<span class="object-role">决策</span>':""}
        ${caption!==name?`<small>${esc(caption)}</small>`:""}</span>
      <span class="definition-summary">${esc(summary)}</span>
      <span class="module-label">${esc(entry.module || owner(key))}</span>
      ${icon("right",16)}</button>`;
  }).join("");
  return `<div class="table-title">
    <span>${groups[group][0]}名称</span><span>${({objects:"属性与说明",links:"起点 → 终点",functions:"计算或核验口径",actions:"输出与用途"})[group]}</span>
    <span>所属模块</span></div>${rows}`;
}

function renderLibrary() {
  return `<div class="page-head">
    <div class="title-block">${crumb(project,"本体定义")}<h1>概念目录</h1><p>${groups[state.group][3]}</p></div>
  </div>
  <div class="directory">
    <div class="dir-bar"><div class="categories">${categoryButtons(true)}</div>
      <label class="search">${icon("search",17)}<input id="query" type="search" aria-label="搜索当前类别" placeholder="搜索${groups[state.group][0]}" value="${esc(state.query)}"></label>
    </div>
    <div id="entries">${libraryEntries()}</div>
  </div>`;
}

// Drawers are detailed projections of one input, definition or result.
const block = (title,content) => content ? `<section class="detail-block"><h3>${esc(title)}</h3>${content}</section>` : "";
const para = text => text ? `<p class="para">${esc(text)}</p>` : "";
const notes = array => list(array).map(para).join("");
const pairs = rows => `<dl class="fields">${rows.filter(([,v])=>v!==undefined && v!=="" && v!==null)
  .map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${pretty(v)}</dd></div>`).join("")}</dl>`;
const jump = (op,ref,caption,glyph="arrow",aside="") =>
  `<button class="jump" ${run(op,ref)}>${icon(glyph,17)}<span>${esc(caption)}${aside?`<small>${esc(aside)}</small>`:""}</span>${icon("right",16)}</button>`;
const defJump = (group,id,aside="") => jump(group,id,label(group,id),groups[group][1],aside);
const defList = (group,ids) => [...new Set(list(ids))].map(id=>defJump(group,id)).join("");
const goGraph = id => jump("focus",id,"在图谱中查看"+objName(id),"graph");
const objField = (key, suffix="") => jump("objects",root(key),fieldLabel(key)+suffix,"cube",objName(root(key))+" · "+key);
function recordedValue(key) {
  const row=current(), name=shortId(key);
  const candidates=list(row.evidence).filter(e=>e.property===key);
  const values=candidates.map(inputValue);
  if (root(key)===row.decision && Object.hasOwn(row.result || {},name)) values.push(row.result[name]);
  if (values.length>1) return " · 多项取值，需核对";
  if (!values.length) return "";
  const unit=field(key).unit || candidates[0]?.unit;
  return " · "+raw(values[0])+(values[0]!=null && unit?" "+unit:"");
}
function safeMethod(body) {
  const parts=[];
  let paragraph="";
  const flush=()=>{if(paragraph) parts.push(para(paragraph));paragraph="";};
  for (const line of String(body||"").split(/\r?\n/).map(s=>s.trim())) {
    if (!line || /^(#{1,6}|[-*]|\d+[.)])\s/.test(line)) {
      flush();
      if (line.startsWith("# ")) continue;
      if (line.startsWith("## ")) parts.push(`<h3>${esc(line.slice(3))}</h3>`);
      else if(line) parts.push(para(line));
    } else paragraph+=/[a-z0-9]$/i.test(paragraph) && /^[a-z0-9]/i.test(line)?" "+line:line;
  }
  flush();
  return parts.join("");
}

function definitionInfo(kind,id) {
  const d = definition(kind,id);
  const module=d.module || owner(id);
  const details=pairs([["标识",kind==="links" ? d.name : id],["模块",module+" · "+moduleVersion(module)]]);
  const involved = keys(objects).filter(k=>list(objects[k][kind]).includes(id));
  let title=label(kind,id), body="", heading=groups[kind][0];
  if(kind==="objects") {
    if(isDecision(id)) heading="对象 · 决策点";
    const target = state.row?.decision===id ? state.row : choices.find(r=>r.decision===id);
    const fields=items(d.properties).map(([k,s])=>[
        s.label || k, [typeNames[s.type] || s.type || "未注明类型",s.unit,s.required?"必填":"",s.label?k:"",s.description].filter(Boolean).join(" · ")
    ]);
    body=para(d.description) + details + block("身份依据",para(d.identity)) +
      block("属性",fields.length ? pairs(fields):"") +
      block("继承自",defList("objects",d.parents)) +
      block("直接链接",related(id).map(([key,l])=>defJump("links",key,objName(l.from)+" → "+objName(l.to))).join("")) +
      block("函数",defList("functions",d.functions)) + block("动作",defList("actions",d.actions)) +
      block("交付问题",items(questions).filter(([,q])=>q.object===id).map(([k,q])=>jump("question",k,q.question,"clipboard")).join("")) +
      block("适用方法",methodsFor(id).map(([k,m])=>jump("method",k,m.title||k,"book")).join("")) +
      block("查看关联",goGraph(id)+(target ? jump("record",target.id,"查看决策流","flow") : ""));
  }
  if(kind==="links") {
    body=defJump("objects",d.from,"链接起点")+defJump("objects",d.to,"链接终点")+details +
      pairs([["用途",({input:"作为判断输入",output:"影响下游结果"})[d.role] || d.role],
             ["角色",d.as_role],["约束",d.qualification],["基数",d.cardinality],["引用",d.takes]]) +
      block("读取的属性",keys(d.fields).map(k=>objField(d.to+"."+k)).join(""))+
      block("图谱",goGraph(d.from));
  }
  if(kind==="functions") {
    heading=d.kind==="check"?"函数 · 约束核验":"函数 · 计算";
    const row=current();
    const context=state.tab==="flow" && !isStructural(row) && boundFunctions(row).includes(id);
    const worked = row?.working;
    const showField=key=>objField(key,context?recordedValue(key):"");
    body=para(d.statement) +
      (context && worked?.function===id ? block("本次代入",para(worked.label)+`<p class="working">${esc(worked.expression)}</p>`):"") +
      (context && d.kind==="check" ? block("本次条件",para(row.check)):"") +
      block(context?"读取的属性与已知值":"读取的属性",d.reads.map(showField).join("")) +
      block("返回属性",d.returns?showField(d.returns):"") +
      block("适用条件",d.applies_when?pairs(items(d.applies_when)):"") +
      block("例外",notes(d.exceptions)) +
      block("绑定对象",defList("objects",involved)) +
      block("作为动作前提",defList("actions",keys(actions).filter(a=>list(actions[a].criteria).includes(id)))) + details;
  }
  if(kind==="actions") {
    body=para(d.does!==title?d.does:"") + details +
      block("提交前的核验",defList("functions",d.criteria)) +
      block("读取对象",defList("objects",d.uses)) + block("创建对象",defList("objects",d.creates)) +
      block("修改属性",d.edits.map(k=>objField(k)).join("")) + block("输出内容",notes(d.outputs)) +
      block("关联对象",defList("objects",involved)) +
      para("这里展示动作定义。是否实际执行，须以业务系统的操作回执为准。");
  }
  return [heading,title,body];
}

function inputInfo(r,index) {
  const input=inputRows(r)[Number(index)];
  const oid=root(input.property) || input.object;
  const old=state.compare ? previous().evidence.find(e=>identity(e)===identity(input)):null;
  const relatedLinks=input.link ? [input.link] : related(r.decision).filter(([,l]) =>
    l.role==="input" && l.from===r.decision && l.to===oid && (!keys(l.fields).length || Object.hasOwn(l.fields, shortId(input.property)))).map(([k])=>k);
  const calc=boundFunctions(r).filter(k=>functions[k].reads.includes(input.property));
  const source=input.hypothetical ? "推演设定" : input.ref || (input.source && input.source+"@"+input.version);
  const datum=inputValue(input);
  const value=datum==null && input.query ? "" : raw(datum)+(datum!=null&&input.unit?" "+input.unit:"");
  const body=(input.definition?"":pairs([
    ["取值",value],["来源",source],["位置",input.hypothetical?null:input.location],["表头",input.header],
    ["列",input.column],["匹配行数",input.matched],["缺值行数",input.missing],["待核",input.pending]
  ])) + (old && !equal(input,old) ? block("修订前",pairs([["原值",inputValue(old)],["原版本",old.version]])):"")+
    (input.query?block("统计口径",pairs([["操作",operations[input.query.op]],["字段",input.query.field],
      ["筛选",predicates(input)],["映射",input.mapping],["适用范围",input.scope]])):"") +
    block("属性归属",input.property?objField(input.property):input.object?defJump("objects",input.object):"")+
    block("通过链接读取",defList("links",relatedLinks))+
    block("用于核验与计算",defList("functions",calc))+
    (r.decision?block("关联判断",defJump("objects",r.decision)):"")+
    (input.hypothetical?para("这是临时设定的条件，未更改原始记录。"):"");
  return [input.definition?"输入定义":"决策输入",inputName(input),body];
}

function reasonInfo(r) {
  const q=questionFor(r);
  const advice=adviceFor(r);
  const methodsHere=methodsFor(r.decision);
  const body=block(r.state==="trial"?"推演理由":"记录理由",para(r.rationale)) +
    block("假设",notes(r.assumptions)) + block("尚需核实",notes(r.uncertainties)) +
    block("问题的验收条件",para(q.acceptance))+
    block("业务经验",para(advice)) +
    methodsHere.map(([key,m])=>{
      const used=list(r.methods).includes(key+"@"+m.version);
      return block(used?"本次引用的方法":"适用方法",jump("method",key,m.title||key,"book",key+" · v"+m.version)+
        `<div class="method">${safeMethod(m.body.split(/\n## /).slice(0,2).join("\n## "))}</div>`);
    }).join("") + block("函数",defList("functions",boundFunctions(r))) +
    (r.decision ? block("所属对象",defJump("objects",r.decision)):"");
  return ["判断逻辑","方法与取舍",body || para("没有提供方法或判断说明。")];
}

function outputInfo(row) {
  const a=actions[row.action];
  const paths=row.trialOnlyOutput?[]:downstream(row.decision);
  const body=block(row.state==="trial"?"推演动作":"所选动作",a?defJump("actions",row.action):"")+
    block("动作输出",notes(a?.outputs))+
    block("引用本项的章节",notes(row.sections))+
    block("本体中声明的影响关系",paths.map(([id,l])=>
      jump("links",id,objName(l.from)+" → "+objName(l.to),"link",relationName(l))).join(""))+
    block("本体中读取此结果的决策点",readers(row.decision).map(([id,l])=>
      jump("links",id,objName(l.from),"diamond",objName(l.from)+" 读取 "+objName(l.to))).join(""))+
    block("依赖此记录的判断",dependents(row)
      .map(r=>jump("record",r.id,rowTitle(r),"flow",scopeName(r.scope)+" · "+statusNames[r.state])).join(""))+
    para("关联关系表示可能受影响的下游内容。本页只读，不提交工程量或修改交付件。");
  return ["决策输出","交付去向",body];
}

function resultInfo(r) {
  const values=items(r.result).map(([k,v])=>{
    const spec=objects[r.decision]?.properties?.[k] || {};
    const unit=spec.unit || r.unit;
    return [r.labels?.[k]||spec.label||k,raw(v)+(unit?" "+unit:"")];
  });
  const body=tag(r.state)+pairs([["作用范围",scopeName(r.scope)],[r.kind?"回放项":"记录标识",r.state==="trial"||isStructural(r)?null:r.id],["引用记录",r.record],
     ["确认主体",r.reviewed_by],["取代记录",r.supersedes]]) +
     (isStructural(r)?block("结果属性定义",defJump("objects",r.decision)):
       block("结论",values.length?pairs(values):para("尚无可用的结果值。")))+
     block("依据",para(r.rationale) + notes(r.uncertainties)) +
     jump("reason","","查看方法与取舍","book")+jump("outputs","","追踪交付去向","file")+
     (r.decision ? goGraph(r.decision):"");
  return ["决策输出",rowTitle(r),body];
}

function diffInfo(r) {
  const old=previous();
  const diffs=[];
  for (const item of r.evidence) {
    const past=old.evidence.find(e=>identity(e)===identity(item));
    if (!equal(past,item)) {
      const versions=past && past.version!==item.version ? `（v${past.version} → v${item.version}）`:"";
      diffs.push([inputName(item),`${past?raw(inputValue(past)):"新增依据"} → ${raw(inputValue(item))}${item.unit||""} ${versions}`]);
    }
  }
  for (const item of old.evidence) if(!r.evidence.some(e=>identity(e)===identity(item))) diffs.push([inputName(item),"移除依据"]);
  const fields=objects[r.decision].properties;
  const allKeys=[...new Set([...keys(old.result),...keys(r.result)])];
  const changed=allKeys.filter(k=>!equal(old.result?.[k],r.result?.[k]))
    .map(k=>[fields[k]?.label||k,raw(old.result?.[k])+" → "+raw(r.result?.[k])+(fields[k]?.unit||"")]);
  if(old.action!==r.action) changed.push(["所选动作",label("actions",old.action)+" → "+label("actions",r.action)]);
  const body=block("输入变化",diffs.length ? pairs(diffs):para("引用的输入未变。"))+
    block("原判断",para(old.rationale)+notes(old.uncertainties))+block("修订理由",para(r.rationale)+notes(r.uncertainties))+
    block("输出变化",changed.length?pairs(changed):para("记录结果未变。"))+
    jump("outputs","","查看受影响的交付内容","route")+
    jump("record",old.id,"查看"+versionLabel(old),"history");
  return ["修订对比",versionLabel(old)+" → "+versionLabel(r),body];
}

function otherInfo(op,id,r) {
  switch(op) {
    case "source": return ["数据来源","版本与范围",
      pairs([["项目",data.project],["版本锁",data.selection.lock],["候选",data.selection.candidate],["回放",data.run],
             ["记录数",records.length],["内容摘要",data.selection.sha256]])+
      block("模块版本",pairs(keys(data.modules).map(k=>[k,moduleVersion(k)]))) +
      block("范围说明",notes(data.warnings)) +
      block("可用方法",items(methods).map(([k,m])=>jump("method",k,m.title||k,"book",k+"@"+m.version)).join(""))+
      block("交付问题",items(questions).map(([k,q])=>jump("question",k,q.question,"clipboard")).join(""))+
      block("业务经验",Object.values(data.guidance).map(para).join(""))+
      block("说明",para(data.example?"本示例使用合成的站点方案与核验记录。推演值由示例宿主预先计算，不代表具体项目的技术规定。":
      "这是导出时的只读快照。记录有效性以导出时的项目状态为准。"))];
    case "help": return ["阅读说明","怎样读这张图",
      block("决策流",para("从依据读到判断，再追到结果和去向。选择任一卡片可查看来源、定义或计算口径。图上的连线表示信息如何使用。"))+
      block("本体图谱",para("查看一个对象和直接相连的对象。箭头保留定义中的方向，例如评估对象指向它读取的资源。点选对象切换中心，选择连线文字查看链接。"))+
      block("概念目录",items(groups).map(([k,[name,glyph,,description]])=>jump("group",k,name,glyph,description)).join(""))+
      (data.example?block("推演与修订",para("修订对比使用两条实际保存在合成项目中的记录。条件推演是三种独立假设，只改变当前展示。")):"")];
    case "question": {
      const q=questions[id];
      return ["交付问题",q.question,block("接受条件",para(q.acceptance))+
        (q.object?defJump("objects",q.object):"")+block("映射",q.query?pairs(items(q.query)):"")];
    }
    case "method": {
      const m=methods[id];
      return ["方法 · v"+m.version,m.title || id,
        block("适用对象",defList("objects",m.applies_to))+`<div class="method">${safeMethod(m.body)}</div>`];
    }
    case "chain": {
      const node=r.chain[Number(id)];
      return ["决策输入 · 前提记录",node.id,para(node.rationale)+
        block("假设",notes(node.assumptions))+block("尚需核实",notes(node.uncertainties))+
        block("引用依据",pairs(node.evidence.map(e=>[sourceText(e),raw(inputValue(e))])))];
    }
    case "diff": return diffInfo(r);
    case "outputs": return outputInfo(r);
    case "input": return inputInfo(r,id);
    case "reason": return reasonInfo(r);
    case "result": return resultInfo(r);
  }
}

const drawer=$("drawer"), picker=$("picker");
const trail=[];
function openDetail(op,id) {
  const [type,title,content]=Object.hasOwn(groups,op)?definitionInfo(op,id):otherInfo(op,id,current());
  if(!drawer.open) trail.length=0;
  trail.push([op,id]);
  drawer.innerHTML=`<div class="dialog-top">${trail.length>1?`<button class="round" aria-label="返回上一级" ${run("pop")}>${icon("back")}</button>`:""}
    <span>${esc(type)}</span>
    <button class="round" aria-label="关闭详情" ${run("close")}>${icon("close",20)}</button></div>
    <div class="detail-body"><h2 id="drawer-heading">${esc(title)}</h2>${content}</div>`;
  if(!drawer.open) drawer.showModal();
  drawer.scrollTop=0;
  drawer.querySelector("button").focus({preventScroll:true});
}

function openPicker(nodes) {
  const title=nodes?"选择中心对象":data.example?"版本记录":records.length?"选择记录":"选择决策对象";
  const options=nodes?keys(objects).map(id=>[id,objName(id),id,id===state.node]) :
    choices.map(r=>[r.id,data.example ? versionLabel(r)+" · "+statusNames[r.state] : rowTitle(r),
      [scopeName(r.scope),r.id,data.example?r.rationale:statusNames[r.state]].filter(Boolean).join(" · "),r===state.row]);
  picker.innerHTML=`<div class="dialog-top"><h2 id="picker-heading">${title}</h2>
    <button class="round" aria-label="关闭列表" ${run("close")}>${icon("close",20)}</button></div>
    ${options.length>6?`<label class="search">${icon("search",18)}<input id="find-choice" type="search" aria-label="搜索列表" placeholder="按名称或标识搜索"></label>`:""}
    <div class="picker-list">${options.map(([id,name,meta,active])=>
      `<button class="jump" ${run(nodes?"focus":"record",id)} aria-pressed="${active}">${icon(nodes?"cube":data.example?"history":"diamond")}
        <span>${esc(name)}<small>${esc(meta)}</small></span>${active ? icon("check"):icon("right",15)}</button>`).join("")}
      <p class="no-match" hidden>未找到匹配项</p>
    </div>`;
  picker.showModal();
  picker.scrollTop=0;
  $("find-choice")?.focus();
}

function paint() {
  bar();
  document.title=`${state.tab==="flow"?rowTitle(current())+" · ":""}${tabs[state.tab][0]} · Ko-wiki`;
  $("main").innerHTML=(data.warnings.length ? `<p class="warning-text">${esc(data.warnings.join(" "))}</p>`:"") +
    ({flow:renderFlow,graph:renderGraph,library:renderLibrary})[state.tab]();
  resize.disconnect();
  const canvas=$("board") || $("map");
  if(canvas) {
    resize.observe(canvas);
    canvas.querySelectorAll(".node").forEach(node=>resize.observe(node));
    wires();
  }
  $("live").textContent=state.tab==="flow" ?
    [rowTitle(current()),statusNames[current().state],current().title,raw(current().result||{})].filter(Boolean).join(" · "):
    state.tab==="graph"?objName(state.node):groups[state.group][0];
}

function dispatch(op,id,el) {
  const old=state.tab;
  const keyboard=el.matches(":focus-visible");
  if(op==="close") return el.closest("dialog").close();
  if(op==="pop") {
    trail.pop();
    return openDetail(...trail.pop());
  }
  if (op==="pick" || op==="nodeList") return openPicker(op==="nodeList");
  if (op==="tab") {
    state.tab=id;
    if(id==="graph" && old==="flow" && objects[current()?.decision]) state.node=current().decision;
  } else if(op==="focus") {
    state.node=id;
    state.tab="graph";
  } else if(op==="group") {
    state.tab="library";
    state.group=id;
    state.query="";
  } else if(op==="record") {
    state.row=choices.find(r=>r.id===id);
    state.trial=-1;
    state.compare=false;
    state.tab="flow";
  } else if(op==="compare") {
    state.compare=!state.compare;
  } else if(op==="trialMode" || op==="trial") {
    state.compare=false;
    state.trial=op==="trial"?Number(id):state.trial<0?0:-1;
  } else return openDetail(op,id);
  for (const popup of [drawer,picker]) if(popup.open) popup.close();
  paint();
  if(old!==state.tab || ["record","focus","group"].includes(op)) window.scrollTo(0,0);
  const focus=Array.from(document.querySelectorAll("main button, nav button"))
    .find(b=>b.dataset.do===op && b.dataset.ref===id);
  if(keyboard) (focus || document.querySelector('nav [aria-current]'))?.focus({preventScroll:true});
}

const resize = new ResizeObserver(wires);
window.addEventListener("resize",wires);
document.addEventListener("click",event=>{
  const el=event.target.closest("button[data-do]");
  if(el) dispatch(el.dataset.do,el.dataset.ref,el);
  else if(event.target instanceof HTMLDialogElement) {
    const box=event.target.getBoundingClientRect();
    if(event.clientX<box.left || event.clientX>box.right || event.clientY<box.top || event.clientY>box.bottom) event.target.close();
  }
});
document.addEventListener("input",event=>{
  if(event.target.id==="query") {
    state.query=event.target.value;
    $("entries").innerHTML=libraryEntries();
  }
  if(event.target.id==="find-choice") {
    const term=event.target.value.trim().toLowerCase();
    const entries=Array.from(picker.querySelectorAll(".jump"));
    entries.forEach(b=>b.hidden=!b.textContent.toLowerCase().includes(term));
    picker.querySelector(".no-match").hidden=entries.some(b=>!b.hidden);
  }
});
for(const eventName of ["pointerover","focusin","pointerout","focusout"]) {
  document.addEventListener(eventName,event=>{
    const source=event.target.closest('[data-input],.logic-step[data-do="functions"]');
    if(!source || (event.relatedTarget instanceof Node && source.contains(event.relatedTarget))) return;
    const active=eventName==="pointerover"||eventName==="focusin";
    const rows=inputRows(current());
    const fn=source.dataset.do==="functions"?functions[source.dataset.ref]:null;
    const selected=rows[Number(source.dataset.input)]?.property;
    const matchInput=index=>fn?fn.reads.includes(rows[index]?.property):index===source.dataset.input;
    document.querySelectorAll(".logic-step[data-do=functions]").forEach(step=>{
      step.classList.toggle("traced",active && functions[step.dataset.ref].reads.includes(selected));
    });
    document.querySelectorAll("[data-input]").forEach(card=>{
      card.classList.toggle("traced",active && Boolean(fn) && matchInput(card.dataset.input));
    });
    document.querySelectorAll(".wire-input").forEach(wire=>{
      const match=matchInput(wire.dataset.wire);
      wire.classList.toggle("focus",active&&match);
      wire.classList.toggle("dim",active&&!match);
    });
    document.querySelectorAll("[data-field]").forEach(metric=>{
      const attr=current().decision+"."+metric.dataset.field;
      metric.classList.toggle("traced",active && fn?.returns===attr);
      metric.classList.toggle("operand",active && Boolean(fn?.reads.includes(attr)));
    });
  });
}
paint();
})();
