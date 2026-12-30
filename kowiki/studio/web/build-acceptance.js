// The whole independent project on one page: files, delivery questions and replay cases.
// The host supplies names and typed slots. Nothing here is preselected or suggests an expected value.
import { displayChoice, replay } from './build-criteria.js';
import { validationInputs } from './build-verification.js';
import { inputData, inputRows } from './input-upload.js';
import { B, $, e, btn, notice, form, input, check, modal, opts, space, handlers, forms, fetchData, update,
  progress } from './build-base.js';

const plain = { none: ['pending', 'exists', 'grounded'], text: ['eq', 'contains', 'excludes', 'number', 'judge'] };
const slides = ['deliveryMode', 'visualProfile', 'visualGoal', 'render', 'visualQuality'];
const names = { blind: '项目输入', gold: '参考稿', rubric: '交付要素', probes: '判断用例' };
const box = (name, label, options, extra = '') =>
  `<select name="${e(name)}" aria-label="${e(label)}" ${extra}>${opts([['', label], ...options])}</select>`;
const cell = (name, label, extra = '') => `<input name="${e(name)}" aria-label="${e(label)}" ${extra}>`;
const titled = (label, control) => `<label class="ex-cell"><small>${e(label)}</small>${control}</label>`;
const pick = (name, label) => `<label class="ex-pick"><input type="checkbox" name="${e(name)}"><span>${e(label)}</span></label>`;
const file = (name, label, hint, extra = '') =>
  `<label class="field"><span>${e(label)}</span><input type="file" name="${name}" ${extra}><small>${e(hint)}</small></label>`;

function deliveryRow(n) {
  const x = B.exam;
  const ops = Object.entries(x.ops).filter(([, k]) => plain.none.includes(k) || plain.text.includes(k)).map(([label, k]) => [k, label]);
  const parts = x.pages.flatMap(p => [[p.id + '|', `第 ${p.number} 页（整页）`],
    ...p.items.map(i => [p.id + '|' + i.id, `第 ${p.number} 页 · ${i.label}`])]);
  return `<div class="ex-row" data-delivery="${n}">${box('part' + n, '检查哪里', parts)}${box('op' + n, '怎么核对', ops)}
    ${cell('want' + n, '应有的结果', 'maxlength="1000" placeholder="应有的结果"')}
    <label class="ex-pick"><input type="checkbox" name="key${n}" checked><span>关键项</span></label></div>`;
}
function caseRow(d, n) {
  const x = B.exam, id = `c${d}-${n}`, decision = x.decisions[d];
  const keys = [...new Set(decision.results.flatMap(r => r.keys))];
  const slot = key => {
    const f = x.inputs[key], label = f.label + (f.unit ? '（' + f.unit + '）' : '');
    const choices = f.choices ?? (f.type === 'boolean' ? ['true', 'false'] : null);
    return titled(label, choices ? box(`${id}:${key}`, '不提供', [['空值', '明确缺失'], ...choices.map(c => [c, displayChoice(c)])]) :
      cell(`${id}:${key}`, label, 'maxlength="220" placeholder="不提供"'));
  };
  return `<div class="ex-row" data-case="${id}">${keys.map(slot).join('')}
    ${decision.results.length > 1 ? titled('核对哪个结果', `<select name="${id}-result">${opts(decision.results.map(r => [r.id, r.label.split(' · ').slice(1).join(' · ') || r.label]))}</select>`) : ''}
    <span class="ex-want">${wanted(id, decision.results[0])}</span></div>`;
}
function wanted(id, result) {
  const choices = result?.choices ?? (result?.type === 'boolean' ? ['true', 'false', '待核'] : null);
  const label = '预期结果' + (result?.unit ? '（' + result.unit + '）' : '');
  return titled(label, choices ? box(id + '-want', '请选择', choices.map(c => [c, displayChoice(c)])) :
    cell(id + '-want', label, 'maxlength="220"'));
}

