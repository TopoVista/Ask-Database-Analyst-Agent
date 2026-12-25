import {installReview} from "./review.mjs";
// Static, synthetic, customer-data-free local calculation. SQL below documents
// equivalent filters; no SQL parser or remote database is invoked here.
const fixture = Object.freeze({
 old: Object.freeze([
  Object.freeze({amount_inr:"2100000",status:"paid",channel:"direct"}),
  Object.freeze({amount_inr:"300000",status:"paid",channel:"marketplace"}),
 ]),
 corrected: Object.freeze([
  Object.freeze({amount_inr:"1800000",status:"paid",channel:"direct"}),
  Object.freeze({amount_inr:"420000",status:"paid",channel:"marketplace"}),
 ]),
});
const definitions = Object.freeze({
 original:"SELECT SUM(amount_inr) FROM source_data WHERE status = 'paid'",
 proposed:"SELECT SUM(amount_inr) FROM source_data WHERE status = 'paid' AND channel <> 'marketplace'",
});
const descriptors = Object.freeze([
 {letter:"A",key:"old_data_old_definition",snapshot:"old",definition:"original",kind:"Observed fixture"},
 {letter:"B",key:"old_data_new_definition",snapshot:"old",definition:"proposed",kind:"Counterfactual"},
 {letter:"C",key:"new_data_old_definition",snapshot:"corrected",definition:"original",kind:"Counterfactual"},
 {letter:"D",key:"new_data_new_definition",snapshot:"corrected",definition:"proposed",kind:"Observed fixture"},
]);
const snapshotRefs={old:"synthetic-original-v1",corrected:"synthetic-corrected-v2"};
const definitionRefs={original:"all-paid-v1",proposed:"exclude-marketplace-v2"};

export function inspectSampleCell(descriptor){
 const rows=fixture[descriptor.snapshot].map(row=>{
  const included=row.status==="paid"&&(descriptor.definition==="original"||row.channel!=="marketplace");
  return {...row,included,reason:included?"Included":row.status!=="paid"?"Not paid":"Excluded: marketplace"};
 });
 const total=rows.filter(row=>row.included).reduce((amount,row)=>amount+BigInt(row.amount_inr),0n);
 return {...descriptor,snapshotRef:snapshotRefs[descriptor.snapshot],definitionRef:definitionRefs[descriptor.definition],sqlEquivalent:definitions[descriptor.definition],rows,total:String(total)};
}

export function computeSample(){
 const evidence=Object.fromEntries(descriptors.map(descriptor=>[descriptor.key,inspectSampleCell(descriptor)]));
 const [a,b,c,d]=descriptors.map(descriptor=>BigInt(evidence[descriptor.key].total));
 const data=c-a,definition=b-a,interaction=d-c-b+a,total=d-a;
 const half=n=> n%2n===0n?String(n/2n):((n<0n?"-":"")+String((n<0n?-n:n)/2n)+".5");
 const result={schema:"metrictrace-synthetic-browser-sample/2",source:"Four fixed synthetic input rows; browser BigInt filter/sum; no SQL engine or live workspace",fixture,definitions,
  metric:{name:"Paid revenue",unit:"INR",currency:"INR",grain:"one synthetic paid-channel aggregate per snapshot",window:"one fictional completed Monday; calendar date intentionally unspecified",timezone:"UTC (fixture convention)",snapshotRefs,definitionRefs,counterfactualCells:["old_data_new_definition","new_data_old_definition"]},
  cells:Object.fromEntries(descriptors.map(descriptor=>[descriptor.key,evidence[descriptor.key].total])),
  evidence,
  attribution:{data_effect:String(data),definition_effect:String(definition),interaction_effect:String(interaction),total_change:String(total),data_contribution:half(data+d-b),definition_contribution:half(definition+d-c),reconciles:data+definition+interaction===total&&data+d-b+definition+d-c===2n*total}};
 if(!result.attribution.reconciles)throw new Error("Attribution failed reconciliation");
 return result;
}
export function formatRupees(value){
 const m=/^([+-]?)(\d+)(\.\d+)?$/.exec(value);
 if(!m)return "₹ "+value;
 return (m[1]==="-"?"−":m[1]==="+"?"+":"")+"₹"+new Intl.NumberFormat("en-IN",{maximumFractionDigits:0}).format(BigInt(m[2]))+(m[3]||"");
}
export function shareOfDecline(contribution,total){
 if(!/^-\d+$/.test(contribution)||!/^-[1-9]\d*$/.test(total))return "Share not shown";
 const c=-BigInt(contribution), t=-BigInt(total);
 if(c>t||c*100n%t!==0n)return "Share not shown";
 return String(c*100n/t)+"% of decline";
}

