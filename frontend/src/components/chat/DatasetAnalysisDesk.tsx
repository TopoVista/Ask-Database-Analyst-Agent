"use client";

import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, FileSearch, Loader2 } from "lucide-react";
import { analyzeDataset, listDatasets, type DatasetAnalysisResponse } from "@/lib/api";
import { DataTable } from "@/components/results/DataTable";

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

  return (
    <section aria-label="Dataset analysis" className="mt-4 rounded-[6px] border border-border bg-panel p-4">
      <div className="flex items-start gap-3"><FileSearch className="mt-0.5 h-4 w-4 shrink-0 text-accent" /><div><h2 className="text-sm font-semibold text-fg">Analyze an uploaded dataset</h2><p className="mt-1 text-[12.5px] leading-5 text-muted-fg">Choose a dataset you own. This runs only a bounded schema summary or validated group-by—no generated SQL, external writes, or causal claims.</p></div></div>
      <fieldset disabled={running || disabled} className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className="text-[12px] text-fg-secondary">Dataset<select value={datasetId} onChange={(e) => { setDatasetId(e.target.value); setGroupBy(""); setMeasure(""); setError(null); }} className="mt-1 block w-full rounded-[4px] border border-border bg-panel-secondary px-2.5 py-2 text-sm text-fg"><option value="">Select an uploaded dataset</option>{(datasets.data?.datasets ?? []).map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name} · {dataset.row_count} rows</option>)}</select></label>
        <label className="text-[12px] text-fg-secondary">Analysis<select value={operation} onChange={(e) => { setOperation(e.target.value as Operation); setError(null); }} className="mt-1 block w-full rounded-[4px] border border-border bg-panel-secondary px-2.5 py-2 text-sm text-fg"><option value="schema_summary">Inspect schema &amp; summary</option><option value="group_count">Count rows by column</option><option value="group_sum">Sum a measure by column</option></select></label>
        {operation !== "schema_summary" && <label className="text-[12px] text-fg-secondary">Group by<select value={groupBy} onChange={(e) => setGroupBy(e.target.value)} className="mt-1 block w-full rounded-[4px] border border-border bg-panel-secondary px-2.5 py-2 text-sm text-fg"><option value="">Choose column</option>{names.map((name) => <option key={name}>{name}</option>)}</select></label>}
        {operation === "group_sum" && <label className="text-[12px] text-fg-secondary">Measure<select value={measure} onChange={(e) => setMeasure(e.target.value)} className="mt-1 block w-full rounded-[4px] border border-border bg-panel-secondary px-2.5 py-2 text-sm text-fg"><option value="">Choose measure</option>{names.map((name) => <option key={name}>{name}</option>)}</select></label>}
      </fieldset>
      {datasets.isLoading && <p role="status" className="mt-2 text-xs text-muted-fg">Loading your datasets…</p>}
      {datasets.isError && <p role="alert" className="mt-2 text-xs text-danger">Could not load your datasets. <button type="button" onClick={() => datasets.refetch()} className="underline">Retry</button></p>}
      {datasets.isSuccess && !datasets.data.datasets.length && <p className="mt-2 text-xs text-muted-fg">No datasets are registered. Upload one in Datasets first.</p>}
      <div className="mt-4 flex items-center gap-3"><button type="button" disabled={running || disabled || !selected} onClick={run} className="inline-flex items-center gap-2 rounded-[4px] bg-accent px-3 py-2 text-sm font-medium text-[#181916] disabled:cursor-not-allowed disabled:opacity-50">{running ? <Loader2 className="h-4 w-4 animate-spin" /> : <BarChart3 className="h-4 w-4" />}{running ? "Running bounded analysis…" : "Run analysis"}</button>{error && <p role="alert" className="text-[12px] text-danger">{error}</p>}</div>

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
  return <div className="mt-3 space-y-2">
    <DataTable rows={displayRows} columns={result.columns} />
    <p className="font-mono text-[11px] leading-5 text-muted-fg">
      Evidence: {String(result.evidence.input_rows)} {result.operation === "schema_summary" ? "registered rows (schema only)" : "input rows"} · {result.row_count} of {String(total)} results · limit {String(result.evidence.result_limit)}.
      {result.evidence.results_truncated === true && " Showing only the first bounded results; not the full group distribution."}
      {invalid > 0 && ` ${invalid} invalid or missing measure values excluded.`}
      {result.operation !== "schema_summary" && " A dash denotes a missing group value."}
    </p>
  </div>;
}
