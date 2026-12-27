"use client";

import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, ChevronDown, FileSearch, Loader2, Table2 } from "lucide-react";
import { analyzeDataset, listDatasets, type DatasetAnalysisResponse } from "@/lib/api";
import { DataTable } from "@/components/results/DataTable";
import { Button } from "@/components/ui/button";

type Operation = "schema_summary" | "group_count" | "group_sum";

export function DatasetAnalysisDesk({
  getToken,
  ownerId,
  isScopeCurrent,
  disabled,
  onBusyChange,
  onTranscript,
}: {
  getToken: () => Promise<string | null | undefined>;
  ownerId: string;
  isScopeCurrent: () => boolean;
  disabled?: boolean;
  onBusyChange: (busy: boolean) => void;
  onTranscript: (question: string, answer: string, result: DatasetAnalysisResponse) => void;
}) {
  const mounted = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; onBusyChange(false); };
  }, [onBusyChange]);
  const active = () => mounted.current && isScopeCurrent();
  const datasets = useQuery({
    queryKey: ["datasets", "analysis", ownerId],
    queryFn: async () => {
      const token = await getToken();
      if (!active()) throw new Error("Account changed.");
      const response = await listDatasets(token);
      if (!active()) throw new Error("Account changed.");
      if (!Array.isArray(response?.datasets)) throw new Error("The dataset list returned an unexpected format.");
      return response;
    },
    retry: false,
  });
  const [datasetId, setDatasetId] = useState("");
  const [operation, setOperation] = useState<Operation>("schema_summary");
  const [groupBy, setGroupBy] = useState("");
  const [measure, setMeasure] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const selected = useMemo(() => (datasets.data?.datasets ?? []).find((dataset) => dataset.id === datasetId), [datasets.data, datasetId]);
  const columns = Array.isArray(selected?.descriptor?.columns) ? selected.descriptor.columns as Array<{ name?: string }> : [];
  const names = columns.map((column) => column.name).filter((name): name is string => Boolean(name));

  const run = async () => {
    if (!active() || running || disabled) return;
    if (!selected) { setError("Choose one of your uploaded datasets first."); return; }
    if (operation !== "schema_summary" && !groupBy) { setError("Choose a group-by column from the registered schema."); return; }
    if (operation === "group_sum" && !measure) { setError("Choose a numeric measure column."); return; }
    setRunning(true); onBusyChange(true); setError(null);
    try {
      const token = await getToken();
      if (!active()) return;
      const response = await analyzeDataset(selected.id, { operation, group_by: groupBy || undefined, measure: measure || undefined }, token);
      if (!active()) return;
      if (response.dataset_id !== selected.id || response.operation !== operation) throw new Error("Analysis response does not match the requested dataset and operation.");
      const label = operation === "schema_summary" ? "schema and summary" : operation === "group_count" ? `row counts by ${groupBy}` : `sum of ${measure} by ${groupBy}`;
      onTranscript(`Analyze ${selected.name}: ${label}.`, `Returned ${response.row_count} bounded result row${response.row_count === 1 ? "" : "s"} from the explicitly selected dataset. Evidence and input limits are shown below.`, response);
    } catch (caught) { if (active()) setError(caught instanceof Error ? caught.message : "Dataset analysis failed."); }
    finally { if (active()) { setRunning(false); onBusyChange(false); } }
  };

  const selectClass = "mt-1 block h-10 w-full min-w-0 rounded-[4px] border border-border bg-panel-secondary px-2.5 text-sm text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent motion-reduce:transition-none disabled:opacity-60";
  const status = running ? "Reading the registered dataset. Results will appear in this conversation."
    : disabled ? "Wait for the active investigation to finish."
    : !selected ? "Choose a dataset to begin."
    : operation !== "schema_summary" && !groupBy ? "Choose a group-by column."
    : operation === "group_sum" && !measure ? "Choose the measure to sum."
    : "Ready to run against the selected dataset.";

  return (
    <section aria-label="Dataset analysis" className="mt-4 min-w-0 rounded-[6px] border border-border bg-panel p-4">
      <div className="flex items-start gap-3">
        <FileSearch aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-fg">Analyze an uploaded dataset</h2>
          <p className="mt-1 text-[12.5px] leading-5 text-muted-fg">Choose a dataset you own. This runs only a bounded schema summary or validated group-by—no generated SQL, external writes, or causal claims.</p>
        </div>
      </div>
      <fieldset disabled={running || disabled} aria-busy={running} className="mt-4 grid min-w-0 gap-3 sm:grid-cols-2">
        <legend className="sr-only">Choose analysis inputs</legend>
        <label className="min-w-0 text-xs text-fg-secondary">Dataset
          <select aria-label="Dataset" value={datasetId} onChange={(e) => { setDatasetId(e.target.value); setGroupBy(""); setMeasure(""); setError(null); }} className={selectClass}>
            <option value="">Select an uploaded dataset</option>
            {(datasets.data?.datasets ?? []).map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name} · {dataset.row_count} rows</option>)}
          </select>
        </label>
        <label className="min-w-0 text-xs text-fg-secondary">Analysis
          <select aria-label="Analysis" value={operation} onChange={(e) => { setOperation(e.target.value as Operation); setError(null); }} className={selectClass}>
            <option value="schema_summary">Inspect schema &amp; summary</option>
            <option value="group_count">Count rows by column</option>
            <option value="group_sum">Sum a measure by column</option>
          </select>
        </label>
        {operation !== "schema_summary" && <label className="min-w-0 text-xs text-fg-secondary">Group by
          <select aria-label="Group by" value={groupBy} onChange={(e) => setGroupBy(e.target.value)} className={selectClass}>
            <option value="">Choose column</option>{names.map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>}
        {operation === "group_sum" && <label className="min-w-0 text-xs text-fg-secondary">Measure
          <select aria-label="Measure" value={measure} onChange={(e) => setMeasure(e.target.value)} className={selectClass}>
            <option value="">Choose measure</option>{names.map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>}
      </fieldset>
      <div className="mt-4 border-t border-border pt-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:gap-3">
          <Button size="lg" variant={running ? "secondary" : "default"} disabled={running || disabled || !selected} onClick={run} className={`w-full shrink-0 sm:w-48 motion-reduce:transition-none ${running ? "disabled:!opacity-100" : ""}`}>
            {running ? <Loader2 aria-hidden="true" className="h-4 w-4 motion-safe:animate-spin" /> : <BarChart3 aria-hidden="true" className="h-4 w-4" />}
            {running ? "Running analysis…" : "Run analysis"}
          </Button>
          <div className="flex min-w-0 min-h-10 flex-1 items-center text-xs leading-5">
            {error ? <p role="alert" className="break-words text-danger">{error}</p>
              : datasets.isError ? <p role="alert" className="text-danger">Could not load your datasets. <button type="button" onClick={() => datasets.refetch()} className="underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">Retry</button></p>
              : <p role="status" aria-live="polite" className="text-muted-fg">
                {datasets.isLoading ? "Loading your datasets…"
                  : datasets.isSuccess && (datasets.data?.datasets ?? []).length === 0 ? "No datasets are registered. Upload one in Datasets first."
                  : status}
              </p>}
          </div>
        </div>
      </div>
    </section>
  );
}


