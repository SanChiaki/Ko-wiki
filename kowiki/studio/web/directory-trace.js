// Local selection, explicit transfer, transient read-back. The server owns all trace decisions.
import { $, $$, esc as e, ic, modal } from './ui.js';
import { file64 } from './build-base.js';
import { request } from './session.js';
import { mountTrace } from './directory-view.js';

const option = (value, name) => `<option value="${e(value)}">${e(name)}</option>`;
const choices = names => names.map(n => option(n, n)).join('');
const choose = `<input type="file" hidden multiple webkitdirectory data-job-picker>
  <button class="btn" type="button" data-pick>${ic('upload',16)}选择作业目录</button>`;

// Only build the local consent checklist. An untrusted log cannot open a path or select other file types.
async function originals(file, pptx) {
  const inputs = new Set(), records = new Map();
  if (!file) return inputs;
  if (file.size > 2 * 1024 ** 2) throw Error('观测记录请控制在 2 MiB 以内');
  const raw = await file.text();
  for (const line of raw.split(/\r?\n/)) {
    try {
      const row = JSON.parse(line);
      if (typeof row?.id === 'string') records.set(row.id, records.has(row.id) ? null : row);
    } catch { /* The trace reader reports malformed lines. */ }
  }
  const todo = [], visited = new Set();
  for (const ref of records.values()) {
    if (ref?.type === 'reference' && typeof ref.artifact === 'string' &&
        ref.artifact.normalize('NFC') === pptx && records.get(ref.decision)?.type === 'decision')
      todo.push(ref.decision);
  }
  while (todo.length) {
    const id = todo.pop(), row = records.get(id);
    if (!row || visited.has(id)) continue;
    visited.add(id);
    if (row.type === 'decision' && Array.isArray(row.inputs) && row.inputs.length <= 128) {
      todo.push(...row.inputs);
    } else if (row.type === 'fact' && typeof row.source === 'string' && row.source.includes('#')) {
      const path = row.source.slice(0, row.source.lastIndexOf('#')).normalize('NFC');
      if (/\.(csv|xlsx)$/i.test(path)) inputs.add(path);
    }
  }
  return inputs;
}

