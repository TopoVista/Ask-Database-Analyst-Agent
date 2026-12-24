"use client";

import { useEffect, useLayoutEffect, useMemo, useState } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Database, Loader2, Play, RefreshCw, Table2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  capturePostgresSource,
  createPostgresSource,
  discoverPostgresTables,
  downloadLocalSnapshotBackup,
  getPostgresCapture,
  getLatestDurableCapture,
  getReplayWorkspace,
  listConnections,
  listMetricSources,
  type MetricSourceRead,
  type ReplayOptions,
  type ReplayWorkspace,
  type PostgresDiscoveredTable,
} from "@/lib/api";

import { captureLockName, reconcileCaptureRequest, markCaptureTerminal, validateCaptureStatus, validateCaptureRecovery, readCaptureRequest, recordCaptureJob, type CaptureRequest, type CaptureScope } from "@/lib/durable-capture-request";

import { createSourceScopeFence, sourceScopeKey } from "@/lib/source-scope";

const terminalCaptureStates = new Set(["SUCCEEDED", "FAILED", "CANCELLED"]);

export default function SourcesPage() {
  const { getToken, isLoaded, userId } = useAuth();
  if (!isLoaded || !userId) return <div className="mx-auto max-w-7xl px-4 py-6" role="status">{isLoaded ? "Sign in to manage data sources." : "Loading authorized workspace…"}</div>;
  return <AuthenticatedSources key={userId} userId={userId} getToken={getToken}/>;
}
function AuthenticatedSources({userId,getToken}:{userId:string;getToken:()=>Promise<string|null>}) {
  const [fence]=useState(createSourceScopeFence);
  useLayoutEffect(()=>{fence.open();return ()=>fence.close();},[fence]);
  const workspaceQuery = useQuery({
    queryKey: ["metrictrace", "replay-workspace", userId],
    queryFn: async () => {
      const ticket=fence.ticket();
      const token=await fence.run(ticket,getToken);
      return fence.run(ticket,()=>getReplayWorkspace(token));
    },
    retry: false,
  });
  if (workspaceQuery.isError || !workspaceQuery.data) return <div className="mx-auto max-w-7xl px-4 py-6" role="status">{workspaceQuery.isError ? "Workspace unavailable. Refresh or sign in again." : "Loading authorized workspace…"}</div>;
  return <ScopedSourcesPage key={sourceScopeKey(userId, workspaceQuery.data.workspace_id)} userId={userId} workspace={workspaceQuery.data} getToken={getToken} />;
}

