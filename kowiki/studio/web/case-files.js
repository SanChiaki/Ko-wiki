// What the owner agrees to, the developer's inbox and the received case all show. The service decides what it contains.
import { esc as e } from './ui.js';

const size = n => n < 1024 * 1024 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1024 / 1024).toFixed(1) + ' MB';

export function fileList(data, link = () => '') {
  const row = (d, kind, key) => `<li><span><b>${e(d.name)}</b> <small>${kind} · ${size(d.size)}</small></span>${link(key)}</li>`;
  return `<ul class="case-files">${data.inputs.map(d => row(d, d.supplement ? '补证' : '项目输入', d.sha)).join('')}
    ${row(data.output, '定稿', 'output')}</ul>`;
}

export function written(w) {
  const o = w.office;
  const parts = [w.studio ? `工作台改过 ${w.studio} 个` : '',
    o?.changed ? `Office 里改过 ${o.changed} 个` : '', o?.added ? `新增 ${o.added} 个` : '', o?.removed ? `删除 ${o.removed} 个` : ''];
  return `Agent 写成，共 ${w.items} 个要素。${parts.filter(Boolean).join('，') || '没有人工改动'}。`;
}

export const figureNotes = rows => rows.map(f => `<p>${e(f.text)}<br>项目说明：${e(f.why)}</p>`).join('');
