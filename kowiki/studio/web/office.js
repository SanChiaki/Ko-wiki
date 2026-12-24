// Project-only binding. A raw form lives in the open dialog, never in model context.
import {
  U,
  $,
  act,
  form,
  call,
  btn,
  label,
  modal,
  close,
  submit,
  tip,
  esc,
  cut,
  run,
  saveResponse,
} from './ui.js';

const states = { pending: '待核', linked: '有依据', review: '待复核', empty: '空值' };
const caption = (r) =>
  [r.label, r.scope, states[r.status], r.value]
    .filter((v) => v !== null && v !== '' && v !== undefined)
    .join(' · ');

act({
  office: () =>
    modal(
      '套用正式模板',
      `<form data-form="office-pick" class="vform">
    ${tip('可以填充原生文本框、表格单元、段落和工作表。请使用清理过的空白模板，移除旧数据、图像、公式、批注和链接。')}
    ${label('正式模板', '<input type="file" required name="attachment" accept=".pptx,.docx,.xlsx">')}
    <label class="inline"><input type="checkbox" name="approved" required>我有权用这份模板制作当前项目文件</label>
    <small>文件仅在此次填充时使用，不交给模型。未选定的文字将清空。</small>
    <div class="actions end">${btn('close', '取消')}${submit('查看可填区域')}</div></form>`,
      'small'
    ),
});

form({
  'office-pick': async ({ attachment, approved }) => {
    if (!attachment?.size || attachment.size > 24 * 1024 ** 2) throw Error('请上传 24 MB 以内的非空模板');
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(Error('读取模板失败'));
      reader.onload = () => resolve(reader.result.split(',')[1]);
      reader.readAsDataURL(attachment);
    });
    const body = {
      rev: U.s.rev,
      format: attachment.name.split('.').at(-1).toLowerCase(),
      data,
      authorized: !!approved,
    };
    const info = await call('office', { ...body, op: 'inspect' });
    edit(info, body);
  },
});

function edit(info, body) {
  const selections = new Map();
  const choices = new Map(info.choices.map((r) => [r.key, r]));
  let selected = info.regions[0];
  const project = U.pid;
  modal(
    '将本次结果填入模板',
    `<div class="vstack office-map">
      <div class="pushrow"><b>${esc(info.format.toUpperCase())} · ${info.regions.length} 个可编辑区域</b><small id="office-count"></small></div>
      <div class="grid2">
        <div class="vstack">${label('模板区域', '<input id="office-search" type="search" placeholder="按位置或示例文字查找">')}
          <div class="office-scroll scroll" id="office-list"></div>
        </div>
        <div class="vstack"><div class="quote-source" id="office-current"></div>
          <div class="actions"><button class="btn" id="office-clear">清空此处</button><button class="btn" id="office-fix">保留原文</button></div>
          ${label('或选用当前项目的结果', '<input id="office-find" type="search" placeholder="按范围、字段或值查找">')}
          <div class="office-scroll scroll" id="office-values"></div>
        </div>
      </div>
      <small>${esc(info.warnings.join('　'))}</small>
      <label class="inline"><input type="checkbox" id="office-approve">已核对保留和填充区域，同意清空其他区域并导出本次修订</label>
      <div class="actions end">${btn('close', '取消')}<button class="btn primary" id="office-save" disabled>下载文件和区域血缘</button></div>
    </div>`,
    'wide'
  );
  const status = () => {
    const fixed = [...selections.values()].filter((key) => !key).length;
    const bound = selections.size - fixed;
    $('#office-count').textContent =
      `填充 ${bound}　保留 ${fixed}　清空 ${info.regions.length - selections.size}`;
    $('#office-save').disabled = bound < 1 || !$('#office-approve').checked;
  };
  function list(parent, rows, text, picked, choose) {
    const box = $(parent);
    const value = box.scrollTop;
    box.replaceChildren();
    for (const row of rows.slice(0, 180)) {
      const el = document.createElement('button');
      el.setAttribute('aria-pressed', String(picked(row)));
      el.type = 'button';
      const title = text(row);
      el.textContent = cut(title, 116);
      el.title = title;
      el.onclick = () => choose(row);
      box.append(el);
    }
    if (rows.length > 180) box.append('显示前 180 项，可输入更多信息缩小范围。');
    if (!rows.length) box.append('没有符合条件的内容');
    box.scrollTop = value;
  }
  const bind = (key) => {
    if (key === undefined) selections.delete(selected.id);
    else selections.set(selected.id, key);
    $('#office-approve').checked = false;
    refresh();
  };
  function refresh() {
    const key = selections.get(selected.id);
    const q = $('#office-search').value.toLowerCase();
    const find = $('#office-find').value.toLowerCase();
    const regions = info.regions.filter((r) => [r.id, r.text, r.label].join(' ').toLowerCase().includes(q));
    const results = info.choices.filter((r) => caption(r).toLowerCase().includes(find));
    list(
      '#office-list',
      regions,
      (r) =>
        [
          selections.has(r.id) ? (selections.get(r.id) ? '填充' : '保留') : '清空',
          r.label,
          r.text || '空白',
        ].join(' · '),
      (r) => r.id === selected.id,
      (r) => {
        selected = r;
        refresh();
      }
    );
    list(
      '#office-values',
      results,
      caption,
      (r) => r.key === key,
      (r) => bind(r.key)
    );
    $('#office-current').textContent =
      `${selected.label}（${selected.id}）　${cut(selected.text, 120) || '空白'}\n${key ? '将填入 ' + caption(choices.get(key)) : key === null ? '将保留原文' : '将清空此处'}`;
    status();
  }
  $('#office-clear').onclick = () => bind();
  $('#office-fix').onclick = () => bind(null);
  $('#office-search').oninput = refresh;
  $('#office-find').oninput = refresh;
  $('#office-approve').onchange = status;
  $('#office-save').onclick = () =>
    run(async () => {
      if (project !== U.pid || body.rev !== U.s.rev) throw Error('项目或版本已改变，请重新选择模板');
      const spec = { sha: info.sha, approved: $('#office-approve').checked, bindings: {}, fixed: [] };
      for (const [id, key] of selections) {
        if (key) spec.bindings[id] = key;
        else spec.fixed.push(id);
      }
      await saveResponse(await call('office', { ...body, spec, op: 'export' }, true));
      close();
    });
  refresh();
  // Destroy the attachment closure on dismissal, including browser Escape.
  $('#modal').addEventListener(
    'close',
    () => {
      body.data = '';
      $('#modal .office-map')?.remove();
    },
    { once: true }
  );
}
