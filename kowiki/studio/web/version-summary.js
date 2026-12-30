import { esc as e, ic } from './ui.js';

const signature = (hash) => `<code class="vc-hash" title="${e(hash)}">${e(hash.slice(0, 12))}</code>`;
const stamp = (v) => `<span class="vc-ver">v${e(v)}</span>`;
export const pinText = (lock) =>
  Object.entries(lock?.modules || {})
    .map(([k, p]) => (p.name || k) + ' v' + p.version)
    .join(' · ');
export const changeList = (rows) =>
  rows
    .map(
      (c) =>
        `<p class="vc-change">${ic('edit', 15)}<span><b>${e(c.title)}</b>${c.description ? `<small>${e(c.description)}</small>` : ''}</span></p>`
    )
    .join('');

export function versionStrip(lock, title = '锁定本体') {
  if (!lock) return '';
  return `<div class="vc-lock"><b>${ic('lock', 15)}${e(title)}</b>
    ${lock.shared ? `<span>共用本体 ${e(lock.shared.name)} ${stamp(lock.shared.version)}</span>` : ''}
    ${Object.entries(lock.modules)
      .map(([key, m]) => `<span title="${e(key)}">${e(m.name || key)} ${stamp(m.version)}</span>`)
      .join('')}
    ${signature(lock.hash)}</div>`;
}
