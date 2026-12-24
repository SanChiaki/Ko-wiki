import { esc as e, pill, cut, btn } from './ui.js';

export function pageUse(direct = [], via = [], onPage = null, context = []) {
  const labels = (rows) => rows.map((n) => onPage?.(n) || 'P' + Number(n)).join(onPage ? ' ' : '、');
  const tail = via.length
    ? `<details><summary>沿判断依赖间接关联　${via.length} 页</summary>${labels(via)}</details>`
    : '';
  const shared = context.length
    ? `<details><summary>仅关联共用说明　${context.length} 页</summary>${labels(context)}</details>`
    : '';
  return `<p>${direct.length ? '直接引用　' + labels(direct) : '未发现直接引用'}</p>${tail}${shared}`;
}

function exampleUse(rows, name) {
  if (!rows) return '';
  if (!rows.length) return '<p class="kw-risk">没有关联到具体个案。请检查输入资料与选例。</p>';
  const gaps = rows.filter((r) => r.missingDecisions.length);
  return `<details><summary>逐例核对判断引用 · ${rows.length} 例${gaps.length ? '，' + gaps.length + ' 例有缺口' : ''}</summary>
    ${rows
      .map((row) => {
        const missing = row.missingDecisions.map((id) => name?.(id) || id).join('、');
        return `<p${missing ? ' class="kw-risk"' : ''}>${e(row.entity)}　${e(row.pages.map((n) => 'P' + n).join('、'))}　${missing ? '未引用 ' + e(missing) : '未发现缺少的判断引用'}</p>`;
      })
      .join('')}
    <p>只核对相同个案的直接和间接引用。引用齐全仍需核对具体结论。</p>
  </details>`;
}

export function sourceReview(m, options = {}) {
  if (!m) return '';
  const fields = m.fields || [],
    reqs = Object.entries(m.needs || {});
  const profile = (v) => [v.sheet, v.column, v.header].filter(Boolean).join(' · ');
  const flag = (v) => (v.status === 'empty' ? '样本空白' : v.status === 'unit_review' ? '核对单位' : '候选');
  return `<div class="kw-prereq">
  <div class="kw-strip"><span><b>${reqs.length}</b> 项交付要求</span><span><b>${fields.length}</b> 个候选字段</span><span><b>${fields.filter((v) => v.maxRows > 1).length}</b> 项涉及一对多</span></div>
  ${reqs
    .map(
      ([
        k,
        v,
      ]) => `<details><summary>${e(v.question || v.result)} ${v.cycles?.length ? pill('循环依赖', 'red') : ''}</summary>
   <b>${e(v.result)}</b> · ${e(v.form)}
   ${v.acceptance ? `<p>验收时检查　${e(v.acceptance)}</p>` : ''}
   <p>${v.order?.length ? '按依赖顺序核对　' + e(v.order.map((x) => options.name?.(x) || x).join(' → ')) : '直接查证，无前置判断'}</p>
   ${v.coverage?.plannedPages?.length ? '<p>编排位置　' + e(v.coverage.plannedPages.map((n) => 'P' + n).join('、')) + ' · 仍需核对实际内容</p>' : ''}
   ${v.coverage?.directPages ? pageUse(v.coverage.directPages, v.coverage.indirectPages, options.onPage) : v.coverage ? `<p>${v.coverage.pages.length ? '关联范围（含间接引用）　' + e(v.coverage.pages.map((n) => 'P' + n).join('、')) : '未找到判断引用'}</p>` : ''}
   ${v.coverage?.toolPages?.length ? '<p>已采用成果　' + e(v.coverage.toolPages.map((n) => 'P' + n).join('、')) + '</p>' : ''}
   ${v.coverage?.stalePages?.length ? '<p class="kw-risk">原前提已变化，请复查　' + e(v.coverage.stalePages.map((n) => 'P' + n).join('、')) + '</p>' : ''}
   ${exampleUse(v.coverage?.examples, options.name)}
   ${v.coverage?.missingDecisions?.length ? '<p class="kw-risk">缺少判断引用　' + e(v.coverage.missingDecisions.map((k) => options.name?.(k) || k).join('、')) + '</p>' : ''}
   ${
     v.coverage?.counts
       ? '<p>' +
         e(
           Object.entries(v.coverage.counts)
             .map(
               ([k, n]) =>
                 (({ unknown: '待补证', conditional: '有条件', outside: '不适用', fact: '有数据' })[k] || k) +
                 ' ' +
                 n
             )
             .join('　')
         ) +
         '</p>'
       : ''
   }
   ${(v.missing || []).map((t) => `<p class="kw-risk">${e(t)}</p>`).join('')}
   ${options.canRequest?.(k) ? btn('work-goal', '补充这项成果', 'play', 'slim', k) : ''}
  </details>`
    )
    .join('')}
  ${
    fields.length
      ? `<details class="kw-source"><summary>核对来源、粒度与单位</summary>
   <p>映射由模型提出。样本与同一标识的行数来自实际输入，仍需核对字段口径。</p>
   ${fields
     .map(
       (
         v
       ) => `<article><strong>${e(v.label || v.property)}</strong> ${pill(flag(v), v.status === 'candidate' ? 'blue' : 'amber')}
    <p>${e(profile(v))}　${e(v.grain)}　${e(v.unit || '未注明单位')}${v.expectedUnit ? ' / 期望 ' + e(v.expectedUnit) : ''}</p>
    <small>${v.key ? '关联列 ' + e(v.key) + '　' + Number(v.identities) + ' 个标识　每个最多 ' + Number(v.maxRows) + ' 行' : '未建立关联键'}</small>
    <p>${(v.examples || []).map((r) => e((r.location || r.address) + '　' + cut(r.value, 58))).join('　·　')}</p></article>`
     )
     .join('')}</details>`
      : ''
  }
  </div>`;
}
export function capabilityInfo(c) {
  const src = c.source;
  return `<div class="kw-prereq"><p>${e(c.purpose)}</p>
  <p>从 ${e(src.sheet)} 读取　${e(Object.values(src.identity).join(' + '))}　${src.many ? '同组多行' : '一组一行'}</p>
  <p>输入　${e(Object.values(src.columns).join('、'))}</p><p>关系　${e(c.relations.join('、') || '直接取值')}</p>
  <p>适用　${e(c.when)}　·　${e(c.limits)}</p>
  <p>校验　${e(c.check)}</p>
  <small>${e(c.capability)}　→　${e(c.returns)}　${e(c.unit)}</small></div>`;
}

