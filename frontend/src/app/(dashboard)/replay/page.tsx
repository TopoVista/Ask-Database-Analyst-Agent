"use client";

import { Suspense, useMemo, useRef, useState } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, CheckCircle2, CircleDashed, Database, Loader2, RefreshCw, Square } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cancelReplay, createDecisionReceipt, getDecisionReceipt, getReplay, getReplayWorkspace, submitReplay, type DecisionReceiptResult, type ReplayOptions, type ReplayStatus } from "@/lib/api";

const cellLabels: Record<string, string> = {
  old_data_old_definition: "Original data · original definition",
  old_data_new_definition: "Original data · proposed definition",
  new_data_old_definition: "Corrected data · original definition",
  new_data_new_definition: "Corrected data · proposed definition",
};
const terminalReplayStates = new Set(["completed", "failed", "cancelled"]);

function formatMoney(value: string | null | undefined) {
  if (value === null || value === undefined || !/^-?\d+(?:\.\d+)?$/.test(value)) return "Unavailable";
  // Preserve the exact decimal string returned by the engine, including fractional digits.
  const [whole, fraction] = value.split(".");
  return `₹${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}${fraction === undefined ? "" : "." + fraction}`;
}

function isTerminal(status: string | undefined) { return terminalReplayStates.has(status ?? ""); }

export default function ReplayPage() {
  return (
    <Suspense fallback={<div className="mx-auto max-w-7xl px-4 py-6 text-sm text-muted-fg md:px-6 lg:px-8">Loading change review…</div>}>
      <ReplayPageContent />
    </Suspense>
  );
}