export function DatasetAnalysisEvidence({result}: {result: DatasetAnalysisResponse}) {
  const total = result.evidence.groups_total ?? result.evidence.columns_total ?? result.row_count;
  const invalid = Number(result.evidence.excluded_non_numeric_or_missing_measure_values ?? 0);
  // Preserve the server's finite numeric representation; the generic table's
  // locale formatter otherwise rounds fractional values to three decimals.
  const displayRows = result.rows.map(row => Object.fromEntries(Object.entries(row).map(
    ([key, value]) => [key, typeof value === "number" ? String(value) : value]
  )));
  const [expanded, setExpanded] = useState(true);
  const tableRef = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const table = tableRef.current;
    if (!expanded || !table || typeof table.animate !== "function" ||
        typeof window.matchMedia !== "function" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    // One local arrival acknowledgement; no layout animation or hidden default.
    const animation = table.animate([{opacity: 0.78}, {opacity: 1}], {
      duration: 180, easing: "cubic-bezier(0.16, 1, 0.3, 1)",
    });
    return () => animation.cancel();
  }, [expanded, result]);

  return <div className="mt-3 min-w-0 border-t border-border pt-3">
    <p className="text-xs leading-5 text-muted-fg">
      <span className="font-medium text-fg-secondary">Evidence: </span><span className="font-mono text-[11px]">{String(result.evidence.input_rows)} {result.operation === "schema_summary" ? "registered rows (schema only)" : "input rows"} · {result.row_count} of {String(total)} results · limit {String(result.evidence.result_limit)}.</span>
      {result.evidence.results_truncated === true && " Showing only the first bounded results; not the full group distribution."}
      {invalid > 0 && ` ${invalid} invalid or missing measure values excluded.`}
      {result.operation !== "schema_summary" && " A dash denotes a missing group value."}
    </p>
    <details open={expanded} onToggle={(event) => setExpanded(event.currentTarget.open)} className="mt-2 min-w-0 group">
      <summary className="flex min-h-10 cursor-pointer list-none items-center justify-between gap-2 rounded-[4px] px-1 text-xs font-medium text-fg hover:bg-panel-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent motion-safe:transition-colors motion-safe:duration-150 motion-reduce:transition-none [&::-webkit-details-marker]:hidden">
        <span className="flex min-w-0 items-center gap-2"><Table2 aria-hidden="true" className="h-4 w-4 shrink-0 text-accent" />{expanded ? "Hide result rows" : "Show result rows"}</span>
        <span className="flex shrink-0 items-center gap-2"><span className="font-mono text-[11px] text-muted-fg">{result.row_count} rows</span><ChevronDown aria-hidden="true" className="h-4 w-4 text-muted-fg group-open:rotate-180 motion-safe:transition-transform motion-safe:duration-150 motion-reduce:transition-none" /></span>
      </summary>
      <div ref={tableRef} className="mt-1 min-w-0">
        <DataTable rows={displayRows} columns={result.columns} />
      </div>
    </details>
  </div>;
}
