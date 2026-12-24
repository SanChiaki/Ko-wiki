// The editor keeps evidence separate. Only the selected, editable definition is submitted.
import {
  area,
  e,
  file64,
  handlers,
  input,
  notice,
  pill,
  select,
  send,
  small,
  space,
  toast,
  values,
  watch,
} from './build-base.js';
import { mapFields, updateMap } from './delivery-map.js';

const kinds = [
  ['text', '文字'],
  ['diagram', '可编辑示意图'],
  ['table', '表格'],
  ['chart', '原生图表'],
  ['image', '图片'],
  ['other', '其他内容'],
];
const split = (v) =>
  String(v || '')
    .split(/[、\n]/)
    .map((t) => t.trim())
    .filter(Boolean);
const sentences = (v) =>
  String(v || '')
    .split('\n')
    .map((t) => t.trim())
    .filter(Boolean);
const check = (name, label, on) =>
  `<label class="tick"><input type="checkbox" name="${e(name)}" ${on ? 'checked' : ''}><span>${e(label)}</span></label>`;
const asText = (v) => (Array.isArray(v) ? v : []).join('、');

function partFields(part, key, i, initial) {
  const name = key + 'p' + i + '_';
  const notes = initial?.checks.filter((r) => r.exceptions.length) || [];
  const box = part.box || [0, 0, 100, 100];
  const table = part.kind === 'table';
  return `<details class="du-part">
    <summary><span>${i + 1}　<span class="du-part-label">${e(part.name || '新区域')}</span></span>
     ${initial ? pill(notes.length ? notes.length + ' 个差异' : '初稿符合样例', notes.length ? 'amber' : 'green') : ''}</summary>
    ${check(name + 'on', '保留这个区域', true)}
    ${check(name + 'conditional', '仅特定条件下出现，请在下方写明条件。未提供对应实例依据时单列待核。', !!part.conditional)}
    <div class="du-two">${input(name + 'name', '区域名称', part.name, '例如处置清单', 'maxlength="80"')}
    ${select(name + 'kind', '用什么表达', kinds, part.kind, 'data-part-kind')}</div>
    ${area(name + 'show', '应该看见什么', part.show, '可说明适用条件和例外', 2, 'maxlength="600"')}
    ${input(name + 'anchors', '短标题或标注（选填）', asText(part.anchors), '多项用顿号分开', '')}
    <div class="du-diagram" ${part.kind === 'diagram' ? '' : 'hidden'}>${check(name + 'single', '这些文字是同一张图内的标注。未勾选时按不同分图的标题核对。', !!part.singleDiagram)}</div>
    <div class="du-table" ${table ? '' : 'hidden'}>
      ${input(name + 'columns', '表头，从左到右', asText(part.columns), '用顿号分开', '')}
      ${area(name + 'subjects', '第一列必须出现的项目', asText(part.subjects), '同义写法用 / 分开', 2, '')}
      ${input(name + 'filled', '每行必填的列（选填）', asText(part.filled), '按表头名称填写，例如依据', '')}
      ${input(name + 'uniqueBy', '用哪些列一起区分每行（选填）', asText(part.uniqueBy), '例如设备、型号。组合相同的行将被标记', '')}
    </div>
    ${notes.length ? `<div class="du-notes"><b>初稿与历史样例的差异</b>${notes.map((r) => `<small>${e(r.label)}　${r.support} 页满足，例外见 ${e(r.exceptions.join('、'))}</small>`).join('')}${initial.observed.length ? `<small>样例首列出现过　${e(initial.observed.map((o) => o.label + ' × ' + o.count).join('、'))}</small>` : ''}</div>` : ''}
    <details><summary>核对位置（页面百分比）</summary>
      <div class="du-box">${['左边', '上边', '宽度', '高度'].map((label, n) => `<label class="field"><span>${label}</span><input name="${name}b${n}" type="number" min="0" max="100" step="any" value="${e(box[n])}"></label>`).join('')}</div>
      <small>从页面左上角算起。只要内容中心落在区域内就参与检查。</small>
    </details>
  </details>`;
}

