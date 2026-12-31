import type { ReplayStatus } from "./api";

export interface ReportContext {
  value:string; periodStart:string; periodEnd:string; timezone:string; grain:string; filters:string; unit:string;
}
const fields = ["periodStart","periodEnd","timezone","grain","filters","unit"] as const;
const labels = {periodStart:"Period start",periodEnd:"Period end",timezone:"Timezone",grain:"Grain",filters:"Population / filters",unit:"Unit / currency"};
// Exact bounded decimal arithmetic; no Number rounding of business results.
function decimal(input:string):{n:bigint,scale:number}|null {
  const m=/^([+-]?)(\d{1,100})(?:\.(\d{1,100}))?(?:[eE]([+-]?\d{1,3}))?$/.exec(input.trim());
  if(!m)return null; const exp=Number(m[4]??"0"); if(Math.abs(exp)>100)return null;
  let n=BigInt((m[1]==="-"?"-":"")+m[2]+(m[3]??""));
  let scale=(m[3]?.length??0)-exp; if(scale<0){n*=10n**BigInt(-scale);scale=0} return{n,scale};
}
function difference(a:string,b:string):string|null {
  const x=decimal(a),y=decimal(b);if(!x||!y)return null;
  const scale=Math.max(x.scale,y.scale),n=x.n*10n**BigInt(scale-x.scale)-y.n*10n**BigInt(scale-y.scale);
  if(scale===0)return String(n);
  const raw=(n<0n?-n:n).toString().padStart(scale+1,"0");
  return (n<0n?"-":"")+raw.slice(0,-scale)+(raw.slice(-scale).replace(/0+$/,"")?"."+raw.slice(-scale).replace(/0+$/,""):"");
}
export function replayIdentityComplete(replay:ReplayStatus):boolean {
 const required=["old_data_old_definition","old_data_new_definition","new_data_old_definition","new_data_new_definition"];
 const [old,bCell,cCell,next]=required.map(label=>replay.cells.find(c=>c.label===label));
 const usable=[old,bCell,cCell,next].every(c=>c&&c.status==="completed"&&c.result_inr!==null&&decimal(c.result_inr)&&c.dataset_version_id&&c.definition_id&&c.content_hash&&c.sql_hash&&c.unit&&c.currency!==undefined);
 const sameData=(x:typeof old,y:typeof old)=>x?.dataset_version_id===y?.dataset_version_id&&x?.content_hash===y?.content_hash;
 const sameDefinition=(x:typeof old,y:typeof old)=>x?.definition_id===y?.definition_id&&x?.sql_hash===y?.sql_hash;
 const units=new Set(replay.cells.map(c=>JSON.stringify([c.unit,c.currency])));
 const complete=Boolean(replay.status==="completed"&&replay.cells.length===4&&usable&&
   old&&bCell&&cCell&&next&&sameData(old,bCell)&&sameData(cCell,next)&&sameDefinition(old,cCell)&&sameDefinition(bCell,next)&&
   old.dataset_version_id!==next.dataset_version_id&&old.definition_id!==next.definition_id&&units.size===1&&replay.attribution?.reconciles===true);
 return complete;
}
export function compareReportConflict(a:ReportContext,b:ReportContext,replay:ReplayStatus){
 const mismatch: string[]=fields.filter(k=>a[k].trim()&&b[k].trim()&&a[k].trim()!==b[k].trim()).map(k=>labels[k]);
 const missing: string[]=fields.filter(k=>!a[k].trim()||!b[k].trim()).map(k=>labels[k]);
 const old=replay.cells.find(c=>c.label==="old_data_old_definition");
 const next=replay.cells.find(c=>c.label==="new_data_new_definition");
 const complete=replayIdentityComplete(replay);
 const unit=old&&(old.currency??old.unit), nextUnit=next&&(next.currency??next.unit);
 // Replay metadata verifies the unit and IDs, not the operator's report period/filters.
 if(unit&&a.unit.trim()&&a.unit.trim()!==unit)mismatch.push("Original report vs replay unit");
 if(nextUnit&&b.unit.trim()&&b.unit.trim()!==nextUnit)mismatch.push("Corrected report vs replay unit");
 if(unit&&nextUnit&&unit!==nextUnit)mismatch.push("Replay cell units");
 if(!unit||!nextUnit)missing.push("Replay unit metadata");
 const validDates = [a.periodStart,a.periodEnd,b.periodStart,b.periodEnd].every(v=>/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v)&&a.periodStart<=a.periodEnd&&b.periodStart<=b.periodEnd;
 const valuesValid=Boolean(decimal(a.value)&&decimal(b.value));
 if(!valuesValid)missing.push("Both reported values (exact decimal)");
 if(!validDates)missing.push("Valid ordered reporting period");
 for(const context of [a,b]){try{new Intl.DateTimeFormat("en",{timeZone:context.timezone}).format(0)}catch{if(!missing.includes("Valid timezone"))missing.push("Valid timezone")}}
 if(mismatch.length||missing.length||!complete||!old?.result_inr||!next?.result_inr)return {state:"hold",mismatch,missing,complete,observed:null,replayed:null,oldGap:null,newGap:null,residual:null};
 const observed=difference(b.value,a.value),replayed=difference(next.result_inr,old.result_inr);
 const oldGap=difference(a.value,old.result_inr),newGap=difference(b.value,next.result_inr);
 const residual=observed!==null&&replayed!==null?difference(observed,replayed):null;
 return {state:oldGap==="0"&&newGap==="0"&&residual==="0"?"matched":"unreconciled",mismatch,missing,complete,observed,replayed,oldGap,newGap,residual};
}
