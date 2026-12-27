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