function ReplayPageContent() {
  const { getToken, isLoaded, userId } = useAuth();
  const queryClient = useQueryClient();
  const router = useRouter();
  const searchParams = useSearchParams();
  const replayId = searchParams.get("replay");
  const receiptId = searchParams.get("receipt");
  const [scopeConfirmed, setScopeConfirmed] = useState(false);
  const currentIdentity = useRef({userId, replayId});
  currentIdentity.current = {userId, replayId};
  const [sourceId, setSourceId] = useState("");
  const [oldVersionId, setOldVersionId] = useState("");
  const [newVersionId, setNewVersionId] = useState("");
  const [metricId, setMetricId] = useState("");
  const [oldDefinitionId, setOldDefinitionId] = useState("");
  const [newDefinitionId, setNewDefinitionId] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const workspaceQuery = useQuery({
    queryKey: ["metrictrace", "replay-workspace", userId],
    queryFn: async () => getReplayWorkspace(await getToken()),
    enabled: isLoaded && Boolean(userId) && !replayId,
    retry: false,
  });
  const replayQuery = useQuery({
    queryKey: ["metrictrace", "replay", replayId, userId],
    queryFn: async () => getReplay(replayId!, await getToken()),
    enabled: Boolean(replayId) && isLoaded && Boolean(userId),
    retry: 1,
    refetchInterval: (query) => (isTerminal(query.state.data?.status) ? false : 1_500),
    refetchIntervalInBackground: false,
  });
  const submitMutation = useMutation({
    mutationFn: async () => submitReplay({ workspace_id: workspaceQuery.data!.workspace_id, old_version_id: oldVersionId, new_version_id: newVersionId, old_definition_id: oldDefinitionId, new_definition_id: newDefinitionId }, await getToken()),
    onSuccess: (replay) => { setFormError(null); router.replace(`/replay?replay=${encodeURIComponent(replay.replay_id)}`); },
    onError: (error) => setFormError(error instanceof Error ? error.message : "Replay could not be started."),
  });
  const cancelMutation = useMutation({
    mutationFn: async () => cancelReplay(replayId!, await getToken()),
    onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["metrictrace", "replay", replayId] }); },
  });
  const receiptQuery = useQuery({
    queryKey: ["metrictrace", "review-receipt", replayId, receiptId, userId],
    queryFn: async () => getDecisionReceipt(receiptId!, await getToken()),
    enabled: Boolean(replayId && receiptId && userId && isLoaded),
    retry: false,
  });
  const saveReceipt = useMutation({
    mutationFn: async ({id}: {id: string; owner: string | null | undefined}) => createDecisionReceipt(id, await getToken()),
    onSuccess: (receipt, {id, owner}) => {
      if (currentIdentity.current.userId !== owner || currentIdentity.current.replayId !== id) return;
      if (receipt.replay_id !== id) throw new Error("Receipt does not match this replay.");
      router.replace(`/replay?replay=${encodeURIComponent(id)}&receipt=${encodeURIComponent(receipt.id)}`);
    },
  });
  const options = workspaceQuery.data?.options;
  const compatibilityError = useMemo(() => replayCompatibilityError(options, sourceId, oldVersionId, newVersionId, metricId, oldDefinitionId, newDefinitionId), [options, sourceId, oldVersionId, newVersionId, metricId, oldDefinitionId, newDefinitionId]);
  const replay = isLoaded && userId && replayQuery.data?.replay_id === replayId ? replayQuery.data : undefined;

  function selectSource(value: string) { setScopeConfirmed(false); setSourceId(value); setOldVersionId(""); setNewVersionId(""); setFormError(null); }
  function selectMetric(value: string) { setScopeConfirmed(false); setMetricId(value); setOldDefinitionId(""); setNewDefinitionId(""); setFormError(null); }
  function startReplay() {
    if (compatibilityError || !scopeConfirmed) { setFormError(compatibilityError ?? "Confirm the business scope before running."); return; }
    submitMutation.mutate();
  }

  return (
    <div className="mx-auto max-w-7xl space-y-6 px-4 py-6 md:px-6 lg:px-8">
      <header className="border-b border-border pb-5">
        <p className="text-xs font-medium tracking-wide text-muted-fg">METRICTRACE / DATA CHANGE REVIEW</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-fg">Verify a reported metric change.</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-fg-secondary">Compare the original and corrected data against both versions of the metric. Review the mathematical attribution, then save an integrity-checkable receipt for another authorized reviewer.</p>
        <ol className="mt-5 flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted-fg" aria-label="Review stages">
          <li className={!replayId ? "font-semibold text-fg" : ""}>01 Choose evidence</li>
          <li className={replayId && !receiptId ? "font-semibold text-fg" : ""}>02 Inspect replay</li>
          <li className={receiptId ? "font-semibold text-fg" : ""}>03 Verify receipt</li>
        </ol>
      </header>
      {!replayId && <><ReplayInputPanel options={options} isLoading={workspaceQuery.isLoading} error={workspaceQuery.error instanceof Error ? workspaceQuery.error.message : null} sourceId={sourceId} oldVersionId={oldVersionId} newVersionId={newVersionId} metricId={metricId} oldDefinitionId={oldDefinitionId} newDefinitionId={newDefinitionId} formError={formError} compatibilityError={compatibilityError} pending={submitMutation.isPending} canSubmit={Boolean(workspaceQuery.data && !compatibilityError && !submitMutation.isPending && scopeConfirmed)} scopeConfirmed={scopeConfirmed} onScopeChange={setScopeConfirmed} onRetry={() => workspaceQuery.refetch()} onSourceChange={selectSource} onOldVersionChange={(v) => { setOldVersionId(v); setScopeConfirmed(false); }} onNewVersionChange={(v) => { setNewVersionId(v); setScopeConfirmed(false); }} onMetricChange={selectMetric} onOldDefinitionChange={(v) => { setOldDefinitionId(v); setScopeConfirmed(false); }} onNewDefinitionChange={(v) => { setNewDefinitionId(v); setScopeConfirmed(false); }} onSubmit={startReplay} />
      {!workspaceQuery.isLoading && !options && !workspaceQuery.error && <p role="status" className="text-sm text-muted-fg">Waiting for an authorized workspace.</p>}</>}
      {replayQuery.error && replayId && <InlineError text={`The replay status could not be verified: ${replayQuery.error instanceof Error ? replayQuery.error.message : "network error"}`} action={<Button variant="outline" size="sm" onClick={() => replayQuery.refetch()}><RefreshCw className="h-3.5 w-3.5" />Retry status</Button>} />}
      {replayId && replayQuery.data && replayQuery.data.replay_id !== replayId && <InlineError text="Replay response does not match this review. No evidence shown." />}
      {replayId && replayQuery.isLoading && <ReplayLoadingState />}
      {replay && !replayQuery.error && <ReplayResult replay={replay} cancelling={cancelMutation.isPending} cancelError={cancelMutation.error instanceof Error ? cancelMutation.error.message : null} onCancel={() => cancelMutation.mutate()} newReviewDisabled={saveReceipt.isPending} onNewReplay={() => { setScopeConfirmed(false); saveReceipt.reset(); router.replace("/replay"); }} />}
      {replay && !replayQuery.error && <section className="border-t border-border pt-6 space-y-4">
        <h2 className="text-xl font-semibold">Review evidence</h2>
        <p className="text-sm text-muted-fg">A receipt records the exact successful run and evidence identifiers. It is not a signature, a business approval or proof of economic causation.</p>
        {!receiptId && <Button disabled={!completeReplay(replay) || saveReceipt.isPending} onClick={() => saveReceipt.mutate({id: replay.replay_id, owner: userId})}>{saveReceipt.isPending ? "Saving receipt…" : "Save review receipt"}</Button>}
        {!completeReplay(replay) && <p role="status" className="text-sm text-muted-fg">Receipt blocked: four distinct successful cells and reconciled attribution are required.</p>}
        {saveReceipt.error && <InlineError text={saveReceipt.error instanceof Error ? saveReceipt.error.message : "Receipt could not be saved."} />}
        {receiptId && receiptQuery.isLoading && <p role="status" className="text-sm">Checking saved receipt…</p>}
        {receiptQuery.error && <InlineError text="Saved receipt could not be verified." action={<Button variant="outline" size="sm" onClick={() => receiptQuery.refetch()}>Retry receipt</Button>} />}
        {receiptQuery.data && !receiptQuery.error && (receiptQuery.data.replay_id === replay.replay_id && receiptQuery.data.id === receiptId ? <ReviewReceipt receipt={receiptQuery.data} replay={replay} onRefresh={() => receiptQuery.refetch()} checking={receiptQuery.isFetching} /> : <InlineError text="Receipt does not match this replay. No verification or export offered." />)}
      </section>}
    </div>
  );
}

