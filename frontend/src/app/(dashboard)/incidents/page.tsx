"use client";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { getReplayWorkspace, listMetricIncidents, transitionMetricIncident } from "@/lib/api";

export default function IncidentsPage() {
  const { getToken, isLoaded, userId } = useAuth();
  const queryClient = useQueryClient();
  const workspace = useQuery({ queryKey: ["metrictrace", "replay-workspace"], queryFn: async () => getReplayWorkspace(await getToken()), enabled: isLoaded && Boolean(userId), retry: false });
  const incidents = useQuery({ queryKey: ["metrictrace", "incidents", workspace.data?.workspace_id], queryFn: async () => listMetricIncidents(workspace.data!.workspace_id, await getToken()), enabled: Boolean(workspace.data?.workspace_id), retry: false });
  const transition = useMutation({ mutationFn: async ({ id, status }: { id: string; status: "ACKNOWLEDGED" | "INVESTIGATING" | "RESOLVED" | "REOPENED" }) => transitionMetricIncident(id, status, await getToken()), onSuccess: () => queryClient.invalidateQueries({ queryKey: ["metrictrace", "incidents"] }) });
  const next = { OPEN: ["ACKNOWLEDGED", "Acknowledge"], ACKNOWLEDGED: ["INVESTIGATING", "Investigate"], INVESTIGATING: ["RESOLVED", "Resolve"], RESOLVED: ["REOPENED", "Reopen"], REOPENED: ["ACKNOWLEDGED", "Acknowledge"] } as const;
  return <section className="space-y-6"><Card><CardHeader><Badge className="w-fit border-accent/20 bg-accent/10 text-accent">Evidence-bound lifecycle</Badge><CardTitle className="mt-3 text-3xl">Incidents</CardTitle><CardDescription>Only incidents created from supplied deterministic evidence appear here. Alerts are not fabricated.</CardDescription></CardHeader></Card><Card><CardHeader><CardTitle>Current incidents</CardTitle></CardHeader><CardContent>{incidents.isLoading ? <p className="text-sm text-muted-fg">Loading incidents…</p> : incidents.isError ? <p role="alert" className="text-sm text-danger">Incident state could not be loaded. The queue is unavailable, not empty.</p> : incidents.data?.incidents.length ? <div className="space-y-3">{incidents.data.incidents.map((incident) => { const action = next[incident.status as keyof typeof next]; return <div key={incident.id} className="rounded-[6px] border border-border p-4"><div className="flex items-center gap-2"><AlertTriangle className="h-4 w-4 text-accent" /><p className="font-medium">{incident.title}</p><Badge>{incident.status}</Badge></div><p className="mt-2 break-all font-mono text-xs text-muted-fg">{incident.evidence_fingerprint}</p>{incident.transition_history.length > 0 && <p className="mt-2 text-xs text-muted-fg">Last transition: {incident.transition_history.at(-1)?.from} → {incident.transition_history.at(-1)?.to}</p>}{action && <Button className="mt-3" size="sm" variant="outline" disabled={transition.isPending} onClick={() => transition.mutate({ id: incident.id, status: action[0] })}>{action[1]}</Button>}</div>; })}</div> : <p className="text-sm text-muted-fg">No evidence-bound incidents in this workspace.</p>}</CardContent></Card></section>;
}
