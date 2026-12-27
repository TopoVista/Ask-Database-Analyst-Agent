"use client";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { exportWatchActionDraft, validReviewDate, type WatchActionDraft } from "@/lib/watchFollowup";
export default function WatchFollowupDraft({draft,isCurrent}:{draft:WatchActionDraft;isCurrent:()=>boolean}) {
 const [date,setDate]=useState("");const [approval,setApproval]=useState("");const [notice,setNotice]=useState("");
 const valid=validReviewDate(date),binding=valid?JSON.stringify([draft.revision,date]):"",reviewed=Boolean(binding&&approval===binding);
 const preview=valid?exportWatchActionDraft(draft,date).preview:"";
 function download(format:"calendar"|"email") {
   if(!valid||!reviewed||!isCurrent()){setApproval("");setNotice("Review the current evidence and date again.");return;}
   const output=exportWatchActionDraft(draft,date),url=URL.createObjectURL(new Blob([output[format]],{type:format==="calendar"?"text/calendar;charset=utf-8":"text/plain;charset=utf-8"}));
   const a=document.createElement("a");a.href=url;a.download=format==="calendar"?"metrictrace-kpi-review-draft.ics":"metrictrace-team-email-draft.txt";a.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000);
   setNotice(format==="calendar"?"Tentative calendar draft prepared for download.":"Unaddressed team email draft prepared for download.");
 }
 return <section aria-label="Private KPI follow-up draft" className="mt-3 min-w-0 space-y-3 rounded-[6px] border border-border bg-panel-secondary p-3">
  <div><h4 className="font-semibold text-fg">{draft.title}</h4><p className="mt-1 text-xs leading-5 text-muted-fg">Recorded value {draft.value}; rule {draft.operator} {draft.threshold}. Review the historical breach, not a current or causal claim.</p><ol className="mt-2 list-decimal space-y-1 pl-5 text-xs leading-5 text-fg-secondary">{draft.actions.map(a=><li key={a}>{a}</li>)}</ol></div>
  <label className="grid max-w-56 gap-1 text-xs font-medium">Review date<input type="date" value={date} onChange={e=>{setDate(e.target.value);setApproval("");setNotice("");}} className="min-h-10 min-w-0 rounded-[4px] border border-border bg-panel px-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"/></label>
  {valid&&<><p className="text-xs text-muted-fg">The exact draft includes metric/source names and evidence identifiers. No recipient, invitation or calendar connection is added.</p><pre className="max-h-56 overflow-y-auto whitespace-pre-wrap break-words rounded-[4px] border border-border p-3 font-sans text-xs leading-5 text-fg-secondary" aria-label="Exact local draft preview">{preview}</pre><label className="flex items-start gap-2 text-xs leading-5"><input type="checkbox" checked={reviewed} onChange={e=>{setApproval(e.target.checked?binding:"");setNotice("");}} className="mt-1"/> I reviewed these exact evidence and follow-up details and will check confidentiality before sharing.</label></>}
  <div className="flex flex-wrap gap-2"><Button type="button" variant="outline" size="sm" className="h-auto min-h-10 max-w-full whitespace-normal motion-reduce:transition-none" disabled={!reviewed} onClick={()=>download("calendar")}>Download tentative calendar (.ics)</Button><Button type="button" variant="outline" size="sm" className="h-auto min-h-10 max-w-full whitespace-normal motion-reduce:transition-none" disabled={!reviewed} onClick={()=>download("email")}>Download team email draft (.txt)</Button></div>
  <p role="status" className="text-xs text-muted-fg">{notice||"Local files only. Nothing is sent or scheduled by MetricTrace."}</p>
 </section>;
}
