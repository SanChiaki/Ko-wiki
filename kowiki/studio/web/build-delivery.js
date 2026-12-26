import {
  $,
  B,
  input,
  reason,
  space,
  e,
  title,
  btn,
  primary,
  pill,
  area,
  notice,
  form,
  check,
  modal,
  handlers,
  forms,
  watch,
  update,
  canEdit,
  date,
} from './build-base.js';
import { inputData } from './input-upload.js';
import {
  choices,
  orderRows,
  styles,
  layouts,
  sampleLine,
  sourceGuide,
  profile,
  shift,
  caption,
  topics,
} from './delivery-view.js';
let session;
const publication = () => space().publication;
const sources = () => [
  ...Object.values(space().docs)
    .filter((d) => d.use === 'template')
    .map((d) => ({ source: d.id, sample: d.sample })),
  ...space()
    .groups.flatMap((g) => g.study?.templates || [])
    .filter((r) => r.sample),
];
const target = () => session.variants[session.key];

export function learned(study) {
  return (study?.templates || [])
    .map(
      (r) =>
        `<div class="dv-history"><b>${r.sample ? '已提取版式候选' : '未提取版式'}</b>${r.sample ? sampleLine(r.sample) : e(r.warning)}</div>`
    )
    .join('');
}

function start() {
  const p = publication();
  session = {
    id: space().id,
    rev: space().rev,
    key: p.definition.default,
    def: p.definition.default,
    variants: Object.fromEntries(
      Object.keys(p.catalog.variants).map((k) => {
        const row = profile(p, k);
        row.source = row.sample?.sha || '';
        return [k, row];
      })
    ),
  };
}
function refresh() {
  const root = $('#delivery-designer');
  if (root) root.innerHTML = body();
}
function chooseSample(sha) {
  const sample = sources().find((r) => r.sample.sha === sha)?.sample;
  const v = target();
  v.source = sha;
  if (sample) {
    v.theme = 'learned';
    if (sample.layout) v.layout = sample.layout;
  } else if (v.theme === 'learned') v.theme = publication().catalog.variants[session.key].theme;
  refresh();
}
function orderFromSample() {
  const v = target(),
    sample = sources().find((r) => r.sample.sha === v.source)?.sample;
  if (!sample) return;
  const hits = sample.matches[publication().catalog.id + '/' + session.key] || [];
  const ids = hits.map((h) => h.id).filter((id) => v.order.includes(id));
  let i = 0;
  v.order = v.order.map((k) => (ids.includes(k) ? ids[i++] : k));
  refresh();
}
function history(p, v) {
  const incoming = sources();
  if (!incoming.length)
    return (
      notice('没有可用的参考 PPT。可使用组件主题，也可以单独导入模板或学习历史交付件。') +
      (v.source && canEdit() ? btn('dv-sample', '清除已撤下的样本', 'close', 'small') : '')
    );
  const row = incoming.find((r) => r.sample.sha === v.source),
    selected = row?.sample;
  const detachable = row && space().docs[row.source].use === 'template';
  const matches = selected?.matches?.[p.catalog.id + '/' + session.key] || [];
  return `<div class="dv-history-list">${incoming
    .map(({ sample: s, source }) => {
      const doc = space().docs[source];
      return `<button type="button" data-act="dv-sample" data-arg="${e(s.sha)}" aria-pressed="${v.source === s.sha}" ${canEdit() ? '' : 'disabled'}><b>${e([doc.case, doc.name].filter(Boolean).join('　'))}</b>${sampleLine(s)}</button>`;
    })
    .join('')}</div>
 ${
   selected
     ? `<div class="dv-hits">${matches.length ? sourceGuide(p, session.key, selected) : '未识别到可对应的章节'}<small>${selected.layout ? '图文页建议' + e(p.layouts[selected.layout]) + '。' : ''}${selected.accentSource === 'page' ? '配色来自页面。' : '页面色彩样本有限，使用主题或默认色。'}${matches.length < 2 ? '匹配不足两页，保留当前页序。' : '只调整匹配章节，其他页保留原位。'}</small>
 <div class="actions">${canEdit() && matches.length >= 2 ? btn('dv-from-order', '采用参考页序', 'swap', 'small') : ''}${canEdit() ? btn('dv-sample', '取消关联', '', 'link') : ''}${canEdit() && detachable ? btn('dv-retire', '撤下样本', 'close', 'link', row.source) : ''}</div></div>`
     : v.source
       ? notice('原样本已撤下。请换用其他样本或清除引用。', 'amber') +
         btn('dv-sample', '清除引用', 'close', 'small')
       : '<small>选择一份样本可试用配色和图文位置。原文和业务数字不会写入模板。</small>'
 }`;
}