function ReplayInputPanel(props: { options: ReplayOptions | undefined; isLoading: boolean; error: string | null; sourceId: string; oldVersionId: string; newVersionId: string; metricId: string; oldDefinitionId: string; newDefinitionId: string; formError: string | null; compatibilityError: string | null; pending: boolean; canSubmit: boolean; scopeConfirmed: boolean; onScopeChange: (checked: boolean) => void; onRetry: () => void; onSourceChange: (value: string) => void; onOldVersionChange: (value: string) => void; onNewVersionChange: (value: string) => void; onMetricChange: (value: string) => void; onOldDefinitionChange: (value: string) => void; onNewDefinitionChange: (value: string) => void; onSubmit: () => void }) {
  if (props.isLoading) return <ReplayLoadingState />;
  if (props.error) return <InlineError text={`Replay inputs could not be loaded: ${props.error}`} action={<Button variant="outline" size="sm" onClick={props.onRetry}><RefreshCw className="h-3.5 w-3.5" />Retry</Button>} />;
  if (!props.options) return null;
  if (!props.options.dataset_versions.some(v => props.options!.dataset_versions.some(other => other.source_id === v.source_id && other.id !== v.id)) || !props.options.metric_definitions.some(d => props.options!.metric_definitions.some(other => other.metric_id === d.metric_id && other.id !== d.id))) return <Card><CardContent className="py-14 text-center"><Database className="mx-auto h-8 w-8 text-accent" /><h2 className="mt-4 text-lg font-semibold">Replay inputs are not available yet</h2><p className="mx-auto mt-2 max-w-lg text-sm leading-6 text-muted-fg">Capture at least two ready versions from one data source and create two versions of one metric definition. Nothing has been inferred or filled with sample values.</p><div className="mt-5 flex flex-wrap justify-center gap-4 text-sm"><Link className="underline" href="/sources">Prepare data versions</Link><span className="text-muted-fg">Metric definitions must already exist in this workspace.</span></div></CardContent></Card>;
  const sources = uniqueBy(props.options.dataset_versions, (version) => version.source_id);
  const versions = props.options.dataset_versions.filter((version) => version.source_id === props.sourceId);
  const metrics = uniqueBy(props.options.metric_definitions, (definition) => definition.metric_id);
  const definitions = props.options.metric_definitions.filter((definition) => definition.metric_id === props.metricId);
  return <Card><CardHeader className="border-b border-border"><Badge className="w-fit border-border bg-white/6 text-fg-secondary">Replay inputs</Badge><CardTitle className="mt-4">Select exact historical evidence</CardTitle><CardDescription className="mt-2">Versions must originate from the same data source; definitions must belong to the same metric.</CardDescription></CardHeader><CardContent className="space-y-6 pt-6"><div className="grid gap-5 lg:grid-cols-2"><InputSelect id="replay-source" label="Data source" value={props.sourceId} onChange={props.onSourceChange} placeholder="Select an authorized source">{sources.map((source) => <option key={source.source_id} value={source.source_id}>{source.source_name}</option>)}</InputSelect><InputSelect id="replay-metric" label="Metric" value={props.metricId} onChange={props.onMetricChange} placeholder="Select a metric">{metrics.map((metric) => <option key={metric.metric_id} value={metric.metric_id}>{metric.metric_name}</option>)}</InputSelect><InputSelect id="replay-old-version" label="Original dataset version" value={props.oldVersionId} onChange={props.onOldVersionChange} placeholder="Select an older version" disabled={!props.sourceId}>{versions.map((version) => <option key={version.id} value={version.id}>{formatVersion(version.captured_at, version.content_hash, version.id)}</option>)}</InputSelect><InputSelect id="replay-new-version" label="Corrected dataset version" value={props.newVersionId} onChange={props.onNewVersionChange} placeholder="Select a newer version" disabled={!props.sourceId}>{versions.map((version) => <option key={version.id} value={version.id}>{formatVersion(version.captured_at, version.content_hash, version.id)}</option>)}</InputSelect><InputSelect id="replay-old-definition" label="Original metric definition" value={props.oldDefinitionId} onChange={props.onOldDefinitionChange} placeholder="Select a definition" disabled={!props.metricId}>{definitions.map((definition) => <option key={definition.id} value={definition.id}>Version {definition.version} · {definition.sql_hash.slice(0, 12)}</option>)}</InputSelect><InputSelect id="replay-new-definition" label="Proposed metric definition" value={props.newDefinitionId} onChange={props.onNewDefinitionChange} placeholder="Select a definition" disabled={!props.metricId}>{definitions.map((definition) => <option key={definition.id} value={definition.id}>Version {definition.version} · {definition.sql_hash.slice(0, 12)}</option>)}</InputSelect></div>{props.compatibilityError && <p role="status" className="text-sm text-muted-fg">{props.compatibilityError}</p>}<label className="flex items-start gap-3 text-sm leading-6 text-fg-secondary"><input type="checkbox" className="mt-1.5 h-4 w-4 shrink-0 accent-current" checked={props.scopeConfirmed} onChange={event => props.onScopeChange(event.target.checked)} disabled={Boolean(props.compatibilityError)} /><span>I confirm both definitions measure the same business scope, grain and currency. The workspace does not automatically verify semantic comparability; do not run if any of these differ or are unknown.</span></label>{props.formError && <InlineError text={props.formError} />}<div className="flex flex-col gap-3 border-t border-border pt-5 sm:flex-row sm:items-center sm:justify-between"><p className="max-w-xl text-xs leading-5 text-muted-fg">Submitting records the identifiers above as the authoritative inputs. The result is shareable through its replay URL.</p><Button onClick={props.onSubmit} disabled={!props.canSubmit} aria-busy={props.pending}>{props.pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <CircleDashed className="h-4 w-4" />}{props.pending ? "Queuing replay" : "Run four-way replay"}</Button></div></CardContent></Card>;
}

