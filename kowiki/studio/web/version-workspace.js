import {
  U,
  $,
  esc as e,
  ic,
  btn,
  empty,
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
import { mountCenter, versionStrip, changeList } from './version-center.js';

export const centerPage = () =>
  '<div class="vc-surface" id="vc-root"><div class="vc-heading">正在读取已发布版本…</div></div>';
export async function afterCenter() {
  const root = $('#vc-root'),
    current = U.s;
  try {
    const data = await call('center');
    if (root.isConnected && U.s === current) mountCenter(root, data, current);
  } catch (err) {
    if (root.isConnected) root.innerHTML = empty('无法读取发布记录', err.message);
  }
}
export function projectVersion() {
  const sel = U.s.selection;
  const source = U.s.upgradedFrom;
  if (!sel.ontology) return '';
  return `<p><b>${e(sel.agentName)} · v${e(sel.version)}</b>　${pill('项目已锁定', 'green')}</p>
   ${versionStrip(sel.ontology)}
   <p>发布摘要 <code class="vc-hash" title="${e(sel.releaseHash)}">${e(sel.releaseHash.slice(0, 16))}</code></p>
   ${source ? `<p>升级自 Agent v${e(source.version)} · 原稿 r${source.rev} ${btn('vcProject', '查看原工作稿', 'history', 'slim', source.project)}</p>` : ''}
   <div class="actions">${btn('nav', '本体中心', 'stack', 'primary', 'center')}${btn('nav', 'Agent 定义', 'target', '', 'agent')}</div>`;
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
    <small>${missing ? '本体版本保持不变。' : ''}${result.agentChanges.length ? '' : '业务问题、决策和方法内容不变。'}业务方法 ${result.methods.join(' → ')} 项　·　交付页数 ${result.pages.join(' → ')} 页　·　${result.deliveryChanged ? '交付定义已变化' : '沿用交付定义'}</small>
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
  vcCompare: compareRelease,
  vcObject: (id) => {
    U.gScope = 'definition';
    U.handlers.atPick(id);
  },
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
