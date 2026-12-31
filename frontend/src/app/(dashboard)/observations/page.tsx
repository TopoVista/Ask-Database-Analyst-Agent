"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Power, RefreshCw } from "lucide-react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  createObservationSchedule,
  deactivateObservationSchedule,
  getReplayWorkspace,
  getDailyMetricInbox,
  type DailyMetricEntry,
  listObservationSchedules,
  listWatchObservations,
  type MetricWatchPolicy,
} from "@/lib/api";
import { useLayoutEffect, useRef, useState } from "react";
import {buildWatchActionDraft,type WatchActionDraft} from "@/lib/watchFollowup";
import WatchFollowupDraft from "./WatchFollowupDraft";
import DailyMetricInbox from "./DailyMetricInbox";
import Link from "next/link";

const interval = (seconds: number) =>
  seconds % 86400 === 0
    ? `${seconds / 86400} day(s)`
    : seconds % 3600 === 0
      ? `${seconds / 3600} hour(s)`
      : `${seconds / 60} minute(s)`;

export default function ObservationsPage() {
  const { getToken, isLoaded, userId } = useAuth();
  const ownerId = isLoaded ? userId ?? null : null;
  const currentOwner = useRef<string | null>(null);
  currentOwner.current = ownerId;
  // Key the private subtree by authenticated actor: switching or signing out
  // unmounts all form inputs and selected evidence, not just the queries.
  if (!ownerId) {
    return <Card><CardHeader>
      <CardTitle className="text-xl">Observation Schedules</CardTitle>
      <CardDescription>{isLoaded ? "Sign in to review your private schedules and evidence." : "Checking your session…"}</CardDescription>
    </CardHeader></Card>;
  }
  return <OwnerObservations
    key={ownerId}
    ownerId={ownerId}
    getToken={getToken}
    isOwnerCurrent={() => currentOwner.current === ownerId}
  />;
}

