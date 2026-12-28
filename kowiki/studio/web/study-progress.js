// Bounded client requests. The workspace validates and durably commits each independent revision.
import { space, e, check, notice, btn, modal, fetchData, progress, current, close, toast } from './build-base.js';
import { displayPanel } from './study-inbox.js';
import { address } from './decision-review.js';

export function consent(s, docs) {
  if (docs && !docs.some(d => d.visualCount || s.materialOptions.formats.knowledge.includes(d.ext) &&
      ['.docx','.pptx','.xlsx','.pdf','.png','.jpeg','.jpg'].includes(d.ext) && d.visualCount === undefined)) return '';
  if (!s.canStudyImages) return notice('dsh 图片附件当前不可用。纯图像资料需先恢复读图能力。', 'amber');
  const required = docs?.some(doc => doc.visualOnly) || false;
  const count = docs?.reduce((n,d) => n+(d.visualCount||0),0);
  return check('allowImages', '允许 dsh Flash 逐图读取' + (count ? `（已定位 ${count} 处）` : '') +
    '并按需放大局部。读图结果和原图位置供复核。' + (required ? '本批有纯图像资料，需勾选。' : '不勾选只读文字和表格。'), required);
}

export function visualRows(rows, keyFor) {
  if (!rows?.length) return '';
  return `<div class="study-figures">${rows.map(row => {
    const key = keyFor(row), where = row.source.split('/')[1];
    return `<section class="study-figure"><div><b>${e(row.label)}</b>
      ${row.image && key ? btn('readQuote', row.crop ? '看图与局部' : row.kind === 'layout' ? '看布局示意' : '查看图片',
      'file', 'slim soft', JSON.stringify([key,where])) : '<small>未能判读</small>'}</div>
      ${row.observation ? `<p>${e(row.observation)}</p>` : ''}
      ${row.uncertain ? `<p class="study-caution">需核实　${e(row.uncertain)}</p>` : ''}</section>`;
  }).join('')}</div>`;
}

export function coverage(s, g) {
  const info = g?.coverage;
  if (!info) return '';
  const figures = g.vision?.rows || [];
  const missing = info.files.filter(row => !row.blocks).length;
  const chars = info.files.reduce((n,row) => n+row.characters,0);
  const summary = info.mode === 'inline' ? '一次完整读取' :
    `${info.files.reduce((n,row)=>n+row.blocks,0)} 个分块 · 最多 ${info.workers} 路并发`;
  const files = info.files.map(row => {
    const key = g.references[row.ref];
    const images = figures.filter(item => item.ref === row.ref);
    const doc = s.docs[key];
    const description = [row.locations+' 处正文或单元格', row.characters.toLocaleString()+' 字符'];
    if (row.cautions) description.push(row.cautions + ' 处例外、分歧或待核线索');
    if (images.length) description.push(`判读 ${row.images} / ${images.length} 图`);
    else if (doc?.visualCount) description.push(`${doc.visualCount} 图未授权`);
    return `<div class="study-file"><div><b>${e(doc?.name || row.ref)}</b>
      <small>${e(description.join(' · '))}</small></div>
      ${row.points && key ? btn('studyFindings', '查看 '+row.points+' 条通读笔记', 'file', 'slim plain', JSON.stringify([key,0])) : ''}
      ${images.length ? `<details><summary>图像核对</summary>${visualRows(images,()=>key)}</details>` : ''}</div>`;
  });
  return `<details class="job-section study-coverage"><summary>读取范围　${info.files.length-missing} / ${info.files.length} 份
    ${g.vision ? ` · 已读 ${g.vision.read} 图 · ${g.vision.uncertain} 处存疑 · ${g.vision.unread} 处未读` : ' · 仅文字和表格'}</summary>
    <section class="card pad"><b>${e(summary)}</b><p>${e(chars.toLocaleString())} 个字符已送读。汇总保留判断依据，原始内容可回查。</p>
    ${missing ? notice('部分资料没有可读内容，请检查授权和原件。','amber') : ''}${files.join('')}</section></details>`;
}

