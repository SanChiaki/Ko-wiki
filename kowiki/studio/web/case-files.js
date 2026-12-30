// One list for the owner's consent and the developer's inbox. The service decides what it contains.
import { esc as e } from './ui.js';

const size = n => n < 1024 * 1024 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1024 / 1024).toFixed(1) + ' MB';

export function fileList(data, link = () => '') {
  const row = (d, kind, key) => `<li><span><b>${e(d.name)}</b> <small>${kind} · ${size(d.size)}</small></span>${link(key)}</li>`;
  return `<ul class="case-files">${data.inputs.map(d => row(d, d.supplement ? '补证' : '项目输入', d.sha)).join('')}
    ${row(data.output, '定稿', 'output')}</ul>`;
}
