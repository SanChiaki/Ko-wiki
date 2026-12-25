import { $, $$, ic, esc, date, cut, btn, ico, pill, opts, modal, close, toast } from './ui.js';
import { request as studioRequest } from './session.js';
export { $, $$, ic, esc as e, date, cut, btn, ico, pill, opts, modal, close, toast };

export const B = {
  index: null,
  s: null,
  step: 0,
  tab: 'hints',
  focus: '',
  selected: '',
  trialEdition: '',
  trial: null,
  page: 0,
  token: '',
  busy: false,
  listFilter: 'all',
  query: '',
  drafts: {},
  pageSteps: [],
  handlers: {},
  edits: {},
  viewers: {},
  presence: [],
  change: null,
};
export const space = () => B.s;
export const mine = () => B.index.actor;
export const role = () => B.index.role;
export const draft = () => space()?.status === 'draft';
export const canEdit = () => role() === 'developer' && draft();
export const finder = (id) => Object.values(space().items).find((x) => x.key === id);
export const hints = () => space().groups.flatMap((g) => g.study?.suggestions || []);
export const hintBy = (id) => hints().find((h) => h.id === id);
export const latest = () => space().attempts.at(-1);
export const tags = (v) => (v && typeof v === 'object' ? JSON.stringify(v) : String(v ?? '待核'));
export const color = (v) => (v ? 'green' : 'amber');
export const primary = (action, name, arg = '', icon = 'arrow', extra = '') =>
  btn(action, name, icon, 'primary', arg, extra);
export const small = (action, name, arg = '', icon = '') => btn(action, name, icon, 'small', arg);
export const link = (action, name, arg = '', icon = 'next') => btn(action, name, icon, 'link', arg);
export const title = (name, detail = '', actions = '') =>
  `<div class="section-title"><div><h2>${esc(name)}</h2>${detail ? `<p>${esc(detail)}</p>` : ''}</div><div class="actions">${actions}</div></div>`;
export const notice = (text, c = 'blue', icon = 'info') =>
  `<div class="callout ${c}">${ic(icon, 18)}<span>${esc(text)}</span></div>`;
export const empty = (word, desc = '', icon = 'project', button = '') =>
  `<div class="empty"><i>${ic(icon, 24)}</i><h3>${esc(word)}</h3><p>${esc(desc)}</p>${button}</div>`;
export const iconTile = (i, c = 'blue') => `<span class="tile ${c}">${ic(i, 20)}</span>`;
export const line = (i, name, sub, actions = '', c = 'blue', attr = '') =>
  `<div class="line" ${attr}>${iconTile(i, c)}<div class="grow"><b>${esc(name)}</b>${sub ? `<small>${esc(sub)}</small>` : ''}</div><div class="actions">${actions}</div></div>`;
export const input = (name, label, value = '', placeholder = '', extra = 'required') =>
  `<label class="field"><span>${esc(label)}</span><input name="${esc(name)}" value="${esc(value)}" placeholder="${esc(placeholder)}" ${extra}></label>`;
export const area = (name, label, value = '', placeholder = '', rows = 3, extra = 'required') =>
  `<label class="field"><span>${esc(label)}</span><textarea name="${esc(name)}" placeholder="${esc(placeholder)}" rows="${rows}" ${extra}>${esc(value)}</textarea></label>`;
export const select = (name, label, options, value = '', extra = 'required') =>
  `<label class="field"><span>${esc(label)}</span><select name="${esc(name)}" ${extra}>${opts(options, value)}</select></label>`;
export const check = (name, detail, required = true) =>
  `<label class="tick"><input name="${esc(name)}" type="checkbox" ${required ? 'required' : ''}><span>${esc(detail)}</span></label>`;
export const hidden = (name, v) => `<input type="hidden" name="${esc(name)}" value="${esc(v)}">`;
export const form = (id, body, caption, extra = '', attr = '') =>
  `<form data-form="${id}" ${attr}>${body}<div class="actions footer">${extra}<button class="btn primary" type="submit">${esc(caption)}${ic('arrow', 16)}</button></div></form>`;
export const reason = (
  op,
  text,
  label,
  fields = {},
  extra = '',
  placeholder = '请写下判断依据或适用范围',
  note = ''
) =>
  modal(
    text,
    form(
      'intention',
      hidden('op', op) +
        Object.entries(fields)
          .map(([k, v]) => hidden(k, v))
          .join('') +
        extra +
        area('why', '说明', note, placeholder, 3, 'required maxlength="900"'),
      label,
      btn('close', '取消')
    ),
    'small-dialog'
  );

