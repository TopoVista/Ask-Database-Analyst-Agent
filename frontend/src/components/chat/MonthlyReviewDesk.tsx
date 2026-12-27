"use client";

import { useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, FileSpreadsheet, Loader2 } from "lucide-react";
import { listConnections, getSchema } from "@/lib/api";
import { API_URL } from "@/lib/constants";
import { parseApiErrorResponse } from "@/lib/errors";
import { Button } from "@/components/ui/button";
import { isMonthlyReviewResponse, normalizePublicTable, uniquePublicTableKeys, type Review } from "@/lib/monthlyReview";

type Props = {ownerId: string; getToken: () => Promise<string | null | undefined>; isScopeCurrent: () => boolean; disabled?: boolean};
const fieldClass = "mt-1 block w-full min-w-0 rounded border border-border bg-panel-secondary px-2.5 py-2 text-sm text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60";
const periodType = /^(date|text|varchar|character varying|character|char|string)(\b|\()/i;
const numericType = /^(smallint|integer|bigint|int|numeric|decimal|real|double precision|float|serial|smallserial|bigserial)(\b|\()/i;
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
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);
  const clear = () => {setResult(null); setError(null); setConfirmed(false);};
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
  const months = columns.filter(col => periodType.test(col.type));
  const measures = columns.filter(col => numericType.test(col.type));
  const valid = Boolean(selectedConnection && mappedTable && months.some(col => col.name === monthColumn) && measures.some(col => col.name === actualColumn) && file && file.size <= 65536 && csvMonth.trim() && csvTarget.trim() && csvMonth !== csvTarget && start && end && start <= end && metric.trim() && unit.trim() && confirmed);
  async function run(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!active() || !valid || controller.current || !file || !mappedTable || disabled) return;
    const request = new AbortController(); controller.current = request;
    setRunning(true); setError(null); setResult(null);
    const data = new FormData(); data.append("file",file);
    Object.entries({connection_id:connection, schema:"public", table_name:mappedTable, month_column:monthColumn, actual_column:actualColumn, csv_month_column:csvMonth, csv_target_column:csvTarget, start_month:start, end_month:end, metric_name:metric, unit, confirm_comparable:"true"}).forEach(([key,value])=>data.append(key,value));
    try {
      const token = await getToken(); if (!active()) return;
      const response = await fetch(`${API_URL}/api/v1/documents/monthly-review`, {method:"POST", cache:"no-store", body:data, signal:request.signal, headers:token ? {Authorization:`Bearer ${token}`} : {}});
      if (!active()) return;
      if (!response.ok) throw await parseApiErrorResponse(response,{endpoint:"monthly-review",hasAttachments:true,hasConnection:true});
      const review: unknown = await response.json();
      if (!active()) return;
      if (!isMonthlyReviewResponse(review,{connectionId:connection,table:mappedTable,monthColumn,actualColumn,csvMonth,csvTarget,start,end,metric,unit,filename:file.name})) throw new Error("Review response does not match the selected evidence or has an invalid result structure.");
      setResult(review);
    } catch (err) {
      if (active() && !request.signal.aborted) setError(err instanceof Error ? err.message : "Monthly review could not be completed.");
    } finally {
      if (controller.current === request) controller.current = null;
      if (active()) setRunning(false);
    }
  }
  return <section aria-labelledby="monthly-review-heading" className="min-w-0 rounded-[6px] border border-border bg-panel p-4">
    <div className="flex items-start gap-3"><BarChart3 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-accent"/><div><h2 id="monthly-review-heading" className="text-sm font-semibold text-fg">Review actuals against targets</h2><p className="mt-1 text-xs leading-5 text-muted-fg">Select a monthly database table and your target CSV. MetricTrace compares observed months, keeps missing values visible, and shows exactly which evidence was used.</p></div></div>
    <form onSubmit={run} className="mt-4 space-y-4">
      <fieldset disabled={running || disabled} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="min-w-0 text-xs text-fg-secondary">Database connection<select className={fieldClass} value={connection} onChange={e=>{setConnection(e.target.value);setTableName("");setMonthColumn("");setActualColumn("");clear();}}><option value="">Choose an active PostgreSQL connection</option>{connections.data?.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label className="min-w-0 text-xs text-fg-secondary">Inspected table (public schema)<select className={fieldClass} disabled={!schema.data || running || disabled} value={tableName} onChange={e=>{setTableName(e.target.value);setMonthColumn("");setActualColumn("");clear();}}><option value="">Choose a table</option>{availableTables.map(name=><option key={name}>{name}</option>)}</select></label>
        <label className="min-w-0 text-xs text-fg-secondary">Database month column<select className={fieldClass} value={monthColumn} onChange={e=>{setMonthColumn(e.target.value);clear();}}><option value="">Choose text or DATE field</option>{months.map(col=><option key={col.name}>{col.name}</option>)}</select></label>
        <label className="min-w-0 text-xs text-fg-secondary">Database actual column<select className={fieldClass} value={actualColumn} onChange={e=>{setActualColumn(e.target.value);clear();}}><option value="">Choose a numeric field</option>{measures.map(col=><option key={col.name}>{col.name}</option>)}</select></label>
        <label className="min-w-0 text-xs text-fg-secondary sm:col-span-2"><FileSpreadsheet aria-hidden="true" className="mr-1 inline h-3.5 w-3.5 text-accent"/>Target CSV (64 KiB maximum)<input className={fieldClass} type="file" accept=".csv,text/csv" onChange={e=>{setFile(e.target.files?.[0]??null);clear();}}/></label>
        <label className="text-xs text-fg-secondary">CSV month header<input className={fieldClass} value={csvMonth} maxLength={128} onChange={e=>{setCsvMonth(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">CSV target header<input className={fieldClass} value={csvTarget} maxLength={128} onChange={e=>{setCsvTarget(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">First month<input className={fieldClass} type="month" value={start} onChange={e=>{setStart(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">Last month<input className={fieldClass} type="month" value={end} onChange={e=>{setEnd(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">Metric name<input className={fieldClass} placeholder="e.g. monthly revenue" maxLength={128} value={metric} onChange={e=>{setMetric(e.target.value);clear();}}/></label>
        <label className="text-xs text-fg-secondary">Unit<input className={fieldClass} placeholder="e.g. USD" maxLength={128} value={unit} onChange={e=>{setUnit(e.target.value);clear();}}/></label>
        <label className="flex items-start gap-2 text-xs leading-5 text-fg-secondary sm:col-span-2"><input type="checkbox" className="mt-1 accent-accent" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I confirm both sources use the same metric, unit, scope and calendar-month grain (one row per month).</label>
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
  const {actual,target,metric_name,unit}=result.source_evidence;
  const recent = months.slice(-12);
  const values = recent.flatMap(row=>[row.actual,row.target]).filter((item):item is number=>item!==null);
  const min=Math.min(0,...values), max=Math.max(0,...values), span=max-min || 1;
  const y=(value:number)=>18+(max-value)/span*126, zero=y(0), step=600/recent.length;
  return <section className="mt-5 border-t border-border pt-4" aria-label="Monthly review results">
    <p className="text-xs font-semibold text-accent">{result.status==="ready"?"Observed comparison":"Insufficient overlapping observations"}</p><h3 className="mt-1 text-lg font-semibold text-fg break-words">{metric_name} <span className="text-sm font-normal text-muted-fg">({unit})</span></h3>
    <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3"><div className="border-l-2 border-border pl-3"><p className="text-xs text-muted-fg">Comparable months</p><p className="text-xl font-semibold tabular-nums">{coverage.comparable_months} / {coverage.expected_months}</p></div><div className="border-l-2 border-border pl-3"><p className="text-xs text-muted-fg">Latest observed actual</p><p className="break-words text-xl font-semibold tabular-nums">{format(summary.latest_actual)}</p><p className="text-xs text-muted-fg">{summary.latest_actual_month??"No observation"}</p></div><div className="border-l-2 border-border pl-3"><p className="text-xs text-muted-fg">Largest signed gap</p><p className="break-words text-xl font-semibold tabular-nums">{format(summary.largest_absolute_target_gap_signed)}</p><p className="text-xs text-muted-fg">{summary.largest_absolute_target_gap_month??"No comparison"}</p></div></div>
    <p className="mt-4 text-xs text-muted-fg">Showing the last {recent.length} months ({recent[0]?.month} to {recent[recent.length-1]?.month}). Blank positions are missing, not zero.</p>
    <div className="mt-2 flex flex-wrap gap-3 text-xs text-fg-secondary"><span><span className="mr-1 inline-block h-2.5 w-2.5 bg-accent"/>Actual</span><span><span className="mr-1 inline-block h-2.5 w-2.5 border border-fg-secondary"/>Target</span></div>
    <svg className="mt-2 w-full" viewBox="0 0 640 176" role="img" aria-label={`Actual and target bars in ${unit}; full monthly values are in the table below.`}>
      <line x1="20" x2="620" y1={zero} y2={zero} stroke="currentColor" className="text-border"/>
      {recent.map((row,index)=>{const x=20+index*step, width=Math.min(14,step/3);return <g key={row.month}>{row.actual!==null&&<rect x={x+step/2-width-1} y={Math.min(y(row.actual),zero)} width={width} height={Math.max(1,Math.abs(y(row.actual)-zero))} fill="currentColor" className="text-accent"><title>{row.month} actual: {format(row.actual)}</title></rect>}{row.target!==null&&<rect x={x+step/2+1} y={Math.min(y(row.target),zero)} width={width} height={Math.max(1,Math.abs(y(row.target)-zero))} fill="none" stroke="currentColor" className="text-fg-secondary"><title>{row.month} target: {format(row.target)}</title></rect>}<text x={x+step/2} y="166" textAnchor="middle" fill="currentColor" fontSize="10" className="text-muted-fg">{row.month.slice(5)}</text></g>;})}
    </svg>
    <details className="mt-4 rounded border border-border p-3" open><summary className="cursor-pointer text-xs font-semibold text-fg">Complete monthly evidence table ({months.length})</summary><div className="mt-2 overflow-x-auto"><table className="w-full text-left text-xs tabular-nums"><thead className="text-muted-fg"><tr>{["Month","Actual","Target","Gap","MoM","3mo mean","DB row","CSV row"].map(name=><th key={name} className="whitespace-nowrap px-2 py-2">{name}</th>)}</tr></thead><tbody>{months.map(row=><tr key={row.month} className="border-t border-border">{[row.month,format(row.actual),format(row.target),format(row.actual_minus_target),format(row.mom_change),format(row.trailing_3mo_mean),row.evidence.actual_row??"—",row.evidence.target_row??"—"].map((cell,index)=><td key={index} className="whitespace-nowrap px-2 py-2">{cell}</td>)}</tr>)}</tbody></table></div></details>
    <details className="mt-3 rounded border border-border p-3"><summary className="cursor-pointer text-xs font-semibold text-fg">Source receipts and limitations</summary><div className="mt-2 space-y-2 text-xs leading-5 text-fg-secondary"><p className="break-words">Database: {actual.schema}.{actual.table} · {actual.month_column}, {actual.actual_column}</p><p className="break-words">CSV: {target.filename} · {target.input_rows} records · {target.month_column}, {target.target_column}</p><p className="break-all font-mono">SHA-256: {target.sha256}</p><p>{actual.snapshot}</p><ul className="list-disc space-y-1 pl-4">{[...result.limitations,...interpretation].map(item=><li key={item}>{item}</li>)}</ul></div></details>
  </section>;
}
