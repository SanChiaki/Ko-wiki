import { esc as e, pill, cut, btn } from './ui.js';

export function pageUse(direct = [], via = [], onPage = null) {
  const labels = (rows) => rows.map((n) => onPage?.(n) || 'P' + Number(n)).join(onPage ? ' ' : '、');
  const tail = via.length
    ? `<details><summary>沿判断依赖间接关联　${via.length} 页</summary>${labels(via)}</details>`
    : '';
  return `<p>${direct.length ? '直接引用　' + labels(direct) : '未发现直接引用'}</p>${tail}`;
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
   ${v.coverage?.directPages ? pageUse(v.coverage.directPages, v.coverage.indirectPages, options.onPage) : v.coverage ? `<p>${v.coverage.pages.length ? '关联范围（含间接引用）　' + e(v.coverage.pages.map((n) => 'P' + n).join('、')) : '未找到判断引用'}</p>` : ''}
   ${v.coverage?.toolPages?.length ? '<p>已采用成果　' + e(v.coverage.toolPages.map((n) => 'P' + n).join('、')) + '</p>' : ''}
   ${v.coverage?.stalePages?.length ? '<p class="kw-risk">原前提已变化，请复查　' + e(v.coverage.stalePages.map((n) => 'P' + n).join('、')) + '</p>' : ''}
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
    <p>${(v.examples || []).map((r) => e(r.address + '　' + cut(r.value, 58))).join('　·　')}</p></article>`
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

export function caseReview(data, attempt = '') {
  const dist = data?.distribution;
  if (!dist) return '';
  const primary = dist.columns.filter((c) => c.primary);
  const n = dist.total;
  const pct = (x) => (n ? ((x * 100) / n).toFixed(1) + '%' : '—');
  const line = (c) => `<div class="kw-rate"><b>${e(c.label)} <small>${e(c.table + '.' + c.column)}</small></b>
  <progress max="${n || 1}" value="${Number(c.present)}"></progress>
  <span title="当前输入中有可用观测的标识">${c.present} / ${n} · ${pct(c.present)}</span>
  <small>${e([c.onlyMissing ? '另有 ' + c.onlyMissing + ' 个标识只缺这一项' : '', c.otherOnly ? c.otherOnly + ' 个仅同名对照列有值' : '', c.disputed ? c.disputed + ' 个同名列读数不一致' : '', '入稿值覆盖 ' + c.picked + ' / ' + c.distinct].filter(Boolean).join('　'))}</small></div>`;
  const misc = dist.columns.filter((c) => !c.primary && (c.disputed || c.otherOnly));
  return `<div class="kw-prereq kw-selection"><h3>选例覆盖</h3>
  <div class="kw-strip"><span><b>${n}</b> 个输入标识</span><span><b>${data.pool.length}</b> 个候选</span><span><b>${data.picked}</b> 个入稿</span></div>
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
      (inDraft ? '，已入稿。' : '，未入稿。')
    : '本轮未记录可核实的组合代表。';
  const row = (item) => {
    const field = observations[item.field];
    const col = field.column === '#' ? field.idColumn : field.column;
    const addresses = item.locations.map((i) => col + i).join('、');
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
  const name = result.topics.length ? '已入稿' : result.candidate ? '进入候选，未入稿' : '未进入候选';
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
