const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const {chromium}=require("playwright");
const {sourceDir,compile,ctx,requestId,valid,existing,model}=require("./metric-authoring-fixture.cjs");

async function fixture(browser,width,context=ctx){
 const page=await browser.newPage({viewport:{width,height:844}});
 await page.setContent('<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{margin:0;padding:12px;background:#101a16;font-family:Arial,sans-serif}</style></head><body><div id="root"></div></body></html>');
 await page.addScriptTag({path:path.join(path.dirname(require.resolve("react/package.json")),"umd/react.development.js")});
 await page.addScriptTag({path:path.join(path.dirname(require.resolve("react-dom/package.json")),"umd/react-dom.development.js")});
 await page.addStyleTag({path:path.join(sourceDir,"MetricDefinitionAuthoring.module.css")});
 await page.addScriptTag({content:'(function(){let module={exports:{}};let exports=module.exports;'+compile("metricAuthoringDraft.ts")+';window.__model=module.exports;})();'});
 await page.addScriptTag({content:'(function(){let module={exports:{}};let exports=module.exports;const require=(s)=>s==="react"?window.React:s.endsWith(".css")?Object.fromEntries(["root","header","eyebrow","question","notice","review","form","pair","help","error","version","check","actions","primary","secondary"].map(c=>[c,c])):window.__model;'+compile("MetricDefinitionAuthoring.tsx")+';window.__Author=module.exports.MetricDefinitionAuthoring;})();'});
 await page.evaluate(({context,requestId})=>{
  window.__calls=[];window.__mode="reject";const root=ReactDOM.createRoot(document.getElementById("root"));
  function App(){const [current,setCurrent]=React.useState(context);window.__setContext=setCurrent;return React.createElement(window.__Author,{context:current,question:"Why did reported revenue change?",makeRequestId:()=>requestId,onSubmitDraft:async(command)=>{window.__calls.push(command);if(window.__mode==="reject")throw new Error("synthetic error");if(window.__mode==="pause")await new Promise(resolve=>{window.__resolve=resolve;});}});}
  root.render(React.createElement(App));
 },{context,requestId});
 await page.getByRole("heading",{name:context.existing?"Review a metric definition change":"Record a metric definition"}).waitFor();
 return page;
}
async function fill(page){
 await page.getByLabel("Metric name",{exact:true}).fill(valid.metricName);
 await page.getByLabel("Authorized ready capture").selectOption(valid.captureId);
 await page.getByLabel("Captured table",{exact:true}).selectOption(JSON.stringify([valid.schema,valid.table]));
 await page.getByLabel("Declared row grain").fill(valid.grain);
 await page.getByLabel("Report start").fill(valid.reportStart);
 await page.getByLabel("Report end").fill(valid.reportEnd);
 await page.getByLabel("Calculation",{exact:true}).selectOption("sum");
 await page.getByLabel("Numeric column").selectOption("amount");
 await page.getByLabel("Unit",{exact:true}).fill("INR");await page.getByLabel("Currency (optional)").fill("INR");
 await page.getByLabel("Optional text equality filter").selectOption("status");await page.getByLabel("Equals value").fill("paid");
 await page.getByRole("checkbox",{name:"I confirm this records the previously reported rule, not a verified result."}).check();
}
test("standalone form: required validation, review, exact callback/retry, pending duplicate guard and responsive",async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.METRICTRACE_TEST_BROWSER||undefined});
 try{
  for(const width of [390,1440]){
   const page=await fixture(browser,width);
   await page.getByRole("button",{name:"Review definition"}).click();
   await page.getByRole("alert").waitFor();assert.equal(await page.evaluate(()=>document.activeElement.getAttribute("role")),"alert");
   await fill(page);await page.getByRole("button",{name:"Review definition"}).click();
   await page.getByRole("heading",{name:"Confirm the intended record"}).waitFor();
   assert.equal(await page.evaluate(()=>document.activeElement.textContent),"Confirm the intended record");
   assert.equal(await page.evaluate(()=>window.__calls.length),0);
   const dimensions=await page.evaluate(()=>({scroll:document.documentElement.scrollWidth,width:window.innerWidth}));assert.ok(dimensions.scroll<=dimensions.width);
   if(process.env.METRICTRACE_PROOF_DIR){fs.mkdirSync(process.env.METRICTRACE_PROOF_DIR,{recursive:true});await page.screenshot({path:path.join(process.env.METRICTRACE_PROOF_DIR,"review-"+width+".png"),fullPage:true});}
   await page.getByRole("button",{name:"Confirm draft callback"}).click();
   await page.getByRole("alert").waitFor();assert.equal(await page.evaluate(()=>window.__calls.length),1);
   await page.evaluate(()=>{window.__mode="pause";});
   await page.getByRole("button",{name:"Retry same draft"}).click();
   await page.getByRole("status").filter({hasText:"Waiting for the draft callback"}).waitFor();
   assert.equal(await page.getByRole("button",{name:"Submitting draft…"}).isEnabled(),false);
   assert.equal(await page.getByRole("button",{name:"Edit inputs"}).isEnabled(),false);
   const calls=await page.evaluate(()=>window.__calls);assert.equal(calls.length,2);assert.deepEqual(calls[0],calls[1]);assert.deepEqual(calls[0],model.validateAuthoring(ctx,valid,requestId).command);
   await page.evaluate(()=>window.__resolve());await page.getByRole("status").filter({hasText:"The test callback completed"}).waitFor();
   await page.close();
  }
 }finally{await browser.close();}
});
test("candidate no-op and stale context block submission; unavailable owner controls hidden",async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.METRICTRACE_TEST_BROWSER||undefined});
 try {
  const page=await fixture(browser,390,{...ctx,existing});
  await page.getByRole("button",{name:"Review definition"}).click();await page.getByRole("alert").filter({hasText:"Change the metric rule"}).waitFor();
  await page.getByLabel("Equals value").fill("settled");await page.getByRole("button",{name:"Review definition"}).click();await page.getByRole("heading",{name:"Confirm the intended record"}).waitFor();
  await page.evaluate(({ctx,existing})=>window.__setContext({...ctx,existing:{...existing,expectedVersion:2}}),{ctx,existing});
  await page.getByRole("button",{name:"Confirm draft callback"}).click();await page.getByRole("alert").filter({hasText:"authorized evidence or metric version changed"}).waitFor();assert.equal(await page.evaluate(()=>window.__calls.length),0);
  await page.evaluate(ctx=>window.__setContext({...ctx,role:"unavailable"}),ctx);
  await page.getByRole("status").filter({hasText:"verified owner workspace is required"}).waitFor();assert.equal(await page.getByRole("button",{name:"Review definition"}).count(),0);
 }finally{await browser.close();}
});