function body() {
  const s = space(),
    p = publication(),
    v = target(),
    can = canEdit();
  const extra = [...new Set(p.catalog.variants[v.variant].pages.flatMap((pg) => pg.facts))].filter(
    (k) => !p.catalog.required[k]
  );
  const sample = sources().find((r) => r.sample.sha === v.source)?.sample;
  const changed =
    Object.values(session.variants).some((row) => {
      const base = p.definition.variants[row.variant];
      return (
        ['theme', 'layout', 'purpose', 'additional', 'order'].some(
          (k) => JSON.stringify(row[k]) !== JSON.stringify(base[k])
        ) || row.source !== (base.sample?.sha || '')
      );
    }) || session.def !== p.definition.default;
  return `<div class="dv-intro">
 ${title('交付定义', '同一份业务结果可用于不同受众。先核对必答项，再决定每个版本怎么讲。', '<span id="delivery-state">' + pill(changed ? '尚未保存' : p.confirmed ? '已确认' : '待确认', p.confirmed && !changed ? 'green' : 'amber') + '</span>' + (can ? primary('dv-review', '核对并保存', '', 'check') : ''))}
 <div class="dv-required"><b>各版本必答</b> ${Object.values(p.catalog.required)
   .map((x) => `<span>${e(x)}</span>`)
   .join('')}</div></div>
 <div class="dv-grid">
 <section class="dv-content">
 <div class="dv-summary">${choices(p, session.key, 'dv-switch', session.def)}
 ${can && v.variant !== session.def ? btn('dv-default', '设为默认', 'check', 'small') : ''}</div>
 <label class="field"><span>受众与用途</span><input name="deliveryPurpose" maxlength="240" value="${e(v.purpose)}" ${can ? '' : 'readonly'}></label>
 <div class="dv-summary"><h3>逐页内容</h3><small>${can ? '可上下移动内容页，保留全部必答项。' : '已发布的交付顺序'}</small></div>
 ${orderRows(p, v, 'dv-move', can)}
 ${extra.length ? `<details><summary>本版额外必答项 · ${v.additional.length}</summary><small>勾选后必须给出有依据的明确结果，只标“待核”会阻止发布。</small><div class="dv-extra">${extra.map((k) => `<label><input type="checkbox" name="dvExtra" value="${e(k)}" ${v.additional.includes(k) ? 'checked' : ''} ${can ? '' : 'disabled'}> ${e(caption(p, k))}</label>`).join('')}</div></details>` : ''}
 </section>
 <aside class="dv-design"><div class="dv-summary"><h3>模板学习</h3>${can ? btn('dv-import', '单独导入 PPT', 'upload', 'small') : ''}</div>${history(p, v)}
 <h3>视觉主题</h3>${styles(p, v, 'dv-theme', !can, sample ? { learned: { ...sample.palette, name: '历史样本' } } : {})}
 <h3>图文页布局</h3>${layouts(p, v, 'dv-layout', !can)}
 <small>模板只保留样式特征和确认过的页序。工作台可按项目换版，原始业务结果保持不变。</small>
 ${s.deliveryReview ? `<div class="dv-audit">${e(s.deliveryReview.by)}　${date(s.deliveryReview.time)}<p>${e(s.deliveryReview.why)}</p></div>` : ''}
 </aside></div>`;
}
export function delivery() {
  if (session?.id !== space().id || session.rev !== space().rev) start();
  return `<section id="delivery-designer" class="card dv-builder">${body()}</section>`;
}