function ScopedSourcesPage({userId, workspace, getToken}:{userId:string;workspace:ReplayWorkspace;getToken:()=>Promise<string|null>}) {
  const queryClient = useQueryClient();
  const workspaceId = workspace.workspace_id;
  const [fence] = useState(createSourceScopeFence);
  useLayoutEffect(() => { fence.open(); return () => fence.close(); }, [fence]);
  async function scoped<T>(ticket:number, work:(token:string|null)=>Promise<T>):Promise<T>{
    const token = await fence.run(ticket, getToken);
    return fence.run(ticket, ()=>work(token));
  }
  async function locked<T>(scope:CaptureScope, work:()=>Promise<T>):Promise<T>{
    if (!navigator.locks) throw new Error("Browser safe capture recovery is unavailable");
    return navigator.locks.request(captureLockName(scope), work);
  }
  const [reconciling, setReconciling] = useState(false);
  const [connectionId, setConnectionId] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [scheduleSeconds, setScheduleSeconds] = useState("");
  const [durableOptIn, setDurableOptIn] = useState(false);
  const [captureRecords, setCaptureRecords] = useState<Record<string, CaptureRequest | null>>({});
  const [recoveryUnavailable, setRecoveryUnavailable] = useState(false);
  const [cdcIngestionEnabled, setCdcIngestionEnabled] = useState(false);
  const [tables, setTables] = useState<PostgresDiscoveredTable[]>([]);
  const [selectedTables, setSelectedTables] = useState<string[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [captureTask, setCaptureTask] = useState<{ sourceId: string; jobId: string; requestId?: string; scope?: CaptureScope } | null>(null);

  const connectionsQuery = useQuery({
    queryKey: ["connections", userId],
    queryFn: async () => scoped(fence.ticket(), listConnections),
    enabled: Boolean(userId),
    retry: false,
  });
  const sourcesQuery = useQuery({
    queryKey: ["metrictrace", "sources", workspaceId, userId],
    queryFn: async () => scoped(fence.ticket(), token => listMetricSources(workspaceId, token)),
    enabled: Boolean(workspaceId),
    retry: false,
  });
  const captureQuery = useQuery({
    queryKey: ["metrictrace", "capture", workspaceId, userId, captureTask?.jobId],
    queryFn: async () => {
      const task=captureTask!;
      const result=await scoped(fence.ticket(), token => getPostgresCapture(task.sourceId, task.jobId, workspaceId, token));
      return validateCaptureStatus(result,task.sourceId,task.jobId);
    },
    enabled: Boolean(captureTask && workspaceId && (!captureTask.scope || (captureTask.scope.workspaceId === workspaceId && captureTask.scope.userId === userId))),
    refetchInterval: (query) => terminalCaptureStates.has(query.state.data?.status ?? "") ? false : 1_500,
    refetchIntervalInBackground: true,
    retry: 1,
  });

  const capability = sourcesQuery.isError ? undefined : sourcesQuery.data?.small_durable_capture;
  const mayStartDurable = capability?.operator_enabled === true && capability?.workspace_owner === true;
  useEffect(() => {
    setCaptureRecords({}); setRecoveryUnavailable(false);
    if (!workspaceId || !userId || !capability?.workspace_owner) return;
    const readRecords = () => {
      try {
        if (!navigator.locks) throw new Error("Browser lock unavailable");
        const next: Record<string, CaptureRequest | null> = {};
        for (const source of sourcesQuery.data?.sources ?? []) {
          if (source.durable_small_store) next[source.id] = readCaptureRequest(window.localStorage, { userId, workspaceId, sourceId: source.id });
        }
        setCaptureRecords(next); setRecoveryUnavailable(false);
      } catch { setRecoveryUnavailable(true); }
    };
    readRecords();
    window.addEventListener("storage", readRecords);
    return () => window.removeEventListener("storage", readRecords);
  }, [userId, workspaceId, capability?.workspace_owner, sourcesQuery.data]);
  function updateRecord(sourceId: string, record: CaptureRequest | null) {
    setCaptureRecords(previous => ({ ...previous, [sourceId]: record }));
  }
  const postgresConnections = useMemo(
    () => (connectionsQuery.isError ? [] : connectionsQuery.data ?? []).filter((connection) => ["postgres", "postgresql"].includes(connection.db_type.toLowerCase())),
    [connectionsQuery.data,connectionsQuery.isError],
  );
  const discoverMutation = useMutation({
    mutationFn: async ({ticket,connection}:{ticket:number;connection:string}) => scoped(ticket,token=>discoverPostgresTables({ workspace_id: workspaceId, connection_id: connection }, token)),
    onSuccess: (result,{ticket}) => {
      if(!fence.current(ticket)) return;
      setTables(result.tables);
      setSelectedTables([]);
      setNotice(result.tables.length ? "No tables were selected automatically. Select only the authorized tables to capture." : "No readable user tables were found.");
    },
    onError: (error,{ticket}) => { if(fence.current(ticket)) setNotice(error instanceof Error ? error.message : "Catalog discovery failed."); },
  });
  const createMutation = useMutation({
    mutationFn: async ({ticket,input}:{ticket:number;input:Parameters<typeof createPostgresSource>[0]}) => scoped(ticket,token=>createPostgresSource(input,token)),
    onSuccess: async (_result,{ticket}) => {
      if(!fence.current(ticket)) return;
      setNotice("Data source registered. Start a capture when you are ready to create immutable history.");
      setTables([]);
      setSelectedTables([]);
      setSourceName("");
      setScheduleSeconds("");
      setCdcIngestionEnabled(false);
      setDurableOptIn(false);
      await queryClient.invalidateQueries({ queryKey: ["metrictrace", "sources"] });
    },
    onError: (error,{ticket}) => { if(fence.current(ticket)) setNotice(error instanceof Error ? error.message : "Data source could not be registered."); },
  });
  const captureMutation = useMutation({
    mutationFn: async ({source, requestId, ticket, previousJobId}:{source:MetricSourceRead;requestId:string;ticket:number;scope?:CaptureScope;previousJobId?:string|null}) => {
      const result = await scoped(ticket,token=>capturePostgresSource(source.id, workspaceId, token, requestId, previousJobId));
      return validateCaptureStatus(result,source.id);
    },
    onSuccess: async (capture, { requestId, scope, ticket }) => {
      if(!fence.current(ticket)) return;
      let recoverySaved = true;
      if (scope) {
        try {
          const record=await locked(scope,async()=>{fence.assert(ticket);return recordCaptureJob(window.localStorage, scope, requestId, capture.job_id);});
          if(!fence.current(ticket)) return;
          updateRecord(scope.sourceId,record);
        } catch {
          if(!fence.current(ticket)) return;
          recoverySaved = false; setRecoveryUnavailable(true);
          setNotice("Capture accepted, but local recovery could not save its job ID. Server recovery remains authoritative.");
        }
      }
      setCaptureTask({ sourceId: capture.source_id, jobId: capture.job_id, ...(scope ? { scope, requestId } : {}) });
      if (recoverySaved) setNotice("Capture accepted by the worker queue. The status below is authoritative.");
      await queryClient.invalidateQueries({ queryKey: ["metrictrace", "sources", workspaceId, userId] });
    },
    onError: (error, { scope,ticket }) => { if(fence.current(ticket)) setNotice(scope ? "Capture acceptance could not be confirmed. Use Recover request to reconcile server history and retry the same request ID." : error instanceof Error ? error.message : "Capture could not be queued."); },
  });
  async function startOrRecover(source: MetricSourceRead) {
    if (captureMutation.isPending || reconciling || source.durable_small_store === undefined) return;
    const ticket=fence.ticket();
    if (!source.durable_small_store) {
      captureMutation.mutate({ source, requestId: crypto.randomUUID(), ticket });
      return;
    }
    if (!capability?.workspace_owner) return;
    const scope = { userId, workspaceId, sourceId: source.id };
    setReconciling(true);
    try {
      const record = await locked(scope, async()=>{
        fence.assert(ticket);
        const result=await scoped(ticket,token=>getLatestDurableCapture(source.id,workspaceId,token));
        fence.assert(ticket);
        return reconcileCaptureRequest(window.localStorage,scope,validateCaptureRecovery(result).latest,mayStartDurable && !["queued","capturing"].includes(source.capture_status),()=>crypto.randomUUID());
      });
      if(!fence.current(ticket)) return;
      updateRecord(source.id, record);
      if (record.jobId) {
        setCaptureTask({ sourceId: source.id, jobId: record.jobId, scope, requestId: record.requestId });
        setNotice("Recovered server capture status. No new capture was requested.");
      } else {
        if(record.previousJobId === undefined) throw new Error("Capture predecessor not confirmed");
        captureMutation.mutate({ source, requestId: record.requestId, scope,ticket,previousJobId:record.previousJobId });
      }
    } catch {
      if(fence.current(ticket)) setNotice("Could not safely reconcile this capture request with the server. No new capture was sent. Retry recovery when available.");
    } finally {
      if(fence.current(ticket)) setReconciling(false);
    }
  }
  function register() {
    const ticket=fence.ticket();
    createMutation.mutate({ticket,input:{
      workspace_id:workspaceId,connection_id:connectionId,name:sourceName.trim(),
      tables:tables.filter(table=>selectedTables.includes(tableKey(table))).map(({schema,table})=>({schema,table})),
      ...(scheduleSeconds ? {schedule_seconds:Number(scheduleSeconds)} : {}),
      cdc_ingestion_enabled:cdcIngestionEnabled,...(durableOptIn ? {durable_small_store:true} : {}),
    }});
  }

  const captureStatus = captureQuery.isError ? undefined : captureQuery.data;
  const terminalCaptureStatus = terminalCaptureStates.has(captureStatus?.status ?? "") ? captureStatus?.status : null;
  useEffect(() => {
    if (!terminalCaptureStatus || !captureTask) return;
    const ticket=fence.ticket();
    const finish=async()=>{
      if (captureTask.scope && captureTask.requestId) {
        const scope=captureTask.scope; const requestId=captureTask.requestId;
        try {
          const record=await locked(scope,async()=>{fence.assert(ticket);return markCaptureTerminal(window.localStorage,scope,requestId,captureTask.jobId,terminalCaptureStatus);});
          if(fence.current(ticket)) updateRecord(captureTask.sourceId,record);
        } catch { if(fence.current(ticket)) setRecoveryUnavailable(true); }
      }
      if(!fence.current(ticket)) return;
      queryClient.invalidateQueries({ queryKey: ["metrictrace", "sources", workspaceId,userId] }).catch(() => undefined);
      queryClient.invalidateQueries({ queryKey: ["metrictrace", "replay-workspace", userId] }).catch(() => undefined);
    };
    void finish();
  }, [queryClient, terminalCaptureStatus, captureTask, fence, workspaceId,userId]);
  const canDiscover = Boolean(connectionId && workspace && !discoverMutation.isPending);
  const canRegister = Boolean(workspace && connectionId && sourceName.trim() && selectedTables.length && !discoverMutation.isPending && !createMutation.isPending && (!durableOptIn || (mayStartDurable && !recoveryUnavailable && !scheduleSeconds && !cdcIngestionEnabled && selectedTables.length <= 16)));

  return <div className="mx-auto max-w-7xl space-y-6 px-4 py-6 md:px-6 lg:px-8">
    <Card className="overflow-hidden"><CardHeader className="border-b border-border bg-[radial-gradient(circle_at_10%_0%,rgba(252,186,73,0.14),transparent_38%)]"><Badge className="w-fit border-accent/20 bg-accent/10 text-accent">Immutable source history</Badge><CardTitle className="mt-4 text-3xl">Data sources</CardTitle><CardDescription className="mt-3 max-w-3xl text-base text-fg/72">Discover tables through a saved, authorized PostgreSQL connection, select only capture-compatible objects, and publish a bounded repeatable-read snapshot through the worker queue. Source history storage is selected at registration.</CardDescription></CardHeader><CardContent className="grid gap-3 pt-6 sm:grid-cols-3"><Metric label="Sources" value={String(sourcesQuery.data?.sources.length ?? 0)} /><Metric label="Connections" value={String(postgresConnections.length)} /><Metric label="Workspace" value={workspace ? "Authorized" : "Loading"} /></CardContent></Card>
    {notice && <Notice message={notice} />}
    {captureTask && <CaptureProgress status={captureStatus} error={captureQuery.error instanceof Error ? captureQuery.error.message : null} onRetry={() => captureQuery.refetch()} />}
    <div className="grid gap-6 xl:grid-cols-[1.05fr_0.95fr]">
      <Card><CardHeader><CardTitle>Register a PostgreSQL source</CardTitle><CardDescription>Credentials remain in the encrypted connection record; they are never copied into a source or job payload.</CardDescription></CardHeader><CardContent className="space-y-5"><label className="block space-y-2"><span className="text-xs font-medium text-fg">Saved PostgreSQL connection</span><select value={connectionId} disabled={discoverMutation.isPending || createMutation.isPending} onChange={(event) => { setConnectionId(event.target.value); setTables([]); setSelectedTables([]); }} className="h-11 w-full rounded-[6px] border border-border bg-[rgba(8,14,24,0.92)] px-4 text-sm text-fg"><option value="">Select a connection</option>{postgresConnections.map((connection) => <option key={connection.id} value={connection.id}>{connection.name} · {connection.host}</option>)}</select></label><Button variant="secondary" onClick={() => discoverMutation.mutate({ticket:fence.ticket(),connection:connectionId})} disabled={!canDiscover}>{discoverMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Table2 className="h-4 w-4" />}{discoverMutation.isPending ? "Discovering tables" : "Discover tables"}</Button>{tables.length > 0 && <><div className="grid gap-4 md:grid-cols-2"><TextInput label="Source name" value={sourceName} onChange={setSourceName} placeholder="Production orders" /><TextInput disabled={durableOptIn} label="Schedule seconds (optional)" value={scheduleSeconds} onChange={setScheduleSeconds} placeholder="300 or greater" type="number" /></div><label className="flex gap-3 rounded-[6px] border border-border p-3 text-sm text-fg"><input type="checkbox" checked={cdcIngestionEnabled} disabled={durableOptIn} onChange={(event) => setCdcIngestionEnabled(event.target.checked)} /><span><span className="block font-medium">Enable CDC event ingestion</span><span className="text-xs text-muted-fg">Accept only validated event metadata and durable LSN checkpoints. This does not create a replication slot.</span></span></label><label className="flex gap-3 rounded-[6px] border border-border p-3 text-sm text-fg"><input type="checkbox" checked={durableOptIn} disabled={!durableOptIn && (!mayStartDurable || recoveryUnavailable || Boolean(scheduleSeconds) || cdcIngestionEnabled)} onChange={event=>setDurableOptIn(event.target.checked)} /><span><span className="block font-medium">Store new small snapshots in metadata PostgreSQL (owner opt-in)</span><span className="block text-xs leading-5 text-muted-fg">{!capability ? "Unavailable: source storage availability has not been confirmed." : !capability.operator_enabled ? "Unavailable: operator has not enabled small durable capture." : capability.workspace_owner !== true ? "Unavailable: workspace owner access is required." : "Optional, manual capture only; no schedule or CDC. Maximum 16 tables, 100,000 rows and 8 MiB per snapshot. Capacity must be available. Existing history is not migrated."}{recoveryUnavailable ? " Safe browser recovery is currently unavailable." : ""}{mayStartDurable && (scheduleSeconds || cdcIngestionEnabled) ? " Clear schedule and CDC first." : ""}</span></span></label>{durableOptIn && selectedTables.length>16 && <p role="status" className="text-xs text-muted-fg">Select at most sixteen tables for small durable storage.</p>}<TablePicker tables={tables} selected={selectedTables} onChange={setSelectedTables} /><Button onClick={() => register()} disabled={!canRegister}>{createMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}{createMutation.isPending ? "Registering source" : "Register source"}</Button></>}</CardContent></Card>
      <SourceList sources={sourcesQuery.isError ? [] : sourcesQuery.data?.sources ?? []} loading={sourcesQuery.isLoading} onCapture={startOrRecover} capturing={captureMutation.isPending || reconciling} records={captureRecords} recoveryUnavailable={recoveryUnavailable} owner={capability?.workspace_owner === true} mayStartDurable={mayStartDurable} />
    </div>
    {recoveryUnavailable && <p role="status" className="text-sm text-muted-fg">Browser recovery storage is unavailable. Durable capture actions are disabled until recovery is safe.</p>}
    {workspace && <SnapshotBackup workspaceId={workspaceId} versions={workspace.options.dataset_versions} getToken={getToken} fence={fence} />}
  </div>;
}

function SnapshotBackup({ workspaceId, versions, getToken, fence }: { workspaceId: string; versions: ReplayOptions["dataset_versions"]; getToken: () => Promise<string | null>; fence: ReturnType<typeof createSourceScopeFence> }) {
  const [versionId, setVersionId] = useState("");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(false);
  const selected = versions.find(version => version.id === versionId);
  async function saveBackup() {
    if (!selected || pending) return;
    const ticket=fence.ticket();
    setPending(true); setNotice("");
    try {
      const token=await fence.run(ticket,getToken);
      const blob=await fence.run(ticket,()=>downloadLocalSnapshotBackup(workspaceId,selected.source_id,selected.id,token));
      fence.assert(ticket);
      const url = URL.createObjectURL(blob);
      try {
        const link = document.createElement("a");
        link.href = url; link.download = `metrictrace-snapshot-${selected.id}.zip`; link.click();
        setNotice("Verified retained snapshot archive prepared for download. Store it securely; it may contain private source rows.");
      } finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
    } catch (error) { if(fence.current(ticket)) setNotice(error instanceof Error ? error.message : "The backup could not be prepared."); }
    finally { if(fence.current(ticket)) setPending(false); }
  }
  return <Card><CardHeader><CardTitle>Preserve an existing small snapshot</CardTitle><CardDescription>Workspace owners can explicitly download one small retained local or durable version. The archive includes exact Parquet and manifest bytes, not just the result metadata. No recapture or provider call is made. Maximum 8 MiB of source and manifest bytes; not a database backup or restore tool.</CardDescription></CardHeader><CardContent className="space-y-3">
    {!versions.length ? <p className="text-sm text-muted-fg">No ready versions available.</p> : <div className="flex flex-col gap-3 sm:flex-row sm:items-end"><label className="grid min-w-0 flex-1 gap-1 text-xs font-medium text-fg">Ready version<select value={versionId} disabled={pending} onChange={event=>{setVersionId(event.target.value);setNotice("");}} className="min-h-11 w-full rounded-[6px] border border-border bg-panel-secondary px-3 text-sm text-fg"><option value="">Choose a version to preserve</option>{versions.map(version=><option key={version.id} value={version.id}>{version.source_name} · {version.captured_at} · {version.content_hash.slice(0,12)}</option>)}</select></label><Button disabled={!selected||pending} onClick={saveBackup} aria-busy={pending}>{pending?"Verifying stored bytes…":"Download private backup"}</Button></div>}
    {notice&&<p role="status" className="text-sm leading-6 text-muted-fg">{notice}</p>}
  </CardContent></Card>;
}

function CaptureProgress({ status, error, onRetry }: { status: { status: string; error: { message: string } | null; result: { dataset_version_id?: string; row_count?: number } | null } | undefined; error: string | null; onRetry: () => void }) {
  const failed = status?.status === "FAILED";
  return <Card><CardContent className="flex flex-col gap-3 py-5 sm:flex-row sm:items-center sm:justify-between"><div className="flex items-start gap-3"><RefreshCw className={`mt-0.5 h-5 w-5 ${terminalCaptureStates.has(status?.status ?? "") ? "text-muted-fg" : "animate-spin text-accent"}`} /><div><p className="text-sm font-medium text-fg">Capture {status?.status?.toLowerCase() ?? "status loading"}</p><p className="mt-1 text-xs text-muted-fg">{status?.result?.dataset_version_id ? `Published dataset version ${status.result.dataset_version_id}` : status?.error?.message ?? error ?? "The worker state is authoritative and survives navigation."}</p></div></div>{(failed || error) && <Button variant="outline" size="sm" onClick={onRetry}>Refresh status</Button>}</CardContent></Card>;
}

function SourceList({ sources, loading, onCapture, capturing, records, recoveryUnavailable, owner, mayStartDurable }: { sources: MetricSourceRead[]; loading: boolean; onCapture: (source: MetricSourceRead) => void; capturing: boolean; records: Record<string,CaptureRequest|null>; recoveryUnavailable:boolean; owner:boolean; mayStartDurable:boolean }) {
  return <Card><CardHeader><CardTitle>Registered sources</CardTitle><CardDescription>Only ready, immutable versions are made available to Replay Lab. Durable recovery checks the server before starting new history. Browser IDs are reused until a terminal worker result is observed.</CardDescription></CardHeader><CardContent className="space-y-3">{loading ? <p className="text-sm text-muted-fg">Loading sources…</p> : sources.length ? sources.map((source) => { const record=records[source.id]; const recovering=Boolean(record && !record.terminal); const busy=["queued","capturing"].includes(source.capture_status); return <div key={source.id} className="rounded-[6px] border border-border bg-panel-secondary p-4"><div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between"><div><div className="flex flex-wrap items-center gap-2"><p className="font-medium text-fg">{source.name}</p><Badge className="border-border bg-white/6 text-fg-secondary">{source.source_type}</Badge><Badge className={source.capture_status === "ready" ? "border-success/20 bg-success/10 text-success" : "border-accent/20 bg-accent/10 text-accent"}>{source.capture_status}</Badge></div>{source.source_type === "postgresql" && <p className="mt-2 text-xs text-muted-fg">{source.durable_small_store === true ? "Small durable metadata PostgreSQL · manual" : source.durable_small_store === false ? "Configured snapshot storage · legacy policy" : "Storage policy unavailable"}{source.durable_small_store && !mayStartDurable ? " · new capture unavailable" : ""}</p>}<p className="mt-2 text-xs text-muted-fg">{source.tables.length} table{source.tables.length === 1 ? "" : "s"} · {source.version_count} immutable version{source.version_count === 1 ? "" : "s"}</p>{source.latest_captured_at && <p className="mt-1 text-xs text-muted-fg">Latest: {new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(source.latest_captured_at))}</p>}</div>{source.source_type === "postgresql" && <Button variant="outline" size="sm" disabled={capturing || source.durable_small_store === undefined || (source.durable_small_store ? !owner || recoveryUnavailable : busy)} onClick={() => onCapture(source)}><Play className="h-3.5 w-3.5" />{source.durable_small_store ? (recovering ? (record?.jobId ? "Resume status" : "Recover request") : mayStartDurable && !busy ? (record?.terminal ? "Start new capture" : "Start or recover capture") : "Check server capture") : "Capture now"}</Button>}</div></div>; }) : <div className="rounded-[6px] border border-dashed border-white/12 px-4 py-12 text-center text-sm text-muted-fg"><Database className="mx-auto mb-3 h-7 w-7 text-accent" />No registered source yet.</div>}</CardContent></Card>;
}

function TablePicker({ tables, selected, onChange }: { tables: PostgresDiscoveredTable[]; selected: string[]; onChange: (next: string[]) => void }) {
  return <div className="space-y-3"><div><p className="text-sm font-medium text-fg">Selectable tables</p><p className="mt-1 text-xs text-muted-fg">No tables are preselected. Select only intended authorized base tables; capture will copy their full rows into immutable workspace history. Unsupported objects cannot be selected.</p></div><div className="max-h-80 space-y-2 overflow-y-auto rounded-[6px] border border-border p-3">{tables.map((table) => { const key = tableKey(table); const checked = selected.includes(key); return <label key={key} className={`flex gap-3 rounded-[6px] border p-3 ${table.capture_supported ? "cursor-pointer border-border bg-panel-secondary" : "border-danger/20 bg-danger/5 opacity-70"}`}><input type="checkbox" checked={checked} disabled={!table.capture_supported} onChange={() => onChange(checked ? selected.filter((item) => item !== key) : [...selected, key])} className="mt-1 h-4 w-4 accent-accent" /><span className="min-w-0"><span className="block font-mono text-sm text-fg">{table.schema}.{table.table}</span><span className="mt-1 block text-xs text-muted-fg">{table.capture_supported ? `${table.columns.length} columns${table.primary_key.length ? ` · primary key: ${table.primary_key.join(", ")}` : ""}` : table.unsupported_reason}</span></span></label>; })}</div></div>;
}

function TextInput({ label, value, onChange, placeholder, type = "text", disabled = false }: { label: string; value: string; onChange: (value: string) => void; placeholder: string; type?: string; disabled?: boolean }) { return <label className="space-y-2"><span className="text-xs font-medium text-fg">{label}</span><input disabled={disabled} type={type} min={type === "number" ? 300 : undefined} value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} className="h-11 w-full rounded-[6px] border border-border bg-[rgba(8,14,24,0.92)] px-4 text-sm text-fg placeholder:text-muted-fg" /></label>; }
function Metric({ label, value }: { label: string; value: string }) { return <div className="rounded-[6px] border border-border bg-panel-secondary px-4 py-3"><p className="text-[10px] uppercase tracking-[0.16em] text-muted-fg">{label}</p><p className="mt-2 truncate text-sm font-medium text-fg">{value}</p></div>; }
function Notice({ message }: { message: string }) { const failed = /failed|could not|unsupported/i.test(message); return <div role="status" className={`flex items-start gap-3 rounded-[6px] border px-4 py-3 text-sm ${failed ? "border-danger/30 bg-danger/10 text-red-100" : "border-success/20 bg-success/10 text-success"}`}><AlertCircle className="mt-0.5 h-4 w-4 shrink-0" /><span>{message}</span></div>; }
function tableKey(table: Pick<PostgresDiscoveredTable, "schema" | "table">) { return `${table.schema}.${table.table}`; }
