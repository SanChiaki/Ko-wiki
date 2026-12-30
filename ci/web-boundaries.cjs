// Parse browser modules instead of searching for words inside comments. The
// isolated desktop test separately checks what is actually sent and displayed.
const { parse } = require('@babel/parser');
const { readdirSync, readFileSync } = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../kowiki/studio/web');
const immutable = new Set([
  'agentReview', 'agentRun', 'judgment', 'outcome', 'premises', 'effect', 'facts',
  'formula', 'deduction', 'score', 'threshold', 'businessAccepted', 'inputDigest',
  'records', 'deliveryPlan', 'evidence', 'pending', 'logic', 'approved',
  'canConfirmTrial', 'canPublish', 'canRelease', 'gates', 'passed', 'releaseHash', 'verdict',
  'scoringPolicy', 'reviewChoices',
  'canRunTrial', 'canExportTrial', 'openTasks', 'signable', 'canResetGrowth',
  'canReviewReport', 'canAttestReport', 'needsReading', 'releaseActions',
  'materialOptions', 'trialSources', 'hasIdentities',
]);
const channels = new Set([
  'fetch', 'XMLHttpRequest', 'EventSource', 'WebSocket', 'sendBeacon',
  'WebTransport', 'Worker', 'SharedWorker', 'eval', 'Function', 'importScripts',
]);
const label = n => n?.type === 'Identifier' ? n.name : n?.value;
const member = n => n && ['MemberExpression', 'OptionalMemberExpression'].includes(n.type);
const key = n => member(n) ? label(n.property) : label(n);
function resultPath(node) {
  for (let current = node; member(current); current = current.object)
    if (immutable.has(key(current))) return true;
  return false;
}
const policy = /^(systemPrompt|promptTemplate|modelPrompt|calculateScore|gradeDelivery|deriveFacts|evaluateDecision|runAgent|generateProposal|fallbackAnswer|computeDecision|calculateDecision)$/i;
const fixedVote = /<option\b[^>]*\bvalue\s*=\s*["']?\d+(?:\.\d+)?["']?[^>]*>[^<]*(?:符合|满足|判读|%)/i;

function inspect(name, source) {
  const errors = [];
  function problem(n, code) {
    errors.push(`kowiki/studio/web/${name}:${n.loc?.start?.line || 1} [${code}] ${source.split('\n')[n.loc?.start?.line - 1]?.trim().slice(0, 90)}`);
  }
  if (name.endsWith('.html')) {
    if (fixedVote.test(source)) problem({}, 'SCORE_POLICY');
    for (const match of source.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/ig)) {
      if (match[2].trim() || !/\bsrc=["'](?:\.?\/)?[\w.-]+\.js["']/.test(match[1]))
        problem({}, 'INLINE_SCRIPT');
    }
    if (/\son\w+\s*=|javascript\s*:/i.test(source)) problem({}, 'INLINE_HANDLER');
    return errors;
  }
  const tree = parse(source, { sourceType: 'module' });
  let aliases = new Set();
  const protectedPath = node => {
    if (resultPath(node)) return true;
    while (member(node)) node = node.object;
    return node?.type === 'Identifier' && aliases.has(node.name);
  };
  function visit(node) {
    if (!node || typeof node !== 'object') return;
    if (Array.isArray(node)) { node.forEach(visit); return; }
    if (!node.type) return;
    const parent = aliases;
    if (node.type === 'BlockStatement' || Array.isArray(node.params)) {
      aliases = new Set(parent);
      for (const param of node.params || []) aliases.delete(label(param));
    }
    if (node.type === 'ImportDeclaration' || node.type.startsWith('Export') && node.source) {
      if (!/^\.\/[\w.-]+\.js$/.test(node.source.value)) problem(node, 'WEB_IMPORT');
    }
    if (['NewExpression','CallExpression','OptionalCallExpression'].includes(node.type)) {
      const method = key(node.callee);
      const predicate = node.arguments?.[0];
      if (['every','some'].includes(method) && ['eligible','identities'].includes(key(predicate?.body)))
        problem(node, 'WORKFLOW_POLICY');
      if (node.callee.type === 'Import') {
        const source = node.arguments[0];
        const entry = name === 'start.js' && source?.type === 'StringLiteral'
          && ['./account.js', './app.js', './builder.js'].includes(source.value);
        if (!entry && !(name === 'extensions.js' && key(source?.callee) === 'asset'))
          problem(node, 'WEB_IMPORT');
      }
      if (channels.has(method) && !(name === 'session.js' && method === 'fetch' && label(node.arguments[0]) === 'path'))
        problem(node,'WEB_CHANNEL');
      if (['push','pop','splice','shift','unshift','reverse','sort','fill','copyWithin'].includes(method)
          && protectedPath(node.callee.object)) problem(node, 'RESULT_WRITE');
      if (['assign', 'defineProperty', 'defineProperties'].includes(method)
          && protectedPath(node.arguments[0])) problem(node, 'RESULT_WRITE');
    }
    if (node.type === 'VariableDeclarator' || node.type === 'FunctionDeclaration') {
      if (policy.test(label(node.id))) problem(node, 'WEB_POLICY');
      if (channels.has(key(node.init))) problem(node, 'WEB_CHANNEL');
      if (node.id?.type === 'Identifier') {
        if (protectedPath(node.init)) aliases.add(node.id.name);
        else aliases.delete(node.id.name);
      }
      if (node.id?.type === 'ObjectPattern')
        for (const prop of node.id.properties) {
          if (channels.has(label(prop.key))) problem(node,'WEB_CHANNEL');
          if (immutable.has(label(prop.key)) && prop.value?.type === 'Identifier')
            aliases.add(prop.value.name);
        }
    }
    if (node.type === 'AssignmentExpression' || node.type === 'UpdateExpression' || node.operator === 'delete') {
      const target = node.left || node.argument;
      if (member(target) && protectedPath(target)) problem(node,'RESULT_WRITE');
    }
    if (node.type === 'ObjectProperty' && policy.test(label(node.key))) problem(node, 'WEB_POLICY');
    if (node.type === 'ArrayExpression' && node.elements.length === 2
        && /^\d+(?:\.\d+)?$/.test(label(node.elements[0]))
        && /符合|满足|判读/.test(label(node.elements[1]))) problem(node, 'SCORE_POLICY');
    if (node.type === 'BinaryExpression' && ['>','>=','<','<=','===','!==','==','!='].includes(node.operator)) {
      for (const [score, value] of [[node.left,node.right],[node.right,node.left]]) {
        if (key(score) === 'done' && protectedPath(score) && value.type === 'NumericLiteral')
          problem(node, 'WORKFLOW_POLICY');
        if (['score','threshold'].includes(key(score)) && value.type === 'NumericLiteral'
            && ![0,100].includes(value.value)) problem(node, 'SCORE_POLICY');
      }
    }
    if (['StringLiteral', 'TemplateElement'].includes(node.type)) {
      const text = node.type === 'TemplateElement' ? node.value.cooked : node.value;
      if (fixedVote.test(text)) problem(node,'SCORE_POLICY');
      if (/\/chat\/completions|DEEPSEEK_API_KEY|KOWIKI_MODEL_URL|你是.{0,20}(专家|智能体|助手)|只(?:能)?(?:返回|输出)\s*JSON/.test(text))
        problem(node, 'WEB_PROMPT');
      if (/\d+%\s*(?:计分|组成|专家要素|原始依据|编排与样式)|分项需达到\s*\d+\s*分/.test(text))
        problem(node,'SCORE_POLICY');
    }
    for (const value of Object.values(node)) if (value?.type || Array.isArray(value)) visit(value);
    aliases = parent;
  }
  visit(tree.program);
  return errors;
}

const examples = [
  ['WEB_CHANNEL', "fetch('/outside')"],
  ['WEB_CHANNEL', "const direct = window.fetch"],
  ['WEB_CHANNEL', "const {fetch: direct} = globalThis"],
  ['WEB_IMPORT', "import(url)"],
  ['RESULT_WRITE', "row['judgment'].effect = 'approved'"],
  ['RESULT_WRITE', 'p.agentReview.issues.push(extra)'],
  ['RESULT_WRITE', "const result = p.judgment; result.details.value = 1"],
  ['RESULT_WRITE', "const {facts: f} = project; Object.assign(f, sample)"],
  ['RESULT_WRITE', 'state.gates.canConfirmTrial = true'],
  ['RESULT_WRITE', "form.elements.verdict.value = 'fixed'"],
  ['WEB_POLICY', 'function calculateScore(){}'],
  ['WEB_PROMPT', "send('你是站点方案专家')"],
  ['SCORE_POLICY', 'item.score >= 85'],
  ['SCORE_POLICY', '70 < result.score'],
  ['SCORE_POLICY', "const options = [[40, '部分符合']]"],
  ['SCORE_POLICY', `const select = '<option value="45">部分满足</option>'`],
  ['RESULT_WRITE', 's.scoringPolicy.reviewChoices.push(extra)'],
  ['WORKFLOW_POLICY', 'const ok = page.items.every(x => x.eligible)'],
  ['WORKFLOW_POLICY', 'const allowed = projects.some(x => x.identities)'],
  ['WORKFLOW_POLICY', 'const trial = s.gates.done >= 3'],
  ['RESULT_WRITE', 's.trialSources.cases.push(other)'],
  ['RESULT_WRITE', "s.signable.push('page')"],
  ['RESULT_WRITE', "s.releaseActions.push('publish')"],
  ['WORKFLOW_POLICY', 'const g = s.gates; const enabled = g.done === 5'],
  ['RESULT_WRITE', 's.materialOptions.formats.gold.pop()'],
];
for (const [code, src] of examples) assert.ok(inspect('counterexample.js', src).some(x => x.includes(code)), code);
for (const src of ["import(path)", "import('./other.js')", "import('./app.js' + suffix)"])
  assert.ok(inspect('start.js', src).some(x => x.includes('WEB_IMPORT')));
assert.ok(inspect('view.js', "import('./app.js')").some(x => x.includes('WEB_IMPORT')));
assert.deepEqual(inspect('view.js', "const text = esc(item.judgment.effect); show(item.score, report.threshold)"), []);
assert.deepEqual(inspect('view.js', 'const f = p.facts; function check(f) { f.checked = false; }'), []);
assert.deepEqual(inspect('view.js', 'function show() {const f = p.facts} const f = input; f.checked = false'), []);
assert.ok(inspect('index.html','<script>fetch(url)</script>').some(e => e.includes('INLINE_SCRIPT')));
assert.ok(inspect('x.html','<button onclick="submit()">').some(e => e.includes('INLINE_HANDLER')));
const files = readdirSync(root, {recursive:true}).filter(p=>/\.(m?js|html)$/.test(p));
const errors = files.flatMap(f => inspect(f, readFileSync(path.join(root, f), 'utf8')));
console.log(`网页边界 · ${files.length} 个文件 · ${examples.length} 个反例 · ${errors.length} 项违规`);
for (const error of errors) console.error(error);
if (errors.length || files.length === 0) process.exitCode=1;
