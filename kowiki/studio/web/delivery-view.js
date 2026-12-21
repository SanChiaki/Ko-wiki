import { esc as e, ic, ico, pill, btn } from './ui.js';

export const variant = (pub, key) => pub.catalog.variants[key];
export const profile = (pub, key) => ({ variant: key, ...structuredClone(pub.definition.variants[key]) });
export const topics = (pub, key) => Object.fromEntries(variant(pub, key).pages.map((p) => [p.id, p]));
export const caption = (pub, key) => pub.catalog.required[key] || pub.catalog.labels?.[key] || key;
export const shift = (order, arg) => {
  const [i, delta] = arg.split(',').map(Number);
  if (i > 0 && i + delta > 0 && i + delta < order.length) order.splice(i + delta, 0, ...order.splice(i, 1));
};
export const chips = (palette) =>
  `<span class="dv-chips" aria-label="主题颜色">${['ink', 'accent', 'detail'].map((k) => `<i style="background:${e(palette[k])}" title="${e(palette[k])}"></i>`).join('')}</span>`;

export function choices(pub, current, act, def) {
  return `<div class="dv-choices">${Object.entries(pub.catalog.variants)
    .map(
      ([key, v]) =>
        `<button type="button" data-act="${act}" data-arg="${e(key)}" aria-pressed="${current === key}">
      <span>${ic('ppt', 17)}${e(v.name)}</span><small>${v.pages.length} 页${key === def ? ' · 默认' : ''}</small></button>`
    )
    .join('')}</div>`;
}
export function orderRows(pub, target, act, editable = true) {
  const map = topics(pub, target.variant);
  return `<div class="dv-order">${target.order
    .map((key, i) => {
      const row = map[key];
      return `<div data-section="${e(key)}"><span class="dv-num">${String(i + 1).padStart(2, '0')}</span>
 <div><b>${e(row.title)}</b><small>${e(row.facts.map((k) => caption(pub, k)).join('、'))}</small></div>
 ${!editable ? '' : i === 0 ? `<span class="dv-fixed">${ic('lock', 14)} 封面</span>` : `<div class="dv-arrows">${ico(act, 'up', '上移' + row.title, i + ',-1', '', i === 1 ? 'disabled' : '')}${ico(act, 'down', '下移' + row.title, i + ',1', '', i === target.order.length - 1 ? 'disabled' : '')}</div>`}</div>`;
    })
    .join('')}</div>`;
}
export function styles(pub, target, act, readonly = false, extra = {}) {
  const all = { ...pub.themes, ...extra };
  return `<div class="dv-themes">${Object.entries(all)
    .map(
      ([key, th]) =>
        `<button data-act="${act}" data-arg="${e(key)}" aria-pressed="${key === target.theme}" type="button" ${readonly ? 'disabled' : ''}>${chips(th)}${e(th.name)}</button>`
    )
    .join('')}</div>`;
}
export function layouts(pub, target, act, readonly = false) {
  return `<div class="dv-layouts">${Object.entries(pub.layouts)
    .map(
      ([key, v]) =>
        `<button data-act="${act}" data-arg="${e(key)}" type="button" aria-pressed="${key === target.layout}" ${readonly ? 'disabled' : ''}><span class="dv-fig ${key}"><i></i><em></em></span>${e(v)}</button>`
    )
    .join('')}</div>`;
}
export function sampleLine(s) {
  return `<span class="dv-sample-meta">${chips(s.palette)} ${s.count} 页 · ${s.ratio > 1.74 && s.ratio < 1.81 ? '16∶9' : s.ratio > 1.3 && s.ratio < 1.36 ? '4∶3' : e(s.ratio) + '∶1'}${s.titlePt ? ' · 标题 ' + e(s.titlePt) + ' pt' : ''}${s.font ? ' · ' + e(s.font) : ''}</span>`;
}
export function sourceGuide(pub, key, sample) {
  const matches = sample.matches?.[pub.catalog.id + '/' + key] || [];
  const map = topics(pub, key);
  const content = pub.catalog.variants[key].pages.slice(1);
  const unmatched = content.filter((pg) => !matches.some((m) => m.id === pg.id));
  const multi = matches.some((m) => m.others?.length);
  return `<div class="dv-map">
 ${matches
   .map((m) => {
     const pages = [m.page, ...(m.others || [])];
     const range = pages.length > 2 && pages.at(-1) - pages[0] + 1 === pages.length;
     const nums = range
       ? 'P' + pages[0] + '–' + pages.at(-1)
       : 'P' + pages.slice(0, 4).join('、') + (pages.length > 4 ? ' 等 ' + pages.length + ' 页' : '');
     return `<div><span>${e(nums)}</span>${e(map[m.id]?.title)}</div>`;
   })
   .join('')}
 ${multi ? '<small>多页对应同一章节时，按首次出现的位置排序，不合并不同场景的内容。</small>' : ''}
 ${unmatched.length ? `<small>保留原位　${e(unmatched.map((pg) => pg.title).join('、'))}</small>` : ''}
 </div>`;
}

export function layoutChecks(c, link = true) {
  const r = c.receipt;
  return `<div class="dv-checks">
  <div class="dv-summary"><b>${e(r.name)}　${c.rows.length} 页</b>${pill('必答项 ' + c.passed + ' / ' + c.total, c.ok ? 'green' : 'amber')}</div>
  <p>${e(r.purpose)}</p>
  <div>${chips(r.style)} ${e(r.style.name)}　业务结果 ${e(r.factsHash.slice(0, 12))}</div>
  ${r.style.font ? `<small>${r.style.sourceFont ? '参考字体 ' + e(r.style.sourceFont) + '　' : ''}导出字体 ${e(r.style.font)}</small>` : ''}
  <h4>逐页检查</h4>
  ${c.rows.map((pg) => `<div class="dv-test"><span class="dv-num">${String(pg.number).padStart(2, '0')}</span><div><b>${e(pg.title)}</b><small>${e(pg.why.join('。') || pg.checks.map((ch) => ch.label).join('、'))}</small></div>${pill(pg.passed ? '通过' : '待核', pg.passed ? 'green' : 'amber')}</div>`).join('')}
  <h4>交付必答项</h4>
  ${c.items.map((v) => `<div class="dv-test"><b>${e(v.label)}</b><div>${e(v.value ?? '待核')} ${e(v.value == null ? '' : v.unit)}</div><div>${link && v.tokens[0] ? v.pages.map((n) => btn('openTrace', 'P' + n, 'link', 'link', v.pageTokens?.[n] || v.tokens[0])).join('') : e(v.pages.map((x) => 'P' + x).join('、') || '待核')}</div></div>`).join('')}
 </div>`;
}
