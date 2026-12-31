"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Clock, FileSearch, Loader2, Play, Plus, ShieldAlert } from "lucide-react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { createInvestigation, listInvestigations, type InvestigationSummary } from "@/lib/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatDate } from "@/lib/utils";

function StatusBadge({ status }: { status: InvestigationSummary["status"] }) {
  const styles: Record<string, string> = {
    completed: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
    running: "border-blue-500/30 bg-blue-500/10 text-blue-300",
    partial: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    failed: "border-red-500/30 bg-red-500/10 text-red-300",
    planned: "border-border bg-panel-secondary text-fg-secondary",
  };
  return (
    <Badge className={styles[status] ?? styles.planned}>
      {status}
    </Badge>
  );
}

export default function InvestigationsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { getToken, isLoaded, userId } = useAuth();
  const [question, setQuestion] = useState("");
  const [operatingMode, setOperatingMode] = useState<"document_only" | "connected_database">("document_only");

  const investigations = useQuery({
    queryKey: ["investigations", userId],
    queryFn: async () => listInvestigations(await getToken()),
    enabled: isLoaded && Boolean(userId),
    retry: false,
    refetchOnWindowFocus:true,
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      const token = await getToken();
      return createInvestigation(
        {
          question: question.trim(),
          operating_mode: operatingMode,
          interaction_mode: "auto",
        },
        token,
      );
    },
    onSuccess: (created) => {
      setQuestion("");
      queryClient.invalidateQueries({ queryKey: ["investigations"] });
      router.push(`/investigations/${created.id}`);
    },
  });

  const items = isLoaded && userId && investigations.isSuccess && !investigations.isFetching ? investigations.data : [];
  const completedCount = items.filter((i) => i.status === "completed").length;

  return (
    <div className="space-y-6 px-4 py-6 md:px-6 lg:px-8">
      <Card>
        <CardHeader className="border-b border-border">
          <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
            <div className="max-w-2xl">
              <Badge className="border-accent/20 bg-accent/10 text-accent">Business Investigations</Badge>
              <CardTitle className="mt-4 text-3xl">
                Plan, execute, and verify multi-stage investigations
              </CardTitle>
              <CardDescription className="mt-3 text-base text-fg/72">
                Each investigation builds a bounded capability DAG from your question, document evidence, and connected sources, producing an evidence-cited report.
              </CardDescription>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-[6px] border border-border bg-panel-secondary px-4 py-3">
                <div className="flex items-center gap-2 text-xs text-muted-fg">
                  <FileSearch className="h-3.5 w-3.5 text-accent" />
                  Total
                </div>
                <p className="mt-1 text-xl font-semibold text-fg">{items.length}</p>
              </div>
              <div className="rounded-[6px] border border-border bg-panel-secondary px-4 py-3">
                <div className="flex items-center gap-2 text-xs text-muted-fg">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                  Completed
                </div>
                <p className="mt-1 text-xl font-semibold text-fg">{completedCount}</p>
              </div>
              <div className="rounded-[6px] border border-border bg-panel-secondary px-4 py-3">
                <div className="flex items-center gap-2 text-xs text-muted-fg">
                  <Clock className="h-3.5 w-3.5 text-blue-400" />
                  Workflow
                </div>
                <p className="mt-1 text-sm font-medium text-fg">Plan · Execute · Verify</p>
              </div>
            </div>
          </div>
        </CardHeader>
        <CardContent className="pt-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (question.trim() && !createMutation.isPending) {
                createMutation.mutate();
              }
            }}
            className="flex flex-col gap-3 sm:flex-row sm:items-center"
          >
            <Input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Describe the business problem or question to investigate..."
              className="flex-1"
            />
            <select
              value={operatingMode}
              onChange={(e) => setOperatingMode(e.target.value as "document_only" | "connected_database")}
              aria-label="Operating mode"
              className="h-10 rounded-[6px] border border-border bg-slate-950/70 px-3 text-sm text-fg"
            >
              <option value="document_only">Document-only</option>
              <option value="connected_database">Connected database</option>
            </select>
            <Button type="submit" disabled={!question.trim() || createMutation.isPending}>
              {createMutation.isPending ? (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              ) : (
                <Plus className="mr-2 h-4 w-4" />
              )}
              New investigation
            </Button>
          </form>
          {createMutation.error && (
            <p className="mt-2 text-xs text-red-400">
              {createMutation.error instanceof Error ? createMutation.error.message : "Failed to create investigation."}
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Investigations</CardTitle>
          <CardDescription>Open any investigation to inspect its task DAG, extracted claims, and report.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {investigations.isLoading && (
            <p className="text-sm text-muted-fg">Loading investigations...</p>
          )}
          {investigations.error && (
            <div className="flex items-center gap-2 rounded-[6px] border border-red-500/20 bg-red-500/10 p-3 text-sm text-red-300">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              <span>Unable to load investigations.</span>
            </div>
          )}
          {!investigations.isLoading && !investigations.error && items.length === 0 && (
            <div className="rounded-[6px] border border-dashed border-border bg-white/[0.02] p-8 text-center">
              <FileSearch className="mx-auto h-8 w-8 text-muted-fg" />
              <p className="mt-3 text-sm font-medium text-fg">No investigations yet</p>
              <p className="mt-1 text-xs text-muted-fg">
                Create an investigation above or upload a document in the{" "}
                <Link href="/dashboard" className="text-accent underline underline-offset-2">
                  Investigation workspace
                </Link>
                .
              </p>
            </div>
          )}
          {items.map((inv) => (
            <Link
              key={inv.id}
              href={`/investigations/${inv.id}`}
              className="flex flex-col gap-3 rounded-[6px] border border-border bg-white/[0.02] p-4 transition hover:border-border hover:bg-panel-secondary sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="space-y-1 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={inv.status} />
                  <span className="rounded bg-panel-secondary px-2 py-0.5 text-[11px] text-fg-secondary">
                    {inv.operating_mode}
                  </span>
                  <span className="text-xs text-muted-fg">
                    {inv.task_count} task{inv.task_count === 1 ? "" : "s"}
                  </span>
                </div>
                <p className="truncate text-sm font-medium text-fg">{inv.title}</p>
                <p className="text-xs text-muted-fg">Created {formatDate(inv.created_at)}</p>
              </div>
              <div className="flex items-center gap-2 text-xs font-medium text-accent shrink-0">
                {inv.status === "planned" ? (
                  <>
                    <Play className="h-3.5 w-3.5" />
                    Inspect &amp; Run
                  </>
                ) : (
                  <>
                    View report
                    <ArrowRight className="h-3.5 w-3.5" />
                  </>
                )}
              </div>
            </Link>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