function review() {
  const p = publication();
  modal(
    '核对交付定义',
    form(
      'dv-save',
      notice('修改后需要重新确认业务定义、试做和独立验收。已发布版本和已有项目保持原样。') +
        Object.entries(session.variants)
          .map(
            ([
              key,
              v,
            ]) => `<h4>${e(p.catalog.variants[key].name)}　${session.def === key ? '默认' : ''}</h4><p>${e(v.purpose)}</p><small>${e(v.order.map((id) => topics(p, key)[id].title).join('、'))}</small>
 <p>${e(p.themes[v.theme]?.name || '历史样本')}　${e(p.layouts[v.layout])}　${v.source ? '样本 ' + e(v.source.slice(0, 12)) : '组件默认样式'}</p>`
          )
          .join('') +
        area(
          'why',
          '核对说明',
          '',
          '说明受众差异、样本适用范围和必须保留的条件',
          3,
          'required maxlength="700"'
        ) +
        check('checked', '我已核对所有版本的必答内容、页序和版式，确认所选样本有权复用。'),
      '保存交付定义'
    )
  );
}
handlers({
  'dv-import': () =>
    modal(
      '学习一份演示模板',
      form(
        'dv-upload',
        notice(
          '单独上传只提取样式和章节位置，不学习正文、不保存原件。历史项目中的交付件也会自动出现在候选中。'
        ) +
          '<label class="field"><span>参考 PPT（.pptx）</span><input type="file" required name="reference" accept=".pptx"></label>' +
          input('title', '样本名称', '', '如 客户沟通模板', 'required maxlength="80"') +
          check('authorized', '确认已获本团队使用授权。此文件未用作独立验收对照。'),
        '提取版式'
      )
    ),
  'dv-retire': (key) =>
    reason(
      'retire',
      '撤下样本',
      '撤下',
      { key },
      notice('使用这份样本的交付版本需要重新确认。'),
      '说明撤下原因'
    ),
  'dv-review': review,
  'dv-move': (arg) => {
    shift(target().order, arg);
    refresh();
  },
  'dv-switch': (key) => {
    session.key = key;
    refresh();
  },
  'dv-default': () => {
    session.def = session.key;
    refresh();
  },
  'dv-theme': (key) => {
    target().theme = key;
    refresh();
  },
  'dv-layout': (key) => {
    target().layout = key;
    refresh();
  },
  'dv-sample': chooseSample,
  'dv-from-order': orderFromSample,
});
watch({
  deliveryPurpose: (el) => {
    if (target().purpose !== el.value) {
      target().purpose = el.value;
      $('#delivery-state').innerHTML = pill('尚未保存', 'amber');
    }
  },
  dvExtra: (el) => {
    const v = target();
    v.additional = v.additional.filter((k) => k !== el.value);
    if (el.checked) v.additional.push(el.value);
    refresh();
  },
});
forms({
  'dv-upload': async ({ reference, title, authorized }) => {
    if (!reference?.name.toLowerCase().endsWith('.pptx')) throw Error('请选择 .pptx 文件');
    const before = session;
    await update(
      'upload',
      { use: 'template', name: title + '.pptx', authorized, data: await inputData(reference) },
      async (reply) => {
        if (!reply.updated && space().rev === before.rev + 1) session = { ...before, rev: space().rev };
        await B.go(2, true);
      }
    );
  },
  'dv-save': (data) =>
    update('delivery', { ...data, delivery: { default: session.def, variants: session.variants } }),
});
