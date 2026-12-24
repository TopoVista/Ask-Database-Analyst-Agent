import test from "node:test";
import assert from "node:assert/strict";
import { beginCaptureRequest, markCaptureTerminal, readCaptureRequest, recordCaptureJob } from "../src/lib/durable-capture-request.ts";
const req1="00000000-0000-4000-8000-000000000001", req2="00000000-0000-4000-8000-000000000002", job="00000000-0000-4000-8000-000000000003";
const scope={userId:"fixture-owner", workspaceId:"workspace-1", sourceId:"source-1"};
function fixture(){const data=new Map();return {data,getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};}
test("off or unknown capability refuses new durable capture, no stored request",()=>{
  const store=fixture();
  assert.throws(()=>beginCaptureRequest(store,scope,false,()=>req1),/unavailable/);
  assert.equal(store.data.size,0);
});
test("uncertain first acceptance persists the ID before sending; a reload retries it even after disable",()=>{
  const store=fixture();
  const first=beginCaptureRequest(store,scope,true,()=>req1);
  assert.deepEqual(first,{requestId:req1});
  const reload=beginCaptureRequest(store,scope,false,()=>{throw new Error("must not allocate new ID")});
  assert.deepEqual(reload,first);
  assert.deepEqual(recordCaptureJob(store,scope,req1,job),{requestId:req1,jobId:job});
  assert.deepEqual(beginCaptureRequest(store,scope,true,()=>req2),{requestId:req1,jobId:job});
  assert.deepEqual(markCaptureTerminal(store,scope,req1,job,"RUNNING"),{requestId:req1,jobId:job});
  assert.deepEqual(markCaptureTerminal(store,scope,req1,job,"SUCCEEDED"),{requestId:req1,jobId:job,terminal:true});
  assert.throws(()=>beginCaptureRequest(store,scope,false,()=>req2),/unavailable/);
  assert.deepEqual(beginCaptureRequest(store,scope,true,()=>req2),{requestId:req2});
});
test("job identity mismatch, storage failure, malformed data and other scopes do not admit unsafe retry",()=>{
  const store=fixture();beginCaptureRequest(store,scope,true,()=>req1);
  assert.throws(()=>recordCaptureJob(store,scope,req2,job),/identity/);
  recordCaptureJob(store,scope,req1,job);
  assert.deepEqual(markCaptureTerminal(store,scope,req2,job,"FAILED"),{requestId:req1,jobId:job});
  assert.equal(readCaptureRequest(store,{...scope,userId:"another-user"}),null);
  assert.equal(readCaptureRequest(store,{...scope,workspaceId:"another-workspace"}),null);
  assert.equal(readCaptureRequest(store,{...scope,sourceId:"another-source"}),null);
  assert.deepEqual(JSON.parse([...store.data.values()][0]),{requestId:req1,jobId:job});
  assert.throws(()=>beginCaptureRequest({getItem:()=>null,setItem:()=>{throw Error("blocked");}},scope,true,()=>req1),/blocked/);
  assert.throws(()=>beginCaptureRequest({getItem:()=>"{bad",setItem:()=>{}},scope,true,()=>req1),SyntaxError);
});

const { reconcileCaptureRequest } = await import("../src/lib/durable-capture-request.ts");
const job2="00000000-0000-4000-8000-000000000004";
test("missing local record reconciles authoritative history read-only before intentional new capture",()=>{
  const store=fixture(), latest={request_id:req1,job_id:job,status:"SUCCEEDED"};
  const recovered=reconcileCaptureRequest(store,scope,latest,false,()=>{throw Error("must not allocate");});
  assert.deepEqual(recovered,{requestId:req1,jobId:job});
  markCaptureTerminal(store,scope,req1,job,"SUCCEEDED");
  const fresh=reconcileCaptureRequest(store,scope,latest,true,()=>req2);
  assert.deepEqual(fresh,{requestId:req2,previousJobId:job});
  assert.deepEqual(reconcileCaptureRequest(store,scope,latest,true,()=>{throw Error("retry must reuse");}),fresh);
  assert.deepEqual(reconcileCaptureRequest(store,scope,{request_id:req2,job_id:job2,status:"QUEUED"},false,()=>req1),{...fresh,jobId:job2});
});
test("different authoritative job wins over unresolved stale tab record, never silently starts another history",()=>{
  const store=fixture();
  beginCaptureRequest(store,scope,true,()=>req1);
  const observed=reconcileCaptureRequest(store,scope,{request_id:req2,job_id:job2,status:"RUNNING"},true,()=>{throw Error("must not allocate");});
  assert.deepEqual(observed,{requestId:req2,jobId:job2});
  assert.throws(()=>reconcileCaptureRequest(store,scope,null,true,()=>req1),/could not be reconciled/);
});

