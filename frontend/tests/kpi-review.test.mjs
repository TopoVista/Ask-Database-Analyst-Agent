import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { HEADER, EXAMPLE, compareKpi, parseSnapshot, formatINR } from "../public/sample/kpi-review.mjs";
import { computeSample } from "../public/sample/replay.mjs";
const csv=(...rows)=>[HEADER,...rows].join("\n");
const row=(id,segment,channel,status,amount)=>[id,segment,channel,status,amount].join(",");
const sha=s=>createHash("sha256").update(s,"utf8").digest("hex");
test("synthetic review reproduces the real fixed sample with minor-unit arithmetic and inspected rows",async()=>{
 const result=await compareKpi(EXAMPLE,"synthetic"), fixed=computeSample();
 assert.deepEqual(Object.values(result.cells).map(c=>c.total_paise),Object.values(fixed.cells).map(v=>String(BigInt(v)*100n)));
 assert.deepEqual(Object.values(result.attribution),["-18000000","-30000000","-12000000","-60000000","-24000000","-36000000",true]);
 assert.equal(result.snapshots.old.row_count,5); assert.equal(result.snapshots.old.hash_sha256,sha(EXAMPLE.oldCsv));
 assert.equal(result.snapshots.new.hash_sha256,sha(EXAMPLE.newCsv));assert.equal(result.snapshots.old.submitted_csv_text,EXAMPLE.oldCsv);
 assert.equal(result.definitions.old.hash_sha256,sha(JSON.stringify({schema:"metrictrace-paid-revenue/v1",key:"all_paid",rule:"status = paid"})));
 assert.equal(result.cells.B.rows.find(r=>r.record_id==="M-001").reason,"Excluded: channel marketplace");
 assert.equal(result.cells.A.rows.find(r=>r.record_id==="P-001").reason,"Excluded: status pending");
 assert.equal(result.segments.find(s=>s.segment===null).label,"(Missing segment)");
 assert.equal(result.reconciles,true);
});
test("edited actual input changes four cells and digest; absent segment on one version is zero only within that supplied snapshot",async()=>{
 const original=csv(row("A","North","direct","paid","2.01"),row("B","","marketplace","paid","1.03"));
 const corrected=csv(row("A","North","direct","paid","1.00"),row("C","New","partner","paid","1.10"));
 const r=await compareKpi({...EXAMPLE,oldCsv:original,newCsv:corrected},"user_supplied");
 assert.deepEqual(Object.values(r.cells).map(c=>c.total_paise),["304","201","210","210"]);
 assert.equal(r.segments.find(s=>s.segment==="New").cells_paise.A,"0");
 assert.equal(r.segments.find(s=>s.segment===null).cells_paise.D,"0");
 assert.equal(r.snapshots.old.hash_sha256,sha(original));assert.equal(r.input_origin,"user_supplied");
 assert.equal(r.attribution.total_change,"-94");assert.equal(r.attribution.data_contribution,"-42.5");assert.equal(r.attribution.definition_contribution,"-51.5");
 assert.equal(formatINR("-42.5"),"−₹0.425");assert.equal(formatINR("0"),"₹0.00");
});
test("strict parser accepts bounded CRLF/BOM/quotes, rejects malformed rows and invalid financial amounts",()=>{
 assert.equal(parseSnapshot("\uFEFF"+HEADER+"\r\n\"R-1\",\"North\",direct,paid,0.01\r\n")[0].amount_paise,"1");
 for(const bad of ["",HEADER,HEADER+"\n",csv(row("A","N","direct","paid","-1")),csv(row("A","N","direct","paid","1.001")),csv(row("A","N","direct","paid","1e3")),csv(row("A","N","invalid","paid","1")),csv(row("A","N","direct","unknown","1")),csv(row("A","N","direct","paid","1"),row("A","N","direct","paid","2")),csv("\"A\nB\",N,direct,paid,1"),csv("A,N,direct,paid,\t1"),csv(row("=A","N","direct","paid","1")),csv(row("A","N","direct","paid","1000000000000.00"))])assert.throws(()=>parseSnapshot(bad));
 assert.throws(()=>parseSnapshot(HEADER+"\n"+"x".repeat(262144)),/256 KiB/);
});
test("invalid dates, unsupported/equal rules, absent history, and excessive segment count withhold receipt",async()=>{
 for(const patch of [{oldCsv:""},{reportDate:"2026-02-30"},{newDate:EXAMPLE.oldDate},{oldDate:"2026-12-20"},{oldDefinition:"unknown"},{newDefinition:EXAMPLE.oldDefinition}])await assert.rejects(compareKpi({...EXAMPLE,...patch}));
 const many=csv(...Array.from({length:101},(_,i)=>row("R"+i,"S"+i,"direct","paid","1")));
 await assert.rejects(compareKpi({...EXAMPLE,oldCsv:many}),/100 distinct segments/);
});
test("seeded arithmetic across asymmetric change, half-paise, status/channel edits, and missing group",async()=>{
 let s=11;const rng=n=>((s=(1664525*s+1013904223)>>>0)%n);
 const defs=["all_paid","exclude_marketplace","direct_paid","marketplace_paid"];
 const isIncluded=(row,def)=>row[3]==="paid"&&(def==="all_paid"||def==="exclude_marketplace"&&row[2]!=="marketplace"||def==="direct_paid"&&row[2]==="direct"||def==="marketplace_paid"&&row[2]==="marketplace");
 for(let i=0;i<100;i++){
  const records=()=>Array.from({length:1+rng(7)},(_,k)=>["R"+k,["","North","South","West"][rng(4)],["direct","marketplace","partner"][rng(3)],["paid","pending","refunded","cancelled"][rng(4)],rng(10001)]);
  const a=records(),b=records(),d1=defs[rng(4)],d2=defs[(defs.indexOf(d1)+1+rng(3))%4];
  const source=xs=>csv(...xs.map(([id,seg,ch,st,amount])=>row(id,seg,ch,st,String(Math.floor(amount/100))+"."+String(amount%100).padStart(2,"0"))));
  const r=await compareKpi({...EXAMPLE,oldCsv:source(a),newCsv:source(b),oldDefinition:d1,newDefinition:d2});
  const expected=(xs,def)=>String(xs.reduce((sum,row)=>sum+(isIncluded(row,def)?row[4]:0),0));
  assert.deepEqual(Object.values(r.cells).map(c=>c.total_paise),[expected(a,d1),expected(a,d2),expected(b,d1),expected(b,d2)]);
  assert.ok(Object.values(r.segment_remainder_paise).every(v=>v==="0"));assert.ok(Object.values(r.effect_residual_half_paise).every(v=>v==="0"));
 }
});
test("digest is stable for same exact input; formatting handles large values exactly",async()=>{
 const a=await compareKpi(EXAMPLE),b=await compareKpi(EXAMPLE);
 assert.deepEqual(a,b);
 assert.equal(formatINR("900719925474099300.5"),"₹9,00,71,99,25,47,40,993.005");
 const c=await compareKpi({...EXAMPLE,oldCsv:EXAMPLE.oldCsv+"\n"});assert.notEqual(c.snapshots.old.hash_sha256,a.snapshots.old.hash_sha256);assert.deepEqual(c.attribution,a.attribution);
});

