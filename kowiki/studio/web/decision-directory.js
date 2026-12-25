// The same catalogue is available in the object map, dependency view and replay.
// Keeping its filters separate from the graph means a text search cannot remove an edge.
import { U, $, $$, ic, ico, esc, btn, act, search } from './ui.js';
import { graphData, label, object, subject } from './definitions.js';
import { projection, running, statusLabel, resource } from './projection.js';

const state = () => (U.gDirectory ??= { query: '', closed: new Set(), filter: 'all' });
export function focusElement(id, name) {
  state().focus = name ? { id, name } : null;
}
const compact = matchMedia('(max-width:1199px)');
const visibilityKey = () => (compact.matches ? 'drawer' : 'open');
compact.addEventListener('change', () => {
  if (U.view !== 'graph' || !U.s || !$('.dn-panel, [data-act="dnToggle"]')) return;
  U.gTransform = null;
  U.render();
});
export const manyTasks = () =>
  projection().tasks.size > 3 || [...projection().tasks.values()].some((t) => t.name.length > 12);
function searchable(t, element) {
  return [
    t.name,
    element?.group || t.topic,
    element?.name,
    t.key,
    t.id,
    t.q?.question,
    t.q?.acceptance,
    ...t.objects.map(label),
    ...Object.entries(subject(t.id)?.results || {})
      .filter(([k]) => !element || element.results.includes(t.id + '.' + k)).map(([, v]) => v.label),
    ...['functions', 'actions'].flatMap((type) => t[type].map((k) => resource(type, k)?.name)),
  ]
    .join(' ')
    .toLowerCase();
}
const topic = (t) => t.topic || '未分组';
export function decisionDirectory(current, objectId) {
  const d = state(),
    tasks = [...projection().tasks.values()];
  const objects = Object.entries(graphData().objects);
  if (!tasks.length && !objects.length) return { panel: '', toggle: '' };
  const active = projection().tasks.get(current);
  const scoped = object(objectId) ? objectId : '';
  const linked = (t) =>
    scoped ? t.objects.includes(scoped) : active && [...active.upstream, ...active.downstream].includes(t.id);
  const nearby = tasks.filter(linked).length;
  const overlay =
    compact.matches &&
    (U.gMode === 'flow' || current || objectId || U.atlas?.goal || U.atlas?.impl || U.atlas?.link);
  const open = d[visibilityKey()] ?? (!overlay && (manyTasks() || !tasks.length || objects.length > 3));
  const toggle = btn(
    'dnToggle',
    '目录',
    'panel',
    'slim dn-toggle',
    '',
    `aria-expanded="${open}" aria-controls="decision-directory"`
  );
  if (!open) return { panel: '', toggle };
  const groups = new Map(),
    duplicates = new Map();
  const currentElement = active && d.focus?.id === active.id ? d.focus.name : '';
  for (const t of tasks) {
    for (const element of t.elements.length ? t.elements : [null]) {
      const name = element?.group || topic(t);
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name).push({t, element});
    }
    duplicates.set(t.name, (duplicates.get(t.name) || 0) + 1);
  }
  const count = tasks.filter((t) => t.run.status !== 'absent').length;
  const filters = [['all', '全部', tasks.length]];
  if (nearby) filters.push(['linked', scoped ? '相关' : '相邻', nearby]);
  if (running()) filters.push(['used', '有记录', count], ['absent', '无记录', tasks.length - count]);
  if (!filters.some(([id]) => id === d.filter)) d.filter = 'all';
  function row({t, element}) {
    const state = t.run.status,
      side = active?.upstream.includes(t.id) ? '前置' : active?.downstream.includes(t.id) ? '后续' : '';
    const name = element ? t.name : (duplicates.get(t.name) > 1 ? t.q?.question || t.key : '');
    const heading = element?.name || t.name;
    const selected = t === active && (!element || (currentElement ? element.name === currentElement : element === t.elements[0]));
    const arg = element ? JSON.stringify([t.key, element.name]) : t.key;
    return `<button class="dn-row" data-act="dnChoose" data-arg="${esc(arg)}" data-type="decisions" data-id="${esc(t.key)}"
     data-decision="${esc(t.id)}" data-element="${esc(element?.name || '')}"
     data-related="${!!linked(t)}" ${running() ? `data-run="${state !== 'absent'}"` : ''} aria-pressed="${selected}"
     title="${esc([t.name, t.q?.question, running() ? statusLabel[state] : ''].filter(Boolean).join(' · '))}">
     ${ic('target', 14)}<span>${esc(heading)}${name && heading !== name ? `<small>${esc(name)}</small>` : ''}</span>
     ${running() ? `<small class="lp-status is-${state}">${statusLabel[state]}</small>` : side ? `<small class="dn-side">${side}</small>` : ''}</button>`;
  }
  const ungrouped = !tasks.some(t => t.topic);
  const byElement = tasks.some(t => t.elements.length);
  const panel = `<aside class="dn-panel card" id="decision-directory" aria-label="本体目录">
 <div class="dn-head"><strong>本体目录</strong><div class="push"></div>${ico('dnToggle', 'left', '收起本体目录')}</div>
 <div class="dn-search">${search('dn-query', '搜索对象、属性、要素或决策', d.query)}</div>
 <button class="dn-section" data-dn-section="objects" aria-controls="dn-objects" ${objects.length ? '' : 'hidden'}>
   ${ic('down',13)}${ic('cube',15)}对象 <span>${objects.length}</span></button>
 <div class="dn-objects scroll" id="dn-objects" data-scroll="dn-objects">
   ${objects.map(([key, obj]) => `<button class="dn-object" data-act="${U.gMode === 'flow' ? 'gPick' : 'atPick'}"
      data-arg="${esc(key)}" title="${esc(label(key))}" aria-pressed="${key === scoped}"
      data-connected="${!!active?.objects.includes(key)}">
      <span>${esc(label(key))}</span><small>${Object.keys(obj.properties || obj.fields || {}).length} 属性</small>
    </button>`).join('')}
    <small class="dn-obj-empty" hidden>未找到匹配的对象</small>
 </div>
 <button class="dn-section" data-dn-section="decisions" aria-controls="dn-decisions" ${tasks.length ? '' : 'hidden'}>
   ${ic('down',13)}${ic('target',15)}${byElement ? '按要素看决策' : '决策'} <span>${tasks.length}</span></button>
 <div class="dn-decisions" id="dn-decisions">
 ${filters.length > 1 ? `<div class="dn-filters">${filters.map(([id, name, n]) => `<button data-dn-filter="${id}" aria-pressed="${id === d.filter}">${name} ${n}</button>`).join('')}</div>` : ''}
 <div class="dn-total"><span aria-live="polite"></span><button data-dn-fold></button></div>
 <div class="dn-list scroll" data-scroll="dn-list" data-flat="${ungrouped}">
 ${[...groups].map(([name, items]) => `<details data-topic="${esc(name)}" open><summary>${ic('down', 13)}<b>${esc(name)}</b><small>${items.length}</small></summary>${items.map(row).join('')}</details>`).join('')}
 <div class="dn-empty" hidden>没有匹配的决策<button data-dn-clear>清除筛选</button></div></div></div></aside>`;
  return { panel, toggle: '' };
}
export function mountDirectory() {
  const panel = $('.dn-panel');
  if (!panel) return;
  const d = state(),
    input = $('#dn-query', panel),
    list = $('.dn-list', panel),
    groups = $$('details', list),
    flat = list.dataset.flat === 'true';
  const rows = $$('.dn-row', list),
    values = rows.map((n) => {
      const t = projection().tasks.get(n.dataset.id);
      return searchable(t, t.elements.find(e => e.name === n.dataset.element));
    });
  const selected = $('[aria-pressed=true].dn-row', list);
  const objList = $('.dn-objects', panel), objRows = $$('.dn-object', objList);
  const objSelected = objRows.find(n => n.getAttribute('aria-pressed') === 'true');
  const objValues = objRows.map(n => {
    const key = n.dataset.arg, obj = object(key);
    return [key, label(key), ...Object.entries(obj.properties || obj.fields || {})
      .flatMap(([name, field]) => [name, field.label || field])].join(' ').toLowerCase();
  });
  const headings = $$('[data-dn-section]', panel);
  function expandSection(name, open) {
    const control = headings.find(n => n.dataset.dnSection === name);
    const area = $('#dn-' + name, panel);
    area.hidden = control.hidden || !open;
    control.setAttribute('aria-expanded', String(!area.hidden));
  }
  for (const h of headings) h.onclick = () => {
    const key = h.dataset.dnSection;
    d[key] = h.getAttribute('aria-expanded') !== 'true';
    expandSection(key, d[key]);
  };
  const visible = () => groups.filter((g) => !g.hidden);
  const fold = $('[data-dn-fold]', panel);
  function updateFold() {
    fold.textContent = visible().some((g) => g.open) ? '收起主题' : '展开主题';
  }
  const words = () => d.query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const matchesFilter = (n) =>
    d.filter === 'all' ||
    (d.filter === 'linked' ? n.dataset.related === 'true' : n.dataset.run === String(d.filter === 'used'));
  // A selection made on the graph may fall outside a previous directory
  // search. Keep compatible filters, but always reveal the new selection.
  if (objSelected && d.selectedObject !== objSelected.dataset.arg) {
    d.objects = true;
    if (!words().every(word => objValues[objRows.indexOf(objSelected)].includes(word))) input.value = d.query = '';
  } else if (selected && d.selected !== selected.dataset.id) {
    d.decisions = true;
    if (!matchesFilter(selected)) d.filter = 'all';
    const text = values[rows.indexOf(selected)];
    if (!words().every((word) => text.includes(word))) input.value = d.query = '';
  }
  d.selected = selected?.dataset.id;
  d.selectedObject = objSelected?.dataset.arg;
  function filter(reset) {
    const terms = words();
    objRows.forEach((n, i) => { n.hidden = !terms.every(term => objValues[i].includes(term)); });
    const hits = objRows.filter(n => !n.hidden).length;
    $('.dn-obj-empty', panel).hidden = !!hits;
    $('[data-dn-section="objects"] span', panel).textContent = terms.length ? hits + ' / ' + objRows.length : hits;
    expandSection('objects', !!terms.length || d.objects !== false);
    expandSection('decisions', !!terms.length || d.decisions !== false);
    if (reset) objList.scrollTop = 0;
    else if (objSelected && !objSelected.hidden) {
      const box = objList.getBoundingClientRect(), rect = objSelected.getBoundingClientRect();
      if (rect.top < box.top || rect.bottom > box.bottom) objList.scrollTop += rect.top - box.top - box.height * .35;
    }
    let total = 0;
    rows.forEach((n, i) => {
      n.hidden = !matchesFilter(n) || !terms.every((term) => values[i].includes(term));
      if (!n.hidden) total++;
    });
    for (const g of groups) {
      const count = $$('.dn-row:not([hidden])', g).length;
      g.hidden = !count;
      $('summary small', g).textContent = count;
      g.open = flat || !!terms.length || d.filter !== 'all' || !d.closed.has(g.dataset.topic) || g.contains(selected);
    }
    $('.dn-empty', list).hidden = !!total;
    $('.dn-total', panel).hidden = flat && !terms.length && d.filter === 'all';
    $('.dn-total span', panel).textContent = flat ? `匹配 ${total} 项` :
      rows.some(n => n.dataset.element) ? `${visible().length} 组 · ${total} 条关联` : `${visible().length} 个主题 · ${total} 项`;
    fold.hidden = flat || !total;
    updateFold();
    for (const el of $$('[data-dn-filter]', panel))
      el.setAttribute('aria-pressed', String(el.dataset.dnFilter === d.filter));
    if (reset) list.scrollTop = 0;
    else if (selected && !selected.hidden) {
      const box = list.getBoundingClientRect(),
        r = selected.getBoundingClientRect();
      if (r.top < box.top + 35 || r.bottom > box.bottom)
        list.scrollTop += r.top - box.top - box.height * 0.35;
    }
  }
  function expand(g, open) {
    g.open = open;
    if (!d.query && d.filter === 'all') {
      if (open) d.closed.delete(g.dataset.topic);
      else d.closed.add(g.dataset.topic);
    }
  }
  for (const g of groups)
    $('summary', g).onclick = (e) => {
      e.preventDefault();
      expand(g, !g.open);
      updateFold();
    };
  input.oninput = () => {
    d.query = input.value;
    filter(true);
  };
  input.onkeydown = (e) => {
    if (e.isComposing) return;
    if (e.key === 'Enter') {
      e.preventDefault();
      const hit = !$('.dn-decisions', panel).hidden && $('details[open] .dn-row:not([hidden])', list);
      (hit || $('.dn-object:not([hidden])', objList))?.click();
    }
    if (e.key === 'Escape') {
      e.preventDefault();
      input.value = d.query = '';
      filter(false);
    }
  };
  for (const b of $$('[data-dn-filter]', panel))
    b.onclick = () => {
      d.filter = b.dataset.dnFilter;
      filter(true);
    };
  $('[data-dn-clear]', panel).onclick = () => {
    d.query = input.value = '';
    d.filter = 'all';
    filter(true);
    input.focus();
  };
  fold.onclick = () => {
    const open = !visible().some((g) => g.open);
    for (const g of visible()) expand(g, open);
    list.scrollTop = 0;
    updateFold();
  };
  filter(false);
}
act({
  dnToggle: () => {
    const d = state();
    d[visibilityKey()] = !$('.dn-panel');
    U.render();
  },
  dnRelated: () => {
    Object.assign(state(), { [visibilityKey()]: true, filter: 'linked', query: '' });
    U.render();
  },
  dnChoose: (arg) => {
    const [key, name] = arg.startsWith('[') ? JSON.parse(arg) : [arg];
    const t = projection().tasks.get(key);
    if (!t) return;
    const d = state();
    focusElement(t.id, name);
    if (d.filter === 'linked') d.filter = 'all';
    if (compact.matches) d[visibilityKey()] = false;
    if (U.gMode !== 'flow') return U.handlers.atTask(key, name ? 'element' : 'directory');
    U.gSelected = t.id;
    U.questionId = projection().shared.has(t.id) || U.questionId === t.qid ? t.qid : '';
    U.gLayer = '';
    U.gTransform = null;
    U.gFocus = true;
    U.render();
  },
});