function unitFields(unit, i, active, source, open = false) {
  const key = 'du_' + i + '_';
  const initial = source?.examples?.length;
  return `<details class="du-unit" data-unit="${key}" ${open ? 'open' : ''}>
   <summary><span class="du-title">${e(unit.name || '新交付单元')}</span>　<span class="du-choice">${pill(active ? '已选用' : '未选用', active ? 'blue' : 'gray')}</span> ${initial ? pill('建议符合 ' + source.matched + ' / ' + initial + ' 页', source.matched === initial ? 'blue' : 'amber') : ''}</summary>
   ${check(key + 'on', '采用这份说明，试做和验收时检查同页结构', active)}
   ${initial ? `<small>共同要求按 ${initial} 份样例核对${source.total > initial ? '，共 ' + source.total + ' 页，仅抽样' : ''}。修改后请重新试做。</small>` : ''}
   ${
     source?.group && source.matched < initial
       ? `<details><summary>让 Flash 根据例外再提一版</summary>
     ${check(key + 'authorize', '只允许发送本组原始学习样例及初稿。不会发送下方试验文件和编辑内容。', false)}
     ${small('du-revise', '复核历史样例', source.group, 'chat')}</details>`
       : ''
   }
   ${source?.review?.length ? `<details class="du-notes"><summary>修订理由与待核条件</summary>${source.review.map((v) => `<small>${e(v)}</small>`).join('')}</details>` : ''}
   ${(source?.interpretation || []).map((v) => notice(v, 'amber')).join('')}
   ${input(key + 'name', '交付单元名称', unit.name, '例如同类方案对照', 'maxlength="80"')}
   ${area(key + 'purpose', '读者用这一页核实什么', unit.purpose, '', 2, 'maxlength="600"')}
   ${area(key + 'repeat', '哪些情况需要另出一页', unit.repeat, '', 2, 'maxlength="600"')}
   <h4>同页内容</h4>
   ${mapFields()}
   <small>点开一个区域即可修改。短标题、表头和项目用顿号分开，同义写法用 / 分开。示意图按标题顺序分别核对。</small>
   <div class="du-parts">${unit.parts.map((p, j) => partFields(p, key, j, source?.support?.[j])).join('')}</div>
   ${small('du-add-part', '添加区域', '', 'add')}
   ${area(key + 'ties', '哪些内容要一起改，每行一条', (unit.ties || []).join('\n'), '', 2, '')}
   ${area(key + 'reject', '哪些错误不能接受，每行一条', (unit.reject || []).join('\n'), '', 2, '')}
   <small>意图、分组和联动说明会交给模型。数值和实例覆盖需要独立依据，不会由这些文字自动判定。</small>
   <div class="actions">${small('du-save', '下载这份说明', '', 'download')}</div>
  </details>`;
}

