"use client";
import { useEffect,useRef,useState } from "react";
import Link from "next/link";
import Schedule from "./Schedule";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { HEAD,SAMPLE,dateText,type Input,type Plan } from "@/lib/planner/engine";
type Csv={start:string;orders:string;stock:string;lanes:string};
type Result={request:number;ok:true;input:Input;plan:Plan;comparison:Plan;download:string};
type Failure={request:number;ok:false;error:string};
const empty:Csv={start:"",orders:"",stock:"",lanes:""};
const files=[{key:"orders",name:"Orders",detail:"Demand, due dates, priorities and locked commitments."},{key:"stock",name:"Supply lots",detail:"Finite stock and confirmed receipt dates."},{key:"lanes",name:"Eligible lanes",detail:"Allowed warehouse, transit days and unit cost per order."}] as const;
function download(text:string,name:string){const url=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
const secondary="inline-flex min-h-10 items-center justify-center border border-[#b2b5b1] px-3 py-2 text-sm font-medium hover:bg-[#e5e8e1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#264f46] disabled:opacity-50";
const primary="inline-flex min-h-11 items-center justify-center bg-[#234d43] px-5 py-3 text-sm font-semibold text-white hover:bg-[#183a32] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#264f46] disabled:cursor-not-allowed disabled:opacity-45";
export default function PlannerPage(){
 const {isLoaded,userId}=useAuth();return isLoaded&&userId?<Planner key={userId}/>:<main className="p-8">Waiting for authorized workspace…</main>
}
function Planner(){
 const [csv,setCsv]=useState<Csv>(empty),[result,setResult]=useState<Result|null>(null),[error,setError]=useState(""),[running,setRunning]=useState(false),[synthetic,setSynthetic]=useState(false),[exceptions,setExceptions]=useState(false);
 const worker=useRef<Worker|null>(null),token=useRef(0),timer=useRef<ReturnType<typeof setTimeout>|null>(null),resultHeading=useRef<HTMLHeadingElement>(null);
 function stop(){token.current++;worker.current?.terminate();worker.current=null;if(timer.current)clearTimeout(timer.current);timer.current=null}
 useEffect(()=>()=>{worker.current?.terminate();if(timer.current)clearTimeout(timer.current)},[]);
 function edit<K extends keyof Csv>(key:K,value:Csv[K]){stop();setRunning(false);setError("");setResult(null);setCsv(old=>({...old,[key]:value}));}
 function sample(){stop();setCsv(SAMPLE);setResult(null);setError("");setRunning(false);setSynthetic(true)}
 function reset(){stop();setCsv(empty);setResult(null);setError("");setRunning(false);setSynthetic(false)}
 async function upload(key:"orders"|"stock"|"lanes",file:File|undefined){if(!file)return;const request=++token.current;worker.current?.terminate();worker.current=null;if(timer.current)clearTimeout(timer.current);setRunning(false);setResult(null);setCsv(old=>({...old,[key]:""}));if(file.size>256000){setError("CSV exceeds 256 KB. Choose a smaller file.");return}
  try{const text=await file.text();if(token.current===request)edit(key,text)}catch{if(token.current===request)setError("Could not read that CSV.")}
 }
 function run(){
  stop();setResult(null);setError("");setRunning(true);
  const id=token.current;
  try {
   const w=new Worker(new URL("../../../lib/planner/worker.ts",import.meta.url),{type:"module"});worker.current=w;
   const finish=(message:Result|Failure)=>{if(message.request!==token.current)return;stop();setRunning(false);if(message.ok){setResult(message);setExceptions(false);setTimeout(()=>resultHeading.current?.focus(),0)}else setError(message.error)};
   w.onmessage=(event:MessageEvent<Result|Failure>)=>finish(event.data);w.onerror=()=>finish({request:id,ok:false,error:"Planner worker could not run. No result is available."});
   timer.current=setTimeout(()=>finish({request:id,ok:false,error:"Computation timed out. Narrow the planning scope and retry."}),6000);w.postMessage({request:id,csv});
  }catch{stop();setRunning(false);setError("Planner worker is unavailable in this browser. No data were submitted.")}
 }
 return <section className="min-h-full bg-[#f3f2eb] text-[#22332d]">
 <div className="mx-auto max-w-[1390px] px-4 py-6 sm:px-8 sm:py-10">
  <header className="border-b border-[#b8bcb1] pb-6">
   <div className="flex flex-wrap items-center justify-between gap-3 text-xs font-mono tracking-wide text-[#52665e]"><span>METRICTRACE / OPERATIONS PLANNING</span><span>LOCAL COMPUTATION • NO LIVE ORDERS</span></div>
   <h1 className="mt-4 max-w-4xl text-3xl font-semibold leading-tight tracking-tight sm:text-5xl">Turn constrained stock<br className="hidden sm:block"/> into a fulfillment plan.</h1>
   <p className="mt-3 max-w-3xl text-sm leading-6 text-[#435a50] sm:text-base">Assign confirmed supply to customer orders, preserve locked commitments, and see the cost of shortages or late deliveries before acting. Your files stay in this browser; nothing is sent to a warehouse or ERP.</p>
  </header>
  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#b8bcb1] py-4">
   <p className="text-sm font-medium">01 / Supply and order inputs</p>
   <div className="flex flex-wrap gap-2"><button className={secondary} onClick={sample}>Load synthetic example</button><button className={secondary} onClick={reset}>Clear inputs</button></div>
  </div>
  <div className="flex flex-wrap items-center gap-4 py-4">
   <label className="text-sm font-medium">Plan start <input aria-label="Plan start" type="date" value={csv.start} onChange={e=>edit("start",e.target.value)} className="ml-2 min-h-10 max-w-full border border-[#9ba89e] bg-[#fbfaf4] px-2 text-[#22332d] focus-visible:outline-[#264f46] [color-scheme:light]"/></label>
   <span className="text-xs text-[#52665e]">Split shipments allowed. Priority 5 is highest; cents are input units, one currency only.</span>
   {synthetic&&<span className="border border-[#859c85] px-2 py-1 text-xs font-medium">Synthetic example loaded</span>}
  </div>
  <div className="grid min-w-0 gap-3 lg:grid-cols-3">
   {files.map((f,index)=><article key={f.key} className="min-w-0 border border-[#b8bcb1] bg-[#fbfaf4] p-4">
    <div className="flex justify-between gap-2"><h2 className="text-lg font-semibold">{f.name}</h2><span className="font-mono text-xs text-[#52665e]">0{index+1}</span></div>
    <p className="mt-1 min-h-10 text-xs leading-5 text-[#52665e]">{f.detail}</p>
    <textarea aria-label={f.name+" CSV"} value={csv[f.key]} onChange={e=>edit(f.key,e.target.value)} placeholder={HEAD[f.key]} rows={5} spellCheck={false} className="mt-3 w-full resize-y border border-[#aeb9b0] bg-[#f6f5ef] p-2 font-mono text-xs leading-5 text-[#22332d] focus-visible:outline-[#264f46]"/>
    <div className="mt-3 flex flex-wrap items-center gap-2"><label className={secondary+" cursor-pointer"}><input className="sr-only" type="file" accept=".csv,text/csv" onChange={e=>{void upload(f.key,e.target.files?.[0]);e.target.value=""}} aria-label={"Upload "+f.name+" CSV"}/>Upload CSV</label><button className={secondary} onClick={()=>download(HEAD[f.key]+"\r\n",f.key+"-template.csv")}>Template</button></div>
   </article>)}
  </div>
  <details className="my-4 border-b border-[#b8bcb1] pb-4 text-sm"><summary className="cursor-pointer font-medium">Input rules and optimization objectives</summary><ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-[#435a50]"><li>Use the exact header from each template. Dates YYYY-MM-DD, unique order/lot IDs, positive order quantities, stock 0 or more. Each order may only use explicitly listed lanes and matching SKU.</li><li>Maximum 200 orders and lots each, 1,000 lanes, 5,000 eligible pairs, 10,000 demand and stock units each. Transit 0–30 days, per-unit transport cost 0–1000 cents and late penalty 0–100 cents per unit-day, priority 1–5.</li><li>Locked lot/quantity optional: fixed before planning, never silently released. No all-or-nothing shipments, expiry, multi-currency, cross-SKU substitution or uncertain receipts.</li><li>First maximize total allocated units, then maximize priority-weighted allocation, then minimize modeled cents for transport and lateness. Earliest arrival is max(plan start, order date, lot date) + transit. Late allocations are permitted and visible.</li></ul></details>
  <div className="flex flex-wrap items-center gap-3"><button className={primary} onClick={run} disabled={!csv.start||!csv.orders.trim()||!csv.stock.trim()||!csv.lanes.trim()||running}>{running?"Computing plan…":"Build fulfillment plan"}</button>{running&&<button className={secondary} onClick={()=>{stop();setRunning(false);setError("Planning cancelled.")}}>Cancel</button>}<p role="status" className="text-sm text-[#52665e]">{running?"Computing locally; no partial result will be published.":result?"Plan computed and checked against inputs.":"No plan generated yet."}</p></div>
  {error&&<p role="alert" className="mt-4 border-l-4 border-[#a34831] bg-[#f3dfd7] p-3 text-sm text-[#8c3425]">{error}</p>}
  {result&&<ResultView result={result} synthetic={synthetic} exceptions={exceptions} setExceptions={setExceptions} headingRef={resultHeading}/>}
  <footer className="mt-10 flex flex-wrap gap-3 border-t border-[#b8bcb1] py-4 text-xs text-[#52665e]"><span>Planning recommendations only. Verify with current inventory before using any exported plan.</span><Link className="underline" href="/dashboard">Legacy analysis workspace</Link></footer>
 </div></section>
}
function ResultView({result,synthetic,exceptions,setExceptions,headingRef}:{result:Result;synthetic:boolean;exceptions:boolean;setExceptions:(v:boolean)=>void;headingRef:React.RefObject<HTMLHeadingElement>}){
 const {plan:p,comparison:b,input}=result,orders=new Map(input.orders.map(o=>[o.id,o])),lots=new Map(input.stock.map(l=>[l.id,l]));
 const metrics=[["Allocated units",b.fill,p.fill],["Unfilled units",b.total-b.fill,p.total-p.fill],["On-time allocated",b.onTime,p.onTime],["Late unit-days",b.lateUnitDays,p.lateUnitDays],["Priority-weighted units",b.priorityScore,p.priorityScore],["Modeled cost (cents)",b.cost,p.cost]] as const;
 return <section className="mt-10 border-t-2 border-[#234d43] pt-6">
  <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-mono tracking-wide text-[#52665e]">02 / PROPOSED ALLOCATION {synthetic?"• SYNTHETIC":""}</p><h2 tabIndex={-1} ref={headingRef} className="mt-2 text-3xl font-semibold tracking-tight">Allocation plan</h2><p className="mt-1 text-sm text-[#52665e]">Checked against provided quantities, lane rules, dates, locks and modeled costs.</p></div><button className={primary} onClick={()=>download(result.download,"proposed-fulfillment-plan.csv")}>Export plan CSV</button></div>
  <div className="mt-6 grid gap-4 md:grid-cols-[1fr_1fr]">
   <div className="border-y border-[#b8bcb1] py-5"><p className="text-sm text-[#52665e]">TOTAL ALLOCATION</p><p className="mt-1 font-mono text-4xl font-semibold tabular-nums" data-testid="allocated-summary">{p.fill} / {p.total}</p><div role="img" aria-label={p.fill+" of "+p.total+" units allocated"} className="mt-4 h-4 w-full bg-[#d5d8ce]"><div className="h-4 bg-[#234d43]" style={{width:(p.total?p.fill/p.total*100:0)+"%"}}/></div><p className="mt-2 text-sm text-[#52665e]">{p.total-p.fill} unfilled units • {p.onTime} allocated on time</p><p className="mt-4 text-xs leading-5 text-[#52665e]">Not an inventory promise. The solver is exact for this bounded split-allowed model; all metrics describe provided inputs, not real savings.</p></div>
   <div className="overflow-hidden border border-[#b8bcb1] bg-[#fbfaf4]"><table className="w-full table-fixed text-left text-sm"><thead className="border-b border-[#b8bcb1] text-xs text-[#52665e]"><tr><th className="w-1/2 p-3">Measure</th><th className="p-3 text-right">FIFO</th><th className="p-3 text-right">Plan</th></tr></thead><tbody>{metrics.map(([label,x,y])=><tr key={label} className="border-b border-[#d2d5ca] last:border-0"><th scope="row" className="p-3 text-xs font-medium">{label}</th><td className="break-all p-3 text-right font-mono">{x}</td><td className="break-all p-3 text-right font-semibold tabular-nums">{y}</td></tr>)}</tbody></table></div>
  </div>
  <Schedule input={input} plan={p} synthetic={synthetic}/>
  <div className="mt-7 flex flex-wrap items-center justify-between gap-3 border-y border-[#b8bcb1] py-3"><h3 className="font-semibold">Order disposition</h3><label className="flex gap-2 items-center text-sm"><input type="checkbox" checked={exceptions} onChange={e=>setExceptions(e.target.checked)} />Exceptions only</label></div>
  <div className="divide-y divide-[#c6c9bd]">
   {p.unfilled.map(r=><div key={r.order+"-short"} className="grid gap-2 border-l-4 border-[#af6430] bg-[#f4e6d3] px-3 py-4 text-sm sm:grid-cols-3"><span className="font-semibold">{r.order} · {orders.get(r.order)!.sku}</span><span>{r.qty} unfilled</span><span className="text-[#715036]">No allocated eligible supply at selected priority/cost.</span></div>)}
   {p.rows.filter(r=>!exceptions||r.late>0).map((r,k)=><div key={r.order+r.lot+k} className="grid gap-2 px-3 py-4 text-sm sm:grid-cols-[1fr_1fr_1fr_0.8fr]">
    <div><p className="font-semibold">{r.order}</p><p className="text-xs text-[#52665e]">{orders.get(r.order)!.sku}</p></div><div><p>{r.qty} units · {lots.get(r.lot)!.warehouse}</p><p className="break-all font-mono text-xs text-[#52665e]">{r.lot}</p></div><div><p>Arrive {dateText(r.arrival)}</p><p className="text-xs text-[#52665e]">Due {dateText(orders.get(r.order)!.due)}</p></div><div><p className={r.late?"font-semibold text-[#93402b]":"text-[#234d43]"}>{r.late?r.late+" day(s) late":"On time"}{r.locked?" · Locked":""}</p><p className="text-xs text-[#52665e]">{r.cost} cents</p></div>
   </div>)}
   {exceptions&&!p.unfilled.length&&!p.rows.some(r=>r.late)&&<p className="py-4 text-sm text-[#52665e]">No unfilled or late allocations in this plan.</p>}
  </div>
  <p className="mt-5 max-w-3xl text-xs leading-5 text-[#52665e]">FIFO comparison preserves the same locks and chooses oldest orders first, then earliest supply and stable lot ID. The optimizer may change allocations to increase fill or priority score; modeled costs are not directly comparable if the filled quantities differ. No automatic release, approval or system integration.</p>
 </section>
}
