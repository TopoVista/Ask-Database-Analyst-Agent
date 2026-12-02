"use client";

import { useState } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BellRing } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  createIncidentNotificationTarget,
  deactivateIncidentNotificationTarget,
  getReplayWorkspace,
  listIncidentNotificationTargets,
  listMetricIncidents,
  listWorkspaceAuditEvents,
  transitionMetricIncident,
} from "@/lib/api";

const next = {
  OPEN: ["ACKNOWLEDGED", "Acknowledge"],
  ACKNOWLEDGED: ["INVESTIGATING", "Investigate"],
  INVESTIGATING: ["RESOLVED", "Resolve"],
  RESOLVED: ["REOPENED", "Reopen"],
  REOPENED: ["ACKNOWLEDGED", "Acknowledge"],
} as const;

export default function IncidentsPage() {
  const { getToken, isLoaded, userId } = useAuth();
  const queryClient = useQueryClient();
  const [channel, setChannel] = useState("");
  const workspace = useQuery({ queryKey: ["metrictrace", "replay-workspace"], queryFn: async () => getReplayWorkspace(await getToken()), enabled: isLoaded && Boolean(userId), retry: false });
  const workspaceId = workspace.data?.workspace_id;
  const incidents = useQuery({ queryKey: ["metrictrace", "incidents", workspaceId], queryFn: async () => listMetricIncidents(workspaceId!, await getToken()), enabled: Boolean(workspaceId), retry: false });
  const targets = useQuery({ queryKey: ["metrictrace", "incident-notification-targets", workspaceId], queryFn: async () => listIncidentNotificationTargets(workspaceId!, await getToken()), enabled: Boolean(workspaceId), retry: false });
  const audit = useQuery({ queryKey: ["metrictrace", "audit-events", workspaceId], queryFn: async () => listWorkspaceAuditEvents(workspaceId!, 10, await getToken()), enabled: Boolean(workspaceId), retry: false });
  const transition = useMutation({ mutationFn: async ({ id, status }: { id: string; status: "ACKNOWLEDGED" | "INVESTIGATING" | "RESOLVED" | "REOPENED" }) => transitionMetricIncident(id, status, await getToken()), onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["metrictrace", "incidents"] }); queryClient.invalidateQueries({ queryKey: ["metrictrace", "audit-events"] }); } });
  const enableNotification = useMutation({
    mutationFn: async () => createIncidentNotificationTarget({ workspace_id: workspaceId!, channel: channel.trim() || undefined }, await getToken()),
    onSuccess: () => { setChannel(""); queryClient.invalidateQueries({ queryKey: ["metrictrace", "incident-notification-targets"] }); queryClient.invalidateQueries({ queryKey: ["metrictrace", "audit-events"] }); },
  });
  const disableNotification = useMutation({ mutationFn: async (id: string) => deactivateIncidentNotificationTarget(workspaceId!, id, await getToken()), onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["metrictrace", "incident-notification-targets"] }); queryClient.invalidateQueries({ queryKey: ["metrictrace", "audit-events"] }); } });

  return <section className="space-y-6">
    <Card><CardHeader><Badge className="w-fit border-accent/20 bg-accent/10 text-accent">Evidence-bound lifecycle</Badge><CardTitle className="mt-3 text-3xl">Incidents</CardTitle><CardDescription>Only incidents created from supplied deterministic evidence appear here. Alerts are never fabricated.</CardDescription></CardHeader></Card>
    <Card><CardHeader><div className="flex items-center gap-2"><BellRing className="h-4 w-4 text-accent" /><CardTitle>Slack notifications</CardTitle></div><CardDescription>Workspace owners can explicitly enable durable lifecycle alerts. Connect Slack in Chat Plugins first; no messages are sent until a destination is saved.</CardDescription></CardHeader><CardContent className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row"><label className="sr-only" htmlFor="slack-channel">Slack channel</label><Input id="slack-channel" value={channel} onChange={(event) => setChannel(event.target.value)} placeholder="Channel ID or name, for example #metric-alerts" /><Button onClick={() => enableNotification.mutate()} disabled={!workspaceId || enableNotification.isPending}>Enable alerts</Button></div>
      {enableNotification.isError && <p role="alert" className="text-sm text-danger">{enableNotification.error.message}</p>}
      {targets.isLoading ? <p className="text-sm text-muted-fg">Loading notification destinations…</p> : targets.isError ? <p role="alert" className="text-sm text-danger">Notification settings could not be loaded.</p> : targets.data?.targets.length ? <ul className="space-y-2" aria-label="Configured notification destinations">{targets.data.targets.map((target) => <li className="flex flex-wrap items-center justify-between gap-3 rounded-[6px] border border-border p-3" key={target.id}><span className="text-sm"><span className="font-medium">Slack</span> · {target.channel || "Incoming webhook"} · {target.is_active ? "Active" : "Disabled"}</span>{target.is_active && <Button size="sm" variant="outline" disabled={disableNotification.isPending} onClick={() => disableNotification.mutate(target.id)}>Disable</Button>}</li>)}</ul> : <p className="text-sm text-muted-fg">No destinations are enabled. This workspace will not send incident notifications.</p>}
    </CardContent></Card>
    <Card><CardHeader><CardTitle>Recent audit activity</CardTitle><CardDescription>Owner-only non-secret evidence for incident and notification changes.</CardDescription></CardHeader><CardContent>{audit.isLoading ? <p className="text-sm text-muted-fg">Loading audit activity…</p> : audit.isError ? <p role="alert" className="text-sm text-danger">Audit activity could not be loaded.</p> : audit.data?.events.length ? <ul className="space-y-2" aria-label="Recent audit activity">{audit.data.events.map((event) => <li className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2 text-sm last:border-0 last:pb-0" key={event.id}><span className="font-medium">{event.event_type.replaceAll("_", " ")}</span><time className="text-muted-fg" dateTime={event.created_at}>{new Date(event.created_at).toLocaleString()}</time></li>)}</ul> : <p className="text-sm text-muted-fg">No audit activity has been recorded for this workspace.</p>}</CardContent></Card>
    <Card><CardHeader><CardTitle>Current incidents</CardTitle></CardHeader><CardContent>{incidents.isLoading ? <p className="text-sm text-muted-fg">Loading incidents…</p> : incidents.isError ? <p role="alert" className="text-sm text-danger">Incident state could not be loaded. The queue is unavailable, not empty.</p> : incidents.data?.incidents.length ? <div className="space-y-3">{incidents.data.incidents.map((incident) => { const action = next[incident.status as keyof typeof next]; return <div key={incident.id} className="rounded-[6px] border border-border p-4"><div className="flex items-center gap-2"><AlertTriangle className="h-4 w-4 text-accent" /><p className="font-medium">{incident.title}</p><Badge>{incident.status}</Badge></div><p className="mt-2 break-all font-mono text-xs text-muted-fg">{incident.evidence_fingerprint}</p>{incident.transition_history.length > 0 && <p className="mt-2 text-xs text-muted-fg">Last transition: {incident.transition_history.at(-1)?.from} → {incident.transition_history.at(-1)?.to}</p>}{action && <Button className="mt-3" size="sm" variant="outline" disabled={transition.isPending} onClick={() => transition.mutate({ id: incident.id, status: action[0] })}>{action[1]}</Button>}</div>; })}</div> : <p className="text-sm text-muted-fg">No evidence-bound incidents in this workspace.</p>}</CardContent></Card>
  </section>;
}

