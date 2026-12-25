import {
  U,
  $,
  esc as e,
  ic,
  btn,
  opts,
  modal,
  act,
  form,
  submit,
  close,
  toast,
  call,
  navigate,
  tip,
  pill,
} from './ui.js';
import { versionStrip, changeList } from './version-summary.js';

export async function showProjectVersion(details) {
  const project = U.s;
  const sel = project.selection,
    source = project.upgradedFrom;
  const pinned = !!sel.ontology;
  const mayUpgrade = pinned && ['user', 'developer'].includes(project.role) && U.info.builder;
  modal(
    '项目选版',
    `
    ${
      pinned
        ? `<p><b>${e(sel.agentName)} · v${e(sel.version)}</b>　${pill('项目已锁定', 'green')}</p>
      ${versionStrip(sel.ontology)}
      <p>发布摘要 <code class="vc-hash" title="${e(sel.releaseHash)}">${e(sel.releaseHash.slice(0, 16))}</code></p>`
        : ''
    }
    ${source ? `<p>升级自 Agent v${e(source.version)} · 原稿 r${source.rev} ${btn('vcProject', '查看原工作稿', 'history', 'slim', source.project)}</p>` : ''}
    <p>本项目固定使用以下本体与规则。后续评审不会自动替换当前选版。</p>
    ${mayUpgrade ? '<div class="actions vc-upgrade" role="status">正在检查可用的新版…</div>' : ''}
    <div class="vstack">${details}</div>
    ${U.view === 'agent' ? '' : btn('nav', '查看 Agent 定义', 'target', 'slim plain', 'agent')}`
  );
  if (!mayUpgrade) return;
  const slot = $('#modal .vc-upgrade');
  try {
    // Use the same authorised releases as the Agent picker. Upgrades are
    // rechecked on the server both for preview and when creating the draft.
    const index = await call('/api/studio/builder?op=list');
    if (project !== U.s || !slot.isConnected) return;
    const compare = (a, b) => a.localeCompare(b, 'en', { numeric: true });
    const versions = index.releases
      .filter(
        (r) =>
          r.ontology &&
          r.id === sel.agent &&
          r.team === sel.team &&
          index.lab === project.demo &&
          compare(r.version, sel.version) > 0
      )
      .map((r) => r.version)
      .sort((a, b) => compare(b, a));
    if (!versions.length) {
      slot.textContent = '当前没有可选的更高发布版。';
      return;
    }
    const choices = versions.map((v) => [v, 'Agent v' + v]);
    slot.innerHTML = `<label>比较版本 <select id="vc-target">${opts(choices, versions[0])}</select></label>
      ${index.releases.some((r) => r.id === sel.agent && versions.includes(r.version) && r.mode === 'grow') ? '<small>比较时会用原项目输入和所选版本调用 dsh Flash 重新试做。</small>' : ''}
      ${btn('vcCompare', '比较升级', 'swap', 'primary slim')}`;
  } catch (error) {
    slot.textContent = '无法检查新版。' + error.message;
  }
}

let preview;
async function compareRelease(version) {
  const project = U.s,
    rev = project.rev;
  const result = await call('upgrade', { mode: 'preview', rev, version });
  if (project !== U.s || result.rev !== rev) return;
  preview = { pid: project.id, version, rev, proof: result.proof };
  const lines = result.facts;
  const deltas = lines.filter((f) => f.changed);
  const other = lines.filter((f) => !f.changed && !f.outcome);
  const visible = lines.filter((f) => f.changed || f.outcome);
  const table = (rows) => `<table><thead><tr><th>业务项</th><th>原工作稿</th><th>新版试算</th></tr></thead>
    <tbody>${rows.map((f) => `<tr class="${f.changed ? 'changed' : ''}"><td>${e(f.label)}</td><td>${e(f.before)}</td><td>${e(f.after)}</td></tr>`).join('')}</tbody></table>`;
  const missing = result.modules.every((m) => !m.changes.length);
  modal(
    '比较升级 · ' + result.project,
    `<form data-form="vc-create" class="vc-compare">
    <div class="vc-release">${ic('target')}<strong>${e(project.selection.agentName)}</strong>
    <b>v${e(result.from)}　→　v${e(result.to)}</b>
    <span>${e(result.scope)} · 原稿 r${rev} · ${result.inputs} 份输入</span></div>
    <h3>本体与交付变化</h3>
    ${result.modules
      .map(
        (m) => `<div class="vc-lock"><b>${ic('stack', 15)}${e(m.name)}</b>
      <span>${m.before ? 'v' + e(m.before) : '未引用'}${m.changes.length ? ' → ' + (m.after ? 'v' + e(m.after) : '移除') : ''}</span>
      ${pill(m.changes.length ? '有变化' : '沿用', m.changes.length ? 'blue' : 'green')}
      ${changeList(m.changes)}</div>`
      )
      .join('')}
    ${result.agentChanges.map((t) => `<p class="vc-change">${ic('edit', 15)}${e(t)}</p>`).join('')}
    <small>${missing ? '本体版本保持不变。' : ''}${result.agentChanges.length ? '' : '业务问题、决策和规则定义不变。'}规则 ${result.functions.join(' → ')} 项　·　交付页数 ${result.pages.join(' → ')} 页　·　${result.deliveryChanged ? '交付定义已变化' : '沿用交付定义'}</small>
    <h3>原始输入试算　${pill(deltas.length ? deltas.length + ' 项值有变化' : lines.length + ' 项值一致', deltas.length ? 'amber' : 'green')}</h3>
    ${visible.length ? table(visible) : ''}
    ${other.length ? `<details><summary>展开其余 ${other.length} 项</summary>${table(other)}</details>` : ''}
    ${tip('新工作稿将使用原始输入和新版默认交付定义。手工改值、版式调整、访谈、评测及历史记录留在原项目。')}
    <label class="vc-check"><input type="checkbox" required name="checked">我已核对差异，同意另建新版工作稿并保留原项目。</label>
    <div class="actions end vc-preview-actions">${btn('close', '取消')}${submit('另建升级稿')}</div></form>`,
    'wide'
  );
}

async function gotoProject(pid) {
  close();
  if (U.pid !== pid) await U.handlers.choose(pid);
  if (U.s?.id === pid) navigate('work');
}
act({
  vcCompare: () => compareRelease($('#vc-target').value),
  vcProject: gotoProject,
});
form({
  'vc-create': async (f) => {
    if (!preview || preview.pid !== U.pid || U.s.rev !== preview.rev || !f.checked)
      throw Error('请重新比较版本');
    const ret = await call('upgrade', {
      mode: 'create',
      version: preview.version,
      rev: preview.rev,
      proof: preview.proof,
      checked: true,
    });
    preview = null;
    await gotoProject(ret.project);
    toast('已另建 v' + ret.version + ' 工作稿，原项目保持不变。');
  },
});
