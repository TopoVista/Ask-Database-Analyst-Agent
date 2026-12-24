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
const sum=(rows,proposed)=>rows.filter(row=>row.status==="paid"&&(!proposed||row.channel!=="marketplace")).reduce((total,row)=>total+BigInt(row.amount_inr),0n);
export function computeSample(){
 const a=sum(fixture.old,false),b=sum(fixture.old,true),c=sum(fixture.corrected,false),d=sum(fixture.corrected,true);
 const data=c-a,definition=b-a,interaction=d-c-b+a,total=d-a;
 const half=n=> n%2n===0n?String(n/2n):((n<0n?"-":"")+String((n<0n?-n:n)/2n)+".5");
 const result={schema:"metrictrace-synthetic-browser-sample/1",source:"Four fixed synthetic input rows; browser BigInt filter/sum; no SQL engine or live workspace",fixture,definitions,
  metric:{name:"Paid revenue",unit:"INR",currency:"INR",grain:"one synthetic paid-channel aggregate per snapshot",window:"one fictional completed Monday; calendar date intentionally unspecified",timezone:"UTC (fixture convention)",snapshotRefs:{old:"synthetic-original-v1",corrected:"synthetic-corrected-v2"},definitionRefs:{original:"all-paid-v1",proposed:"exclude-marketplace-v2"},counterfactualCells:["old_data_new_definition","new_data_old_definition"]},
  cells:{old_data_old_definition:String(a),old_data_new_definition:String(b),new_data_old_definition:String(c),new_data_new_definition:String(d)},
  attribution:{data_effect:String(data),definition_effect:String(definition),interaction_effect:String(interaction),total_change:String(total),data_contribution:half(data+d-b),definition_contribution:half(definition+d-c),reconciles:data+definition+interaction===total&&data+d-b+definition+d-c===2n*total}};
 if(!result.attribution.reconciles)throw new Error("Attribution failed reconciliation");
 return result;
}
export function formatRupees(value){
 const m=/^([+-]?)(\d+)(\.\d+)?$/.exec(value);
 if(!m)return "₹ "+value;
 return (m[1]==="-"?"−":m[1]==="+"?"+":"")+"₹"+new Intl.NumberFormat("en-IN",{maximumFractionDigits:0}).format(BigInt(m[2]))+(m[3]||"");
}
function render(){
 const p=computeSample(),out=document.getElementById("results"); out.hidden=false;
 const fields={...p.cells,...p.attribution};
 for(const [id,value] of Object.entries(fields)){const node=document.getElementById(id);if(node)node.textContent=typeof value==="boolean"?(value?"Reconciles exactly":"Does not reconcile"):formatRupees(value);}
 document.getElementById("download").disabled=false;
 document.getElementById("run").textContent="Recompute sample";
 document.getElementById("status").textContent="Four synthetic cells recomputed locally. No account, network, or live data used.";
}
if(typeof document!=="undefined"){
 document.getElementById("run").addEventListener("click",render);
 document.getElementById("missing").addEventListener("click",()=>{
  document.getElementById("results").hidden=true;
  document.getElementById("download").disabled=true;
  document.getElementById("status").textContent="Blocked: original historical snapshot is missing. No result or receipt generated. Restore the fixture to replay.";
  document.getElementById("run").textContent="Restore sample and replay";
 });
 document.getElementById("download").addEventListener("click",()=>{
  const blob=new Blob([JSON.stringify(computeSample(),null,2)+"\n"],{type:"application/json"}),url=URL.createObjectURL(blob),a=document.createElement("a");
  a.href=url;a.download="metrictrace-synthetic-sample.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 });
}
