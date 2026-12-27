/** Local, review-only action drafts derived from an immutable recorded watch. */
type Obj = Record<string, unknown>;
export type WatchDraftScope = { actorId: string; workspaceId: string; scheduleId: string; definitionId: string };
export type WatchActionDraft = { revision: string; observationId: string; title: string; metric: string; source: string; value: string; threshold: string; operator: "above" | "below"; evidence: readonly string[]; actions: readonly string[]; };
const object = (v: unknown): Obj => v && typeof v === "object" && !Array.isArray(v) ? v as Obj : {};
const list = (v: unknown): Obj[] => Array.isArray(v) ? v.map(object) : [];
const id = (v: unknown): v is string => typeof v === "string" && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(v);
const hash = (v: unknown): v is string => typeof v === "string" && /^[a-f0-9]{64}$/i.test(v);
const label = (v: unknown): string => typeof v === "string" ? v.replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/g, " ").replace(/\s+/g," ").trim().slice(0,120) : "";
export function validReviewDate(v: unknown): v is string {
  if (typeof v !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(v) || v.startsWith("0000")) return false;
  const t=Date.parse(v+"T00:00:00Z");return Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===v;
}
function timestamp(v: unknown): number|null {
  if(typeof v!=="string"||!validReviewDate(v.slice(0,10))||!/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?$/.test(v))return null;
  const d=Date.parse(/(?:Z|[+-]\d{2}:\d{2})$/.test(v)?v:v+"Z");return Number.isFinite(d)?d:null;
}
function decimal(v: unknown): {coefficient:bigint; scale:number}|null {
  if(typeof v!=="string"||v.length>128)return null;
  const m=/^([+-]?)(?:(\d+)(?:\.(\d*))?|\.(\d+))(?:[eE]([+-]?\d+))?$/.exec(v);
  if(!m)return null;
  const fraction=m[3]??m[4]??"",whole=m[2]??"",exp=Number(m[5]??"0");
  if(!Number.isSafeInteger(exp)||Math.abs(exp)>256)return null;
  const coefficient=BigInt((whole+fraction)||"0")*(m[1]==="-"?-1n:1n);
  return {coefficient,scale:fraction.length-exp};
}
function compare(a:unknown,b:unknown):number|null {
  const x=decimal(a),y=decimal(b);if(!x||!y)return null;
  const scale=Math.max(x.scale,y.scale);
  const lhs=x.coefficient*10n**BigInt(scale-x.scale),rhs=y.coefficient*10n**BigInt(scale-y.scale);
  return lhs===rhs?0:lhs>rhs?1:-1;
}
/** Completed server receipt authoritative; bind local export to visible authorized inputs. */
export function buildWatchActionDraft(scope:WatchDraftScope,schedule:unknown,observation:unknown,options:unknown):WatchActionDraft|null {
  const s=object(schedule),r=object(observation),o=object(options);
  if(!scope.actorId||scope.actorId.length>256||!id(scope.workspaceId)||!id(scope.scheduleId)||!id(scope.definitionId))return null;
  if(s.id!==scope.scheduleId||s.workspace_id!==scope.workspaceId||s.definition_id!==scope.definitionId||!id(s.source_id))return null;
  if(!id(r.id)||r.schedule_id!==scope.scheduleId||r.definition_id!==scope.definitionId||!id(r.dataset_version_id)||r.status!=="completed")return null;
  const matches=list(r.warnings).filter(w=>w.code==="proactive_watch");if(matches.length!==1)return null;
  const receipt=matches[0],e=object(receipt.evidence),d=object(receipt.draft);
  if(receipt.status!=="threshold_breached"||receipt.rounds!==1||receipt.external_delivery!=="not_attempted"||e.definition_id!==scope.definitionId||e.dataset_version_id!==r.dataset_version_id||!hash(e.content_hash)||!hash(e.sql_hash))return null;
  if(d.destination!=="in_app"&&d.destination!=="self_email_draft"&&d.destination!=="self_calendar_draft")return null;
  if(d.status!==(d.destination==="in_app"?"ready_in_app":"awaiting_verified_self_delivery"))return null;
  const versions=list(o.dataset_versions).filter(v=>v.id===r.dataset_version_id),definitions=list(o.metric_definitions).filter(v=>v.id===scope.definitionId);
  if(versions.length!==1||definitions.length!==1)return null;
  const version=versions[0],definition=definitions[0];
  if(version.source_id!==s.source_id||version.content_hash!==e.content_hash||definition.sql_hash!==e.sql_hash)return null;
  const snapshot=timestamp(e.snapshot_at),recorded=timestamp(r.created_at);
  if(snapshot===null||recorded===null||snapshot>recorded)return null;
  const operator=receipt.operator,value=receipt.value,threshold=receipt.threshold;
  if((operator!=="above"&&operator!=="below")||typeof value!=="string"||typeof threshold!=="string"||compare(value,r.result)!==0)return null;
  if(compare(value,threshold)!==(operator==="above"?1:-1))return null;
  const metric=label(definition.metric_name)||"Registered metric",source=label(version.source_name)||"Registered source";
  const title="Review threshold breach: "+metric;
  const evidence=["Workspace "+scope.workspaceId,"Schedule "+scope.scheduleId,"Observation "+r.id,"Source "+source+" ("+s.source_id+")","Snapshot "+r.dataset_version_id+" at "+String(e.snapshot_at),"Content SHA-256 "+e.content_hash,"Definition "+scope.definitionId+" · version "+(label(definition.version)||"unavailable"),"SQL SHA-256 "+e.sql_hash,"Observation recorded "+String(r.created_at),"Recorded value "+value+"; configured rule "+operator+" "+threshold];
  const actions=["Confirm the snapshot, source coverage, and metric definition.","Compare prior periods and relevant segments before attributing causes.","Review findings with the team and agree responsibility and next steps."];
  const revision=JSON.stringify([scope.actorId,scope.workspaceId,scope.scheduleId,r.id,evidence,d.destination,d.status]);
  return {revision,observationId:r.id,title,metric,source,value,threshold,operator,evidence,actions};
}
function fold(line:string):string {
  let result="",bytes=0;const encoder=new TextEncoder();
  for(const character of line){const size=encoder.encode(character).length;if(bytes+size>75){result+="\r\n ";bytes=1;}result+=character;bytes+=size;}
  return result;
}
const escapeCalendar=(text:string)=>text.replace(/\\/g,"\\\\").replace(/\r?\n/g,"\\n").replace(/,/g,"\\,").replace(/;/g,"\\;");
export function exportWatchActionDraft(draft:WatchActionDraft,reviewDate:string,now=new Date()) {
  if(!validReviewDate(reviewDate)||!id(draft.observationId)||!Number.isFinite(now.getTime()))throw new Error("Choose a valid review date.");
  const body=["Draft for human review — not a notification or approved action.","Review date: "+reviewDate,...draft.evidence,"","Proposed follow-ups:",...draft.actions.map((action,i)=>(i+1)+". "+action),"","Historical recorded breach, not evidence of causation or current status. Verify before sharing."].join("\n");
  const stamp=now.toISOString().replace(/[-:]/g,"").replace(/\.\d{3}/,"");
  const calendar=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//MetricTrace//Local KPI review draft//EN","CALSCALE:GREGORIAN","BEGIN:VEVENT","UID:watch-"+draft.observationId+"@metrictrace.local","DTSTAMP:"+stamp,"DTSTART;VALUE=DATE:"+reviewDate.replace(/-/g,""),"SUMMARY:"+escapeCalendar("DRAFT: "+draft.title),"DESCRIPTION:"+escapeCalendar(body),"STATUS:TENTATIVE","TRANSP:TRANSPARENT","END:VEVENT","END:VCALENDAR"].map(fold).join("\r\n")+"\r\n";
  return {email:"Subject: "+draft.title+" (draft)\n\n"+body+"\n",calendar,preview:body};
}
