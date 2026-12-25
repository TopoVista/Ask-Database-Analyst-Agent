// Optional, local, synthetic workflow. Published skill guidance is adapted,
// not downloaded/executed at runtime; no credentials or remote requests.
export const WORKFLOW_SKILLS = Object.freeze([
 Object.freeze({title:"KPI Change Debugger",version:"1.0.0",slug:"kpi-change-debugger-why-did-the-number-move",url:"https://agensi.io/skills/kpi-change-debugger-why-did-the-number-move"}),
 Object.freeze({title:"CSV Diff and Reconciliation",version:"1.3.0",slug:"csv-diff-and-reconciliation",url:"https://agensi.io/skills/csv-diff-and-reconciliation"}),
]);
export const REVIEW_ITEMS=Object.freeze([
 ["scope","I checked the declared comparison scope and channel grain."],
 ["counterfactuals","I distinguished the two counterfactual cells (B/C) from the A/D endpoints."],
 ["arithmetic","I checked the three effects and did not add the symmetric split twice."],
].map(Object.freeze));
export const NEXT_STEPS=Object.freeze({
 both:"Investigate both changes: compare the channel aggregates to the ingestion ledger, then review the definition diff with Finance.",
 data:"Investigate the data correction: compare the keyed channel deltas to the ingestion ledger. Keep the definition change separately in scope.",
 definition:"Investigate the metric revision: inspect the marketplace exclusion in version history. Keep the data correction separately in scope.",
});
const CENTS=/^-?(?:0|[1-9]\d{0,24})$/;
const KEY_PART=/^[a-z][a-z0-9_-]{0,30}$/;
function index(rows){
 if(!Array.isArray(rows)||rows.length===0||rows.length>20)throw new Error("Missing or unsupported synthetic rows.");
 const result=new Map();
 for(const row of rows){
  if(!row||typeof row.channel!=="string"||typeof row.status!=="string"||!KEY_PART.test(row.channel)||!KEY_PART.test(row.status)||typeof row.amount_inr!=="string"||!CENTS.test(row.amount_inr))throw new Error("Invalid or missing stable key/amount.");
  const key=JSON.stringify([row.status,row.channel]);
  if(result.has(key))throw new Error("Duplicate stable key; keyed comparison blocked.");
  result.set(key,{channel:row.channel,status:row.status,value:BigInt(row.amount_inr)});
 }
 return result;
}
export function reconcileFixture(oldRows,newRows){
 const old=index(oldRows),corrected=index(newRows),keys=[...new Set([...old.keys(),...corrected.keys()])].sort();
 const counts={added:0,removed:0,changed:0,unchanged:0};let delta=0n;
 const records=keys.map(key=>{
  const a=old.get(key),b=corrected.get(key);
  const state=!a?"added":!b?"removed":a.value===b.value?"unchanged":"changed";
  counts[state]++;
  // Absent record remains null; zero here is only the change-sum identity.
  const value=(b?.value??0n)-(a?.value??0n);delta+=value;
  return {channel:(a??b).channel,status:(a??b).status,before:a===undefined?null:String(a.value),after:b===undefined?null:String(b.value),change:String(value),state};
 });
 return {mode:"keyed synthetic channel aggregate",key:["status","channel"],counts,records,net_change:String(delta)};
}
export function buildWorksheet(sample,confirmations=[],nextStep=""){
 if(!sample||sample.schema!=="metrictrace-synthetic-browser-sample/2"||sample.attribution?.reconciles!==true)throw new Error("A completed synthetic replay is required.");
 const diff=reconcileFixture(sample.fixture?.old,sample.fixture?.corrected);
 if(diff.records.some(row=>row.status!=="paid")||diff.net_change!==sample.attribution.data_effect)throw new Error("Snapshot differences do not reconcile to the sample data effect.");
 const checks=REVIEW_ITEMS.map(([id,label])=>({id,label,confirmed:confirmations.includes(id)}));
 const action=Object.hasOwn(NEXT_STEPS,nextStep)?{id:nextStep,text:NEXT_STEPS[nextStep]}:null;
 return {
  schema:"metrictrace-synthetic-review-worksheet/1",status:checks.every(check=>check.confirmed)&&action?"reviewer_marked_complete":"review_incomplete",
  scope:"Synthetic local review; reviewer marks are self-attestations, not evidence of real-world validation.",
  guidance:{creator:"Souradeep Ghosh",source:"Agensi",mode:"Local adaptation of free workflow guidance; no skill runtime or external connection",skills:WORKFLOW_SKILLS},
  comparison:sample,source_diff:diff,reviewer_checks:checks,next_action:action,
  limitations:["Keyed synthetic channel aggregates, not underlying order or CSV-file reconciliation.","No original SQL executed by this browser fixture; B/C are counterfactuals.","No insight into economic causation, underlying ledger or version history; suggested actions need separately authorized evidence.","SQL Join Auditor is not run: the fixture has no JOIN."],
 };
}
export function installReview(doc,{formatRupees,downloadWorksheet}){
 const node=(tag,text)=>{const element=doc.createElement(tag);element.textContent=text;return element;};
 const section=doc.getElementById("review-workflow"),form=doc.getElementById("review-form"),status=doc.getElementById("review-status"),button=doc.getElementById("review-download"),tbody=doc.getElementById("review-diff-body"),summary=doc.getElementById("review-diff-summary"),next=doc.getElementById("review-next");
 let sample=null;
 const confirmations=()=>Array.from(form.querySelectorAll('input[type="checkbox"]:checked')).map(input=>input.value);
 const current=()=>sample?buildWorksheet(sample,confirmations(),next.value):null;
 const paint=()=>{
  const worksheet=current();
  button.disabled=worksheet?.status!=="reviewer_marked_complete";
  status.textContent=worksheet?worksheet.reviewer_checks.filter(c=>c.confirmed).length+" of 3 reviewer checks marked · "+(worksheet.next_action?"Next investigation selected":"Choose the next investigation first"):"Replay the sample before reviewing it.";
 };
 form.addEventListener("change",paint);
 form.addEventListener("submit",event=>{
  event.preventDefault();const worksheet=current();
  if(worksheet?.status!=="reviewer_marked_complete")return;
  downloadWorksheet(worksheet);
 });
 return {
  enable(active){
   sample=active;form.reset();section.open=false;tbody.replaceChildren();
   const diff=current().source_diff;
   for(const row of diff.records){
    const tr=doc.createElement("tr");const label=node("th",row.channel);label.scope="row";tr.append(label);
    for(const value of [row.before,row.after,row.change])tr.append(node("td",value===null?"Not present":formatRupees(value)));
    tbody.append(tr);
   }
   summary.textContent=diff.counts.changed+" of "+diff.records.length+" channel aggregates changed · net "+formatRupees(diff.net_change)+" matches data-only effect.";
   section.hidden=false;paint();
  },
  disable(){
   sample=null;form.reset();tbody.replaceChildren();summary.textContent="";section.open=false;section.hidden=true;paint();
  },
 };
}