// Original synthetic collaborator test bank, reviewed as data only. This is
// the local arithmetic preview, not a trusted manifest/receipt validator.
const collaboratorBank=JSON.parse(await (await import('node:fs/promises')).readFile(new URL('./fixtures/metrictrace-collaborator-bank.json',import.meta.url),'utf8'));
const strictCases={
 MT06:/Corrected snapshot:.*no missing history may be treated as zero/,
 MT10:/Corrected snapshot:.*Duplicate record ID/,
 MT11:/Corrected snapshot:.*at most two decimal places/,
 MT12:/Choose a supported paid-revenue definition/,
};
const metadataGaps={MT07:'grain',MT08:'currency',MT09:'report_day'};
function verifyUnverifiedPreview(result,fixture){
 assert.equal(result.schema,'metrictrace-local-kpi-review/1');
 assert.equal(result.input_origin,'synthetic');
 assert.match(result.scope,/Same report day asserted by operator/);
 assert.match(result.scope,/arithmetic, not causal inference or verified financial statements/);
 assert.equal(result.snapshots.old.hash_sha256,sha(fixture.input.oldCsv));
 assert.equal(result.snapshots.new.hash_sha256,sha(fixture.input.newCsv));
 assert.ok(Object.values(result.segment_remainder_paise).every(v=>v==='0'));
 assert.ok(Object.values(result.effect_residual_half_paise).every(v=>v==='0'));
}
test('collaborator bank contains exactly five arithmetic, four parser/rule rejection and three strict metadata oracle cases',()=>{
 assert.deepEqual(collaboratorBank.cases.map(c=>c.id),Array.from({length:12},(_,i)=>`MT${String(i+1).padStart(2,'0')}`));
 assert.equal(collaboratorBank.cases.filter(c=>c.expected.status==='complete').length,5);
 assert.equal(collaboratorBank.cases.filter(c=>c.expected.expected_public_demo_behavior==='reject').length,4);
 assert.equal(collaboratorBank.cases.filter(c=>c.expected.expected_public_demo_behavior==='accept_without_manifest_guard').length,3);
});
for(const fixture of collaboratorBank.cases){
 const {id,title,input,contract,expected}=fixture;
 if(expected.status==='complete'){
  test(`collaborator ${id}: ${title} (exact synthetic arithmetic only)`,async()=>{
   assert.equal(expected.expected_public_demo_behavior,'accept');
   assert.deepEqual(contract.old,contract.new);
   const result=await compareKpi(input,'synthetic');
   verifyUnverifiedPreview(result,fixture);
   assert.deepEqual(Object.fromEntries(Object.entries(result.cells).map(([key,cell])=>[key,cell.total_paise])),Object.fromEntries(Object.entries(expected.cells_paise).map(([key,value])=>[key,String(value)])));
   assert.deepEqual(result.attribution,expected.attribution_paise);
   assert.equal(result.reconciles,true);
   for(const [key,snapshot,definition] of [['A','old','old'],['B','old','new'],['C','new','old'],['D','new','new']]){
    assert.equal(result.cells[key].snapshot,snapshot);
    assert.equal(result.cells[key].definition,definition);
   }
   if(id==='MT05')assert.ok(result.segments.some(s=>s.segment===null&&s.label==='(Missing segment)'));
  });
 }else if(Object.hasOwn(strictCases,id)){
  test(`collaborator ${id}: ${title} (reject without result)`,async()=>{
   assert.equal(expected.status,'reject');
   assert.equal(expected.expected_public_demo_behavior,'reject');
   assert.equal(expected.cells_paise,null);
   assert.equal(expected.attribution_paise,null);
   await assert.rejects(compareKpi(input,'synthetic'),strictCases[id]);
  });
 }else if(Object.hasOwn(metadataGaps,id)){
  // The CSV preview only sees the bytes and operator dates. The separate
  // synthetic manifest contract disagrees and a strict verifier must refuse
  // it. Never assert numeric expected attribution for these rejected cases.
  test(`collaborator ${id}: ${title} (strict oracle REJECT; preview UNVERIFIED)`,async()=>{
   assert.equal(expected.status,'reject');
   assert.equal(expected.expected_public_demo_behavior,'accept_without_manifest_guard');
   assert.notEqual(contract.old[metadataGaps[id]],contract.new[metadataGaps[id]]);
   assert.equal(expected.cells_paise,null);
   assert.equal(expected.attribution_paise,null);
   const preview=await compareKpi(input,'synthetic');
   verifyUnverifiedPreview(preview,fixture);
   // No strict receipt or trusted manifest appears in the preview schema.
   // Reconciliation here is arithmetic only; it is not semantic validity.
   assert.equal(preview.reconciles,true);
   assert.equal(Object.hasOwn(preview,'verified'),false);
   assert.equal(Object.hasOwn(preview,'receipt_id'),false);
  });
 }else throw Error(`Unclassified synthetic fixture ${id}`);
}

