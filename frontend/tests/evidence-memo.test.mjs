import test from "node:test";
import assert from "node:assert/strict";
import {buildEvidenceMemo} from "../src/lib/evidenceMemo.mjs";
const uuid=n=>"00000000-0000-0000-0000-"+String(n).padStart(12,"0"),sha=n=>String(n).repeat(64);
const labels=["old_data_old_definition","old_data_new_definition","new_data_old_definition","new_data_new_definition"];
function fixture(){
 const attr={total_change:"-600000",data_effect:"-180000",definition_effect:"-300000",interaction_effect:"-120000",data_contribution:"-240000",definition_contribution:"-360000",reconciles:true};
 const replay={replay_id:uuid(2),status:"completed",attribution:attr,cells:labels.map((label,i)=>({id:uuid(i+10),label,status:"completed",result_inr:["2400000","2100000","2220000","1800000"][i],dataset_version_id:uuid(i<2?20:21),definition_id:uuid(i%2?31:30),content_hash:sha(i<2?2:3),sql_hash:sha(i%2?5:4),unit:"INR",currency:"INR"}))};
 const receipt={id:uuid(3),replay_id:uuid(2),integrity_sha256:sha(1),created_at:"2026-12-31T12:00:00Z",verification:{valid:true,integrity_valid:true,reconciliation_valid:true},evidence_availability:{status:"AVAILABLE",items:labels.flatMap(cell=>["dataset","definition"].map(kind=>({cell,kind,state:"AVAILABLE"})))},receipt:{created_at:"2026-12-31T12:00:00Z",replay_id:uuid(2),integrity_sha256:sha(1),attribution:structuredClone(attr),cells:Object.fromEntries(replay.cells.map(x=>[x.label,{result:x.result_inr,dataset:{id:x.dataset_version_id,content_hash:x.content_hash},definition:{id:x.definition_id,sql_hash:x.sql_hash},execution_fingerprint:sha(6),raw_rows:["SECRET"]}]))}};
 const inv={id:uuid(1),workspace_id:uuid(99),status:"partial",question:"SECRET",report:{kind:"metric_replay_investigation",generated_at:"2026-12-31T12:00:01Z",receipt_id:uuid(3),replay_id:uuid(2),receipt_integrity_sha256:sha(1),stages:["receipt_verify","dataset_diff","definition_lineage","contract_evidence"].map(key=>({key,status:key==="contract_evidence"?"skipped":"completed",output:{raw_rows:["SECRET"]}}))}};
 return {inv,receipt,replay};
}
test("memo binds exact version and preserves partial status without exporting source rows",()=>{
 const f=fixture(),a=buildEvidenceMemo(f.inv,f.receipt,f.replay),b=buildEvidenceMemo(f.inv,f.receipt,f.replay);
 assert.deepEqual(a,b);assert.equal(a.memo.investigation_status,"partial");assert.deepEqual(a.memo.missing_or_skipped_stages,["contract_evidence"]);assert.equal(a.memo.review_status,"UNREVIEWED");assert.equal(a.memo.cells[3].cell_id,uuid(13));assert.equal(a.memo.attribution.total_change,"-600000");assert.ok(!JSON.stringify(a).includes("SECRET"));assert.match(a.markdown,/not causal proof/i);
});
test("withholds memo on corrupt identities, missing evidence, unit conflict, incomplete or unreconciled data",()=>{
 for(const alter of [
  f=>f.receipt.verification.valid=false,
  f=>f.receipt.verification.reconciliation_valid=false,
  f=>f.receipt.evidence_availability.status="MISSING_EVIDENCE",
  f=>f.receipt.evidence_availability.items[0].state="HASH_MISMATCH",
  f=>f.replay.cells[1].definition_id=uuid(99),
  f=>f.replay.cells[1].currency="USD",
  f=>f.replay.cells[1].status="failed",
  f=>f.replay.cells[1].result_inr="0",
  f=>f.receipt.integrity_sha256=sha(9),
  f=>f.replay.attribution.total_change="-5",
  f=>f.inv.status="completed",
  f=>f.inv.report.stages[0].status="skipped"
 ]){const f=fixture();alter(f);assert.throws(()=>buildEvidenceMemo(f.inv,f.receipt,f.replay),/No memo was created/)}
});

test("legacy empty execution fingerprints are explicitly unavailable, never fabricated",()=>{const f=fixture();f.receipt.receipt.cells.old_data_old_definition.execution_fingerprint="";const {memo,markdown}=buildEvidenceMemo(f.inv,f.receipt,f.replay);assert.equal(memo.evidence_coverage,"PARTIAL");assert.deepEqual(memo.missing_execution_fingerprints,["old_data_old_definition"]);assert.match(markdown,/Execution fingerprint: Not recorded/);});