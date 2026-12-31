"use client";

import { Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import ReportConflictPanel from "./ReportConflictPanel";
import InvestigatorPanel from "./InvestigatorPanel";
import { LedgerAccess } from "@/components/layout/LedgerAccess";
import { workspaceReadMessage } from "@/lib/workspaceReadMessage.mjs";
import { replayIdentityComplete } from "@/lib/reportConflict";
import { AlertCircle, CheckCircle2, CircleDashed, Database, Loader2, RefreshCw, Square } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cancelReplay, getReplay, getReplayWorkspace, submitReplay, type ReplayOptions, type ReplayStatus } from "@/lib/api";

const cellLabels: Record<string, string> = {
  old_data_old_definition: "Original data · original definition",
  old_data_new_definition: "Original data · proposed definition",
  new_data_old_definition: "Corrected data · original definition",
  new_data_new_definition: "Corrected data · proposed definition",
};
const terminalReplayStates = new Set(["completed", "failed", "cancelled"]);

function formatAmount(value: string | null | undefined, unit?: string | null) {
  if (value === null || value === undefined) return "Unavailable";
  const match=/^(-?)(\d+)(\.\d+)?$/.exec(value);
  const exact=match?match[1]+new Intl.NumberFormat("en-IN").format(BigInt(match[2]))+(match[3]??""):value;
  return unit==="INR"?"₹"+exact:exact+(unit?" "+unit:"");
}

function isTerminal(status: string | undefined) { return terminalReplayStates.has(status ?? ""); }

export default function ReplayPage() {
  return (
    <Suspense fallback={<div className="mx-auto max-w-7xl px-4 py-6 text-sm text-muted-fg md:px-6 lg:px-8">Loading Replay Lab…</div>}>
      <ReplayPageContent />
    </Suspense>
  );
}

function ReplayPageContent() {
  const { getToken, isLoaded, userId } = useAuth();
  const ownerId=isLoaded?userId??null:null;
  const currentOwner=useRef<string|null>(null);
  currentOwner.current=ownerId;
  if(!ownerId)return <LedgerAccess title="Replay Lab" description="Compare two frozen data versions and two metric definitions to separate arithmetic effects from a disputed reported value." loading={!isLoaded} kind="replay"/>;
  return <OwnerReplay key={ownerId} ownerId={ownerId} getToken={getToken} isCurrent={()=>currentOwner.current===ownerId}/>;
}

