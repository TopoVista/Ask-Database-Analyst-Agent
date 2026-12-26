"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, CircleAlert, ClipboardList, Clock3, GitCommitHorizontal, RefreshCw } from "lucide-react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { getDeploymentVersion, getReplayWorkspace, getSystemHealth, listWorkspaceAuditEvents } from "@/lib/api";

function formatTimestamp(value: string | null) {
  if (!value) return "None pending";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Unavailable" : date.toLocaleString();
}

export default function SystemHealthPage() {
  const { getToken, isLoaded, userId } = useAuth();
  const canLoadWorkspace = isLoaded && Boolean(userId);
  const workspace = useQuery({
    queryKey: ["metrictrace", "replay-workspace", userId],
    queryFn: async () => getReplayWorkspace(await getToken()),
    enabled: canLoadWorkspace,
    retry: false,
  });
  const workspaceId = canLoadWorkspace && !workspace.isError ? workspace.data?.workspace_id : undefined;
  const health = useQuery({
    queryKey: ["metrictrace", "system-health", userId, workspaceId],
    queryFn: async () => {
      if (!workspaceId) throw new Error("An authorized workspace is required.");
      return getSystemHealth(workspaceId, await getToken());
    },
    enabled: Boolean(workspaceId),
    retry: false,
    refetchInterval: 15_000,
  });
  const deployment = useQuery({
    queryKey: ["deployment-version"],
    queryFn: getDeploymentVersion,
    retry: false,
    staleTime: 60_000,
  });
  const audit = useQuery({
    queryKey: ["metrictrace", "audit-events", userId, workspaceId],
    queryFn: async () => {
      if (!workspaceId) throw new Error("An authorized workspace is required.");
      return listWorkspaceAuditEvents(workspaceId, 20, await getToken());
    },
    enabled: Boolean(workspaceId),
    retry: false,
  });
  function refresh() {
    if (!canLoadWorkspace) return;
    if (!workspaceId) {
      void workspace.refetch();
      return;
    }
    void health.refetch();
    void audit.refetch();
  }
  const queue = workspaceId ? health.data?.queue : undefined;
  const components = health.data?.components ?? [];
  const cards = queue
    ? ([
        ["Pending", queue.pending_count, "text-warning"],
        ["Running", queue.running_count, "text-info"],
        [
          "Failed",
          queue.failed_count,
          queue.failed_count > 0 ? "text-danger" : "text-success",
        ],
      ] as const)
    : [];

  return (
    <section className="space-y-6">
      <Card>
        <CardHeader className="flex-row items-start justify-between gap-4">
          <div>
            <Badge className="w-fit border-accent/20 bg-accent/10 text-accent">
              Workspace-scoped operations
            </Badge>
            <CardTitle className="mt-3 text-3xl">System Health</CardTitle>
            <CardDescription>
              Durable queue aggregates refresh every 15 seconds. No job
              payloads, worker identities, or credentials are displayed.
            </CardDescription>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={refresh}
            disabled={!canLoadWorkspace || workspace.isFetching || health.isFetching}
          >
            <RefreshCw
              className={
                workspace.isFetching || health.isFetching
                  ? "mr-1.5 h-3.5 w-3.5 animate-spin"
                  : "mr-1.5 h-3.5 w-3.5"
              }
            />{" "}
            Refresh
          </Button>
        </CardHeader>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <GitCommitHorizontal className="h-4 w-4 text-muted-fg" />
            Deployed build identity
          </CardTitle>
          <CardDescription>
            Read-only metadata from the active backend. It identifies what is deployed; it does not grant deployment access.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {deployment.isLoading ? <p className="text-sm text-muted-fg">Reading deployed build metadata…</p> : deployment.data ? <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <div><dt className="text-xs text-muted-fg">Revision</dt><dd className="mt-1 font-mono text-fg">{deployment.data.commit_sha ?? "Not supplied"}</dd></div>
            <div><dt className="text-xs text-muted-fg">Environment</dt><dd className="mt-1 capitalize text-fg">{deployment.data.environment}</dd></div>
            <div><dt className="text-xs text-muted-fg">App / contract</dt><dd className="mt-1 font-mono text-fg">v{deployment.data.app_version} · {deployment.data.api_contract_version}</dd></div>
            <div><dt className="text-xs text-muted-fg">Runtime</dt><dd className="mt-1 font-mono text-fg">Python {deployment.data.python_version}</dd></div>
          </dl> : <p className="text-sm text-muted-fg">Build identity is unavailable from the active backend.</p>}
        </CardContent>
      </Card>

      {!isLoaded ? (
        <Card><CardContent className="py-10 text-sm text-muted-fg" aria-busy="true">Loading account state…</CardContent></Card>
      ) : !userId ? (
        <Card><CardContent className="flex gap-2 py-5 text-sm text-muted-fg" role="status">Sign in to view authorized workspace queue state.</CardContent></Card>
      ) : workspace.isLoading || health.isLoading ? (
        <Card>
          <CardContent className="py-10 text-sm text-muted-fg" aria-busy="true">
            Loading authorized queue state…
          </CardContent>
        </Card>
      ) : workspace.isError ? (
        <Card><CardContent className="flex gap-2 py-5 text-sm text-danger" role="alert"><CircleAlert className="h-4 w-4 shrink-0" />The authorized workspace could not be loaded. Refresh to retry workspace lookup; queue state is unknown.</CardContent></Card>
      ) : !workspaceId ? (
        <Card><CardContent className="flex gap-2 py-5 text-sm text-muted-fg" role="status">No authorized workspace was returned. Queue state is unknown.</CardContent></Card>
      ) : health.isError ? (
        <Card>
          <CardContent
            className="flex gap-2 py-5 text-sm text-danger"
            role="alert"
          >
            <CircleAlert className="h-4 w-4 shrink-0" />
            System health could not be loaded. This does not indicate that the
            queue is empty.
          </CardContent>
        </Card>
      ) : queue ? (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            {cards.map(([label, value, color]) => (
              <Card key={label}>
                <CardContent className="py-5">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted-fg">
                    {label}
                  </p>
                  <p
                    className={`mt-2 text-3xl font-semibold tabular-nums ${color}`}
                  >
                    {value}
                  </p>
                </CardContent>
              </Card>
            ))}
          </div>
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Clock3 className="h-4 w-4 text-muted-fg" />
                Oldest pending job
              </CardTitle>
              <CardDescription>
                {formatTimestamp(queue.oldest_pending_at)}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="space-y-2" role="list">
                {Object.entries(queue.status_counts).length ? (
                  Object.entries(queue.status_counts).map(([status, count]) => (
                    <div
                      key={status}
                      role="listitem"
                      className="flex items-center justify-between border-b border-border py-2 text-sm last:border-0"
                    >
                      <span className="font-mono text-fg-secondary">
                        {status}
                      </span>
                      <span className="tabular-nums text-fg">{count}</span>
                    </div>
                  ))
                ) : (
                  <p className="text-sm text-muted-fg">
                    No durable jobs are recorded for this workspace.
                  </p>
                )}
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <ClipboardList className="h-4 w-4 text-muted-fg" />
                Recent sensitive operations
              </CardTitle>
              <CardDescription>
                Owner-only, append-only workspace audit history. Resource IDs and metadata are intentionally not shown here.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {audit.isLoading ? <p className="text-sm text-muted-fg">Loading authorized audit history…</p> : audit.isError ? <p className="text-sm text-muted-fg">Audit history is unavailable for this workspace.</p> : audit.data?.events.length ? <div className="divide-y divide-border" role="list">
                {audit.data.events.map((event) => <div key={event.id} role="listitem" className="flex flex-col gap-1 py-3 text-sm sm:flex-row sm:items-center sm:justify-between sm:gap-4 first:pt-0 last:pb-0">
                  <span className="font-medium text-fg">{event.event_type.replaceAll(".", " · ")}</span>
                  <span className="text-xs text-muted-fg">{event.resource_type.replaceAll("_", " ")} · {formatTimestamp(event.created_at)}</span>
                </div>)}
              </div> : <p className="text-sm text-muted-fg">No sensitive workspace operations have been recorded yet.</p>}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Activity className="h-4 w-4 text-muted-fg" />
                Runtime components
              </CardTitle>
              <CardDescription>
                Aggregate heartbeats show whether queue loops have recently checked in; they do not prove a job was delivered.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="space-y-2" role="list">
                {components.map((component) => (
                  <div key={component.component} role="listitem" className="flex items-center justify-between gap-3 border-b border-border py-2 text-sm last:border-0">
                    <span className="font-medium capitalize">{component.component}</span>
                    <span className="flex items-center gap-2 text-right"><Badge>{component.status.replaceAll("_", " ")}</Badge><time className="text-xs text-muted-fg" dateTime={component.last_heartbeat_at ?? undefined}>{formatTimestamp(component.last_heartbeat_at)}</time></span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Activity className="h-4 w-4 text-muted-fg" />
                Interpretation
              </CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="space-y-2 text-sm text-fg-secondary">
                {(health.data?.limitations ?? []).map((limitation) => (
                  <li key={limitation}>{limitation}</li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </>
      ) : (
        <Card><CardContent className="flex gap-2 py-5 text-sm text-danger" role="alert"><CircleAlert className="h-4 w-4 shrink-0" />The system health response did not include queue aggregates. Queue state is unknown.</CardContent></Card>
      )}
    </section>
  );
}
