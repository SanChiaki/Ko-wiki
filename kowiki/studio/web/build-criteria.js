/* Independent answer books. Visible element names and field types carry no suggested expected values. */
import {
  B,
  $,
  e,
  btn,
  ico,
  small,
  line,
  notice,
  empty,
  input,
  area,
  select,
  form,
  modal,
  handlers,
  watch,
  forms,
  fetchData,
  update,
} from './build-base.js';

const titles = { rubric: '交付要素表', probes: '本体验收用例' };
const kinds = {
  object: '对象存在',
  field: '对象的属性',
  link: '输入或输出依赖',
  question: '业务问题',
  behavior: '决策回放',
  business: '业务验收',
};
const common = () => input('label', '本条检查什么？', '', '使用简短的业务名称', 'required maxlength="120"');
const get = () => B.criteria;
const reverse = (list, value) => Object.entries(list).find(([, key]) => key === value)?.[0] || '';
const keyOf = (map, key) => map[key]?.label || map[key]?.question || key;
const listOf = (map) => Object.keys(map).map((key) => [key, keyOf(map, key)]);
const pick = (name, label, items, initial = '') => select(name, label, [['', '请选择'], ...items], initial);
const flag = (name, word, on) =>
  `<label class="tick"><input type="checkbox" name="${name}" ${on ? 'checked' : ''}><span>${e(word)}</span></label>`;
