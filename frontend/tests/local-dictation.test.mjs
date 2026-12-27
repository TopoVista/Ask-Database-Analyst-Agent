import test from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
import {readFileSync} from "node:fs";
const source=readFileSync(new URL("../src/lib/localDictation.ts",import.meta.url),"utf8");
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}}).outputText;
const {createLocalDictation,DICTATION_LIMIT_MS}=await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
function mock(available="available",local=true) {
 const instances=[],checks=[],timers=new Map(),status=[],drafts=[];let count=0;
 class Browser {
  constructor(){if(local)this.processLocally=false;this.starts=0;this.stops=0;this.aborts=0;instances.push(this)}
  static async available(opts){checks.push(opts);return available}
  start(){this.starts++} stop(){this.stops++} abort(){this.aborts++}
 }
 const controller=createLocalDictation((s,d)=>status.push([s,d]),t=>drafts.push(t),()=>Browser,{set:(fn,ms)=>{timers.set(++count,{fn,ms});return count},clear:id=>timers.delete(id)});
 const fire=ms=>{const timer=[...timers].find(x=>x[1].ms===ms);assert.ok(timer);timers.delete(timer[0]);timer[1].fn()};
 return{controller,checks,instances,status,drafts,timers,fire};
}
test("start is explicit; no audio before click or language check; final result only",async()=>{
 const m=mock();assert.equal(m.instances.length,0);await m.controller.start();
 assert.deepEqual(m.checks,[{langs:["en-US"],processLocally:true,quality:"dictation"}]);
 const r=m.instances[0];assert.equal(r.processLocally,true);assert.equal(r.starts,1);assert.equal(r.interimResults,false);
 r.onresult({results:[{isFinal:false,0:{transcript:"discard"}},{isFinal:true,0:{transcript:"final text"}}]});
 assert.deepEqual(m.drafts,[]);r.onend();assert.deepEqual(m.drafts,["final text"]);assert.equal(m.timers.size,0);
});
test("no missing pack, legacy fallback, or local-mode-less recognition can start",async()=>{
 for(const availability of ["downloadable","downloading","unavailable"]){const m=mock(availability);await m.controller.start();assert.equal(m.instances.length,0);assert.equal(m.status.at(-1)[0],"unavailable")}
 const m=mock("available",false);await m.controller.start();assert.equal(m.instances[0].starts,0);assert.equal(m.status.at(-1)[0],"unavailable");
 const s=[];const c=createLocalDictation((v)=>s.push(v),()=>assert.fail(),()=>undefined);await c.start();assert.deepEqual(s,["unavailable"]);
});
test("30s limit stops listening; missing end callback aborts after bounded grace",async()=>{
 const m=mock();await m.controller.start();const r=m.instances[0];
 m.fire(DICTATION_LIMIT_MS);assert.equal(r.stops,1);assert.equal(m.status.at(-1)[0],"stopping");
 m.fire(1000);assert.equal(r.aborts,1);assert.equal(m.status.at(-1)[0],"idle");assert.equal(m.timers.size,0);
});
test("cancel, error and stale callbacks cannot submit text",async()=>{
 const m=mock();await m.controller.start();const r=m.instances[0];const late=r.onend;
 r.onresult({results:[{isFinal:true,0:{transcript:"private draft"}}]});m.controller.cancel();late();assert.equal(r.aborts,1);assert.deepEqual(m.drafts,[]);
 await m.controller.start();const next=m.instances[1];next.onerror();assert.equal(next.aborts,1);assert.equal(m.status.at(-1)[0],"error");assert.deepEqual(m.drafts,[]);
});
test("double clicks cannot start twice; availability after cancellation is inert",async()=>{
 const m=mock();await Promise.all([m.controller.start(),m.controller.start()]);assert.equal(m.instances.length,1);m.controller.cancel(true);
 let resolve;let count=0;
 class Slow {constructor(){count++} static available(){return new Promise(r=>resolve=r)}}
 const controller=createLocalDictation(()=>{},()=>assert.fail(),()=>Slow);
 const pending=controller.start();controller.cancel(true);resolve("available");await pending;assert.equal(count,0);
});