function fieldReview(review) {
  if (!review?.observed?.length) return '';
  const where = (v) =>
    v.role === 'missing'
      ? '依据不足'
      : v.table + '.' + v.column + ' · ' + (v.role === 'primary' ? '主分组' : '辅助条件');
  const changes = review.changes.map(
    (v) => `<p><b>${e(v.label)}</b>　${e(where(v.before))} → ${e(where(v.after))}</p>
      <p>${e(v.after.reason)}</p><small>最初依据　${e(v.before.reason)}</small>`
  );
  const observations = review.observed.map(
    (probe) =>
      `<p><b>${e(probe.detail)} 同一标识下的明细行数</b></p>` +
      probe.columns
        .map(
          (c) =>
            `<p>${e(c.table + '.' + c.column)}　${e(c.label)}　<b>${Number(c.equal)} / ${Number(c.numeric)}</b> 个标识的数值与行数相同</p>`
        )
        .join('')
  );
  return `<details class="kw-binding-review"><summary>字段复核 · ${changes.length} 处调整 · ${review.warnings.length} 项待核</summary>
   <p>选例前，Agent 结合原始表头和跨表记录复核了分组条件。调整仅用于本次选例，未改动原始资料或发布版本。</p>
   ${changes.join('') || '<p>保留原有分组。</p>'}
   ${review.warnings.map((w) => `<p>${pill('待核', 'amber')}　${e(w)}</p>`).join('')}
   <details><summary>查看对照记录</summary><small>每对表按标识排序，最多对照 ${Number(review.sampleLimit)} 个共同标识。分母为可比的整数记录数。数值相同仍需确认字段含义与适用范围。</small>
   ${observations.join('')}</details></details>`;
}

