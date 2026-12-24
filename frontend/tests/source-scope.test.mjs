import test from "node:test";
import assert from "node:assert/strict";
import {createSourceScopeFence,sourceScopeKey} from "../src/lib/source-scope.ts";
function deferred(){let resolve,reject;const promise=new Promise((res,rej)=>{resolve=res;reject=rej;});return {promise,resolve,reject};}
test("late token from old identity cannot initiate a subsequent network action",async()=>{
  const fence=createSourceScopeFence();fence.open();const ticket=fence.ticket();
  const token=deferred();let sends=0;
  const flow=(async()=>{await fence.run(ticket,()=>token.promise);return fence.run(ticket,async()=>{sends++;});})();
  fence.close();fence.open();token.resolve("synthetic-token");
  await assert.rejects(flow,/workspace changed/);assert.equal(sends,0);
});
test("late result/error after owner or workspace change cannot update new mount",async()=>{
  const old=createSourceScopeFence();old.open();const ticket=old.ticket();const result=deferred();
  let currentState={connection:"",tables:[],notice:null,capture:null};
  const stale=old.run(ticket,()=>result.promise).then(value=>{if(old.current(ticket))currentState=value;},error=>{if(old.current(ticket))currentState.notice=String(error);});
  old.close();
  const next=createSourceScopeFence();next.open();const nextTicket=next.ticket();
  result.resolve({connection:"private-old",tables:["old"],notice:"old",capture:"old"});
  await stale;assert.deepEqual(currentState,{connection:"",tables:[],notice:null,capture:null});
  assert.equal(old.current(ticket),false);assert.equal(next.current(nextTicket),true);
  assert.notEqual(sourceScopeKey("owner-a","workspace-a"),sourceScopeKey("owner-b","workspace-a"));
  assert.notEqual(sourceScopeKey("owner-a","workspace-a"),sourceScopeKey("owner-a","workspace-b"));
});
