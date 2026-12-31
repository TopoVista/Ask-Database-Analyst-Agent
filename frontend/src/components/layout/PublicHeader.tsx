import Link from "next/link";
import {Activity,ArrowRight} from "lucide-react";
import "./public-header.css";

type PublicPage = "home" | "demo";

export function PublicHeader({current}:{current:PublicPage}){
 return <header className="mt-public-header">
  <div className="mt-public-header-inner">
   <Link className="mt-public-brand" href="/" aria-current={current==="home"?"page":undefined}><Activity size={24} aria-hidden="true"/>MetricTrace</Link>
   <nav aria-label="Public navigation">
    <Link href="/kpi-review" aria-current={current==="demo"?"page":undefined}>Local demo</Link>
    <Link href="/ask" className="mt-public-workspace-link">Open workspace <ArrowRight size={15} aria-hidden="true"/></Link>
   </nav>
  </div>
 </header>;
}