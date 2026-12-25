// Shared read-only evidence view. Scope and actions are supplied by the authorized host.
import { esc as e, ic, pill } from './ui.js';
const labels={ask:'请专家判断',revise:'建议修订',project:'仅本稿',evidence:'待补证'};

export function findingPanel(f,i,controls,done='',notes=[]) {
  return `<details class="disc-finding" ${!i?'open':''}>
    <summary><span class="disc-badge ${e(f.kind)}">${e(labels[f.kind])}</span>
      <strong>${e(f.title)}</strong>${notes.length?pill('复核意见 '+notes.length,'amber'):''}${done?pill(done,'green'):''}${ic('down',15)}</summary>
    <div class="disc-body">
      ${notes.map(r=>`<aside class="disc-verification"><b>${r.simulated?'模拟复核':'团队复核'} · ${e(r.by)}</b>
        <p>${e(r.why)}</p></aside>`).join('')}
      <p>${e(f.why)}</p><div><b>影响</b>${e(f.impact)}</div>
      <div><b>建议</b>${e(f.next)}</div><div><b>复验</b>${e(f.test)}</div>
      ${f.question?`<blockquote>${e(f.question)}</blockquote>`:''}
      <div class="disc-links">${controls}</div>
    </div></details>`;
}

function readable(text){
  let item;
  try { item=JSON.parse(text); } catch { return `<p>${e(text)}</p>`; }
  if(!item||typeof item!=='object')return `<p>${e(text)}</p>`;
  const cell = value=>e(typeof value==='object'?JSON.stringify(value):value);
  const raw = `<details><summary>查看取证记录</summary><p>${e(text)}</p></details>`;
  if(Array.isArray(item.columns)&&Array.isArray(item.rows))return `<div class="disc-table"><table>
    <thead><tr>${item.columns.map(x=>'<th>'+cell(x)+'</th>').join('')}</tr></thead>
    <tbody>${item.rows.map(row=>'<tr>'+row.map(x=>'<td>'+cell(x)+'</td>').join('')+'</tr>').join('')}</tbody>
    </table></div>${item.truncated?'<small>仅显示取证样本</small>':''}${raw}`;
  const caption = Array.isArray(item.content) ? item.content.map(cell).join('<br>') :
    [item.goal,item.label,item.scope,item.value,item.unit,item.statement].filter(v=>v!=null&&v!=='').map(cell).join(' · ');
  return caption ? '<p>'+caption+'</p>'+raw : '<p>'+e(text)+'</p>';
}

export function proofPanel(a,selected){
  return `<div class="disc-proof">${a.steps.map((v,i)=>
      `<article><b>${i+1}　${e(v.why)}</b><p>${e([...v.read,...v.queries.map(q=>q.evidence||q.id+'（'+(q.error||'查询失败')+'）')].join(' · '))}</p></article>`).join('')}
       ${selected.map((k,i)=>`<details ${i===0?'open':''}><summary>${e(k)}　${e(a.evidence[k].source)}</summary>
        ${readable(a.evidence[k].excerpt)}</details>`).join('')}
      <small>对应运行　${e(a.run)}　·　调查摘要　${e(a.digest.slice(0,16))}</small></div>`;
}
