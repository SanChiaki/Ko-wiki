// Selection belongs to the exact loaded run. Never reuse a key across trials or workspaces.
import { U, display, esc as e, opts } from './ui.js';

const choices = new WeakMap();
export function instanceChoice() {
  if (!choices.has(U.s)) choices.set(U.s, {});
  return choices.get(U.s);
}
export const shownValue = value => value == null || value === '' ? '空值' :
  typeof value === 'boolean' ? (value ? '是' : '否') : display(value);

const states = {
  source:'该项输入', empty:'原格为空', unmapped:'未登记', unmatched:'无对应来源行',
  error:'原格报错', invalid:'类型待核', conflict:'取值冲突', multiple:'多条明细', pending:'待核', value:'已取值',
};

export function comparison(f) {
  if (f.status === 'value') return e(shownValue(f.value)) + e(f.unit);
  const values = f.cells.map(c=>e(shownValue(c.value)));
  return (f.status !== 'raw' ? '<small>'+e(states[f.status])+'</small>' : '') +
    values.slice(0,3).join(' · ') + (values.length>3 ? ' 等 '+values.length+' 条' : '');
}

function locateCell(cell, link) {
  const where = e(cell.location);
  return link ? link(cell,where) : `<button type="button" class="iv-source" data-act="locate"
    data-arg="${e(JSON.stringify([cell.ref,cell.location]))}">${where}</button>`;
}

function cellLine(c, link, selected = false) {
  return `<div class="iv-input${selected?' iv-selected':''}"><span title="${e(c.file || '')}">${e(c.header)} ${locateCell(c,link)}</span>
    <strong>${e(shownValue(c.value))}</strong></div>`;
}

export function propertyRows(fields, link, selectedPath='') {
  return fields.map(f=>{
    const value = f.status === 'value' ? e(shownValue(f.value)) + e(f.unit) : e(states[f.status]);
    const cells = f.cells.map(c=>cellLine(c,link)).join('');
    const derived = f.records.map(r=>`<div class="iv-input"><span>记录 ${e(r.record)}</span>
      <strong>${e(shownValue(r.value))}</strong></div>`).join('');
    const more = f.status === 'value' || f.cells.length>3;
    const reason = f.reason ? `<details><summary>未映射说明</summary>${e(f.reason)}</details>` : '';
    return `<div class="iv-field${f.path===selectedPath?' iv-selected':''}" data-status="${e(f.status)}">
      <div><span>${e(f.label)}</span><b>${value}</b></div>
      ${reason}${more ? `<details><summary>查看依据 · ${f.cells.length+f.records.length} 条</summary>${cells}${derived}</details>` : cells+derived}
    </div>`;
  }).join('');
}

export function detailPane(root, data, main, link, selectedPath='') {
  const byOwner = new Map();
  for (const f of data.fields) {
    if (!byOwner.has(f.owner)) byOwner.set(f.owner,[]);
    byOwner.get(f.owner).push(f);
  }
  const active = data.fields.find(f=>f.path===selectedPath)?.owner || main;
  const priority = (key, chosen) => key===chosen ? 1 : 0;
  const entries = [...byOwner].sort(([a],[b])=>priority(b,active)-priority(a,active));
  const matchesColumn = c=>'col:'+c.column===selectedPath;
  const raw = [...(data.inputs || [])].sort((a,b)=>Number(matchesColumn(b))-Number(matchesColumn(a)));
  root.innerHTML = `<div class="iv-view">
    <div class="xr-tabs"><button type="button" data-iv="properties">本体属性 ${data.fields.length}</button>
      <button type="button" data-iv="inputs">输入字段 ${raw.length}</button></div>
    <input class="iv-filter" aria-label="查找属性或输入字段" placeholder="查找属性、列名或取值">
    <div class="iv-content"></div></div>`;
  let mode = selectedPath.startsWith('col:') ? 'inputs' : 'properties';
  const content = root.querySelector('.iv-content');
  const filter = root.querySelector('input');
  function render() {
    root.querySelectorAll('[data-iv]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.iv===mode)));
    const term = filter.value.trim().toLowerCase();
    const matches = c=>[c.header,c.location,shownValue(c.value)].some(v=>String(v).toLowerCase().includes(term));
    if(mode==='inputs') {
      content.innerHTML = raw.filter(matches).map(c=>cellLine(c,link,matchesColumn(c))).join('');
    } else {
      content.innerHTML = entries.map(([k,rows])=>{
        const fields = rows.filter(f=>!term || [f.object,f.label,shownValue(f.value)].some(
          v=>String(v).toLowerCase().includes(term)) || f.cells.some(matches));
        if(!fields.length)return '';
        const count = fields.filter(f=>f.status==='value').length;
        const sourced = fields.filter(f=>f.status==='source').length;
        const open = term || k===active;
        fields.sort((a,b)=>priority(b.path,selectedPath)-priority(a.path,selectedPath));
        return `<details class="iv-owner" ${open?'open':''}><summary>${e(rows[0].object)} · ${fields.length}
          <small>有取值 ${count}　仅有输入 ${sourced}</small></summary>${propertyRows(fields,link,selectedPath)}</details>`;
      }).join('');
    }
    if (!content.childElementCount) content.innerHTML='<p>没有匹配的字段</p>';
  }
  root.querySelectorAll('[data-iv]').forEach(b=>b.onclick=()=>{mode=b.dataset.iv;render();});
  filter.oninput=render;
  render();
}

export async function mountPicker(root, load, choice) {
  let ticket=0;
  const label=U.s.instanceInfo?.label || '实例';
  root.innerHTML=`<form class="xr-search"><input aria-label="在图谱中检索实例" maxlength="140"
    placeholder="输入${e(label)}标识" value="${e(choice.query||'')}"><button>查找</button></form>
    <select aria-label="图谱当前实例"></select><small role="status"></small>`;
  const select=root.querySelector('select'), status=root.querySelector('small');
  const request = async (query, id='') => {
    const version=++ticket;
    const active=()=>root.isConnected && version===ticket;
    if(choice.id)select.value=choice.id;
    select.disabled=true;
    status.textContent='正在读取…';
    try {
      const result=await load({query,limit:40,picker:'1'});
      if(!active())return;
      if(!result.total){
        status.textContent='无匹配，保留原选择';
        return;
      }
      const rows=[...result.rows];
      if(id && id===choice.id && !rows.some(v=>v.id===id))rows.unshift({id,key:choice.key});
      const row=rows.find(v=>v.id===id) || rows.find(v=>String(v.key)===query) || rows[0];
      const same=choice.detail?.id===row.id;
      const detail=same ? choice.detail : (await load({entity:row.id})).detail;
      if(!active())return;
      select.innerHTML=opts(rows.map(v=>[v.id,label+' · '+shownValue(v.key)]),row.id);
      status.textContent=result.total>result.rows.length ? '前 '+result.rows.length+' / '+result.total+' 项' : result.total+' 项';
      if(choice.id!==row.id)Object.assign(choice,{term:query, offset:0, group:'', association:''});
      Object.assign(choice,{detail,id:row.id,key:row.key,query});
      if(!same)U.render();
    }catch(err){if(active())status.textContent=err.message;}
    finally{if(active())select.disabled=false;}
  };
  select.onchange=()=>request(root.querySelector('input').value.trim(),select.value);
  root.querySelector('form').onsubmit=event=>{
    event.preventDefault();
    event.stopPropagation();
    request(root.querySelector('input').value.trim());
  };
  await request(choice.query||'',choice.id);
}