function OwnerReplay({ownerId,getToken,isCurrent}:{ownerId:string;getToken:()=>Promise<string|null>;isCurrent:()=>boolean}) {
  const mounted=useRef(false);
  useLayoutEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[]);
  const active=()=>mounted.current&&isCurrent();
  const request=async<T,>(fn:(token:string|null)=>Promise<T>)=>{
    if(!active())throw Error("Replay account changed.");
    const token=await getToken();
    if(!active())throw Error("Replay account changed.");
    const result=await fn(token);
    if(!active())throw Error("Replay account changed.");
    return result;
  };
  const queryClient = useQueryClient();
  const router = useRouter();
  const searchParams = useSearchParams();
  const replayId = searchParams.get("replay");
  const guided=searchParams.get("guided")==="1";
  const [sourceId, setSourceId] = useState("");
  const [oldVersionId, setOldVersionId] = useState("");
  const [newVersionId, setNewVersionId] = useState("");
  const [metricId, setMetricId] = useState("");
  const [oldDefinitionId, setOldDefinitionId] = useState("");
  const [newDefinitionId, setNewDefinitionId] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const workspaceQuery = useQuery({
    queryKey: ["metrictrace", "replay-workspace", "replay", ownerId],
    queryFn: () => request(getReplayWorkspace),
    retry: false,
    refetchOnWindowFocus: true,
  });
  const replayQuery = useQuery({
    queryKey: ["metrictrace", "replay", ownerId, workspaceQuery.data?.workspace_id, replayId],
    queryFn: () => request(token=>getReplay(replayId!,token)),
    enabled: Boolean(replayId && workspaceQuery.isSuccess && !workspaceQuery.isFetching),
    retry: 1,
    refetchInterval: (query) => (isTerminal(query.state.data?.status) ? false : 1_500),
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
  });
  const submitMutation = useMutation({
    mutationFn: () => request(token=>submitReplay({ workspace_id: workspaceQuery.data!.workspace_id, old_version_id: oldVersionId, new_version_id: newVersionId, old_definition_id: oldDefinitionId, new_definition_id: newDefinitionId }, token)),
    onSuccess: (replay) => { if(!active())return; setFormError(null); router.replace(`/replay?replay=${encodeURIComponent(replay.replay_id)}`); },
    onError: (error) => setFormError(error instanceof Error ? error.message : "Replay could not be started."),
  });
  const cancelMutation = useMutation({
    mutationFn: () => request(token=>cancelReplay(replayId!,token)),
    onSuccess: async () => { if(active())await queryClient.invalidateQueries({ queryKey: ["metrictrace", "replay", ownerId, workspaceQuery.data?.workspace_id, replayId] }); },
  });
  const options = workspaceQuery.isSuccess&&!workspaceQuery.isFetching?workspaceQuery.data?.options:undefined;
  // The inbox link names one observation's exact retained snapshot/definition.
  // Never infer the other side of a comparison or start a replay automatically.
  const prefilled=useRef("");
  const hint=searchParams.get("snapshot")||"";
  const sourceHint=searchParams.get("source")||"";
  const definitionHint=searchParams.get("definition")||"";
  useEffect(()=>{
    if(!options||replayId||!hint||!sourceHint||!definitionHint)return;
    const fingerprint=[hint,sourceHint,definitionHint].join(":");
    if(prefilled.current===fingerprint)return;
    prefilled.current=fingerprint;
    const version=options.dataset_versions.find(v=>v.id===hint&&v.source_id===sourceHint);
    const definition=options.metric_definitions.find(d=>d.id===definitionHint);
    if(!version||!definition){setFormError("The linked evidence is not available in this workspace.");return}
    setSourceId(version.source_id);setNewVersionId(version.id);setOldVersionId("");
    setMetricId(definition.metric_id);setNewDefinitionId(definition.id);setOldDefinitionId("");
  },[options,replayId,hint,sourceHint,definitionHint]);
  const compatibilityError = useMemo(() => replayCompatibilityError(options, sourceId, oldVersionId, newVersionId, metricId, oldDefinitionId, newDefinitionId), [options, sourceId, oldVersionId, newVersionId, metricId, oldDefinitionId, newDefinitionId]);
  const replay = replayQuery.isSuccess&&workspaceQuery.isSuccess&&!workspaceQuery.isFetching?replayQuery.data:undefined;

  function selectSource(value: string) { setSourceId(value); setOldVersionId(""); setNewVersionId(""); setFormError(null); }
  function selectMetric(value: string) { setMetricId(value); setOldDefinitionId(""); setNewDefinitionId(""); setFormError(null); }
  function startReplay() {
    if (compatibilityError) { setFormError(compatibilityError); return; }
    submitMutation.mutate();
  }

  if (!workspaceQuery.isSuccess || workspaceQuery.isFetching) {
    return <div className="mx-auto max-w-7xl px-4 py-6 md:px-6 lg:px-8">
      {workspaceQuery.isError&&!workspaceQuery.isFetching?<InlineError text={workspaceReadMessage(workspaceQuery.error)} action={<Button variant="outline" size="sm" onClick={()=>workspaceQuery.refetch()}>Retry workspace read</Button>}/>:<p role="status" className="text-sm text-muted-fg">Connecting to your workspace. The service may be starting; private evidence remains hidden until verified.</p>}
    </div>;
  }
  return (
    <div className="ledger-page space-y-7">
      <div className="ledger-masthead"><div><p className="ledger-kicker">03 / Metric assurance</p><h1 className="ledger-title">{guided?"Investigation evidence":"Replay Lab"}</h1><p className="ledger-subtitle">Select two versions and definitions, then run a single evidence investigation from the completed comparison. No live write or automatic publication.</p></div><span className="ledger-index"><CheckCircle2 size={15} aria-hidden="true"/>Workspace authorized</span></div>
      <div className="flex flex-wrap items-center gap-4 border-b border-border pb-3 text-xs text-muted-fg">
        <span>Execution: <strong className="text-fg">{replay?.status??"Not started"}</strong></span>
        <span>Evidence: <strong className="text-fg">{replay?replay.cells.filter(cell=>cell.status==="completed").length+"/4 complete":"4 required"}</strong></span>
        <span>Failed cells are never zero.</span><span>Attribution requires all four successful cells.</span>
      </div>
      {replayQuery.error && replayId && <InlineError text="Replay status could not be loaded. Evidence is unavailable; no completion or stored-state assumption is made." action={<Button variant="outline" size="sm" onClick={() => replayQuery.refetch()}><RefreshCw className="h-3.5 w-3.5" />Retry status</Button>} />}
      {replayId && replayQuery.isLoading && <ReplayLoadingState />}
      {replay && <><p className="text-xs text-muted-fg">Last successfully checked {replayQuery.dataUpdatedAt?new Date(replayQuery.dataUpdatedAt).toLocaleTimeString():"unavailable"}{replayQuery.isFetching?" · refreshing":""}</p><ReplayResult replay={replay} cancelling={cancelMutation.isPending} cancelError={cancelMutation.error instanceof Error ? cancelMutation.error.message : null} onCancel={() => cancelMutation.mutate()} onNewReplay={() => router.replace("/replay")} />{replay.status==="completed"&&!replayQuery.isFetching&&<><InvestigatorPanel key={replay.replay_id} replayId={replay.replay_id} request={request}/><ReportConflictPanel key={replay.replay_id} replay={replay}/></>}</>}
      {guided&&replayId?<details className="mt-6 border-t border-border pt-4"><summary className="cursor-pointer text-sm text-accent">Advanced replay inputs</summary><div className="mt-4"><ReplayInputPanel options={options} isLoading={false} error={null} sourceId={sourceId} oldVersionId={oldVersionId} newVersionId={newVersionId} metricId={metricId} oldDefinitionId={oldDefinitionId} newDefinitionId={newDefinitionId} formError={formError} compatibilityError={compatibilityError} pending={submitMutation.isPending} canSubmit={Boolean(workspaceQuery.data && !compatibilityError && !submitMutation.isPending)} onRetry={() => workspaceQuery.refetch()} onSourceChange={selectSource} onOldVersionChange={setOldVersionId} onNewVersionChange={setNewVersionId} onMetricChange={selectMetric} onOldDefinitionChange={setOldDefinitionId} onNewDefinitionChange={setNewDefinitionId} onSubmit={startReplay} /></div></details>:<ReplayInputPanel options={options} isLoading={false} error={null} sourceId={sourceId} oldVersionId={oldVersionId} newVersionId={newVersionId} metricId={metricId} oldDefinitionId={oldDefinitionId} newDefinitionId={newDefinitionId} formError={formError} compatibilityError={compatibilityError} pending={submitMutation.isPending} canSubmit={Boolean(workspaceQuery.data && !compatibilityError && !submitMutation.isPending)} onRetry={() => workspaceQuery.refetch()} onSourceChange={selectSource} onOldVersionChange={setOldVersionId} onNewVersionChange={setNewVersionId} onMetricChange={selectMetric} onOldDefinitionChange={setOldDefinitionId} onNewDefinitionChange={setNewDefinitionId} onSubmit={startReplay} />}
    </div>
  );
}