export function exampleUsage(rows, onPage) {
  if (!rows?.length) return '';
  const labels = { direct: '直接引用', via: '仅作依赖', context: '仅关联说明', unused: '本例未引用', withdrawn: '前提已变或已替换' };
  const statuses = { unknown: '待补证', conditional: '有条件', outside: '不适用', fact: '有数据' };
  const links = (pages) => pages.map((n) => onPage(n)).join(' ');
  const actual = rows.filter((r) => r.pages.length).length;
  const entry = ({ entity, pages, judgments }) => {
    const group = (use) => judgments.filter((v) => v.usage === use);
    const categories = Object.keys(labels).filter((key) => group(key).length);
    const caption = categories.map((key) => labels[key] + ' ' + group(key).length).join(' · ');
    const details = categories
      .map((key) => {
        const values = group(key)
          .map((v) => `<p><span>${e(v.label)}　<small>${e(statuses[v.status] || '待核')}</small></span>
          <span>${links(v.direct)}${v.via.length ? ' 依赖 ' + links(v.via) : ''}${v.usage === 'context' ? links(v.context) : ''}</span></p>`)
          .join('');
        return `<h4>${labels[key]} · ${group(key).length}</h4>${values}`;
      })
      .join('');
    return `<article><div><b>${e(entity)}</b><span>${pages.length ? links(pages) : pill('未找到专题页', 'amber')}</span></div>
      ${judgments.length ? `<details><summary>${caption}</summary>${details}</details>` : '<small>没有本例的独立判断记录</small>'}</article>`;
  };
  return `<details class="kw-case-pages"><summary>工作稿中的专题页 · ${actual} / ${rows.length} 个案例</summary>
    <small>按大纲选中的标识核对当前工作稿。编号只在查询样本中出现不算专题页。直接引用看正文和图表，仅作依赖表示支撑其他判断。标题、概要和共用条件单独核对。</small>
    ${rows.map(entry).join('')}</details>`;
}

export function caseReview(data, attempt = '', index = '') {
  const dist = data?.distribution;
  if (!dist) return '';
  const primary = dist.columns.filter((c) => c.primary);
  const n = dist.total;
  const pct = (x) => (n ? ((x * 100) / n).toFixed(1) + '%' : '—');
  const line = (c) => `<div class="kw-rate"><b>${e(c.label)} <small>${e(c.table + '.' + c.column)}</small></b>
  <progress max="${n || 1}" value="${Number(c.present)}"></progress>
  <span title="当前输入中有可用观测的标识">${c.present} / ${n} · ${pct(c.present)}</span>
  <small>${e([c.onlyMissing ? '另有 ' + c.onlyMissing + ' 个标识只缺这一项' : '', c.otherOnly ? c.otherOnly + ' 个仅同名对照列有值' : '', c.disputed ? c.disputed + ' 个同名列读数不一致' : '', '大纲覆盖 ' + c.picked + ' / ' + c.distinct].filter(Boolean).join('　'))}</small></div>`;
  const misc = dist.columns.filter((c) => !c.primary && (c.disputed || c.otherOnly));
  return `<div class="kw-prereq kw-selection"><h3>选例覆盖</h3>
  <div class="kw-strip"><span><b>${n}</b> 个输入标识</span><span><b>${data.pool.length}</b> 个候选</span><span>大纲已选 <b>${data.picked}</b> 个</span></div>
  <div class="kw-case-index">${index}</div>
  ${fieldReview(data.fieldReview)}
  ${
    primary.length
      ? `<p>按 ${primary.length} 个主条件的原始列复核，${dist.ready} 个标识有完整读数，覆盖 ${dist.pickedGroups} / ${dist.groups} 个可观察的组合。${dist.missing} 个标识缺值，${dist.conflicting} 个与同名列读数不一致，两项可能重叠。</p>
  <details><summary>查看各条件的完整性和未覆盖原因</summary>${[...primary, ...misc].map(line).join('')}
  ${dist.gaps.map((v) => '<p>同时缺少 ' + e(v.fields.join('、')) + '　' + v.count + ' 个标识</p>').join('')}
  <small>以输入标识为单位，按原始值和次数核对组合。同名列仅供对照，可能来自不同对象，不替代原值，也不据此判定冲突。</small></details>`
      : '<p>没有明确的主分组条件，可按标识核对。</p>'
  }
  <form data-form="case-evidence" class="kw-lookup">
   <input type="hidden" name="key" value="${e(attempt)}">
   <input name="entity" required maxlength="220" aria-label="查找输入标识" placeholder="输入原始标识，未入选也能查">
   <button type="submit" class="btn">查选例依据</button>
  </form><div role="status" class="kw-case-detail" aria-live="polite"></div></div>`;
}