export const who = (key, noun = '分工') => {
  const task = space().tasks[key];
  if (!canEdit()) return task ? pill(task.name) : '';
  return btn('assign', task?.name || noun, 'user', task ? 'soft small' : 'small', key);
};

export function values(f) {
  const data = Object.fromEntries(new FormData(f));
  for (const t of $$('input[type=checkbox]', f)) data[t.name] = t.checked;
  return data;
}
export function file64(file) {
  return new Promise((resolve, reject) => {
    if (!file?.size || file.size > 24 * 1024 ** 2) return reject(Error('请选择 24 MB 以内的非空文件'));
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = () => reject(Error('读取文件失败'));
    reader.readAsDataURL(file);
  });
}

function request(path, params = {}, post = false, download = false) {
  if (!post) path += '?' + new URLSearchParams(params);
  return studioRequest('/api/studio/' + path, post ? params : undefined, download);
}
export const fetchData = (op, data = {}) =>
  request('builder', { op, ...(B.s ? { id: B.s.id } : {}), ...data });
export const send = (body) => request('builder', body, true);
export async function file(what, key = '', variant = '') {
  const section = B.step === 4 ? 'validation' : '';
  const params = ['agentZip', 'agentJson'].includes(what)
    ? { what, id: key, version: variant }
    : { id: B.s.id, rev: B.s.rev, what, key, variant, section };
  if (what === 'report' || what === 'checked') params.reportId = B.s.validation.id;
  const res = await request('build-file', params, false, true);
  const filename = decodeURIComponent(
    (res.headers.get('Content-Disposition') || '').split("''")[1] || '导出文件'
  );
  const a = document.createElement('a');
  a.href = URL.createObjectURL(await res.blob());
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
export function progress(text) {
  $('#progress span').textContent = text;
}
export async function current() {
  if (!B.s) return;
  const old = B.s;
  const s = await fetchData('detail', B.step === 4 ? { section: 'validation' } : {});
  if (old.id !== B.s?.id) return;
  B.s = s;
  if (old.attempts.at(-1)?.id !== latest()?.id) {
    B.trial = null;
    B.trialEdition = '';
    B.page = 0;
    B.token = '';
  }
  B.change = null;
}
// Overview and the library share the workbench's read scope, but each keeps
// its own destination when a colleague publishes a newer draft revision.
const currentView = () => B.overview ? 'overview' : B.library ? 'knowledge' : B.step;
export async function refresh(step = currentView()) {
  close();
  await current();
  await B.go(step);
}
export async function update(op, data = {}, after) {
  const reply = await send({ id: B.s.id, rev: B.s.rev, ...data, op });
  await current();
  close();
  if (after) await after(reply);
  else if (op === 'confirm' && B.s.runtime && B.step !== 5) await B.go(3);
  else await B.go(currentView(), true);
  toast(reply.message + (reply.updated ? ' · 已合并其他人的不同条目' : ''));
  return reply;
}
export const busy = () => B.busy;
export function handlers(obj) {
  Object.assign(B.handlers, obj);
}
export function forms(obj) {
  Object.assign(B.edits, obj);
}
export function watch(obj) {
  Object.assign(B.viewers, obj);
}

async function conflict(err) {
  const latest = await fetchData('detail');
  const f = $('#modal[open] form:not(.auth-form)') || $('#root form[data-form="contract"]');
  const key = f?.elements?.namedItem('key')?.value;
  const other =
    latest.changes && Object.values(latest.changes).find((c) => c.item === key && c.status === 'pending');
  const item = other?.after || latest.items[key];
  const edits = f
    ? [...f.querySelectorAll('input,textarea,select')]
        .filter((el) => !['hidden', 'file'].includes(el.type))
        .map((el) => [
          el.closest('label')?.querySelector('span')?.textContent || el.name,
          el.tagName === 'SELECT' ? el.selectedOptions[0]?.textContent : el.value,
        ])
    : [];
  let label = (other?.by || latest.history[0].actor) + ' 保存的版本';
  let comparison = item
    ? [
        item.title,
        item.options?.find((row) => row[0] === item.value)?.[1] || item.body,
        other?.why,
        ...(item.properties || []).map((p) => [p.label, p.unit, p.description].join(' ')),
      ].join('\n')
    : latest.history[0].event;
  if (f?.dataset.form === 'replyGrowth') {
    const answers = latest.growth?.answers?.filter((a) => a.decision === key) || [];
    label = answers.length ? answers[0].by + (answers[0].simulated ? ' 的模拟答复' : ' 保存的答复') : '本轮访谈';
    comparison = answers.map((a) => a.question + '  ' + a.answer).join('\n') || '问题或版本已变化，请先查看新版。';
  }
  B.change = latest;
  const target = $('#modal[open] .modal-body') || f || $('.stage');
  if (!target) return toast(err.message, true);
  $('#conflict')?.remove();
  target.insertAdjacentHTML(
    'afterbegin',
    `<div class="conflict" id="conflict" role="alert">
    <b>这项内容有新修订 · r${latest.rev}</b><p>${esc(err.message)}</p>
    <div class="compare"><div><small>${esc(label)}</small><p>${esc(comparison)}</p></div><div><small>你的填写</small><p>${esc(edits.map(([name, v]) => name + '  ' + v).join('\n'))}</p></div></div>
    <div class="actions">${btn('draft-copy', '复制我的填写', 'copy') + btn('draft-open', '保留草稿并看新版', 'refresh', 'primary')}</div></div>`
  );
  B.localDraft = {
    id: B.s.id,
    key,
    edits,
    values: f ? values(f) : {},
    form: f?.dataset.form || '',
    text: edits.map(([name, v]) => name + '  ' + v).join('\n'),
  };
  $('#conflict').scrollIntoView({ block: 'start' });
}
export async function run(fn, word = '正在处理，请稍候…') {
  if (B.busy) return;
  B.busy = true;
  document.body.setAttribute('aria-busy', 'true');
  progress(word);
  const loading = $('#progress');
  let timer = setTimeout(() => {
    if ($('#modal').open) $('#modal').append(loading);
    loading.hidden = false;
  }, 240);
  try {
    await fn();
  } catch (err) {
    if (err.expired) return;
    if (err.status === 409 && B.s) await conflict(err);
    else toast(err.message || '操作未完成', true);
  } finally {
    B.busy = false;
    clearTimeout(timer);
    loading.hidden = true;
    if (loading.parentElement !== document.body) document.body.append(loading);
    document.body.removeAttribute('aria-busy');
  }
}

handlers({
  close,
  file: (arg) => file(...arg.split('|')),
  reload: () => refresh(),
  'draft-copy': async () => {
    await navigator.clipboard.writeText(B.localDraft.text);
    toast('已复制填写内容');
  },
  'draft-open': async () => {
    close();
    B.s = B.change;
    B.change = null;
    if (B.localDraft?.form === 'edit') {
      B.tab = 'changes';
      await B.go(2);
    } else await B.go(currentView());
  },
  draft: () =>
    modal(
      '冲突时保存的草稿',
      notice('仅本次页面保留。请阅读最新定义后再提出变更。') +
        area('saved', '原始填写', B.localDraft.text, '', 10, 'readonly') +
        btn('draft-copy', '复制我的填写', 'copy')
    ),
  assign: (key) => {
    const s = space(),
      t = s.tasks[key];
    modal(
      '分配任务',
      form(
        'intention',
        hidden('op', 'assign') +
          hidden('key', key) +
          select(
            'name',
            '交给谁',
            [
              ['', '暂不分配'],
              ...s.members.map((m) => [m.name, m.name]),
            ],
            t?.name || '',
            ''
          ) +
          area('why', '工作说明', t?.why, '补充希望同事核对的内容', 3, 'maxlength="380"'),
        '保存分工'
      ),
      'small-dialog'
    );
  },
});
forms({ intention: ({ op, ...data }) => update(op, data) });
document.addEventListener('click', (ev) => {
  const target = ev.target.closest('[data-act]');
  if (!target || target.disabled) return;
  ev.preventDefault();
  const action = B.handlers[target.dataset.act];
  if (action) run(() => action(target.dataset.arg || '', target));
});
document.addEventListener('submit', (ev) => {
  ev.preventDefault();
  const f = ev.target;
  const fn = B.edits[f.dataset.form];
  if (fn) run(() => fn(values(f), f, ev.submitter));
});
document.addEventListener('change', (ev) => {
  const fn = B.viewers[ev.target.name];
  if (fn) fn(ev.target);
});
