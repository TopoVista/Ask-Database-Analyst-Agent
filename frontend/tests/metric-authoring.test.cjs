const test=require("node:test"),assert=require("node:assert/strict");
const {ctx,valid,existing,requestId,model}=require("./metric-authoring-fixture.cjs");
const verify=(f=valid,c=ctx)=>model.validateAuthoring(c,f,requestId);
test("baseline maps exactly to backend's typed command",()=>{
 const result=verify();assert.equal(result.ok,true);
 assert.deepEqual(result.command,{workspace_id:ctx.workspaceId,source_id:ctx.captures[0].sourceId,reference_version_id:valid.captureId,request_id:requestId,metric_name:valid.metricName,expected_version:0,scope:existing.scope,template:existing.template,unit:"INR",currency:"INR",attest_existing_baseline:true});
 assert.equal(result.referenceHash,"a".repeat(64));
});
for(const [name,input] of Object.entries({empty:{metricName:""},date:{reportEnd:"2026-02-30"},inverted:{reportEnd:"2026-11-30"},grain:{grain:" "},unattested:{attested:false},numeric:{column:"ratio"},wrongTable:{table:"other"},wrongCapture:{captureId:"unknown"},badFilter:{filterColumn:"amount"},valueWithoutColumn:{filterColumn:""},invalidCurrency:{currency:"USD"},emptyUnit:{unit:""},countWithColumn:{aggregate:"count"}}))
 test("reject "+name,()=>assert.equal(verify({...valid,...input}).ok,false));
test("denied ownership, invalid capture hash, missing capture, ambiguity",()=>{
 for(const changed of [{...ctx,role:"unavailable"},{...ctx,captures:[]},{...ctx,captures:[{...ctx.captures[0],ready:false}]},{...ctx,captures:[{...ctx.captures[0],contentHash:"z".repeat(64)}]},{...ctx,captures:[{...ctx.captures[0],tables:[...ctx.captures[0].tables,{...ctx.captures[0].tables[0],schema:"elsewhere"}]}]}]) assert.equal(verify(valid,changed).ok,false);
});
test("candidate requires change and fixed latest context",()=>{
 const candidate={...ctx,existing};const initial=model.initialFields(candidate);
 assert.equal(verify(initial,candidate).ok,false);
 const changed={...initial,filterValue:"settled"};const result=verify(changed,candidate);
 assert.equal(result.ok,true);assert.equal(result.command.expected_version,1);assert.equal(result.command.attest_existing_baseline,false);assert.equal(result.command.template.filter_value,"settled");
 assert.equal(verify({...changed,grain:"other"},candidate).ok,false);
 assert.equal(verify({...changed,unit:"USD",currency:"USD"},candidate).ok,false);
});
test("review cannot pass after ownership, capture hash or version changed",()=>{
 const baseline=verify();assert.equal(model.sameReview(baseline,verify()),true);
 assert.equal(model.sameReview(baseline,verify(valid,{...ctx,role:"unavailable"})),false);
 assert.equal(model.sameReview(baseline,verify(valid,{...ctx,captures:[{...ctx.captures[0],contentHash:"b".repeat(64)}]})),false);
 const candidate={...ctx,existing};const f={...model.initialFields(candidate),filterValue:"settled"};
 assert.equal(model.sameReview(verify(f,candidate),verify(f,{...ctx,existing:{...existing,expectedVersion:2}})),false);
});
