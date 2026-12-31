"use client";
import { useState } from "react";
import Link from "next/link";
import { compareReportConflict, type ReportContext } from "@/lib/reportConflict";
import type { ReplayStatus } from "@/lib/api";
import { Button } from "@/components/ui/button";
const blank = ():ReportContext=>({value:"",periodStart:"",periodEnd:"",timezone:"",grain:"",filters:"",unit:""});
const control="min-h-9 w-full rounded-[4px] border border-border bg-panel-secondary px-2 py-1 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent";
const fieldLabels = {value:"Reported amount",periodStart:"Period start",periodEnd:"Period end",timezone:"Timezone",grain:"Grain",filters:"Population / filters",unit:"Unit / currency"} as const;
export default function ReportConflictPanel({replay}:{replay:ReplayStatus}){
 const [a,setA]=useState(blank),[b,setB]=useState(blank),[checked,setChecked]=useState(false);
 const result=compareReportConflict(a,b,replay);
 const old=replay.cells.find(c=>c.label==="old_data_old_definition"), next=replay.cells.find(c=>c.label==="new_data_new_definition");
 function field(side:"a"|"b",key:keyof ReportContext,value:string){setChecked(false);(side==="a"?setA:setB)(current=>({...current,[key]:value}));}
 return <section className="min-w-0 border border-border bg-panel" aria-labelledby="conflict-title">
 <div className="border-b border-border p-4"><p className="text-[10px] font-semibold tracking-[.12em] text-muted-fg">REPORT RECONCILIATION</p><h2 id="conflict-title" className="mt-1 text-xl font-semibold">Two reports, one metric?</h2><p className="mt-1 text-sm text-muted-fg">Compare two declared report contexts with this completed replay. Different periods, populations or units can legitimately disagree. The recorded replay verifies exact cells, not the reports’ external context.</p></div>
 <div className="grid gap-4 p-4 md:grid-cols-2">
 {(["a","b"] as const).map(side=>{const value=side==="a"?a:b,cell=side==="a"?old:next;return <fieldset className="min-w-0 space-y-2" key={side}><legend className="mb-2 font-semibold">{side==="a"?"Original report":"Corrected report"}</legend>
 <p className="break-all text-xs text-muted-fg">Replay unit: {cell?.currency??cell?.unit??"Unavailable"} · data {cell?.dataset_version_id??"unknown"} · definition {cell?.definition_id??"unknown"}</p>
 {Object.entries(fieldLabels).map(([id,label])=>{const key=id as keyof ReportContext;return <label key={id} className="block text-xs font-medium">{label}<input className={control+" mt-1"} value={value[key]} maxLength={key==="filters"?500:128} type={key==="periodStart"||key==="periodEnd"?"date":"text"} inputMode={key==="value"?"decimal":undefined} placeholder={key==="filters"?"e.g. All paid orders, region east":key==="grain"?"e.g. daily":key==="timezone"?"e.g. UTC":undefined} onChange={e=>field(side,key,e.target.value)}/></label>})}
 </fieldset>})}
 </div>
 <div className="border-t border-border p-4"><Button onClick={()=>setChecked(true)}>Check comparability</Button>{checked&&<div role="status" className="mt-3 space-y-2 text-sm">
 <p className={"font-semibold "+(result.state==="matched"?"text-success":result.state==="unreconciled"?"text-danger":"text-accent")}>{result.state==="matched"?"Declared contexts align; both reported endpoints match this replay.":result.state==="unreconciled"?"Hold: report values do not reconcile to the selected replay.":"Hold: comparisons are not supported by the declared context or evidence."}</p>
 {result.mismatch.length>0&&<p>Different context: {result.mismatch.join(", ")}</p>}
 {result.missing.length>0&&<p>Missing: {result.missing.join(", ")}</p>}
 {!result.complete&&<p>Four successful, identity-bound, reconciled cells are required.</p>}
 {result.observed!==null&&<dl className="grid gap-2 font-mono sm:grid-cols-2">{[["Reported change",result.observed],["Replay change",result.replayed],["Original report gap",result.oldGap],["Corrected report gap",result.newGap],["Unexplained residual",result.residual]].map(([label,val])=><div key={label} className="flex justify-between gap-3 border-b border-border py-1"><dt className="font-sans">{label}</dt><dd>{val}</dd></div>)}</dl>}
 <p className="text-xs text-muted-fg">This is an operator-declared comparability check, not source verification, a business cause, or an approval. No report values are persisted or published.</p><Link className="text-accent underline" href="/decision-receipts">Open integrity receipt workflow</Link>
 </div>}</div></section>
}