test("explicit data-only mode uses the same definition and exact zero rule/interaction effects",async()=>{
 const oldCsv=csv(row("A","North","direct","paid","100"),row("B","South","partner","paid","80"));
 const newCsv=csv(row("A","North","direct","paid","100"),row("B","South","partner","paid","120"));
 const input={...EXAMPLE,oldCsv,newCsv,oldDefinition:"all_paid",newDefinition:"all_paid"};
 const result=await compareKpi(input,"synthetic","data_only");
 assert.deepEqual(Object.values(result.cells).map(c=>c.total_paise),["18000","18000","22000","22000"]);
 assert.deepEqual(result.attribution,{data_effect:"4000",definition_effect:"0",interaction_effect:"0",total_change:"4000",data_contribution:"4000",definition_contribution:"0",reconciles:true});
 assert.equal(result.definitions.old.hash_sha256,result.definitions.new.hash_sha256);
 assert.equal(result.review_mode,"data_only");
 assert.match(result.scope,/Same report day asserted by operator/);
 assert.match(result.scope,/not causal inference or verified financial statements/);
 assert.equal(Object.hasOwn(result,"verified"),false);
 assert.equal(Object.hasOwn(result,"receipt_id"),false);
 for(const segment of result.segments){assert.equal(segment.attribution.definition_effect,"0");assert.equal(segment.attribution.interaction_effect,"0");}
 assert.ok(Object.values(result.segment_remainder_paise).every(v=>v==="0"));
 assert.ok(Object.values(result.effect_residual_half_paise).every(v=>v==="0"));
 await assert.rejects(compareKpi(input),/two different supported definitions/);
 await assert.rejects(compareKpi(EXAMPLE,"synthetic","data_only"),/same supported definition/);
 await assert.rejects(compareKpi(input,"synthetic","unknown"),/supported review mode/);
 for(const patch of [{newCsv:""},{reportDate:"2026-02-30"},{newDate:EXAMPLE.oldDate},{oldDate:"2026-12-20"},{oldDefinition:"unknown"},{newCsv:csv(row("A","N","direct","paid","1"),row("A","N","direct","paid","2"))}])
  await assert.rejects(compareKpi({...input,...patch},"synthetic","data_only"));
});
test("data-only mode accepts unchanged total and negative corrections but not missing input",async()=>{
 const input={...EXAMPLE,oldDefinition:"all_paid",newDefinition:"all_paid",oldCsv:csv(row("A","North","direct","paid","2.00")),newCsv:csv(row("A","North","direct","paid","1.99"))};
 const r=await compareKpi(input,"user_supplied","data_only");assert.equal(r.attribution.total_change,"-1");
 const z=await compareKpi({...input,newCsv:input.oldCsv},"user_supplied","data_only");assert.equal(z.attribution.total_change,"0");
 await assert.rejects(compareKpi({...input,newCsv:HEADER},"user_supplied","data_only"),/no missing history may be treated as zero/);
});