function ReplayInputPanel(props: { options: ReplayOptions | undefined; isLoading: boolean; error: string | null; sourceId: string; oldVersionId: string; newVersionId: string; metricId: string; oldDefinitionId: string; newDefinitionId: string; formError: string | null; compatibilityError: string | null; pending: boolean; canSubmit: boolean; onRetry: () => void; onSourceChange: (value: string) => void; onOldVersionChange: (value: string) => void; onNewVersionChange: (value: string) => void; onMetricChange: (value: string) => void; onOldDefinitionChange: (value: string) => void; onNewDefinitionChange: (value: string) => void; onSubmit: () => void }) {
  if (props.isLoading) return <ReplayLoadingState />;
  if (props.error) return <InlineError text={`Replay inputs could not be loaded: ${props.error}`} action={<Button variant="outline" size="sm" onClick={props.onRetry}><RefreshCw className="h-3.5 w-3.5" />Retry</Button>} />;
  if (!props.options) return null;
  if (!props.options.dataset_versions.length || !props.options.metric_definitions.length) return <Card><CardContent className="py-14 text-center"><Database className="mx-auto h-8 w-8 text-accent" /><h2 className="mt-4 text-lg font-semibold">Replay inputs are not available yet</h2><p className="mx-auto mt-2 max-w-lg text-sm leading-6 text-muted-fg">Capture at least two ready versions from one data source and create two versions of one metric definition. Nothing has been inferred or filled with sample values.</p></CardContent></Card>;
  const sources = uniqueBy(props.options.dataset_versions, (version) => version.source_id);
  const versions = props.options.dataset_versions.filter((version) => version.source_id === props.sourceId);
  const metrics = uniqueBy(props.options.metric_definitions, (definition) => definition.metric_id);
  const definitions = props.options.metric_definitions.filter((definition) => definition.metric_id === props.metricId);
  return <Card><CardHeader className="border-b border-border"><Badge className="w-fit border-border bg-panel-secondary text-fg-secondary">Replay inputs</Badge><CardTitle className="mt-4">Select exact historical evidence</CardTitle><CardDescription className="mt-2">Versions must originate from the same data source; definitions must belong to the same metric.</CardDescription></CardHeader><CardContent className="space-y-6 pt-6"><div className="grid gap-5 lg:grid-cols-2"><InputSelect id="replay-source" label="Data source" value={props.sourceId} onChange={props.onSourceChange} placeholder="Select an authorized source">{sources.map((source) => <option key={source.source_id} value={source.source_id}>{source.source_name}</option>)}</InputSelect><InputSelect id="replay-metric" label="Metric" value={props.metricId} onChange={props.onMetricChange} placeholder="Select a metric">{metrics.map((metric) => <option key={metric.metric_id} value={metric.metric_id}>{metric.metric_name}</option>)}</InputSelect><InputSelect id="replay-old-version" label="Original dataset version" value={props.oldVersionId} onChange={props.onOldVersionChange} placeholder="Select an older version" disabled={!props.sourceId}>{versions.map((version) => <option key={version.id} value={version.id}>{formatVersion(version.captured_at, version.content_hash)}</option>)}</InputSelect><InputSelect id="replay-new-version" label="Corrected dataset version" value={props.newVersionId} onChange={props.onNewVersionChange} placeholder="Select a newer version" disabled={!props.sourceId}>{versions.map((version) => <option key={version.id} value={version.id}>{formatVersion(version.captured_at, version.content_hash)}</option>)}</InputSelect><InputSelect id="replay-old-definition" label="Original metric definition" value={props.oldDefinitionId} onChange={props.onOldDefinitionChange} placeholder="Select a definition" disabled={!props.metricId}>{definitions.map((definition) => <option key={definition.id} value={definition.id}>Version {definition.version} · {definition.sql_hash.slice(0, 12)}</option>)}</InputSelect><InputSelect id="replay-new-definition" label="Proposed metric definition" value={props.newDefinitionId} onChange={props.onNewDefinitionChange} placeholder="Select a definition" disabled={!props.metricId}>{definitions.map((definition) => <option key={definition.id} value={definition.id}>Version {definition.version} · {definition.sql_hash.slice(0, 12)}</option>)}</InputSelect></div>{props.compatibilityError && <InlineError text={props.compatibilityError} />}{props.formError && <InlineError text={props.formError} />}<div className="flex flex-col gap-3 border-t border-border pt-5 sm:flex-row sm:items-center sm:justify-between"><p className="max-w-xl text-xs leading-5 text-muted-fg">Submitting records the identifiers above as the authoritative inputs. The result is shareable through its replay URL.</p><Button onClick={props.onSubmit} disabled={!props.canSubmit} aria-busy={props.pending}>{props.pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <CircleDashed className="h-4 w-4" />}{props.pending ? "Queuing replay" : "Run four-way replay"}</Button></div></CardContent></Card>;
}