function delivery() {
  return `<section class="ex-part"><h3>交付稿里要核对什么</h3>
    <p>写出这个项目应有的结果。选“待核”表示这一处必须标为待核，不用填写。数值写成“9 根”。</p>
    <div id="ex-delivery">${[0, 1, 2].map(deliveryRow).join('')}</div>
    <div class="actions">${btn('examRow', '再加一行', 'add', 'slim', 'delivery')}</div>
    <details><summary>已有要素表，改为上传</summary>${file('rubricFile', '交付要素表', '上传后不再使用上面的填写。', 'accept=".xlsx"')}</details></section>`;
}
function judgment() {
  const x = B.exam;
  return `<section class="ex-part"><h3>业务定义应当是什么样</h3>
    <p>下面列出当前定义里的全部对象，没有标出现在的对应关系。请按业务事实勾选和填写。</p>
    <h4>应当有的业务对象</h4><div class="ex-picks">${x.objects.map((o, i) => pick('o' + i, o.label)).join('')}</div>
    ${x.questions.length ? `<h4>每个业务问题由哪项判断回答</h4>${x.questions.map((q, i) =>
      `<div class="ex-row"><span>${e(q.label)}</span>${box('q' + i, '选择判断', x.decisions.map(d => [d.id, d.label]))}</div>`).join('')}` : ''}
    ${x.decisions.map((d, i) => `<div class="ex-decision"><h4>${e(d.label)}</h4>
      <small>应当读取哪些对象</small><div class="ex-picks">${x.objects.map((o, j) => pick(`r${i}-${j}`, o.label)).join('')}</div>
      <small>判断用例。两行只改一项输入，才能看出它是否起作用。留空表示不提供，“空值”表示明确缺失。</small>
      <div id="ex-case-${i}">${[0, 1].map(n => caseRow(i, n)).join('')}</div>
      <div class="actions">${btn('examRow', '再加一行', 'add', 'slim', i)}</div></div>`).join('')}
    <details><summary>已有用例表，改为上传</summary>${file('probesFile', '本体验收用例', '上传后不再使用上面的填写。', 'accept=".xlsx,.json"')}</details></section>`;
}

async function open() {
  if (B.step !== 4) await B.go(4);
  // How to grade is known only to the acceptance view. Without it the host would assume a template.
  if (!space().validationView) B.s = await fetchData('detail', { section: 'validation' });
  const x = B.exam = await fetchData('exam');
  const s = space(), ready = Object.entries(x.have).filter(([, v]) => v.length);
  modal('用一个没参与构建的项目验收', form('exam',
    (ready.length ? notice('已登记：' + ready.map(([k, v]) => names[k] + ' ' + v.join('、')).join('；') + '。' + (ready.length < 4 ? '下面只需补上缺的部分。' : '') + '要改已登记的内容，请先在“验收资料与对照”里撤下。', 'green', 'check') : '') +
    `<section class="ex-part"><h3>项目和文件</h3><div class="field-row">
      ${input('case', '独立项目编号', x.case, '与输入里的范围一致', x.case ? 'readonly' : 'required maxlength="90"')}
      ${x.have.blind.length ? '' : file('inputs', '项目输入', '没有参加过学习和试做的项目。', 'multiple required')}
      ${x.have.gold.length ? '' : file('reference', '参考稿', '由验收方提供，与成品同格式，不能用生成件。', 'required accept=".pptx,.docx,.xlsx"')}</div></section>` +
    (x.have.rubric.length ? '' : delivery()) + (x.have.probes.length ? '' : judgment()) +
    `<details><summary>验收方式</summary>${validationInputs(s, s.validation)}</details>` +
    (s.runtime ? check('allowImages', '允许按需识别独立输入中的图片和扫描页。不勾选则只读取文字和表格。每版定义只生成一次独立稿，生成后不能再改这项。', false) : '') +
    check('independent', '已核实资料来源。该项目未参与学习、试做和规则修订，参考稿独立于生成件。') +
    notice('项目输入和用例里的输入会交给模型处理。参考稿、核对要求和预期结果不发给模型。', 'blue', 'lock'),
  '允许模型处理并开始验收', btn('close', '取消')), 'wide-dialog');
  const render = $('#modal [name=render]');
  if (render) render.checked = true;
}

