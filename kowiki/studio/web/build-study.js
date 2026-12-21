import { learned } from './build-delivery.js';
import {
  B,
  $,
  $$,
  e,
  ic,
  btn,
  ico,
  pill,
  date,
  primary,
  small,
  link,
  title,
  line,
  notice,
  empty,
  form,
  input,
  area,
  select,
  hidden,
  check,
  modal,
  toast,
  space,
  expert,
  handlers,
  forms,
  watch,
  fetchData,
  send,
  file64,
  progress,
  current,
  update,
  reason,
} from './build-base.js';

export function contract() {
  const s = space(),
    c = s.contract,
    filled = !!c.users;
  const prompts = [
    ['users', '谁来使用？', '说明使用者和使用时机'],
    ['deliver', '拿到什么输入，要交付什么？', '列出输入、必须回答的业务问题和输出形式'],
    ['boundary', '这版做到哪里？', '写明适用范围、排除项和哪些结论需要人工复核'],
    ['criteria', '什么情况算合格？', '写明关键项、异常情况和对照方式。关键项错误将阻止发布。'],
  ];
  const fields = prompts
    .map(([k, l, ph], i) =>
      area(k, l, c[k], ph, i === 0 ? 1 : 3, expert() ? 'required maxlength="800"' : 'readonly')
    )
    .join('');
  return `<article class="card pad">${title('让这版 Agent 交付一项具体成果', '使用业务语言描述。系统将按这份约定归纳知识、组织试做和检查发布条件。')}
 ${filled && expert() ? notice('改变约定后将重新学习和验收。已有内容可追溯到原来的修订。', 'amber', 'history') : ''}
 ${expert() ? form('contract', fields, filled ? '更新交付约定' : '确认范围并整理资料') : fields}</article>`;
}

const general = ['product', 'package', 'guide', 'standard'];
const history = ['pastIn', 'pastOut'];
const sealed = ['blind', 'gold', 'rubric', 'probes'];
const typeIcon = (d) => (d.ext === '.pptx' ? 'ppt' : d.ext === '.xlsx' || d.ext === '.csv' ? 'form' : 'file');
export function documentRow(d, edit) {
  return line(
    typeIcon(d),
    d.name,
    [B.index.uses[d.use], d.edition, d.scope, d.by].filter(Boolean).join(' · '),
    (!sealed.includes(d.use) ? small('source', '查阅', d.id, 'eye') : '') +
      ico('file', 'download', '下载资料', 'source|' + d.id) +
      (edit ? ico('retire', 'trash', '撤下这个版本', d.id) : ''),
    typeIcon(d) === 'form' ? 'green' : typeIcon(d) === 'ppt' ? 'amber' : 'blue'
  );
}
export const docList = (uses, edit) =>
  Object.values(space().docs)
    .filter((d) => uses.includes(d.use))
    .map((d) => documentRow(d, edit))
    .join('');