export function unitEditor(policy = {}, proposals = []) {
  const current = policy.units || [];
  const offered = proposals.filter((x) => x.unit && !current.some((u) => u.name === x.unit.name));
  const count = current.length + offered.length;
  return `<details class="du-editor" ${count ? 'open' : ''}><summary>同页交付要求　<span class="du-count">${current.length} 已选用</span>　${offered.length} 个建议</summary>
    <p>把读者需要一起核对的图、表和说明放在同一页，称为一个交付单元。选用后将同时要求输出 PPT。只有勾选的内容会随版本保存。</p>
    ${proposals
      .filter((x) => x.error)
      .map((x) => notice('第 ' + x.group + ' 组说明暂时无法解析。' + x.error, 'amber'))
      .join('')}
    <div class="du-list">${current.map((u, i) => unitFields(u, i, true)).join('')}${offered.map((r, i) => unitFields(r.unit, current.length + i, false, r)).join('')}</div>
    <div class="actions">${small('du-add', '手工添加', '', 'add')}<label class="btn small">导入交付说明<input hidden name="du_file" type="file" accept=".json"></label></div>
    <details class="du-preview"><summary>用一份 PPT 试验当前要求</summary>
      <p>上传到当前 Studio 进行核对，不调用模型，不加入学习或验收记录。先勾选要试的说明，无需保存。</p>
      <label class="field"><span>成品 PPT</span><input name="du_pptx" type="file" accept=".pptx"></label>
      <label class="field"><span>独立实例清单（可选 JSON）</span><input name="du_facts" type="file" accept=".json"></label>
      <details><summary>对照实际画面（可选）</summary>
        <p>请用同一软件导出成品和样例的完整页面。Studio 不会在服务器中运行上传的文稿。</p>
        <label class="field"><span>本次成品的逐页图片，按页码命名</span><input name="du_renders" type="file" accept=".png,.jpeg,.jpg" multiple></label>
        <label class="field"><span>同一种页面的不同历史样例，2 至 12 张</span><input name="du_looks" type="file" accept=".png,.jpeg,.jpg" multiple></label>
        <small>样例仅用于一份说明。逐张与组内其他样例比，取各自最高相似度的最小值，作为画面差异提醒。新增风格需要人工确认。</small>
      </details>
      ${small('du-preview', '检查这份成品', '', 'check')}<div class="du-result" aria-live="polite"></div>
    </details>
    <small>自动检查覆盖区域、标题和表格项目。新画法需要相应的绘图能力。检查失败时会指出缺项。</small>
   </details>`;
}

function oneUnit(data, key) {
  const read = (k) => String(data[key + k] || '').trim();
  const parts = [];
  for (let i = 0; i < 16; i++) {
    const at = 'p' + i + '_';
    if (!data[key + at + 'on']) continue;
    const kind = read(at + 'kind');
    parts.push({
      name: read(at + 'name'),
      show: read(at + 'show'),
      kind,
      ...(data[key + at + 'conditional'] ? { conditional: true } : {}),
      ...(kind === 'diagram' && data[key + at + 'single'] ? { singleDiagram: true } : {}),
      box: [0, 1, 2, 3].map((n) => {
        const value = read(at + 'b' + n);
        if (!value) throw Error('请填写核对位置');
        return Number(value);
      }),
      anchors: split(read(at + 'anchors')),
      columns: kind === 'table' ? split(read(at + 'columns')) : [],
      subjects: kind === 'table' ? split(read(at + 'subjects')) : [],
      ...(kind === 'table' && read(at + 'filled') ? { filled: split(read(at + 'filled')) } : {}),
      ...(kind === 'table' && read(at + 'uniqueBy') ? { uniqueBy: split(read(at + 'uniqueBy')) } : {}),
    });
  }
  if (!read('name') || !read('purpose') || !read('repeat') || !parts.length || parts.some((v) => !v.name))
    throw Error('选用的交付说明需要名称、目的、分组条件和至少一个有名称的区域');
  return {
    name: read('name'),
    purpose: read('purpose'),
    repeat: read('repeat'),
    parts,
    ties: sentences(read('ties')),
    reject: sentences(read('reject')),
  };
}

// Consume only the known form fields. Do not forward identifiers, source files or evidence.
export function readUnits(data) {
  const chosen = [];
  for (const k of Object.keys(data)) {
    if (/^du_\d+_on$/.test(k) && data[k]) chosen.push(oneUnit(data, k.slice(0, -2)));
  }
  for (const k of Object.keys(data)) if (k.startsWith('du_')) delete data[k];
  if (chosen.length) data.units = chosen;
  return data;
}