function ReplayResult({ replay, cancelling, cancelError, onCancel, onNewReplay, newReviewDisabled }: { replay: ReplayStatus; cancelling: boolean; cancelError: string | null; onCancel: () => void; onNewReplay: () => void; newReviewDisabled?: boolean }) {
  const cells = Object.fromEntries(replay.cells.map((cell) => [cell.label, cell]));
  const complete = replay.cells.filter((cell) => cell.status === "completed").length;
  const attributionReady = completeReplay(replay);
  const mayCancel = !isTerminal(replay.status);
  return <section className="space-y-6" aria-live="polite"><div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><div className="flex items-center gap-3"><StatusBadge status={replay.status} /><p className="text-sm text-fg-secondary">{complete} of 4 exact executions have completed.</p></div><div className="flex gap-2">{mayCancel && <Button variant="outline" size="sm" onClick={onCancel} disabled={cancelling}>{cancelling ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Square className="h-3.5 w-3.5" />}{cancelling ? "Cancelling" : "Cancel replay"}</Button>}<Button variant="outline" size="sm" onClick={onNewReplay} disabled={newReviewDisabled}>Start another review</Button></div></div>{cancelError && <InlineError text={`Cancellation could not be confirmed: ${cancelError}`} />}{replay.status === "failed" && <InlineError text="Replay execution failed. Inspect the affected cell below; no attribution has been calculated." />}{replay.status === "cancelled" && <InlineError text="Replay was cancelled before a complete evidence set was published. No attribution has been calculated." />}<section className="grid items-start gap-6 lg:grid-cols-2"><Card><CardHeader><CardTitle>Four-way replay</CardTitle><CardDescription>Each row identifies an exact data and definition pair.</CardDescription></CardHeader><CardContent><div className="grid grid-cols-[minmax(0,0.8fr)_repeat(2,minmax(0,1fr))] gap-px overflow-hidden rounded-md border border-border bg-border text-xs sm:text-sm">
  <div className="bg-panel-secondary p-2 text-muted-fg">Dataset / SQL</div>
  <div className="bg-panel-secondary p-2 font-medium">Original</div>
  <div className="bg-panel-secondary p-2 font-medium">Proposed</div>
  {(["old", "new"] as const).map(data => <div key={data} className="contents">
    <div className="bg-panel-secondary p-2 font-medium">{data === "old" ? "Original data" : "Corrected data"}</div>
    {(["old", "new"] as const).map(definition => { const key = `${data}_data_${definition}_definition`; const cell = cells[key]; return <div key={key} className="min-w-0 bg-panel p-2 space-y-2" aria-label={cellLabels[key]}>
      <p className="break-all font-mono tabular-nums font-semibold">{formatMoney(cell?.status === "completed" ? cell.result_inr : null)}</p>
      <p className="break-words text-xs text-muted-fg">{cell?.status ?? "missing"}</p>
      {cell?.retryable && <p className="text-xs text-accent">Retry scheduled</p>}
      {cell?.error && <p className="break-words text-xs text-danger">{cell.error}</p>}
    </div>; })}
  </div>)}
</div></CardContent></Card><Card><CardHeader><CardTitle>Change attribution</CardTitle><CardDescription>Three-part decomposition with symmetric Shapley allocation.</CardDescription></CardHeader><CardContent>{attributionReady ? <div className="space-y-3"><Attribution label="Data effect" value={replay.attribution?.data_effect} /><Attribution label="Definition effect" value={replay.attribution?.definition_effect} /><Attribution label="Interaction effect" value={replay.attribution?.interaction_effect} /><div className="my-4 border-t border-border" /><Attribution label="Total change" value={replay.attribution?.total_change} strong /><div className="mt-5 rounded-[6px] border border-border bg-panel-secondary p-3"><p className="text-[10px] uppercase tracking-[0.16em] text-muted-fg">Shapley allocation</p><div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2"><Attribution label="Data" value={replay.attribution?.data_contribution} /><Attribution label="Definition" value={replay.attribution?.definition_contribution} /></div></div><div className="mt-5 flex items-center gap-2 text-xs text-muted-fg"><CheckCircle2 className="h-4 w-4 text-success" />Engine reports reconciliation. This is mathematical attribution, not economic causation.</div></div> : <div className="flex min-h-52 flex-col items-center justify-center text-center"><CircleDashed className="h-7 w-7 text-accent" /><p className="mt-3 text-sm font-medium text-fg">Attribution is pending complete evidence</p><p className="mt-1 max-w-sm text-sm leading-6 text-muted-fg">MetricTrace waits for all four successful cells. Failed, cancelled, and unavailable results cannot be attributed.</p></div>}</CardContent></Card></section></section>;
}

function replayCompatibilityError(options: ReplayOptions | undefined, sourceId: string, oldVersionId: string, newVersionId: string, metricId: string, oldDefinitionId: string, newDefinitionId: string) {
  if (!options) return "Replay inputs are still loading.";
  if (!sourceId || !metricId || !oldVersionId || !newVersionId || !oldDefinitionId || !newDefinitionId) return "Select one data source, two dataset versions, one metric, and two definition versions.";
  if (oldVersionId === newVersionId) return "Select two different dataset versions.";
  if (oldDefinitionId === newDefinitionId) return "Select two different metric definition versions.";
  const versions = options.dataset_versions.filter((version) => version.id === oldVersionId || version.id === newVersionId);
  if (versions.length !== 2 || versions.some((version) => version.source_id !== sourceId)) return "Both dataset versions must be authorized versions of the selected data source.";
  const definitions = options.metric_definitions.filter((definition) => definition.id === oldDefinitionId || definition.id === newDefinitionId);
  if (definitions.length !== 2 || definitions.some((definition) => definition.metric_id !== metricId)) return "Both definitions must be authorized versions of the selected metric.";
  return null;
}

function uniqueBy<T>(items: T[], key: (item: T) => string) { return Array.from(new Map(items.map((item) => [key(item), item])).values()); }
function formatVersion(capturedAt: string, contentHash: string, id: string) { return `${new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(capturedAt))} · ${contentHash.slice(0, 12)} · ${id.slice(0, 8)}`; }
function InputSelect({ id, label, value, onChange, placeholder, disabled, children }: { id: string; label: string; value: string; onChange: (value: string) => void; placeholder: string; disabled?: boolean; children: React.ReactNode }) { return <label className="space-y-1.5" htmlFor={id}><span className="text-[12px] font-medium text-fg-secondary">{label}</span><select id={id} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)} className="h-9 w-full rounded-[6px] border border-border bg-[#141618] px-3 text-[13.5px] text-fg outline-none transition-colors focus:border-accent disabled:cursor-not-allowed disabled:opacity-50"><option value="">{placeholder}</option>{children}</select></label>; }
function StatusBadge({ status }: { status: string }) { const completed = status === "completed"; const failed = status === "failed" || status === "cancelled" || status === "missing"; return <Badge variant={completed ? "green" : failed ? "danger" : "accent"}>{status}</Badge>; }
function InlineError({ text, action }: { text: string; action?: React.ReactNode }) { return <div role="alert" className="flex flex-col gap-3 rounded-[6px] border border-danger/45 bg-danger/10 px-4 py-3 text-[13px] text-fg sm:flex-row sm:items-center sm:justify-between"><div className="flex items-start gap-2.5"><AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" /><span>{text}</span></div>{action}</div>; }
function ReplayLoadingState() { return <Card aria-busy="true"><CardContent className="flex min-h-36 items-center justify-center gap-3 text-[13px] text-muted-fg"><Loader2 className="h-4 w-4 animate-spin text-accent" />Loading authoritative replay state…</CardContent></Card>; }
function Attribution({ label, value, strong = false }: { label: string; value?: string; strong?: boolean }) { return <div className="flex items-center justify-between gap-2 rounded-[4px] border border-border bg-panel-secondary px-3.5 py-2.5"><span className={strong ? "text-[13px] font-semibold text-fg" : "text-[13px] text-fg-secondary"}>{label}</span><span className={strong ? "min-w-0 break-all text-right font-mono text-[13.5px] font-semibold tabular-num text-accent" : "min-w-0 break-all text-right font-mono text-[13px] tabular-num text-fg"}>{formatMoney(value)}</span></div>; }

function completeReplay(replay: ReplayStatus) {
  const cells = replay.cells;
  return replay.status === "completed" && replay.attribution?.reconciles === true
    && cells.length === 4 && Object.keys(cellLabels).every(label =>
      cells.filter(cell => cell.label === label && cell.status === "completed" && typeof cell.result_inr === "string" && /^-?\d+(?:\.\d+)?$/.test(cell.result_inr)).length === 1);
}

function ReviewReceipt({ receipt, replay, checking, onRefresh }: { receipt: DecisionReceiptResult; replay: ReplayStatus; checking: boolean; onRefresh: () => void }) {
  const proof = receipt.receipt;
  const matching = completeReplay(replay) && Object.keys(proof.cells).length === 4 &&
    Object.keys(cellLabels).every(label => proof.cells[label]?.result === replay.cells.find(cell => cell.label === label)?.result_inr);
  const verified = matching && proof.replay_id === replay.replay_id && proof.attribution.total_change === replay.attribution?.total_change && receipt.verification.valid && receipt.verification.integrity_valid && receipt.verification.reconciliation_valid &&
    proof.attribution.reconciles && receipt.evidence_availability.status === "AVAILABLE" && Object.keys(cellLabels).every(label => ["dataset", "definition"].every(kind => receipt.evidence_availability.items.some(item => item.cell === label && item.kind === kind && item.state === "AVAILABLE"))) && receipt.evidence_availability.items.every(item => item.state === "AVAILABLE");
  const contractProblem = proof.contract_outcomes.some(contract => contract.status !== "PASS");
  function exportReceipt() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(receipt, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `metrictrace-receipt-${receipt.id}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <div className="space-y-4 rounded-md border border-border p-4 sm:p-5">
    <div className="flex flex-wrap items-start justify-between gap-3"><div>
      <h3 className="font-semibold text-fg">{checking ? "Rechecking receipt…" : verified ? "Receipt integrity verified" : "Review blocked: evidence not verified"}</h3>
      <p className="mt-1 text-sm text-muted-fg">{receipt.evidence_availability.note}</p>
    </div><Button size="sm" variant="outline" onClick={onRefresh} disabled={checking}>Recheck</Button></div>
    {!verified && <InlineError text="A stored receipt is not proof that retained evidence metadata is available or consistent. Do not use this receipt to authorize the change." />}
    <p className="text-sm text-fg-secondary">{!proof.contract_outcomes.length ? "No contract checks were recorded before this receipt. Business approval remains outstanding." : contractProblem ? "One or more recorded contract checks did not pass. Business approval remains outstanding." : "All recorded contract evaluations passed. This does not establish complete business validation or approval."}</p>
    <details className="border-t border-border pt-3"><summary className="cursor-pointer text-sm font-medium">Exact input evidence and digest</summary>
      <p className="mt-3 break-all text-xs font-mono text-muted-fg">SHA-256 {receipt.integrity_sha256}</p>
      <dl className="divide-y divide-border">
        {Object.entries(proof.cells).map(([label, cell]) => <div key={label} className="space-y-1 py-3 break-all"><dt className="text-sm font-medium">{cellLabels[label] ?? label}</dt><dd className="font-mono text-xs text-muted-fg">Data {cell.dataset.id}<br/>Hash {cell.dataset.content_hash}<br/>Definition {cell.definition.id}<br/>SQL hash {cell.definition.sql_hash}</dd></div>)}
      </dl>
    </details>
    <div className="flex flex-wrap gap-3 items-center border-t border-border pt-4">
      <Link className="text-sm underline" href={`/decision-receipts?receipt=${encodeURIComponent(receipt.id)}`}>Open full saved receipt</Link>
      <Button size="sm" variant="outline" onClick={exportReceipt} disabled={!verified || checking}>Export verified receipt JSON</Button>
    </div>
    <p className="text-xs text-muted-fg">This URL reopens the persisted replay and receipt for authorized workspace members. The business-scope confirmation is local, not a persisted reviewer approval. Availability is checked again on reopen; no approval workflow is implied.</p>
  </div>;
}
