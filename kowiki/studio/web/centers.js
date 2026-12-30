// Entry points select an object. Only the shared use form can create a customer project.
import { B, $, btn, e, ic, modal, notice, pill, primary, date, empty, role } from './build-base.js';
import { projectChoices } from './workspace-shell.js';

const areas = [
  ['todo', '待办', 'check', ''],
  ['knowledge', '知识中心', 'book', '#knowledge'],
  ['ontology', '本体中心', 'graph', '#ontology'],
  ['agents', 'Agent 中心', 'cube', '#agents'],
  ['projects', '我的项目', 'project', '#projects'],
];

export function centers(active) {
  return `<nav class="center-tabs" aria-label="工作入口">${areas.filter(([key]) => key !== 'ontology' || role() === 'developer').map(([key, label, icon, hash]) =>
    `<a href="/builder.html${hash}" aria-current="${active === key ? 'page' : 'false'}">${ic(icon, 17)}${label}</a>`
  ).join('')}</nav>`;
}

const recentFirst = () => [...(B.projects || [])].sort((a, b) => (b.updated || '').localeCompare(a.updated || ''));
export function recent() {
  const rows = recentFirst().slice(0, 3);
  if (!rows.length) return '';
  return `<div class="section-title"><h2>最近项目</h2><a href="/builder.html#projects" class="btn link">查看全部${ic('right', 16)}</a></div>
    <div class="ws-projects">${projectChoices(rows)}</div>`;
}

export const releaseChoices = () => releases().length;
const releases = () => B.index.releases.filter(r => r.ontology && !r.wikiUpdate?.mustReview);
export function versionAction(r) {
  if (!r.ontology) return pill('历史版，请重新发布', 'amber');
  if (r.wikiUpdate?.mustReview) return pill('知识变更，待复核', 'amber');
  return btn('use', '用此版本建项目', 'add', r.canConverse ? '' : 'primary', r.id + '|' + r.version);
}

export function chooseVersion() {
  modal('新建项目 · 选择发布版',
    notice('选择版本后填写项目资料。提交并成功出稿时才会创建项目。') +
    `<div class="vstack">${releases().map(r => `<button class="ws-choice" data-act="use" data-arg="${e(r.id + '|' + r.version)}">
      ${ic('cube')}<span><b>${e(r.name)} · v${e(r.version)}</b><small>${e(r.team)}${r.wikiVersion ? ' · 知识 K' + r.wikiVersion : ''} · ${e(r.contract.deliver)}</small></span>
      ${ic('right', 16)}</button>`).join('') || '<p>暂无可用的发布版。已有项目仍可打开。</p>'}</div>`, 'small-dialog');
}

export function projects(head) {
  const rows = recentFirst();
  const create = releases().length ? primary('chooseVersion', '新建项目', '', 'add') : '';
  const item = p => `<a class="center-project" href="/?project=${encodeURIComponent(p.project)}#work">
      <i>${ic('ppt', 22)}</i><span><strong>${e(p.name)}</strong>
        <small>${p.agentName ? e(p.agentName) + ' · v' + e(p.agentVersion) : '独立项目'}${p.wikiVersion ? ' · K' + p.wikiVersion : ''}</small></span>
      <span class="center-rev">r${p.rev}</span>
      ${p.trialRevision ? pill('试做 · 未发布', 'amber') : p.demo ? pill('演练', 'amber') :
        p.finalRevision ? pill('定稿 r' + p.finalRevision, 'green') : pill('工作稿', 'blue')}
      <small>${p.updated ? date(p.updated) : ''}</small>${ic('right')}</a>`;
  document.title = '我的项目 · Ko-wiki Studio';
  $('#root').innerHTML = head + `<main class="center hub">${centers('projects')}
    <div class="welcome"><div><h1>我的项目</h1><p>继续已有工作稿，或选择团队发布的 Agent 开始一份新交付。</p></div>
      <div class="actions">${create}</div></div>
    ${!create ? notice('当前没有可用于创建新项目的发布版。可以打开已获授权的工作稿。') : ''}
    ${rows.length ? `<section class="project-list"><div class="center-columns"><strong>项目与版本</strong>
      <span>修订</span><span>状态</span><span>最近更新</span></div>${rows.map(item).join('')}</section>` :
        empty('还没有项目', create ? '选择发布版并提交本次输入后，工作稿会保存在这里。' : '获授权的项目会显示在这里。')}
    </main>`;
}
