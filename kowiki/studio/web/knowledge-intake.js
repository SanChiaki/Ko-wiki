import { consent, visualRows, completed, submitFiles } from './study-progress.js';
// The authoring service supplies evidence, classification, suggestions and eligibility.
import { B, e, space, canEdit, modal, btn, area, form, hidden, input, check,
  select, notice, handlers, forms, progress, update, date, pill, watch, send } from './build-base.js';
import { inputData, inputName, selectedFiles } from './input-upload.js';
import { withChatWait } from './harness-review.js';
import { sourceBadge } from './ui.js';

export function addKnowledge(s, cls = 'slim soft') {
  if (s.status !== 'draft') return '';
  return btn('addKnowledge', '新增知识', 'add', cls);
}

function entry() {
  const s = space();
  if (!s.canLearnMore) return modal('新增知识', notice(s.contract?.deliver ?
    '当前团队未启用 dsh Flash。启用后可以自动学习新增资料。' : '先在工作台保存交付目标，再学习新资料。','amber'));
  modal('新增知识', form('newKnowledge',
    notice('供当前 Agent 的开发团队使用。提交后自动分类和学习，修改建议由专家确认后合入草稿。仅供本次试做使用的文件，请选“添加新输入”。') +
    `<div class="ki-switch"><label><input type="radio" name="mode" value="file" checked>上传文件</label>
      <label><input type="radio" name="mode" value="text">粘贴文字</label></div>
      <fieldset data-ki-form="file">${check('knowledgeFolder', '选择整个目录，包含子目录', false)}
        <label class="field"><span>学习资料 · 可多选</span>
        <input type="file" name="attachment" multiple required></label><small>请只选择允许学习的资料，独立测评项目请单独存放。</small>${consent(s)}</fieldset>
      <fieldset data-ki-form="text" disabled hidden>
        ${input('title','资料名称','','例如，现场反馈纪要','required maxlength="170"')}
        ${area('text','原文','','保留适用条件、例外和原始表述',5,'required maxlength="50000"')}
      </fieldset>` +
    input('edition','资料版本','1.0','','required maxlength="80"') +
    input('scope','适用范围（可选）','','例如，仅限某一系列产品','maxlength="200"') +
    check('authorized','已获团队使用授权，允许 dsh Flash 读取所选材料、交付目标和相关业务说明。'),
    '添加并自动学习'), 'ki-dialog');
}

function quotes(doc, rows) {
  return rows.map(v=>`<blockquote>${btn('readQuote',v.kind==='visual' ? '图像判读 · 待核' : v.where,'file','slim plain',JSON.stringify([doc.id,v.where,v.offset || 0]))}
    <span>${e(v.quote)}</span></blockquote>`).join('');
}

function candidate(doc, row) {
  const handled = row.status !== 'pending';
  const action = JSON.stringify([doc.id,row.id]);
  return `<article class="ki-candidate">
    <div class="ki-head"><b>${e(row.title)}</b>${row.status === 'merge' ? pill('已合入草稿','green') :
      handled ? pill('不采纳') : pill(row.target ? '建议修订' : '建议新增','amber')}</div>
    <p>${e(row.applied || row.body)}</p><details><summary>依据与复验建议 · ${row.evidence.length} 处依据</summary>
      ${row.before ? `<p>原说明　${e(row.before)}</p>` : ''}<p>${e(row.why)}</p>
      ${quotes(doc,row.evidence)}<p>复验　${e(row.test)}</p></details>
    ${handled ? `<small>${e(row.reviewedBy)} · ${date(row.reviewedAt)}</small>` :
      canEdit() ? btn('reviewKnowledge','查看并处理','edit','slim',action) : ''}
  </article>`;
}

export function studyResult(doc) {
  const batch = space().supplements?.[doc.id];
  if (!batch) return '';
  if (batch.state === 'failed') return `<div class="ki-failure">${e(batch.error)}
    ${canEdit()?btn('retryKnowledge','重试学习','refresh','slim',doc.id):''}</div>`;
  return `<details class="ki-result" ${B.learnedSource === doc.id ? 'open' : ''}>
    <summary>学习摘要与建议 · ${batch.suggestions.filter(v=>v.status==='pending').length} 条待复核</summary>
    ${batch.coverage ? `<small>已通读 ${batch.coverage.windows} 个分块 · ${batch.coverage.passages} 处文字或表格片段</small>` : ''}
    ${batch.vision ? `<details><summary>已读 ${batch.vision.read} 图 · 放大 ${batch.vision.zoomed} 处 · 存疑 ${batch.vision.uncertain} 处 · 未读 ${batch.vision.unread} 处</summary>
      ${visualRows(batch.vision.rows, ()=>doc.id)}</details>` : doc.visualCount ? `<small>${doc.visualCount} 处图像未授权，仅学习文本。</small>` : ''}
    ${batch.notes.map(n=>`<p>${e(n.reply)}</p>
      <details><summary>自动分类依据　${sourceBadge(n.tag)}</summary>
        <p>${e(n.reason)}</p>${quotes(doc,n.support)}</details>`).join('')}
    ${(batch.proposals||[]).map(key=>btn('evolutionDetail','查看本体演进提案','graph','slim',key)).join('')}
    ${batch.suggestions.map(v=>candidate(doc,v)).join('') || (batch.proposals?.length ? '' : '<p>本次未提出可复用的修改。</p>')}
  </details>`;
}

