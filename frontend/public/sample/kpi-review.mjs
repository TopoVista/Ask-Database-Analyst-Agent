import {decompose} from "./replayMath.mjs";

export const HEADER="record_id,segment,channel,status,amount_inr";
export const MAX_BYTES=262144, MAX_ROWS=1000, MAX_SEGMENTS=100;
export const DEFINITIONS=Object.freeze({
 all_paid:{label:"All paid channels",rule:"status = paid"},
 exclude_marketplace:{label:"Paid, excluding marketplace",rule:"status = paid AND channel != marketplace"},
 direct_paid:{label:"Direct paid only",rule:"status = paid AND channel = direct"},
 marketplace_paid:{label:"Marketplace paid only",rule:"status = paid AND channel = marketplace"},
});
export const EXAMPLE=Object.freeze({
 reportDate:"2026-12-21",oldDate:"2026-12-22",newDate:"2026-12-23",oldDefinition:"all_paid",newDefinition:"exclude_marketplace",
 oldCsv:HEADER+"\nN-001,North,direct,paid,1200000.00\nS-001,South,direct,paid,900000.00\nN-002,North,marketplace,paid,200000.00\nM-001,,marketplace,paid,100000.00\nP-001,South,direct,pending,100000.00",
 newCsv:HEADER+"\nN-001,North,direct,paid,1100000.00\nS-001,South,direct,paid,700000.00\nN-002,North,marketplace,paid,280000.00\nM-001,,marketplace,paid,140000.00\nP-001,South,direct,refunded,100000.00",
});
const encoder=new TextEncoder();
const ordered=(a,b)=>a<b?-1:a>b?1:0;
const channels=new Set(["direct","marketplace","partner"]);
const statuses=new Set(["paid","pending","refunded","cancelled"]);
const segmentName=value=>value===null?"(Missing segment)":value;
const segmentKey=value=>value===null?"0":("1"+value);
function csvLine(line) {
 const fields=[];let field="",quoted=false,closed=false;
 for(let i=0;i<line.length;i++){
  const c=line[i];
  if(quoted){if(c==='"'){if(line[i+1]==='"'){field+='"';i++}else{quoted=false;closed=true}}else field+=c;continue}
  if(c==='"'&&!field&&!closed){quoted=true;continue}
  if(c===","){fields.push(field.trim());field="";closed=false;continue}
  if(c==='"'||closed)throw Error("Malformed CSV quoting.");
  field+=c;
 }
 if(quoted)throw Error("Unclosed CSV quote; multiline fields are not supported.");
 fields.push(field.trim());return fields;
}
function paise(value) {
 if(!/^\d{1,12}(?:\.\d{1,2})?$/.test(value))throw Error("Amount must be a nonnegative INR number with at most two decimal places and 12 whole digits.");
 const [whole,frac=""]=value.split(".");return String(BigInt(whole)*100n+BigInt(frac.padEnd(2,"0")));
}
export function parseSnapshot(value) {
 if(typeof value!=="string"||encoder.encode(value).length>MAX_BYTES)throw Error("Snapshot exceeds 256 KiB.");
 const lines=value.replace(/^\uFEFF/,"").replace(/\r\n/g,"\n").split("\n");
 if(lines[0].trim()!==HEADER)throw Error("CSV header must be "+HEADER+".");
 const nonempty=lines.slice(1).map((line,i)=>({line,i:i+2})).filter(x=>x.line.trim());
 if(!nonempty.length||nonempty.length>MAX_ROWS)throw Error("Snapshot must contain 1–1,000 records; no missing history may be treated as zero.");
 const ids=new Set(),rows=[];
 for(const {line,i} of nonempty){
  try {
   if(/[\x00-\x1f]/.test(line))throw Error("Control characters are not supported.");
   const fields=csvLine(line);if(fields.length!==5)throw Error("Expected five CSV fields.");
   const [id,segment,channel,status,amount]=fields;
   if(!/^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$/.test(id))throw Error("Record IDs use 1–48 letters, digits, underscores or hyphens.");
   if(ids.has(id))throw Error("Duplicate record ID "+id+".");
   if(segment&&!/^[A-Za-z0-9][A-Za-z0-9 _-]{0,47}$/.test(segment))throw Error("Segment uses 1–48 letters, digits, spaces, underscores or hyphens; blank means missing.");
   if(!channels.has(channel)||!statuses.has(status))throw Error("Use channel direct, marketplace or partner; status paid, pending, refunded or cancelled.");
   ids.add(id);rows.push({record_id:id,segment:segment||null,channel,status,amount_paise:paise(amount)});
  }catch(e){throw Error("Row "+i+": "+e.message)}
 }
 return rows;
}
function validDate(v) {
 if(typeof v!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(v)||v.startsWith("0000"))return false;
 const t=Date.parse(v+"T00:00:00Z");return Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===v;
}
function checkDates({reportDate,oldDate,newDate}) {
 if(![reportDate,oldDate,newDate].every(validDate))throw Error("Choose a valid report day and both capture dates.");
 if(reportDate>oldDate||oldDate>=newDate)throw Error("Both snapshots must describe the same report day; original capture is on/after that day, and corrected capture is later.");
}
function definition(key) {
 if(!Object.hasOwn(DEFINITIONS,key))throw Error("Choose a supported paid-revenue definition.");
 return {key,...DEFINITIONS[key]};
}
function included(row,key) {
 if(row.status!=="paid")return {included:false,reason:"Excluded: status "+row.status};
 if(key==="all_paid")return {included:true,reason:"Included: paid"};
 const matches=key==="exclude_marketplace"?row.channel!=="marketplace":key==="direct_paid"?row.channel==="direct":row.channel==="marketplace";
 return {included:matches,reason:matches?"Included: paid and channel matches":"Excluded: channel "+row.channel};
}
function inspect(rows,key) {
 const evidence=rows.map(row=>({...row,...included(row,key)}));
 return {total_paise:String(evidence.reduce((sum,r)=>sum+(r.included?BigInt(r.amount_paise):0n),0n)),rows:evidence};
}
const descriptors=[["A","old","old"],["B","old","new"],["C","new","old"],["D","new","new"]];
function cellsFor(oldRows,newRows,oldDef,newDef) {
 return Object.fromEntries(descriptors.map(([letter,snapshot,version])=>{
  const rows=snapshot==="old"?oldRows:newRows, def=version==="old"?oldDef:newDef;
  return [letter,{letter,snapshot,definition:version,...inspect(rows,def)}];
 }));
}
const attribution=cells=>decompose(...["A","B","C","D"].map(k=>BigInt(cells[k].total_paise)));
const halfTwice=v=>{
 if(!/^-?\d+(?:\.5)?$/.test(v))throw Error("Internal arithmetic invalid.");
 const [whole,half]=v.split(".");return BigInt(whole)*2n+(half?(v.startsWith("-")?-1n:1n):0n);
};
async function sha(text) {
 if(!globalThis.crypto?.subtle)throw Error("Browser SHA-256 is unavailable. Use a secure browser context; no receipt generated.");
 const digest=await globalThis.crypto.subtle.digest("SHA-256",encoder.encode(text));
 return [...new Uint8Array(digest)].map(byte=>byte.toString(16).padStart(2,"0")).join("");
}
export async function compareKpi(input,origin="user_supplied",mode="definition_change") {
 checkDates(input);
 const oldDef=definition(input.oldDefinition), newDef=definition(input.newDefinition);
 if(!["definition_change","data_only"].includes(mode))throw Error("Choose a supported review mode.");
 if(mode==="definition_change"&&oldDef.key===newDef.key)throw Error("Choose two different supported definitions for a definition-change review.");
 if(mode==="data_only"&&oldDef.key!==newDef.key)throw Error("A data-only correction requires the same supported definition for both snapshots.");
 if(!["synthetic","edited_example","user_supplied"].includes(origin))throw Error("Unknown input origin.");
 let oldRows,newRows;
 try{oldRows=parseSnapshot(input.oldCsv)}catch(e){throw Error("Original snapshot: "+e.message)}
 try{newRows=parseSnapshot(input.newCsv)}catch(e){throw Error("Corrected snapshot: "+e.message)}
 const groups=new Map();
 for(const [version,rows] of [["old",oldRows],["new",newRows]])for(const row of rows){
  const key=segmentKey(row.segment), current=groups.get(key)??{segment:row.segment,old:[],new:[]};
  current[version].push(row);groups.set(key,current);
 }
 if(groups.size>MAX_SEGMENTS)throw Error("At most 100 distinct segments across the snapshots.");
 const cells=cellsFor(oldRows,newRows,oldDef.key,newDef.key), effects=attribution(cells);
 const segments=[...groups.entries()].sort(([a],[b])=>ordered(a,b)).map(([,group])=>{
  const matrix=cellsFor(group.old,group.new,oldDef.key,newDef.key);
  return {segment:group.segment,label:segmentName(group.segment),cells_paise:Object.fromEntries(Object.entries(matrix).map(([key,value])=>[key,value.total_paise])),attribution:attribution(matrix)};
 });
 const remainder={};
 for(const key of ["A","B","C","D"])remainder[key]=String(BigInt(cells[key].total_paise)-segments.reduce((sum,s)=>sum+BigInt(s.cells_paise[key]),0n));
 const effectResidual={};
 for(const key of ["data_effect","definition_effect","interaction_effect","total_change","data_contribution","definition_contribution"]){
  effectResidual[key]=String(halfTwice(effects[key])-segments.reduce((sum,s)=>sum+halfTwice(s.attribution[key]),0n));
 }
 if(!effects.reconciles||segments.some(s=>!s.attribution.reconciles)||Object.values(remainder).some(v=>v!=="0")||Object.values(effectResidual).some(v=>v!=="0"))throw Error("Segment evidence does not reconcile; no receipt generated.");
 const [oldHash,newHash,oldDefinitionHash,newDefinitionHash]=await Promise.all([
  sha(input.oldCsv),sha(input.newCsv),sha(JSON.stringify({schema:"metrictrace-paid-revenue/v1",key:oldDef.key,rule:oldDef.rule})),
  sha(JSON.stringify({schema:"metrictrace-paid-revenue/v1",key:newDef.key,rule:newDef.rule}))
 ]);
 return {
  schema:"metrictrace-local-kpi-review/1",...(mode==="data_only"?{review_mode:mode}:{}),input_origin:origin,report_date:input.reportDate,currency:"INR",unit:"paise; symmetric attribution may contain half a paise",
  scope:"Same report day asserted by operator; paid revenue only, supplied snapshots; arithmetic, not causal inference or verified financial statements.",
  snapshots:{old:{captured_date:input.oldDate,hash_sha256:oldHash,row_count:oldRows.length,submitted_csv_text:input.oldCsv},new:{captured_date:input.newDate,hash_sha256:newHash,row_count:newRows.length,submitted_csv_text:input.newCsv}},
  definitions:{old:{...oldDef,hash_sha256:oldDefinitionHash},new:{...newDef,hash_sha256:newDefinitionHash}},
  cells,attribution:effects,segments,segment_remainder_paise:remainder,effect_residual_half_paise:effectResidual,reconciles:true,
 };
}
export function formatINR(v){
 const m=/^(-?)(\d+)(\.5)?$/.exec(v);if(!m)return "Unavailable";
 const amount=BigInt(m[2]);const whole=amount/100n,paise=String(amount%100n).padStart(2,"0");
 return (m[1]?"−":"")+"₹"+new Intl.NumberFormat("en-IN",{maximumFractionDigits:0}).format(whole)+"."+paise+(m[3]?"5":"");
}
