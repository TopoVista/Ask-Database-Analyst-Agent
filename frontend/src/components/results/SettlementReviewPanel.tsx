"use client";

import {useEffect, useRef, useState, type FormEvent} from "react";
import {FileSpreadsheet, Loader2} from "lucide-react";
import {Button} from "@/components/ui/button";
import {listConnections} from "@/lib/api";
import type {ConnectionRead} from "@/types/api";
import {API_URL} from "@/lib/constants";

const MAX_BYTES = 1024 * 1024;
const inputClass = "mt-1 block w-full min-w-0 rounded-[6px] border border-border bg-panel-secondary px-3 py-2 text-sm text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const LABELS: Record<string,string> = {observed_exact:"Observed exact amount", observed_split_exact:"Observed split exact", observed_amount_mismatch:"Observed amount mismatch", ambiguous_duplicate_payment:"Ambiguous duplicate payment", ambiguous_duplicate_payout:"Ambiguous duplicate payout", currency_mismatch:"Currency mismatch", inconsistent_timestamps:"Inconsistent timestamps", no_observed_payout:"No observed payout", unknown:"Unknown", observed_late:"Last observed payout later than 72h", observed_within_sla:"Last observed payout within 72h", right_censored:"Not yet observable", coverage_unknown:"Coverage unknown", overdue_under_caller_coverage_assumption:"Overdue if capture complete", incomplete_or_mismatched:"Incomplete or mismatched"};
const label = (value:string) => LABELS[value] ?? "Unknown";
const CLASSIFICATIONS = ["observed_exact","observed_split_exact","observed_amount_mismatch","ambiguous_duplicate_payment","ambiguous_duplicate_payout","currency_mismatch","inconsistent_timestamps","no_observed_payout"];
const TIMING = ["unknown","observed_late","observed_within_sla","right_censored","coverage_unknown","overdue_under_caller_coverage_assumption","incomplete_or_mismatched"];
const utc = (value:string) => /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?$/.test(value) ? `${value.length===16?`${value}:00`:value}Z` : "";
const amount = (v:unknown):v is string|null => v===null || (typeof v==="string" && /^-?\d+(\.\d{1,6})?$/.test(v));
const integer = (value:unknown):value is number => typeof value==="number" && Number.isInteger(value) && value>=0 && value<=500;
const object = (value:unknown): value is Record<string,unknown> => value !== null && typeof value==="object" && !Array.isArray(value);
const refs = (value:unknown,limit:number):value is number[] => Array.isArray(value) && value.every(v=>integer(v)&&v>0&&v<=limit) && new Set(value).size===value.length;

type Source = {bytes:number; sha256:string};
type ReviewCase = {payment_rows:number[]; payout_rows:number[]; classification:string; timing:string; observed_delta:string|null; currency:string|null; payment_amount:string|null; observed_payout_amount:string|null};
type Review = {status:"observed_only"|"no_observed_rows"; certified:false; scope:{coverage:string}; coverage:{payment_rows:number;payout_rows:number;payment_key_groups:number;duplicate_payout_rows:number;unmatched_payout_count:number;classification_counts:Record<string,number>}; cases:ReviewCase[]; unmatched_payout_rows:number[]; source_evidence:{payments:Source;payouts:Source;kind?:string;connection_id?:string;schema?:string;payment_table?:string;payout_table?:string}};

