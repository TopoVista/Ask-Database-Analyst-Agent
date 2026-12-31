"""One bounded metric investigation over a completed replay and its receipt.

No arbitrary SQL, no new source connection, no raw row retention, no external
model by default. The existing replay and the verified receipt remain authority.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, NAMESPACE_URL, uuid5

from sqlalchemy import select

from app.models.investigation import Investigation, InvestigationTask
from app.models.metrictrace import ReplayJob, ReplayCell, MetricDefinition, Metric, DatasetVersion, MetricSource
from app.infrastructure.capture import CaptureTable
from app.services.metrictrace_service import MetricTraceService
from metrictrace_sdk.dataset_diff import DatasetDiffError
from metrictrace_sdk.lineage import LineageError
from metrictrace_sdk.reporting import generate_platform_investigation_report, build_platform_investigation_plan


async def choose_priority_with_ai(categories: list[str]) -> tuple[str, str | None]:
    """Optional, bounded advisory classification. Only categories, never values,
    names, IDs, SQL, rows, credentials, questions or source data reach the model.
    No fallback is presented as actual model execution.
    """
    from app.services.llm_service import LLMService
    try:
        llm = LLMService()
        if llm.client is None:
            return "unavailable", None
        response = await asyncio.wait_for(llm.client.with_options(max_retries=0).chat.completions.create(
            model=llm.model,
            messages=[{"role":"system","content":"Choose exactly one of the supplied review categories as a cautious first follow-up. Return only the category token. Never infer cause or invent evidence."},
                      {"role":"user","content":json.dumps({"categories":categories})}],
            temperature=0, max_tokens=24), timeout=12)
        chosen = (response.choices[0].message.content or "").strip().lower()
        return ("completed",chosen) if chosen in categories else ("unavailable",None)
    except Exception:
        return "unavailable",None


async def run_receipt_investigator(db, user, replay_id: UUID, *, key_columns: list[str], table: CaptureTable | None, use_ai: bool) -> dict:
    service = MetricTraceService(db)
    # Lock the replay only during explicit investigation; same inputs reopen the
    # same persisted result. Authorization precedes any private evidence read.
    replay = await db.get(ReplayJob, replay_id)
    if replay is None:
        raise LookupError("Replay not found")
    await service._workspace_writer(user, replay.workspace_id)
    replay = await db.get(ReplayJob, replay_id, with_for_update=True, populate_existing=True)
    if replay is None or replay.status != "completed":
        raise ValueError("A completed replay is required.")
    if len(set(key_columns)) != len(key_columns) or any(not key.strip() or len(key)>128 for key in key_columns):
        raise ValueError("Key columns must be distinct, nonempty names of at most 128 characters.")
    scope = {"replay_id":str(replay_id),"key_columns":key_columns,"table": {"schema":table.schema,"table":table.table} if table else None,"ai_requested":use_ai}
    run_id = uuid5(NAMESPACE_URL, "metrictrace:receipt-investigator:v1:"+str(user.id)+":"+json.dumps(scope,sort_keys=True))
    old = await db.get(Investigation, run_id)
    if old is not None:
        if old.workspace_id != replay.workspace_id or old.user_id != user.id or old.context_json.get("scope") != scope:
            raise LookupError("Investigation not found")
        return {"investigation_id":str(old.id),"status":old.status,"report":old.report_json}
    receipt = await service.create_decision_receipt(user,replay_id)
    if not receipt["verification"]["valid"] or receipt["integrity_sha256"] != receipt["receipt"]["integrity_sha256"] or receipt["receipt"]["replay_id"] != str(replay_id):
        raise ValueError("The stored receipt does not match this replay.")
    brief = generate_platform_investigation_report(receipt["receipt"])
    plan = build_platform_investigation_plan(receipt["receipt"])
    cells = receipt["receipt"]["cells"]
    a,b,c,d=(cells[k] for k in ("old_data_old_definition","old_data_new_definition","new_data_old_definition","new_data_new_definition"))
    recorded = {cell.label: cell for cell in (await db.execute(select(ReplayCell).where(ReplayCell.replay_job_id == replay_id))).scalars()}
    if set(recorded) != set(cells) or len(cells) != 4:
        raise ValueError("Receipt must bind all four replay cells.")
    for label, cell in cells.items():
        actual = recorded[label]
        if (actual.status != "completed" or str(actual.definition_id) != cell["definition"]["id"]
            or str(actual.dataset_version_id) != cell["dataset"]["id"] or actual.result_text != cell["result"]
            or actual.execution_fingerprint != cell["execution_fingerprint"]):
            raise ValueError("Receipt cell evidence does not match the recorded replay.")
    if (a["dataset"] != b["dataset"] or c["dataset"] != d["dataset"]
        or a["definition"] != c["definition"] or b["definition"] != d["definition"]):
        raise ValueError("Receipt cells do not form a consistent two-by-two matrix.")
    # Revalidate scope and units even for receipts produced by older routes.
    definition_rows=(await db.execute(select(MetricDefinition,Metric).join(Metric,MetricDefinition.metric_id==Metric.id).where(Metric.workspace_id==replay.workspace_id,MetricDefinition.id.in_([UUID(a["definition"]["id"]),UUID(d["definition"]["id"])])))).all()
    dataset_rows=(await db.execute(select(DatasetVersion,MetricSource).join(MetricSource,DatasetVersion.source_id==MetricSource.id).where(MetricSource.workspace_id==replay.workspace_id,DatasetVersion.id.in_([UUID(a["dataset"]["id"]),UUID(d["dataset"]["id"])])))).all()
    definitions={str(item.id):(item,metric) for item,metric in definition_rows}
    datasets={str(item.id):(item,source) for item,source in dataset_rows}
    scope_info=None
    if all(cell["definition"]["id"] in definitions and cell["dataset"]["id"] in datasets for cell in (a,b,c,d)):
        old_def,old_metric=definitions[a["definition"]["id"]];new_def,new_metric=definitions[d["definition"]["id"]]
        old_data,old_source=datasets[a["dataset"]["id"]];new_data,new_source=datasets[d["dataset"]["id"]]
        if old_metric.id!=new_metric.id or old_source.id!=new_source.id or (old_def.unit,old_def.currency)!=(new_def.unit,new_def.currency):
            raise ValueError("The replay does not bind comparable source, metric and units.")
        scope_info={"metric":old_metric.name,"source":old_source.name,"unit":old_def.unit,"currency":old_def.currency,"old_capture":old_data.captured_at.isoformat(),"new_capture":new_data.captured_at.isoformat()}
    if scope_info is None:
        raise ValueError("Receipt evidence is outside the authorized metric/source scope.")
    for cell in (a,b,c,d):
        definition,_ = definitions[cell["definition"]["id"]]
        dataset,_ = datasets[cell["dataset"]["id"]]
        if (not definition.normalized_sql_hash or definition.normalized_sql_hash != cell["definition"]["sql_hash"]
            or not dataset.content_hash or dataset.content_hash != cell["dataset"]["content_hash"]
            or dataset.content_hash != cell["dataset"]["manifest_hash"]):
            raise ValueError("Receipt evidence hash no longer matches retained metadata.")
    # Output pagination does not bound input work. Conservatively exclude entire
    # snapshots outside this synchronous interactive budget; report exact partial.
    work_rows = old_data.row_count + new_data.row_count
    work_bytes = old_data.byte_size + new_data.byte_size
    bounded = (0 <= old_data.row_count <= 20_000 and 0 <= new_data.row_count <= 20_000
               and 0 <= old_data.byte_size <= 8*1024*1024 and 0 <= new_data.byte_size <= 8*1024*1024)
    tasks=[]; insights=[]; warnings=[]
    def record(key,title,status,output,refs,started=None):
        now=datetime.now(timezone.utc)
        tasks.append(InvestigationTask(investigation_id=run_id,task_key=key,capability_id=key,title=title,status=status,inputs_json={},output_json=output,evidence_refs_json=refs,warnings_json=[] if status=="completed" else [output["insight"]],started_at=now,completed_at=now,duration_ms=int((time.monotonic()-started)*1000) if started else 0))
        (insights if status=="completed" else warnings).append(output["insight"])
    record("receipt_verify","Verify receipt and exact arithmetic","completed",{"insight":"Four completed cells reconcile; receipt integrity verified.","digest":receipt["integrity_sha256"]},["receipt.integrity_sha256","receipt.cells","receipt.attribution"])
    available=receipt["evidence_availability"]["status"]=="AVAILABLE" and scope_info is not None
    data_changed=Decimal(a["result"])!=Decimal(c["result"]) or Decimal(b["result"])!=Decimal(d["result"])
    definition_changed=a["definition"]["sql_hash"]!=d["definition"]["sql_hash"]
    if data_changed and available and bounded:
        started=time.monotonic()
        try:
            result=await service.compare_dataset_versions(user,replay.workspace_id,UUID(a["dataset"]["id"]),UUID(d["dataset"]["id"]),key_columns,old_table=table,limit=1,interactive_max_bytes=8*1024*1024)
            diff=result["comparison"]
            comparable=diff["summary"].get("comparable",False)
            output={"insight":"Dataset comparison completed; counts describe changed records, not business causality." if comparable else "Dataset comparison cannot pair the supplied inputs.","fingerprint":diff["fingerprint"],"summary":diff["summary"],"key_validation":diff.get("key_validation"),"schema_change_count":len(diff.get("schema_changes",[])),"table":result["old_table"]}
            record("dataset_diff","Compare immutable dataset versions","completed" if comparable else "skipped",output,["receipt.cells.old_data_old_definition.dataset","receipt.cells.new_data_new_definition.dataset"],started)
        except (DatasetDiffError,LookupError,ValueError,OSError):
            record("dataset_diff","Compare immutable dataset versions","skipped",{"insight":"Dataset evidence could not be compared. Verify retained objects or select the same table in both versions."},["receipt.cells"],started)
    else:
        record("dataset_diff","Compare immutable dataset versions","skipped",{"insight":"Input exceeds the interactive budget (20,000 rows / 8 MiB per snapshot); use a separately bounded evidence analysis." if available and data_changed and not bounded else "No measured data movement in either rule." if available else "Retained evidence is unavailable; no data comparison performed."},["receipt.cells"])
    if definition_changed and available and bounded:
        started=time.monotonic()
        # Run both exact stored definitions against the same retained snapshot's
        # static lineage. No LLM-generated SQL, no live source query.
        try:
            old_line=await service.snapshot_metric_lineage(user,replay.workspace_id,UUID(a["definition"]["id"]),UUID(d["dataset"]["id"]),interactive_max_bytes=256*1024)
            new_line=await service.snapshot_metric_lineage(user,replay.workspace_id,UUID(d["definition"]["id"]),UUID(d["dataset"]["id"]),interactive_max_bytes=256*1024)
            def summary(item):
                return {"id":item["id"],"fingerprint":item["fingerprint"],"source_tables":item["lineage"].get("source_tables",[]),"uncertainty_count":len(item["lineage"].get("uncertainty",[]))}
            record("definition_lineage","Compare static lineage for exact rule versions","completed",{"insight":"The definition hash changed; static lineage was recorded for both definitions on the same data version. This is not runtime lineage or causal proof.","original":summary(old_line),"corrected":summary(new_line)},["receipt.cells.old_data_old_definition.definition","receipt.cells.new_data_new_definition.definition"],started)
        except (LineageError,DatasetDiffError,LookupError,ValueError,OSError):
            record("definition_lineage","Compare static lineage for exact rule versions","skipped",{"insight":"Static lineage is unavailable for the retained rule/snapshot; the numerical definition effect remains recorded."},["receipt.cells"],started)
    else:
        record("definition_lineage","Compare static lineage for exact rule versions","skipped",{"insight":"Input exceeds the interactive evidence budget." if available and definition_changed and not bounded else "Definition hash unchanged." if available else "Retained evidence unavailable; no static lineage run."},["receipt.cells"])
    contracts=brief["contract_findings"]
    record("contract_evidence","Review existing contract outcomes","completed" if contracts else "skipped",{"insight":f"{len(contracts)} previously evaluated contract outcome(s) retained in the receipt." if contracts else "No evaluated contract outcomes were retained. No pass or failure inferred.","outcomes":contracts},["receipt.contract_outcomes"])
    categories=["scope"]
    if data_changed: categories.append("data")
    if definition_changed: categories.append("definition")
    if any(item.get("status")!="PASS" for item in contracts): categories.append("contract")
    ai_status, priority=(await choose_priority_with_ai(categories)) if use_ai else ("not_requested",None)
    if use_ai:
        record("ai_priority","Optional AI advisory priority","completed" if priority else "skipped",{"insight":f"Configured AI selected '{priority}' for human follow-up; not evidence or an asserted cause." if priority else "Configured AI unavailable or response outside permitted categories. Deterministic report retained.","status":ai_status,"priority":priority},["receipt.attribution"])
    warnings.extend(["The receipt quantifies arithmetic attribution, not a causal business explanation.", "Stored evidence availability was checked at report generation and reflects metadata, not current source custody; actual specialist failures remain unknown.","No source data changed and no report was published or sent."])
    report={"kind":"metric_replay_investigation","generated_at":datetime.now(timezone.utc).isoformat(),"receipt_id":receipt["id"],"receipt_integrity_sha256":receipt["integrity_sha256"],"replay_id":str(replay_id),"scope":scope,"metric_context":scope_info,"findings":brief["findings"],"hypotheses":plan["hypotheses"],"evidence_availability":receipt["evidence_availability"],"stages":[{"key":t.task_key,"title":t.title,"status":t.status,"evidence":t.evidence_refs_json,"output":t.output_json} for t in tasks],"ai":{"status":ai_status,"priority":priority},"insights":insights,"warnings":warnings,"tasks_completed":sum(t.status=="completed" for t in tasks),"tasks_failed":0,"tasks_skipped":sum(t.status=="skipped" for t in tasks),"recommended_next":brief["recommended_checks"]}
    status="partial" if any(t.status=="skipped" for t in tasks) else "completed"
    inv=Investigation(id=run_id,workspace_id=replay.workspace_id,user_id=user.id,title="Metric change investigation",question="What evidence explains the recorded metric change?",operating_mode="metric_replay",interaction_mode="guided",status=status,context_json={"scope":scope,"receipt_id":receipt["id"]},plan_json={"tasks":[{"task_key":t.task_key,"capability_id":t.capability_id,"title":t.title,"depends_on":[]} for t in tasks]},hypotheses_json=plan["hypotheses"],insights_json=[{"text":x} for x in insights],report_json=report,resource_usage_json={"task_count":len(tasks),"source_metadata_rows":work_rows,"source_metadata_bytes":work_bytes,"interactive_budget_eligible":bounded},completed_at=datetime.now(timezone.utc))
    db.add(inv); await db.flush(); db.add_all(tasks); await db.flush()
    return {"investigation_id":str(inv.id),"status":status,"report":report}
