import Link from "next/link";
import { ArrowRight, LockKeyhole } from "lucide-react";

export function LedgerAccess({title,description,loading,kind}:{title:string;description:string;loading:boolean;kind:"observations"|"replay"}){
 const steps=kind==="observations"?[
 ["Save a metric check","Choose an authorized source, a definition, a cadence and an explicit threshold."],
 ["Review recorded evidence","See a breach or missing/stale snapshot without inventing a result."],
 ["Prepare a handoff","Open the exact comparison or prepare a verified internal follow-up draft."]
 ]:[
 ["Choose frozen inputs","Select two authorized dataset and metric-definition versions."],
 ["Inspect the four comparisons","Compare data changes and rule changes on the same inputs."],
 ["Reconcile the reports","Check declared reporting context and exact residuals before a decision."]
 ];
 return <section className="ledger-page">
  <div className="ledger-masthead"><div><p className="ledger-kicker">Private / Metric assurance</p><h1 className="ledger-title">{title}</h1><p className="ledger-subtitle">{description}</p></div><span className="ledger-index"><LockKeyhole size={15} aria-hidden="true"/>Private evidence</span></div>
  <div className="ledger-access"><div>
    <p className="ledger-kicker">ACCESS</p>
    <h2>{loading?"Checking your session…":"Sign in to your workspace"}</h2>
    <p>{loading?"Your identity is being verified. No private evidence is displayed until that completes.":"Private sources, schedules and replay evidence remain unavailable until your authenticated workspace is verified."}</p>
    {!loading&&<div className="mt-5 flex flex-wrap items-center gap-4"><Link className="ledger-primary" href="/sign-in">Sign in <ArrowRight size={16} aria-hidden="true"/></Link><Link className="ledger-quiet" href="/">Try the public synthetic example</Link></div>}
  </div><div className="ledger-access-steps"><p className="ledger-kicker">Your workflow</p>{steps.map(([head,detail],i)=><div className="ledger-step" key={head}><b>{String(i+1).padStart(2,"0")}</b><div><div className="text-sm font-semibold text-fg">{head}</div><span>{detail}</span></div></div>)}</div></div>
 </section>
}