type DbSelection={connection_id:string;schema:string;payment_table:string;payout_table:string};
function validResult(value:unknown, scope:{start:string;end:string;through:string;asserted:boolean}, pay:Source|null, payout:Source|null, db:DbSelection|null): value is Review {
  if(!object(value)||value.certified!==false||(value.status!=="observed_only"&&value.status!=="no_observed_rows") || value.method!=="selected_feed_exact_decimal_reconciliation_v1") return false;
  const s=value.scope, c=value.coverage, evidence=value.source_evidence;
  if(!object(s)||s.window_start!==scope.start||s.window_end_exclusive!==scope.end||s.observed_through_exclusive!==scope.through||s.sla_hours!==72||s.coverage!==(scope.asserted?"caller_asserted_not_verified":"unknown")) return false;
  if(!object(evidence)||!object(evidence.payments)||!object(evidence.payouts)) return false;
  if(db){
    if(evidence.kind!=="selected_postgresql_tables"||evidence.calendar_timezone!=="UTC"||evidence.snapshot!=="repeatable_read_read_only"||Object.entries(db).some(([k,v])=>evidence[k]!==v))return false;
    if(![evidence.payments,evidence.payouts].every(e=>object(e)&&typeof e.sha256==="string"&&/^[0-9a-f]{64}$/.test(e.sha256)&&typeof e.bytes==="number"&&Number.isInteger(e.bytes)&&e.bytes>=2&&e.bytes<=MAX_BYTES))return false;
  }else if(!pay||!payout||evidence.payments.bytes!==pay.bytes||evidence.payments.sha256!==pay.sha256||evidence.payouts.bytes!==payout.bytes||evidence.payouts.sha256!==payout.sha256) return false;
  if(!object(c)||!integer(c.payment_rows)||!integer(c.payout_rows)||c.payment_rows+c.payout_rows>500||!integer(c.payment_key_groups)||!integer(c.unmatched_payout_count)||!integer(c.duplicate_payout_rows)||c.duplicate_payout_rows>c.payout_rows||!object(c.classification_counts)) return false;
  const n=c.payment_rows,m=c.payout_rows;
  if((value.status==="no_observed_rows")!==(n===0&&m===0)) return false;
  if(!Array.isArray(value.cases)||value.cases.length!==c.payment_key_groups||!refs(value.unmatched_payout_rows,m)||value.unmatched_payout_rows.length!==c.unmatched_payout_count) return false;
  const allPay:number[]=[],allPayout:number[]=[],counts:Record<string,number>={};
  for(const row of value.cases){
    if(!object(row)||!refs(row.payment_rows,n)||!row.payment_rows.length||!refs(row.payout_rows,m)||typeof row.classification!=="string"||!CLASSIFICATIONS.includes(row.classification)||typeof row.timing!=="string"||!TIMING.includes(row.timing)||![row.payment_amount,row.observed_payout_amount,row.observed_delta].every(amount)||!(row.currency===null||(typeof row.currency==="string"&&/^[A-Z]{3}$/.test(row.currency)))) return false;
    allPay.push(...row.payment_rows);allPayout.push(...row.payout_rows);counts[row.classification]=(counts[row.classification]??0)+1;
  }
  allPayout.push(...value.unmatched_payout_rows);
  return allPay.length===n&&new Set(allPay).size===n&&allPayout.length===m&&new Set(allPayout).size===m&&Object.entries(counts).every(([k,v])=>object(c.classification_counts)&&c.classification_counts[k]===v)&&Object.keys(c.classification_counts).length===Object.keys(counts).length;
}

async function source(file:File):Promise<Source>{
  const array=await crypto.subtle.digest("SHA-256",await file.arrayBuffer());
  return {bytes:file.size,sha256:Array.from(new Uint8Array(array),value=>value.toString(16).padStart(2,"0")).join("")};
}

/** Separate authenticated, stateless upload flow; never invokes the generic specialist worker. */
export function SettlementReviewPanel({getToken,isCurrent}:{getToken:()=>Promise<string|null>;isCurrent:()=>boolean}){
  const [expanded,setExpanded]=useState(false);
  return <details onToggle={event=>setExpanded(event.currentTarget.open)} className="min-w-0 rounded-[6px] border border-border bg-panel">
    <summary className="flex cursor-pointer list-none items-start gap-3 p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent md:p-5"><FileSpreadsheet aria-hidden="true" className="mt-1 h-5 w-5 shrink-0 text-accent"/><span className="min-w-0"><span className="block font-semibold text-fg">Payment &amp; settlement review</span><span className="mt-1 block text-sm leading-5 text-muted-fg">Compare selected CSV exports or PostgreSQL tables. Observed amounts only; not bank or ledger certification.</span></span><span className="ml-auto shrink-0 text-xs text-accent">{expanded?"Close review":"Open review"}</span></summary>
    {expanded&&<SettlementReviewForm getToken={getToken} isCurrent={isCurrent}/>}
  </details>;
}

