import test from "node:test";
import assert from "node:assert/strict";
import {readWorkspaceJson, WorkspaceReadError} from "../src/lib/workspaceRead.mjs";
import {workspaceReadMessage} from "../src/lib/workspaceReadMessage.mjs";

const url="https://fixture.invalid/read";
for (const status of [401,403,503,504,429,404]) test(`HTTP ${status} preserves status, does not retry or expose body`, async()=>{
 let calls=0;
 const mock=async(_url,init)=>{calls++;assert.equal(init.method,"GET");assert.equal(init.cache,"no-store");assert.equal(init.headers.get("Authorization"),"Bearer fixture-token");return new Response("fixture confidential body",{status});};
 await assert.rejects(()=>readWorkspaceJson(url,"fixture-token",{fetchImpl:mock}),error=>{
   assert.ok(error instanceof WorkspaceReadError);assert.equal(error.status,status);
   const message=workspaceReadMessage(error);assert.doesNotMatch(message,/fixture confidential|fixture-token/);
   if(status===401||status===403)assert.match(message,/rejected|denied/);
   else {assert.match(message,/unknown/);assert.doesNotMatch(message,/denied|rejected/);}
   return true;
 });assert.equal(calls,1);
});
test("timeout aborts one GET and manual retry resolves verified contents",async()=>{
 let calls=0;
 const mock=(_url,init)=>{calls++;return new Promise((_resolve,reject)=>init.signal.addEventListener("abort",()=>reject(new Error("aborted")),{once:true}));};
 await assert.rejects(()=>readWorkspaceJson(url,null,{timeoutMs:10,fetchImpl:mock}),e=>e.kind==="timeout"&&/unknown/.test(workspaceReadMessage(e)));
 assert.equal(calls,1);
 const result=await readWorkspaceJson(url,null,{fetchImpl:async(_url,init)=>{calls++;assert.equal(init.method,"GET");return Response.json({sources:[]});},accept:v=>Array.isArray(v.sources)});
 assert.deepEqual(result,{sources:[]});assert.equal(calls,2);
});
test("HTTP 200 invalid shape and network failure cannot imply empty or authorized",async()=>{
 await assert.rejects(()=>readWorkspaceJson(url,null,{fetchImpl:async()=>Response.json({unexpected:true}),accept:v=>Array.isArray(v.sources)}),e=>e.kind==="invalid");
 await assert.rejects(()=>readWorkspaceJson(url,null,{fetchImpl:async()=>{throw Error("private error body")}}),e=>e.kind==="unavailable"&&/unknown/.test(workspaceReadMessage(e)));
});

test("owner action fence rejects account switch during token retrieval and wrong-token owner",async()=>{
  const {ownerBoundToken}=await import("../src/lib/ownerBoundToken.mjs");
  const jwt=owner=>["header",Buffer.from(JSON.stringify({sub:owner})).toString("base64url"),"signature"].join(".");
  let current="owner-a",resolveToken;
  const pending=ownerBoundToken("owner-a",()=>current==="owner-a",()=>new Promise(resolve=>{resolveToken=resolve}));
  current="owner-b";resolveToken(jwt("owner-b"));
  assert.equal(await pending,null);
  await assert.rejects(()=>ownerBoundToken("owner-b",()=>current==="owner-b",async()=>jwt("owner-a")),/session changed/);
  await assert.rejects(()=>ownerBoundToken("owner-b",()=>current==="owner-b",async()=>null),/session changed/);
  assert.equal(await ownerBoundToken("owner-b",()=>current==="owner-b",async()=>jwt("owner-b")),jwt("owner-b"));
});

test("owner-bound reads never send delayed foreign tokens or return stale responses to the cache",async()=>{
  const {ownerBoundRead,verifiedConnectionKey}=await import("../src/lib/ownerBoundToken.mjs");
  const jwt=(sub,sid)=>["header",Buffer.from(JSON.stringify({sub,sid})).toString("base64url"),"signature"].join(".");
  let current="owner-a", resolveToken,resolveRead,calls=0,received;
  const read=token=>{calls++;received=token;return Promise.resolve(["fixture"]);};
  const pending=ownerBoundRead("owner-a",()=>current==="owner-a",()=>new Promise(resolve=>{resolveToken=resolve}),read,undefined,"old-session");
  current="owner-b";resolveToken(jwt("owner-b","new-session"));
  await assert.rejects(pending,e=>e.name==="AbortError");assert.equal(calls,0);
  await assert.rejects(()=>ownerBoundRead("owner-b",()=>true,async()=>jwt("owner-a","old-session"),read,undefined,"new-session"),/session changed/);
  await assert.rejects(()=>ownerBoundRead("owner-b",()=>true,async()=>jwt("owner-b","old-session"),read,undefined,"new-session"),/session changed/);
  assert.equal(calls,0);
  assert.deepEqual(await ownerBoundRead("owner-b",()=>true,async()=>jwt("owner-b","new-session"),read,undefined,"new-session"),["fixture"]);
  assert.equal(received,jwt("owner-b","new-session"));assert.equal(calls,1);
  let release;const networkStarted=new Promise(resolve=>{release=resolve});
  const responsePending=ownerBoundRead("owner-b",()=>current==="owner-b",async()=>jwt("owner-b","new-session"),()=>{release();return new Promise(resolve=>{resolveRead=resolve});},undefined,"new-session");
  await networkStarted;current="owner-a";resolveRead(["private fixture"]);
  await assert.rejects(responsePending,e=>e.name==="AbortError");
  const controller=new AbortController();controller.abort();
  await assert.rejects(()=>ownerBoundRead("owner-a",()=>true,async()=>jwt("owner-a","old-session"),read,controller.signal,"old-session"),e=>e.name==="AbortError");
  assert.equal(calls,1);
  assert.notDeepEqual(verifiedConnectionKey("owner-a","old-session"),verifiedConnectionKey("owner-a","new-session"));
  assert.notDeepEqual(verifiedConnectionKey("owner-a","old-session"),["connections","owner-a"]);
});
