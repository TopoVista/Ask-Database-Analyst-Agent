"use client";
import {useEffect,useRef,useState} from "react";
import Link from "next/link";
import {PublicHeader} from "@/components/layout/PublicHeader";
import {ArrowDownToLine,ArrowRight,CheckCircle2,ChevronLeft,ChevronRight,FileUp,ShieldCheck} from "lucide-react";
import {compareKpi,DEFINITIONS,EXAMPLE,formatINR,HEADER,MAX_BYTES,type ReviewInput,type ReviewResult,type DefinitionKey,type InputOrigin,type ReviewMode,type CellKey,type EffectKey} from "../../../public/sample/kpi-review.mjs";

const control="min-h-10 w-full rounded-sm border border-border-strong bg-panel px-3 py-2 text-sm text-fg focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent [color-scheme:dark]";
const button="inline-flex min-h-10 items-center justify-center gap-2 rounded-sm border border-border-strong bg-panel px-3 py-2 text-sm font-medium hover:bg-panel-secondary focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-45";
const primary="inline-flex min-h-11 items-center justify-center gap-2 rounded-sm bg-accent px-4 py-3 text-sm font-semibold text-accent-fg hover:bg-accent-strong focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-45";
const empty:ReviewInput={reportDate:"",oldDate:"",newDate:"",oldCsv:"",newCsv:"",oldDefinition:"all_paid",newDefinition:"exclude_marketplace"};
const cellLabels:Record<CellKey,string>={A:"Original data / original rule",B:"Original data / new rule",C:"Corrected data / original rule",D:"Corrected data / new rule"};
const effectLabels:Record<EffectKey,string>={data_effect:"Data effect",definition_effect:"Definition effect",interaction_effect:"Interaction",total_change:"Total measured change",data_contribution:"Data allocation",definition_contribution:"Definition allocation"};
const originLabel:Record<InputOrigin,string>={synthetic:"Synthetic example",edited_example:"Edited example / unverified",user_supplied:"User-supplied / unverified"};
function Amount({value,strong=false}:{value:string;strong?:boolean}){return <span className={"break-all font-mono tabular-nums "+(strong?"text-base font-semibold min-[480px]:text-lg":"font-medium")}>{formatINR(value)}</span>}
function downloadJson(data:ReviewResult){
 const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json;charset=utf-8"}));
 const anchor=document.createElement("a");anchor.href=url;anchor.download="metrictrace-kpi-review.json";anchor.click();
 window.setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export default function KPIReviewPage(){
 const [input,setInput]=useState<ReviewInput>({...EXAMPLE}),[origin,setOrigin]=useState<InputOrigin>("synthetic"),[result,setResult]=useState<ReviewResult|null>(null),[error,setError]=useState(""),[running,setRunning]=useState(false),[reading,setReading]=useState(false);
 const [mode,setMode]=useState<ReviewMode>("definition_change");
 const generation=useRef(0), resultHeading=useRef<HTMLHeadingElement>(null);
 const [heroResult,setHeroResult]=useState<ReviewResult|null>(null);
 const [heroCell,setHeroCell]=useState<CellKey>("D");
 // Independent, local calculation of the built-in synthetic example only.
 // It never creates a receipt for editable inputs or touches private data.
 useEffect(()=>{let active=true;void compareKpi({...EXAMPLE},"synthetic").then(r=>{if(active)setHeroResult(r)}).catch(()=>{});return()=>{active=false}},[]);
 function invalidate(){generation.current++;setResult(null);setError("");setRunning(false);setReading(false)}
 function edit<K extends keyof ReviewInput>(key:K,value:ReviewInput[K]){invalidate();setInput(old=>({...old,[key]:value}));setOrigin(old=>old==="synthetic"?"edited_example":old)}
 function changeMode(value:ReviewMode){invalidate();setMode(value);setOrigin(old=>old==="synthetic"?"edited_example":old)}
 function reset(sample:boolean){invalidate();setMode("definition_change");setInput(sample?{...EXAMPLE}:{...empty});setOrigin(sample?"synthetic":"user_supplied")}
 async function loadCsv(key:"oldCsv"|"newCsv",file?:File){
  if(!file)return;
  invalidate();const id=generation.current;setInput(old=>({...old,[key]:""}));setOrigin(old=>old==="synthetic"?"edited_example":old);
  if(file.size>MAX_BYTES){setError("CSV exceeds 256 KiB. Choose a smaller file.");return}
  setReading(true);
  try{const text=await file.text();if(id===generation.current){setInput(old=>({...old,[key]:text}));setReading(false)}}catch{if(id===generation.current){setReading(false);setError("Could not read that CSV.")}}
 }
 async function compare(){
  invalidate();const id=generation.current;setRunning(true);
  try {
   const computed=await compareKpi({...input,newDefinition:mode==="data_only"?input.oldDefinition:input.newDefinition},origin,mode);
   if(id!==generation.current)return;
   setResult(computed);setRunning(false);window.setTimeout(()=>resultHeading.current?.focus(),0);
  }catch(e){if(id===generation.current){setRunning(false);setError(e instanceof Error?e.message:"Unable to compare. No receipt generated.")}}
 }
 const busy=running||reading;
 return <div className="public-ledger">
 <PublicHeader current="demo"/>
 <main className="public-ledger-main">
 <section className="public-intro" aria-labelledby="public-hero">
  <div className="console-overview"><div><div className="ledger-kicker">Metric assurance / Report reconciliation</div><h1 id="public-hero">Revenue changed. What changed with it?</h1>
   <p>Separate changed data from a changed business rule before publishing a revised KPI. Four controlled calculations turn a disputed number into inspectable evidence.</p>
   </div><div className="intro-actions"><a className="ledger-primary" href="#inputs-heading">Try a local change review <ArrowRight size={16} aria-hidden="true"/></a><Link className="ledger-quiet" href="/observations">Daily metric workspace</Link></div>
   <p className="flex items-center gap-2 text-xs"><ShieldCheck size={16} aria-hidden="true"/>Local review · no data upload or automatic publication.</p>
  </div>
  <div className="console-scope" aria-label="Synthetic review scope"><div>Report day<strong>{EXAMPLE.reportDate}</strong></div><div>Original capture<strong>{EXAMPLE.oldDate}</strong></div><div>Corrected capture<strong>{EXAMPLE.newDate}</strong></div><div>Data scope<strong>Local synthetic · INR</strong></div></div>
  <div className="public-evidence-graphic" aria-label="Built-in synthetic example">
    <p className="graphic-label">Four-way replay · select a cell to inspect the calculation</p>
    <div className="graphic-matrix" role="group" aria-label="Example result matrix">
      <div className="graphic-axis">Snapshot ↓<br/>Rule →</div><div className="graphic-axis">Original rule</div><div className="graphic-axis">Proposed rule</div>
      <div className="graphic-axis">Original data</div>
      {(["A","B"] as const).map(key=><button key={key} type="button" className="graphic-cell" aria-pressed={heroCell===key} aria-label={"Example cell "+key+" — "+cellLabels[key]} onClick={()=>setHeroCell(key)}><strong>{key}</strong><span>{heroResult?formatINR(heroResult.cells[key].total_paise):"Computing…"}</span></button>)}
      <div className="graphic-axis">Corrected data</div>
      {(["C","D"] as const).map(key=><button key={key} type="button" className="graphic-cell" aria-pressed={heroCell===key} aria-label={"Example cell "+key+" — "+cellLabels[key]} onClick={()=>setHeroCell(key)}><strong>{key}</strong><span>{heroResult?formatINR(heroResult.cells[key].total_paise):"Computing…"}</span></button>)}
    </div>
    <div className="console-detail"><p className="graphic-label">Measured change · D − A</p><div className="graphic-title">{heroResult?formatINR(heroResult.attribution.total_change):"Calculating…"}</div><div className="graphic-readout" aria-live="polite"><span>SELECTED / {heroCell}</span><strong>{cellLabels[heroCell]}</strong><p>{heroResult?heroResult.cells[heroCell].rows.filter(row=>row.included).length+" of "+heroResult.cells[heroCell].rows.length+" records included · "+heroResult.definitions[heroResult.cells[heroCell].definition].rule:"Local example calculating…"}</p></div>
    {heroResult&&<div className="graphic-bridge" aria-label="Symmetric allocation of measured change">
      <div className="graphic-bridge-track" aria-hidden="true"><span style={{flexGrow:Math.abs(Number(heroResult.attribution.data_contribution))}}/><span style={{flexGrow:Math.abs(Number(heroResult.attribution.definition_contribution))}}/></div>
      <div className="graphic-bridge-labels"><div><span>Data allocation</span><strong>{formatINR(heroResult.attribution.data_contribution)}</strong></div><div><span>Definition allocation</span><strong>{formatINR(heroResult.attribution.definition_contribution)}</strong></div></div>
    </div>}
    <p className="graphic-foot">{heroResult?"Calculated from the bundled example. Data and definition effects reconcile exactly; this is not your data or proof of causality.":"The local calculation is independent of your editable review."}</p></div>
  </div>
 </section>
 <p className="mt-4 text-xs leading-5 text-muted-fg">Need a broader investigation? <Link href="/dashboard" className="font-semibold underline">Open the conversational analyst</Link> to select an authorized database, attach documents, or explicitly enable a supported plugin. This review does not query any of those sources automatically.</p>
 <p className="mt-2 text-xs leading-5 text-muted-fg">For another evidence workflow, <Link href="/ask" className="font-semibold underline">Ask an investigator</Link>, <Link href="/replay" className="font-semibold underline">open private replay</Link>, or use the <Link href="/planner" className="font-semibold underline">Order planner</Link>. <Link href="/sign-in" className="font-semibold underline">Sign in</Link> to access your own authorized workspace.</p>
  <section aria-labelledby="inputs-heading" className="review-editor">
  <div className="flex flex-wrap items-center justify-between gap-3"><div><p className="ledger-kicker">01 / Prepare evidence</p><h2 id="inputs-heading">Review inputs</h2><p className="mt-1 text-xs text-muted-fg">Same reporting day, two captured versions, explicit paid-revenue scope.</p></div><div className="flex flex-wrap gap-2"><span className="self-center rounded-sm border border-border px-2 py-1 text-xs font-medium">{originLabel[origin]}</span><button className={button} onClick={()=>reset(true)}>Load example</button><button className={button} onClick={()=>reset(false)}>Clear inputs</button></div></div>
  <div className="mt-4 grid gap-3 border-y border-border py-3 sm:grid-cols-[minmax(0,220px)_1fr] sm:items-end">
   <label className="grid gap-1 text-xs font-semibold">Report day (same for both)<input type="date" className={control} value={input.reportDate} onChange={e=>edit("reportDate",e.target.value)}/></label>
   <p className="max-w-3xl text-xs leading-5 text-muted-fg">INR amounts, exact paise. The dates you enter describe the same completed reporting day; this local calculator does not verify whether your files actually represent it.</p>
  </div>
  <fieldset className="mt-4 grid gap-2 border-b border-border pb-3"><legend className="mb-2 text-xs font-semibold">Review mode</legend><div className="grid gap-2 sm:grid-cols-2">{([["definition_change","Data and definition change"],["data_only","Data-only correction"]] as const).map(([value,label])=><label key={value} className="flex min-h-11 cursor-pointer items-center gap-2 rounded-sm border border-border-strong bg-panel px-3 py-2 text-sm"><input className="h-4 w-4 accent-[var(--accent)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent" type="radio" name="review-mode" value={value} checked={mode===value} onChange={()=>changeMode(value)}/>{label}</label>)}</div><p className="text-xs leading-5 text-muted-fg">{mode==="data_only"?"Use the original rule for both snapshots. The corrected rule is locked; definition and interaction effects are zero.":"Compare data and rule changes separately. Choose two different supported rules."}</p></fieldset>
  <div className="review-input-pair mt-3 grid min-w-0 md:grid-cols-2">
   {(["old","new"] as const).map((version)=>{const title=version==="old"?"Original":"Corrected",dateKey=version==="old"?"oldDate":"newDate",defKey=version==="old"?"oldDefinition":"newDefinition",csvKey=version==="old"?"oldCsv":"newCsv",sameRule=version==="new"&&mode==="data_only",definitionValue=sameRule?input.oldDefinition:input[defKey];return <article key={version} className="public-result-evidence min-w-0 p-4">
    <h3 className="border-b border-border pb-3 font-semibold">{title} snapshot and definition</h3>
    <div className="mt-3 grid gap-2 sm:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
     <label className="grid gap-1 text-xs font-semibold">{title} capture date<input type="date" value={input[dateKey]} className={control} onChange={e=>edit(dateKey,e.target.value)}/></label>
     <label className="grid gap-1 text-xs font-semibold">{title} revenue definition<select value={definitionValue} disabled={sameRule} className={control+" disabled:opacity-70"} onChange={e=>edit(defKey,e.target.value as DefinitionKey)}>{Object.entries(DEFINITIONS).map(([key,d])=><option key={key} value={key}>{d.label}</option>)}</select></label>
    </div>
    <p className="mt-2 break-words font-mono text-[11px] text-muted-fg">{DEFINITIONS[definitionValue].rule}{sameRule?" · unchanged":""}</p>
    <label className="mt-3 block text-xs font-semibold">{title} CSV<textarea aria-label={title+" CSV"} value={input[csvKey]} onChange={e=>edit(csvKey,e.target.value)} spellCheck={false} rows={6} placeholder={HEADER} className={control+" mt-1 resize-y font-mono text-xs font-normal leading-5"}/></label>
    <label className={button+" mt-2 cursor-pointer focus-within:outline focus-within:outline-2 focus-within:outline-accent"}><FileUp size={16} aria-hidden="true"/><input type="file" accept=".csv,text/csv" aria-label={"Upload "+title.toLowerCase()+" CSV"} className="sr-only" onChange={e=>{void loadCsv(csvKey,e.target.files?.[0]);e.target.value=""}}/>Upload CSV</label>
   </article>})}
  </div>
  <details className="mt-3 border-b border-border pb-3 text-sm"><summary className="cursor-pointer font-medium focus-visible:outline-accent">CSV format and supported scope</summary><p className="mt-2 break-all font-mono text-xs">{HEADER}</p><p className="mt-2 max-w-4xl text-xs leading-5 text-muted-fg">Up to 1,000 unique records per snapshot, 256 KiB per file, and 100 segments across versions. Blank segment is explicitly grouped as missing. Channels: direct, marketplace, partner. Status: paid, pending, refunded, cancelled. Amounts: nonnegative INR, at most two decimal places. Single-line quoted CSV fields are accepted. No arbitrary SQL, refunds as negative entries, taxes, currency conversions, or distinct-count metrics.</p></details>
  <div className="mt-4 flex flex-wrap items-center gap-3"><button className={primary} disabled={busy||!input.reportDate||!input.oldDate||!input.newDate||!input.oldCsv.trim()||!input.newCsv.trim()} onClick={()=>{void compare()}}>{running?"Recomputing…":mode==="data_only"?"Compare data only":"Compare four versions"}<ArrowRight aria-hidden="true" size={17}/></button><p role="status" className="text-sm text-muted-fg">{reading?"Reading CSV locally…":running?"Calculating exact values and hashes locally.":result?"All four cells and segment totals reconcile.":"No review receipt yet."}</p></div>
  {error&&<p role="alert" className="mt-3 border border-danger/50 bg-danger/10 p-3 text-sm text-danger">{error}</p>}
 </section>
 {result&&<Result result={result} heading={resultHeading}/>}
 <footer className="mt-8 flex flex-wrap justify-between gap-2 border-t border-border py-4 text-xs text-muted-fg"><span>No model calls, database connection or automatic publishing. Use authorized files only; a manual export contains the supplied records.</span><Link href="/legacy" className="underline">Original fixed replay example</Link></footer>
 </main></div>
}
function Result({result:r,heading}:{result:ReviewResult;heading:React.RefObject<HTMLHeadingElement>}) {
 const dataOnly=r.review_mode==="data_only";
 const labels=dataOnly?{A:"Original data / unchanged rule",B:"Original data / same rule",C:"Corrected data / unchanged rule",D:"Corrected data / same rule"}:cellLabels;
 const [selected,setSelected]=useState<CellKey>("A"),[page,setPage]=useState(0);
 const rows=r.cells[selected].rows, pageSize=25, count=Math.ceil(rows.length/pageSize);
 function choose(key:CellKey){setSelected(key);setPage(0)}
 return <section aria-labelledby="result-heading" className="public-result">
 <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-medium text-muted-fg">{originLabel[r.input_origin]} · {dataOnly?"Data-only correction · ":""}report day {r.report_date}</p><h2 id="result-heading" ref={heading} tabIndex={-1} className="mt-1 text-2xl font-semibold">Change review</h2><p className="mt-1 text-sm text-muted-fg">{dataOnly?"Before and after values use the same supported rule. This is local arithmetic, not a verified report.":"Before and after values computed from the supplied snapshots and rules."}</p></div><button className={button} onClick={()=>downloadJson(r)}><ArrowDownToLine size={17} aria-hidden="true"/>Export review receipt</button></div>
 <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
  <section className="public-result-delta min-w-0 p-4">
   <h3 className="font-semibold">Four controlled calculations</h3><p className="mt-1 text-xs text-muted-fg">Choose any cell to inspect the included and excluded records.</p>
   <div className="mt-4 grid min-w-0 grid-cols-1 gap-2 min-[370px]:grid-cols-2">
    {(["A","B","C","D"] as CellKey[]).map(key=><button key={key} aria-pressed={selected===key} onClick={()=>choose(key)} className={"min-h-[105px] min-w-0 rounded-sm border px-3 py-3 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent "+(selected===key?"border-accent bg-panel-secondary":"border-border hover:bg-panel-secondary")}>
     <span className="block text-xs font-semibold">Cell {key} · {key==="A"||key==="D"?"Version result":dataOnly?"Same-rule check":"Counterfactual"}</span><span className="mt-1 block text-[11px] leading-4 text-muted-fg">{labels[key]}</span><span className="mt-2 block"><Amount value={r.cells[key].total_paise} strong/></span>
    </button>)}
   </div>
   <p className="mt-3 text-xs leading-5 text-muted-fg">{dataOnly?"A = B and C = D because the rule is unchanged. Definition and interaction effects are exactly zero.":"A uses original data and original rule; B and C isolate one change at a time; D uses corrected data and the new rule."}</p>
  </section>
  <section className="min-w-0 border border-border bg-panel p-4">
   <h3 className="font-semibold">Measured change · D − A</h3><p className="mt-2 text-3xl font-semibold tracking-tight"><span className="break-all font-mono">{formatINR(r.attribution.total_change)}</span></p>
   <dl className="mt-3 divide-y divide-border">{(["data_effect","definition_effect","interaction_effect"] as EffectKey[]).map(key=><div className="flex items-start justify-between gap-3 py-2 text-sm" key={key}><dt className="text-fg-secondary">{effectLabels[key]}</dt><dd className="text-right"><Amount value={r.attribution[key]}/></dd></div>)}</dl>
   <div className="mt-3 border-t border-border pt-3"><h4 className="text-xs font-semibold">Symmetric allocation · interaction shared equally</h4><dl className="mt-2 grid gap-2 sm:grid-cols-2">{(["data_contribution","definition_contribution"] as EffectKey[]).map(key=><div key={key}><dt className="text-xs text-muted-fg">{effectLabels[key]}</dt><dd className="mt-1"><Amount value={r.attribution[key]}/></dd></div>)}</dl></div>
   <p className="mt-4 inline-flex items-center gap-2 text-xs font-semibold text-success"><CheckCircle2 aria-hidden="true" size={16}/>Reconciles exactly (no rounding)</p>
   <p className="mt-2 text-xs leading-5 text-muted-fg">Arithmetic allocation, not proof of business causality. A half-paise allocation is displayed with three decimal places.</p>
  </section>
 </div>

 <section className="mt-5 border border-border bg-panel p-4" aria-labelledby="analysis-plan-heading">
  <h3 id="analysis-plan-heading" className="font-semibold">Suggested analyst review plan</h3>
  <p className="mt-1 text-xs text-muted-fg">Draft actions triggered by exact replay differences, not generated claims or a publish decision.</p>
  <ol className="mt-3 grid gap-3 text-sm text-fg-secondary">
   {r.attribution.data_effect!=="0"&&<li><button className="font-semibold underline focus-visible:outline-accent" onClick={()=>choose("C")}>Inspect Cell C</button> and compare with A: reconcile changed records against authorized source versions before accepting the corrected data.</li>}
   {r.attribution.definition_effect!=="0"&&<li><button className="font-semibold underline focus-visible:outline-accent" onClick={()=>choose("B")}>Inspect Cell B</button> and compare with A: ask the KPI owner to approve the proposed channel scope before reporting the new definition.</li>}
   {r.attribution.interaction_effect!=="0"&&<li>Review the interaction: the measured definition difference changes between snapshots. Explain the symmetric allocation separately from operational causes.</li>}
   {r.segments.some(s=>s.segment===null)&&<li>Check missing-segment records before assigning any segment-level responsibility.</li>}
   {r.attribution.total_change==="0"&&<li>The total is unchanged. Inspect offsetting effects before concluding that nothing changed.</li>}
   <li><Link className="font-semibold underline" href="/dashboard">Open the conversational analyst</Link> to ask follow-up questions using authorized connected or attached evidence, or <Link className="font-semibold underline" href="/replay">open private replay</Link> for registered versions. Nothing is transferred automatically.</li>
  </ol>
 </section>
 <section className="mt-5 border border-border bg-panel">
  <div className="border-b border-border p-4"><h3 className="font-semibold">Segment impact</h3><p className="mt-1 text-xs text-muted-fg">Union of segments in both snapshots, including missing segment. Contributions sum to the overall effects.</p></div>
  <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Segment contribution table, scroll horizontally if needed"><table className="w-full min-w-[710px] text-left text-xs"><thead className="border-b border-border text-fg-secondary"><tr><th className="p-3">Segment</th><th className="p-3 text-right">A before</th><th className="p-3 text-right">D after</th><th className="p-3 text-right">Change</th><th className="p-3 text-right">Data allocation</th><th className="p-3 text-right">Rule allocation</th></tr></thead><tbody className="divide-y divide-border">{r.segments.map(s=><tr key={s.segment??"__missing"}><th scope="row" className="p-3 font-medium">{s.label}</th>{[s.cells_paise.A,s.cells_paise.D,s.attribution.total_change,s.attribution.data_contribution,s.attribution.definition_contribution].map((v,i)=><td className="p-3 text-right" key={i}><Amount value={v}/></td>)}</tr>)}</tbody><tfoot className="border-t border-border bg-panel-secondary"><tr><th className="p-3 font-semibold">Reconciled total</th>{[r.cells.A.total_paise,r.cells.D.total_paise,r.attribution.total_change,r.attribution.data_contribution,r.attribution.definition_contribution].map((v,i)=><td className="p-3 text-right" key={i}><Amount value={v}/></td>)}</tr></tfoot></table></div>
  <p className="border-t border-border p-3 text-xs font-medium text-success">All segment cell remainders and effect residuals are exactly zero. Full A/B/C/D values and residual checks are in the receipt.</p>
 </section>
 <section className="mt-5 border border-border bg-panel" aria-labelledby="cell-evidence-heading">
  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border p-4"><div><h3 id="cell-evidence-heading" className="font-semibold">Cell {selected} evidence · {labels[selected]}</h3><p aria-live="polite" className="mt-1 text-xs text-muted-fg">{rows.filter(row=>row.included).length} of {rows.length} rows included · {r.definitions[r.cells[selected].definition].rule}</p></div><div className="flex items-center gap-2"><button aria-label="Previous evidence page" className={button} disabled={page===0} onClick={()=>setPage(v=>v-1)}><ChevronLeft size={16} aria-hidden="true"/></button><span className="text-xs">Page {page+1} / {count}</span><button aria-label="Next evidence page" className={button} disabled={page+1>=count} onClick={()=>setPage(v=>v+1)}><ChevronRight size={16} aria-hidden="true"/></button></div></div>
  <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Selected cell record table, scroll horizontally if needed"><table className="w-full min-w-[620px] text-left text-xs"><thead className="border-b border-border text-fg-secondary"><tr><th className="p-3">Record</th><th className="p-3">Segment</th><th className="p-3">Channel</th><th className="p-3 text-right">Amount</th><th className="p-3">Rule outcome</th></tr></thead><tbody className="divide-y divide-border">{rows.slice(page*pageSize,(page+1)*pageSize).map(row=><tr key={row.record_id}><th scope="row" className="p-3 font-mono font-medium">{row.record_id}</th><td className="p-3">{row.segment??"(Missing segment)"}</td><td className="p-3">{row.channel} · {row.status}</td><td className="p-3 text-right"><Amount value={row.amount_paise}/></td><td className={"p-3 "+(row.included?"text-success":"text-warning")}>{row.reason}</td></tr>)}</tbody></table></div>
 </section>
 <details className="mt-5 border border-border bg-panel p-4"><summary className="cursor-pointer font-semibold focus-visible:outline-accent">Version identities and scope</summary><div className="mt-4 grid gap-3 md:grid-cols-2">{(["old","new"] as const).map(key=><div key={key} className="min-w-0 border border-border p-3 text-xs"><h4 className="mb-2 font-semibold">{key==="old"?"Original":"Corrected"}</h4><p>Capture date {r.snapshots[key].captured_date} · {r.snapshots[key].row_count} records</p><p className="mt-2 text-muted-fg">Submitted UTF-8 CSV SHA-256</p><code className="block break-all">{r.snapshots[key].hash_sha256}</code><p className="mt-2">{r.definitions[key].label}</p><p className="text-muted-fg">Definition SHA-256</p><code className="block break-all">{r.definitions[key].hash_sha256}</code></div>)}</div><p className="mt-3 text-xs leading-5 text-muted-fg">The receipt includes exact submitted CSV text so hashes can be independently checked. A hash identifies content; it does not verify the source or authorize publishing. Export is a local file and can include sensitive records.</p></details>
 </section>
}
