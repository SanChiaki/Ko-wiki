import {
  U,
  $,
  act,
  active,
  btn,
  call,
  esc as e,
  ic,
  modal,
  op,
  pill,
  tip,
  toast,
  confirmDo,
  canWrite,
} from './ui.js';
import { artwork } from './drawing.js';
import { toBase64 } from './sources.js';
import {
  choices,
  profile,
  orderRows,
  styles,
  layouts,
  sampleLine,
  sourceGuide,
  layoutChecks,
  shift,
} from './delivery-view.js';

const pub = () => U.s.publication;
const current = () => pub().active;
const currentName = () => pub().catalog.variants[current().variant].name;
let draft, preview;
const key = () =>
  JSON.stringify([
    'ko-delivery/1',
    U.s.user,
    U.s.selection?.agent || U.s.kind,
    pub().definition.catalogHash,
    U.s.selection?.version,
  ]);
const themeName = () =>
  pub().themes[current().theme]?.name || (current().theme === 'reference' ? '项目参考样式' : '已审模板');

export function deliverySummary() {
  if (!pub()) return '';
  if (!pub().bound)
    return `<div class="dv-status"><div><b>当前工作稿</b><small>${U.s.pages.length} 页 · 尚未绑定交付版本</small></div>${canWrite() ? btn('dv-open', '选择版本', 'ppt', 'link slim') : ''}</div>`;
  return `<div class="dv-status"><div><b>${e(currentName())}</b><small>${e(themeName())} · ${U.s.pages.length} 页</small></div>${btn('dv-check', '交付自检', 'check', 'link slim')}</div>`;
}
export function deliveryPrompt() {
  if (!pub()) return '';
  const alt = Object.keys(pub().catalog.variants).find((k) => k !== current().variant);
  const sample = pub().sample;
  return `<div class="dv-shortcuts">${canWrite() ? btn('dv-open', sample ? '参考样式' : '上传参考 PPT', 'upload', 'link slim') : ''}
 ${alt ? btn('suggestChat', '改成' + pub().catalog.variants[alt].name, 'swap', 'link slim', '改成' + pub().catalog.variants[alt].name + (sample ? '，沿用参考稿配色' : '')) : ''}</div>`;
}
export function planList(p) {
  return `<div class="dv-toc">${p.pages.map((pg) => `<div><small>${String(pg.page).padStart(2, '0')}</small><span>${e(pg.title)}</span>${pg.pending ? pill('待核', 'amber') : ''}</div>`).join('')}</div>`;
}
export function proposalActions(m) {
  return m.proposal.by === U.s.user
    ? `<div class="dv-actions">${btn('dv-preview', '预览并应用', 'eye', 'primary', m.id)}${btn('dv-refine', '再调整', 'edit', '', m.id)}</div>`
    : pill('待发起人确认');
}
function loadLocal() {
  try {
    const saved = JSON.parse(localStorage.getItem(key()));
    if (!saved) return null;
    const spec = pub().catalog.variants[saved.variant];
    if (
      !spec ||
      !pub().layouts[saved.layout] ||
      (!Object.hasOwn(pub().themes, saved.theme) &&
        !(saved.theme === 'learned' && pub().definition.variants[saved.variant]?.sample))
    )
      return null;
    if (
      !Array.isArray(saved.order) ||
      JSON.stringify([...saved.order].sort()) !== JSON.stringify(spec.pages.map((p) => p.id).sort())
    )
      return null;
    return saved;
  } catch {
    return null;
  }
}
function editor() {
  const p = pub(),
    cfg = p.definition.variants[draft.variant],
    sample = p.sample;
  const extras = {};
  if (cfg.sample) extras.learned = { name: '已审模板', ...cfg.sample.palette };
  if (sample) extras.reference = { name: '本次参考', ...sample.palette };
  const saved = loadLocal();
  const matched = sample?.matches?.[p.catalog.id + '/' + draft.variant] || [];
  return `<div class="dv-dialog">
 <div class="dv-grid"><section>
 <div class="dv-summary"><h3>交付版本</h3>${saved ? btn('dv-personal', '我的偏好', 'user', 'link slim') : ''}</div>
 ${choices(p, draft.variant, 'dv-edition', p.definition.default)}
 <p>${e(cfg.purpose)}</p>
 <div class="dv-summary"><h3>内容编排</h3>${btn('dv-reset', '恢复版本默认值', 'refresh', 'link slim')}</div>
 ${orderRows(p, draft, 'dv-order')}
 </section><aside class="dv-design">
 <h3>参考 PPT</h3>
 <label class="dv-drop">
 <input type="file" id="dv-reference" accept=".pptx,application/vnd.openxmlformats-officedocument.presentationml.presentation">
 ${ic('upload', 21)}<b>${sample ? '换一份参考稿' : '上传参考 PPT'}</b>
 <small>本项目使用 · .pptx · 不超过 24 MB</small></label>
 ${
   sample
     ? `<div class="dv-reference">${sampleLine(sample)}
 <small>${sample.layout ? '图文页倾向' + e(p.layouts[sample.layout]) + '。' : ''}${sample.accentSource === 'page' ? '已提取页面强调色。' : '页面配色有限，采用主题或默认色。'}${matched.length >= 2 ? '识别到 ' + matched.length + ' 个相应章节。' : '可对应的章节不足两页，保留当前页序。'}</small>
 ${matched.length ? `<details><summary>查看参考页与交付章节</summary>${sourceGuide(p, draft.variant, sample)}</details>` : ''}
 <div class="dv-flex">${btn('dv-use-style', '使用参考样式', 'check', 'link slim')}${matched.length >= 2 ? btn('dv-fit', '沿用章节顺序', 'swap', 'link slim') : ''}</div></div>`
     : ''
 }
 <p>只提取样式和可匹配的章节，不将原文、数值或图片作为项目依据。输出固定为 16∶9。</p>
 <h3>视觉主题</h3>${styles(p, draft, 'dv-colors', false, extras)}
 <h3>图文位置</h3>${layouts(p, draft, 'dv-arrange')}
 <small>可以在对话里说“${draft.order.length > 2 ? '把' + e(p.catalog.variants[draft.variant].pages.find((pg) => pg.id === draft.order.at(-1)).title) + '放到第 2 页，' : ''}左文右图，用参考稿的配色”。</small>
 </aside></div>
 <div class="dv-foot"><div>${btn('dv-save-local', '保存为我的偏好', 'user', 'link slim')}${saved ? btn('dv-forget', '清除', '', 'link slim') : ''}</div>
 <div class="actions">${btn('close', '取消')}${btn('dv-propose', '预览编排', 'eye', 'primary')}</div></div></div>`;
}
function show(next = current()) {
  draft = structuredClone(next);
  modal('交付设置', editor(), 'dv-settings');
}
function refresh() {
  const body = $('.dv-settings .modal-body');
  if (body) body.innerHTML = editor();
}
function useSample() {
  const sample = pub().sample;
  draft.theme = 'reference';
  if (sample?.layout) draft.layout = sample.layout;
  refresh();
}
function fit() {
  const hits = pub().sample.matches[pub().catalog.id + '/' + draft.variant] ?? [];
  const ids = hits.map((hit) => hit.id).filter((k) => draft.order.includes(k));
  let i = 0;
  draft.order = draft.order.map((k) => (ids.includes(k) ? ids[i++] : k));
  draft.useOrder = true;
  refresh();
}
function pick(key) {
  const { theme, layout, order } = profile(pub(), key);
  draft = { variant: key, theme, layout, order };
  refresh();
}
function draw() {
  const { pages, index, turn } = preview;
  const selected = pages[index],
    p = U.s.messages.find((m) => m.id === turn).proposal;
  const title = selected.items.find((x) => ['head', 'headline'].includes(x.id))?.value;
  const contents = `<div class="dv-preview">
 <div class="dv-summary"><b>${e(p.name)}　${pages.length} 页　${e(p.themeName)}　${e(pub().layouts[p.target.layout])}</b>${pill('预览中，尚未应用', 'blue')}</div>
 <div class="dv-view"><aside>${pages.map((page, idx) => `<button aria-pressed="${idx === index}" data-act="dv-preview-page" data-arg="${idx}" title="${e(p.pages[idx]?.headline)}"><small>${String(idx + 1).padStart(2, '0')}</small>${e(page.title)}</button>`).join('')}</aside><section>${artwork(selected)}</section></div>
 <div class="dv-summary"><span>${e(title || selected.title)}</span><small>业务结果 ${e(p.factsHash.slice(0, 12))} · ${p.pages[index].pending} 项待核</small></div>
 ${p.replacesEdits ? tip('应用后将重新生成页面，手动修改只保留在原修订中。', 'warn') : ''}
 <div class="actions end">${btn('close', '返回对话')}${btn('dv-refine', '调整编排', 'edit', '', turn)}${btn('dv-apply', '确认应用', 'check', 'primary', turn)}</div></div>`;
  modal('交付预览', contents, 'dv-preview-modal');
}
export async function previewTurn(turn) {
  const rev = U.s.rev,
    pid = U.s.id;
  const pages = await call('previewDelivery', { turn, rev });
  if (pid !== U.s.id || rev !== U.s.rev) throw Error('项目已更新，请重新预览。');
  preview = { pages, turn, index: Math.min(1, pages.length - 1) };
  draw();
}
function apply(turn, replace) {
  return op({ kind: 'accept', turn, replace }, '已应用新的交付编排。旧稿可在修订历史中查看。', (s) => {
    U.sent = true;
    U.sub = 'ppt';
    U.mobileChat = false;
    U.item = '';
    U.page = s.pages[preview?.turn === turn ? preview.index : 0]?.id || s.pages[0].id;
    U.trace = U.traceQuery = U.trPage = U.trFilter = U.traceFocus = '';
    preview = null;
  });
}
async function inspect() {
  const c = await call('deliveryCheck?rev=' + U.s.rev);
  modal(
    '交付自检',
    `${tip('检查当前导出的 PPT 与交付定义是否一致。独立评测还要核对专家要素表和本体用例。')}${layoutChecks(c)}
 <div class="actions end">${btn('file', '下载检查明细', 'download', '', 'deliveryCheck')}${btn('close', '完成', 'check', 'primary')}</div>`,
    'wide'
  );
}

