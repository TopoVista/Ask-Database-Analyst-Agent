"use client";

import Link from "next/link";
import { ArrowRight, CheckCircle2, CircleAlert, CircleDashed, ShieldCheck } from "lucide-react";
import type { ChatCapabilityRoute } from "@/hooks/useStreamingQuery";

const DESTINATIONS: Record<string, string> = {
  historical_replay: "/replay",
  dataset_diff: "/dataset-diff",
  sql_regression: "/sql-regression",
  join_audit: "/join-audit",
  metric_contracts: "/contracts",
  shadow_execution: "/shadow-runs",
  lineage: "/lineage",
  incidents: "/incidents",
  decision_receipts: "/decision-receipts",
  simulation: "/simulation",
  specialists: "/specialists",
};

function actionLabel(route: ChatCapabilityRoute): string {
  if (route.status === "needs_connection") return "Connect data";
  if (route.status === "needs_historical_evidence" || route.status === "needs_evidence_selection") return "Review evidence";
  if (route.status === "needs_confirmation") return "Review action";
  return "Open workspace";
}

function routeStatus(route: ChatCapabilityRoute) {
  if (route.status === "ready_for_confirmation") return { label: "Ready to review", Icon: CheckCircle2, className: "text-success" };
  if (route.status === "needs_confirmation") return { label: "Approval needed", Icon: CircleAlert, className: "text-warning" };
  if (route.status === "needs_connection") return { label: "Data connection needed", Icon: CircleDashed, className: "text-muted-fg" };
  return { label: "Evidence selection needed", Icon: CircleDashed, className: "text-muted-fg" };
}

export function CapabilityRoutePanel({ routes }: { routes: ChatCapabilityRoute[] }) {
  const actionable = routes.filter((route) => route.capability_id !== "sql_investigation" && DESTINATIONS[route.capability_id]);
  if (!actionable.length) return null;

  return (
    <section aria-labelledby="capability-routes-title" className="rounded-[6px] border border-border bg-panel">
      <div className="flex items-start gap-3 border-b border-border px-4 py-3">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-info" aria-hidden="true" />
        <div>
          <h2 id="capability-routes-title" className="text-sm font-semibold text-fg">Evidence-aware next actions</h2>
          <p className="mt-0.5 text-xs leading-5 text-muted-fg">
            MetricTrace selected these capabilities from your question. It will not guess missing evidence or make changes from chat.
          </p>
        </div>
      </div>
      <ul className="divide-y divide-border" role="list">
        {actionable.map((route) => (
          <li key={route.capability_id} className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              {(() => {
                const status = routeStatus(route);
                const Icon = status.Icon;
                return <div className="flex flex-wrap items-center gap-x-2 gap-y-1"><p className="text-sm font-medium text-fg">{route.title}</p><span className={`inline-flex items-center gap-1 text-[11px] ${status.className}`}><Icon className="h-3.5 w-3.5" aria-hidden="true" />{status.label}</span></div>;
              })()}
              <p className="mt-0.5 text-xs leading-5 text-fg-secondary">{route.reason}</p>
            </div>
            <Link
              href={DESTINATIONS[route.capability_id]}
              className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-[4px] border border-border bg-panel-secondary px-2.5 py-1.5 text-xs font-medium text-fg transition-colors hover:border-border-strong hover:bg-panel sm:self-auto"
            >
              {actionLabel(route)}
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
