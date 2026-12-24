"use client";

import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { createMetricPair, type MetricPairInput, type MetricPairResult, type ReplayOptions } from "@/lib/api";

type Draft = Omit<MetricPairInput, "workspace_id" | "currency"> & { currency: string };
const initial: Draft = {
  source_id: "", name: "", unit: "", currency: "", grain: "",
  window_start: "", window_end: "", timezone_name: "UTC",
  original_sql: "", revised_sql: "",
};
const fieldStyle = "min-h-10 w-full rounded-[4px] border border-border bg-panel-secondary px-3 py-2 text-sm text-fg focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

export function MetricPairSetup({ workspaceId, options, getToken, onCreated }: {
  workspaceId: string;
  options: ReplayOptions;
  getToken: () => Promise<string | null>;
  onCreated: (result: MetricPairResult) => void;
}) {
  const sources = useMemo(() => Array.from(new Map(options.dataset_versions.map((version) => [version.source_id, version.source_name])).entries()), [options.dataset_versions]);
  const [draft, setDraft] = useState<Draft>(initial);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const update = (key: keyof Draft, value: string) => setDraft((old) => ({ ...old, [key]: value }));
  const field = (key: keyof Draft, label: string, placeholder: string, maxLength: number, required = true) => (
    <label className="grid min-w-0 gap-1 text-xs font-medium text-fg-secondary">
      {label}
      <input className={fieldStyle} value={draft[key]} onChange={(event) => update(key, event.target.value)}
        placeholder={placeholder} maxLength={maxLength} required={required} disabled={pending} />
    </label>
  );

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setPending(true); setNotice(null); setError(null);
    try {
      const result = await createMetricPair({
        ...draft, workspace_id: workspaceId, currency: draft.currency.trim() || undefined,
      }, await getToken());
      setNotice("Both definition versions are registered. Nothing has executed. Choose the two captured snapshots to replay.");
      setDraft(initial);
      onCreated(result);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Metric pair could not be registered.");
    } finally { setPending(false); }
  }

  return (
    <details id="create-metric-pair" open={!options.metric_definitions.length || Boolean(notice || error)}
      className="rounded-[6px] border border-border bg-panel px-4 py-3 sm:px-5">
      <summary className="cursor-pointer text-sm font-semibold text-fg focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-accent">Define an original and revised metric</summary>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-fg">Register immutable, read-only SQL definitions for one authorized source. Both versions share the declared grain, unit and window. Saving validates the SQL; it does not query your data.</p>
      {!sources.length ? (
        <p className="mt-4 text-sm text-muted-fg">Capture an initial historical version first. <a className="font-medium text-accent underline" href="/sources">Open data sources →</a></p>
      ) : (
        <form onSubmit={save} className="mt-4 space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="grid min-w-0 gap-1 text-xs font-medium text-fg-secondary">Captured data source
              <select className={fieldStyle} value={draft.source_id} onChange={(event) => update("source_id",event.target.value)} required disabled={pending}>
                <option value="">Choose a source</option>
                {sources.map(([id,name])=><option key={id} value={id}>{name}</option>)}
              </select>
            </label>
            {field("name","Metric name","January revenue comparison",255)}
            {field("unit","Unit","INR or count",64)}
            {field("currency","Currency (optional)","INR",3,false)}
          </div>
          {field("grain","Grain","One order per row",255)}
          <fieldset className="grid gap-3 sm:grid-cols-3">
            <legend className="mb-2 text-xs font-medium text-fg-secondary">Shared observation window (end exclusive)</legend>
            {field("window_start","Start · ISO 8601 offset","2026-12-31T18:30:00Z",64)}
            {field("window_end","End · ISO 8601 offset","2027-01-31T18:30:00Z",64)}
            {field("timezone_name","Time zone · IANA","Asia/Kolkata",64)}
          </fieldset>
          <p className="text-xs leading-5 text-muted-fg">Use captured table basenames for PostgreSQL sources; imported files use <code>source_data</code>. The recorded window is a comparison contract, not an automatic SQL filter.</p>
          <div className="grid gap-3 md:grid-cols-2">
            <label className="grid min-w-0 gap-1 text-xs font-medium text-fg-secondary">Original read-only SQL
              <textarea className={fieldStyle+" min-h-28 font-mono"} value={draft.original_sql} onChange={(event)=>update("original_sql",event.target.value)} required maxLength={8000} disabled={pending} spellCheck={false} />
            </label>
            <label className="grid min-w-0 gap-1 text-xs font-medium text-fg-secondary">Revised read-only SQL
              <textarea className={fieldStyle+" min-h-28 font-mono"} value={draft.revised_sql} onChange={(event)=>update("revised_sql",event.target.value)} required maxLength={8000} disabled={pending} spellCheck={false} />
            </label>
          </div>
          <Button type="submit" disabled={pending} aria-busy={pending}>{pending ? "Registering definitions…" : "Register metric pair"}</Button>
          {notice && <p role="status" className="text-sm leading-6 text-success">{notice}</p>}
          {error && <p role="alert" className="text-sm leading-6 text-danger">{error}</p>}
        </form>
      )}
    </details>
  );
}