function describe(row) {
  if (row.kind === 'business') return [
    get().business.axes[row.axis], row.path.join(' / '), row.op, JSON.stringify(row.other || row.terms || row.expected)
  ].join(' · ');
  if (row.op)
    return [row.page, reverse(get().ops, row.op), row.expected, row.unit].filter(Boolean).join(' · ');
  const obj = keyOf({ ...get().objects, ...get().decisions }, row.object),
    result = get().results.find((f) => f.id === row.result)?.label;
  return [
    kinds[row.kind] || '已有用例',
    obj,
    result,
    row.kind === 'behavior' ? '期望 ' + (row.expected ?? '待核') : null,
  ]
    .filter(Boolean)
    .join(' · ');
}
function refreshList() {
  const { rows } = get();
  $('#rules-list').innerHTML =
    rows
      .map((r, i) =>
        line(
          'check',
          r.label,
          describe(r),
          (r.kind === 'behavior' ? small('copy-row', '复制对照', i, 'copy') : '') +
            ico('delete-row', 'trash', '移除此项', i)
        )
      )
      .join('') || empty('还没有检查项', '可在下方逐项编制。');
  $('#criteria-count').textContent = String(rows.length);
  $('#save-rules').disabled = !rows.length;
}
function rubricFields() {
  const s = get();
  return (
    common() +
    `<div class="field-row">${pick(
      'testPage',
      '页面',
      s.pages.map((p) => [p.id, p.number + '　' + p.title])
    )}
 <div id="elements">${select('element', '页面要素', [['', '请先选择页面']])}</div></div>
 <div class="field-row">${select(
   'testOp',
   '如何核对',
   Object.entries(s.ops)
     .filter(([, v]) => v !== 'anchor')
     .map(([k, v]) => [v, k]),
   'eq'
 )}
 <div id="wants">${expectation('eq')}</div></div>`
  );
}
function expectation(op) {
  if (['pending', 'grounded', 'exists'].includes(op)) return notice('此项只检查状态，无需填写数值。');
  if (op === 'consistent')
    return pick(
      'expected',
      '须与哪一项相同',
      get().pages.flatMap((p) => p.items.map((i) => [i.id, p.title + ' · ' + i.label]))
    );
  if (op === 'number')
    return (
      input('expected', '应当等于', '', '填写数字', 'required type="number" step="any"') +
      input('unit', '计量单位', '', '如 米', 'maxlength="30"') +
      input('tolerance', '容差', 0, '', 'type="number" required step="any" min="0"')
    );
  if (op === 'judge') return area('expected', '判读依据', '', '写明怎样算通过、部分通过和不通过。', 3);
  return input(
    'expected',
    op === 'connect' ? '连接的起点与终点' : '独立期望值',
    '',
    op === 'connect' ? '起点代号→终点代号' : '按独立对照填写'
  );
}
export function displayChoice(c) {
  return c === 'true' ? '是' : c === 'false' ? '否' : c;
}
function inputs(fields, row = {}) {
  const s = get();
  return fields
    .map((key) => {
      const spec = s.inputs[key];
      const v = row.input?.[key];
      const label = spec.label + (spec.unit ? ' · ' + spec.unit : '');
      const val = v === null ? '空值' : (v ?? '');
      const choices = spec.choices ?? (spec.type === 'boolean' ? ['true', 'false'] : null);
      return choices
        ? select(
            'given-' + key,
            label,
            [['', '不提供'], ['空值', '明确缺失'], ...choices.map((c) => [c, displayChoice(c)])],
            val,
            ''
          )
        : input('given-' + key, label, val, '不提供', 'maxlength="220"');
    })
    .join('');
}
function scenario(result, row = {}) {
  if (!result) return '';
  const s = get();
  const primary = s.results.find((v) => v.id === result);
  if (!primary) return '<small>结果项已变化，请重新选择。</small>';
  const other = primary.decision ? [] : Object.keys(s.inputs).filter((k) => !primary.keys.includes(k));
  const expected = row.expected === null ? '待核' : (row.expected ?? '');
  const label = '预期结果' + (primary.unit ? ' · ' + primary.unit : '');
  const choices = primary.choices ?? (primary.type === 'boolean' ? ['true', 'false', '待核'] : null);
  const output = choices
    ? select('expected', label, [['', '请选择'], ...choices.map((c) => [c, displayChoice(c)])], expected)
    : input('expected', label, expected, '未知填待核，其余按结果单位填写');
  const kind = primary.decision
    ? ''
    : select(
        'outType',
        '结果类型',
        [
          ['number', '数值'],
          ['text', '文字'],
        ],
        primary.numeric ? 'number' : 'text'
      );
  return `<div class="field-row">${output + kind}</div>
 ${primary.decision && !primary.choices ? select('expectedStatus','预期状态（可选）',
    [['','只核对值'],['fact','有依据'],['conditional','有条件'],['unknown','待补证'],['outside','不适用']],row.expectedStatus,'') : ''}
 <small>每次回放独立提供输入。留空表示不提供，填入“空值”表示明确测试缺失。用复制对照只改一项输入和预期结果。</small>
 <div class="field-row">${inputs(primary.keys, row)}</div>
 ${other.length ? `<details><summary>其他输入</summary><div class="field-row">${inputs(other, row)}</div></details>` : ''}`;
}
const checks = {eq:'等于',text:'文字一致',gt:'大于',ge:'不小于',lt:'小于',le:'不大于',
  sum:'等于各项之和',oneOf:'属于允许集合',notIn:'不属于禁止集合'};
