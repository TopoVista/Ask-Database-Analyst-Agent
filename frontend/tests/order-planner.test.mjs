import test from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
import { readFileSync } from "node:fs";
const engineSource=readFileSync(new URL("../src/lib/planner/engine.ts",import.meta.url),"utf8");
const js=ts.transpileModule(engineSource,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}}).outputText;
const {parse,optimize,baseline,verify,exportPlan,HEAD,SAMPLE}=await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
const o=(id,sku,qty,priority=3,due="2026-12-29",lock="",locked=0)=>[id,sku,qty,"2026-12-26",due,priority,10,lock,locked].join(",");
const l=(id,sku,warehouse,qty,date="2026-12-28")=>[id,sku,warehouse,qty,date].join(",");
const lane=(id,wh,transit=0,cost=0)=>[id,wh,transit,cost].join(",");
const make=(orders,stock,lanes)=>parse({start:SAMPLE.start,orders:[HEAD.orders,...orders].join("\n"),stock:[HEAD.stock,...stock].join("\n"),lanes:[HEAD.lanes,...lanes].join("\n")});
test("sample exact plan, baseline, export",()=>{const i=parse(SAMPLE),p=optimize(i),b=baseline(i);assert.equal(p.total,123);assert.equal(p.fill,122);assert.equal(b.fill,112);assert.equal(p.lateUnitDays,0);assert.equal(b.lateUnitDays,40);assert.equal(p.unfilled[0].qty,1);assert.equal(p.rows.find(r=>r.order==="SO-105").locked,true);assert.match(exportPlan(i,p),/SO-105,SEAL,,,0,1/);verify(i,p)});
test("finite supply and no premature promise",()=>{const i=make([o("O","X",5,1,"2026-12-29")],[l("L","X","A",5,"2026-12-30")],[lane("O","A")]);const p=optimize(i);assert.equal(p.fill,5);assert.equal(p.onTime,0);assert.equal(p.lateUnitDays,5)});
test("strict warehouse/product constraints, underfill explicit",()=>{const i=make([o("O","RED",3)],[l("A","RED","A",2),l("B","RED","B",10),l("C","BLUE","A",10)],[lane("O","A")]);assert.equal(optimize(i).fill,2)});
test("priority and locked commitment",()=>{const i=make([o("A","X",2,1,"2026-12-29","L",1),o("B","X",2,5)],[l("L","X","A",3)],[lane("A","A"),lane("B","A")]);const p=optimize(i);assert.equal(p.rows.filter(a=>a.order==="B").reduce((s,r)=>s+r.qty,0),2);assert.equal(p.rows.find(a=>a.locked).qty,1);assert.throws(()=>make([o("A","X",2,1,"2026-12-29","L",2)],[l("L","X","A",1)],[lane("A","A")]),/locked/i)});
test("duplicate, quantity, date, malformed and unknown lane",()=>{assert.throws(()=>make([o("A","X",1),o("A","X",1)],[],[]),/duplicate/i);assert.throws(()=>make([o("A","X",-1)],[],[]));assert.throws(()=>make([o("A","X",1,1,"2026-02-30")],[],[]));assert.throws(()=>make([o("A","X",1)],[],[lane("Z","A")]));assert.throws(()=>parse({...SAMPLE,orders:SAMPLE.orders+'"'}))});
test("verifier rejects tampering",()=>{const i=parse(SAMPLE),p=optimize(i);assert.throws(()=>verify(i,{...p,rows:p.rows.map((r,k)=>k===0?{...r,qty:r.qty+1}:r)}));assert.throws(()=>verify(i,{...p,cost:p.cost+1}));assert.throws(()=>verify(i,{...p,rows:p.rows.map((r,k)=>k===0?{...r,arrival:r.arrival-1}:r)}))});
test("stable tie and source permutation",()=>{const os=[o("B","X",1),o("A","X",1)],ls=[l("L2","X","B",1),l("L1","X","A",1)],as=[lane("A","A"),lane("A","B"),lane("B","A"),lane("B","B")];assert.deepEqual(optimize(make(os,ls,as)),optimize(make([...os].reverse(),[...ls].reverse(),[...as].reverse())))});
test("exhaustive unit assignment oracle: 100 seeded small cases",()=>{
 let seed=9;function rnd(n){seed=(seed*1664525+1013904223)>>>0;return seed%n}
 for(let c=0;c<100;c++){const i=make([o("A","X",1+rnd(2),1+rnd(5)),o("B","X",1+rnd(2),1+rnd(5))],[l("L1","X","W1",1+rnd(2)),l("L2","X","W2",1+rnd(2))],[...["A","B"].flatMap(x=>["W1","W2"].filter(()=>rnd(3)!==0).map(w=>lane(x,w,rnd(3),rnd(5))))]);
 const units=i.stock.flatMap(l=>Array(l.qty).fill(l));let best=[-1,-1,Infinity];const used=new Map();
 const search=(k,f,s,cost)=>{if(k===units.length){if(f>best[0]||f===best[0]&&(s>best[1]||s===best[1]&&cost<best[2]))best=[f,s,cost];return}search(k+1,f,s,cost);const l=units[k];for(const o of i.orders){const a=i.lanes.find(a=>a.order===o.id&&a.warehouse===l.warehouse);if(!a||(used.get(o.id)||0)>=o.qty)continue;used.set(o.id,(used.get(o.id)||0)+1);const delay=Math.max(0,Math.max(i.start,l.day,o.created)+a.transit-o.due);search(k+1,f+1,s+o.priority,cost+a.cost+delay*o.penalty);used.set(o.id,used.get(o.id)-1)}};search(0,0,0,0);
 const p=optimize(i);assert.deepEqual([p.fill,p.priorityScore,p.cost],best,"case "+c)}
});
test("formula and control-character identifiers cannot reach exports",()=>{
 for(const invalid of ["=1+1","+A","-A","@A","A\tB",'"A\nB"'])assert.throws(()=>make([o(invalid,"X",1)],[],[]),/identifier/i);
 assert.throws(()=>make([o("A","X",1)],[l("L","X","=1+1",1)],[lane("A","W")]),/identifier/i);
});
test("two known receipt dates fulfill without premature availability",()=>{const i=make([o("A","X",4,3,"2026-12-29"),o("B","X",4,3,"2026-12-30")],[l("L1","X","W",5),l("L2","X","W",3,"2026-12-30")],[lane("A","W"),lane("B","W")]);const p=optimize(i);assert.equal(p.fill,8);assert.equal(p.onTime,8);assert.equal(p.lateUnitDays,0)});