function ReplayResult({ replay, cancelling, cancelError, onCancel, onNewReplay }: { replay: ReplayStatus; cancelling: boolean; cancelError: string | null; onCancel: () => void; onNewReplay: () => void }) {
  const cells = Object.fromEntries(replay.cells.map((cell) => [cell.label, cell]));
  const complete = replay.cells.filter((cell) => cell.status === "completed").length;
  const units=new Set(replay.cells.map(cell=>cell.currency??cell.unit));
  const unit=units.size===1?[...units][0]:null;
  const attributionReady = replayIdentityComplete(replay) && Boolean(unit);
  const mayCancel=!isTerminal(replay.status);
  const rows = [
    {label:"Original data", keys:["old_data_old_definition","old_data_new_definition"]},
    {label:"Corrected data", keys:["new_data_old_definition","new_data_new_definition"]},
  ];
  const old=cells.old_data_old_definition, next=cells.new_data_new_definition;
  const short=(id?:string)=>id ? id.slice(0,12)+"…" : "Unavailable";
  return <section className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
      <div className="flex items-center gap-3"><StatusBadge status={replay.status}/><p role="status" className="text-sm text-fg-secondary">{complete} of 4 exact executions complete.</p></div>
      <div className="flex gap-2">{mayCancel&&<Button variant="outline" size="sm" disabled={cancelling} onClick={onCancel}><Square className="h-3.5 w-3.5"/>Cancel replay</Button>}<Button variant="outline" size="sm" onClick={onNewReplay}>New replay</Button></div>
    </div>
    {cancelError&&<InlineError text={cancelError}/>}
    {isTerminal(replay.status)&&!attributionReady&&<InlineError text="A complete comparable evidence set is unavailable; attribution is withheld."/>}
    <section className="grid min-w-0 gap-5 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,.8fr)]">
      <section className="ledger-replay-matrix min-w-0" aria-labelledby="matrix-heading">
        <header className="border-b border-border p-4"><p className="text-[10px] font-semibold tracking-[.12em] text-muted-fg">FROZEN EVIDENCE</p><h2 id="matrix-heading" className="mt-1 text-lg font-semibold">Four controlled comparisons</h2><p className="mt-1 text-xs text-muted-fg">Change the data down the rows and the definition across columns.</p></header>
        <div className="min-w-0 overflow-x-auto" role="region" aria-label="Replay comparison matrix" tabIndex={0}>
          <table className="w-full table-fixed text-left text-sm">
            <thead><tr><th scope="col" className="w-[26%] border-b border-r border-border p-3 text-xs text-muted-fg">Dataset</th>
              <th scope="col" className="border-b border-r border-border bg-panel-secondary p-3 text-xs font-semibold">Original definition<span className="mt-1 block break-all font-mono text-[10px] font-normal text-muted-fg">{short(old?.definition_id)}</span></th>
              <th scope="col" className="border-b border-border bg-panel-secondary p-3 text-xs font-semibold">Proposed definition<span className="mt-1 block break-all font-mono text-[10px] font-normal text-muted-fg">{short(next?.definition_id)}</span></th>
            </tr></thead>
            <tbody>{rows.map(row=><tr key={row.label}><th scope="row" className="border-b border-r border-border bg-panel-secondary p-3 align-top text-xs font-medium">{row.label}<span className="mt-1 block break-all font-mono text-[10px] font-normal text-muted-fg">{short(cells[row.keys[0]]?.dataset_version_id)}</span></th>
              {row.keys.map(key=>{const cell=cells[key];return <td key={key} className={"border-b border-r border-border p-3 align-top last:border-r-0 "+(key==="new_data_new_definition"?"bg-accent/5":"")}><p className="break-all font-mono text-base font-semibold tabular-nums">{formatAmount(cell?.result_inr,cell?.currency??cell?.unit)}</p><div className="mt-2"><StatusBadge status={cell?.status??"missing"}/></div>{cell?.retryable&&<p className="mt-1 text-xs text-accent">Retry scheduled</p>}{cell?.error&&<p className="mt-1 break-words text-xs text-danger">{cell.error}</p>}</td>})}
            </tr>)}</tbody>
          </table>
        </div>
        <details className="p-4 text-xs text-muted-fg"><summary className="cursor-pointer font-semibold text-fg-secondary">Exact version, definition and hash identities</summary>{replay.cells.map(cell=><dl className="mt-3 space-y-1 break-all border-t border-border pt-2" key={cell.id}><dt className="font-semibold">{cellLabels[cell.label]??cell.label}</dt><dd>Dataset {cell.dataset_version_id??"Unknown"} · hash {cell.content_hash??"Unknown"}</dd><dd>Definition {cell.definition_id??"Unknown"} · SQL hash {cell.sql_hash??"Unknown"}</dd></dl>)}</details>
      </section>
      <section className="ledger-attribution min-w-0" aria-labelledby="allocation-heading">
        <header className="border-b border-border p-4"><p className="text-[10px] font-semibold tracking-[.12em] text-muted-fg">MEASURED MOVEMENT</p><h2 id="allocation-heading" className="mt-1 text-lg font-semibold">Change attribution</h2><p className="mt-1 text-xs text-muted-fg">Arithmetic decomposition, not proof of a real-world cause.</p></header>
        <div className="p-4">{attributionReady?<div className="space-y-3">
          <Attribution unit={unit} label="Total change" value={replay.attribution?.total_change} strong/>
          <Attribution unit={unit} label="Data effect" value={replay.attribution?.data_effect}/>
          <Attribution unit={unit} label="Definition effect" value={replay.attribution?.definition_effect}/>
          <Attribution unit={unit} label="Interaction effect" value={replay.attribution?.interaction_effect}/>
          <p className="border-t border-border pt-3 text-xs font-semibold text-muted-fg">Symmetric allocation · interaction shared equally</p>
          <Attribution unit={unit} label="Data" value={replay.attribution?.data_contribution}/>
          <Attribution unit={unit} label="Definition" value={replay.attribution?.definition_contribution}/>
          <p className="flex items-center gap-2 text-xs text-success"><CheckCircle2 className="h-4 w-4"/>Recorded effects reconcile.</p>
        </div>:<p className="text-sm text-muted-fg">All four successful cells, consistent units and reconciled attribution are required. Missing, failed or incompatible values are not zero.</p>}</div>
      </section>
    </section>
  </section>;
}

