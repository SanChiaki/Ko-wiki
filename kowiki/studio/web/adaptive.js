import { area, e, file64, check } from './build-base.js';
import { readUnits, unitEditor } from './delivery-units.js';

export const supported = '.xlsx,.csv,.pptx,.docx,.pdf,.txt,.md';
const types = { pptx: 'PPT', docx: 'Word', xlsx: 'Excel' };
export const formatNames = (plan) => (plan?.formats || []).map((k) => types[k]).join('、') || '按任务选择';

function choices(policy = {}, required = []) {
  return `<div class="actions">${Object.entries(types)
    .filter(([id]) => !required.includes(id))
    .map(
      ([id, name]) =>
        `<label class="tick"><input name="format_${id}" type="checkbox" ${policy.formats?.includes(id) ? 'checked' : ''}><span>${name}</span></label>`
    )
    .join('')}</div>`;
}

export function additionalFormats(required = [], selected = []) {
  const intro = required.length
    ? `每次交付都包含 ${e(formatNames({ formats: required }))}。`
    : '不勾选时，Agent 根据本次目标和资料选择格式。';
  if (required.length === Object.keys(types).length) return `<p>${intro}</p>`;
  return `<p>${intro}可勾选本次需要的文件，不改变发布设置。</p>${choices({ formats: selected }, required)}`;
}

export function outputFields(policy = {}, proposals = []) {
  return `<details><summary>交付文件与表达偏好 · ${e(formatNames(policy))}</summary>
    <p>留空时由 Agent 根据目标和资料选择文件与篇幅。勾选的文件是每次交付的要求。</p>${choices(policy)}
    ${area('expression', '表达偏好', policy.expression || '', '例如按评审主题组织，重要差异配图。篇幅视情况而定。', 2, 'maxlength="1600"')}</details>${unitEditor(policy, proposals)}`;
}

export function outputData(values) {
  const data = { ...values, formats: [] };
  for (const k of Object.keys(types)) {
    if (data['format_' + k]) data.formats.push(k);
    delete data['format_' + k];
  }
  return readUnits(data);
}

export const requestField = (value) =>
  area(
    'request',
    '本次交付要求（选填）',
    value || '',
    '说明面向谁、重点讲什么、需要哪些明细。只对本次有效。',
    2,
    'maxlength="1600"'
  );

export function projectFields(required) {
  return `<label class="field"><span>本次项目资料</span><input type="file" required multiple name="files" accept="${supported}"></label>
  <small>可混合上传 Excel、CSV、PPT、Word、PDF 和文本，合计不超过 24 MB。图片或扫描件需先识别文字。</small>
  ${requestField()}
  <details><summary>补充文件要求或参考样式</summary>
    ${additionalFormats(required)}
    <label class="field"><span>仅参考样式的 PPT（选填）</span><input type="file" name="style" accept=".pptx"></label>
    ${check('authorized', '我有权参考该样式。只提取配色、字体和布局，不引用其中的项目数据。', false)}</details>`;
}

export async function projectOptions(v, f) {
  if (!f.elements.namedItem('request')) return {};
  const sample = f.elements.namedItem('style')?.files[0];
  if (sample && !v.authorized) throw Error('请先确认版式参考授权');
  return {
    request: v.request,
    formats: outputData(v).formats,
    ...(sample ? { style: { data: await file64(sample), authorized: true } } : {}),
  };
}
