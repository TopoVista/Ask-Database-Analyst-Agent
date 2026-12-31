"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ArrowRight, Download, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { classifyDailyEntry } from "@/lib/dailyInbox";
import type { DailyMetricEntry, DailyMetricInbox as Inbox } from "@/lib/api";

const EMPTY_ENTRIES: DailyMetricEntry[] = [];

function formatDate(value?: string | null) {
  if (!value) return "None recorded";
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date.toLocaleString() : "Unavailable";
}
function exportDigest(entries: DailyMetricEntry[], hasMore: boolean, checkedAt: number) {
  const lines = [
    "MetricTrace | Internal daily metric check digest",
    "Fetched: " + new Date(checkedAt).toISOString(),
    "Contains only recorded metric-level values. Verify evidence and intended recipients before forwarding.",
    "Thresholds are absolute metric levels, not change amounts; no cause or publication is implied.",
    ...(hasMore ? ["Bounded inbox; additional schedules are not in this digest."] : []),
    ...entries.flatMap(entry => {
      const summary = classifyDailyEntry(entry);
      const latest = entry.latest_substantive;
      return ["", entry.metric_name + " · Definition v" + entry.definition_version + " · " + entry.source_name,
        summary.label + " — " + summary.explanation,
        "Recorded value: " + (latest?.result ?? "Unavailable") + " " + (entry.currency ?? entry.unit),
        "Rule: " + (entry.policy ? entry.policy.operator + " " + entry.policy.threshold : "No threshold"),
        "Schedule: " + entry.schedule_id,
        "Snapshot: " + (latest?.dataset_version_id ?? "Unavailable"),
        "Observation: " + (latest?.id ?? "Unavailable"),
        "Latest attempt: " + formatDate(entry.latest_attempt?.created_at)];
    }),
  ];
  const url = URL.createObjectURL(new Blob([lines.join("\n")], {type:"text/plain;charset=utf-8"}));
  const a = document.createElement("a"); a.href=url; a.download="metrictrace-daily-checks.txt";
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url),1000);
}
export default function DailyMetricInbox({data, loading, unavailable, fetching, checkedAt, onRefresh, onReview}:{
  data?: Inbox; loading:boolean; unavailable:boolean; fetching:boolean; checkedAt:number;
  onRefresh:()=>void; onReview:(entry:DailyMetricEntry)=>void;
}) {
  const [filter,setFilter]=useState<"all"|"review"|"unknown"|"recorded">("all");
  const [clock,setClock]=useState(Date.now);
  useEffect(()=>{const update=()=>setClock(Date.now());const timer=window.setInterval(update,60_000);document.addEventListener("visibilitychange",update);return()=>{window.clearInterval(timer);document.removeEventListener("visibilitychange",update)}},[]);
  const entries = data?.entries ?? EMPTY_ENTRIES;
  const summarized=useMemo(()=>entries.map(entry=>({entry,...classifyDailyEntry(entry,clock)})),[entries,clock]);
  const counts={review:0,unknown:0,recorded:0};
  for(const item of summarized)counts[item.tone]++;
  const visible=summarized.filter(item=>filter==="all"||item.tone===filter);
  return <section aria-labelledby="daily-heading" className="ledger-inbox min-w-0">
    <header className="ledger-inbox-header px-4 sm:px-5">
      <div><p className="ledger-kicker">Recorded evidence / Exception register</p><h2 id="daily-heading">Metric inbox</h2>
      <p className="mt-1 max-w-2xl text-sm text-muted-fg">A rule breach is an absolute level test, not a measured change. Review exact evidence before taking action.</p></div>
      <div className="ledger-inbox-controls"><Button size="sm" variant="outline" onClick={onRefresh} disabled={fetching}><RefreshCw className="h-4 w-4"/>Refresh</Button><Button size="sm" variant="outline" disabled={unavailable||fetching||!data||!entries.length} onClick={()=>data&&exportDigest(entries,data.has_more,checkedAt)}><Download className="h-4 w-4"/>Export checks</Button></div>
    </header>
    {unavailable ? <p role="alert" className="ledger-empty text-danger">Inbox unavailable. The state is unknown, not empty. Retry or open your saved schedules below.</p> :
    loading ? <p role="status" className="ledger-empty">Loading recorded checks…</p> :
    !entries.length ? <div className="ledger-empty"><h3>No active saved checks</h3><p className="mt-1 text-sm text-muted-fg">Capture an authorized version, then configure a schedule below. Nothing has been inferred from sample data.</p><Link className="ledger-quiet mt-3" href="/sources">Open data sources <ArrowRight size={14}/></Link></div> :
    <>
      <div className="ledger-filter" aria-label="Filter recorded checks">
        {([["all","All checks",entries.length],["review","Needs review",counts.review],["unknown","Evidence pending",counts.unknown],["recorded","Recorded",counts.recorded]] as const).map(([id,label,count])=><button key={id} type="button" onClick={()=>setFilter(id)} aria-pressed={filter===id} className="focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{label} <span>{count}</span></button>)}
      </div>
      {visible.length===0?<p className="ledger-empty text-sm">No entries in this filter.</p>:<table className="ledger-table" role="table" aria-label="Recorded metric checks">
        <thead><tr><th scope="col">Metric / rule</th><th scope="col">Recorded value</th><th scope="col">Evidence status</th><th scope="col">Review action</th></tr></thead>
        <tbody>{visible.map(({entry,tone,label,explanation})=>{
          const observation=entry.latest_substantive;
          const latest=entry.latest_attempt;
          const replayLink=observation && entry.latest_ready_version_id===observation.dataset_version_id && observation.result!==null
            ? "/replay?"+new URLSearchParams({source:entry.source_id,snapshot:observation.dataset_version_id,definition:entry.definition_id}).toString():null;
          return <tr key={entry.schedule_id}>
            <td><span className="ledger-cell-label">Metric / rule</span><div className="ledger-detail">{entry.source_name} · Definition v{entry.definition_version}</div><h3>{entry.metric_name}</h3><div className="ledger-detail">{entry.policy ? entry.policy.operator+" "+entry.policy.threshold+" "+(entry.currency??entry.unit) : "Routine observation"}</div></td>
            <td><span className="ledger-cell-label">Recorded value</span><p className="ledger-value">{observation?.result??"Unavailable"}</p><p className="ledger-detail">{observation?.result!==null&&observation?.result!==undefined?(entry.currency??entry.unit):""}</p></td>
            <td><span className="ledger-cell-label">Evidence status</span><p className={"text-sm ledger-state-"+tone}>{label}</p><p className="ledger-detail mt-1">{explanation}</p><p className="ledger-detail mt-2">Last attempt: {formatDate(latest?.created_at)}{latest?.watch_status==="duplicate_snapshot"?" · duplicate snapshot":""}</p></td>
            <td><span className="ledger-cell-label">Review action</span><div className="flex flex-col items-start gap-2"><Button size="sm" variant="outline" onClick={()=>onReview(entry)}>Review evidence</Button>{replayLink&&<Link href={replayLink} className="ledger-quiet">Compare versions &amp; investigate <ArrowRight size={13}/></Link>}{!entry.latest_ready_version_id&&<Link href="/sources" className="ledger-quiet">Capture source</Link>}</div></td>
          </tr>
        })}</tbody>
      </table>}
      <p className="ledger-summary">{fetching?"Refreshing…":checkedAt?"Fetched "+formatDate(new Date(checkedAt).toISOString()):"No successful check yet."} {data?.has_more?"Showing first 50 active schedules; open saved schedules for more.":""} Latest substantive evidence searched within {data?.recent_attempt_limit} recent attempts per schedule. No email or calendar delivery.</p>
    </>}
  </section>;
}