export function documentTags(doc) {
  if (doc.learned === undefined) return '';
  const failed = space().supplements?.[doc.id]?.state === 'failed';
  const state = doc.superseded ? '学习时的原版' : doc.added ? doc.added.case ? '学完后追加' : `随 K${doc.added.wiki} 换入` : doc.learned ? '已学习' : doc.unreadable ? '未读 · ' + doc.unreadable : failed ? '学习失败' : '待学习';
  const origin = doc.studyRef ? 'Harness 学习记录 · ' : '';
  return `<div class="ki-meta">${sourceBadge(doc.sourceTag)}<small>${origin}${doc.tagReview?'人工确认 · ':''}${e(state)}</small>
    ${canEdit()?btn('tagKnowledge','调整标签','edit','slim plain',doc.id):''}</div>`;
}

function review(value) {
  const [key,id] = JSON.parse(value), doc = space().docs[key];
  const row = space().supplements[key].suggestions.find(v=>v.id===id);
  const preview = `<div class="ki-candidate"><b>${e(row.title)}</b>
    <p>${sourceBadge(doc.sourceTag)}${e(doc.name)} · ${e(doc.edition)}</p>
    ${row.before?`<p>原说明　${e(row.before)}</p>`:''}<p>${e(row.why)}</p>${quotes(doc,row.evidence)}
    <p>复验　${e(row.test)}</p></div>`;
  modal('复核知识建议', preview + form('reviewKnowledge',
    hidden('key',key) + hidden('suggestion',id) +
    (row.canMerge ? area('body','合入草稿的完整业务说明',row.body,'',4,'required maxlength="5200"') :
      notice('请先建立候选定义或复核变化的目标。仍可保留这条建议或选择不采纳。','amber')) +
    check('confirmed','已核对原文和适用范围。合入仅更新草稿，需要重新试做和评测。'),
    row.canMerge?'确认合入草稿':'不采纳',
    row.canMerge?'<button class="btn" type="submit" value="dismiss">不采纳</button>':''), 'ki-dialog');
}

const library = key => { B.learnedSource = key; return B.go('knowledge'); };
handlers({
  addKnowledge: entry, reviewKnowledge: review,
  tagKnowledge: key => {
    const doc=space().docs[key];
    modal('调整来源标签', form('tagKnowledge',hidden('key',key) +
      `<p>${e(doc.name)} · ${e(doc.edition)}</p>` +
      select('tag','主要来源',[['','请选择'],...space().materialOptions.sourceTags],doc.sourceTag) +
      notice('标签用于分类和来源展示。资料用途、原件、历史评测和已发布版本保持不变。'),
      '确认标签'),'small-dialog');
  },
  retryKnowledge: key => modal('重试学习', form('retryKnowledge', hidden('key',key) +
    `<p>${e(space().docs[key].name)}</p>` + consent(space(), [space().docs[key]]) + check('authorized','允许 dsh Flash 重新读取此资料、交付目标和相关说明。'),
    '重试学习'),'small-dialog'),
});
watch({
  knowledgeFolder: el => {
    const input = el.form.elements.attachment;
    input.webkitdirectory = el.checked;
    input.value = '';
  },
  mode: input => {
    if(input.form?.dataset.form !== 'newKnowledge') return;
    for(const box of input.form.querySelectorAll('[data-ki-form]')) box.hidden = box.disabled = box.dataset.kiForm!==input.value;
  },
});
forms({
  newKnowledge: async ({mode,title,text,authorized,allowImages,edition,scope},f)=>{
    const files = mode === 'text' ? [new File([text],title.trim()+'.txt',{type:'text/plain'})] :
      selectedFiles(f.elements.attachment.files);
    if (!files.length) throw Error('请至少选择一份资料');
    const items = files.map(file=>({file,name:inputName(file)}));
    const replies = await withChatWait(submitFiles(items, async ({file,name}, revision) => send({
      op:'addKnowledge', ...revision, name, data:await inputData(file), authorized, edition, scope,
      allowImages: mode==='file' && allowImages,
    }), 'dsh Flash 正在学习并核对证据'));
    const first = replies.find(result => result.reply)?.reply;
    if (first) await library(first.document);
    completed(items, replies, '已学习', reply => space().supplements[reply.document]?.error);
  },
  tagKnowledge: data=>update('tagKnowledge',data,()=>library(data.key)),
  retryKnowledge: data=>{
    progress('正在重新学习资料并校验引用…');
    return withChatWait(update('retryKnowledge',data,()=>library(data.key)));
  },
  reviewKnowledge: (data,form,submitter)=>{
    const outcome = submitter?.value==='dismiss' || !form.elements.body ? 'dismiss' : 'merge';
    return update('reviewKnowledge',{...data,outcome},()=>library(data.key));
  },
});