function SettlementReviewForm({getToken,isCurrent}:{getToken:()=>Promise<string|null>;isCurrent:()=>boolean}){
  const mounted=useRef(false),activeRequest=useRef<AbortController|null>(null);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;activeRequest.current?.abort();};},[]);
  const [mode,setMode]=useState<"csv"|"db">("csv"),[connections,setConnections]=useState<ConnectionRead[]>([]);
  const [selection,setSelection]=useState<DbSelection>({connection_id:"",schema:"public",payment_table:"",payout_table:""});
  const [connectionError,setConnectionError]=useState(false);
  useEffect(()=>{if(mode!=="db")return;let active=true;setConnections([]);setConnectionError(false);
    getToken().then(token=>listConnections(token)).then(rows=>{if(active&&isCurrent())setConnections(rows.filter(row=>row.is_active&&["postgres","postgresql"].includes(row.db_type.toLowerCase())));})
      .catch(()=>{if(active&&isCurrent())setConnectionError(true);});return()=>{active=false;};
  // Reload only when switching input mode. The owner-keyed workbench handles identity changes.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[mode]);
  const [payments,setPayments]=useState<File|null>(null),[payouts,setPayouts]=useState<File|null>(null);
  const [start,setStart]=useState(""),[end,setEnd]=useState(""),[through,setThrough]=useState("");
  const [confirmed,setConfirmed]=useState(false),[asserted,setAsserted]=useState(false),[running,setRunning]=useState(false),[error,setError]=useState<string|null>(null),[result,setResult]=useState<Review|null>(null);
  const changed=()=>{setResult(null);setError(null);setConfirmed(false);setAsserted(false);};
  const size=(payments?.size??0)+(payouts?.size??0);
  const dbReady=connections.some(c=>c.id===selection.connection_id)&&[selection.schema,selection.payment_table,selection.payout_table].every(v=>/^[A-Za-z_][A-Za-z0-9_]{0,62}$/.test(v))&&selection.payment_table!==selection.payout_table;
  const ready=(mode==="db"?dbReady:!!payments&&!!payouts&&payments.size>0&&payouts.size>0&&size<=MAX_BYTES)&&confirmed&&!!utc(start)&&!!utc(end)&&!!utc(through)&&utc(start)<utc(end)&&utc(end)<=utc(through);
  async function run(event:FormEvent<HTMLFormElement>){
    event.preventDefault();if(!ready||!mounted.current||!isCurrent()||activeRequest.current)return;
    const controller=new AbortController();activeRequest.current=controller;setRunning(true);setError(null);setResult(null);
    const scope={start:utc(start),end:utc(end),through:utc(through),asserted};
    const active=()=>mounted.current&&isCurrent()&&!controller.signal.aborted;
    try{
      const db=mode==="db"?{...selection}:null;
      const [token,pay,payout]=await Promise.all([getToken(),db?null:source(payments!),db?null:source(payouts!)]);if(!active())return;
      const fields={window_start:scope.start,window_end:scope.end,observed_through:scope.through};
      const data=new FormData();
      if(!db){data.append("payments",payments!);data.append("payouts",payouts!);Object.entries({...fields,confirm_selected_feeds:"true",assert_complete_observation:String(scope.asserted)}).forEach(([key,value])=>data.append(key,value));}
      const headers:Record<string,string>=token?{Authorization:`Bearer ${token}`}:{};
      if(db)headers["Content-Type"]="application/json";
      const response=await fetch(`${API_URL}/api/v1/analytics/settlement-review${db?"/database":""}`,{method:"POST",body:db?JSON.stringify({...db,...fields,confirm_selected_feeds:true,assert_complete_observation:scope.asserted}):data,signal:controller.signal,cache:"no-store",headers});if(!active())return;
      if(!response.ok)throw new Error(response.status===401?"Sign in to review the selected exports.":response.status===413?"Combined exports exceed the size limit.":response.status===422?"Check required feed fields, UTC windows, decimal values and the 500-row combined cap.":"The review could not be completed. Try again later.");
      const value:unknown=await response.json();if(!active())return;
      if(!validResult(value,scope,pay,payout,db))throw new Error("Result evidence does not match the selected inputs.");setResult(value);
    }catch(err){if(active())setError(err instanceof Error?err.message:"Review could not be completed.");}
    finally{if(activeRequest.current===controller)activeRequest.current=null;if(active())setRunning(false);}
  }
  return <>
    <form onSubmit={run} className="space-y-4 border-t border-border p-4 md:p-5">
      <fieldset disabled={running} className="grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-2">
        <label className="sm:col-span-2 text-xs text-fg-secondary">Source type<select className={inputClass} value={mode} onChange={e=>{setMode(e.target.value==="db"?"db":"csv");setSelection({connection_id:"",schema:"public",payment_table:"",payout_table:""});changed();}}><option value="csv">CSV exports</option><option value="db">PostgreSQL tables</option></select></label>
        {mode==="db"?<>
          <label className="sm:col-span-2 text-xs text-fg-secondary">Owned PostgreSQL connection<select className={inputClass} value={selection.connection_id} onChange={e=>{setSelection({...selection,connection_id:e.target.value});changed();}}><option value="">Select connection</option>{connections.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
          {connectionError&&<p role="alert" className="sm:col-span-2 text-xs text-danger">Unable to load owned connections. Reopen the review to retry.</p>}
          {([["schema","Schema"],["payment_table","Successful payment table"],["payout_table","Successful payout table"]] as const).map(([field,label])=><label key={field} className="text-xs text-fg-secondary">{label}<input className={inputClass} maxLength={63} value={selection[field]} onChange={e=>{setSelection({...selection,[field]:e.target.value});changed();}}/></label>)}
          <p className="sm:col-span-2 text-xs text-muted-fg">Use two distinct base tables with exact columns: payments <code>payment_id, amount, currency, captured_at</code>; payouts <code>payout_id, payment_id, amount, currency, settled_at</code>. Numeric amounts must be exact and timestamps timezone-aware. No status filter is inferred; select successful feeds only. Only the selected UTC windows are read, up to 500 combined rows; no partial results.</p>
        </>:<>
        <label className="min-w-0 text-xs text-fg-secondary">Successful payments CSV<br/><code className="block break-all text-[11px] text-muted-fg">payment_id,amount,currency,captured_at</code><input className={inputClass} type="file" accept=".csv,text/csv" onChange={e=>{setPayments(e.target.files?.[0]??null);changed();}}/></label>
        <label className="min-w-0 text-xs text-fg-secondary">Successful payouts CSV<br/><code className="block break-all text-[11px] text-muted-fg">payout_id,payment_id,amount,currency,settled_at</code><input className={inputClass} type="file" accept=".csv,text/csv" onChange={e=>{setPayouts(e.target.files?.[0]??null);changed();}}/></label>
        <p className="sm:col-span-2 text-xs leading-5 text-muted-fg">Use these exact headers and decimal amounts without currency symbols. Supply UTC timestamps ending in Z. Combined limit: 500 rows and 1 MiB. A header-only export is valid if no rows were observed.</p></>}
        <label className="text-xs text-fg-secondary">Payment window start (UTC)<input className={inputClass} type="datetime-local" step="1" value={start} onChange={e=>{setStart(e.target.value);changed();}}/></label>
        <label className="text-xs text-fg-secondary">Payment window end, exclusive (UTC)<input className={inputClass} type="datetime-local" step="1" value={end} onChange={e=>{setEnd(e.target.value);changed();}}/></label>
        <label className="text-xs text-fg-secondary sm:col-span-2">Payout observed-through, exclusive (UTC)<input className={inputClass} type="datetime-local" step="1" value={through} onChange={e=>{setThrough(e.target.value);changed();}}/></label>
        <label className="flex items-start gap-2 text-xs leading-5 text-fg-secondary sm:col-span-2"><input className="mt-1 accent-accent" type="checkbox" checked={confirmed} onChange={e=>{setConfirmed(e.target.checked);setResult(null);}}/>{mode==="db"?"I confirm these tables contain successful payment and payout feeds for my intended scope, with the required canonical columns.":"I selected successful payments and payouts for the intended scope; these files contain only records in the selected windows."}</label>
        <label className="flex items-start gap-2 text-xs leading-5 text-fg-secondary sm:col-span-2"><input className="mt-1 accent-accent" type="checkbox" checked={asserted} onChange={e=>{setAsserted(e.target.checked);setResult(null);}}/>Optional: I assert payout capture is complete through the cutoff. MetricTrace does not independently certify this.</label>
      </fieldset>
      <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4"><Button type="submit" disabled={!ready||running} className="w-full sm:w-auto">{running?<Loader2 aria-hidden="true" className="h-4 w-4 motion-safe:animate-spin"/>:<FileSpreadsheet aria-hidden="true" className="h-4 w-4"/>}{running?"Reviewing…":"Review observed settlements"}</Button><p className="text-xs text-muted-fg" role="status">{mode==="db"?"Read-only database snapshot · no external model calls":size>MAX_BYTES?"Combined files exceed 1 MiB.":"Read-only calculation · no database or external model calls"}</p></div>
      {error&&<p role="alert" className="break-words text-sm text-danger">{error}</p>}
    </form>
    {result&&<section aria-label="Observed settlement results" className="space-y-4 border-t border-border p-4 md:p-5"><p className="text-sm font-semibold text-fg">Observed result · not certified</p><p className="text-xs leading-5 text-muted-fg">{result.status==="no_observed_rows"?"No rows were observed in either input. This is not evidence of zero economic activity.":`${result.coverage.payment_rows} payment rows · ${result.coverage.payout_rows} payout rows · ${result.coverage.payment_key_groups} payment key groups`} Coverage: {result.scope.coverage==="unknown"?"unknown":"caller asserted, not verified"}.</p>
      <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{Object.entries(result.coverage.classification_counts).map(([key,count])=><li className="rounded-[6px] border border-border bg-panel-secondary p-3 text-sm text-fg-secondary" key={key}><strong className="mr-2 text-fg">{count}</strong>{label(key)}</li>)}</ul>
      <p className="text-xs text-muted-fg">{result.coverage.unmatched_payout_count} unmatched payout rows (may reference payments outside the selected window). {result.coverage.duplicate_payout_rows} rows use duplicate payout IDs.</p>
      {result.cases.length>0&&<div className="min-w-0 overflow-x-auto" tabIndex={0} aria-label="Scrollable payment cases"><table className="w-full text-left text-xs"><caption className="sr-only">Observed payment key cases with input row references</caption><thead className="border-b border-border text-muted-fg"><tr>{["Input rows P / S","Observed classification","Timing","Currency","Payment amount","Payout amount","Payout minus payment"].map(h=><th className="whitespace-nowrap p-2 font-medium" scope="col" key={h}>{h}</th>)}</tr></thead><tbody>{result.cases.map((row,index)=><tr key={index} className="border-b border-border text-fg-secondary"><td className="p-2 text-fg max-w-[180px] break-words">{row.payment_rows.join(", ")} / {row.payout_rows.join(", ")||"—"}</td><td className="p-2">{label(row.classification)}</td><td className="p-2">{label(row.timing)}</td><td className="p-2">{row.currency??"—"}</td><td className="p-2 font-mono">{row.payment_amount??"—"}</td><td className="p-2 font-mono">{row.observed_payout_amount??"—"}</td><td className="p-2 font-mono">{row.observed_delta??"—"}</td></tr>)}</tbody></table></div>}
      <p className="text-xs leading-5 text-muted-fg">Row numbers are one-based input evidence. Unobserved amounts are not zero. Timing compares the last observed matching payout with the capture timestamp. No identifier is returned, no FX, fees or refunds are inferred.</p><div className="space-y-1 break-all font-mono text-[11px] text-muted-fg">{result.source_evidence.kind==="selected_postgresql_tables"&&<p>Selected tables: {result.source_evidence.schema}.{result.source_evidence.payment_table} / {result.source_evidence.schema}.{result.source_evidence.payout_table} (canonical selected-row digests)</p>}<p>Payment SHA-256: {result.source_evidence.payments.sha256}</p><p>Payout SHA-256: {result.source_evidence.payouts.sha256}</p></div>
    </section>}
  </>;
}
