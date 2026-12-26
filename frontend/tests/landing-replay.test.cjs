const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const React = require('react');
const {renderToStaticMarkup} = require('react-dom/server');
const source = fs.readFileSync(path.join(__dirname, '../src/app/legacy/page.tsx'), 'utf8');
function render() {
  const emitted=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,target:ts.ScriptTarget.ES2022,esModuleInterop:true}}).outputText;
  const mod={exports:{}};
  vm.runInThisContext('(function(require,module,exports){'+emitted+'\n})')((name)=>name==='next/link'?({children,...props})=>React.createElement('a',props,children):require(name),mod,mod.exports);
  return renderToStaticMarkup(React.createElement(mod.exports.default));
}
test('landing SSR four-cell amounts and both attribution views equal actual interactive sample',async()=>{
  const {computeSample}=await import('../public/sample/replay.mjs');
  const sample=computeSample(), html=render();
  const actual=Object.fromEntries([...html.matchAll(/data-metrictrace-value="([^"]+)" data-inr="(-?\d+)"/g)].map(m=>[m[1],m[2]]));
  const expected={...sample.cells,...Object.fromEntries(Object.entries(sample.attribution).filter(([k])=>k!=='reconciles')), headline_a:sample.cells.old_data_old_definition,headline_d:sample.cells.new_data_new_definition,additive_total:sample.attribution.total_change,symmetric_total:sample.attribution.total_change};
  assert.deepEqual(actual,expected);
  assert.equal(BigInt(actual.data_effect)+BigInt(actual.definition_effect)+BigInt(actual.interaction_effect),BigInt(actual.total_change));
  assert.equal(BigInt(actual.data_contribution)+BigInt(actual.definition_contribution),BigInt(actual.total_change));
  assert.match(html,/25% lower/);assert.match(html,/40% of decline/);assert.match(html,/60% of decline/);
  assert.match(html,/Do not add the two views together/);
});
test('landing scope and real CTA are explicit, with accessible matrix semantics',()=>{
  const html=render();
  assert.match(html,/href="\/sample\/index\.html"/);assert.match(html,/href="\/replay"/);
  assert.ok(fs.existsSync(path.join(__dirname,'../public/sample/index.html')));
  assert.equal((html.match(/Counterfactual/g)||[]).length,2);assert.equal((html.match(/Observed fixture/g)||[]).length,2);
  assert.match(html,/scope="row"/);assert.match(html,/scope="col"/);
  assert.match(html,/no live data, no model calls/);assert.match(html,/not live SQL/);
  assert.match(html,/depend on operator configuration, permissions and available services/);
  assert.doesNotMatch(html,/70\.9%|28\.4%|0\.7%|every answer cites|monitors metric contracts automatically/i);
});

test('fixed values and attribution disclaimer are explicit without altering the sample link',()=>{
  const html=render();
  assert.match(html,/Synthetic example · fixed values/);
  assert.match(html,/not proof of business causation/);
  assert.match(html,/href="\/sample\/index\.html"/);
});