U.changes['dv-reference'] = async (_value, el) => {
  const file = el.files?.[0];
  if (!file) return;
  if (!file.size || file.size > 24 * 1024 * 1024 || !file.name.toLowerCase().endsWith('.pptx'))
    throw Error('请选择 24 MB 以内的 .pptx');
  if (!draft) draft = structuredClone(current());
  const data = await toBase64(file);
  await op({ kind: 'style', name: file.name, base64: data });
  draft.theme = 'reference';
  if (pub().sample.layout) draft.layout = pub().sample.layout;
  show(draft);
  toast('已提取参考样式，工作稿尚未更改。');
};
act({
  'dv-open': () => show(),
  'dv-edition': pick,
  'dv-reset': () => pick(draft.variant),
  'dv-order': (arg) => {
    shift(draft.order, arg);
    delete draft.useOrder;
    refresh();
  },
  'dv-colors': (key) => {
    draft.theme = key;
    refresh();
  },
  'dv-arrange': (key) => {
    draft.layout = key;
    refresh();
  },
  'dv-use-style': useSample,
  'dv-fit': fit,
  'dv-personal': () => show(loadLocal()),
  'dv-forget': () => {
    localStorage.removeItem(key());
    refresh();
    toast('已清除本机偏好');
  },
  'dv-save-local': () => {
    const { variant, theme, layout, order } = draft;
    if (theme === 'reference')
      throw Error('上传的参考样式仅对当前项目生效。跨项目偏好请选用已审模板或组件主题。');
    localStorage.setItem(key(), JSON.stringify({ variant, theme, layout, order }));
    refresh();
    toast('已保存至本浏览器，仅用于当前账号和这个 Agent 版本。');
  },
  'dv-propose': async () => {
    const { variant, theme, layout, order, useOrder } = draft;
    const name = pub().catalog.variants[variant].name;
    U.sent = true;
    U.fold = false;
    const s = await op({
      kind: 'chat',
      page: active().id,
      text: '预览' + name + '的交付设置',
      delivery: { variant, theme, layout, order, useOrder },
    });
    await previewTurn(s.messages.at(-1).id);
  },
  'dv-refine': (turn) => show(U.s.messages.find((m) => m.id === turn).proposal.target),
  'dv-preview': previewTurn,
  'dv-preview-page': (n) => {
    preview.index = Number(n);
    draw();
  },
  'dv-apply': (turn) => {
    const p = U.s.messages.find((m) => m.id === turn).proposal;
    if (p.replacesEdits)
      return confirmDo(
        '确认重新编排',
        '这个操作会覆盖本稿手动修改。原稿仍可从修订历史恢复。',
        () => apply(turn, true),
        '保留历史并重新编排'
      );
    return apply(turn, false);
  },
  'dv-check': inspect,
});
