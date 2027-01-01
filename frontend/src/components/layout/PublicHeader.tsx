import Link from "next/link";
import {ArrowRight} from "lucide-react";
import { BrandMark } from "./BrandMark";
import "./public-header.css";

type PublicPage = "home" | "demo";

export function PublicHeader({current}:{current:PublicPage}){
 return <header className="mt-public-header">
  <div className="mt-public-header-inner">
   <Link className="mt-public-brand" href="/" aria-current={current==="home"?"page":undefined}><BrandMark size={24}/>MetricTrace</Link>
   <nav aria-label="Public navigation">
    <Link href="/kpi-review" aria-current={current==="demo"?"page":undefined}>Local demo</Link>
    <Link href="/ask" className="mt-public-workspace-link">Open workspace <ArrowRight size={15} aria-hidden="true"/></Link>
   </nav>
  </div>
 </header>;
}