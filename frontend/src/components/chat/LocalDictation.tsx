"use client";
import { useEffect, useRef, useState } from "react";
import { Mic, Square, X } from "lucide-react";
import { createLocalDictation, type Status } from "@/lib/localDictation";

export function LocalDictation({scope,disabled,onDraft}:{scope:string; disabled:boolean; onDraft:(text:string)=>void}) {
  const [status,setStatus]=useState<Status>("idle");
  const [detail,setDetail]=useState("");
  const setter=useRef(onDraft);
  setter.current=onDraft;
  const live=useRef({scope,disabled});
  live.current={scope,disabled};
  const controller=useRef<ReturnType<typeof createLocalDictation>|null>(null);
  useEffect(()=>{
    const c=createLocalDictation((s,d)=>{setStatus(s);setDetail(d)},text=>{if(live.current.scope===scope&&!live.current.disabled)setter.current(text)});
    controller.current=c; setStatus("idle");setDetail("");
    return ()=>{c.cancel(true);controller.current=null};
  },[scope]);
  useEffect(()=>{if(disabled)controller.current?.cancel(true);if(disabled){setStatus("idle");setDetail("")}},[disabled]);
  const busy=["checking","listening","stopping"].includes(status);
  const className="inline-flex min-h-8 items-center gap-1.5 rounded-[4px] border border-border-strong px-2 text-[12px] font-medium text-fg-secondary hover:bg-panel-secondary hover:text-fg focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50";
  return <div className="flex flex-wrap items-center gap-2">
    <button type="button" disabled={disabled||busy} className={className} onClick={()=>{void controller.current?.start()}} aria-label="Start local dictation"><Mic aria-hidden="true" size={15}/> Dictate</button>
    {busy&&<><button type="button" className={className} disabled={status!=="listening"} onClick={()=>controller.current?.stop()}><Square aria-hidden="true" size={12}/> Stop</button><button type="button" className={className} onClick={()=>controller.current?.cancel()}><X aria-hidden="true" size={14}/> Cancel</button></>}
    <p className="max-w-full text-[12px] text-muted-fg" role="status" aria-live="polite">{detail||"On-device, English (US) only. Adds editable text; never sends automatically."}</p>
  </div>
}