function OwnerObservations({ownerId, getToken, isOwnerCurrent}: {
  ownerId: string;
  getToken: () => Promise<string | null>;
  isOwnerCurrent: () => boolean;
}) {
  const queryClient = useQueryClient();
  const mounted = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const active = () => mounted.current && isOwnerCurrent();
  const requireActive = () => {
    if (!active()) throw new Error("Observation account changed.");
  };
  // Check both sides of every asynchronous token/response boundary before
  // private data is allowed into the actor's query cache.
  const scopedRequest = async <T,>(request: (token: string | null) => Promise<T>) => {
    requireActive();
    const token = await getToken();
    requireActive();
    const result = await request(token);
    requireActive();
    return result;
  };
  const [definitionId, setDefinitionId] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [intervalSeconds, setIntervalSeconds] = useState(3600);
  const [watchEnabled, setWatchEnabled] = useState(false);
  const [operator, setOperator] = useState<MetricWatchPolicy["operator"]>("below");
  const [threshold, setThreshold] = useState("");
  const [maxAgeSeconds, setMaxAgeSeconds] = useState(3600);
  const [destination, setDestination] = useState<MetricWatchPolicy["destination"]>("in_app");
  const [history, setHistory] = useState<{ definitionId: string; scheduleId: string } | null>(null);
  const [openDraftRevision,setOpenDraftRevision]=useState("");
  const validThreshold = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(threshold.trim()) && Number.isFinite(Number(threshold)) && threshold.length <= 128;
  const workspace = useQuery({
    queryKey: ["metrictrace", "replay-workspace", "observations", ownerId],
    queryFn: () => scopedRequest(getReplayWorkspace),
    retry: false,
    refetchOnWindowFocus: true,
  });
  const workspaceId = workspace.isSuccess ? workspace.data?.workspace_id : undefined;
  const currentWorkspace = useRef<string | undefined>(undefined);
  currentWorkspace.current = workspaceId;
  const requireWorkspace = () => {
    requireActive();
    if (!workspaceId || currentWorkspace.current !== workspaceId) throw new Error("Observation workspace changed.");
    return workspaceId;
  };
  const schedules = useQuery({
    queryKey: [
      "metrictrace",
      "observation-schedules",
      ownerId,
      workspaceId,
    ],
    queryFn: () => scopedRequest(token => listObservationSchedules(requireWorkspace(), token)),
    enabled: Boolean(workspaceId && workspace.isSuccess && !workspace.isFetching),
    retry: false,
  });
  const dailyInbox = useQuery({
    queryKey: ["metrictrace", "daily-metric-inbox", ownerId, workspaceId],
    queryFn: () => scopedRequest(async token => {
      const id = requireWorkspace();
      const result = await getDailyMetricInbox(id, token);
      requireWorkspace();
      return result;
    }),
    enabled: Boolean(workspaceId && workspace.isSuccess && !workspace.isFetching),
    retry: false,
    refetchOnWindowFocus: true,
  });
  const observations = useQuery({
    queryKey: ["metrictrace", "watch-observations", ownerId, workspaceId, history?.definitionId],
    queryFn: () => scopedRequest(token => listWatchObservations(requireWorkspace(), history!.definitionId, token)),
    enabled: Boolean(workspaceId && workspace.isSuccess && !workspace.isFetching && schedules.isSuccess && !schedules.isFetching && history?.definitionId),
    retry: false,
  });
  const refreshSchedules = () => {
    if (!active() || !workspaceId || currentWorkspace.current !== workspaceId) return;
    queryClient.invalidateQueries({
      queryKey: ["metrictrace", "observation-schedules", ownerId, workspaceId],
    });
    queryClient.invalidateQueries({queryKey:["metrictrace","daily-metric-inbox",ownerId,workspaceId]});
    queryClient.invalidateQueries({
      queryKey: ["metrictrace", "watch-observations", ownerId, workspaceId],
    });
  };
  const deactivate = useMutation({
    mutationFn: (id: string) => scopedRequest(
      token => deactivateObservationSchedule(requireWorkspace(), id, token),
    ),
    onSuccess: refreshSchedules,
  });
  const create = useMutation({
    mutationFn: () => scopedRequest(token => {
      const id = requireWorkspace();
      const options = workspace.isSuccess ? workspace.data?.options : undefined;
      if (!options?.metric_definitions.some(d => d.id === definitionId) ||
          !options?.dataset_versions.some(v => v.source_id === sourceId)) {
        throw new Error("Choose a definition and source in the current workspace.");
      }
      return createObservationSchedule({
        workspace_id: id,
        definition_id: definitionId,
        source_id: sourceId,
        interval_seconds: intervalSeconds,
        ...(watchEnabled ? { alert_policy: { operator, threshold: threshold.trim(), max_age_seconds: maxAgeSeconds, destination } } : {}),
      }, token);
    }),
    onSuccess: refreshSchedules,
  });
  const options = workspace.isSuccess ? workspace.data?.options : undefined;
  const historyRows = observations.data?.observations.filter((row) => row.schedule_id === history?.scheduleId) ?? [];
  const actionDrafts=new Map<string,WatchActionDraft>();
  const selectedSchedule=schedules.data?.schedules.find(s=>s.id===history?.scheduleId);
  if(workspaceId&&history&&options&&selectedSchedule&&workspace.isSuccess&&schedules.isSuccess&&observations.isSuccess&&!workspace.isFetching&&!schedules.isFetching&&!observations.isFetching){
    for(const row of historyRows){const draft=buildWatchActionDraft({actorId:ownerId,workspaceId,...history},selectedSchedule,row,options);if(draft)actionDrafts.set(row.id,draft);}
  }
  const currentDrafts=useRef(actionDrafts);currentDrafts.current=actionDrafts;
  const currentDraft=(id:string,revision:string)=>active()&&currentWorkspace.current===workspaceId&&currentDrafts.current.get(id)?.revision===revision;

  const reviewEvidence = (entry: DailyMetricEntry) => {
    if (!active() || !workspaceId || currentWorkspace.current!==workspaceId) return;
    if (dailyInbox.isError || dailyInbox.isFetching || workspace.isFetching || !workspace.isSuccess || !dailyInbox.data?.entries.some(s=>s.schedule_id===entry.schedule_id && s.definition_id===entry.definition_id)) return;
    setHistory({definitionId:entry.definition_id,scheduleId:entry.schedule_id});
    setOpenDraftRevision("");
    window.setTimeout(()=>document.getElementById("observation-evidence")?.focus(),0);
  };
  const receiptLabels: Record<string, string> = {
    threshold_breached: "Threshold breached",
    within_threshold: "Within threshold",
    stale_evidence: "Snapshot too old or in the future",
    missing_evidence: "Missing usable evidence",
    duplicate_snapshot: "Snapshot already evaluated",
    disabled: "Watch disabled",
  };
  if (!workspace.isSuccess || workspace.isFetching) {
    return <section className="mx-auto max-w-7xl px-4 py-6 md:px-6 lg:px-8"><Card><CardHeader>
      <CardTitle>Daily metric workspace</CardTitle><CardDescription>{workspace.isError?"Workspace access could not be verified. Private evidence is hidden.":"Verifying current workspace access…"}</CardDescription>
      {workspace.isError&&<Button variant="outline" onClick={()=>void workspace.refetch()}>Retry workspace access</Button>}
    </CardHeader></Card></section>;
  }
  return (
    <section className="mx-auto max-w-7xl space-y-6 px-4 py-6 md:px-6 lg:px-8">
      <Card>
        <CardHeader className="flex-row items-start justify-between gap-4">
          <div>
            <Badge className="w-fit border-accent/20 bg-accent/10 text-accent">
              Saved daily metric checks
            </Badge>
            <CardTitle className="mt-3 text-3xl">
              Daily metric workspace
            </CardTitle>
            <CardDescription>
              Start from the numbers your team relies on. Save recurring checks, review exceptions against frozen evidence, compare definitions, and prepare an internal handoff. Nothing is published or sent automatically.
            </CardDescription>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => { void workspace.refetch(); void schedules.refetch(); void dailyInbox.refetch(); }}
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            Refresh
          </Button>
        </CardHeader>
      </Card>
      <DailyMetricInbox
        data={workspace.isSuccess&&!dailyInbox.isError&&!dailyInbox.isFetching?dailyInbox.data:undefined}
        loading={workspace.isLoading||dailyInbox.isLoading||dailyInbox.isFetching}
        unavailable={workspace.isError||dailyInbox.isError}
        fetching={workspace.isFetching||dailyInbox.isFetching}
        checkedAt={dailyInbox.dataUpdatedAt}
        onRefresh={()=>{void workspace.refetch();if(workspaceId){void dailyInbox.refetch();void schedules.refetch();}}}
        onReview={reviewEvidence}
      />
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-y border-border py-3 text-sm">
        <span className="text-xs font-semibold text-muted-fg">WORKFLOW</span>
        <Link href="/sources" className="text-accent underline underline-offset-4">Capture source</Link>
        <Link href="/contracts" className="text-accent underline underline-offset-4">Data contracts</Link>
        <Link href="/replay" className="text-accent underline underline-offset-4">Compare reported numbers</Link>
        <Link href="/decision-receipts" className="text-accent underline underline-offset-4">Verified receipts</Link>
      </div>
      <details className="group">
        <summary className="cursor-pointer rounded-[4px] border border-border bg-panel p-4 text-sm font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">02 / Configure a saved metric check</summary>
      <Card className="mt-2">
        <CardHeader>
          <CardTitle className="text-base">Create schedule</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 md:grid-cols-3">
            <select
              aria-label="Metric definition"
              value={definitionId}
              onChange={(e) => setDefinitionId(e.target.value)}
              className="rounded-[4px] border border-border bg-panel p-2 text-sm"
            >
              <option value="">Metric definition</option>
              {options?.metric_definitions.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.metric_name} ({d.version})
                </option>
              ))}
            </select>
            <select
              aria-label="Data source"
              value={sourceId}
              onChange={(e) => setSourceId(e.target.value)}
              className="rounded-[4px] border border-border bg-panel p-2 text-sm"
            >
              <option value="">Data source</option>
              {Array.from(new Map(options?.dataset_versions.map((v) => [v.source_id, v]) ?? []).values()).map((v) => (
                <option key={v.source_id} value={v.source_id}>
                  {v.source_name}
                </option>
              ))}
            </select>
            <select
              aria-label="Observation interval"
              value={intervalSeconds}
              onChange={(e) => setIntervalSeconds(Number(e.target.value))}
              className="rounded-[4px] border border-border bg-panel p-2 text-sm"
            >
              <option value={300}>Every 5 minutes</option>
              <option value={3600}>Every hour</option>
              <option value={86400}>Every day</option>
            </select>
          </div>
          <fieldset className="mt-4 space-y-3 border-t border-border pt-4">
            <legend className="text-sm font-medium">Optional KPI watch</legend>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={watchEnabled} onChange={(e) => setWatchEnabled(e.target.checked)} />
              Enable threshold watch (workspace owner only)
            </label>
            {watchEnabled && (
              <>
                <p className="text-sm text-muted-fg">
                  Evaluate the selected metric against a new immutable snapshot; no notification is sent automatically. Use the metric’s own units.
                </p>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <label className="grid gap-1 text-sm">Breach when
                    <select value={operator} onChange={(e) => setOperator(e.target.value as MetricWatchPolicy["operator"])} className="rounded-[4px] border border-border bg-panel p-2">
                      <option value="below">Below threshold</option><option value="above">Above threshold</option>
                    </select>
                  </label>
                  <label className="grid gap-1 text-sm">Threshold
                    <input value={threshold} inputMode="decimal" maxLength={128} onChange={(e) => setThreshold(e.target.value)} className="rounded-[4px] border border-border bg-panel p-2" aria-invalid={!validThreshold} />
                  </label>
                  <label className="grid gap-1 text-sm">Maximum snapshot age
                    <select value={maxAgeSeconds} onChange={(e) => setMaxAgeSeconds(Number(e.target.value))} className="rounded-[4px] border border-border bg-panel p-2">
                      <option value={300}>5 minutes</option><option value={3600}>1 hour</option><option value={86400}>1 day</option><option value={604800}>7 days</option><option value={2592000}>30 days</option>
                    </select>
                  </label>
                  <label className="grid gap-1 text-sm">Draft destination
                    <select value={destination} onChange={(e) => setDestination(e.target.value as MetricWatchPolicy["destination"])} className="rounded-[4px] border border-border bg-panel p-2">
                      <option value="in_app">In-app evidence</option><option value="self_email_draft">Self email draft</option><option value="self_calendar_draft">Self calendar draft</option>
                    </select>
                  </label>
                </div>
                {!validThreshold && <p className="text-xs text-muted-fg">Enter a finite decimal threshold.</p>}
              </>
            )}
          </fieldset>
          <p className="mt-3 text-xs text-muted-fg">Saving the same metric and source replaces that schedule policy. Leaving the watch off removes its rule.</p>
          <Button
            className="mt-3"
            disabled={!workspaceId || !options?.metric_definitions.some(d => d.id === definitionId) ||
              !options?.dataset_versions.some(v => v.source_id === sourceId) || create.isPending || (watchEnabled && !validThreshold)}
            onClick={() => create.mutate()}
          >
            {watchEnabled ? "Create watched schedule" : "Create schedule"}
          </Button>
          {create.isError && (
            <p role="alert" className="mt-2 text-sm text-danger">
              Schedule could not be created. Confirm the selected source and
              definition belong to this workspace, the watch is valid, and you are an owner if enabling a watch.
            </p>
          )}
        </CardContent>
      </Card>
      </details>
      <Card>
        <CardHeader><CardTitle>Saved schedules</CardTitle><CardDescription>Manage existing cadence and absolute level rules. No duplicate schedule is created for the same metric and source.</CardDescription></CardHeader>
        <CardContent className="py-5">
          {schedules.isLoading ? (
            <p className="text-sm text-muted-fg">
              Loading observation schedules…
            </p>
          ) : schedules.isError ? (
            <p role="alert" className="text-sm text-danger">
              Schedules could not be loaded.
            </p>
          ) : schedules.data?.schedules.length ? (
            <div className="space-y-3">
              {schedules.data.schedules.map((schedule) => (
                <div
                  key={schedule.id}
                  className="flex flex-col gap-3 rounded-[6px] border border-border p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <CalendarClock className="h-4 w-4 text-accent" />
                      <span className="font-medium text-fg">
                        Every {interval(schedule.interval_seconds)}
                      </span>
                      <Badge>
                        {schedule.is_active ? "ACTIVE" : "INACTIVE"}
                      </Badge>
                    </div>
                    <p className="mt-2 font-mono text-xs text-muted-fg">
                      Definition {schedule.definition_id} · Source{" "}
                      {schedule.source_id}
                    </p>
                  </div>
                  <div className="space-y-2 text-sm">
                    {schedule.alert_policy && (
                      <p className="text-muted-fg">Watch: {schedule.alert_policy.operator} {schedule.alert_policy.threshold} · freshness {interval(schedule.alert_policy.max_age_seconds)} · drafts only</p>
                    )}
                    <Button variant="outline" size="sm" onClick={() => setHistory({ definitionId: schedule.definition_id, scheduleId: schedule.id })}>
                      Review observations
                    </Button>
                  </div>
                  {schedule.is_active && (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={deactivate.isPending}
                      onClick={() => deactivate.mutate(schedule.id)}
                    >
                      <Power className="mr-1.5 h-3.5 w-3.5" />
                      Disable
                    </Button>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-fg">
              No observation schedules exist for this workspace.
            </p>
          )}
        </CardContent>
      </Card>
      {history && schedules.isSuccess && !schedules.isFetching && (
        <Card>
          <CardHeader>
            <h2 id="observation-evidence" tabIndex={-1} className="text-base font-semibold">03 / Observation evidence</h2>
            <CardDescription>Up to 50 latest records for the selected definition; filtered to this schedule. Drafts have not been sent.</CardDescription>
            <Button size="sm" variant="outline" onClick={() => void observations.refetch()}>Refresh evidence</Button>
          </CardHeader>
          <CardContent aria-live="polite" className="space-y-3">
            {observations.isLoading ? <p>Loading evidence…</p> : observations.isError ? <p role="alert">Evidence could not be loaded.</p> : historyRows.length === 0 ? <p>No recorded observation in this window. Wait for a ready snapshot and the scheduled worker.</p> : historyRows.map((row) => {
              const receipt = row.warnings.find((warning) => warning.code === "proactive_watch");
              const action=actionDrafts.get(row.id); const expanded=Boolean(action&&openDraftRevision===action.revision);
              return (
                <article key={row.id} className="rounded border border-border p-3 text-sm space-y-2">
                  <div className="flex flex-wrap items-center gap-2"><Badge>{receiptLabels[receipt?.status ?? ""] ?? row.status}</Badge><time dateTime={row.created_at}>{new Date(row.created_at).toLocaleString()}</time></div>
                  {row.result !== null && <p className="font-medium">Observed value: {row.result}</p>}
                  {receipt?.draft && <p>{receipt.draft.body} <strong>No external delivery.</strong></p>}
                  {receipt?.evidence && <details><summary>Exact snapshot evidence</summary><dl className="break-all text-xs text-muted-fg space-y-1"><dt>Snapshot</dt><dd>{receipt.evidence.dataset_version_id}</dd><dt>Snapshot time</dt><dd>{receipt.evidence.snapshot_at}</dd><dt>Content hash</dt><dd>{receipt.evidence.content_hash}</dd><dt>SQL hash</dt><dd>{receipt.evidence.sql_hash}</dd></dl></details>}
                  {!receipt && <p className="text-muted-fg">Standard observation; no watch decision recorded.</p>}
                  {receipt?.status==="threshold_breached" && (action ? <>
                    <Button type="button" variant="outline" size="sm" aria-expanded={expanded} onClick={()=>{if(currentDraft(row.id,action.revision))setOpenDraftRevision(expanded?"":action.revision);}}>{expanded?"Close follow-up draft":"Prepare follow-up draft"}</Button>
                    {expanded&&<WatchFollowupDraft key={action.revision} draft={action} isCurrent={()=>currentDraft(row.id,action.revision)}/>}
                  </> : <p className="text-xs text-muted-fg">Follow-up draft unavailable until this receipt matches the current workspace source and definition evidence.</p>)}

                </article>
              );
            })}
          </CardContent>
        </Card>
      )}
    </section>
  );
}
