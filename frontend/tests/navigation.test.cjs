const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ts = require("typescript");
const React = require("react");
const {renderToStaticMarkup} = require("react-dom/server");
const source = fs.readFileSync(path.join(__dirname,"../src/components/layout/Sidebar.tsx"),"utf8");
function loadSidebar(pathname) {
  const emitted = ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,target:ts.ScriptTarget.ES2022,esModuleInterop:true}}).outputText;
  const mod={exports:{}};
  const fakeRequire = (name) => {
    if(name==="next/navigation") return {usePathname:()=>pathname};
    if(name==="next/link") return ({children,...props})=>React.createElement("a",props,children);
    if(name==="@/lib/utils") return {cn:(...x)=>x.filter(Boolean).join(" ")};
    return require(name);
  };
  vm.runInThisContext("(function(require,module,exports){"+emitted+"\n})")(fakeRequire,mod,mod.exports);
  return mod.exports;
}
function routeFiles() {
  const dir=path.join(__dirname,"../src/app/(dashboard)");
  return fs.readdirSync(dir,{withFileTypes:true})
    .filter(e=>e.isDirectory() && fs.existsSync(path.join(dir,e.name,"page.tsx")))
    .map(e=>"/"+e.name).sort();
}
test("all 21 existing top-level tool routes retained exactly once",()=>{
  const {NAV_GROUPS}=loadSidebar("/replay");
  const routes=NAV_GROUPS.flatMap(g=>g.items.map(i=>i.href));
  assert.equal(routes.length,21);
  assert.equal(new Set(routes).size,21);
  assert.deepEqual(routes.slice().sort(),routeFiles());
});
test("five primary tasks visible on first load, advanced actions hidden",()=>{
  const {Sidebar,NAV_GROUPS}=loadSidebar("/replay");
  assert.deepEqual(NAV_GROUPS[0].items.map(i=>i.href),["/replay","/sources","/connections","/decision-receipts","/system-health"]);
  const html=renderToStaticMarkup(React.createElement(Sidebar));
  for(const i of NAV_GROUPS[0].items) assert.ok(html.includes('href="'+i.href+'"'),i.href);
  for(const g of NAV_GROUPS.slice(1)) for(const i of g.items) assert.ok(!html.includes('href="'+i.href+'"'),i.href);
  assert.match(html,/aria-current="page"/);
  assert.equal((html.match(/aria-expanded="false"/g)||[]).length,2);
});
test("deep-linked investigation opens only its optional group",()=>{
  const {Sidebar}=loadSidebar("/investigations/one");
  const html=renderToStaticMarkup(React.createElement(Sidebar));
  assert.ok(html.includes('href="/investigations"'));
  assert.ok(!html.includes('href="/join-audit"'));
  assert.match(html,/href="\/investigations"[^>]*aria-current="page"/);
});
test("active-route predicate avoids prefix collision",()=>{
  const {isNavActive}=loadSidebar("/replay");
  assert.equal(isNavActive("/replay","/replay"),true);
  assert.equal(isNavActive("/replay/detail","/replay"),true);
  assert.equal(isNavActive("/replay-lab","/replay"),false);
});

test("mobile drawer active route, focus trap and desktop breakpoint have source guards",()=>{
  const header=fs.readFileSync(path.join(__dirname,"../src/components/layout/Header.tsx"),"utf8");
  assert.match(header,/aria-controls=\{mobileOpen \? "mobile-navigation-dialog"/);
  assert.match(header,/isNavActive\(pathname, href\) \? "border-l-2 border-accent bg-panel-secondary/);
  assert.match(header,/window\.matchMedia\("\(min-width: 1024px\)"\)/);
  assert.match(header,/desktop\.addEventListener\("change", onViewport\)/);
  assert.match(header,/desktop\.removeEventListener\("change", onViewport\)/);
  assert.match(header,/if \(event\.matches\) setMobileOpen\(false\)/);
  assert.match(header,/!drawer\?\.contains\(document\.activeElement\)/);
  assert.match(header,/nav\[aria-label="Primary navigation"\]/);
  assert.match(header,/menuButton\?\.getClientRects\(\)\.length/);
  const error=fs.readFileSync(path.join(__dirname,"../src/app/(dashboard)/error.tsx"),"utf8");
  assert.match(error,/window\.location\.href = "\/replay"/);
  assert.match(error,/Return to Replay/);
});
