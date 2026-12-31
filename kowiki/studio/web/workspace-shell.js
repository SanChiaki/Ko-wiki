// One navigation model. The server supplies accessible drafts, locked versions and projects.
import { ic, esc, modal } from './ui.js';

const views = [
  ['overview', '概览', 'overview'],
  ['work', '工作台', 'layout'], ['graph', '本体', 'graph'],
  ['knowledge', '知识', 'book'], ['report', '评测', 'score'],
];

export function navigation(active, actions, secondary, tail = '') {
  const items = views.filter(([k]) => actions[k]).map(([key, label, icon]) => {
    const attrs = actions[key], tag = attrs.startsWith('href=') ? 'a' : 'button';
    return `<${tag} class="rail-link job-tool" ${attrs} data-view="${key}" title="${label}"
      aria-current="${key === active ? 'page' : 'false'}">${ic(icon,21)}<span>${label}</span></${tag}>`;
  });
  return `<div class="ws-primary">${items.join('')}</div><div class="push job-spacer"></div>
    <div class="ws-secondary">${secondary}${tail}</div>`;
}

export function scopeButton(action, name, version, scope = '') {
  return `<button class="ws-context" data-act="${action}" aria-label="切换工作内容 · ${esc(name)}" title="${esc(name)}">
    <span><b>${esc(name)}</b><small>${esc([scope, version].filter(Boolean).join(' · '))}</small></span>${ic('down',16)}</button>`;
}

export function projectChoices(projects, current = '', agent = '') {
  return projects.map(p => {
    const caption = p.agentName ? p.agentName + ' · v' + p.agentVersion : '独立项目';
    return `<a class="ws-choice" href="/?project=${encodeURIComponent(p.project)}#work"
      aria-current="${p.project === current ? 'true' : 'false'}">${ic('project')}
      <span><b>${esc(p.name)}</b><small>${esc(caption)}${p.wikiVersion ? ' · K' + esc(p.wikiVersion) : ''} · r${esc(p.rev)}</small></span>
      ${agent && p.agentId === agent ? '<em>同一 Agent</em>' : ''}${ic(p.project === current ? 'check' : 'right')}</a>`;
  }).join('');
}

export function switchContext({projects = [], index, agent, current = '', version = '', extra = ''}) {
  const drafts = index?.agents || [];
  const versions = (index?.releases || []).filter(r => r.canConverse);
  const row = (v, release) => {
    const destination = '/?agent=' + encodeURIComponent(v.id) + (release ? '#chat/' + encodeURIComponent(v.version) : '#work');
    const active = !current && agent === v.id && (release ? version === v.version : !version);
    return `<a class="ws-choice" href="${destination}" aria-current="${active}">${ic(release ? 'play' : 'cube')}
      <span><b>${esc(v.name)}</b><small>${release ? '发布版对话' : v.status === 'draft' ? '团队草稿' : '版本记录'} · v${esc(v.version)}</small></span>
      ${ic(active ? 'check' : 'right')}</a>`;
  };
  modal('切换工作内容', `<section class="ws-picker">
    ${projects.length ? '<h3>我的项目</h3>' + projectChoices(projects, current, agent) : ''}
    ${drafts.length ? '<h3>Agent 与团队草稿</h3>' + drafts.map(v => row(v,false)).join('') : ''}
    ${versions.length ? '<h3>使用发布版</h3>' + versions.map(v => row(v,true)).join('') : ''}
    <div class="actions"><a class="btn" href="/builder.html#knowledge">知识中心</a>
      ${index?.role === 'developer' ? '<a class="btn" href="/builder.html#ontology">本体中心</a>' : ''}
      <a class="btn" href="/builder.html#agents">Agent 中心</a><a class="btn" href="/builder.html#projects">我的项目</a>${extra}</div></section>`, 'small-dialog');
}
