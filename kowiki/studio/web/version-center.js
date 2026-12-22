import { $, esc as e, ic, btn, pill, empty } from './ui.js';

const compare = (a, b) => a.localeCompare(b, 'en', { numeric: true });
const signature = (hash) => `<code class="vc-hash" title="${e(hash)}">${e(hash.slice(0, 12))}</code>`;
const names = (list) =>
  list
    .map(
      (row) => `<div class="vc-capability"><b>${e(row.name)}</b><small>${e(row.description)}</small></div>`
    )
    .join('');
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
    ${Object.entries(lock.modules)
      .map(([key, m]) => `<span title="${e(key)}">${e(m.name || key)} ${stamp(m.version)}</span>`)
      .join('')}
    ${signature(lock.hash)}</div>`;
}

function pathStep(step, icon, title, detail, action = '') {
  const tag = action ? 'button' : 'div';
  return `<${tag} class="vc-step vc-s${step}" ${action ? `data-act="nav" data-arg="${action}"` : ''}>
    <i>${ic(icon, 21)}</i><span><b>${e(title)}</b><small>${e(detail)}</small></span>${action ? ic('next', 14) : ''}</${tag}>`;
}

export function centerPaths(current) {
  const sel = current?.selection,
    pinned = sel?.ontology;
  const arrow = (t) => `<div class="vc-arrow"><small>${t}</small><i></i></div>`;
  return `<div class="vc-path">
    ${pathStep(1, 'stack', '本体中心', '管理对象、关系、函数和动作的版本')}
    ${arrow('被引用')}
    ${pathStep(2, 'target', 'Agent 定义', pinned ? sel.agentName + ' · v' + sel.version : '锁定本体，定义决策、业务方法与交付要求', current ? 'agent' : '')}
    ${arrow('创建')}
    ${pathStep(3, 'project', '项目工作台', current ? current.name + ' · r' + current.rev : '按发布版独立处理输入、结果和血缘', current ? 'work' : '')}
  </div>`;
}

function objectRow(o, idx, current, history) {
  const prior = history?.objects.find((x) => x.key === o.key);
  const mark = (f) => history && !prior?.properties.some((x) => x.key === f.key);
  return `<details class="vc-object" ${idx === 0 ? 'open' : ''}>
    <summary>${ic('cube', 16)}<b>${e(o.name)}</b>${o.properties.some(mark) ? pill('有新增', 'green') : ''}<small>${o.properties.length} 项属性</small>${ic('down', 14)}</summary>
    ${o.description ? `<p>${e(o.description)}</p>` : ''}
    <div class="vc-props">${o.properties.map((f) => `<span class="${mark(f) ? 'is-new' : ''}" title="${e(f.description || f.type)}">${mark(f) ? '+ ' : ''}${e(f.name)}${f.unit ? ' · ' + e(f.unit) : ''}</span>`).join('')}</div>
    ${o.properties
      .filter((f) => f.description)
      .map((f) => `<small class="vc-prop-detail"><b>${e(f.name)}</b>　${e(f.description)}</small>`)
      .join('')}
    ${current ? btn('vcObject', '在图谱中定位', 'graph', 'slim plain', o.key) : ''}
  </details>`;
}

export function mountCenter(root, data, current = null) {
  const { modules, agents, projects } = data,
    sel = current?.selection;
  const isCurrent = (m) => sel?.team === m.team && sel?.ontology?.modules[m.key]?.hash === m.hash;
  const usedBy = (m) => agents.filter((a) => a.team === m.team && a.ontology.modules[m.key]?.hash === m.hash);
  const siblings = (m, x) => m.key === x.key && m.team === x.team;
  const groups = [];
  for (const m of modules) {
    let group = groups.find((g) => siblings(m, g[0]));
    if (!group) {
      group = [];
      groups.push(group);
    }
    group.push(m);
  }
  groups.forEach((g) => g.sort((a, b) => compare(b.version, a.version)));
  groups.sort(
    (a, b) =>
      Number(b.some(isCurrent)) - Number(a.some(isCurrent)) ||
      b.length - a.length ||
      b[0].objects.length - a[0].objects.length
  );
  const candidates = agents
    .filter(
      (a) => a.selectable && a.id === sel?.agent && a.team === sel.team && compare(a.version, sel.version) > 0
    )
    .sort((a, b) => compare(b.version, a.version));
  const upgrade = candidates.length
    ? btn('vcCompare', '比较升级', 'swap', 'primary', candidates[0].version)
    : '';
  const nav = current
    ? btn('nav', '打开本体图谱', 'graph', '', 'graph')
    : btn('home', '返回 Agent 中心', 'back');
  root.innerHTML = `<div class="vc-heading"><div><h1>本体中心</h1>
    <p>${groups.length} 个模块　${modules.length} 个模块版本　${agents.length} 个 Agent 发布版　${projects.length} 个可见项目</p></div>
    <div class="actions">${nav}${upgrade}</div></div>
    ${centerPaths(current)}
    ${
      groups.length
        ? `<div class="vc-grid">
    <section class="vc-panel vc-list"><h2>本体模块</h2>
    <label class="vc-search">${ic('search', 16)}<input aria-label="查找模块、对象或属性" placeholder="搜索模块、对象或属性"></label>
    <div id="vc-index"></div>
    <small class="vc-foot">发布后按版本保留，更新由使用者选择。查看其他版本不会切换项目。</small>
    </section><section class="vc-panel vc-detail" id="vc-module"></section>
    <section class="vc-panel vc-refs" id="vc-refs"></section></div>`
        : empty(
            '当前范围没有已发布的本体模块',
            current
              ? '此项目使用独立模板或历史定义。可以打开本体图谱查看。'
              : '完成业务核对、试做和独立验收，在 Agent 发布时登记模块。',
            'stack'
          )
    }`;
  if (!groups.length) return;
  let groupIndex = 0,
    m = groups[0].find(isCurrent) || groups[0][0],
    query = '';
  const objectMatches = (o) =>
    [o.key, o.name, ...o.properties.map((f) => f.name)].some((field) => field.toLowerCase().includes(query));
  const matches = (x) =>
    !query ||
    [x.key, x.name, x.version].some((field) => field.toLowerCase().includes(query)) ||
    x.objects.some(objectMatches);
  const lookup = (g) => g.find((x) => isCurrent(x) && matches(x)) || g.find(matches);
  function render() {
    const group = groups[groupIndex],
      previous = group.find((x) => x.version === m.previous),
      newer = group.find((x) => x.previous === m.version);
    $('#vc-index', root).innerHTML =
      groups
        .map((g, i) => {
          const item = g.includes(m) && matches(m) ? m : lookup(g);
          return item
            ? `<button data-vc-module="${i}" aria-pressed="${groupIndex === i}">
       <div>${ic('stack', 17)}<b>${e(item.name)}</b>${ic('right', 15)}</div>
       <small>${e(item.key)}　·　${g.length} 个版本</small>
       <div>${g.some(isCurrent) ? pill('项目在用', 'blue') : ''}
       <small>${e(new Set(modules.map((x) => x.team)).size > 1 ? item.team + ' · ' : '')}${item.objects.length} 个对象</small></div>
       </button>`
            : '';
        })
        .join('') || '<p class="vc-muted">没有匹配的模块</p>';
    const view = $('#vc-module', root),
      refs = $('#vc-refs', root);
    const next = previous || newer;
    const changed = previous ? m : newer;
    const label = previous
      ? '相对 v' + previous.version + ' 的变化'
      : newer
        ? '新版 v' + newer.version + ' 的变化'
        : '';
    const more = (title, list, icon) =>
      !list.length
        ? ''
        : `<details class="vc-other"><summary>${ic(icon, 16)}<b>${title}</b><small>${list.length} 项</small>${ic('down', 14)}</summary>${names(list)}</details>`;
    view.innerHTML = `<div class="vc-module-head"><div><h2>${e(m.name)} ${stamp(m.version)}</h2><small>${e(m.key)}　·　已发布　${signature(m.hash)}</small></div>
      ${isCurrent(m) ? pill('当前项目锁定', 'green') : ''}</div>
      <div class="vc-tabs">${group.map((x, i) => `<button data-vc-version="${i}" aria-pressed="${m === x}">v${e(x.version)}${isCurrent(x) ? ' · 在用' : ''}${i === 0 && group.length > 1 ? ' · 最新' : ''}</button>`).join('')}</div>
      ${next ? `<div class="vc-delta"><button data-vc-version="${group.indexOf(next)}">${e(label)} ${ic('right', 14)}</button>${changeList(changed.changes)}</div>` : ''}
      ${
        Object.keys(m.imports).length
          ? `<div class="vc-imports">依赖模块 ${Object.entries(m.imports)
              .map(([k, v]) => {
                const i = groups.findIndex((g) => g[0].team === m.team && g[0].key === k);
                return i < 0
                  ? e(k + ' v' + v)
                  : `<button data-vc-module="${i}" data-pin="${e(v)}">${e(groups[i][0].name)} v${e(v)} ${ic('arrow', 14)}</button>`;
              })
              .join('')}</div>`
          : ''
      }
      <div class="vc-data"><h3>业务对象 <small>${m.objects.length}</small></h3>
      ${m.objects.map((o, i) => objectRow(o, i, isCurrent(m), previous)).join('')}
      ${more('对象关系', m.relations, 'link')}${more('函数', m.functions, 'fn')}${more('动作', m.actions, 'bolt')}</div>`;
    const uses = usedBy(m);
    refs.innerHTML = `<h2>引用此版的 Agent <small>${uses.length}</small></h2>
    ${uses
      .map((a) => {
        const currentRef = sel?.releaseHash === a.hash;
        const rows = projects
          .filter((p) => p.hash === a.hash)
          .sort((a, b) => Number(b.project === current?.id) - Number(a.project === current?.id));
        const next = candidates.find((x) => x.hash === a.hash);
        return `<article class="vc-use">
        <div class="vc-row">${ic('target', 18)}<strong>${e(a.name)}</strong>${stamp(a.version)}</div>
        <p>${e(a.goal)}</p><small>${a.decisions.length} 项决策　·　${a.methods.length} 项业务方法</small>
        <details class="vc-related"><summary>查看发布内容 ${ic('down', 14)}</summary><b>引用模块</b>
        ${Object.entries(a.ontology.modules)
          .map(([k, v]) => `<small title="${e(k)}">${e(v.name || k)} · v${e(v.version)}</small>`)
          .join('')}
        <b>业务问题</b>${a.questions.map((q) => `<small>${e(q)}</small>`).join('')}
        <b>业务方法</b>${a.methods.map((q) => `<small>${e(q)}</small>`).join('')}
        <small>发布摘要 ${signature(a.hash)}</small></details>
        <div class="vc-actions">${currentRef ? btn('nav', '查看 Agent 定义', 'target', 'slim plain', 'agent') : ''}
        ${next ? btn('vcCompare', '比较此版', 'swap', 'slim', a.version) : ''}
        ${!current ? btn(a.selectable ? 'use' : 'edition', a.selectable ? '从此版创建项目' : '定版记录', a.selectable ? 'add' : 'history', 'slim', a.id + '|' + a.version) : ''}</div>
        <div class="vc-projects"><h3>可见项目　${rows.length}</h3>
        ${
          rows
            .map(
              (x) => `<button ${current ? `data-act="vcProject" data-arg="${e(x.project)}"` : 'disabled'}>
         ${ic('project', 16)}<span>${e(x.name)}<small>r${x.rev}${x.source ? ' · 升级稿' : ''}</small></span>
         ${x.project === current?.id ? pill('当前', 'green') : current ? ic('right', 15) : ''}</button>`
            )
            .join('') || '<small>此版本下暂无你可见的项目。</small>'
        }</div>
      </article>`;
      })
      .join('')}`;
    view.scrollTop = refs.scrollTop = 0;
    if (query) {
      const row = view.querySelectorAll('.vc-object')[m.objects.findIndex(objectMatches)];
      if (row) {
        row.open = true;
        row.classList.add('matched');
        row.scrollIntoView({ block: 'nearest' });
      }
    }
  }
  root.onclick = (evt) => {
    const el = evt.target.closest('[data-vc-module],[data-vc-version]');
    if (!el) return;
    if (el.dataset.vcModule != null) {
      groupIndex = Number(el.dataset.vcModule);
      const g = groups[groupIndex];
      m = g.find((x) => x.version === el.dataset.pin) || lookup(g) || g[0];
    } else m = groups[groupIndex][Number(el.dataset.vcVersion)];
    if (query && !matches(m)) query = $('.vc-search input', root).value = '';
    render();
  };
  $('.vc-search input', root).oninput = (evt) => {
    query = evt.target.value.trim().toLowerCase();
    const i = groups.findIndex(lookup);
    if (i >= 0) {
      groupIndex = i;
      m = lookup(groups[i]);
    }
    render();
  };
  render();
}