function caseGroup({ selection, entity, observations }) {
  if (!selection) return '';
  const { group, position, poolSize, primary } = selection;
  const status = position
    ? '在 ' + poolSize + ' 个候选中排第 ' + position + '，序号只表示提供给模型的顺序。'
    : '当次给模型的 ' + poolSize + ' 个大纲候选中没有该标识。';
  const caption = primary
    ? '主要条件不全，未计入完整组合。其他选例依据仍可让它进入候选。'
    : '本轮没有主要分组条件。';
  if (!group) return `<div class="kw-peer"><p>${e(status)}</p><small>${e(caption)}</small></div>`;
  const { size, candidates, picked, representative, inDraft, splits } = group;
  const compare = representative && representative !== entity;
  const role = representative
    ? (compare ? '当时的组合代表是 ' + representative : '该标识是当时的组合代表') +
      (inDraft ? '，已选入大纲。' : '，未选入大纲。')
    : '本轮未记录可核实的组合代表。';
  const row = (item) => {
    const field = observations[item.field];
    const col = field.column === '#' ? field.idColumn : field.column;
    const addresses = item.addresses?.join('、') || item.locations.map((i) => col + i).join('、');
    return `<div class="kw-peer-row">
      <div><b>${e(field.label)}</b><small>${e(item.table + '.' + field.column + ' · ' + field.sheet)}</small></div>
      <div>${e(field.value)}<small>${e(field.addresses.join('、'))}</small></div>
      ${compare ? `<div>${e(item.other ?? '无观测')}${item.different && item.other === field.value ? pill('完整值不同', 'amber') : ''}<small>${e(addresses)}</small></div>` : ''}
      <div><b>${item.remain} / ${size}</b><small>${item.missing ? '缺值 ' + item.missing + ' 项' : '均有值'}</small></div>
    </div>`;
  };
  const contrast = splits.length
    ? `<details><summary>加一个主条件，仍有多少标识与它同组？　${splits.length} 项可区分</summary>
       <small>每次只增加一项，统计仍和当前标识同组的数量，包含它自己。缺值单列。相同的预览文字可能有不同的原始类型、明细或次数。</small>
       <div class="kw-peer-table${compare ? ' with-peer' : ''}">
       <div class="kw-peer-row"><b>备选条件</b><b>${e(entity)}</b>${compare ? '<b>' + e(representative) + '</b>' : ''}<b>仍同组</b></div>
       ${splits.map(row).join('')}</div>
       <small>仅比较当前组合，不修改选例条件，也不预测模型是否会选用。</small></details>`
    : '';
  return `<div class="kw-peer"><b>按 ${primary} 项主条件归在同一组</b>
  <div class="kw-strip"><span>同组 <b>${size}</b></span><span>成为候选 <b>${candidates}</b></span><span>入稿 <b>${picked}</b></span></div>
  <p>${e(role)}</p><small>${e(status)}</small>${contrast}</div>`;
}

export function caseResult(result, form) {
  const el = form.nextElementSibling;
  if (!result.entity) {
    el.innerHTML = result.count
      ? `<p>匹配 ${result.count} 个标识，请输入完整写法</p><small>${e(result.matches.join('　'))}</small>`
      : '<p>未在本次关联的表格中找到该标识。</p>';
    return;
  }
  const items = result.observations;
  const location = (o) =>
    [o.ref, o.sheet, o.addresses.join('、') || o.column, '共 ' + o.count + ' 行'].join(' · ');
  const compare = (o) => {
    if (o.other == null || (!o.conflict && o.value != null)) return '';
    const source = items[o.otherIndex];
    return `<p>${pill('同名列另有记录', 'blue')}　${e(o.other)}</p>${source ? `<small>${e(location(source))}</small>` : ''}`;
  };
  const name = result.topics.length ? '大纲已选' : result.candidate ? '进入候选，未选入大纲' : '未进入候选';
  const missing = items.filter((c) => c.missing);
  el.innerHTML = `<h4>${e(result.entity)}　${pill(name, result.topics.length ? 'green' : 'amber')}</h4>
 <p>${e(result.topics.join(' · '))}</p>
 ${caseGroup(result)}
 <p>${missing.length ? '缺少主条件　' + e(missing.map((c) => c.label).join('、')) : '以下是当时的输入观测。'}</p>
 <small>同名列的对象和粒度可能不同，仅供查证，不自动补值或认定冲突。</small>
 <div class="kw-evidence-grid">${items
   .map(
     (o) => `<article>
 <b>${e(o.label)}</b> ${o.primary ? pill('主条件', 'blue') : ''}
 <p>${e(o.value ?? '缺失')}</p>
 <small>${e(location(o))}</small>${compare(o)}
 </article>`
   )
   .join('')}</div>
 <small>每个来源最多列 3 个样本位置、4 个常见值。统计组合使用完整原值。缺失可能是表中无对应行、空值或错误值。</small>`;
}
