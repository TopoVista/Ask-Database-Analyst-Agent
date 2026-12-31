const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const ts=require("typescript");
function load(path){const source=fs.readFileSync(path,"utf8");const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;const mod={exports:{}};new Function("module","exports","require",js)(mod,mod.exports,require);return mod.exports}
const {classifyDailyEntry}=load("src/lib/dailyInbox.ts"),{compareReportConflict}=load("src/lib/reportConflict.ts");
const now=Date.parse("2026-12-31T12:00:00Z");
const attempt={id:"obs",dataset_version_id:"data2",status:"completed",result:"6200000",watch_status:"threshold_breached",operator:"below",threshold:"6500000",created_at:"2026-12-31T11:59:00Z",snapshot_at:"2026-12-31T11:58:00Z"};
const entry={policy:{operator:"below",threshold:"6500000",max_age_seconds:3600,destination:"in_app"},latest_ready_version_id:"data2",latest_attempt:attempt,latest_substantive:attempt};
test("daily inbox uses server absolute level threshold and preserves recorded breach after duplicate snapshot",()=>{
  assert.equal(classifyDailyEntry({...entry,latest_attempt:{...attempt,watch_status:"duplicate_snapshot"}},now).tone,"review");
});
test("missing snapshot, stale, new versions, old policy or missing observation never green",()=>{
  for(const x of [
    {...entry,latest_ready_version_id:null},
    {...entry,latest_ready_version_id:"data3"},
    {...entry,latest_attempt:null,latest_substantive:null},
    {...entry,latest_substantive:null},
    {...entry,latest_substantive:{...attempt,snapshot_at:"2026-12-30T11:58:00Z"}},
    {...entry,policy:{...entry.policy,threshold:"6000000"}},
    {...entry,latest_substantive:{...attempt,result:null}},
  ])assert.equal(classifyDailyEntry(x,now).tone,"unknown");
});
const context={value:"6530000",periodStart:"2026-01-01",periodEnd:"2026-01-07",timezone:"UTC",grain:"weekly",filters:"City X; all rider states",unit:"count"};
const cells=["old_data_old_definition","old_data_new_definition","new_data_old_definition","new_data_new_definition"].map((label,i)=>({id:"cell"+i,label,status:"completed",result_inr:["6530000","6200000","6530000","6200000"][i],dataset_version_id:i<2?"data1":"data2",definition_id:i%2===0?"def1":"def2",content_hash:"hash"+(i<2?1:2),sql_hash:"sql"+(i%2===0?1:2),unit:"count",currency:null}));
const replay={replay_id:"replay",status:"completed",cells,attribution:{reconciles:true}};
test("illustrative Uber-like reporting conflict: same declared context and exact endpoints align",()=>{
  const r=compareReportConflict(context,{...context,value:"6200000"},replay);
  assert.equal(r.state,"matched");assert.equal(r.observed,"-330000");assert.equal(r.replayed,"-330000");assert.equal(r.residual,"0");
});
test("different filters, grain, dates or timezone hold; comparison not fabricated",()=>{
  for(const x of [{filters:"City X; obsolete rider state"},{grain:"daily"},{timezone:"Asia/Kolkata"},{periodEnd:"2026-01-08"},{unit:"INR"}]){
    const r=compareReportConflict(context,{...context,...x,value:"6200000"},replay);
    assert.equal(r.state,"hold");assert.ok(r.mismatch.length);assert.equal(r.observed,null)
  }
});
test("missing context or incomplete cells hold",()=>{
  assert.equal(compareReportConflict(context,{...context,filters:"",value:"6200000"},replay).state,"hold");
  assert.equal(compareReportConflict(context,{...context,value:"6200000"},{...replay,cells:cells.slice(0,3)}).state,"hold");
});
test("both endpoints must agree even if delta matches; unexplained residual remains exact",()=>{
  const r=compareReportConflict({...context,value:"6530000.01"},{...context,value:"6200000.01"},replay);
  assert.equal(r.state,"unreconciled");assert.equal(r.residual,"0");assert.equal(r.oldGap,"0.01");assert.equal(r.newGap,"0.01");
  const s=compareReportConflict(context,{...context,value:"6200000.01"},replay);
  assert.equal(s.residual,"0.01");assert.equal(s.state,"unreconciled");
});

test("four cells must form one coherent 2x2 identity grid; invalid date holds",()=>{
 for(const patch of [{dataset_version_id:"other"},{content_hash:"unexpected"},{definition_id:"other"},{sql_hash:"unexpected"},{unit:"USD"}]){
 const tampered=cells.map((c,i)=>i===1?{...c,...patch}:c);const r=compareReportConflict(context,{...context,value:"6200000"},{...replay,cells:tampered});assert.equal(r.state,"hold");assert.equal(r.observed,null);
 }
 const bad={...context,periodEnd:"2026-02-30"};assert.equal(compareReportConflict(bad,{...bad,value:"6200000"},replay).state,"hold");
});