const { validateCaptureStatus }=await import("../src/lib/durable-capture-request.ts");
test("wrong job, source or unknown status never becomes terminal",()=>{
  const source="source-a";
  const accepted={source_id:source,job_id:job,status:"SUCCEEDED"};
  assert.equal(validateCaptureStatus(accepted,source,job),accepted);
  for(const candidate of [
    {...accepted,source_id:"source-b"},
    {...accepted,job_id:job2},
    {...accepted,status:"SUCCESS"},
    {...accepted,status:"TERMINAL"},
  ]) assert.throws(()=>validateCaptureStatus(candidate,source,job),/identity or status/);
  const store=fixture();beginCaptureRequest(store,scope,true,()=>req1);recordCaptureJob(store,scope,req1,job);
  const wrong={...accepted,job_id:job2};
  assert.throws(()=>{const verified=validateCaptureStatus(wrong,source,job);markCaptureTerminal(store,scope,req1,job,verified.status);});
  assert.deepEqual(readCaptureRequest(store,scope),{requestId:req1,jobId:job});
});
test("explicit none is persisted for first request and reused; no stale baseline if history disappeared",()=>{
  const store=fixture(),first=reconcileCaptureRequest(store,scope,null,true,()=>req1);
  assert.deepEqual(first,{requestId:req1,previousJobId:null});
  assert.deepEqual(reconcileCaptureRequest(store,scope,null,true,()=>req2),first);
  recordCaptureJob(store,scope,req1,job);
  markCaptureTerminal(store,scope,req1,job,"SUCCEEDED");
  const second=reconcileCaptureRequest(store,scope,{request_id:req1,job_id:job,status:"SUCCEEDED"},true,()=>req2);
  assert.deepEqual(second,{requestId:req2,previousJobId:job});
  assert.throws(()=>reconcileCaptureRequest(store,scope,null,true,()=>req1),/could not be reconciled/);
});

const { validateCaptureRecovery }=await import("../src/lib/durable-capture-request.ts");
test("only explicit own null or own plain string identity record confirms recovery",()=>{
  const valid={request_id:req1,job_id:job,status:"SUCCEEDED"};
  assert.deepEqual(validateCaptureRecovery({latest:null}),{latest:null});
  assert.deepEqual(validateCaptureRecovery({latest:valid}),{latest:valid});
  for(const envelope of [undefined,null,false,0,"",[],{},Object.create({latest:null}),{latest:undefined},{latest:false},{latest:0},{latest:""},{latest:[]},{latest:{}},{latest:Object.create(valid)},{latest:{...valid,request_id:[req1]}},{latest:{...valid,job_id:[job]}},{latest:{...valid,status:["SUCCEEDED"]}},{latest:{...valid,status:"SUCCESS"}},{latest:{...valid,request_id:new String(req1)}},{latest:{...valid,job_id:"not-a-uuid"}}]){
    assert.throws(()=>validateCaptureRecovery(envelope),/Server recovery/);
  }
});
test("malformed direct recovery values cannot allocate an ID, persist, or touch an existing request",()=>{
  const valid={request_id:req1,job_id:job,status:"RUNNING"};
  const malformed=[undefined,false,0,"",[],{},Object.create(valid),{...valid,request_id:[req1]},{...valid,job_id:[job]},{...valid,status:["RUNNING"]},{...valid,status:"SUCCESS"}];
  for(const candidate of malformed){
    for(const populated of [false,true]){
      const store=fixture();let allocations=0;
      if(populated)reconcileCaptureRequest(store,scope,valid,false,()=>{throw Error("must not allocate")});
      const before=[...store.data];
      assert.throws(()=>reconcileCaptureRequest(store,scope,candidate,true,()=>{allocations++;return req2}),/Server recovery identity/);
      assert.equal(allocations,0);assert.deepEqual([...store.data],before);
    }
  }
});
test("capture POST and poll refuse non-string UUIDs, status and inherited identity without modifying storage",()=>{
  const accepted={source_id:scope.sourceId,job_id:job,status:"SUCCEEDED"};
  for(const candidate of [null,[],{},Object.create(accepted),{...accepted,source_id:[scope.sourceId]},{...accepted,job_id:[job]},{...accepted,job_id:new String(job)},{...accepted,status:["SUCCEEDED"]}]){
    assert.throws(()=>validateCaptureStatus(candidate,scope.sourceId),/identity or status/);
    assert.throws(()=>validateCaptureStatus(candidate,scope.sourceId,job),/identity or status/);
  }
  const store=fixture();assert.throws(()=>beginCaptureRequest(store,scope,true,()=>[req1]),/identity/);assert.equal(store.data.size,0);
  assert.throws(()=>beginCaptureRequest(store,scope,true,()=>req1,[job]),/identity/);assert.equal(store.data.size,0);
  const original=reconcileCaptureRequest(store,scope,null,true,()=>req1);
  assert.throws(()=>recordCaptureJob(store,scope,req1,[job]),/identity/);
  assert.deepEqual(readCaptureRequest(store,scope),original);
});
