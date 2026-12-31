"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  Loader2,
  Play,
  SkipForward,
  XCircle,
} from "lucide-react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { executeInvestigation, getInvestigation, type TaskRead } from "@/lib/api";
import { consumeEventStream } from "@/lib/streaming";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatDate } from "@/lib/utils";
import { ReviewMemo } from "@/components/investigations/ReviewMemo";

function TaskStatusIcon({ status }: { status: TaskRead["status"] }) {
  switch (status) {
    case "completed":
      return <CheckCircle2 className="h-4 w-4 text-emerald-400" />;
    case "running":
      return <Loader2 className="h-4 w-4 animate-spin text-blue-400" />;
    case "failed":
      return <XCircle className="h-4 w-4 text-red-400" />;
    case "skipped":
      return <SkipForward className="h-4 w-4 text-amber-400" />;
    default:
      return <Clock className="h-4 w-4 text-muted-fg" />;
  }
}

export default function InvestigationDetailPage() {
  const params = useParams<{ id: string }>();
  const investigationId = params?.id;
  const queryClient = useQueryClient();
  const { getToken, isLoaded, userId } = useAuth();
  const [isExecuting, setIsExecuting] = useState(false);
  const [execError, setExecError] = useState<string | null>(null);

  const detail = useQuery({
    queryKey: ["investigation", userId, investigationId],
    queryFn: async () => getInvestigation(String(investigationId), await getToken()),
    enabled: isLoaded && Boolean(userId) && Boolean(investigationId),
    retry: false,
    refetchOnWindowFocus:true,
  });

  const handleExecute = async () => {
    if (!investigationId || isExecuting) return;
    setIsExecuting(true);
    setExecError(null);
    try {
      const token = await getToken();
      const response = await executeInvestigation(investigationId, token);
      await consumeEventStream(response, (event) => {
        if (event.type === "investigation.task_started" || event.type === "investigation.task_completed") {
          void queryClient.invalidateQueries({ queryKey: ["investigation", userId, investigationId] });
        }
      });
      await queryClient.invalidateQueries({ queryKey: ["investigation", userId, investigationId] });
      await queryClient.invalidateQueries({ queryKey: ["investigations"] });
    } catch (err) {
      setExecError(err instanceof Error ? err.message : "Execution failed.");
    } finally {
      setIsExecuting(false);
    }
  };

  const inv = isLoaded && userId && detail.isSuccess && !detail.isFetching ? detail.data : undefined;
  const plannedTasks = inv?.plan?.tasks ?? [];
  const executedTasks = inv?.tasks ?? [];
  const reportInsights = Array.isArray(inv?.report?.insights) ? (inv.report.insights as string[]) : [];
  const reportWarnings = Array.isArray(inv?.report?.warnings) ? (inv.report.warnings as string[]) : [];

  return (
    <div className="space-y-6 px-4 py-6 md:px-6 lg:px-8">
      <div className="flex items-center justify-between gap-4">
        <Link
          href="/investigations"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-fg hover:text-fg"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to investigations
        </Link>
      </div>

      {detail.isLoading && (
        <Card>
          <CardContent className="py-8 text-sm text-muted-fg">Loading investigation...</CardContent>
        </Card>
      )}

      {detail.error && (
        <Card>
          <CardContent className="py-8 text-sm text-red-400">
            Unable to load investigation details.
          </CardContent>
        </Card>
      )}

      {inv && (
        <>
          <Card>
            <CardHeader className="border-b border-border">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge className="border-accent/20 bg-accent/10 text-accent">{inv.status}</Badge>
                    <Badge className="border-border bg-panel-secondary text-fg-secondary">{inv.operating_mode}</Badge>
                    <span className="text-xs text-muted-fg">Created {formatDate(inv.created_at)}</span>
                  </div>
                  <CardTitle className="text-2xl">{inv.title}</CardTitle>
                  <CardDescription className="text-sm text-fg/75">{inv.question}</CardDescription>
                </div>
                {inv.status === "planned" && (
                  <Button onClick={handleExecute} disabled={isExecuting}>
                    {isExecuting ? (
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    ) : (
                      <Play className="mr-2 h-4 w-4" />
                    )}
                    {isExecuting ? "Executing DAG..." : "Execute investigation"}
                  </Button>
                )}
              </div>
              {execError && (
                <p className="mt-3 text-xs text-red-400">{execError}</p>
              )}
            </CardHeader>
          </Card>

          {inv.report?.kind === "metric_replay_investigation" && userId && ["completed","partial"].includes(inv.status) && <ReviewMemo key={userId+":"+inv.id} investigation={inv} ownerId={userId} getToken={getToken}/>}

          {/* Task DAG */}
          <Card>
            <CardHeader>
              <CardTitle>Execution Plan &amp; Task DAG</CardTitle>
              <CardDescription>
                Bounded capability tasks scheduled deterministically ({executedTasks.length || plannedTasks.length} tasks).
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {executedTasks.length > 0
                ? executedTasks.map((task) => (
                    <div
                      key={task.id}
                      className="rounded-[6px] border border-border bg-white/[0.02] p-4 space-y-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2.5">
                          <TaskStatusIcon status={task.status} />
                          <span className="text-sm font-medium text-fg">{task.title}</span>
                          <span className="rounded bg-panel-secondary px-2 py-0.5 font-mono text-[11px] text-fg/70">
                            {task.capability_id}
                          </span>
                        </div>
                        <span className="text-xs text-muted-fg">
                          {task.status} · {task.duration_ms} ms
                        </span>
                      </div>
                      {task.depends_on.length > 0 && (
                        <p className="text-[11px] text-muted-fg">
                          Depends on: {task.depends_on.join(", ")}
                        </p>
                      )}
                      {typeof task.output?.insight === "string" && (
                        <p className="text-xs leading-relaxed text-fg-secondary">{task.output.insight}</p>
                      )}
                    </div>
                  ))
                : plannedTasks.map((pt) => (
                    <div
                      key={pt.task_key}
                      className="flex items-center justify-between rounded-[6px] border border-border bg-white/[0.02] p-4"
                    >
                      <div className="flex items-center gap-2.5">
                        <Clock className="h-4 w-4 text-muted-fg" />
                        <span className="text-sm font-medium text-fg">{pt.title}</span>
                        <span className="rounded bg-panel-secondary px-2 py-0.5 font-mono text-[11px] text-fg/70">
                          {pt.capability_id}
                        </span>
                      </div>
                      <span className="text-xs text-muted-fg">planned</span>
                    </div>
                  ))}
            </CardContent>
          </Card>

          {/* Final Report */}
          {inv.report && (
            <Card>
              <CardHeader>
                <CardTitle>Evidence-Cited Report</CardTitle>
                <CardDescription>
                  Completed {String(inv.report.tasks_completed ?? 0)} task(s) · Failed{" "}
                  {String(inv.report.tasks_failed ?? 0)} task(s)
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {inv.report.kind === "metric_replay_investigation" && <div className="space-y-3">
                  <p className="text-xs text-muted-fg break-all">Receipt digest: {String(inv.report.receipt_integrity_sha256??"")}</p>
                  <div className="flex flex-wrap gap-3"><Link className="ledger-quiet" href={`/replay?replay=${encodeURIComponent(String(inv.report.replay_id))}`}>Open exact replay</Link><Link className="ledger-quiet" href={`/decision-receipts?receipt=${encodeURIComponent(String(inv.report.receipt_id))}`}>Open verified receipt</Link><Link className="ledger-quiet" href="/observations">Daily metric workspace</Link></div>
                  <details className="border border-border rounded p-3"><summary className="cursor-pointer text-sm">Inspect retained evidence and exact findings</summary><pre className="whitespace-pre-wrap break-all text-xs mt-2 text-fg-secondary">{JSON.stringify({findings:inv.report.findings,stages:inv.report.stages,hypotheses:inv.report.hypotheses,ai:inv.report.ai},null,2)}</pre></details>
                </div>}
                {reportInsights.length > 0 && (
                  <div className="space-y-2">
                    <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-fg">Findings</h4>
                    <ul className="space-y-2">
                      {reportInsights.map((line, i) => (
                        <li
                          key={i}
                          className="rounded-lg border border-border bg-white/[0.02] p-3 text-sm text-fg/85"
                        >
                          {line}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {reportWarnings.length > 0 && (
                  <div className="rounded-lg border border-amber-500/25 bg-amber-500/10 p-3 space-y-1">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-300">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      Warnings
                    </div>
                    {reportWarnings.map((w, i) => (
                      <p key={i} className="text-xs text-amber-200/90">
                        {w}
                      </p>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}