export function materials() {
  const s = space(),
    edit = expert(),
    remaining = s.groups.filter((g) => !g.study).length;
  const kinds = (key) => Object.values(s.docs).filter((d) => key.includes(d.use));
  const types = [
    ['guide', '通用知识', '产品说明、方案包、指导手册或规范。可单独学习。', 'book'],
    ['past', '历史项目', '将同一项目的输入和交付件放在一组，同时提取历史 PPT 的版式候选。', 'stack'],
  ];
  return `<section class="card pad">${title('哪些资料可以用于学习？', '只上传已获授权的学习资料。独立验收件由验收人另行保管。', edit ? btn('library', '团队资料库', 'project') : '')}
 ${edit ? `<div class="source-tiles">${types.map(([value, name, desc, icon]) => `<button class="source-tile" data-act="upload" data-arg="${value}">${ic(icon, 22)}<b>${name}</b><small>${desc}</small><span>${ic('add', 16)}添加资料</span></button>`).join('')}</div>` : ''}
 <div class="headrow divider"><b>${kinds(general).length} 份通用资料　·　${s.groups.filter((g) => g.key.startsWith('case-')).length} 个历史项目</b>
 ${pill('已学习 ' + s.gates.learned + ' / ' + s.groups.length, remaining ? 'blue' : 'green')}</div>
 ${s.conflicts
   .filter((x) => x.key)
   .map((c) =>
     line(
       'history',
       c.label,
       c.resolution ? c.resolution.by + ' · ' + c.resolution.why : c.reason,
       edit ? small('editions', c.resolution ? '更新说明' : '说明范围', c.key) : '',
       c.resolution ? 'green' : 'amber'
     )
   )
   .join('')}
 ${
   s.groups
     .map((g) => {
       const ds = g.docs.map((k) => s.docs[k]),
         first = ds[0],
         study = g.study,
         past = history.includes(first.use);
       const missing = past && !history.every((k) => ds.some((d) => d.use === k));
       return `<details class="source-group"><summary>${ic(past ? 'stack' : typeIcon(first))}<div class="grow"><b>${e(past ? first.case : first.name)}</b><small>${e(past ? ds.length + ' 份输入与交付资料' : [B.index.uses[first.use], first.edition, first.scope].join(' · '))}</small></div>${pill(study ? study.suggestions.length + ' 条候选' : missing ? '资料未配齐' : '待学习', study ? 'green' : missing ? 'amber' : 'blue')}${ic('down', 16)}</summary>
 ${ds.map((d) => documentRow(d, edit)).join('')}
 ${study ? `<div class="hint-bar">${e(study.receipt.model)} · 核对 ${study.count} 个证据位置 · ${e(study.by)} · ${date(study.time)}</div>${learned(study)}` : missing ? notice('请登记同一项目编号的输入与交付件。', 'amber') : edit ? link('learn-one', '单独学习这组', g.key, 'spark') : ''}
 </details>`;
     })
     .join('') || empty('还没有学习资料', '只有通用文档也可以起步。试做和验收时再提供相应项目。', 'book')
 }
 ${
   remaining && edit
     ? `<div class="study-footer">${select('engine', '学习方式', [['local', '本地提取 · 原文与表头'], ...(s.model ? [['model', s.model + ' · 归纳业务知识']] : [])])}
 ${primary('learn', '学习 ' + remaining + ' 组资料', '', 'spark')}</div><small>${s.model ? '选择模型时，只有本版目标和所选学习证据会发往经授权的服务。' : '本地模式保留原文和输入输出线索，需要专家提炼。模型学习需由宿主对团队启用。'}</small>`
     : ''
 }
 </section>`;
}

