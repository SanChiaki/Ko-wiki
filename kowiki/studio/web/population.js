// Render a page of instances from the selected run. Keys, memberships and decisions come from the host.
import { esc as e, display, ic, opts, sourceBadge } from './ui.js';
import { comparison, detailPane, shownValue } from './instance-values.js';

const text = v => e(display(v));
const title = (g) => g.values.map(v => v == null ? '缺值' : display(v)).join(' · ');

function sources(p) {
  const rows = p.sources.map(v => {
    const tab = p.tables[v.table];
    return `<tr><td>${sourceBadge(tab.sourceTag)}${e(tab.name)}<small>${e(tab.sheet)}</small></td><td>${e(v.column)}</td>
      <td>${v.distinct}</td><td>${v.matched}</td><td>${v.unmatched}</td><td>${v.blank}</td></tr>`;
  }).join('');
  return `<details class="xr-sources"><summary>核对来源与关联键 · ${p.sources.length} 列${p.alternatives?.length ? ' · 有其他候选列' : ''}</summary>
    <p>同值匹配仅供核对。各表分别按标识去重，不能把不同列的命中数相加。</p>
    ${(p.alternatives || []).map(v => `<p class="xr-warn">${e(p.tables[v.table].sheet)} · 另一个候选列 ${e(v.column)} ${e(v.label)} 能匹配 ${v.matched} 项，所选列最多匹配 ${v.insteadOf} 项。尚未改用。</p>`).join('')}
    <table><thead><tr><th>输入与工作表</th><th>标识列</th><th>不同标识</th><th>匹配</th><th>未匹配</th><th>空行</th></tr></thead>
    <tbody>${rows}</tbody></table></details>`;
}

function detail(p, row, interactive) {
  const doc = p.tables[p.table];
  const marked = new Set(row.disputed);
  const positions = columns => columns.map(c => row.native?.[c] || row.rows.map(v => c+v).join('、')).join(' + ');
  return `<div class="xr-entity">
    <div class="xr-line"><h3>${text(row.key)}</h3><span>${e(p.label)}</span></div>
    <p>${sourceBadge(doc.sourceTag)}${e(doc.name)} · ${e(doc.sheet)} · ${e(positions([p.column]))}</p>
    ${p.properties ? '<div data-attributes><p>正在读取该项属性…</p></div>' : ''}
    ${p.fields.length ? '<h4>分组字段</h4>' : ''}
    ${p.fields.map((f,i) => `<div class="xr-field"><div>${e(f.label)}<small>${e(positions(f.columns))}</small></div>
      <b>${marked.has(f.key) ? '同一标识有冲突' : text(row.values[i])}</b></div>`).join('')}
    <h4>关联的判断</h4>
    ${row.decisions.some(d=>d.target!==row.id)?'<p>组内可见的判断须核对适用范围，不能直接当作该实例的结论。</p>':''}
    ${row.decisions.map(d => `<div class="xr-rule"><strong>${e(d.title)}</strong> · ${d.target === row.id ? '单项' : '来自 '+d.via.length+' 个组'} · ${d.outside ? '不适用' : d.pending ? '待核' : '条件结论'}
      ${d.scope?`<p>记录范围　${e(d.scope)}</p>`:''}
      <p>${text(d.outcome)}</p>
      ${Object.entries(d.results || {}).map(([k,v])=>`<div class="xr-field"><span>${e(k)}</span><b>${text(v)}</b></div>`).join('')}
      ${interactive?`<button type="button" data-upstream="${e(d.decision)}" data-record="${e(d.key)}" class="xr-link">查看输入、判断与成品</button>`:''}</div>`).join('') || '<p>本次没有明确指向该实例或所属组的判断。项目结论不会自动分摊。</p>'}
    <h4>关联来源</h4>
    ${Object.entries(row.links).map(([path, ids]) => {
      const [key,col] = path.split('!');
      return `<p>${sourceBadge(p.tables[key].sourceTag)}<b>${e(p.tables[key].name)}</b><br>${e(p.tables[key].sheet)} · ${e(col)} 列 · 第 ${ids.slice(0,30).map(e).join('、')} 行${ids.length>30?' 等 '+ids.length+' 行':''}</p>`;
    }).join('') || '<p>没有找到可匹配的来源行</p>'}
  </div>`;
}

