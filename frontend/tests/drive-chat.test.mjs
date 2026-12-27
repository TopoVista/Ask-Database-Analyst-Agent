import test from "node:test";
import assert from "node:assert/strict";
import { classifyDriveChatIntent, answerDriveChat, isDriveChatEnabled } from "../src/lib/driveChat.ts";

test("Drive opt-in requires current authenticated owner; stale flag and account switch are off",()=>{
  assert.equal(isDriveChatEnabled(["gdrive"],null,"u1"),false);
  assert.equal(isDriveChatEnabled(["gdrive"],"u1","u2"),false);
  assert.equal(isDriveChatEnabled(["gdrive"],"u1",null),false);
  assert.equal(isDriveChatEnabled([],"u1","u1"),false);
  assert.equal(isDriveChatEnabled(["gdrive"],"u1","u1"),true);
});
const cases = [
  ["What files are in my Google Drive?", "list"],
  ["What are the files in my Google Drive?", "list"],
  ["Please show me Google Drive files, please.", "list"],
  ["Which files do I have in Drive?", "list"],
  ["List all files on our Drive", "list"],
  ["What's in my Drive?", "list"],
  ["Find the Q4 budget document in Google Drive", "unsupported"],
  ['Find Google Drive files named "Q4 Budget"', {kind:"search",term:"Q4 Budget"}],
  [`Please search my Drive for "John's 2026", please.`, {kind:"search",term:"John's 2026"}],
  ['Find "Sales" in my Google Drive', {kind:"search",term:"Sales"}],
  ['Find Google Drive files starting with "Budget"', {kind:"search",term:"Budget"}],
  ['Find Google Drive files named "Q4" and email them', "unsupported"],
  ['Find Google Drive files named ""', "unsupported"],
  ['Find Google Drive files named "' + 'x'.repeat(61) + '"', "unsupported"],
  ['Search my Drive for "\\secret"', "unsupported"],
  ['Find Google Drive files named "..."', "unsupported"],
  ["List my Google Drive files and email them", "unsupported"],
  ["Summarize Google Drive PDF contents", "unsupported"],
  ["What is the revenue in my Drive?", "unsupported"],
  ["Delete files from my Drive", "unsupported"],
  ["Which revenue drivers explain margin?", null],
  ["Analyze the sales table by region", null],
  ["How did Google Drive revenue grow?", null],
  ["Summarize yesterday’s SQL report", null],
];
for (const [prompt,expected] of cases) test(`intent: ${prompt}`,()=>assert.deepEqual(classifyDriveChatIntent(prompt),expected));
function createDeps({enabled=true,connected=true,token="synthetic",ok=true,items=[{name:"Budget.csv",webViewLink:"https://private.invalid"}],fail=false,disableAfterCatalog=false}={}){
  const calls=[];let isOn=enabled;
  return {calls,deps:{isEnabled:()=>isOn,getToken:async()=>{calls.push("token");return token},listPlugins:async()=>{calls.push("catalog");if(disableAfterCatalog)isOn=false;return [{id:"gdrive",connected,capabilities:["search_files"]}]},execute:async(...args)=>{calls.push(args);if(fail)throw new Error("secret");return {success:ok,plugin_id:"gdrive",action:"search_files",items}}}};
}
test("off does not query auth, catalog, or files",async()=>{const {calls,deps}=createDeps({enabled:false});assert.match(await answerDriveChat("list",deps),/off for this chat/);assert.deepEqual(calls,[])});
test("enabled unsupported content does not fetch anything",async()=>{const {calls,deps}=createDeps();assert.match(await answerDriveChat("unsupported",deps),/not file contents/);assert.deepEqual(calls,[])});
test("enabled but disconnected does not fetch files",async()=>{const {calls,deps}=createDeps({connected:false});assert.match(await answerDriveChat("list",deps),/not connected/);assert.deepEqual(calls,["token","catalog"])});
test("no auth token never accesses private files",async()=>{const {calls,deps}=createDeps({token:null});assert.match(await answerDriveChat("list",deps),/unavailable/);assert.deepEqual(calls,["token"])});
test("disabling during catalog fetch prevents file access",async()=>{const {calls,deps}=createDeps({disableAfterCatalog:true});assert.match(await answerDriveChat("list",deps),/off for this chat/);assert.deepEqual(calls,["token","catalog"])});
test("enabled listing uses only bounded existing action, literal names, no links",async()=>{const {calls,deps}=createDeps({items:Array.from({length:8},(_,i)=>({name:`File ${i+1} <tag>`,webViewLink:"https://private.invalid"}))});const answer=await answerDriveChat("list",deps);assert.deepEqual(calls,["token","catalog",["gdrive","search_files",{query:"",max_results:5},"synthetic"]]);assert.match(answer,/File 5 <tag>/);assert.doesNotMatch(answer,/File 6|private.invalid/);assert.match(answer,/not a complete inventory/);assert.match(answer,/no file contents or SQL/)});
test("provider failure is not a false empty listing or SQL result",async()=>{const {deps}=createDeps({fail:true});const answer=await answerDriveChat("list",deps);assert.match(answer,/could not return/);assert.doesNotMatch(answer,/secret|returned no/)});
test("empty successful response is bounded, not whole-drive claim",async()=>{const {deps}=createDeps({items:[]});assert.match(await answerDriveChat("list",deps),/does not prove your whole Drive is empty/)});

test("explicit filename prefix passes only the bounded literal search",async()=>{const {calls,deps}=createDeps();assert.match(await answerDriveChat({kind:"search",term:"Budget"},deps),/name prefix "Budget"/);assert.deepEqual(calls,["token","catalog",["gdrive","search_files",{query:"Budget",max_results:5},"synthetic"]])});
test("empty name match not a claim about entire Drive",async()=>{const {deps}=createDeps({items:[]});assert.match(await answerDriveChat({kind:"search",term:"Budget"},deps),/Other matching names may exist/);});
test("search still respects consent and cannot query after disabling",async()=>{const {calls,deps}=createDeps({disableAfterCatalog:true});assert.match(await answerDriveChat({kind:"search",term:"Budget"},deps),/off for this chat/);assert.deepEqual(calls,["token","catalog"])});
