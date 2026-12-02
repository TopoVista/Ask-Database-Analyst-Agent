"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Power, RefreshCw } from "lucide-react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  createObservationSchedule,
  deactivateObservationSchedule,
  getReplayWorkspace,
  listObservationSchedules,
} from "@/lib/api";
import { useState } from "react";

const interval = (seconds: number) =>
  seconds % 86400 === 0
    ? `${seconds / 86400} day(s)`
    : seconds % 3600 === 0
      ? `${seconds / 3600} hour(s)`
      : `${seconds / 60} minute(s)`;

export default function ObservationsPage() {
  const { getToken, isLoaded, userId } = useAuth();
  const queryClient = useQueryClient();
  const [definitionId, setDefinitionId] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [intervalSeconds, setIntervalSeconds] = useState(3600);
  const workspace = useQuery({
    queryKey: ["metrictrace", "replay-workspace"],
    queryFn: async () => getReplayWorkspace(await getToken()),
    enabled: isLoaded && Boolean(userId),
    retry: false,
  });
  const schedules = useQuery({
    queryKey: [
      "metrictrace",
      "observation-schedules",
      workspace.data?.workspace_id,
    ],
    queryFn: async () =>
      listObservationSchedules(workspace.data!.workspace_id, await getToken()),
    enabled: Boolean(workspace.data?.workspace_id),
    retry: false,
  });
  const deactivate = useMutation({
    mutationFn: async (id: string) =>
      deactivateObservationSchedule(
        workspace.data!.workspace_id,
        id,
        await getToken(),
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: ["metrictrace", "observation-schedules"],
      }),
  });
  const create = useMutation({
    mutationFn: async () =>
      createObservationSchedule(
        {
          workspace_id: workspace.data!.workspace_id,
          definition_id: definitionId,
          source_id: sourceId,
          interval_seconds: intervalSeconds,
        },
        await getToken(),
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: ["metrictrace", "observation-schedules"],
      }),
  });
  const options = workspace.data?.options;
  return (
    <section className="space-y-6">
      <Card>
        <CardHeader className="flex-row items-start justify-between gap-4">
          <div>
            <Badge className="w-fit border-accent/20 bg-accent/10 text-accent">
              Explicit, durable schedules
            </Badge>
            <CardTitle className="mt-3 text-3xl">
              Observation Schedules
            </CardTitle>
            <CardDescription>
              Schedules evaluate owned metric definitions against the latest
              ready immutable dataset version. They do not send external
              notifications.
            </CardDescription>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void schedules.refetch()}
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            Refresh
          </Button>
        </CardHeader>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Create schedule</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 md:grid-cols-3">
            <select
              aria-label="Metric definition"
              value={definitionId}
              onChange={(e) => setDefinitionId(e.target.value)}
              className="rounded-[4px] border border-border bg-panel p-2 text-sm"
            >
              <option value="">Metric definition</option>
              {options?.metric_definitions.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.metric_name} ({d.version})
                </option>
              ))}
            </select>
            <select
              aria-label="Data source"
              value={sourceId}
              onChange={(e) => setSourceId(e.target.value)}
              className="rounded-[4px] border border-border bg-panel p-2 text-sm"
            >
              <option value="">Data source</option>
              {options?.dataset_versions.map((v) => (
                <option key={v.source_id} value={v.source_id}>
                  {v.source_name}
                </option>
              ))}
            </select>
            <select
              aria-label="Observation interval"
              value={intervalSeconds}
              onChange={(e) => setIntervalSeconds(Number(e.target.value))}
              className="rounded-[4px] border border-border bg-panel p-2 text-sm"
            >
              <option value={300}>Every 5 minutes</option>
              <option value={3600}>Every hour</option>
              <option value={86400}>Every day</option>
            </select>
          </div>
          <Button
            className="mt-3"
            disabled={!definitionId || !sourceId || create.isPending}
            onClick={() => create.mutate()}
          >
            Create schedule
          </Button>
          {create.isError && (
            <p role="alert" className="mt-2 text-sm text-danger">
              Schedule could not be created. Confirm the selected source and
              definition belong to this workspace.
            </p>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardContent className="py-5">
          {schedules.isLoading ? (
            <p className="text-sm text-muted-fg">
              Loading observation schedules…
            </p>
          ) : schedules.isError ? (
            <p role="alert" className="text-sm text-danger">
              Schedules could not be loaded.
            </p>
          ) : schedules.data?.schedules.length ? (
            <div className="space-y-3">
              {schedules.data.schedules.map((schedule) => (
                <div
                  key={schedule.id}
                  className="flex flex-col gap-3 rounded-[6px] border border-border p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <CalendarClock className="h-4 w-4 text-accent" />
                      <span className="font-medium text-fg">
                        Every {interval(schedule.interval_seconds)}
                      </span>
                      <Badge>
                        {schedule.is_active ? "ACTIVE" : "INACTIVE"}
                      </Badge>
                    </div>
                    <p className="mt-2 font-mono text-xs text-muted-fg">
                      Definition {schedule.definition_id} · Source{" "}
                      {schedule.source_id}
                    </p>
                  </div>
                  {schedule.is_active && (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={deactivate.isPending}
                      onClick={() => deactivate.mutate(schedule.id)}
                    >
                      <Power className="mr-1.5 h-3.5 w-3.5" />
                      Disable
                    </Button>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-fg">
              No observation schedules exist for this workspace.
            </p>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
