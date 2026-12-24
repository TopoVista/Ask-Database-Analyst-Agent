/* Test-only DOM fixture; no network or provider. Supply a separately installed jsdom via JSDOM_PACKAGE. */
const {JSDOM}=require(process.env.JSDOM_PACKAGE||"jsdom");
const React=require("react");
const {act}=React;
const ts=require("typescript");
const fs=require("node:fs");
const assert=require("node:assert/strict");
const path=require("node:path");
const {webcrypto}=require("node:crypto");
const dom=new JSDOM("<!doctype html><div id='root'></div>",{url:"http://localhost"});
Object.assign(global,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
Object.defineProperty(global,"navigator",{value:dom.window.navigator,configurable:true});
const {createRoot}=require("react-dom/client");
Object.defineProperty(navigator,"locks",{value:{request:async(_key,fn)=>fn()}});
if(!global.crypto)Object.defineProperty(global,"crypto",{value:webcrypto});
let user="first-owner", workspace="workspace-a";
let pendingResolve,createResolve,captureResolve,captureReject,latestReply=null,statusReply=null;let requests=[];
const api={
  discoverPostgresTables: async (input)=>{requests.push(input);return new Promise(resolve=>{pendingResolve=resolve;});},
  createPostgresSource:async(input)=>{requests.push(input);return new Promise(resolve=>{createResolve=resolve;});},
  listConnections:async()=>[],getReplayWorkspace:async()=>{},listMetricSources:async()=>{},getPostgresCapture:async()=>statusReply,getLatestDurableCapture:async()=>latestReply,capturePostgresSource:async(sourceId,workspaceId,token,requestId,previousJobId)=>{requests.push({sourceId,workspace_id:workspaceId,requestId,previousJobId});return new Promise((resolve,reject)=>{captureResolve=resolve;captureReject=reject;});},downloadLocalSnapshotBackup:async()=>{},
};
let sourceData={sources:[{id:"legacy-source",name:"Synthetic legacy source",source_type:"postgresql",capture_status:"ready",tables:[],version_count:0,durable_small_store:false}],small_durable_capture:{operator_enabled:false,workspace_owner:true}};
function useQuery({queryKey,queryFn,enabled=true}){
  if(queryKey[1]==="replay-workspace")return {data:{workspace_id:workspace,options:{dataset_versions:[]}},isError:false};
  if(queryKey[0]==="connections")return {data:[{id:"connection-"+user,db_type:"postgresql",name:"connection-"+user,host:"fixture.local"}],isError:false};
  if(queryKey[1]==="sources")return {data: sourceData,isError:false,isLoading:false};
  if(queryKey[1]==="capture"){
    const [state,setState]=React.useState({data:undefined,error:null,isError:false});
    const refetch=async()=>{try{const data=await queryFn();setState({data,error:null,isError:false});}catch(error){setState({data:undefined,error,isError:true});}};
    React.useEffect(()=>{if(enabled)void refetch();},[queryKey.at(-1),enabled]);
    return {...state,refetch};
  }
  return {data:undefined,error:null};
}
const queryClient={invalidateQueries:()=>Promise.resolve()};
function useMutation(config){
  const [pending,setPending]=React.useState(false);
  return {isPending:pending,mutate:variables=>{
    setPending(true);
    void (async()=>{try{const data=await config.mutationFn(variables);await config.onSuccess?.(data,variables);}
    catch(error){await config.onError?.(error,variables);}
    finally{setPending(false);}})();
  }};
}
const primitive=tag=>({children,...props})=>React.createElement(tag,props,children);
const primitives={Badge:primitive("span"),Button:primitive("button"),Card:primitive("div"),CardContent:primitive("div"),CardDescription:primitive("p"),CardHeader:primitive("div"),CardTitle:primitive("h2")};
const cache=new Map();
function evaluate(file){
  if(cache.has(file))return cache.get(file).exports;
  const mod={exports:{}};cache.set(file,mod);
  const source=ts.transpileModule(fs.readFileSync(file,"utf8"),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,target:ts.ScriptTarget.ES2020}}).outputText;
  new Function("require","module","exports",source)(name=>{
    if(name==="@/hooks/useOptionalAuth")return {useOptionalAuth:()=>({getToken:async()=>user+"-token",isLoaded:true,userId:user})};
    if(name==="@tanstack/react-query")return {useQuery,useMutation,useQueryClient:()=>queryClient};
    if(name==="@/lib/api")return api;
    if(name.startsWith("@/components/ui/"))return primitives;
    if(name==="lucide-react")return new Proxy({}, {get:()=>primitive("i")});
    if(name.startsWith("@/lib/"))return evaluate(path.resolve("src",name.slice(2)+".ts"));
    return require(name);
  },mod,mod.exports);
  return mod.exports;
}
const Page=evaluate(path.resolve("src/app/(dashboard)/sources/page.tsx")).default;
async function run(){
 const root=createRoot(document.getElementById("root"));
 const render=()=>act(async()=>root.render(React.createElement(Page)));
 const select=()=>document.querySelector("select");
 const click=label=>[...document.querySelectorAll("button")].find(b=>b.textContent.includes(label)).click();
 const choose=async()=>act(async()=>{select().value="connection-"+user;select().dispatchEvent(new dom.window.Event("change",{bubbles:true}));});
 await render();await choose();await act(async()=>click("Discover tables"));
 assert.equal(requests.length,1);assert.equal(requests[0].workspace_id,"workspace-a");
 const oldResolve=pendingResolve;
 user="second-owner";workspace="workspace-b";await render();
 assert.equal(select().value,"");assert.ok(!document.body.textContent.includes("connection-first-owner"));
 await act(async()=>oldResolve({tables:[{schema:"private_old",table:"old_table",capture_supported:true,columns:[],primary_key:[]}]}));
 assert.ok(!document.body.textContent.includes("private_old"));assert.ok(!document.body.textContent.includes("No tables were selected"));
 await choose();await act(async()=>click("Discover tables"));
 assert.equal(requests[1].workspace_id,"workspace-b");
 await act(async()=>pendingResolve({tables:[{schema:"public",table:"new_table",capture_supported:true,columns:[],primary_key:[]}]}));
 assert.ok(document.body.textContent.includes("public.new_table"));
 assert.ok(document.body.textContent.includes("operator has not enabled"));
 // Enter registration state and send a synthetic registration before switching.
 const input=[...document.querySelectorAll("input")].find(node=>node.placeholder==="Production orders");
 const setValue=Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype,"value").set;
 await act(async()=>{setValue.call(input,"private-old-form");input.dispatchEvent(new dom.window.Event("input",{bubbles:true}));});
 const tableCheckbox=[...document.querySelectorAll("input[type=checkbox]")].find(node=>node.parentElement.textContent.includes("public.new_table"));
 await act(async()=>tableCheckbox.click());
 const register=[...document.querySelectorAll("button")].find(b=>b.textContent.includes("Register source"));
 assert.equal(register.disabled,false);
 await act(async()=>register.click());assert.equal(requests.at(-1).name,"private-old-form");
 workspace="workspace-c";await render();
 assert.equal(select().value,"");assert.ok(!document.body.textContent.includes("public.new_table"));assert.ok(!document.body.textContent.includes("No tables were selected"));
 await act(async()=>createResolve({source_id:"old-source",status:"ready"}));
 assert.ok(!document.body.textContent.includes("Data source registered"));
 // Legacy capture response from the old workspace must also be invisible.
 await act(async()=>click("Capture now"));assert.equal(requests.at(-1).workspace_id,"workspace-c");
 const oldCapture=captureResolve;
 workspace="workspace-d";await render();
 await act(async()=>oldCapture({source_id:"legacy-source",job_id:"old-job",status:"QUEUED"}));
 assert.ok(!document.body.textContent.includes("Capture accepted"));
 await act(async()=>click("Capture now"));
 workspace="workspace-e";await render();
 await act(async()=>captureReject(Error("private-old-error")));
 assert.ok(!document.body.textContent.includes("private-old-error"));

 // The real capture-query function must reject mismatched identity before
 // any terminal display or persistence, even if recovery reports SUCCEEDED.
 const source="00000000-0000-4000-8000-000000000111",job="00000000-0000-4000-8000-000000000112",request="00000000-0000-4000-8000-000000000113";
 workspace="workspace-f";
 sourceData={sources:[{id:source,name:"Synthetic durable source",source_type:"postgresql",capture_status:"ready",tables:[],version_count:0,durable_small_store:true}],small_durable_capture:{operator_enabled:true,workspace_owner:true}};
 latestReply={latest:{request_id:request,job_id:job,status:"SUCCEEDED"}};
 statusReply={source_id:source,job_id:"00000000-0000-4000-8000-000000000999",status:"SUCCEEDED",error:null,result:{dataset_version_id:"wrong-version"}};
 await render();
 await act(async()=>click("Start or recover capture"));
 assert.ok(document.body.textContent.includes("Capture response identity or status is invalid"));
 assert.ok(!document.body.textContent.includes("wrong-version"));
 assert.ok(!document.body.textContent.includes("Start new capture"));
 const stored=JSON.parse(window.localStorage.getItem("metrictrace.capture.v1:"+JSON.stringify([user,workspace,source])));
 assert.equal(stored.jobId,job);assert.equal(stored.terminal,undefined);
 statusReply={source_id:source,job_id:job,status:"SUCCEEDED",error:null,result:{dataset_version_id:"right-version"}};
 await act(async()=>click("Refresh status"));
 assert.ok(document.body.textContent.includes("right-version"));
 assert.ok(document.body.textContent.includes("Start new capture"));
 await act(async()=>click("Start new capture"));
 assert.equal(requests.at(-1).previousJobId,job);
 assert.notEqual(requests.at(-1).requestId,request);
 // Verify the actual API adapter, including a 204, never turns an invalid
 // envelope into a successful recovery response. All HTTP is synthetic.
 const actualApi=evaluate(path.resolve("src/lib/api.ts"));
 const originalFetch=global.fetch;
 const validLatest={request_id:request,job_id:job,status:"QUEUED"};
 const badEnvelopes=[undefined,null,false,0,"",[],{},Object.create({latest:null}),{latest:undefined},{latest:false},{latest:0},{latest:""},{latest:[]},{latest:{}},{latest:{...validLatest,request_id:[request]}},{latest:{...validLatest,job_id:[job]}},{latest:{...validLatest,status:["QUEUED"]}},{latest:{...validLatest,status:"SUCCESS"}}];
 try {
   for(const invalid of badEnvelopes){
     global.fetch=async(_url,init)=>{
       assert.equal(init.cache,"no-store");assert.ok(!init.method || init.method==="GET");
       return invalid===undefined?new Response(null,{status:204}):new Response(JSON.stringify(invalid),{status:200});
     };
     await assert.rejects(actualApi.getLatestDurableCapture(source,"workspace-test"),/Server recovery/);
   }
   for(const valid of [{latest:null},{latest:validLatest}]){
     global.fetch=async()=>new Response(JSON.stringify(valid),{status:200});
     assert.deepEqual(await actualApi.getLatestDurableCapture(source,"workspace-test"),valid);
   }
 } finally {global.fetch=originalFetch;}
 await act(async()=>captureReject(Error("synthetic-pending")));
 // Mount each malformed reply in a fresh owner/source scope. No ID may
 // enter storage, and no capture mutation may dispatch.
 for(const [i,invalid] of badEnvelopes.entries()){
   workspace="malformed-recovery-"+i;latestReply=invalid;
   const before=requests.length,storageKey="metrictrace.capture.v1:"+JSON.stringify([user,workspace,source]);
   await render();await act(async()=>click("Start or recover capture"));
   assert.equal(requests.length,before,`unexpected capture POST for malformed reply ${i}`);
   assert.equal(window.localStorage.getItem(storageKey),null,`unexpected recovery storage for malformed reply ${i}`);
   assert.ok(document.body.textContent.includes("No new capture was sent"));
 }
 // Explicit null starts exactly one request. A malformed acceptance cannot
 // acquire a job ID or become terminal; a retry must reuse the original ID.
 workspace="explicit-empty";latestReply={latest:null};
 await render();const startIndex=requests.length;await act(async()=>click("Start or recover capture"));
 assert.equal(requests.length,startIndex+1);const first=requests.at(-1);
 assert.equal(first.previousJobId,null);
 const storageKey="metrictrace.capture.v1:"+JSON.stringify([user,workspace,source]);
 await act(async()=>captureResolve({source_id:source,job_id:[job],status:"SUCCEEDED"}));
 assert.deepEqual(JSON.parse(window.localStorage.getItem(storageKey)),{requestId:first.requestId,previousJobId:null});
 assert.ok(!document.body.textContent.includes("Capture accepted by"));
 assert.ok(!document.body.textContent.includes("Start new capture"));
 await act(async()=>click("Recover request"));
 assert.equal(requests.length,startIndex+2);assert.equal(requests.at(-1).requestId,first.requestId);
 statusReply={source_id:source,job_id:job,status:"QUEUED",error:null,result:null};
 await act(async()=>captureResolve({source_id:source,job_id:job,status:"QUEUED"}));
 assert.deepEqual(JSON.parse(window.localStorage.getItem(storageKey)),{requestId:first.requestId,previousJobId:null,jobId:job});
 assert.ok(document.body.textContent.includes("Capture accepted by"));
 console.log(`Actual API mock and mounted page: ${badEnvelopes.length} malformed reply shapes refused; no storage/POST; explicit null and exact-ID retry verified.`);
 await act(async()=>root.unmount());dom.window.close();
 console.log("Actual SourcesPage DOM mount: late account discovery ignored, fresh discovery succeeds; workspace switch clears form/tables, ignores late registration success and legacy capture success/error; unavailable opt-in rendered. Mismatched job response blocked, correct terminal confirmed, exact prior job sent on intentional new capture.");
}
run().catch(e=>{console.error(e);process.exitCode=1;});