function fileControl(accept, multiple = true) {
  return `<label class="drop"><span>${ic('upload', 21)}选择本机文件</span>
 <input name="files" type="file" required ${multiple ? 'multiple' : ''} accept="${e(accept)}">
 <small>${e(accept.replaceAll('.', '').replaceAll(',', ' · '))}　每份最多 24 MB</small></label><div id="picked"></div>`;
}
function upload(arg) {
  const [use, preset] = arg.split('|');
  const past = use === 'past',
    gen = general.includes(use),
    secret = sealed.includes(use);
  const accept =
    {
      trial: '.xlsx,.csv',
      blind: '.xlsx,.csv',
      probes: '.xlsx,.json',
      gold: '.pptx',
      rubric: '.xlsx,.csv',
    }[use] || '.xlsx,.csv,.docx,.pptx,.pdf,.txt,.md';
  const t = gen ? '通用知识' : past ? '历史项目' : B.index.uses[use];
  modal(
    '登记' + t,
    form(
      'upload',
      hidden('use', use) +
        (gen
          ? select(
              'category',
              '资料类型',
              general.map((k) => [k, B.index.uses[k]]),
              use
            ) + input('scope', '适用范围', '', '适用的产品、区域或方案版本', 'required maxlength="200"')
          : '') +
        (gen || past
          ? input('edition', '资料版本或生效日期', '', '如 V2.1 或 2026-07', 'required maxlength="80"')
          : '') +
        (past
          ? notice('可以一次选择同一项目下的多份资料，也可读取包含多个项目子文件夹的目录。请逐项确认用途。') +
            input(
              'case',
              '历史项目编号',
              '',
              '同一批文件共用的编号，目录导入会按文件夹分组',
              'maxlength="90"'
            ) +
            check('directory', '按项目子目录批量导入', false)
          : '') +
        (secret
          ? notice('只有独立验收人能访问原件和逐条答案。系统先生成稿件，再挂接对照。', 'blue', 'lock')
          : '') +
        (use === 'blind' ? input('case', '独立项目编号', preset || '', '与稍后验收时填写的范围一致') : '') +
        fileControl(accept, !secret || use === 'blind') +
        (gen ? check('shared', '允许同一团队的其他 Agent 引用这一版通用资料', false) : '') +
        (gen || past
          ? check('authorized', '我已确认来源、有效版本与使用授权，资料中没有独立验收答案。')
          : ''),
      '登记资料',
      btn('close', '取消')
    ),
    'upload-dialog'
  );
}
function picked(el) {
  const f = el.form,
    past = f.elements.namedItem('use')?.value === 'past';
  const value = f.elements.namedItem('case')?.value || '';
  const list = Array.from(el.files).filter((x) => !x.name.startsWith('.'));
  if (!$('#picked')) return;
  $('#picked').innerHTML = list
    .map((file, i) => {
      const path = file.webkitRelativePath?.split('/') || [];
      const name = path.length > 2 ? path[1] : value;
      return `<div class="pick">${ic('file', 16)}<span>${e(file.name)}</span>${
        past
          ? input('case' + i, '项目', name, '跟随上方编号', 'maxlength="90"') +
            select(
              'purpose' + i,
              '用途',
              [
                ['pastIn', '历史输入'],
                ['pastOut', '历史交付件'],
              ],
              /\.pptx$/i.test(file.name) ? 'pastOut' : 'pastIn'
            )
          : ''
      }${ico('omit', 'close', '跳过这份文件', i)}</div>`;
    })
    .join('');
}
async function uploadFiles(data, f) {
  const files = Array.from(f.elements.files.files).filter((x) => !x.name.startsWith('.'));
  const selected = files.map((file, i) => ({ file, i })).filter(({ i }) => !$$('.pick', f)[i]?.hidden);
  if (!selected.length) throw Error('请选择至少一份资料');
  const rows = selected.map(({ file, i }) => ({
    file,
    i,
    name: file.name,
    use: data['purpose' + i] || data.category || data.use,
    case: data['case' + i] || data.case || '',
    scope: data.scope || '',
    edition: data.edition || '',
    authorized: data.authorized,
    shared: data.shared,
  }));
  if (rows.some((r) => history.includes(r.use) && !r.case.trim())) throw Error('每份历史资料都要有项目编号');
  let saved = 0;
  const rev = B.s.rev;
  try {
    for (const row of rows) {
      progress(`正在核对 ${saved + 1} / ${rows.length}　${row.name}`);
      const { file, i, ...fields } = row;
      const r = await send({ op: 'upload', id: B.s.id, rev: B.s.rev, ...fields, data: await file64(file) });
      B.s.rev = r.rev;
      saved++;
      $$('.pick', f)[i].hidden = true;
    }
  } catch (err) {
    if (B.s.rev !== rev) await current();
    err.message = `已登记 ${saved} 份。${rows[saved]?.name || ''} · ${err.message}`;
    throw err;
  }
  await current();
  await B.go(B.step, true);
  toast(`已登记 ${saved} 份资料`);
}
async function learn(key) {
  const mode = $('[name=engine]')?.value || 'local';
  const groups = space().groups.filter((g) => !g.study && (!key || g.key === key));
  let count = 0;
  try {
    for (const group of groups) {
      progress(
        `正在学习第 ${++count} / ${groups.length} 组。${mode === 'model' ? '等待模型归纳并核对证据…' : '正在提取原文位置…'}`
      );
      const r = await send({ op: 'learn', id: B.s.id, rev: B.s.rev, key: group.key, mode });
      B.s.rev = r.rev;
    }
  } finally {
    await current();
    await B.go(1, true);
  }
  toast('学习记录已保存，请核对候选和原文。');
}
export async function source(key, start = 0, query = '') {
  const doc = space().docs[key],
    r = await fetchData('source', { key, start, query });
  modal(
    doc.name,
    form(
      'search-doc',
      hidden('key', key) + input('query', '查找原文', query, '按内容、页码或单元格筛选', 'type="search"'),
      '查找'
    ) +
      `<div class="doc-body">${r.rows.map((x) => `<div class="quote"><small>${e([x.where, x.label].filter(Boolean).join(' · '))}</small><p>${e(x.value)}</p></div>`).join('') || '<p>没有找到对应文本。</p>'}</div>${r.more ? btn('doc-next', '下一批', 'arrow', '', key + '|' + r.more) : ''}`
  );
}
handlers({
  editions: (key) => {
    const c = space().conflicts.find((x) => x.key === key);
    reason(
      'editions',
      '确认同名资料的适用范围',
      '保存判断',
      { key },
      notice(c.reason, 'amber') +
        c.ids
          .map((id) => {
            const d = space().docs[id];
            return line('file', d.name + ' · ' + d.edition, d.scope);
          })
          .join(''),
      '不同产品或时间段分别适用哪一版？资料不再有效时请直接撤下。',
      c.resolution?.why
    );
  },
  upload,
  omit: (_, el) => {
    el.closest('.pick').hidden = true;
  },
  retire: (key) => {
    const d = space().docs[key];
    reasonRetire(key, d);
  },
  library: async () => {
    const list = await fetchData('library');
    modal(
      '团队资料库',
      notice('这里只列出同一团队授权复用的通用文档。引用会固定当前资料版本。') +
        (list
          .map((d) =>
            line(
              typeIcon(d),
              d.name,
              [d.from, d.edition, d.scope].join(' · '),
              small('reuse', '引用这一版', d.agent + '|' + d.id, 'add')
            )
          )
          .join('') || empty('没有可引用的通用资料', '登记资料时可选择授权给团队复用。', 'book'))
    );
  },
  reuse: (arg) => {
    const [agent, key] = arg.split('|');
    return update('reuse', { agent, key });
  },
  learn: () => learn(),
  'learn-one': (key) => learn(key),
  source: (key) => source(key),
  'doc-next': (arg) => {
    const [key, row] = arg.split('|');
    return source(key, row, $('input[name=query]').value);
  },
});
function reasonRetire(key, d) {
  modal(
    '撤下当前资料',
    form(
      'intention',
      hidden('op', 'retire') +
        hidden('key', key) +
        notice(d.name + ' 的原始快照仍会保留。变更关联证据后，请重新核对受影响的定义和验收结果。', 'amber') +
        area('why', '撤下原因', '', '说明版本变更或用途有误的原因'),
      '确认撤下',
      btn('close', '取消')
    ),
    'small-dialog'
  );
}
forms({
  contract: (v) => update('contract', v, () => B.go(1)),
  upload: uploadFiles,
  'search-doc': ({ key, query }) => source(key, 0, query),
});
watch({
  files: (el) => {
    if (el.form.dataset.form === 'upload') picked(el);
  },
  directory: (el) => {
    const input = el.form.elements.files;
    input.webkitdirectory = el.checked;
    input.value = '';
    $('#picked').innerHTML = '';
  },
});