function add(target, unit) {
  const list = target.closest('.du-editor').querySelector('.du-list');
  if (!Array.isArray(unit?.parts) || !unit.parts.length || unit.parts.length > 16)
    throw Error('请检查交付单元的区域');
  const i = list.childElementCount;
  list.insertAdjacentHTML('beforeend', unitFields(unit, i, false, null, true));
  list.lastElementChild.scrollIntoView({ block: 'nearest' });
}
const blank = { kind: 'text', name: '', show: '' };
handlers({
  'du-revise': async (group, button) => {
    const state = space(),
      unit = button.closest('[data-unit]');
    if (!button.form.elements.namedItem(unit.dataset.unit + 'authorize').checked)
      throw Error('请先确认允许 Flash 复查本组学习样例');
    const proposal = await send({
      id: state.id,
      rev: state.rev,
      op: 'reviewUnit',
      group: Number(group),
      authorized: true,
    });
    if (state !== space() || !unit.isConnected) return;
    const list = unit.closest('.du-list');
    list.insertAdjacentHTML('beforeend', unitFields(proposal.unit, list.childElementCount, false, proposal, true));
    list.lastElementChild.scrollIntoView({ block: 'start' });
    toast('已在末尾另列修订建议，请核对后选用。');
  },
  'du-preview': async (_, button) => {
    const f = button.form,
      target = button.closest('.du-preview').querySelector('.du-result');
    target.replaceChildren();
    const { units } = readUnits(values(f));
    if (!units?.length) throw Error('请在上方勾选要试的交付说明');
    const file = await file64(f.elements.du_pptx.files[0]);
    const checks = f.elements.du_facts.files[0];
    if (checks?.size > 512000) throw Error('请精简实例清单后重试');
    const instances = checks ? JSON.parse(await checks.text()) : undefined;
    if (checks && (!instances || typeof instances !== 'object' || Array.isArray(instances)))
      throw Error('实例清单格式不正确');
    const selected = [...f.elements.du_renders.files],
      refs = [...f.elements.du_looks.files];
    const size = [...selected, ...refs, f.elements.du_pptx.files[0], checks].reduce(
      (sum, x) => sum + (x?.size || 0),
      0
    );
    if (size > 24 * 1024 ** 2 - 65536) throw Error('资料总量过大，请压缩页面图后重试，或用本机命令核对');
    if (refs.length && (!selected.length || units.length !== 1 || refs.length < 2 || refs.length > 12))
      throw Error('画面对照需要选一份说明，提供本次成品逐页图片和 2 至 12 张同类历史样例');
    if (selected.length > 1) {
      const index = (v) => Number(v.name.match(/(\d+)\.(?:png|jpe?g)$/i)?.[1]);
      selected.sort((a, b) => index(a) - index(b));
      if (selected.some((v, i) => index(v) !== i + 1)) throw Error('成品页面图请从 1 开始连续编号');
    }
    const renders = selected.length ? await Promise.all(selected.map(file64)) : undefined;
    const looks = refs.length ? await Promise.all(refs.map(file64)) : undefined;
    const state = space();
    const r = await send({
      id: state.id,
      rev: state.rev,
      op: 'previewUnits',
      units,
      file,
      instances,
      renders,
      looks,
    });
    if (state !== space() || !target.isConnected) return;
    const scope =
      r.scope === 'instances' ? '按提供的实例和事实核对。' : '只检查是否存在满足结构的页面。实例覆盖和取数未测。';
    const visual = r.checkedRenders
      ? '已查指定区域是否可见，页面图与文件是否对应需自行确认。'
      : '未检查实际画面。';
    target.innerHTML =
      notice(scope + visual + '业务可执行性仍待核实。') +
      r.rows
        .map(
          (v) => `<div class="du-result-line"><b>${e(v.name)}　${v.page ? '第 ' + v.page + ' 页' : '无对应页'}</b>
      ${pill(v.missing.length ? '需修正' : '所选检查符合', v.missing.length ? 'red' : 'blue')}
      <small>${e(v.missing.join('、') || '共核对 ' + v.tests + ' 项，含 ' + v.requiredFacts + ' 条独立事实')}</small>
      ${v.conditional?.length ? `<small>条件待核　${e(v.conditional.join('、'))}</small>` : ''}
      ${v.unverified?.length ? `<small>未测　${e(v.unverified.join('、'))}</small>` : ''}</div>`
        )
        .join('');
    if (r.appearance) {
      const v = r.appearance,
        focus = v.inspected.length ? v.inspected : [v.closest];
      const note = focus.map((n) => '第 ' + n + ' 页 ' + v.pages[n - 1].score + '%').join('、');
      const msg =
        (v.needsReview ? '画面需复核。' : '所查画面在样例范围内。') +
        '同类样例下沿 ' +
        v.lowerBound +
        '%。' +
        (v.inspected.length ? '按已定位的页面对照。' : '结构未匹配，仅供查找最像的页面。') +
        note +
        '。';
      target.insertAdjacentHTML('beforeend', notice(msg, v.needsReview ? 'amber' : 'blue'));
    }
  },
  'du-add': (_, button) => add(button, { name: '', purpose: '', repeat: '', parts: [blank] }),
  'du-add-part': (_, button) => {
    const unit = button.closest('[data-unit]'),
      list = unit.querySelector('.du-parts');
    if (list.childElementCount >= 16) throw Error('同页最多保留 16 个区域');
    list.insertAdjacentHTML('beforeend', partFields(blank, unit.dataset.unit, list.childElementCount));
    updateMap(unit);
    list.lastElementChild.open = true;
    list.lastElementChild.querySelector('input[type=text],input:not([type])')?.focus();
  },
  'du-save': (_, button) => {
    const item = button.closest('[data-unit]');
    const def = oneUnit(values(button.form), item.dataset.unit);
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([JSON.stringify(def, null, 2)], { type: 'application/json' }));
    link.download = '交付说明.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  },
});

