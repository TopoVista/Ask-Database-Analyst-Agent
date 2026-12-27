"use client";

import { useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, FileSpreadsheet, Loader2 } from "lucide-react";
import { listConnections, getSchema, listPlugins, executePluginAction } from "@/lib/api";
import { API_URL } from "@/lib/constants";
import { parseApiErrorResponse } from "@/lib/errors";
import { Button } from "@/components/ui/button";
import { isMonthlyReviewResponse, normalizePublicTable, uniquePublicTableKeys, type Review, type DriveFileChoice, normalizeDriveChoices, type AggregationMode, eligibleReviewPeriod, eligibleReviewMeasure, transactionReviewFields, validReviewRange } from "@/lib/monthlyReview";

type Props = {ownerId: string; getToken: () => Promise<string | null | undefined>; isScopeCurrent: () => boolean; disabled?: boolean};
const fieldClass = "mt-1 block w-full min-w-0 rounded border border-border bg-panel-secondary px-2.5 py-2 text-sm text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60";
const format = (value: number | null) => value === null ? "—" : value.toLocaleString(undefined, {maximumFractionDigits: 6});

export function MonthlyReviewDesk(props: Props) {
  return props.ownerId ? <MonthlyReviewForm key={props.ownerId} {...props} /> : null;
}

