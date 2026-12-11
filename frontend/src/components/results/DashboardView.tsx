"use client";

import { useId } from "react";
import type { DashboardResult } from "@/types/agent";
import { ChartRenderer } from "./ChartRenderer";
import { LayoutDashboard, TrendingUp, TrendingDown, Minus } from "lucide-react";
import { cn } from "@/lib/utils";

/* ─── Helpers ──────────────────────────────────────────────────── */

function extractHeadlineValue(rows: Record<string, unknown>[]): { value: unknown; key: string } | null {
  if (!rows.length) return null;
  const first = rows[0];
  const keys = Object.keys(first);
  if (keys.length === 1) return { value: first[keys[0]], key: keys[0] };
  const numKey = keys.find((k) => typeof first[k] === "number");
  return numKey ? { value: first[numKey], key: numKey } : null;
}

function TrendIcon({ value }: { value: unknown }) {
  if (typeof value !== "number") return <Minus className="h-3.5 w-3.5 text-muted-fg" />;
  return value > 0
    ? <TrendingUp   className="h-3.5 w-3.5 text-success" />
    : <TrendingDown className="h-3.5 w-3.5 text-danger"  />;
}

function PanelNarrative({ text }: { text: string }) {
  return (
    <p className="mt-3 break-words text-sm leading-6 text-fg-secondary">
      {text.split(/(\*\*[^*]+\*\*)/).map((part, index) =>
        part.startsWith("**") && part.endsWith("**")
          ? <strong key={index} className="font-semibold text-fg">{part.slice(2, -2)}</strong>
          : part
      )}
    </p>
  );
}

/* ─── Panel colors (cycle through) ─────────────────────────────── */
const PANEL_ACCENTS = [
  { bar: "from-accent/60 via-accent/30 to-transparent", val: "metric-value-accent" },
  { bar: "from-blue/60 via-blue/30 to-transparent",     val: "metric-value-blue"   },
  { bar: "from-purple/60 via-purple/30 to-transparent", val: "text-purple"         },
  { bar: "from-success/60 via-success/30 to-transparent",val: "text-success"       },
];

/* ─── Component ────────────────────────────────────────────────── */

export function DashboardView({ dashboard }: { dashboard: DashboardResult }) {
  const titleId = useId();
  if (!dashboard.panels.length) return null;

  return (
    <section aria-labelledby={titleId} className="min-w-0 overflow-hidden rounded-[6px] border border-border bg-panel">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-border px-4 py-4 sm:px-6 sm:py-5">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[6px] border border-accent/25 bg-accent/10">
            <LayoutDashboard className="h-4 w-4 text-accent" />
          </div>
          <div className="min-w-0">
            <h3 id={titleId} className="break-words text-base font-semibold text-fg">{dashboard.title}</h3>
            <p className="text-sm text-muted-fg">
              {dashboard.panel_count} evidence-backed {dashboard.panel_count === 1 ? "panel" : "panels"} from this analysis
            </p>
          </div>
        </div>
      </div>

      {/* Panel grid */}
      <div
        className="grid gap-4 p-3 sm:p-5"
        style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 24rem), 1fr))" }}
      >
        {dashboard.panels.map((panel, index) => {
          const accent = PANEL_ACCENTS[index % PANEL_ACCENTS.length];
          const headline = extractHeadlineValue(panel.preview_rows);
          const isMetricPanel =
            panel.preview_rows.length === 1 &&
            Object.keys(panel.preview_rows[0] ?? {}).length === 1;

          return (
            <div
              key={panel.id}
              className="relative min-w-0 overflow-hidden rounded-[6px] border border-border bg-[rgba(10,14,26,0.9)]"
            >
              {/* Top gradient bar */}
              <div className={cn("h-0.5 bg-gradient-to-r", accent.bar)} />

              {isMetricPanel && headline ? (
                /* ── Metric card layout ── */
                <div className="p-5">
                  <p className="text-[10px] uppercase tracking-[0.24em] text-muted-fg">
                    {panel.title}
                  </p>
                  <div className="mt-3 flex items-end justify-between gap-3">
                    <p className={cn("min-w-0 break-words text-3xl font-semibold tracking-tight sm:text-5xl", accent.val)}>
                      {typeof headline.value === "number"
                        ? headline.value.toLocaleString()
                        : String(headline.value ?? "—")}
                    </p>
                    <TrendIcon value={headline.value} />
                  </div>
                  {panel.narrative && (
                    <PanelNarrative text={panel.narrative} />
                  )}
                </div>
              ) : (
                /* ── Chart layout ── */
                <div className="min-w-0 p-3 sm:p-4">
                  <div className="mb-3 flex items-center justify-between">
                    <p className="text-sm font-medium text-fg">{panel.title}</p>
                  </div>
                  <ChartRenderer
                    rows={panel.preview_rows}
                    chartSpec={panel.chart_spec ?? null}
                    showTitle={false}
                  />
                  {panel.narrative && (
                    <PanelNarrative text={panel.narrative} />
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
