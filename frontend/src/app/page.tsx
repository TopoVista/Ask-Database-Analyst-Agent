"use client";
import {useEffect,useState} from "react";
import Link from "next/link";
import {Activity,ArrowRight,Copy} from "lucide-react";
import {AskComposer} from "@/components/chat/AskComposer";
import type {TaskId} from "@/lib/askIntent.mjs";
import {compareKpi,EXAMPLE,formatINR,type ReviewResult} from "../../public/sample/kpi-review.mjs";
import "./public-entry.css";

export default function PublicHome(){
 const [task,setTask]=useState<TaskId|null>(null),[question,setQuestion]=useState(""),[copyStatus,setCopyStatus]=useState("");
 function choose(next:TaskId|null,text=""){setTask(next);setQuestion(text);setCopyStatus("")}
 async function copyQuestion(){
  if(!question.trim())return;
  try{await navigator.clipboard.writeText(question);setCopyStatus("Copied. Paste into Ask after signing in. Your operating system may retain clipboard history.")}
  catch{setCopyStatus("Copy unavailable. Select your question above and copy it manually.")}
 }
 return <div className="ask-public editorial-entry">
  <header className="ask-public-header"><div className="entry-header-inner">
   <Link className="ask-brand" href="/"><Activity size={24} aria-hidden="true"/>MetricTrace</Link>
   <nav aria-label="Public navigation"><Link href="/kpi-review">Local demo</Link><Link href="/ask" className="entry-workspace-link">Open workspace <ArrowRight size={15} aria-hidden="true"/></Link></nav>
  </div></header>
  <main className="ask-page ask-public-main">
   <div className="entry-hero">
    <AskComposer showSubmitLabel onChoose={choose} action={task&&<div className="ask-inline-action">
     <div className="entry-handoff-actions">
      {question.trim()&&<button type="button" className="ask-primary" onClick={()=>void copyQuestion()}><Copy size={15} aria-hidden="true"/>Copy question</button>}
      <Link className={question.trim()?"ask-secondary":"ask-primary"} href={"/ask?intent="+task}>Continue in workspace <ArrowRight size={16} aria-hidden="true"/></Link>
     </div>
     <p>Your question stays here, not in a URL or saved draft. Copy it before opening your workspace if you want to reuse it, then paste into Ask after signing in.</p>
     {copyStatus&&<p role="status">{copyStatus}</p>}
    </div>}/>
    <ReplayExample/>
   </div>
   <section className="entry-method" aria-labelledby="entry-method-heading">
    <div className="entry-method-copy"><h2 id="entry-method-heading">Keep the data and the rule separate.</h2>
     <p>Compare the original and corrected data for the same reporting day against both versions of the metric definition. The four calculations keep the change traceable back to its inputs.</p>
     <p>Explore a synthetic example before opening your own authorized workspace.</p>
     <Link className="ask-example-link" href="/kpi-review">Explore the method <ArrowRight size={16} aria-hidden="true"/></Link>
    </div>
    {/* Original concept illustration; never used as evidence or overlaid with metrics. */}
    {/* eslint-disable-next-line @next/next/no-img-element */}
    <img className="entry-method-image" src="/images/metrictrace-evidence-editorial.webp" alt="" width={1200} height={675} loading="lazy" decoding="async"/>
   </section>
   <footer className="ask-foot"><span>Versioned evidence. Reproducible calculations. Human review.</span><Link href="/ask">Open workspace <ArrowRight size={14} aria-hidden="true"/></Link></footer>
  </main>
 </div>
}
function ReplayExample(){
 const [result,setResult]=useState<ReviewResult|null>(null),[failed,setFailed]=useState(false);
 useEffect(()=>{let active=true;void compareKpi(EXAMPLE,"synthetic").then(r=>{if(active)setResult(r)}).catch(()=>{if(active)setFailed(true)});return()=>{active=false}},[]);
 return <section className="ask-example entry-proof" aria-labelledby="example-title">
  <div className="entry-proof-top"><div><h2 id="example-title">Why did reported revenue fall?</h2><p className="entry-proof-origin">Synthetic example / calculated locally</p></div></div>
  <p className="ask-example-meta">Same report day: {EXAMPLE.reportDate}. Two captured snapshots, two metric definitions.</p>
  {result?<>
   <div className="entry-total"><span>Total change</span><strong className="ask-example-delta">{formatINR(result.attribution.total_change)}</strong></div>
   <table className="ask-example-matrix"><caption className="sr-only">Computed revenue for data and rule versions</caption>
    <thead><tr><th scope="col">Data snapshot</th><th scope="col">Original rule</th><th scope="col">New rule</th></tr></thead>
    <tbody><tr><th scope="row">Original</th>{(["A","B"] as const).map(k=><td key={k}><span aria-hidden="true" className="entry-cell-letter">{k}</span><span>{formatINR(result.cells[k].total_paise)}</span></td>)}</tr>
     <tr><th scope="row">Corrected</th>{(["C","D"] as const).map(k=><td key={k}><span aria-hidden="true" className="entry-cell-letter">{k}</span><span>{formatINR(result.cells[k].total_paise)}</span></td>)}</tr></tbody>
   </table>
   <dl className="entry-effects" aria-label="Direct effects and interaction">
    <div><dt>Data effect</dt><dd>{formatINR(result.attribution.data_effect)}</dd></div>
    <div><dt>Rule effect</dt><dd>{formatINR(result.attribution.definition_effect)}</dd></div>
    <div><dt>Interaction</dt><dd>{formatINR(result.attribution.interaction_effect)}</dd></div>
   </dl>
   <p className="ask-example-meta entry-attribution">Arithmetic allocation: data {formatINR(result.attribution.data_contribution)}; rule {formatINR(result.attribution.definition_contribution)}. Interaction is shared equally. Not proof of business causality.</p>
  </>:<p role={failed?"alert":"status"} className="ask-example-meta entry-proof-pending">{failed?"The local calculation is unavailable. Open the example to inspect the inputs.":"Computing four version results..."}</p>}
  <Link href="/kpi-review" className="ask-example-link">Inspect each cell and its records <ArrowRight size={15} aria-hidden="true"/></Link>
 </section>
}