export async function mountPopulation(root, load, initial={}) {
  const choice=initial.choice || {};
  let view = initial.view ?? choice.view ?? 0, group = initial.group || choice.group || '';
  let term = initial.term || choice.term || '', offset = choice.offset || 0, ticket = 0;
  let groupStart = 0, association = choice.association || '', compare=choice.compare || '';
  const limit = 20;
  async function refresh() {
    const id = ++ticket;
    root.setAttribute('aria-busy','true');
    try {
      const result = await load({ group, view, groupStart, association, query:term, offset, limit, compare });
      if (!root.isConnected || id !== ticket) return;
      const {population:p, rows, total} = result;
      const a = result.association;
      const other = result.unassigned;
      const master = p.tables[p.table];
      const current = p.views[view];
      groupStart = current?.start || 0;
      const end = groupStart + (current?.groups.length || 0);
      const selected = current?.groups.find(v => v.id === group);
      const labels = current?.dimensions || [];
      const selectedIndex=Math.max(0,rows.findIndex(row=>row.id===choice.id));
      const columns = Object.entries(p.columns || {}).map(([k,v])=>['col:'+k,k+' · '+(v||'无表头')]);
      const properties = (p.properties||[]).map(f=>[f.path,f.object+' · '+f.label]);
      const headers = compare ? [[...columns,...properties].find(([k])=>k===compare)?.[1]] :
        p.preview || p.fields.slice(0,3).map(f=>f.label);
      const values = row => compare ? [comparison(row.comparison)] : row.preview ?
        row.preview.map(values=>values.map(v=>e(shownValue(v))).join(' · ')) : row.values.slice(0,3).map(text);
      root.innerHTML = `<div class="xr-pop-top"><div><h2>${e(p.label)} · ${p.total.toLocaleString('zh-CN')} 个候选实例</h2>
        <p>${sourceBadge(master.sourceTag)}${e(master.name)}　/　${e(master.sheet)} · ${e(p.column)} 列　${p.duplicates} 个重复标识　${p.missingKeys} 行缺少标识</p></div>
        <span>${p.historical ? '旧稿 · 按本次输入还原' : p.properties ? '已随本次运行保存' : '项目内去重'} · 未确认实施范围</span></div>
        ${p.historical ? '<p class="xr-pop-desc">按标识核对同一行的实际输入。仅有输入的属性保留来源列，旧稿未登记的结论留空。</p>' : ''}
        ${p.unmapped ? `<p class="xr-pop-desc">未映射说明　${e(p.unmapped)}</p>` : ''}
        ${sources(p)}
        <div class="xr-summary">全项目　<b>单项关联 ${a.individual}</b>　仅所属组有关联 ${a.groupOnly}　未关联 ${a.unlinked}
          <span>　按实例去重。关联包含待核与不适用，不能作为通过率。</span></div>
        ${other?.total ? `<details class="xr-sources"><summary>未指定实例或分组的判断 · ${other.total} 条</summary>
          <p>这些记录只保留原范围，不计入下方任一实例的判断数。${other.total>other.records.length?'此处展示前 '+other.records.length+' 条。':''}</p>
          <div class="xr-over"><table aria-label="未指定实例或分组的判断"><thead><tr><th>决策</th><th>记录范围</th><th>判断结果</th></tr></thead>
          <tbody>${other.records.map(d=>`<tr><td>${e(d.title)}<small>${d.outside?'不适用':d.pending?'待核':'条件结论'}</small></td><td>${e(d.scope)}</td><td>${text(d.outcome)}</td></tr>`).join('')}</tbody></table></div></details>` : ''}
        <div class="xr-line xr-controls">
        ${p.views.length?`<select aria-label="分组口径" data-scope>${opts(p.views.map((v,i) => [String(i),v.label+' · '+v.total+' 组']),String(view))}</select>
        <select data-group aria-label="选择实例组">${opts([['','全部实例'],...current.groups.map(g=>[g.id,title(g)+'　'+g.count+' 项'])],group)}</select>`:''}
        ${p.properties?`<select aria-label="按属性对比" data-compare><option value="">按属性对比</option>
          <optgroup label="本体属性">${opts(properties,compare)}</optgroup>
          <optgroup label="主表输入字段">${opts(columns,compare)}</optgroup></select>`:''}
        <select data-association aria-label="按判断关联情况筛选">${opts([['','全部关联状态'],['linked','有判断关联'],['unlinked','无判断关联']],association)}</select>
        <form class="xr-search"><input aria-label="检索实例" maxlength="140" placeholder="输入实例标识" value="${e(term)}"><button>${ic('search',15)} 查找</button></form>
        <span>${total} 项</span></div>
        ${current?`<p class="xr-pop-desc">按 ${e(labels.join(' × '))} 分组 · ${current.unclassified} 项缺少分组条件${selected?' · '+e(title(selected)):''}</p>`:''}
        ${current?.total>current?.groups.length ? `<div class="xr-line xr-pager">
          <button type="button" data-prev-groups ${groupStart?'':'disabled'}>上一批分组</button>
          可选分组 ${groupStart+1}–${end} / ${current.total}
          <button type="button" data-next-groups ${end>=current.total?'disabled':''}>下一批分组</button></div>`:''}
        <div class="xr-split">
         <div><div class="xr-over"><table aria-label="实例列表"><thead><tr><th>${e(p.label)}标识</th>${headers.map(v=>`<th>${e(v)}</th>`).join('')}<th>判断</th></tr></thead><tbody>
         ${rows.map((v,i)=>`<tr data-entity="${i}" aria-selected="${i===selectedIndex}"><td><button type="button" class="xr-link">${text(v.key)}</button><small>第 ${v.rows.slice(0,5).join('、')} 行</small></td>${values(v).map(x=>`<td>${x}</td>`).join('')}<td>${v.decisions.length || '—'}</td></tr>`).join('')}
         </tbody></table>${!total?'<p class="xr-empty">当前条件下未找到实例</p>':''}</div>
         <div class="xr-line xr-pager"><button type="button" data-prev ${offset===0?'disabled':''}>上一页</button>${total?offset+1:0}–${offset+rows.length} / ${total}<button type="button" data-next ${offset+rows.length>=total?'disabled':''}>下一页</button></div>
         </div><aside></aside>
        </div>`;
      const field = s => root.querySelector(s);
      if(field('[data-compare]'))field('[data-compare]').onchange=ev=>{compare=ev.target.value;refresh();};
      field('[data-association]').onchange=ev=>{association=ev.target.value; offset=0; refresh();};
      if (current) {
        const more = start => { groupStart=start; group=''; offset=0; refresh(); };
        field('[data-scope]').onchange = ev => { view = +ev.target.value; more(0); };
        if(field('[data-prev-groups]')){
          field('[data-prev-groups]').onclick=()=>more(Math.max(0,groupStart-100));
          field('[data-next-groups]').onclick=()=>more(end);
        }
        field('[data-group]').onchange = ev => { group=ev.target.value; offset=0; refresh(); };
      }
      field('form').onsubmit = ev => { ev.preventDefault(); ev.stopPropagation(); term=field('input').value.trim(); offset=0; refresh(); };
      field('[data-prev]').onclick = () => { offset-=limit; refresh(); };
      field('[data-next]').onclick = () => { offset+=limit; refresh(); };
      const choose=async tr=>{
        const row=rows[+tr.dataset.entity];
        field('[aria-selected=true]')?.setAttribute('aria-selected','false');
        tr.setAttribute('aria-selected','true');
        field('aside').innerHTML=detail(p,row,initial.showDecision);
        field('aside').scrollTop=0;
        const pane=field('[data-attributes]');
        if(!pane)return;
        Object.assign(choice,{id:row.id,key:row.key,query:term,term,offset,view,group,association,compare,detail:null});
        try{
          const result=await load({entity:row.id,raw:'1'});
          if(!pane.isConnected || ticket!==id)return;
          choice.detail=result.detail;
          detailPane(pane, result.detail,p.object,initial.link,compare);
        }catch(err){if(pane.isConnected)pane.textContent=err.message;}
      };
      root.querySelectorAll('tr[data-entity]').forEach(tr=>tr.onclick=()=>choose(tr));
      if(rows.length)await choose(field('tr[aria-selected=true]'));
    } catch(err) {
      if (root.isConnected && ticket===id) root.innerHTML=`<p class="xr-warn">${e(err.message)}</p>`;
    } finally {
      if (ticket===id) root.removeAttribute('aria-busy');
    }
  }
  root.innerHTML='<p class="xr-empty">正在核对本项目的标识与实例分组…</p>';
  await refresh();
}