export function openDirectoryTrace() {
  modal('打开作业目录', '<div class="dt-picker"></div>', 'dt-dialog');
  const dlg = $('#modal'), box = $('.dt-picker', dlg);
  let files = new Map(), root = '', turn = 0;
  const alive = () => dlg.open && box.isConnected;
  const err = msg => { const slot = $('[data-err]', box); if (slot) slot.textContent = msg; };
  const header = () => `<div class="dt-pick-row"><strong>${e(root || '选择本次作业的根目录')}</strong>${choose}</div>
    <p>目录先在浏览器中选择。确认后，仅将列出的成品、记录和勾选的文件发送到当前 Studio 服务。不会运行脚本、调用模型或保存到项目。</p>`;
  const errorSlot = '<p class="dt-error" data-err role="alert"></p>';
  function start() {
    dlg.className = 'dt-dialog';
    $('#modal-title', dlg).textContent = '打开作业目录';
    box.className = 'dt-picker';
    box.innerHTML = header() + `<div class="dt-tip">${ic('ppt',24)}<div><b>从 PPT 中的结果追溯到原表</b>
      <p>选择包含 PPTX、观测记录和原表的上级目录。没有引用时仍可查看页面上的原生文字。</p></div></div>` + errorSlot;
  }
  function pick(list) {
    if (!list.length) return;
    turn++;
    const next = new Map();
    for (const f of list) {
      const parts = f.webkitRelativePath.split('/').slice(1);
      if (!parts.length || parts.some(v => !v || v.startsWith('.') || v.startsWith('~$'))) continue;
      const key = parts.join('/').normalize('NFC');
      if (next.has(key)) return err('文件相对路径重复，请核对目录。');
      next.set(key, f);
    }
    files = next;
    root = list[0].webkitRelativePath.split('/')[0];
    const slides = [...files.keys()].filter(v => /\.pptx$/i.test(v));
    const logs = [...files.keys()].filter(v => /\.jsonl$/i.test(v));
    const outputs = slides.filter(v => v.startsWith('out/'));
    start();
    if (!slides.length) return err('此目录中没有 PPTX，请选择包含成品的作业目录。');
    box.innerHTML = header() + `<div class="dt-fields">
      <label>交付的 PPT<select data-pptx>${slides.length > 1 ? option('', '请选择成品') : ''}${choices(slides)}</select></label>
      <label>观测记录<select data-log>${logs.length > 1 ? option('?', '多份记录，请选择一份') : ''}${choices(logs)}${option('', '不读取记录，仅看成品')}</select></label>
      </div><section data-checklist></section>${errorSlot}<div class="dt-pick-row"><small>本次文件合计上限为 24 MiB</small>
      <button type="button" class="btn primary" data-read disabled>${ic('eye',16)}只读打开</button></div>`;
    if (outputs.length === 1) $('[data-pptx]', box).value = outputs[0];
    checklist();
  }
  async function checklist() {
    const current = ++turn, log = $('[data-log]', box).value, pptx = $('[data-pptx]', box).value;
    const slot = $('[data-checklist]', box), submit = $('[data-read]', box);
    submit.disabled = true;
    err('');
    slot.replaceChildren();
    if (log === '?' || !pptx) return;
    try {
      const refs = await originals(files.get(log), pptx);
      if (!alive() || current !== turn) return;
      const items = log ? [...['agent.json', 'job.json'].filter(k => files.has(k)), ...refs] : [];
      slot.innerHTML = `<b>一同核对的文件</b>${items.length ? items.map(path =>
        `<label class="dt-opt"><input type="checkbox" value="${e(path)}" ${files.has(path) ? 'checked' : 'disabled'}>
          <span>${e(path)}</span><small>${files.has(path) ? '可取消' : '未找到'}</small></label>`
      ).join('') : '<p>未发现关联文件。</p>'}`;
      submit.disabled = false;
    } catch (error) { if (current === turn) err(error.message); }
  }
  async function read(button) {
    const current = ++turn;
    const log = $('[data-log]', box).value, pptx = $('[data-pptx]', box).value;
    const paths = [pptx, log, ...$$('input:checked', box).map(n => n.value)].filter(Boolean);
    if (paths.reduce((n, k) => n + files.get(k).size, 0) > 24 * 1024 ** 2) return err('所选文件合计超过 24 MiB。');
    err('');
    button.disabled = true;
    button.textContent = '正在回读…';
    try {
      const parts = await Promise.all(paths.map(async path => ({ path, data: await file64(files.get(path)) })));
      if (!alive() || current !== turn) return;
      const result = await request('/api/studio/directory-trace', { pptx, log, files: parts });
      if (!alive() || current !== turn) return;
      files.clear();
      dlg.className = 'dt-dialog dt-viewing';
      $('#modal-title', dlg).textContent = '作业追溯';
      box.className = 'dt-host';
      mountTrace(box, result, root, () => {
        root = '';
        start();
        $('[data-job-picker]', box).click();
      });
    } catch (error) { if (!error.expired && current === turn) err(error.message); }
    finally { button.disabled = false; button.textContent = '只读打开'; }
  }
  box.addEventListener('change', ev => {
    if (ev.target.matches('[data-job-picker]')) pick(ev.target.files);
    if (ev.target.matches('[data-pptx],[data-log]')) checklist();
  });
  box.addEventListener('click', ev => {
    const b = ev.target.closest('button');
    if (b?.matches('[data-pick]')) $('[data-job-picker]', box).click();
    if (b?.matches('[data-read]')) read(b);
  });
  dlg.addEventListener('close', () => {
    turn++;
    files.clear();
    box.remove();
  }, {once: true});
  start();
}