function deliveryRows(d) {
  const x = B.exam, seen = new Set();
  return Object.keys(d).filter(k => /^part\d+$/.test(k) && d[k]).map(k => {
    const n = k.slice(4), [page, element] = d[k].split('|'), op = d['op' + n], want = d['want' + n].trim();
    const where = x.pages.find(p => p.id === page);
    const name = `第 ${where.number} 页 ${where.items.find(i => i.id === element)?.label || '整页'}`;
    if (!op) throw Error(name + '：请选择怎么核对');
    if (plain.text.includes(op) && !want) throw Error(name + '：请填写应有的结果');
    const base = `${name} · ${Object.entries(x.ops).find(([, v]) => v === op)[0]}`;
    let label = base;
    for (let i = 2; seen.has(label); i++) label = base + ' ' + i;
    seen.add(label);
    const row = { label, page, element, op, critical: d['key' + n], expected: plain.none.includes(op) ? '' : want, unit: '' };
    if (op === 'number') {
      const parts = /^(-?\d+(?:\.\d+)?)\s*(.*)$/.exec(want);
      if (!parts) throw Error(name + '：数值请写成“9 根”');
      Object.assign(row, { expected: parts[1], unit: parts[2] });
    }
    return row;
  });
}
function probeRows(d) {
  const x = B.exam, rows = [];
  x.objects.forEach((o, i) => d['o' + i] && rows.push({ label: '业务对象 · ' + o.label, kind: 'object', object: o.id }));
  x.questions.forEach((q, i) => d['q' + i] && rows.push({ label: '业务问题 · ' + q.label.slice(0, 100), kind: 'question', question: q.id, object: d['q' + i] }));
  x.decisions.forEach((r, i) => {
    x.objects.forEach((o, j) => d[`r${i}-${j}`] && rows.push(
      { label: `${r.label.slice(0, 50)} · 读取${o.label}`, kind: 'link', start: r.id, end: o.id, role: 'input' }));
    for (let n = 0; `c${i}-${n}-want` in d; n++) {
      const id = `c${i}-${n}`, given = key => d[`${id}:${key}`]?.trim();
      const filled = Object.keys(d).some(k => k.startsWith(id + ':') && d[k].trim());
      const want = d[id + '-want'].trim();
      if (!filled && !want) continue;
      if (!filled || !want) throw Error(`${r.label} 第 ${n + 1} 行：输入和预期结果都要填写`);
      const spec = r.results.find(v => v.id === (d[id + '-result'] || r.results[0].id));
      rows.push({ label: `${r.label.slice(0, 60)} · 用例 ${n + 1}`, kind: 'behavior', object: r.id,
        ...replay(spec, x.inputs, given, want, spec.numeric ? 'number' : 'text') });
    }
  });
  return rows.map(r => ({ ...r, weight: 1, critical: true }));
}

handlers({
  exam: open,
  examRow: where => {
    const list = where === 'delivery' ? $('#ex-delivery') : $('#ex-case-' + where);
    const n = list.children.length;
    list.insertAdjacentHTML('beforeend', where === 'delivery' ? deliveryRow(n) : caseRow(Number(where), n));
  },
});
forms({
  exam: async (d, f) => {
    const x = B.exam, files = name => [...(f.elements[name]?.files || [])];
    const table = async (use, rows) => {
      const [sheet] = files(use + 'File');
      return x.have[use].length ? undefined : sheet ? { name: sheet.name, data: await inputData(sheet) } : rows(d);
    };
    const body = { rubric: await table('rubric', deliveryRows), probes: await table('probes', probeRows) };
    const [reference] = files('reference');
    progress('正在登记独立项目和考题…');
    if (files('inputs').length) Object.assign(body, { case: d.case, inputs: await inputRows(files('inputs')) });
    if (reference) body.reference = { name: reference.name, data: await inputData(reference) };
    if (Object.values(body).some(Boolean)) await update('exam', body, () => {});
    B.exam = null;
    // Slide options do not apply once the registered reference turns out to be a document or a sheet.
    const options = Object.fromEntries(['allowImages', ...(space().pptEvaluation ? slides : [])]
      .filter(k => k in d).map(k => [k, d[k]]));
    progress('正在生成独立稿，核对成品并执行判断用例…');
    await update('validate', { ...options, scope: d.case, independent: d.independent, consent: true,
      allowDsh: d.visualQuality && space().vision?.remote }, () => B.go(4));
    await B.handlers.signSheet();
  },
});
document.addEventListener('change', ev => {
  const id = /^(c(\d+)-\d+)-result$/.exec(ev.target.name || '');
  if (!id || !B.exam) return;
  const result = B.exam.decisions[id[2]].results.find(r => r.id === ev.target.value);
  ev.target.closest('.ex-row').querySelector('.ex-want').innerHTML = wanted(id[1], result);
});
