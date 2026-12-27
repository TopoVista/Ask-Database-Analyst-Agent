import test from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
import { readFileSync } from "node:fs";
const load = async (file) => {
 const text = readFileSync(new URL(file, import.meta.url), "utf8");
 const js = ts.transpileModule(text, {compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}}).outputText;
 return import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
};
const { parse, optimize, verify, SAMPLE } = await load("../src/lib/planner/engine.ts");
const {validDate,buildFollowups,changeFollowup,monthCells,shiftMonth,exportFollowups} = await load("../src/lib/planner/schedule.ts");
test("draft timeline is tied to actual verified sample, not fabricated inventory",()=>{
 const input=parse(SAMPLE), plan=optimize(input);
 const before=JSON.stringify(plan), tasks=buildFollowups(input,plan,"2026-12-30");
 assert.equal(tasks.length,6); assert.equal(tasks.filter(t=>t.kind==="exception").length,1);
 assert.equal(tasks.find(t=>t.kind==="exception").order,"SO-105");
 assert.equal(tasks.find(t=>t.kind==="exception").scheduled,"2026-12-30");
 for(const task of tasks.filter(t=>t.kind==="delivery")) {
  const rows=plan.rows.filter(r=>r.order===task.order);
  assert.match(task.evidence,new RegExp(rows.reduce((s,r)=>s+r.qty,0)+" allocated"));
  assert.equal(task.scheduled,new Date(Math.max(...rows.map(r=>r.arrival))*86400000).toISOString().slice(0,10));
 }
 assert.equal(JSON.stringify(plan),before); verify(input,plan);
});
test("followup edits affect reminders only; invalid date does not change state",()=>{
 const input=parse(SAMPLE), plan=optimize(input), tasks=buildFollowups(input,plan,"2026-12-30");
 const task=tasks[0], edited=changeFollowup(tasks,task.id,"2027-01-10");
 assert.equal(edited.find(t=>t.id===task.id).scheduled,"2027-01-10");
 assert.equal(edited.find(t=>t.id===task.id).suggested,task.suggested);
 assert.equal(tasks[0],task); assert.strictEqual(changeFollowup(tasks,task.id,"2027-02-30"),tasks);
 assert.throws(()=>buildFollowups(input,plan,"2027-02-30"),/valid review date/);
});
test("calendar uses UTC dates, Monday week starts, leap year and bounded navigation",()=>{
 assert.equal(monthCells("2024-02").filter(Boolean).length,29);
 assert.equal(monthCells("2024-02").findIndex(Boolean),3);
 assert.equal(monthCells("2026-12").filter(Boolean).length,31);
 assert.equal(monthCells("2026-12").length%7,0);
 assert.equal(shiftMonth("2026-12",1),"2027-01");assert.equal(shiftMonth("2027-01",-1),"2026-12");
 assert.equal(shiftMonth("0001-01",-1),"0001-01");assert.equal(shiftMonth("9999-12",1),"9999-12");
 assert.equal(validDate("2025-02-29"),false);assert.equal(validDate("2024-02-29"),true);
});
test("one draft exception for completely unfilled order; verify only actual allocated orders",()=>{
 const orders=SAMPLE.orders.replace(",L-SEAL,2",",,0");
 const input=parse({...SAMPLE,orders,stock:SAMPLE.stock.split("\n")[0]});
 const result=optimize(input), tasks=buildFollowups(input,result,"2026-12-30");
 assert.equal(result.fill,0); assert.equal(tasks.length,5);
 assert.ok(tasks.every(task=>task.kind==="exception"));
});
test("ICS is manually importable, tentative, all-day and synthetic labelled",()=>{
 const input=parse(SAMPLE), plan=optimize(input), tasks=buildFollowups(input,plan,"2026-12-30");
 const ics=exportFollowups(tasks,true,new Date("2026-12-27T01:02:03Z"));
 assert.equal((ics.match(/BEGIN:VEVENT/g)||[]).length,6);
 assert.equal((ics.match(/STATUS:TENTATIVE/g)||[]).length,6);
 assert.match(ics,/DTSTART;VALUE=DATE:20261230/);assert.match(ics,/DTSTAMP:20261227T010203Z/);
 assert.match(ics,/SUMMARY:SYNTHETIC:/);assert.match(ics,/TRANSP:TRANSPARENT/);
 assert.equal(ics.split("\r\n").every(line=>Buffer.byteLength(line)<=75),true);
 assert.equal(new Set([...ics.matchAll(/^UID:(.+)$/gm)].map(x=>x[1])).size,tasks.length);
 assert.doesNotMatch(ics,/ATTENDEE|ORGANIZER|METHOD:REQUEST/);
});
