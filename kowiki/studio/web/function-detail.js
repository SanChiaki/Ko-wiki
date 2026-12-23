// Shared by both hosts, the atlas inspector and the full definition dialog.
import { U, esc, pill } from './ui.js';
import { functionType, explanation, label, subject } from './definitions.js';
import { ownersOf, resource } from './projection.js';

export function functionDescription(key, { showOwners = true } = {}) {
  const it = resource('functions', key);
  if (!it) return '';
  const v = it.def;
  const logic = v.kind === 'logic';
  const preview = !logic && !U.graphHost && U.s.tools?.find((t) => t.capability === key + '@' + v.version);
  // A callable binding must be declared by the host. Text alone is never
  // evidence of a model call, a working formula, or an executed side effect.
  const mode = preview ? '已登记试算工具' : logic ? '自然语言定义' : '函数定义';
  const fields = logic
    ? it.owners.flatMap((id) =>
        Object.values(subject(id)?.results || {})
          .map((field) => field.label)
          .filter(Boolean)
      )
    : [];
  const inputs = logic
    ? ownersOf('functions', key)
        .filter((t) => it.owners.includes(t.id))
        .flatMap((t) => t.reads.map(label))
    : [];
  const origin = v.sourceRef || key;
  const owners = it.owners.map(label);
  const statement = (v.statement || '尚未补充逻辑').trim();
  const content = statement.startsWith('# ' + v.label + '\n')
    ? statement.slice(statement.indexOf('\n')).trim()
    : statement;
  return `<section class="fn-spec" data-fn-kind="${esc(v.kind)}">
    <div class="fn-meta">${pill(functionType(v), 'blue')}${v.version ? pill('v' + v.version) : ''}${pill(mode)}</div>
    ${showOwners && owners.length ? `<p>适用范围　${esc(owners.join('、'))}</p>` : ''}
    ${inputs.length ? `<p>决策输入　${esc([...new Set(inputs)].join('、'))}</p>` : ''}
    ${fields.length ? `<p>决策结果字段　${esc([...new Set(fields)].join('、'))}</p>` : ''}
    ${logic ? '<p class="fn-note">模型可参考这段逻辑。在「本次判断」中可核对引用记录。</p>' : ''}
    <h3>${logic ? '判断逻辑' : v.kind === 'calculation' ? '计算逻辑' : '校验逻辑'}</h3>
    <div class="fn-logic">${esc(content.replace(/\n{3,}/g, '\n\n')).replace(/^#+ (.+)$/gm, '<b>$1</b>')}</div>
    ${v.applies_when ? `<p>适用条件　${esc(explanation(v.applies_when))}</p>` : ''}
    ${v.exceptions?.length ? `<p>例外　${esc(explanation(v.exceptions))}</p>` : ''}
    <small>${logic ? '知识来源' : '函数标识'}　${esc(origin)}${v.version ? ' @' + esc(v.version) : ''}</small>
    </section>`;
}