watch({
  du_file: async (input) => {
    try {
      const file = input.files[0];
      if (!file) return;
      if (file.size > 512000) throw Error('说明文件过大，请只保留交付要求');
      const obj = JSON.parse(await file.text());
      const items = Array.isArray(obj) ? obj : obj.units || [obj.unit || obj];
      if (!Array.isArray(items) || !items.length || items.length > 12) throw Error('请检查导入的交付说明数量');
      for (const item of items) add(input, item);
      toast('已导入，检查并勾选后再保存');
    } catch (err) {
      toast('导入失败。' + err.message);
    } finally {
      input.value = '';
    }
  },
});
document.addEventListener('change', (ev) => {
  if (ev.target.matches('select[data-part-kind]')) {
    const region = ev.target.closest('.du-part');
    region.querySelector('.du-table').hidden = ev.target.value !== 'table';
    region.querySelector('.du-diagram').hidden = ev.target.value !== 'diagram';
  }
});
document.addEventListener('input', (ev) => {
  const editor = ev.target.closest('.du-editor');
  if (!editor) return;
  editor.querySelector('.du-result')?.replaceChildren();
  const unit = ev.target.closest('[data-unit]');
  if (!unit) return;
  const key = unit.dataset.unit;
  if (ev.target.name === key + 'on') {
    unit.querySelector('.du-choice').innerHTML = pill(
      ev.target.checked ? '已勾选' : '未选用',
      ev.target.checked ? 'blue' : 'gray'
    );
    const count = [...editor.querySelectorAll('[data-unit]')].filter(
      (u) => ev.target.form.elements.namedItem(u.dataset.unit + 'on').checked
    ).length;
    editor.querySelector('.du-count').textContent = count + ' 已勾选';
  }
  if (ev.target.name === key + 'name')
    unit.querySelector('.du-title').textContent = ev.target.value || '新交付单元';
  const part = ev.target.closest('.du-part');
  if (!part) return;
  if (ev.target.name.endsWith('_name'))
    part.querySelector('.du-part-label').textContent = ev.target.value || '新区域';
  if (/_(name|on|b[0-3])$/.test(ev.target.name)) updateMap(unit);
});
