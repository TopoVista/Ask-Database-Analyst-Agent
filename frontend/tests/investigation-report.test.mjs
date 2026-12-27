import test from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
import { readFileSync } from "node:fs";
const source = readFileSync(new URL("../src/lib/investigationReport.ts", import.meta.url), "utf8");
const js = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.ES2022}}).outputText;
const {normalizeInvestigationReport: normalize} = await import("data:text/javascript;base64," + Buffer.from(js).toString("base64"));
test("actual report.ready payload with structured summary does not render an object", () => {
  const input = {executive_summary:{objective:"Analyze revenue",evidence_status:"document_only_unverified",key_findings:["Parsed 1 page"],limitations:["No matching DB table"]}, claims:[{claim_text:"Revenue rose",validation_status:"unverified_document_claim",citation:{page_number:1,excerpt:"Reported figure"}}],arithmetic_checks:[{title:"Definition mismatch",detail:"Compare definitions",status:"warning"}],recommendations:["Attach data"]};
  const r = normalize(input);
  assert.equal(r.executive_summary,"Analyze revenue\n\nParsed 1 page");
  assert.equal(r.evidence_status,"none");
  assert.deepEqual(r.limitations,["No matching DB table"]);
  assert.deepEqual(r.claims,[{text:"Revenue rose",status:"unverifiable",evidence:"Page 1 · Reported figure"}]);
  assert.deepEqual(r.arithmetic_checks,[{label:"Definition mismatch",result:"Compare definitions",status:"warning"}]);
  assert.deepEqual(normalize(r),r);
});
test("supports legacy report and does not upgrade unknown status", () => {
  const r = normalize({executive_summary:"Old format",evidence_status:"bogus",claims:[{text:"X",status:"bogus"},null,{}],arithmetic_checks:[{label:"Check",result:"OK",passed:true},{label:"Unknown",result:"?",status:"???",passed:null}],limitations:["x",{},null]});
  assert.equal(r.evidence_status,undefined);
  assert.equal(r.claims[0].status,"unverifiable");
  assert.equal(r.arithmetic_checks[0].status,"pass");
  assert.equal(r.arithmetic_checks[1].status,"unverified");
  assert.deepEqual(r.limitations,["x"]);
  assert.deepEqual(normalize(r),r);
});
test("null and malformed inputs produce only safe scalar/array fields", () => {
  for (const input of [null,42,[],{executive_summary:[{}],claims:"x",arithmetic_checks:{"0":"x"},recommendations:[{x:1}]}]) {
    const r = normalize(input);
    assert.equal(r.executive_summary,undefined);
    assert.deepEqual(r.claims,[]);
    assert.deepEqual(r.arithmetic_checks,[]);
  }
});

test("actual React report component renders production payload without error boundary", async()=>{
  const {createRequire} = await import("node:module");
  const {default: React} = await import("react");
  const {renderToStaticMarkup} = await import("react-dom/server");
  const require = createRequire(import.meta.url);
  const componentSrc=readFileSync(new URL("../src/components/investigation/InvestigationReport.tsx",import.meta.url),"utf8");
  const componentJs=ts.transpileModule(componentSrc,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,jsx:ts.JsxEmit.ReactJSX}}).outputText;
  const mod={exports:{}};
  new Function("require","module","exports", componentJs)((id)=>{
    if(id==="@/lib/investigationReport") return {normalizeInvestigationReport:normalize};
    if(id==="@/lib/utils") return {cn:(...args)=>args.filter(Boolean).join(" ")};
    return require(id);
  },mod,mod.exports);
  const html=renderToStaticMarkup(React.createElement(mod.exports.InvestigationReport,{report:{executive_summary:{objective:"Compare target",key_findings:["No actual data"],evidence_status:"document_only_unverified",limitations:["A missing table"]},claims:[{claim_text:"Unverified target",validation_status:"unverified_document_claim",citation:{page_number:1,excerpt:"Evidence"}}],arithmetic_checks:[{title:"Uncertain check",detail:"Review rules",status:"warning"}]}}));
  for(const text of ["Compare target","No actual data","No Independent Verification","A missing table","Unverifiable","Page 1","WARNING"]) assert.ok(html.includes(text), text);
  assert.ok(!html.includes("[object Object]"));
});
