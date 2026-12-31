"use client";
import {useLayoutEffect,useRef,useState} from "react";
import {Download} from "lucide-react";
import {Button} from "@/components/ui/button";
import {getInvestigation,getDecisionReceipt,getReplay,type InvestigationDetail} from "@/lib/api";
import {buildEvidenceMemo} from "@/lib/evidenceMemo.mjs";
export function ReviewMemo({investigation,ownerId,getToken}:{investigation:InvestigationDetail;ownerId:string;getToken:()=>Promise<string|null>}){
 const [status,setStatus]=useState(""),[busy,setBusy]=useState(false);
 const active=useRef(false),owner=useRef(ownerId);
 useLayoutEffect(()=>{active.current=true;owner.current=ownerId;return()=>{active.current=false}},[ownerId,investigation.id]);
 const current=()=>active.current&&owner.current===ownerId;
 async function download(format:"md"|"json"){
  if(busy||!current())return;
  setBusy(true);setStatus("");
  try{
   const token=await getToken();if(!current())return;
   const fresh=await getInvestigation(investigation.id,token);if(!current())return;
   if(fresh.id!==investigation.id||fresh.workspace_id!==investigation.workspace_id||fresh.report?.receipt_id!==investigation.report?.receipt_id||fresh.report?.receipt_integrity_sha256!==investigation.report?.receipt_integrity_sha256||fresh.report?.replay_id!==investigation.report?.replay_id)throw Error("Report changed");
   const receiptId=fresh.report?.receipt_id,replayId=fresh.report?.replay_id;
   if(typeof receiptId!=="string"||typeof replayId!=="string")throw Error("Missing evidence");
   const [receipt,replay]=await Promise.all([getDecisionReceipt(receiptId,token),getReplay(replayId,token)]);
   if(!current())return;
   const {memo,markdown}=buildEvidenceMemo(fresh,receipt,replay);
   const content=format==="md"?markdown:JSON.stringify(memo,null,2)+"\n";
   const objectURL=URL.createObjectURL(new Blob([content],{type:format==="md"?"text/markdown;charset=utf-8":"application/json"}));
   const a=document.createElement("a");a.href=objectURL;a.download="metrictrace-review-"+investigation.id+"."+format;a.click();
   window.setTimeout(()=>URL.revokeObjectURL(objectURL),1000);
   if(current())setStatus("Review memo downloaded. It remains unreviewed and local to your device.");
  }catch{if(current())setStatus("Unable to verify currently authorized evidence. No memo downloaded.")}
  finally{if(current())setBusy(false)}
 }
 return <section aria-label="Portable review memo" className="border border-border bg-panel rounded-md p-4 space-y-3">
  <div><h3 className="font-semibold">Take the evidence to review</h3><p className="text-sm text-fg-secondary mt-1">Download a local, unreviewed memo with exact values, receipt and replay identities, and recorded coverage. Authorization and evidence are checked again on download. No raw records or automatic sending.</p></div>
  <p className="text-xs text-muted-fg">{investigation.status==="partial"?"Partial investigation — specialist coverage is incomplete. Missing stages remain explicit.":"Recorded investigation — arithmetic attribution is not a business-cause verdict."}</p>
  <div className="flex flex-wrap gap-2"><Button onClick={()=>void download("md")} disabled={busy}><Download className="h-4 w-4 mr-2" aria-hidden="true"/>Download Markdown memo</Button><Button variant="outline" onClick={()=>void download("json")} disabled={busy}>Download JSON memo</Button></div>
  <p aria-live="polite" className="text-xs text-muted-fg">{busy?"Checking currently authorized receipt and replay…":status}</p>
 </section>
}
