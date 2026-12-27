"use client";

import { AlertTriangle, CheckCircle2, Info, Code2, Table2, BarChart3 } from "lucide-react";
import type { QueryResult } from "@/types/agent";
import { DataTable } from "./DataTable";
import { ChartRenderer } from "./ChartRenderer";
import { DashboardView } from "./DashboardView";
import type { DashboardResult } from "@/types/agent";
import { cn } from "@/lib/utils";

/* ─── Status badge ─────────────────────────────────────────────── */
function StatusRow({ result, fallbackLabel }: { result: QueryResult; fallbackLabel: string }) {
  if (!result.success) {
    return (
      <div className="flex items-start gap-2.5 rounded-[6px] border border-danger/20 bg-danger/8 px-4 py-3">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
        <div>
          <p className="text-sm font-medium text-danger/90">Query step failed</p>
          <p className="mt-0.5 text-xs leading-5 text-danger/70">{sanitizeError(result.error)}</p>
        </div>
      </div>
    );
  }
  if (!result.rows.length) {
    return (
      <div className="flex items-center gap-2.5 rounded-[6px] border border-border bg-panel px-4 py-3">
        <Info className="h-4 w-4 shrink-0 text-muted-fg" />
        <span className="text-sm text-muted-fg">No rows returned — query ran successfully.</span>
      </div>
    );
  }
  return (
    <div className="flex items-center gap-2.5 rounded-[6px] border border-success/20 bg-success/8 px-4 py-3">
      <CheckCircle2 className="h-4 w-4 shrink-0 text-success" />
      <span className="text-sm text-success/90">{fallbackLabel}</span>
    </div>
  );
}

/* ─── SQL block ────────────────────────────────────────────────── */
function SqlBlock({ sql }: { sql: string }) {
  return (
    <div className="rounded-[6px] border border-border bg-panel">
      <div className="flex items-center gap-2 border-b border-border px-4 py-2.5">
        <Code2 className="h-3.5 w-3.5 text-fg-secondary" />
        <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-fg">SQL used</span>
      </div>
      <pre className="overflow-x-auto px-4 py-3 font-mono text-[11.5px] leading-6 text-fg-secondary [scrollbar-width:thin]">
        {sql}
      </pre>
    </div>
  );
}

/* ─── Section header ───────────────────────────────────────────── */
function SectionHeader({ title, description, badge }: { title: string; description: string; badge?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-6 py-5">
      <div>
        <div className="flex items-center gap-2">
          <h3 className="text-base font-semibold text-fg">{title}</h3>
          {badge}
        </div>
        <p className="mt-1 text-sm text-muted-fg">{description}</p>
      </div>
    </div>
  );
}

/* ─── Main ─────────────────────────────────────────────────────── */
export function ResultsPanel({
  results,
  dashboard,
}: {
  results: QueryResult[];
  dashboard?: DashboardResult | null;
}) {
  if (!results.length) return null;

  const first =
    results.find((r) => r.success && r.rows.length > 0) ?? results[0];
  const rowCount = first.rowCount ?? first.rows.length;
  const rowLabel = `${rowCount} ${rowCount === 1 ? "row" : "rows"} returned`;

  return (
    <div className="max-w-4xl space-y-4">

      {/* Primary result */}
      <div className="overflow-hidden rounded-[6px] border border-border bg-panel">
        <SectionHeader
          title="Analysis results"
          description="Data-backed results from this investigation."
          badge={
            <span className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[10px] font-medium uppercase tracking-[0.18em]",
              first.success
                ? "border-success/25 bg-success/10 text-success"
                : "border-danger/25 bg-danger/10 text-danger"
            )}>
              <span className={cn("h-1.5 w-1.5 rounded-full", first.success ? "bg-success" : "bg-danger")} />
              {first.success ? (first.rows.length ? "Data returned" : "No rows") : "Unavailable"}
            </span>
          }
        />

        <div className="p-5 space-y-4">
          {first.success && first.rows.length > 0 && (
            <ChartRenderer rows={first.rows} chartSpec={first.chartSpec} />
          )}
          <StatusRow result={first} fallbackLabel={rowLabel} />
          <details className="rounded-[6px] border border-border px-4 py-3">
            <summary className="cursor-pointer text-sm font-medium text-fg-secondary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">View data and SQL evidence</summary>
            <div className="mt-3 space-y-4">
              {first.sql && <SqlBlock sql={first.sql} />}
              {first.success && first.rows.length > 0 && (
                <div>
                  <div className="mb-2 flex items-center gap-2">
                    <Table2 className="h-3.5 w-3.5 text-muted-fg" />
                    <span className="text-xs text-muted-fg">Returned rows</span>
                  </div>
                  <DataTable rows={first.rows} columns={first.columns} />
                </div>
              )}
            </div>
          </details>
        </div>
      </div>

      {/* Secondary results */}
      {results.filter((result) => result !== first).map((result) => {
        const rc = result.rowCount ?? result.rows.length;
        const rl = `${rc} ${rc === 1 ? "row" : "rows"} returned`;
        return (
          <div key={result.taskId} className="overflow-hidden rounded-[6px] border border-border bg-panel">
            <div className="border-b border-border px-6 py-4">
              <div className="flex items-center gap-2">
                <BarChart3 className="h-4 w-4 text-muted-fg" />
                <h3 className="text-sm font-semibold text-fg">{result.taskDescription}</h3>
              </div>
            </div>
            <div className="space-y-3 p-5">
              {result.success && result.rows.length > 0 && <ChartRenderer rows={result.rows} chartSpec={result.chartSpec} />}
              <StatusRow result={result} fallbackLabel={rl} />
              <details className="rounded-[6px] border border-border px-4 py-3">
                <summary className="cursor-pointer text-sm font-medium text-fg-secondary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">View data and SQL evidence</summary>
                <div className="mt-3 space-y-3">
                  {result.sql && <SqlBlock sql={result.sql} />}
                  {result.success && result.rows.length > 0 && <DataTable rows={result.rows} columns={result.columns} />}
                </div>
              </details>
            </div>
          </div>
        );
      })}

      {dashboard && results.some(r => r.success && r.rows.length > 0) ? <DashboardView dashboard={dashboard} /> : null}
    </div>
  );
}

function sanitizeError(error: string | null | undefined) {
  if (!error) return "The database query did not complete successfully.";
  const compact = error.replace(/\s+/g, " ").trim();
  const low = compact.toLowerCase();
  if (low.includes("does not exist"))  return "The generated SQL referenced a table or column that does not exist in this schema.";
  if (low.includes("syntax error"))    return "The generated SQL had a syntax problem and could not be executed.";
  if (low.includes("permission denied")) return "The connected user does not have permission to run this query.";
  return compact.length > 220 ? `${compact.slice(0, 217)}…` : compact;
}
