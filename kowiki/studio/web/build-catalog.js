import {
  $, B, e, btn, form, check, input, line, link, modal, notice, select, forms, handlers, fetchData, send, toast
} from './build-base.js';
import { base64 } from './input-upload.js';
import { manuals, mountManuals } from './build-manual.js';

const sessions = new WeakMap();
const label = row => row.id + ' · v' + row.version;
const remember = value => sessions.set($('#modal .modal-body'), value);
const current = () => sessions.get($('#modal .modal-body'));

export function catalogChoice(release) {
  if (!release.catalogs?.length) return '';
  return select('catalogDigest', '共享实例目录 · 本次项目锁定版本',
    [['', '不使用共享目录'], ...release.catalogs.map(row => [row.digest, label(row) + ' · ' + row.size + ' 个实例'])], '', '') +
    '<small>仅查询选定版本。引用的规格、适用条件和来源位置随工作稿保存。</small>';
}

async function manage(key) {
  const [id, version] = key.split('|');
  const target = {id, version};
  const details = await fetchData('catalogs', target);
  const catalogList = details.catalogs.map(row => line('cube', label(row),
    row.size + ' 个实例 · ' + row.actor + (row.active ? ' · 已授权' : ' · 未授权'),
    link('catalogInspect', row.active ? '查看授权' : '复核并授权', row.digest))).join('');
  modal('共享实例目录', notice('为 ' + B.index.releases.find(r => r.id === id && r.version === version).name +
    ' v' + version + ' 管理可选的目录版本。新建工作稿时可以选择其中一版。') +
    manuals(details, target) + '<h3>已发布目录</h3>' +
    (catalogList || '<p>团队尚无目录。可复核已学习的 PDF 手册，或导入规格表。</p>') +
    btn('catalogImport', '导入规格表', 'add', 'primary'));
  remember({target, details, key});
}

function importForm() {
  const session = current();
  const fields = Object.values(session.details.fields);
  const sources = Object.entries(session.details.sources);
  const sourcePicker = sources.length ? select('catalogSource', '选择规格表',
    [['','上传新表'], ...sources.map(([k, d]) => [k, '已学习 · ' + d.name + ' · ' + d.edition])], '', '') : '';
  const links = fields.map((field, i) =>
    '<div class="catalog-field">' + input('column' + i, field.object + ' · ' + field.label +
      (field.unit ? '（' + field.unit + '）' : ''), '', '原表列名，留空跳过', '') +
      input('unit' + i, '来源单位', field.unit, '无单位留空', '') +
      input('basis' + i, '适用条件', '', '如单台裸机', '') +
      check('required' + i, '出稿必填', false) + '</div>').join('');
  modal('从规格表提取候选', form('catalogExtract',
    notice('使用已获准共享的 CSV 或 XLSX。第一行为表头，每个实例占一行。请核对来源单位，支持克与千克互换。') +
    sourcePicker + '<label class="field"><span>规格表 · 最大 8 MiB</span><input name="file" type="file" accept=".xlsx,.csv" required></label>' +
    '<div class="catalog-pair">' + input('catalogId', '目录标识', '', '如 radio-products') +
    input('revision', '目录版本', '', '如 1.0.0') +
    input('edition', '来源版次', '', '如 R3') + input('sheet', '工作表', '', '只有一张表时可留空', '') + '</div>' +
    input('identity', '稳定实例 ID 所在列', '', '填写原表列名') +
    input('keys', '匹配列 · 与项目清单表头一致', '', '多个列名用逗号分隔') +
    '<h3>选择同一对象的规格属性</h3>' + links +
    check('authorized', '我有权从此规格表提取并共享选定字段及其来源位置。'), '提取并预览',
    btn('catalogs', '返回', '', '', session.key)));
  const picker = $('#modal [name=catalogSource]');
  if (picker) picker.onchange = () => {
    const source = session.details.sources[picker.value];
    const {file, edition} = picker.form.elements;
    file.disabled = Boolean(source);
    file.closest('label').style.display = source ? 'none' : '';
    edition.readOnly = Boolean(source);
    edition.value = source?.edition || '';
  };
  remember({...session, fields});
}

async function preview(session, request) {
  const result = await send({...session.target, ...request, op:'catalogPreview'});
  show({...session, request, result}, 0);
}