function replayCompatibilityError(options: ReplayOptions | undefined, sourceId: string, oldVersionId: string, newVersionId: string, metricId: string, oldDefinitionId: string, newDefinitionId: string) {
  if (!options) return "Replay inputs are still loading.";
  if (!sourceId || !metricId || !oldVersionId || !newVersionId || !oldDefinitionId || !newDefinitionId) return "Select the data source, two dataset versions, metric, and two definition versions. The current observation can prefill the corrected side only.";
  if (oldVersionId === newVersionId) return "Select two different dataset versions.";
  if (oldDefinitionId === newDefinitionId) return "Select two different metric definition versions.";
  const versions = options.dataset_versions.filter((version) => version.id === oldVersionId || version.id === newVersionId);
  if (versions.length !== 2 || versions.some((version) => version.source_id !== sourceId)) return "Both dataset versions must be authorized versions of the selected data source.";
  const definitions = options.metric_definitions.filter((definition) => definition.id === oldDefinitionId || definition.id === newDefinitionId);
  if (definitions.length !== 2 || definitions.some((definition) => definition.metric_id !== metricId)) return "Both definitions must be authorized versions of the selected metric.";
  if(definitions[0].unit!==definitions[1].unit||definitions[0].currency!==definitions[1].currency)return "Definitions must use the same unit and currency.";
  return null;
}

