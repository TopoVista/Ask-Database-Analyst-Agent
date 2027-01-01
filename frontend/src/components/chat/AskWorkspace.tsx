"use client";
import {useEffect,useLayoutEffect,useRef,useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {useQuery,useMutation} from "@tanstack/react-query";
import {ArrowRight,ShieldCheck} from "lucide-react";
import {useOptionalAuth} from "@/hooks/useOptionalAuth";
import {getReplayWorkspace,getDailyMetricInbox,submitReplay,type ReplayOptions,type DailyMetricEntry} from "@/lib/api";
import {workspaceReadMessage} from "@/lib/workspaceReadMessage.mjs";
import {matchTask,TASKS,replayReady,type TaskId,type Choice} from "@/lib/askIntent.mjs";

const EMPTY:Choice={source:"",oldVersion:"",newVersion:"",metric:"",oldDefinition:"",newDefinition:""};
const versionLabel=(v:ReplayOptions["dataset_versions"][number])=>new Date(v.captured_at).toLocaleString()+" / "+v.content_hash.slice(0,10);
const definitionLabel=(d:ReplayOptions["metric_definitions"][number])=>"Version "+d.version+" / "+(d.currency??d.unit??"Unit unknown")+" / "+d.sql_hash.slice(0,10);
const unique=<T,>(items:T[],id:(item:T)=>string)=>Array.from(new Map(items.map(x=>[id(x),x])).values());

type GuidedProps={initialTask?:TaskId;question:string;disabled?:boolean;isScopeCurrent:()=>boolean;onOpenMonthly:()=>void;onFocusComposer:()=>void;onBusyChange:(busy:boolean)=>void};
export function AskWorkspace(props:GuidedProps){
 const {isLoaded,userId,getToken}=useOptionalAuth();const ownerId=isLoaded?userId??null:null;
 const ownerRef=useRef(ownerId);ownerRef.current=ownerId;
 if(!ownerId)return null;
 return <OwnerAsk key={ownerId} ownerId={ownerId} getToken={getToken} isCurrent={()=>ownerRef.current===ownerId&&props.isScopeCurrent()} {...props}/>;
}
function OwnerAsk({ownerId,initialTask,question,disabled,getToken,isCurrent,onOpenMonthly,onFocusComposer,onBusyChange}:GuidedProps&{ownerId:string;getToken:()=>Promise<string|null>;isCurrent:()=>boolean}){

 const router=useRouter();
 const mounted=useRef(false);useLayoutEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[]);
 const active=()=>mounted.current&&isCurrent();
 const request=async<T,>(fn:(token:string|null)=>Promise<T>)=>{if(!active())throw Error("Account changed.");const token=await getToken();if(!active())throw Error("Account changed.");const value=await fn(token);if(!active())throw Error("Account changed.");return value;};
 const [selection,setTask]=useState<TaskId|null>(initialTask??null),[choice,setChoice]=useState<Choice>(EMPTY),[checkId,setCheckId]=useState(""),[watchConfirmed,setWatchConfirmed]=useState(false);
 const [matchedQuestion,setMatchedQuestion]=useState(question);
 const [submitted,setSubmitted]=useState(Boolean(initialTask)),[matches,setMatches]=useState<TaskId[]>(initialTask?[initialTask]:[]);
 const currentQuestion=matchedQuestion===question;
 const task=currentQuestion?selection:null;
 const outcomeRef=useRef<HTMLDivElement>(null), interacted=useRef(false);
 const showingOutcome=currentQuestion&&submitted;
 useEffect(()=>{if(showingOutcome&&interacted.current){outcomeRef.current?.focus({preventScroll:true});outcomeRef.current?.scrollIntoView({block:"nearest",behavior:"auto"})}},[showingOutcome,task]);
 const needsEvidence=task==="replay"||task==="watch";
 const workspace=useQuery({queryKey:["ask-workspace",ownerId],queryFn:()=>request(getReplayWorkspace),enabled:needsEvidence,retry:false,refetchOnWindowFocus:true});
 const eligible=workspace.isSuccess&&!workspace.isFetching?workspace.data:undefined;
 const options=eligible?.options;
 const watches=useQuery({queryKey:["ask-watches",ownerId,eligible?.workspace_id],queryFn:()=>request(token=>getDailyMetricInbox(eligible!.workspace_id,token)),enabled:task==="watch"&&Boolean(eligible),retry:false,refetchOnWindowFocus:true});
 const watchOptions=eligible&&watches.isSuccess&&!watches.isFetching?watches.data?.entries:undefined;
 const check=watchOptions?.find(x=>x.schedule_id===checkId);
 const watchValid=task!=="watch"||Boolean(watchConfirmed&&check?.latest_substantive?.dataset_version_id===choice.newVersion&&check?.definition_id===choice.newDefinition&&check?.latest_ready_version_id===choice.newVersion&&check?.source_id===choice.source);
 const submission=useMutation({mutationFn:()=>request(token=>{if(disabled||task!=="replay"&&task!=="watch"||!eligible||!watchValid||!replayReady(options,choice))throw Error("Verify exact evidence selections before launching.");return submitReplay({workspace_id:eligible.workspace_id,old_version_id:choice.oldVersion,new_version_id:choice.newVersion,old_definition_id:choice.oldDefinition,new_definition_id:choice.newDefinition},token)}),onSuccess:r=>{if(active())router.push("/replay?replay="+encodeURIComponent(r.replay_id)+"&guided=1");}});
 useLayoutEffect(()=>{onBusyChange(submission.isPending);return()=>onBusyChange(false)},[submission.isPending,onBusyChange]);
 const resetSubmission=submission.reset;
 // Editing the one question invalidates the prior match and exact selections.
 // Restoring the previous text must not revive a stale confirmation.
 useLayoutEffect(()=>{
   if(matchedQuestion===question)return;
   setMatchedQuestion(question);setTask(null);setSubmitted(false);setMatches([]);
   setChoice(EMPTY);setCheckId("");setWatchConfirmed(false);resetSubmission();
 },[question,matchedQuestion,resetSubmission]);
 function chooseTask(next:TaskId|null){setMatchedQuestion(question);setTask(next);setChoice(EMPTY);setCheckId("");setWatchConfirmed(false);submission.reset()}
 function match(){if(disabled||submission.isPending)return;interacted.current=true;const found=matchTask(question);setMatches(found);setSubmitted(true);chooseTask(found.length===1?found[0]:null)}
 function choose(next:TaskId){if(disabled||submission.isPending)return;interacted.current=true;setMatches([next]);setSubmitted(true);chooseTask(next)}
 function chooseField<K extends keyof Choice>(key:K,value:Choice[K]){setChoice(old=>({...old,[key]:value,...(key==="source"?{oldVersion:"",newVersion:""}:key==="metric"?{oldDefinition:"",newDefinition:""}:{})}));submission.reset()}
 function selectWatch(id:string){setCheckId(id);setChoice(EMPTY);setWatchConfirmed(false);submission.reset()}
 function followCheck(entry:DailyMetricEntry){const observation=entry.latest_substantive;if(!eligible||!options||!observation||observation.result===null||entry.latest_ready_version_id!==observation.dataset_version_id)return;const version=options.dataset_versions.find(v=>v.id===observation.dataset_version_id&&v.source_id===entry.source_id);const definition=options.metric_definitions.find(d=>d.id===entry.definition_id);if(!version||!definition)return;setChoice({...EMPTY,source:version.source_id,newVersion:version.id,metric:definition.metric_id,newDefinition:definition.id});setWatchConfirmed(true);}
 const versions=options?.dataset_versions.filter(v=>v.source_id===choice.source)??[];
 const definitions=options?.metric_definitions.filter(d=>d.metric_id===choice.metric)??[];
 return <section className="min-w-0 rounded-[6px] border border-border bg-panel px-4 py-3" aria-label="Guided evidence workflows">
  <div className="flex flex-wrap items-center justify-between gap-3">
    <div className="min-w-0"><h2 className="text-sm font-medium text-fg">Guided evidence workflows</h2><p className="mt-1 text-xs leading-5 text-muted-fg">Match the question above to a fixed evidence workflow, without running an analysis yet.</p></div>
    <button type="button" className="ask-secondary" disabled={disabled||submission.isPending} onClick={match}>Match question to task</button>
  </div>
  {showingOutcome&&<div ref={outcomeRef} tabIndex={-1} aria-live="polite" className="ask-response mt-3">
   {task?<><p className="ask-response-label">Matched task, not an analysis result</p><h3 className="text-base font-semibold text-fg">{TASKS.find(t=>t.id===task)?.label}</h3><p>{TASKS.find(t=>t.id===task)?.description}</p></>:<><p className="ask-response-label">One clarification</p><h3 className="text-base font-semibold text-fg">{matches.length>1?"Which kind of evidence do you mean?":"Which supported task is closest to your question?"}</h3><p>No metric, data, time window or result has been inferred.</p></>}
   <details open={!task||undefined}><summary>{task?"Change task":"Choose a task"}</summary><div className="ask-task-list">{TASKS.filter(t=>!matches.length||matches.includes(t.id)||Boolean(task)).map(option=><button type="button" key={option.id} disabled={disabled||submission.isPending} aria-pressed={task===option.id} onClick={()=>choose(option.id)}>{option.label}<ArrowRight size={14}/></button>)}{!task&&matches.length>1&&<button type="button" onClick={()=>setMatches([])}>Show other tasks</button>}</div></details>
  </div>}
 {task&&<section className="ask-next" aria-label="Required evidence">
  <div className="ask-next-head"><h2>{needsEvidence?"Choose the evidence":task==="monthly"?"Choose the evidence for this comparison":"Continue in the appropriate workspace"}</h2>{eligible&&<span className="ask-scope"><ShieldCheck size={15}/>Authorized workspace</span>}</div>
  {needsEvidence&&!eligible&&(workspace.isError&&!workspace.isFetching?<><p role="alert">{workspaceReadMessage(workspace.error)}</p><button className="ask-secondary" onClick={()=>workspace.refetch()}>Retry workspace read</button></>:<p role="status">Connecting to your workspace. The service may be starting; private evidence remains hidden until verified.</p>)}
  {task==="watch"&&eligible&&(!watchOptions?(watches.isError&&!watches.isFetching?<><p role="alert">{workspaceReadMessage(watches.error,"Saved checks")}</p><button className="ask-secondary" onClick={()=>watches.refetch()}>Retry saved checks</button></>:<p role="status">Checking saved checks. Results are not yet known.</p>):watchOptions.length===0?<><p>No saved checks are available. Configure a check before investigating an alert.</p><Link className="ask-primary" href="/observations">Set up a saved check <ArrowRight size={15}/></Link></>:<>
   <Field label="Which saved check?" hint="Select the actual observation rather than guessing from your question." value={checkId} disabled={disabled||submission.isPending} onChange={selectWatch}>{watchOptions.map(entry=><option key={entry.schedule_id} value={entry.schedule_id}>{entry.metric_name} / {entry.source_name} / v{entry.definition_version}</option>)}</Field>
   {check&&<div className="ask-confirm"><h3>{check.metric_name}</h3><p>Recorded value: {check.latest_substantive?.result??"Unavailable"} {check.currency??check.unit}. Last recorded: {check.latest_substantive?new Date(check.latest_substantive.created_at).toLocaleString():"Not recorded"}.</p><p>Only a matching ready snapshot can be used as the corrected side of a comparison. You will still choose the original data and definition.</p>{check.latest_substantive?.result!=null&&check.latest_ready_version_id===check.latest_substantive.dataset_version_id?<button className="ask-primary" disabled={disabled||(watchConfirmed&&watchValid)||submission.isPending} onClick={()=>followCheck(check)}>{watchConfirmed&&watchValid?"Evidence selected":"Use this recorded evidence"} <ArrowRight size={15}/></button>:<Link className="ask-primary" href="/observations">Review the recorded check <ArrowRight size={15}/></Link>}</div>}
  </>)}
  {(task==="replay"||task==="watch"&&watchConfirmed&&Boolean(check))&&eligible&&options&&(!options.dataset_versions.length||!options.metric_definitions.length?<><p>No compatible historical inputs are available. Capture data versions and create metric definitions first.</p><Link className="ask-primary" href="/sources">Manage data sources <ArrowRight size={15}/></Link><Link className="ask-secondary" href="/kpi-review">Try local synthetic evidence</Link></>:<>
   {task==="replay"&&<Field label="Which data source?" hint="Both captures must come from the same authorized source." value={choice.source} disabled={disabled||submission.isPending} onChange={v=>chooseField("source",v)}>{unique(options.dataset_versions,v=>v.source_id).map(v=><option key={v.source_id} value={v.source_id}>{v.source_name}</option>)}</Field>}
   {choice.source&&versions.length<2&&<p>Capture two available versions of this source before comparing. <Link href="/sources" className="ask-secondary">Manage captures</Link></p>}
   {choice.source&&versions.length>=2&&<div className="ask-pair"><Field label="Original data version" hint="Choose the previously reported snapshot." value={choice.oldVersion} disabled={disabled||submission.isPending} onChange={v=>chooseField("oldVersion",v)}>{versions.filter(v=>v.id!==choice.newVersion).map(v=><option key={v.id} value={v.id}>{versionLabel(v)}</option>)}</Field><Field label="Corrected data version" hint="Choose the later snapshot to compare." value={choice.newVersion} disabled={disabled||submission.isPending||task==="watch"} onChange={v=>chooseField("newVersion",v)}>{versions.filter(v=>v.id!==choice.oldVersion).map(v=><option key={v.id} value={v.id}>{versionLabel(v)}</option>)}</Field></div>}
   {task==="replay"&&choice.oldVersion&&choice.newVersion&&<Field label="Which metric?" hint="Both definitions must describe the same metric." value={choice.metric} disabled={disabled||submission.isPending} onChange={v=>chooseField("metric",v)}>{unique(options.metric_definitions,d=>d.metric_id).map(d=><option key={d.metric_id} value={d.metric_id}>{d.metric_name}</option>)}</Field>}
   {choice.metric&&definitions.length<2&&<p>This metric needs two comparable definition versions. <Link href="/sources" className="ask-secondary">Manage metric definitions</Link></p>}
   {choice.metric&&choice.oldVersion&&choice.newVersion&&definitions.length>=2&&<div className="ask-pair"><Field label="Original metric definition" hint="The rule used for the original report." value={choice.oldDefinition} disabled={disabled||submission.isPending} onChange={v=>chooseField("oldDefinition",v)}>{definitions.filter(d=>d.id!==choice.newDefinition).map(d=><option key={d.id} value={d.id}>{definitionLabel(d)}</option>)}</Field><Field label="Proposed metric definition" hint="The comparison rule; same metric and unit." value={choice.newDefinition} disabled={disabled||submission.isPending||task==="watch"} onChange={v=>chooseField("newDefinition",v)}>{definitions.filter(d=>d.id!==choice.oldDefinition).map(d=><option key={d.id} value={d.id}>{definitionLabel(d)}</option>)}</Field></div>}
   {choice.oldDefinition&&choice.newDefinition&&<div className="ask-confirm"><p>{!watchValid?"The saved check changed. Choose the current observation again.":replayReady(options,choice)?"Ready: four exact computations using your selected immutable versions. No source write or publication.":"These versions are not comparable: both definitions need the same known unit and currency."}</p><button className="ask-primary" disabled={disabled||!watchValid||!replayReady(options,choice)||submission.isPending} onClick={()=>submission.mutate()}>{submission.isPending?"Queuing exact replay…":"Run comparison"} <ArrowRight size={16}/></button></div>}
   {submission.isError&&<p role="alert">{submission.error instanceof Error?submission.error.message:"Replay could not be queued."}</p>}
  </>)}
  {task==="diff"&&<><p>Choose two immutable snapshots and, when available, stable record keys. This task requires a dedicated comparison; no rows are queried yet.</p><Link className="ask-primary" href="/dataset-diff">Choose snapshots <ArrowRight size={15}/></Link></>}
  {task==="contract"&&<><p>Choose an existing data contract and verify its recorded evaluation. Unknown outcomes are never treated as passes.</p><Link className="ask-primary" href="/contracts">Choose contract <ArrowRight size={15}/></Link></>}
  {task==="monthly"&&<><p>Choose exact periods, measures and authorized sources in the monthly comparison below. No evidence is read or queried simply by matching a task.</p><button type="button" className="ask-primary" onClick={onOpenMonthly} disabled={disabled}>Choose monthly evidence <ArrowRight size={15} aria-hidden="true"/></button></>}
  {task==="analysis"&&<><p>Your question is already in Ask. Select a database above or attach a permitted file, then explicitly start the investigation. Nothing has been queried.</p><button type="button" className="ask-primary" disabled={disabled} onClick={onFocusComposer}>Return to question <ArrowRight size={15}/></button></>}
 </section>}
 </section>
}
function Field({label,hint,value,onChange,children,disabled=false}:{label:string;hint:string;value:string;onChange:(v:string)=>void;children:React.ReactNode;disabled?:boolean}){
 return <label className="ask-field"><span>{label}</span><small>{hint}</small><select value={value} disabled={disabled} onChange={e=>onChange(e.target.value)}><option value="">Select…</option>{children}</select></label>
}