function show(session, offset) {
  const {result, key} = session;
  const {snapshot, active, digest} = result;
  const target = B.index.releases.find(r=>r.id===session.target.id && r.version===session.target.version);
  const fields = session.report?.fields || session.details?.fields || {};
  const items = snapshot.entries.slice(offset, offset + 20).map(row =>
    '<article class="catalog-item"><b>' + row.key.map((v,i)=>e(snapshot.keys[i])+' '+e(v)).join(' · ') +
    '</b><small>' + e(row.id) + '</small>' +
    Object.entries(row.facts).map(([path, group]) => {
      const spec = snapshot.fields[path], configs = group.variants;
      const title = e(fields[path]?.label || path) + (spec.required ? ' · 必填' : '');
      const value = fact => '<strong>' + e(fact.value) + ' ' + e(spec.unit) + '</strong>' +
        (fact.when ? '<small class="catalog-when">逐行核对 ' + Object.entries(fact.when).map(([k,v])=>
          e(k) + (k === fact.versionFloor?.column ? ' ≥ ' : '=') + e(v)).join('，') + '</small>' : '') +
        (fact.versionFloor ? '<small class="catalog-mode">仅同产品、同制式、同 V 系列 · 按 R、C 比较</small>' +
          '<small>原文 ' + e(fact.versionFloor.quote) + '</small>' : '') +
        '<small>' + e(fact.basis || spec.basis) + '</small>' +
        '<small>' + e(fact.edition) + '　·　' + e(fact.location) +
        (fact.rawUnit ? '　·　原值 ' + e(fact.rawValue) + ' ' + e(fact.rawUnit) : '') + '</small>';
      return '<div><b>' + title + '</b>' + (configs ?
        '<small class="catalog-mode">按项目行自动匹配 · ' + configs.length + ' 种配置</small>' +
        '<section class="catalog-options">' + configs.map(f=>'<section>'+value(f)+'</section>').join('') + '</section>'
        : value(group)) + '<small>' + e(path) + '</small></div>';
    }).join('') + '</article>').join('');
  const count = snapshot.entries.length;
  const total = snapshot.entries.reduce((sum,r) => sum +
    Object.values(r.facts).reduce((n,f)=>n+(f.variants?.length || 1),0), 0);
  const pages = count <= 20 ? '' : '<div class="actions">' +
    (offset ? link('catalogPage', '上一页', String(offset - 20)) : '') +
    '<small>' + (offset + 1) + ' – ' + Math.min(offset + 20, count) + ' / ' + count + '</small>' +
    (offset + 20 < count ? link('catalogPage', '下一页', String(offset + 20)) : '') + '</div>';
  const action = active ? '撤销此版授权' : (session.request.table || session.request.sourceId || session.request.manualId) ? '发布并授权' : '授权给此 Agent 版本';
  modal(label(snapshot), notice('适用版本　' + target.name + ' v' + target.version + '　·　按' +
    snapshot.keys.join('、') + '精确匹配　·　' + count + ' 个实例，' + total + ' 条规格') +
    '<div class="catalog-list">' + items + '</div>' + pages +
    '<details><summary>目录摘要</summary><small class="catalog-hash">' + e(digest) + '</small></details>' +
    form('catalogConfirm', check('checked', active
      ? '确认撤销。关联的工作稿将保留，恢复授权前无法查看、下载、查询或采纳改稿。'
      : '已核对匹配键、数值、单位、条件和来源，允许此版本的项目使用这些信息。'),
      action, session.request.manualId ? btn('manualBack','返回审核') : btn('catalogs', '返回', '', '', key)),
    'catalog-review');
  remember(session);
}

export function mountCatalogs(home) {
  mountManuals(preview, current);
  handlers({
    catalogs: manage,
    catalogImport: importForm,
    catalogInspect: digest => preview(current(), {digest}),
    catalogPage: offset => show(current(), Number(offset)),
  });
  forms({
    catalogExtract: async (data, f) => {
      const session = current();
      const file = f.elements.file.files[0];
      const fields = {};
      session.fields.forEach((field, i) => {
        const column = data['column' + i].trim();
        if (column) fields[field.path] = {column, unit:data['unit' + i].trim(), basis:data['basis' + i], required:data['required' + i]};
      });
      await preview(session, {
        authorized:data.authorized,
        ...(data.catalogSource ? {sourceId:data.catalogSource} : {table:{name:file.name, data:await base64(file)}}),
        mapping:{id:data.catalogId, version:data.revision, sheet:data.sheet, edition:data.edition,
          identity:data.identity, keys:data.keys.split(/[,，]/).map(v => v.trim()), fields},
      });
    },
    catalogConfirm: async data => {
      const {target, request, result} = current();
      await send({...target, ...request, proof:result.proof, checked:data.checked,
        op:result.active ? 'catalogRevoke' : 'catalogPublish'});
      await home();
      const action = result.active ? '已撤销授权' : request.digest ? '已授权' : '已发布并授权';
      toast(label(result.snapshot) + '　' + action + ' · Agent v' + target.version);
    },
  });
}