function uniqueBy<T>(items: T[], key: (item: T) => string) { return Array.from(new Map(items.map((item) => [key(item), item])).values()); }
function formatVersion(capturedAt: string, contentHash: string) { return `${new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(capturedAt))} · ${contentHash.slice(0, 12)}`; }
function InputSelect({ id, label, value, onChange, placeholder, disabled, children }: { id: string; label: string; value: string; onChange: (value: string) => void; placeholder: string; disabled?: boolean; children: React.ReactNode }) { return <label className="space-y-1.5" htmlFor={id}><span className="text-[12px] font-medium text-fg-secondary">{label}</span><select id={id} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)} className="h-9 w-full rounded-[6px] border border-border bg-panel-secondary px-3 text-[13.5px] text-fg outline-none transition-colors focus:border-accent disabled:cursor-not-allowed disabled:opacity-50"><option value="">{placeholder}</option>{children}</select></label>; }
function StatusBadge({ status }: { status: string }) { const completed = status === "completed"; const failed = status === "failed" || status === "cancelled" || status === "missing"; return <Badge variant={completed ? "green" : failed ? "danger" : "accent"}>{status}</Badge>; }
function ReplayMetric({ label, value }: { label: string; value: string }) { return <div className="rounded-[4px] border border-border bg-panel-secondary px-3.5 py-2.5"><p className="text-[11px] font-medium text-muted-fg">{label}</p><p className="mt-1 truncate font-mono text-[13px] font-medium text-fg">{value}</p></div>; }
function Guarantee({ text }: { text: string }) { return <div className="flex gap-2.5"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" /><span>{text}</span></div>; }
function InlineError({ text, action }: { text: string; action?: React.ReactNode }) { return <div role="alert" className="flex flex-col gap-3 rounded-[6px] border border-danger/45 bg-danger/10 px-4 py-3 text-[13px] text-fg sm:flex-row sm:items-center sm:justify-between"><div className="flex items-start gap-2.5"><AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" /><span>{text}</span></div>{action}</div>; }
function ReplayLoadingState() { return <Card aria-busy="true"><CardContent className="flex min-h-36 items-center justify-center gap-3 text-[13px] text-muted-fg"><Loader2 className="h-4 w-4 animate-spin text-accent" />Loading authoritative replay state…</CardContent></Card>; }
function Attribution({ label, value, unit, strong = false }: { label: string; value?: string; unit?:string|null; strong?: boolean }) { return <div className="ledger-attribution-row flex items-center justify-between gap-4 px-1 py-2.5"><span className={strong ? "text-[13px] font-semibold text-fg" : "text-[13px] text-fg-secondary"}>{label}</span><span className={strong ? "font-mono text-[13.5px] font-semibold tabular-num text-accent" : "font-mono text-[13px] tabular-num text-fg"}>{formatAmount(value,unit)}</span></div>; }
