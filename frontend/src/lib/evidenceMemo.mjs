// Deliberately allowlisted portable evidence. No row data, free text, SQL, source
// names, credentials, model outputs, or raw API objects are copied.
const LABELS=["old_data_old_definition","old_data_new_definition","new_data_old_definition","new_data_new_definition"];
const EFFECTS=["total_change","data_effect","definition_effect","interaction_effect","data_contribution","definition_contribution"];
const STAGES=["receipt_verify","dataset_diff","definition_lineage","contract_evidence","ai_priority"];
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SHA=/^[0-9a-f]{64}$/i;
const DEC=/^-?\d{1,36}(?:\.\d{1,24})?$/;
const token=(v)=>typeof v==="string"&&/^[A-Za-z0-9 _/%.-]{1,40}$/.test(v);
const date=(v)=>typeof v==="string"&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?$/.test(v)&&Number.isFinite(Date.parse(v));
const fail=()=>{throw Error("The retained report and currently authorized receipt/replay could not be verified together. No memo was created.")};
const matches=(rx,v)=>typeof v==="string"&&rx.test(v);
const normalize=(v)=>{if(!matches(DEC,v))fail();const [i,f=""]=v.split(".");const sign=i.startsWith("-")?"-":"";const whole=BigInt(i).toString().replace(/^-/,"");const frac=f.replace(/0+$/,"");return (whole==="0"&&!frac?"":sign)+whole+(frac?"."+frac:"")};
const equalAmount=(a,b)=>normalize(a)===normalize(b);
export function buildEvidenceMemo(inv,receipt,replay){
 const r=inv?.report, p=receipt?.receipt, v=receipt?.verification, avail=receipt?.evidence_availability;
 if(!r||r.kind!=="metric_replay_investigation"||!["completed","partial"].includes(inv.status)||!matches(UUID,inv.id)||!matches(UUID,inv.workspace_id)||!date(r.generated_at)||!date(p?.created_at))fail();
 if(!matches(UUID,r.receipt_id)||!matches(UUID,r.replay_id)||!matches(SHA,r.receipt_integrity_sha256)||receipt.id!==r.receipt_id||receipt.replay_id!==r.replay_id||p?.replay_id!==r.replay_id||replay?.replay_id!==r.replay_id||replay.status!=="completed"||receipt.integrity_sha256!==r.receipt_integrity_sha256||p.integrity_sha256!==r.receipt_integrity_sha256||v?.valid!==true||v.integrity_valid!==true||v.reconciliation_valid!==true||p.attribution?.reconciles!==true||replay.attribution?.reconciles!==true)fail();
 if(avail?.status!=="AVAILABLE"||!Array.isArray(avail.items)||avail.items.length!==8||new Set(avail.items.map(i=>i.cell+":"+i.kind)).size!==8||!avail.items.every(i=>LABELS.includes(i.cell)&&["dataset","definition"].includes(i.kind)&&i.state==="AVAILABLE"))fail();
 if(Object.keys(p.cells??{}).length!==4||!Array.isArray(replay.cells)||replay.cells.length!==4||new Set(replay.cells.map(c=>c.label)).size!==4)fail();
 const unit=replay.cells[0]?.unit,currency=replay.cells[0]?.currency??null;
 if(!token(unit)||currency!==null&&!token(currency)||!replay.cells.every(c=>c.unit===unit&&(c.currency??null)===currency))fail();
 const cells=LABELS.map(label=>{
  const c=p.cells[label], live=replay.cells.find(x=>x.label===label);
  if(!live||!c||live.status!=="completed"||!matches(UUID,live.id)||!matches(UUID,c.dataset?.id)||!matches(UUID,c.definition?.id)||!matches(SHA,c.dataset?.content_hash)||!matches(SHA,c.definition?.sql_hash)||(c.execution_fingerprint!==""&&!matches(SHA,c.execution_fingerprint))||live.dataset_version_id!==c.dataset.id||live.definition_id!==c.definition.id||live.content_hash!==c.dataset.content_hash||live.sql_hash!==c.definition.sql_hash||!equalAmount(live.result_inr,c.result))fail();
  return {label,cell_id:live.id,result:c.result,dataset_version_id:c.dataset.id,dataset_hash:c.dataset.content_hash,definition_id:c.definition.id,definition_hash:c.definition.sql_hash,execution_fingerprint:c.execution_fingerprint||null};
 });
 if(new Set(cells.map(c=>c.cell_id)).size!==4||cells[0].dataset_version_id!==cells[1].dataset_version_id||cells[2].dataset_version_id!==cells[3].dataset_version_id||cells[0].definition_id!==cells[2].definition_id||cells[1].definition_id!==cells[3].definition_id)fail();
 const attribution=Object.fromEntries(EFFECTS.map(k=>{if(!equalAmount(p.attribution[k],replay.attribution[k]))fail();return [k,p.attribution[k]]}));
 const stages=r.stages;
 if(!Array.isArray(stages)||stages.length<4||stages.length>5||new Set(stages.map(x=>x.key)).size!==stages.length||!stages.every(s=>STAGES.includes(s.key)&&["completed","skipped","failed"].includes(s.status))||!STAGES.slice(0,4).every(k=>stages.some(s=>s.key===k))||!stages.some(s=>s.key==="receipt_verify"&&s.status==="completed"))fail();
 const coverage=STAGES.filter(k=>stages.some(s=>s.key===k)).map(key=>({stage:key,status:stages.find(s=>s.key===key).status}));
 const missing=coverage.filter(s=>s.status!=="completed").map(s=>s.stage);
 if(inv.status==="completed"&&missing.length)fail();
 const memo={schema:"metrictrace-review-memo/v1",review_status:"UNREVIEWED",investigation_id:inv.id,workspace_id:inv.workspace_id,replay_id:r.replay_id,receipt_id:r.receipt_id,receipt_integrity_sha256:r.receipt_integrity_sha256,investigation_generated_at:r.generated_at,receipt_created_at:p.created_at,investigation_status:inv.status,receipt_integrity:"VERIFIED_BY_PLATFORM",reconciliation:"RECONCILED_BY_PLATFORM",retained_metadata_availability:"AVAILABLE_AT_EXPORT",unit,currency,cell_count:4,cells,attribution,evidence_coverage:(missing.length||cells.some(c=>!c.execution_fingerprint))?"PARTIAL":"COMPLETE",missing_execution_fingerprints:cells.filter(c=>!c.execution_fingerprint).map(c=>c.label),specialist_coverage:coverage,missing_or_skipped_stages:missing,limitations:["Arithmetic attribution is not causal proof.","Available retained platform metadata does not establish source-system custody.","Specialist stages describe the stored investigation, not a new execution.","Review draft only; no approval, publication, source mutation or model call is performed by this export."]};
 const lines=["# MetricTrace evidence review memo","","Status: UNREVIEWED — "+inv.status.toUpperCase()+" investigation","Arithmetic attribution, not causal proof. No approval or publication.","","Investigation: "+memo.investigation_id,"Replay: "+memo.replay_id,"Receipt: "+memo.receipt_id,"Receipt SHA-256: "+memo.receipt_integrity_sha256,"Generated: "+memo.investigation_generated_at,"Unit: "+(currency??unit),"Receipt integrity / reconciliation: verified by platform; retained metadata available at export.","Evidence coverage: "+memo.evidence_coverage,"Missing execution fingerprints: "+(memo.missing_execution_fingerprints.join(", ")||"none"),"","## Four controlled calculations","","| Data / definition | Exact value | Cell ID |","|---|---:|---|",...cells.map(c=>"| "+c.label.replaceAll("_"," ")+" | "+c.result+" | "+c.cell_id+" |"),"","## Attribution and coverage","",...EFFECTS.map(k=>"- "+k.replaceAll("_"," ")+": "+attribution[k]),"",...coverage.map(s=>"- "+s.stage.replaceAll("_"," ")+": "+s.status),missing.length?"Unresolved coverage: "+missing.join(", "):"All recorded stages completed.", "","## Exact evidence identities","",...cells.flatMap(c=>["- "+c.label,"  - Dataset: "+c.dataset_version_id+" / "+c.dataset_hash,"  - Definition: "+c.definition_id+" / "+c.definition_hash,"  - Execution fingerprint: "+(c.execution_fingerprint??"Not recorded")]),"","## Limitations and human review","",...memo.limitations.map(s=>"- "+s),"","Reviewer/disposition: ____________________",""];
 return {memo,markdown:lines.join("\n")};
}
