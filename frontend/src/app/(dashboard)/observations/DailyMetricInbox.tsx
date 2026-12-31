"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ArrowRight, Download, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { classifyDailyEntry } from "@/lib/dailyInbox";
import type { DailyMetricEntry, DailyMetricInbox as Inbox } from "@/lib/api";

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
  const entries = data?.entries ?? [];
  const summarized=useMemo(()=>entries.map(entry=>({entry,...classifyDailyEntry(entry,clock)})),[entries,clock]);
  const counts={review:0,unknown:0,recorded:0};
  for(const item of summarized)counts[item.tone]++;
  const visible=summarized.filter(item=>filter==="all"||item.tone===filter);
  return <section aria-labelledby="daily-heading" className="min-w-0 border border-border bg-panel">
    <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-4 py-4 sm:px-6">
      <div><p className="text-[10px] font-semibold tracking-[.12em] text-muted-fg">01 / DAILY CHECKS</p><h2 id="daily-heading" className="mt-1 text-xl font-semibold">Metric inbox</h2>
      <p className="mt-1 max-w-2xl text-sm text-muted-fg">Saved checks, latest retained observations, and exceptions. A rule breach is an absolute level test, not a measured change.</p></div>
      <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" onClick={onRefresh} disabled={fetching}><RefreshCw className="h-4 w-4"/>Refresh</Button><Button size="sm" variant="outline" disabled={unavailable||fetching||!data||!entries.length} onClick={()=>data&&exportDigest(entries,data.has_more,checkedAt)}><Download className="h-4 w-4"/>Export checks</Button></div>
    </header>
    {unavailable ? <p role="alert" className="p-5 text-sm text-danger">Inbox unavailable. The state is unknown, not empty. Retry or open your saved schedules below.</p> :
    loading ? <p role="status" className="p-5 text-sm text-muted-fg">Loading recorded checks…</p> :
    !entries.length ? <div className="p-5"><h3 className="font-semibold">No active saved checks</h3><p className="mt-1 text-sm text-muted-fg">Capture an authorized version, then configure a schedule below. Nothing has been inferred from sample data.</p><Link className="mt-2 inline-flex items-center gap-1 text-sm text-accent underline underline-offset-4" href="/sources">Open data sources <ArrowRight size={14}/></Link></div> :
    <>
      <div className="flex flex-wrap gap-2 border-b border-border px-4 py-3 sm:px-6" aria-label="Filter recorded checks">
        {([["all","All",entries.length],["review","Needs review",counts.review],["unknown","Evidence pending",counts.unknown],["recorded","Recorded",counts.recorded]] as const).map(([id,label,count])=><button key={id} type="button" onClick={()=>setFilter(id)} aria-pressed={filter===id} className={"min-h-9 rounded-[4px] border px-3 py-1 text-xs font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent "+(filter===id?"border-accent text-accent":"border-border text-muted-fg")}>{label} <span className="font-mono">{count}</span></button>)}
      </div>
      <div className="px-4 sm:px-6">
        {visible.length===0?<p className="py-5 text-sm text-muted-fg">No entries in this filter.</p>:visible.map(({entry,tone,label,explanation})=>{
          const observation=entry.latest_substantive;
          const latest=entry.latest_attempt;
          const replayLink=observation && entry.latest_ready_version_id===observation.dataset_version_id && observation.result!==null
            ? "/replay?"+new URLSearchParams({source:entry.source_id,snapshot:observation.dataset_version_id,definition:entry.definition_id}).toString():null;
          return <article key={entry.schedule_id} className="grid min-w-0 gap-3 border-b border-border py-4 last:border-0 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,.9fr)_minmax(0,.8fr)]">
            <div className="min-w-0"><p className="text-[11px] font-semibold tracking-wide text-muted-fg">{entry.source_name} · DEFINITION V{entry.definition_version}</p><h3 className="mt-1 break-words text-base font-semibold">{entry.metric_name}</h3><p className="mt-1 text-xs text-muted-fg">Rule: {entry.policy ? entry.policy.operator+" "+entry.policy.threshold+" "+(entry.currency??entry.unit) : "Routine observation"}</p><p className="mt-2 text-xs text-muted-fg">Last attempt: {formatDate(latest?.created_at)}{latest?.watch_status==="duplicate_snapshot"?" · duplicate snapshot":""}</p></div>
            <div className="min-w-0"><p className={"text-xs font-semibold "+(tone==="review"?"text-danger":tone==="unknown"?"text-accent":"text-fg-secondary")}>{label}</p><p className="mt-1 break-all font-mono text-lg">{observation?.result??"Unavailable"} <span className="text-xs text-muted-fg">{observation?.result!==null&&observation?.result!==undefined?(entry.currency??entry.unit):""}</span></p><p className="mt-1 text-xs leading-5 text-muted-fg">{explanation}</p></div>
            <div className="flex flex-wrap items-start gap-2 lg:justify-end"><Button size="sm" variant="outline" onClick={()=>onReview(entry)}>Review evidence</Button>{replayLink&&<Link href={replayLink} className="inline-flex min-h-8 items-center text-xs font-semibold text-accent underline underline-offset-4">Compare versions <ArrowRight size={13}/></Link>}{!entry.latest_ready_version_id&&<Link href="/sources" className="inline-flex min-h-8 items-center text-xs text-accent underline">Capture source</Link>}</div>
          </article>
        })}
      </div>
      <p className="border-t border-border px-4 py-3 text-xs text-muted-fg sm:px-6">{fetching?"Refreshing…":checkedAt?"Fetched "+formatDate(new Date(checkedAt).toISOString()):"No successful check yet."} {data?.has_more?"Showing first 50 active schedules; open saved schedules for more.":""} Latest substantive evidence searched within {data?.recent_attempt_limit} recent attempts per schedule. No email or calendar delivery.</p>
    </>}
  </section>;
}
