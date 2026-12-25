// SDK v1. Only the host can supply these modules. Project files do not specify executables.
import { U, btn, ico, ic, esc, pill, display, navigate, toast, act, modal, call, tip, query } from './ui.js';

let plugin = null;
let style = null;

export function unload() {
  if (plugin) {
    for (const [key, fn] of Object.entries(plugin.actions || {}))
      if (U.handlers[key] === fn) delete U.handlers[key];
    plugin.dispose?.();
    plugin = null;
  }
  style?.remove();
  style = null;
}

function asset(path, name) {
  const root = '/extensions/' + U.s.kind + '/';
  if (
    !path.startsWith(root) ||
    !/^[a-f0-9]{64}\/ui\.(js|css)$/.test(path.slice(root.length)) ||
    !path.endsWith('/ui.' + name)
  )
    throw Error('未登记的扩展资源');
  return path;
}

export async function install() {
  unload();
  const spec = U.s.extension;
  if (!spec?.module && !spec?.style) return;
  try {
    if (spec.style) {
      style = document.createElement('link');
      style.rel = 'stylesheet';
      style.href = asset(spec.style, 'css');
      await new Promise((ok, fail) => {
        style.onload = ok;
        style.onerror = () => fail(Error('应用样式未加载'));
        document.head.append(style);
      });
    }
    if (!spec.module) return;
    const mod = await import(asset(spec.module, 'js'));
    if (typeof mod.mount !== 'function') throw Error('应用缺少 mount()');
    const instance = mod.mount(
      Object.freeze({
        api: 1,
        state: () => U.s,
        render: () => U.render(),
        btn,
        ico,
        ic,
        esc,
        pill,
        display,
        toast,
        navigate,
        openSlide: (key) => U.handlers.openSlide(key),
        openTrace: (key) => U.handlers.openTrace(key),
        openMap: () => U.handlers.agentMap(),
        compose(page, draft) {
          Object.assign(U, { page, chatDraft: draft, mobileChat: true, fold: false, sub: 'ppt' });
        },
        review() {
          U.reportTab = 'delivery';
          U.reportSection = 'elements';
        },
        inspect(doc, entry) {
          Object.assign(U, { doc, entry, libBasis: '', libObject: '', librarySearch: '' });
        },
      })
    );
    if (
      !instance ||
      (spec.panel && typeof instance.panel !== 'function') ||
      (spec.tour && typeof instance.tour !== 'function')
    )
      throw Error('应用缺少已声明的视图');
    for (const [key, fn] of Object.entries(instance.actions || {})) {
      if (!/^[a-z][\w-]*$/.test(key) || key in U.handlers || typeof fn !== 'function')
        throw Error('扩展命令不可用 ' + key);
    }
    plugin = instance;
    act(instance.actions || {});
  } catch (error) {
    unload();
    throw error;
  }
}
export const extensionPanel = () => plugin.panel();
export const extensionTour = () => plugin.tour();
export function extensionKey(event) {
  if (U.view === 'tour' || (U.view === 'work' && U.sub === 'extension')) plugin?.keydown?.(event, U.view);
}

export function toolButtons() {
  return (U.s.tools || []).map((t) => btn('previewTool', t.label, 'fn', 'slim', t.capability)).join('');
}
act({
  async previewTool(key) {
    const card = U.s.tools.find((t) => t.capability === key);
    if (!card) return toast('当前版本或身份没有此工具', true);
    const current = U.s;
    const result = await call('tool', { rev: current.rev, capability: key, target: card.target });
    if (U.s !== current) return;
    const value =
      typeof result.value === 'object' ? JSON.stringify(result.value, null, 2) : display(result.value);
    modal(
      card.label + ' · r' + result.rev,
      `<div class="preview-card"><small>${esc(card.purpose)}</small>
       <pre class="preview-value">${esc(value)}</pre>
       ${tip('只读预览。未修改输入、决策或交付稿。')}
       <p>规则版本</p><code>${esc(result.capability)}</code>
       <p>本次回执</p><code>${esc(result.receipt)}</code>
       <div class="actions end">${btn('showReceipt', '核对回执', 'history', 'slim', result.receipt)}</div></div>`,
      'small'
    );
  },
  async showReceipt(key) {
    const row = await call('receipt?' + query({ id: key }));
    const digest = (label, text) => `<p>${label}</p><code>${esc(text)}</code>`;
    modal(
      '工具回执 · r' + row.rev,
      `<div class="preview-card"><b>${esc(row.actor)} · ${esc(row.time)}</b>
    ${digest('规则', row.capability)}${digest('输入摘要', row.params_sha256)}${digest('结果摘要', row.result_sha256)}
    ${tip('回执记录了本次运行所用的输入和输出摘要。项目数据仍保留在工作区。')}</div>`,
      'small'
    );
  },
});