export function makeSampleController(doc, downloadEvidence, review=null){
 const node=id=>doc.getElementById(id);
 const set=(id,value)=>{node(id).textContent=value;};
 let active=null,selected=null;
 const select=key=>{
  if(!active)return null;
  const cell=active.evidence[key];
  if(!cell)return null;
  selected=cell.key;
  for(const item of descriptors)node("pick_"+item.letter.toLowerCase()).setAttribute("aria-pressed",String(item.key===key));
  set("cell_title","Cell "+cell.letter+" evidence"); set("cell_kind",cell.kind);
  set("cell_refs",cell.snapshotRef+" · "+cell.definitionRef); set("cell_sql",cell.sqlEquivalent);
  for(const [i,row] of cell.rows.entries()){
   set("row"+i+"_channel",row.channel==="marketplace"?"Marketplace":"Direct");
   set("row"+i+"_amount",formatRupees(row.amount_inr));
   set("row"+i+"_rule",row.reason);
  }
  const parts=cell.rows.filter(row=>row.included).map(row=>formatRupees(row.amount_inr));
  set("cell_equation",parts.join(" + ")+" = "+formatRupees(cell.total));
  set("cell_announcement","Cell "+cell.letter+" selected. "+cell.rows.filter(row=>row.included).length+" included rows, total "+formatRupees(cell.total)+".");
  return cell;
 };
 const replay=()=>{
  active=computeSample();
  set("original_direct",formatRupees(fixture.old[0].amount_inr));
  set("original_marketplace",formatRupees(fixture.old[1].amount_inr));
  set("snapshot_refs",snapshotRefs.old+" · "+snapshotRefs.corrected);
  node("blocked").hidden=true;node("results").hidden=false;
  for(const [id,value] of Object.entries({...active.cells,...active.attribution})){
   set(id,typeof value==="boolean"?(value?"Reconciles exactly":"Does not reconcile"):formatRupees(value));
  }
  set("data_share",shareOfDecline(active.attribution.data_contribution,active.attribution.total_change));
  set("definition_share",shareOfDecline(active.attribution.definition_contribution,active.attribution.total_change));
  select("old_data_old_definition");
  node("download").disabled=false;
  review?.enable(active);
  set("run","Recompute four-cell sample");
  set("status","Four synthetic cells recomputed locally. Inspect the evidence or export the result.");
  node("results-title").focus?.();
 };
 const missing=()=>{
  active=null;selected=null;
  review?.disable();
  set("original_direct","Unavailable");set("original_marketplace","Unavailable");
  set("snapshot_refs","Original snapshot withheld · "+snapshotRefs.corrected);
  node("results").hidden=true;node("blocked").hidden=false;node("download").disabled=true;
  for(const item of descriptors)node("pick_"+item.letter.toLowerCase()).setAttribute("aria-pressed","false");
  set("status","Blocked: original historical snapshot is missing. No result or receipt generated.");
  set("run","Restore sample and replay");node("blocked-title").focus?.();
 };
 const exportActive=()=>{if(!active)return false;downloadEvidence(active);return true;};
 node("run").disabled=false;node("missing").disabled=false;
 node("run").addEventListener("click",replay);node("restore").addEventListener("click",replay);
 node("missing").addEventListener("click",missing);node("download").addEventListener("click",exportActive);
 for(const item of descriptors)node("pick_"+item.letter.toLowerCase()).addEventListener("click",()=>select(item.key));
 return {replay,missing,select,exportActive,getState:()=>({active,selected})};
}
function downloadJson(payload,filename){
 const blob=new Blob([JSON.stringify(payload,null,2)+"\n"],{type:"application/json"}),url=URL.createObjectURL(blob),a=document.createElement("a");
 a.href=url;a.download=filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
if(typeof document!=="undefined"){
 const review=installReview(document,{formatRupees,downloadWorksheet:worksheet=>downloadJson(worksheet,"metrictrace-synthetic-review.json")});
 makeSampleController(document,active=>downloadJson(active,"metrictrace-synthetic-sample.json"),review);
}
