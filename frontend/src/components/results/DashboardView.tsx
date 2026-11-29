"use client";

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

/* ─── Panel colors (cycle through) ─────────────────────────────── */
const PANEL_ACCENTS = [
  { bar: "from-accent/60 via-accent/30 to-transparent", val: "metric-value-accent" },
  { bar: "from-blue/60 via-blue/30 to-transparent",     val: "metric-value-blue"   },
  { bar: "from-purple/60 via-purple/30 to-transparent", val: "text-purple"         },
  { bar: "from-success/60 via-success/30 to-transparent",val: "text-success"       },
];

/* ─── Component ────────────────────────────────────────────────── */

export function DashboardView({ dashboard }: { dashboard: DashboardResult }) {
  if (!dashboard.panels.length) return null;

  return (
    <div className="overflow-hidden rounded-2xl border border-white/8 bg-[rgba(14,19,36,0.92)] shadow-card backdrop-blur-xl">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-white/8 px-6 py-5">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-accent/25 bg-accent/10">
            <LayoutDashboard className="h-4 w-4 text-accent" />
          </div>
          <div>
            <h3 className="text-base font-semibold text-fg">{dashboard.title}</h3>
            <p className="text-sm text-muted-fg">
              {dashboard.panel_count} evidence-backed panels from this analysis
            </p>
          </div>
        </div>
      </div>

      {/* Panel grid */}
      <div className="grid gap-4 p-5 xl:grid-cols-2">
        {dashboard.panels.map((panel, index) => {
          const accent = PANEL_ACCENTS[index % PANEL_ACCENTS.length];
          const headline = extractHeadlineValue(panel.preview_rows);
          const isMetricPanel =
            panel.preview_rows.length === 1 &&
            Object.keys(panel.preview_rows[0] ?? {}).length === 1;

          return (
            <div
              key={panel.id}
              className="relative overflow-hidden rounded-2xl border border-white/8 bg-[rgba(10,14,26,0.9)]"
            >
              {/* Top gradient bar */}
              <div className={cn("h-0.5 bg-gradient-to-r", accent.bar)} />

              {isMetricPanel && headline ? (
                /* ── Metric card layout ── */
                <div className="p-5">
                  <p className="text-[10px] uppercase tracking-[0.24em] text-muted-fg">
                    {panel.title}
                  </p>
                  <div className="mt-3 flex items-end justify-between">
                    <p className={cn("text-5xl font-semibold tracking-tight", accent.val)}>
                      {typeof headline.value === "number"
                        ? headline.value.toLocaleString()
                        : String(headline.value ?? "—")}
                    </p>
                    <TrendIcon value={headline.value} />
                  </div>
                  {panel.narrative && (
                    <p className="mt-3 text-sm leading-6 text-fg/58">{panel.narrative}</p>
                  )}
                </div>
              ) : (
                /* ── Chart layout ── */
                <div className="p-4">
                  <div className="mb-3 flex items-center justify-between">
                    <p className="text-sm font-medium text-fg">{panel.title}</p>
                  </div>
                  <ChartRenderer
                    rows={panel.preview_rows}
                    chartSpec={panel.chart_spec ?? null}
                  />
                  {panel.narrative && (
                    <p className="mt-3 text-sm leading-6 text-fg/58">{panel.narrative}</p>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