function MonthlyReviewForm({ownerId, getToken, isScopeCurrent, disabled}: Props) {
  const mounted = useRef(false);
  const controller = useRef<AbortController | null>(null);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => {mounted.current = false; controller.current?.abort();};
  }, []);
  const active = () => mounted.current && isScopeCurrent();
  const [connection, setConnection] = useState("");
  const [tableName, setTableName] = useState("");
  const [aggregation,setAggregation]=useState<AggregationMode>("monthly");
  const [transactionConfirmed,setTransactionConfirmed]=useState(false);
  const [monthColumn, setMonthColumn] = useState("");
  const [actualColumn, setActualColumn] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [csvMonth, setCsvMonth] = useState("month");
  const [csvTarget, setCsvTarget] = useState("target");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [metric, setMetric] = useState("");
  const [unit, setUnit] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [driveEnabled,setDriveEnabled]=useState(false);
  const [driveSearch,setDriveSearch]=useState("");
  const [driveChoices,setDriveChoices]=useState<DriveFileChoice[]>([]);
  const [driveId,setDriveId]=useState("");
  const [driveConsent,setDriveConsent]=useState(false);
  const [driveSearching,setDriveSearching]=useState(false);
  const [driveError,setDriveError]=useState<string|null>(null);
  const driveSequence=useRef(0);
  const selectedDrive=driveChoices.find(item=>item.id===driveId);
  const driveReady=!driveEnabled||Boolean(selectedDrive&&driveConsent&&!driveSearching);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);
  const clear = () => {setResult(null); setError(null); setConfirmed(false);setTransactionConfirmed(false);};
  const connections = useQuery({queryKey:["monthly-review-connections", ownerId], retry:false, queryFn: async () => {
    const token = await getToken(); if (!active()) throw new Error("Account changed.");
    const items = await listConnections(token); if (!active()) throw new Error("Account changed.");
    return items.filter(item => item.is_active && ["postgres", "postgresql"].includes(item.db_type.toLowerCase()));
  }});
  const selectedConnection = connections.data?.find(item => item.id === connection);
  const schema = useQuery({queryKey:["monthly-review-schema", ownerId, connection], enabled:Boolean(selectedConnection), retry:false, queryFn: async () => {
    const token = await getToken(); if (!active()) throw new Error("Account changed.");
    const data = await getSchema(connection, token); if (!active()) throw new Error("Account changed."); return data.schema;
  }});
  const tables = schema.data?.tables ?? {};
  const availableTables=uniquePublicTableKeys(Object.keys(tables));
  const mappedTable=availableTables.includes(tableName) ? normalizePublicTable(tableName) : null;
  const columns = mappedTable ? tables[tableName]?.columns ?? [] : [];
  const months = columns.filter(col => eligibleReviewPeriod(col.type,aggregation));
  const measures = columns.filter(col => eligibleReviewMeasure(col.type,aggregation));
  const transactionFields=transactionReviewFields(aggregation,transactionConfirmed);
  const valid = Boolean(selectedConnection && mappedTable && months.some(col => col.name === monthColumn) && (aggregation==="count"||measures.some(col => col.name === actualColumn)) && transactionFields!==null && file && file.size <= 65536 && csvMonth.trim() && csvTarget.trim() && csvMonth !== csvTarget && validReviewRange(start,end,aggregation) && metric.trim() && unit.trim() && confirmed && driveReady);
  function resetDriveSelection(){driveSequence.current++;setDriveChoices([]);setDriveId("");setDriveConsent(false);setDriveSearching(false);setDriveError(null);setResult(null);setError(null);}
  async function findDrive(){
    if(!active()||!driveEnabled||driveSearching||running||disabled||!driveSearch.trim())return;
    const sequence=++driveSequence.current;
    setDriveChoices([]);setDriveId("");setDriveConsent(false);setDriveSearching(true);setDriveError(null);setResult(null);
    try{
      const token=await getToken();if(!active()||sequence!==driveSequence.current)return;
      const plugins=await listPlugins(token);if(!active()||sequence!==driveSequence.current)return;
      const drive=plugins.find(item=>item.id==="gdrive");
      if(!drive?.connected||!drive.capabilities.includes("read_text_file"))throw new Error("Drive text access is not verified. Reconnect Google Drive from Plugins, or remove this optional source.");
      const response=await executePluginAction("gdrive","search_files",{query:driveSearch.trim(),max_results:5},token);
      if(!active()||sequence!==driveSequence.current)return;
      if(!response.success||response.plugin_id!=="gdrive"||response.action!=="search_files")throw new Error("Drive file lookup was not successful.");
      const choices=normalizeDriveChoices(response.items);setDriveChoices(choices);
      if(!choices.length)setDriveError("No downloadable TXT or native Google Docs matches were returned. Use an exact filename prefix.");
    }catch(err){if(active()&&sequence===driveSequence.current)setDriveError(err instanceof Error?err.message:"Drive lookup failed.");}
    finally{if(active()&&sequence===driveSequence.current)setDriveSearching(false);}
  }
  async function run(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!active() || !valid || controller.current || !file || !mappedTable || !transactionFields || disabled) return;
    const request = new AbortController(); controller.current = request;
    setRunning(true); setError(null); setResult(null);
    const data = new FormData(); data.append("file",file);
    Object.entries({connection_id:connection, schema:"public", table_name:mappedTable, month_column:monthColumn, actual_column:aggregation==="count"?"":actualColumn, csv_month_column:csvMonth, csv_target_column:csvTarget, start_month:start, end_month:end, metric_name:metric, unit, confirm_comparable:"true", ...transactionFields}).forEach(([key,value])=>data.append(key,value));
    if(driveEnabled&&selectedDrive&&driveConsent){Object.entries({drive_file_id:selectedDrive.id,drive_expected_name:selectedDrive.name,drive_expected_version:selectedDrive.version,drive_content_read_confirmed:"true"}).forEach(([key,value])=>data.append(key,value));}
    try {
      const token = await getToken(); if (!active()) return;
      const response = await fetch(`${API_URL}/api/v1/documents/monthly-review`, {method:"POST", cache:"no-store", body:data, signal:request.signal, headers:token ? {Authorization:`Bearer ${token}`} : {}});
      if (!active()) return;
      if (!response.ok) throw await parseApiErrorResponse(response,{endpoint:"monthly-review",hasAttachments:true,hasConnection:true});
      const review: unknown = await response.json();
      if (!active()) return;
      if (!isMonthlyReviewResponse(review,{connectionId:connection,table:mappedTable,monthColumn,actualColumn:aggregation==="count"?"":actualColumn,aggregation,csvMonth,csvTarget,start,end,metric,unit,filename:file.name,drive:driveEnabled?selectedDrive:undefined})) throw new Error("Review response does not match the selected evidence or has an invalid result structure.");
      setResult(review);
    } catch (err) {
      if (active() && !request.signal.aborted) setError(err instanceof Error ? err.message : "Monthly review could not be completed.");
    } finally {
      if (controller.current === request) controller.current = null;
      if (active()) setRunning(false);
    }
  }
  return <section aria-labelledby="monthly-review-heading" className="min-w-0 rounded-[6px] border border-border bg-panel p-4">
    <div className="flex items-start gap-3"><BarChart3 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-accent"/><div><h2 id="monthly-review-heading" className="text-sm font-semibold text-fg">Review actuals against targets</h2><p className="mt-1 text-xs leading-5 text-muted-fg">Select a monthly table or compute monthly totals from transactions, then compare with your target CSV. Optionally add one exact Drive document for dated business context. Numeric comparisons use only database and CSV observations.</p></div></div>
    <form onSubmit={run} className="mt-4 space-y-4">
      <fieldset disabled={running || disabled} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="min-w-0 text-xs text-fg-secondary">Database connection<select aria-label="Database connection" className={fieldClass} value={connection} onChange={e=>{setConnection(e.target.value);setTableName("");setMonthColumn("");setActualColumn("");clear();}}><option value="">Choose an active PostgreSQL connection</option>{connections.data?.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label className="min-w-0 text-xs text-fg-secondary">Inspected table (public schema)<select aria-label="Inspected table (public schema)" className={fieldClass} disabled={!schema.data || running || disabled} value={tableName} onChange={e=>{setTableName(e.target.value);setMonthColumn("");setActualColumn("");clear();}}><option value="">Choose a table</option>{availableTables.map(name=><option key={name}>{name}</option>)}</select></label>
        <label className="min-w-0 text-xs text-fg-secondary sm:col-span-2">Actuals calculation<select aria-label="Actuals calculation" className={fieldClass} value={aggregation} onChange={e=>{setAggregation(e.target.value as AggregationMode);setMonthColumn("");setActualColumn("");clear();}}><option value="monthly">Use existing monthly values</option><option value="sum">SUM transaction amounts by month</option><option value="count">COUNT transaction rows by month</option></select></label>
        <label className="min-w-0 text-xs text-fg-secondary">{aggregation==="monthly"?"Database month column":"Transaction date or timestamp"}<select aria-label={aggregation==="monthly"?"Database month column":"Transaction date or timestamp"} className={fieldClass} value={monthColumn} onChange={e=>{setMonthColumn(e.target.value);clear();}}><option value="">{aggregation==="monthly"?"Choose text or DATE field":"Choose DATE or timestamp field"}</option>{months.map(col=><option key={col.name}>{col.name}</option>)}</select></label>
        {aggregation!=="count"&&<label className="min-w-0 text-xs text-fg-secondary">{aggregation==="monthly"?"Database actual column":"Transaction SUM measure"}<select aria-label={aggregation==="monthly"?"Database actual column":"Transaction SUM measure"} className={fieldClass} value={actualColumn} onChange={e=>{setActualColumn(e.target.value);clear();}}><option value="">{aggregation==="monthly"?"Choose a numeric field":"Choose an exact integer or decimal field"}</option>{measures.map(col=><option key={col.name}>{col.name}</option>)}</select></label>}
        <label className="min-w-0 text-xs text-fg-secondary sm:col-span-2"><FileSpreadsheet aria-hidden="true" className="mr-1 inline h-3.5 w-3.5 text-accent"/>Target CSV (64 KiB maximum)<input className={fieldClass} type="file" accept=".csv,text/csv" onChange={e=>{setFile(e.target.files?.[0]??null);clear();}}/></label>
        <label className="text-xs text-fg-secondary">CSV month header<input className={fieldClass} value={csvMonth} maxLength={128} onChange={e=>{setCsvMonth(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">CSV target header<input className={fieldClass} value={csvTarget} maxLength={128} onChange={e=>{setCsvTarget(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">First month<input className={fieldClass} type="month" value={start} onChange={e=>{setStart(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">Last month<input className={fieldClass} type="month" value={end} onChange={e=>{setEnd(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">Metric name<input className={fieldClass} placeholder="e.g. monthly revenue" maxLength={128} value={metric} onChange={e=>{setMetric(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">Unit<input className={fieldClass} placeholder="e.g. USD" maxLength={128} value={unit} onChange={e=>{setUnit(e.target.value);clear();}}/></label>
        {aggregation!=="monthly"&&<div className="sm:col-span-2 rounded border border-border px-3 py-2.5"><p className="text-xs font-semibold text-fg">UTC calendar · {aggregation==="sum"?"sum selected amounts":"count selected rows"}</p><p className="mt-1 text-xs leading-5 text-muted-fg">Only this table and date range. Maximum 10,000 source rows; larger reviews are refused. {aggregation==="sum"?"Months with null measures are withheld, not zero.":"COUNT is source rows, not distinct entities."} No inferred joins, filters, currency conversion or deduplication.</p><label className="mt-2 flex items-start gap-2 text-xs leading-5 text-fg-secondary"><input type="checkbox" className="mt-1 accent-accent" checked={transactionConfirmed} onChange={e=>{setTransactionConfirmed(e.target.checked);setResult(null);setError(null);}}/>I confirm each source row is one intended transaction, matching scope and unit, and DATE/UTC timestamps use UTC (timestamps without timezone are already UTC).</label></div>}
        <label className="flex items-start gap-2 text-xs leading-5 text-fg-secondary sm:col-span-2"><input type="checkbox" className="mt-1 accent-accent" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>{aggregation==="monthly"?"I confirm both sources use the same metric, unit, scope and calendar-month grain (one row per month).":"I confirm these calculated monthly actuals and CSV targets use the same metric, unit/currency, scope and calendar months (one CSV record per month)."}</label>
        <div className="space-y-3 rounded border border-border p-3 sm:col-span-2">
          <label className="flex items-start gap-2 text-xs leading-5 text-fg-secondary"><input type="checkbox" className="mt-1 accent-accent" checked={driveEnabled} onChange={e=>{setDriveEnabled(e.target.checked);resetDriveSelection();}}/>Add one optional Google Drive context document</label>
          {driveEnabled&&<><p className="text-xs leading-5 text-muted-fg">Search file names only, then choose one exact TXT or native Google Docs version. Only lines beginning with YYYY-MM or YYYY-MM-DD can contribute context. Document text is not an actual or target, and cannot prove causation.</p>
            <label className="block text-xs text-fg-secondary">Drive filename prefix<input className={fieldClass} maxLength={60} value={driveSearch} onChange={e=>{setDriveSearch(e.target.value);resetDriveSelection();}} placeholder="e.g. October operations review"/></label>
            <Button type="button" variant="outline" disabled={driveSearching||!driveSearch.trim()} onClick={findDrive}>{driveSearching?"Finding files…":"Find matching files"}</Button>
            {driveChoices.length>0&&<label className="block text-xs text-fg-secondary">Select exact Drive file<select aria-label="Select exact Drive file" className={fieldClass} value={driveId} onChange={e=>{setDriveId(e.target.value);setDriveConsent(false);setResult(null);}}><option value="">Choose a matched file and version</option>{driveChoices.map(item=><option key={item.id} value={item.id}>{item.name} · v{item.version}</option>)}</select></label>}
            {selectedDrive&&<label className="flex items-start gap-2 text-xs leading-5 text-fg-secondary"><input type="checkbox" className="mt-1 accent-accent" checked={driveConsent} onChange={e=>{setDriveConsent(e.target.checked);setResult(null);}}/>Read the selected file version and show bounded dated quotations in this review. No content is sent to a model or saved.</label>}
            {driveSearching&&<p role="status" className="text-xs text-muted-fg">Retrieving matching metadata only…</p>}{driveError&&<p role="alert" className="break-words text-xs text-danger">{driveError}</p>}
          </>}
        </div>
      </fieldset>
      <div className="flex flex-col gap-2 border-t border-border pt-3 sm:flex-row sm:items-center"><Button type="submit" size="lg" disabled={!valid || running || disabled} className="w-full shrink-0 sm:w-auto motion-reduce:transition-none">{running?<Loader2 aria-hidden="true" className="h-4 w-4 motion-safe:animate-spin"/>:<BarChart3 aria-hidden="true" className="h-4 w-4"/>}{running?"Comparing evidence…":"Run monthly review"}</Button><p role="status" className="text-xs leading-5 text-muted-fg">{connections.isLoading?"Loading connections…":schema.isFetching?"Inspecting selected schema…":connections.isError?"Could not load connections; retry below.":schema.isError?"Could not inspect the selected connection; retry below.":file && file.size>65536?"CSV exceeds the 64 KiB limit.":running?"Reading only selected monthly columns…":"Read-only. No files or review will be saved."}</p></div>
      {(connections.isError || schema.isError) && <button type="button" className="text-xs text-accent underline underline-offset-2" onClick={()=>connections.isError?connections.refetch():schema.refetch()}>Retry source lookup</button>}
      {error && <p role="alert" className="break-words text-xs text-danger">{error}</p>}
    </form>
    {result && <MonthlyEvidence result={result}/>}
  </section>;
}

function MonthlyEvidence({result}:{result:Review}) {
  const {months,coverage,summary,interpretation}=result.artifact.data;
  const {actual,target,metric_name,unit,drive_context}=result.source_evidence;
  const transaction=actual.aggregation==="sum"||actual.aggregation==="count"?actual:null;
  const monthReceipts=new Map((transaction?.monthly_row_counts??[]).map(row=>[row.month,row]));
  const withheld=transaction?.monthly_row_counts?.filter(row=>row.actual_withheld).length??0;
  const recent = months.slice(-12);
  const values = recent.flatMap(row=>[row.actual,row.target]).filter((item):item is number=>item!==null);
  const min=Math.min(0,...values), max=Math.max(0,...values), span=max-min || 1;
  const y=(value:number)=>18+(max-value)/span*126, zero=y(0), step=600/recent.length;
  return <section className="mt-5 border-t border-border pt-4" aria-label="Monthly review results">
    <p className="text-xs font-semibold text-accent">{result.status==="ready"?"Observed comparison":"Insufficient overlapping observations"}</p><h3 className="mt-1 text-lg font-semibold text-fg break-words">{metric_name} <span className="text-sm font-normal text-muted-fg">({unit})</span></h3>
    <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3"><div className="border-l-2 border-border pl-3"><p className="text-xs text-muted-fg">Comparable months</p><p className="text-xl font-semibold tabular-nums">{coverage.comparable_months} / {coverage.expected_months}</p></div><div className="border-l-2 border-border pl-3"><p className="text-xs text-muted-fg">Latest observed actual</p><p className="break-words text-xl font-semibold tabular-nums">{format(summary.latest_actual)}</p><p className="text-xs text-muted-fg">{summary.latest_actual_month??"No observation"}</p></div><div className="border-l-2 border-border pl-3"><p className="text-xs text-muted-fg">Largest signed gap</p><p className="break-words text-xl font-semibold tabular-nums">{format(summary.largest_absolute_target_gap_signed)}</p><p className="text-xs text-muted-fg">{summary.largest_absolute_target_gap_month??"No comparison"}</p></div></div>
    {transaction&&<div className="mt-3 border-l-2 border-accent pl-3"><p className="text-xs font-semibold text-fg">{transaction.aggregation==="sum"?"Monthly sum of transaction amounts":"Monthly count of source rows"} · UTC</p><p className="mt-1 text-xs leading-5 text-fg-secondary">{transaction.source_rows?.toLocaleString()} source rows included. {transaction.aggregation==="sum"?`${withheld} ${withheld===1?"month":"months"} withheld because amounts were missing.`:"Each source row counted once; not distinct entities."} Months with no rows remain missing.</p></div>}
    <p className="mt-4 text-xs text-muted-fg">Showing the last {recent.length} months ({recent[0]?.month} to {recent[recent.length-1]?.month}). Blank positions are missing, not zero.</p>
    <div className="mt-2 flex flex-wrap gap-3 text-xs text-fg-secondary"><span><span className="mr-1 inline-block h-2.5 w-2.5 bg-accent"/>Actual</span><span><span className="mr-1 inline-block h-2.5 w-2.5 border border-fg-secondary"/>Target</span></div>
    <svg className="mt-2 w-full" viewBox="0 0 640 176" role="img" aria-label={`Actual and target bars in ${unit}; full monthly values are in the table below.`}>
      <line x1="20" x2="620" y1={zero} y2={zero} stroke="currentColor" className="text-border"/>
      {recent.map((row,index)=>{const x=20+index*step, width=Math.min(14,step/3);return <g key={row.month}>{row.actual!==null&&<rect x={x+step/2-width-1} y={Math.min(y(row.actual),zero)} width={width} height={Math.max(1,Math.abs(y(row.actual)-zero))} fill="currentColor" className="text-accent"><title>{row.month} actual: {format(row.actual)}</title></rect>}{row.target!==null&&<rect x={x+step/2+1} y={Math.min(y(row.target),zero)} width={width} height={Math.max(1,Math.abs(y(row.target)-zero))} fill="none" stroke="currentColor" className="text-fg-secondary"><title>{row.month} target: {format(row.target)}</title></rect>}<text x={x+step/2} y="166" textAnchor="middle" fill="currentColor" fontSize="10" className="text-muted-fg">{row.month.slice(5)}</text></g>;})}
    </svg>
    <details className="mt-4 rounded border border-border p-3" open><summary className="cursor-pointer text-xs font-semibold text-fg">Complete monthly evidence table ({months.length})</summary><div className="mt-2 overflow-x-auto"><table className="w-full text-left text-xs tabular-nums"><thead className="text-muted-fg"><tr>{["Month","Actual","Target","Gap","MoM","3mo mean",...(transaction?["Source rows","Null measures","DB aggregate row"]:["DB row"]),"CSV row"].map(name=><th key={name} className="whitespace-nowrap px-2 py-2">{name}</th>)}</tr></thead><tbody>{months.map(row=><tr key={row.month} className="border-t border-border">{[row.month,monthReceipts.get(row.month)?.actual_withheld?"Withheld":format(row.actual),format(row.target),format(row.actual_minus_target),format(row.mom_change),format(row.trailing_3mo_mean),...(transaction?[monthReceipts.get(row.month)?.source_rows??"—",monthReceipts.get(row.month)?.null_measure_rows??"—"]:[]),row.evidence.actual_row??"—",row.evidence.target_row??"—"].map((cell,index)=><td key={index} className="whitespace-nowrap px-2 py-2">{cell}</td>)}</tr>)}</tbody></table></div></details>
    {drive_context&&<section className="mt-4 rounded border border-border p-3" aria-label="Drive context evidence"><h4 className="text-sm font-semibold text-fg">Dated Drive context</h4><p className="mt-1 break-words text-xs text-muted-fg">{drive_context.provenance.name} · version {drive_context.provenance.version}</p><p className="mt-2 text-xs leading-5 text-fg-secondary">{drive_context.interpretation}</p>{drive_context.excerpts.length?<ul className="mt-3 space-y-3">{drive_context.excerpts.map(e=><li key={e.line_number}><p className="text-xs font-semibold text-fg">{e.month} · source line {e.line_number}</p><blockquote className="mt-1 break-words border-l-2 border-border pl-3 text-xs leading-5 text-fg-secondary">{e.excerpt}{e.truncated?"… [excerpt shortened]":""}</blockquote></li>)}</ul>:<p className="mt-2 text-xs text-muted-fg">No unambiguous year-qualified lines in this review period. No Drive context was used to explain gaps.</p>}{drive_context.omitted_lines>0&&<p className="mt-2 text-xs text-muted-fg">{drive_context.omitted_lines} additional matching lines omitted by the bounded excerpt limit.</p>}<p className="mt-2 break-all font-mono text-xs text-muted-fg">SHA-256: {drive_context.provenance.content_sha256}</p></section>}
    <details className="mt-3 rounded border border-border p-3"><summary className="cursor-pointer text-xs font-semibold text-fg">Source receipts and limitations</summary><div className="mt-2 space-y-2 text-xs leading-5 text-fg-secondary"><p className="break-words">Database: {actual.schema}.{actual.table} · {actual.month_column}{actual.actual_column?`, ${actual.actual_column}`:""}</p><p className="break-words">CSV: {target.filename} · {target.input_rows} records · {target.month_column}, {target.target_column}</p><p className="break-all font-mono">SHA-256: {target.sha256}</p><p>{actual.snapshot}</p>{transaction&&<ul className="list-disc space-y-1 pl-4">{[transaction.row_reference,transaction.range_policy,transaction.null_timestamp_policy,transaction.duplicate_policy,transaction.null_measure_policy].map(item=><li key={item}>{item}</li>)}</ul>}<ul className="list-disc space-y-1 pl-4">{[...result.limitations,...interpretation].map(item=><li key={item}>{item}</li>)}</ul></div></details>
  </section>;
}