const choices = rows => rows.map(r => [r.id, r.label + ' · ' + r.id]);
function businessFields(axis) {
  const {ops,delivery} = get().business;
  return select('comparison','核对方式',ops[axis].map(k => [k,checks[k]])) +
    (axis === 'consistency'
      ? input('other','实际交付要素代号或完整路径','','选择 PPT 要素或输入文件路径','required list="delivery-keys"') +
        '<datalist id="delivery-keys">' + choices(delivery).map(([k,v]) => '<option value="' + e(k) + '">' + e(v) + '</option>').join('') + '</datalist>' +
        '<small>核对实际文件。Word 段落可填 ["delivery","docx",0]，Excel 单元格可填 ["delivery","xlsx","清单",1,2]，从 0 起。数字与文字核对可选“文字一致”。</small>'
      : area('reference','独立预期（JSON）','','例如 7、"甲"、["甲","乙"] 或 null。求和请填各项路径数组。',2));
}
function probeFields(kind, row = {}) {
  if (kind === 'business') {
    const {axes,facts} = get().business;
    return notice('各项分别验收。未测全或有一项失败都不能通过，不使用权重。') +
      select('axis','业务维度',Object.entries(axes)) +
      input('fact','待检验的事实代号或决策路径','','从下拉列表选择或输入完整路径','required list="fact-keys"') +
      '<datalist id="fact-keys">' + choices(facts).map(([k,v]) => '<option value="' + e(k) + '">' + e(v) + '</option>').join('') + '</datalist>' +
      '<small>同一判断出现多次时请填 ["facts","@scope","业务范围","决策代号","value"]。</small>' +
      '<div id="business-fields">' + businessFields('calculation') + '</div>';
  }
  const s = get(),
    objects = listOf(s.objects),
    decisions = listOf(s.decisions),
    targets = [...objects, ...decisions.map(([k, name]) => [k, '决策 · ' + name])];
  let more = '';
  if (kind === 'field') {
    more = `<div class="field-row"><div id="prop-choices">${select('field', '属性', [['', '请先选择对象']])}</div>${input('unit', '单位要求', '', '可选', 'maxlength="30"')}</div>`;
  } else if (kind === 'question') {
    more = pick('question', '对应哪个业务问题？', listOf(s.questions));
  } else if (kind === 'link') {
    more = `<div class="field-row">${
      select('role', '依赖用途', [
        ['input', '读取输入'],
        ['output', '影响输出'],
      ]) + pick('end', '关联对象或决策', targets)
    }</div>`;
  } else if (kind === 'behavior') {
    more =
      pick(
        'result',
        '要检查的结果项',
        s.results.map((x) => [x.id, x.label]),
        row.result
      ) + `<div id="scenario">${scenario(row.result, row)}</div>`;
  }
  return (
    pick(
      'testObject',
      { link: '依赖起点', behavior: '决策事项', question: '对应对象或决策' }[kind] || '对应对象',
      kind === 'behavior' ? decisions : ['link', 'question'].includes(kind) ? targets : objects,
      row.object
    ) + more
  );
}
function makeGrid(row = {}) {
  const formBody =
    get().use === 'rubric'
      ? rubricFields()
      : common() +
        select('testKind', '检查内容', Object.entries(kinds), row.kind || 'object') +
        `<div id="capability">${probeFields(row.kind || 'object', row)}</div>`;
  $('#rule-editor').innerHTML = form(
    'rule',
    formBody +
      `<div id="rule-options"><div class="field-row">${input('weight', '分值权重', row.weight || 1, '', 'required type="number" min="0.01" step="any"') + flag('critical', '关键项，失败时阻止发布', row.critical !== false)}</div>` +
      area('hint', '复核提示', '', '扣分时说明核对方向，不向开发人透露答案。', 2, 'maxlength="240"') + '</div>',
    '加入清单'
  );
}
async function edit(use) {
  const data = await fetchData('criteria', { use });
  B.criteria = { ...data, use };
  modal(
    '编制' + titles[use],
    notice('逐条给出独立预期，保存后生成新的验收清单。旧版结果需重新验收。', 'blue', 'lock') +
      `<h3>已登记 <span class="count" id="criteria-count"></span></h3><div id="rules-list"></div><h3>增加检查项</h3>
  <div id="rule-editor"></div><div class="actions footer">${btn('close', '取消')}<button type="button" data-act="save-rules" id="save-rules" class="btn primary">保存整份清单</button></div>`,
    'wide-dialog'
  );
  refreshList();
  makeGrid();
}
/** Convert typed text into one replay case. Blank means not supplied, 空值 means known to be missing. */
export function replay(spec, fields, given, expected, outType) {
  if (spec.cycles?.length) throw Error('决策存在循环依赖，请先修订');
  const supplied = {};
  for (const [key, field] of Object.entries(fields)) {
    const raw = given(key);
    if (raw == null || raw === '') continue;
    supplied[key] =
      raw === '空值'
        ? null
        : field.type === 'boolean'
          ? raw === 'true'
          : ['integer', 'number'].includes(field.type)
            ? Number(raw)
            : raw;
    if (Number.isNaN(supplied[key])) throw Error(field.label + ' 需要数字或“空值”');
  }
  if (!Object.keys(supplied).length) throw Error('行为回放需要输入');
  const wanted =
    expected === '待核'
      ? null
      : spec.type === 'boolean'
        ? expected === 'true'
        : (spec.decision ? spec.numeric : outType === 'number')
          ? Number(expected)
          : expected;
  if (Number.isNaN(wanted)) throw Error('期望请填写数字或待核');
  return { result: spec.id, input: supplied, expected: wanted };
}
function addRow(data) {
  const s = get();
  let row = { label: data.label, weight: Number(data.weight), critical: data.critical, hint: data.hint };
  if (s.use === 'rubric') {
    Object.assign(row, {
      page: data.testPage,
      element: data.element || '',
      op: data.testOp,
      expected: data.expected || '',
      unit: data.unit || '',
      tolerance: Number(data.tolerance || 0),
    });
  } else if (data.testKind === 'business') {
    row = {kind: 'business', label: data.label, axis: data.axis, op: data.comparison, path:data.fact.startsWith('[') ? JSON.parse(data.fact) : ['facts',data.fact]};
    if (data.axis === 'consistency') row.other = data.other.startsWith('[') ? JSON.parse(data.other) : ['delivery',data.other];
    else {
      try { row[data.comparison === 'sum' ? 'terms' : 'expected'] = JSON.parse(data.reference); }
      catch { throw Error('请填写有效 JSON，文字要加英文双引号'); }
    }
  } else {
    Object.assign(row, { object: data.testObject, kind: data.testKind });
    if (row.kind === 'field') {
      row.field = data.field;
      if (data.unit) row.unit = data.unit;
    }
    if (row.kind === 'question') row.question = data.question;
    if (row.kind === 'link') {
      row.start = row.object;
      row.end = data.end;
      row.role = data.role;
    }
    if (row.kind === 'behavior') {
      if (data.expectedStatus) row.expectedStatus = data.expectedStatus;
      const spec = s.results.find((v) => v.id === data.result);
      if (!spec || (spec.decision && spec.decision !== row.object))
        throw Error('结果项与选中的决策不一致，请重新选择');
      Object.assign(row, replay(spec, s.inputs, (key) => data['given-' + key], data.expected, data.outType));
    }
  }
  if (s.rows.some((x) => x.label === row.label)) throw Error('请用不同的名称区分用例');
  s.rows.push(row);
  refreshList();
  makeGrid();
  $('#rules-list').scrollTop = $('#rules-list').scrollHeight;
  $('#modal').scrollTop = 0;
}
handlers({
  criteria: edit,
  'delete-row': (index) => {
    get().rows.splice(Number(index), 1);
    refreshList();
  },
  'copy-row': (index) => {
    makeGrid(get().rows[index]);
    $('#rule-editor input').focus();
  },
  'save-rules': async () => {
    const { rows, use } = get();
    await update('criteria', { use, rows });
    B.criteria = null;
  },
});
forms({ rule: addRow });
watch({
  testPage: (el) => {
    const p = get().pages.find((v) => v.id === el.value);
    $('#elements').innerHTML = pick('element', '页面要素', p?.items.map((r) => [r.id, r.label]) || []);
  },
  testOp: (el) => ($('#wants').innerHTML = expectation(el.value)),
  testKind: el => {
    $('#capability').innerHTML = probeFields(el.value);
    $('#rule-options').hidden = el.value === 'business';
  },
  axis: el => { $('#business-fields').innerHTML = businessFields(el.value); },
  testObject: (el) => {
    if ($('#prop-choices'))
      $('#prop-choices').innerHTML = pick('field', '属性', listOf(get().objects[el.value]?.properties || {}));
  },
  result: (el) => {
    const choice = get().results.find((v) => v.id === el.value);
    if (choice?.decision) el.form.elements.testObject.value = choice.decision;
    if ($('#scenario')) $('#scenario').innerHTML = scenario(el.value);
  },
});
