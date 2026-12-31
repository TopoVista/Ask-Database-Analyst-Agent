"use client";
import {useEffect,useState} from "react";
import Link from "next/link";
import {Activity,ArrowRight,Copy} from "lucide-react";
import {AskComposer} from "@/components/chat/AskComposer";
import type {TaskId} from "@/lib/askIntent.mjs";
import {compareKpi,EXAMPLE,formatINR,type ReviewResult} from "../../public/sample/kpi-review.mjs";

export default function PublicHome(){
 const [task,setTask]=useState<TaskId|null>(null),[question,setQuestion]=useState(""),[copyStatus,setCopyStatus]=useState("");
 function choose(next:TaskId|null,text=""){setTask(next);setQuestion(text);setCopyStatus("")}
 async function copyQuestion(){
  if(!question.trim())return;
  try{await navigator.clipboard.writeText(question);setCopyStatus("Copied. Paste into Ask after signing in. Your operating system may retain clipboard history.")}
  catch{setCopyStatus("Copy unavailable. Select your question above and copy it manually.")}
 }
 return <div className="ask-public"><header className="ask-public-header"><Link className="ask-brand" href="/"><Activity size={24} aria-hidden="true"/>MetricTrace</Link><nav aria-label="Public navigation"><Link href="/kpi-review">Local demo</Link><Link href="/ask" className="ask-primary">Open workspace <ArrowRight size={15}/></Link></nav></header><main className="ask-page ask-public-main">
 <AskComposer onChoose={choose} action={task&&<div className="ask-inline-action"><Link className="ask-primary" href={"/ask?intent="+task}>Continue in workspace <ArrowRight size={16}/></Link>{question.trim()&&<button type="button" className="ask-secondary" onClick={()=>void copyQuestion()}><Copy size={15} aria-hidden="true"/>Copy question</button>}<p>Your question stays here, not in a URL or saved draft. If signing in, copy it yourself and paste it into Ask afterward.</p>{copyStatus&&<p role="status">{copyStatus}</p>}</div>}/>
 <ReplayExample/>
 <footer className="ask-foot"><span>Versioned evidence. Reproducible calculations. Human review.</span></footer>
 </main></div>
}
function ReplayExample(){
 const [result,setResult]=useState<ReviewResult|null>(null),[failed,setFailed]=useState(false);
 useEffect(()=>{let active=true;void compareKpi(EXAMPLE,"synthetic").then(r=>{if(active)setResult(r)}).catch(()=>{if(active)setFailed(true)});return()=>{active=false}},[]);
 return <section className="ask-example" aria-labelledby="example-title">
 <p className="ask-wordmark">Synthetic example · calculated locally</p><div className="ask-example-title"><h2 id="example-title">Why did reported revenue fall?</h2>{result&&<strong className="ask-example-delta">{formatINR(result.attribution.total_change)}</strong>}</div>
 <p className="ask-example-meta">Same report day: {EXAMPLE.reportDate}. Two captured snapshots, two metric definitions.</p>
 {result?<><table className="ask-example-matrix"><caption className="sr-only">Computed revenue for data and rule versions</caption><thead><tr><th scope="col">Data snapshot</th><th scope="col">Original rule</th><th scope="col">New rule</th></tr></thead><tbody><tr><th scope="row">Original</th>{(["A","B"] as const).map(k=><td key={k}>{formatINR(result.cells[k].total_paise)}</td>)}</tr><tr><th scope="row">Corrected</th>{(["C","D"] as const).map(k=><td key={k}>{formatINR(result.cells[k].total_paise)}</td>)}</tr></tbody></table>
 <p className="ask-example-meta">Arithmetic allocation: data {formatINR(result.attribution.data_contribution)}; rule {formatINR(result.attribution.definition_contribution)}. Interaction is shared equally. Not proof of business causality.</p></>:<p role="status" className="ask-example-meta">{failed?"The local calculation is unavailable. Open the example to inspect the inputs.":"Computing four version results..."}</p>}
 <Link href="/kpi-review" className="ask-example-link">Inspect each cell and its records <ArrowRight size={15} aria-hidden="true"/></Link>
 </section>
}