export async function showFindings(arg) {
  const [key,start] = JSON.parse(arg);
  const data = await fetchData('studyFindings',{key,start});
  const types = {exception:'例外',conflict:'分歧',uncertain:'待核',rule:'规则',fact:'记录'};
  const more = (page,label) => page == null ? '' :
    btn('studyFindings',label,'','slim soft',JSON.stringify([key,page]));
  const rows = data.rows.map(row => {
    const where = row.source.slice(row.source.indexOf('/')+1);
    const offset = row.offset ? ' · 第 '+(row.offset+1).toLocaleString()+' 个字符' : '';
    const caption = row.visual ? '图像判读 · '+address(row.visual) : address(where)+offset;
    return `<section class="study-figure"><div><b>${e(types[row.kind])}</b>
      ${btn('readQuote',caption,'file','slim plain',JSON.stringify([key,where,row.offset || 0]))}</div>
      <p>${e(row.finding)}</p><blockquote>${e(row.quote)}</blockquote>
      ${row.visual ? '<small>图像观察需核对原图</small>' : ''}</section>`;
  });
  modal('通读笔记 · '+space().docs[key].name, `<p>共 ${data.total} 条，先列例外、分歧和待核项。以下为汇总前的模型笔记，请按引文复核。</p>
    ${rows.join('')}<div class="actions footer">${more(data.previous,'上一页')}
    <small>${start+1}–${start+data.rows.length} / ${data.total}</small>${more(data.next,'下一页')}</div>`);
}

export function monitor(id, panel, showProgress = true) {
  let stopped = false, timer;
  async function refresh() {
    try {
      const status = await fetchData('studyProgress', {id});
      if (stopped) return;
      if (panel) await displayPanel(panel, id, status.studyPanel);
      if (stopped) return;
      if (showProgress) updateProgress(status);
    } catch (err) {
      // Never show stale questions when authorisation has changed.
      if (panel && (err.expired || (err.status >= 400 && err.status < 500))) {
        panel.replaceChildren();
        panel.previous = null;
      }
    }
    if (!stopped) timer = setTimeout(refresh, 2500);
  }
  function updateProgress(status) {
    const units = {images:'处图像已检查',reading:'个分块已核对',merge:'组合并已校验',families:'组重复页已对照',decisions:'批决策已复核依据'};
    const label = units[status.phase];
    if (status.phase === 'streaming') {
      const { documents, images, inFlight, workers } = status;
      const total = images.total ?? '清点中';
      const vision = images.enabled === false ? '仅文字和表格' : `已检查 ${images.completed} / ${total} 图`;
      const gaps = documents.withGaps ? `（${documents.withGaps} 份有未读图）` : '';
      progress(`dsh Flash · 已通读 ${documents.ready} / ${documents.total} 份${gaps} · ${vision} · 当前并发 ${inFlight.total} / ${workers}`);
    } else if (label) progress(`dsh Flash · 共 ${status.files} 份资料 · ${status.completed} ${label}`);
    else if (status.phase === 'discover') progress('dsh Flash 正在汇总学习结果，识别交付要求…');
  }
  timer = setTimeout(refresh, panel ? 250 : 1800);
  return () => { stopped = true; clearTimeout(timer); };
}

export async function showImage(key, location) {
  const result = await fetchData('visualEvidence',{key, location});
  const view = result.kind === 'layout' ? '原生连线布局示意，非原页' : '本次判读的图片';
  const picture = (image, caption) => `<figure><figcaption>${e(caption)}</figcaption><img alt="${e(caption)}" src="${e(image)}"></figure>`;
  modal('图像核对 · '+result.label, `<section class="study-inspect"><small>${e(space().docs[key].name)} · ${e(result.where)}</small>
    ${picture(result.image, view)}${result.crop ? picture(result.crop, 'Agent 放大核对的局部') : ''}
    <h3>视觉判读 · 需人工复核</h3><p>${e(result.observation)}</p>
    ${result.uncertain ? notice('待核　'+result.uncertain,'amber') : ''}</section>`, 'study-image-dialog');
}

export async function submitFiles(items, work, label) {
  const draft = space(), rev = draft.rev, outcomes = new Array(items.length);
  let next = 0, done = 0;
  async function worker() {
    while (next < items.length) {
      const index = next++, item = items[index];
      progress(items.length === 1 ? `${label} · ${item.name}` : `${label} · 已处理 ${done} / ${items.length}　${item.name}`);
      try {
        outcomes[index] = {reply:await work(item, {id:draft.id, rev})};
      } catch (err) {
        outcomes[index] = {error:err.message};
      } finally {
        done++;
      }
    }
  }
  await Promise.all(Array.from({length: Math.min(draft.studyWorkers || 1, items.length)}, worker));
  await current();
  return outcomes;
}

export function completed(items, outcomes, message, failed = () => '') {
  const failures = outcomes.flatMap((result,i) => {
    const reason = result.error || failed(result.reply);
    return reason ? [`<li><b>${e(items[i].name)}</b>　${e(reason)}</li>`] : [];
  });
  if (failures.length) {
    modal(`${message} ${items.length-failures.length} / ${items.length} 份`, notice('已成功的资料会保留。请核对以下文件。','amber') +
      `<ul>${failures.join('')}</ul>`);
  } else {
    close();
    toast(`${message} ${items.length} 份资料`);
  }
}
