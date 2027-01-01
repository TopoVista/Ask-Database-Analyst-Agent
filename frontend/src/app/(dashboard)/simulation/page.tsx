"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { FlaskConical, Loader2, Play } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { listConnections } from "@/lib/api";
import { workspaceReadMessage } from "@/lib/workspaceReadMessage.mjs";
import { ownerBoundToken, ownerBoundRead, verifiedConnectionKey } from "@/lib/ownerBoundToken.mjs";
import { API_URL } from "@/lib/constants";
import { consumeEventStream } from "@/lib/streaming";
import { useChatStore } from "@/stores/chatStore";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export default function SimulationPage() {
  const auth = useAuth();
  const ownerId = auth.isLoaded ? auth.userId ?? null : null;
  const authSessionId = auth.isLoaded ? auth.sessionId ?? null : null;
  return <OwnerSimulation key={JSON.stringify([ownerId, authSessionId, auth.isLoaded])} ownerId={ownerId} authSessionId={authSessionId} isLoaded={auth.isLoaded} getToken={auth.getToken}/>;
}

function OwnerSimulation({ ownerId, authSessionId, isLoaded, getToken }: { ownerId: string | null; authSessionId: string | null; isLoaded: boolean; getToken: () => Promise<string | null | undefined> }) {
  const mounted = useRef(false);
  useLayoutEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const { activeConnectionId, sessionOwnerId } = useChatStore();
  const scopeReady = Boolean(ownerId && sessionOwnerId === ownerId);
  const requestRef = useRef<AbortController | null>(null);
  const [question, setQuestion] = useState("What if we increase price by 10%?");
  const [variable, setVariable] = useState("price");
  const [changeValue, setChangeValue] = useState("10");
  const [direction, setDirection] = useState<"increase" | "decrease">("increase");
  const [streaming, setStreaming] = useState(false);
  const [events, setEvents] = useState<Array<{ type: string; data: unknown }>>([]);
  const [error, setError] = useState<string | null>(null);

  const connectionsQuery = useQuery({
    queryKey: verifiedConnectionKey(ownerId, authSessionId),
    queryFn: ({signal}) => ownerBoundRead(ownerId, () => mounted.current && useChatStore.getState().sessionOwnerId === ownerId, getToken, listConnections, signal, authSessionId),
    enabled: scopeReady,
    retry: false,
  });

  const verified = scopeReady && connectionsQuery.isSuccess && !connectionsQuery.isFetching;
  const connections = verified ? connectionsQuery.data ?? [] : [];
  const activeConnection = connections.find((c) => c.is_active && c.id === activeConnectionId);
  const connectionLabel = !isLoaded || (ownerId && !scopeReady) || (scopeReady && connectionsQuery.isFetching)
    ? "Checking…"
    : !ownerId ? "Sign in required"
    : connectionsQuery.isError ? "Unavailable"
    : !verified ? "Checking…"
    : activeConnection?.name ?? "Not selected";

  const clearScenarioOutput = () => {
    requestRef.current?.abort();
    requestRef.current = null;
    setStreaming(false);
    setEvents([]);
    setError(null);
  };
  useEffect(() => {
    clearScenarioOutput();
    return () => requestRef.current?.abort();
  }, [ownerId, activeConnectionId]);

  const runSimulation = async () => {
    if (!mounted.current || !ownerId || !activeConnection || !scopeReady) return;
    const requestOwner = ownerId;
    const connectionId = activeConnection.id;
    const controller = new AbortController();
    requestRef.current?.abort();
    requestRef.current = controller;
    const current = () => mounted.current && requestRef.current === controller && !controller.signal.aborted
      && useChatStore.getState().sessionOwnerId === requestOwner
      && useChatStore.getState().activeConnectionId === connectionId;
    setStreaming(true);
    setError(null);
    setEvents([]);
    try {
      const token = await ownerBoundToken(requestOwner, current, getToken, authSessionId);
      if (!token || !current()) return;
      const amount = Number(changeValue);
      if (!Number.isFinite(amount) || amount < 0 || amount > 900) {
        setError("Enter a percentage between 0 and 900.");
        setStreaming(false);
        return;
      }
      const parameters = {
        variable: variable.trim(),
        change_type: "percentage",
        change_value: direction === "decrease" ? -amount : amount,
      };
      const response = await fetch(`${API_URL}/api/v1/simulate/what-if`, {
        method: "POST",
        signal: controller.signal,
        headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: JSON.stringify({
          question,
          parameters,
          connection_id: connectionId,
          session_id: null,
        }),
      });
      if (!response.ok) throw new Error((await response.text()) || `HTTP ${response.status}`);
      await consumeEventStream(response, (event) => { if (current()) setEvents((prev) => [...prev, event]); }, {signal:controller.signal});
    } catch (err) {
      if (current()) setError(err instanceof Error ? err.message : "Simulation failed");
    } finally {
      if (current()) setStreaming(false);
    }
  };

  return (
    <div className="mx-auto max-w-[1440px] space-y-8 px-4 py-7 md:px-6 lg:px-8">
      <Card>
        <CardHeader>
          <Badge className="w-fit border-accent/20 bg-accent/10 text-accent">What-If Simulation</Badge>
          <CardTitle className="mt-4 text-3xl">Run scenario analysis</CardTitle>
          <CardDescription className="mt-3 text-base text-fg/72">Ask hypothetical questions and compare outcomes.</CardDescription>
        </CardHeader>
      </Card>
      <div className="grid gap-3 sm:grid-cols-3">
        <SimMetric label="Connection" value={connectionLabel} icon={FlaskConical} />
        <SimMetric label="Status" value={streaming ? "Running" : "Ready"} icon={Play} />
        <SimMetric label="Events" value={String(events.length)} icon={FlaskConical} />
      </div>
      <Card>
        <CardHeader className="border-b border-border pb-6"><CardTitle>Scenario details</CardTitle><CardDescription className="mt-2">Define the metric and change to model. The source database is never modified.</CardDescription></CardHeader>
        <CardContent className="space-y-6 pt-6">
          <div className="space-y-2">
            <label htmlFor="simulation-question" className="text-xs font-medium text-fg">Scenario question</label>
            <Input id="simulation-question" value={question} onChange={(e) => { clearScenarioOutput(); setQuestion(e.target.value); }} />
          </div>
          <div className="grid gap-4 md:grid-cols-3">
            <div className="space-y-2"><label htmlFor="simulation-variable" className="text-xs font-medium text-fg">Metric to change</label><Input id="simulation-variable" value={variable} onChange={(e) => { clearScenarioOutput(); setVariable(e.target.value); }} placeholder="price, revenue, or profit" /><p className="text-xs text-muted-fg">Optional; use a column name when known.</p></div>
            <div className="space-y-2"><label htmlFor="simulation-direction" className="text-xs font-medium text-fg">Direction</label><select id="simulation-direction" value={direction} onChange={(e) => { clearScenarioOutput(); setDirection(e.target.value as "increase" | "decrease"); }} className="h-11 w-full rounded-[6px] border border-border bg-panel-secondary px-4 text-sm text-fg outline-none transition focus:border-accent/60 focus:ring-2 focus:ring-accent/18"><option value="increase">Increase</option><option value="decrease">Decrease</option></select></div>
            <div className="space-y-2"><label htmlFor="simulation-value" className="text-xs font-medium text-fg">Change (%)</label><Input id="simulation-value" type="number" min="0" max="900" value={changeValue} onChange={(e) => { clearScenarioOutput(); setChangeValue(e.target.value); }} /><p className="text-xs text-muted-fg">Applied as a proportional estimate.</p></div>
          </div>
          <div className="flex flex-wrap items-center gap-3 rounded-[6px] border border-border bg-white/[0.018] px-4 py-3"><span className="text-sm text-fg/88">{humanize(variable || "selected metric")} will {direction} by {changeValue || "0"}%.</span><span className="text-xs text-muted-fg">Deterministic estimate</span></div>
          <Button onClick={runSimulation} disabled={streaming || !activeConnection || !question.trim()}>
            {streaming ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
            {streaming ? "Running..." : "Run simulation"}
          </Button>
          {scopeReady && connectionsQuery.isError && !connectionsQuery.isFetching ? (
            <div role="alert" className="space-y-2 text-sm text-muted-fg"><p>{workspaceReadMessage(connectionsQuery.error, "Connections")}</p><Button variant="secondary" onClick={() => void connectionsQuery.refetch()}>Retry connections</Button></div>
          ) : !verified ? (
            <p role="status" className="text-xs text-muted-fg">{isLoaded && !ownerId ? "Sign in to use a database." : "Checking your authorized connections…"}</p>
          ) : !activeConnection ? (
            <p role="status" className="text-xs text-muted-fg">{connections.some(c => c.is_active) ? "Choose an active database from the workspace selector before running." : "No active database is available. Connect a database first."}</p>
          ) : (
            <p className="text-xs text-muted-fg">Uses the verified workspace database selected above. Runs only after you confirm.</p>
          )}
          {error && <div className="rounded-[6px] border border-red-500/20 bg-red-500/10 px-3 py-2 text-sm text-red-400">{error}</div>}
        </CardContent>
      </Card>
      {verified && activeConnection && events.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Output</CardTitle><CardDescription>Streaming events</CardDescription></CardHeader>
          <CardContent className="space-y-3">
            {events.map((event, idx) => (
              <div key={idx} className="rounded-[20px] border border-border bg-panel-secondary p-4">
                <div className="mb-2"><Badge className="border-accent/20 bg-accent/10 text-accent">{event.type}</Badge></div>
                <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[11px] leading-5 text-fg/90">
                  {typeof event.data === "string" ? event.data : JSON.stringify(event.data, null, 2)}
                </pre>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function SimMetric({ label, value, icon: Icon }: { label: string; value: string; icon: React.ComponentType<{ className?: string }> }) {
  return (
    <div className="rounded-[6px] border border-border bg-panel-secondary px-4 py-4 transition duration-200 hover:-translate-y-0.5 hover:border-border">
      <div className="flex items-center gap-2">
        <Icon className="h-4 w-4 text-accent" />
        <p className="text-[10px] uppercase tracking-[0.22em] text-muted-fg">{label}</p>
      </div>
      <p className="mt-3 text-lg font-semibold text-fg">{value}</p>
    </div>
  );
}

function humanize(value: string) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}
