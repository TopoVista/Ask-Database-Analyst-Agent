"use client";
import {useEffect,useRef,useState} from "react";
import {ArrowUp, ArrowRight} from "lucide-react";
import {TASKS,matchTask,type TaskId} from "@/lib/askIntent.mjs";

export function AskComposer({initialTask,onChoose,disabled=false,action,showSubmitLabel=false}:{initialTask?:TaskId;onChoose:(task:TaskId|null,question?:string)=>void;disabled?:boolean;action?:React.ReactNode;showSubmitLabel?:boolean}){
 const [question,setQuestion]=useState("");
 const [matches,setMatches]=useState<TaskId[]>(initialTask?[initialTask]:[]);
 const [selected,setSelected]=useState<TaskId|null>(initialTask??null);
 const [submitted,setSubmitted]=useState(Boolean(initialTask));
 const outcomeRef=useRef<HTMLDivElement>(null);const interacted=useRef(false);
 useEffect(()=>{if(submitted&&interacted.current){outcomeRef.current?.focus({preventScroll:true});outcomeRef.current?.scrollIntoView({block:"nearest",behavior:"auto"})}},[submitted,selected]);
 function choose(task:TaskId,text=question){interacted.current=true;setSelected(task);setSubmitted(true);onChoose(task,text)}
 function submit(){if(!question.trim()||disabled)return;interacted.current=true;const found=matchTask(question);setMatches(found);setSubmitted(true);setSelected(found.length===1?found[0]:null);onChoose(found.length===1?found[0]:null,question)}
 return <section className="ask-intro" aria-labelledby="ask-heading">
   <p className="ask-wordmark">MetricTrace / Investigator</p>
   <h1 id="ask-heading">What changed in your business?</h1>
   <p className="ask-lead">Start with a question. Then choose only the evidence needed to answer it.</p>
   <form className="ask-composer" onSubmit={e=>{e.preventDefault();submit()}}>
    <label className="sr-only" htmlFor="business-question">Your business question</label>
    <textarea id="business-question" value={question} onChange={e=>{setQuestion(e.target.value);setSubmitted(false);setSelected(null);setMatches([]);onChoose(null)}} maxLength={1000} rows={3} placeholder="Why did our reported revenue fall last week?" disabled={disabled}/>
    <div className="ask-composer-foot"><span>Local task matching. Evidence runs only on confirmation.</span><button className={"ask-send"+(showSubmitLabel?" entry-match-action"+(submitted?" entry-match-complete":""):"")} type="submit" aria-label="Match question to task" disabled={disabled||!question.trim()}>{showSubmitLabel?<span>Match question</span>:<ArrowUp size={20} aria-hidden="true"/>}</button></div>
   </form>
   {!submitted?<div className="ask-suggestions"><p>Or start with a task</p>{TASKS.slice(0,3).map(task=><button type="button" disabled={disabled} key={task.id} onClick={()=>{setQuestion(task.prompt);setMatches([task.id]);choose(task.id,task.prompt)}}><span>{task.label}</span><ArrowRight size={15} aria-hidden="true"/></button>)}</div>:
   <div className="ask-response" aria-live="polite" ref={outcomeRef} tabIndex={-1}>
    {selected?<><p className="ask-response-label">Matched task, not an analysis result</p><h2>{TASKS.find(t=>t.id===selected)?.label}</h2><p>{TASKS.find(t=>t.id===selected)?.description}</p>{action}</>:<><p className="ask-response-label">One clarification</p><h2>{matches.length>1?"Which kind of evidence do you mean?":"Which supported task is closest to your question?"}</h2><p>No metric, data, time window or result has been inferred.</p></>}
    <details open={!selected||undefined}><summary>{selected?"Change task":"Choose a task"}</summary><div className="ask-task-list">{TASKS.filter(t=>!matches.length||matches.includes(t.id)||Boolean(selected)).map(task=><button type="button" disabled={disabled} key={task.id} aria-pressed={selected===task.id} onClick={()=>choose(task.id)}>{task.label}<ArrowRight size={14}/></button>)}{!selected&&matches.length>1&&<button type="button" onClick={()=>setMatches([])}>Show other tasks</button>}</div></details>
   </div>}
 </section>
}