// The workspace controls eligibility. This page only renders its last committed view.
import { $, B, btn, date, e, ic, notice, pill, send } from './build-base.js';

const count = (n) => Number(n || 0).toLocaleString('zh-CN');
const labels = {registered: '已登记', paused: '等待续学', needs_examples: '待补充案例', learning: '学习中'};
let active;

export function stopStudy() {
  clearTimeout(active?.timer);
  active = null;
}

function meter(title, n, total, caption) {
  return `<section class="ls-meter"><div><b>${title}</b><span><strong>${count(n)}</strong> / ${count(total)} 份</span></div>
    <progress aria-label="${title}" max="${total}" value="${n}"></progress><small>${caption}</small></section>`;
}

function candidate(row, trial) {
  const pin = 'checkpoint-' + row.rev + '-' + trial.case;
  const url = '/?agent=' + encodeURIComponent(row.id) + '#chat/' + pin;
  return `<article class="ls-candidate">
    <div><div class="actions">${pill(trial.version, 'blue')}<small>v${e(trial.edition)} · ${count(trial.materials)} 份依据</small></div>
      <h3>${e(trial.goal)}</h3><small>${e(trial.case)} · 阶段候选，尚未独立验收</small></div>
    ${row.learning.enabled ? `<a class="btn primary" data-checkpoint-trial href="${e(url)}" target="_blank" rel="noopener">${ic('play',16)}试用此版本</a>` : ''}
  </article>`;
}

export function trialHistory(id, rows) {
  if (!rows?.length) return '';
  return `<section class="ls-history"><h3>我的阶段试用</h3>${rows.map(item =>
    `<a href="/?agent=${e(id)}#chat/${e(item.version)}/${e(item.id)}" target="_blank" rel="noopener">
      ${ic('history',16)}<span>${e(item.name)}</span><small>r${item.base} · ${date(item.updated)}</small></a>`
  ).join('')}</section>`;
}

function progress(row) {
  const l = row.learning;
  const cp = l.checkpoint;
  const im = l.images;
  const caption = l.state === 'registered' ? '等待 Harness 启动学习'
    : l.state === 'needs_examples' ? '知识已整合，需要补充或核对同一项目的历史输入和交付件'
    : l.state === 'paused' ? '学习已暂停，可在 Harness 中沿用原目录继续'
    : cp.stage === 'integrated' ? '全批知识已整合，正在对照原件核验能力'
    : cp.training ? '正在根据已整合的证据核对交付能力'
    : 'Harness 正在学习，已整合的内容可在学习目录中查询';
  const imageText = im.enabled === false ? '本轮仅学习文字' : im.completed == null ? '按完整材料计数' :
    `已处理 ${count(im.completed)}${im.total == null ? ' 张图 · 清点中' : ' / ' + count(im.total) + ' 张图'}` +
    (im.remaining ? ` · ${count(im.remaining)} 张待处理` : '') +
    (im.unread ? ` · ${count(im.unread)} 张未能读出` : '');
  const hint = l.state === 'needs_examples' ? '暂时没有通过配对核验的能力。'
    : cp.conflicts ? '相关证据存在冲突，请先核实依据。'
    : cp.training ? '正在重新核对案例，候选通过对照后会在这里出现。'
    : '等待首个能力检查点。配对案例通过原件对照后即可试用。';
  return `<div class="ls-title"><h1>${e(row.name)}</h1>${pill(labels[l.state],l.state==='learning'?'blue':'amber')}</div>
    <p class="ls-caption">${caption}</p>
    <section class="card ls-progress">
      <div class="ls-heading"><h2>学习进度</h2><small>${l.workers ? `dsh Flash · 并发上限 ${count(l.workers)} · 当前调用 ${count(l.inFlight)}` : 'dsh Flash'}</small></div>
      <div class="ls-meters">
        ${meter('材料就绪', l.ready, l.total, imageText)}
        ${meter('知识整合', cp.covered, l.total, cp.id ? `${e(cp.id)} · ${count(cp.topics)} 个主题 · ${count(cp.conflicts)} 项冲突` : '等待首个知识检查点')}
      </div>
      ${cp.withGaps || cp.uncertain ? notice([
        cp.withGaps && `${count(cp.withGaps)} 份有读图缺口`,
        cp.uncertain && `${count(cp.uncertain)} 份有待核内容`,
      ].filter(Boolean).join('，') + '。', 'amber') : ''}
    </section>
    <section class="card ls-trials">
      <div class="ls-heading"><h2>能力试用</h2>${pill(l.trials.length ? l.trials.length + ' 个候选' : '尚未就绪', l.trials.length ? 'green' : 'gray')}</div>
      ${l.trials.length ? l.trials.map(t => candidate(row,t)).join('') : `<p class="ls-empty">${ic('info',18)}${hint}</p>`}
      ${!l.enabled && l.trials.length ? notice('当前团队未启用 dsh Flash，暂不能试用。','amber') : ''}
    </section>
    ${trialHistory(row.id,l.history)}
    <footer><span>${e(row.team)} · 修订 r${row.rev}</span><span>自动刷新 · 试用记录保留原版本</span></footer>`;
}

export async function followStudy(row, header, complete) {
  const state = active = {};
  const show = () => {
    if (!$('#live-study')) {
      history.replaceState(null, '', '/?agent=' + encodeURIComponent(row.id) + '#work');
      $('#root').innerHTML = header + `<main class="center ls-page">
        <div class="ls-nav">${btn('home','Agent 中心','back','link')}<span> / </span>Harness 学习</div>
        <div id="live-study" aria-live="polite"></div></main>`;
    }
    return $('#live-study');
  };
  async function poll(first = false) {
    if (active !== state) return;
    if (first || !B.busy) {
      try {
        const current = await send({op:'syncStudy', id:row.id});
        if (active !== state) return;
        if (!current.learning) {
          stopStudy();
          row.learning = row.tracking = false;
          if (first) return false;
          return complete();
        }
        const html = progress(current);
        if (state.previous !== html) {
          show().innerHTML = html;
          state.previous = html;
        }
      } catch (err) {
        if (active !== state || err.expired) return;
        if (!row.learning) return false; // A completed handoff remains editable if the source is offline.
        show().innerHTML = `<h1>${e(row.name)}</h1>` + notice('暂时无法同步，已保留上次修订。' + err.message, 'amber');
        state.previous = '';
      }
    }
    state.timer = setTimeout(poll, document.hidden ? 5000 : 2000);
    return true;
  }
  return poll(true);
}
