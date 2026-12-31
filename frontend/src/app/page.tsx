"use client";
import {useState} from "react";
import Link from "next/link";
import {Activity,ArrowRight} from "lucide-react";
import {AskComposer} from "@/components/chat/AskComposer";
import type {TaskId} from "@/lib/askIntent.mjs";

export default function PublicHome(){
 const [task,setTask]=useState<TaskId|null>(null);
 return <div className="ask-public"><header className="ask-public-header"><Link className="ask-brand" href="/"><Activity size={24} aria-hidden="true"/>MetricTrace</Link><nav aria-label="Public navigation"><Link href="/kpi-review">Local demo</Link><Link href="/sign-in">Sign in</Link><Link href="/ask" className="ask-primary">Open workspace <ArrowRight size={15}/></Link></nav></header><main className="ask-page ask-public-main">
 <AskComposer onChoose={setTask}/>
 {task&&<section className="ask-next"><h2>Your next step</h2><p>The question stays on this page. Open the private workspace to choose authorized data; only the task type is carried forward.</p><Link className="ask-primary" href={"/ask?intent="+task}>Continue in workspace <ArrowRight size={16}/></Link>{task==="replay"&&<Link className="ask-secondary" href="/kpi-review">Try with a local synthetic example</Link>}</section>}
 <footer className="ask-foot"><span>Versioned evidence. Reproducible calculations. Human review.</span><Link href="/kpi-review">Explore a working local example <ArrowRight size={14}/></Link></footer>
 </main></div>
}