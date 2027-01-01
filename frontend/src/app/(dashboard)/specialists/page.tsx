"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { Brain, CheckCircle2, Database, Loader2, MessageSquareText, Play, Wrench } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { invokeSpecialist, listSpecialists, type SpecialistInfo, type SpecialistInput } from "@/lib/api";
import type { DashboardResult } from "@/types/agent";
import { DashboardView } from "@/components/results/DashboardView";
import { ConversionExperimentResult } from "@/components/results/ConversionExperimentResult";
import { SettlementReviewPanel } from "@/components/results/SettlementReviewPanel";
import { parseMonthlyForecastRows } from "@/lib/monthlyForecastCsv.mjs";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

type Values = Record<string, string>;
const DIRECT_CSV_MAX_BYTES = 1024 * 1024;
const field = (name: string, kind: SpecialistInput["kind"], required = true, defaultValue: unknown = null): SpecialistInput => ({ name, kind, required, default: defaultValue });
const FALLBACK_INPUTS: Record<string, SpecialistInput[]> = {
  assemble_dashboard: [field("query_results", "rows"), field("dashboard_title", "text", false, "Analysis Dashboard")],
  generate_narrative: [field("rows", "rows"), field("columns", "list"), field("title", "text", false)],
  suggest_layout: [field("panels", "rows")],
  detect_anomalies: [field("data", "rows"), field("columns", "list")],
  isolation_forest_detect: [field("data", "rows"), field("columns", "list")],
  zscore_detect: [field("data", "rows"), field("column", "text"), field("threshold", "number", false, 2)],
  iqr_detect: [field("data", "rows"), field("column", "text")],
  train_model: [field("data", "rows"), field("target", "text"), field("features", "list"), field("task", "text", false, "regression")],
  predict: [field("data", "rows")],
  monthly_actual_forecast: [field("rows", "rows"), field("metric", "text"), field("unit", "text"), field("scope", "text"), field("as_of_utc", "text"), field("horizon", "number", false, 1)],
  moving_average: [field("values", "list"), field("window", "number", false, 3)],
  exponential_smoothing: [field("values", "list"), field("alpha", "number", false, 0.3)],
  trend: [field("values", "list")], seasonality: [field("values", "list"), field("period", "number", false)],
  change_points: [field("values", "list"), field("threshold", "number", false, 2)], forecast: [field("values", "list"), field("horizon", "number", false, 5)],
  decompose: [field("values", "list")], full_analysis: [field("values", "list"), field("column_name", "text", false)],
  tokenize: [field("text", "text")], sentiment: [field("text", "text")], entities: [field("text", "text")],
  keywords: [field("text", "text"), field("top_k", "number", false, 10)], summarize: [field("text", "text"), field("max_sentences", "number", false, 3)],
  analyze_column: [field("values", "list"), field("column_name", "text", false)],
  detect_confounders: [field("variables", "list"), field("treatment", "text"), field("outcome", "text")],
  generate_dag: [field("variables", "list"), field("treatment", "text"), field("outcome", "text")],
  estimate_causal_effect: [field("data", "rows"), field("treatment", "text"), field("outcome", "text"), field("confounders", "list")],
};

const humanize = (value: string) => value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
const splitList = (value: string, numeric = false) => value.split(/[\n,]+/).map((item) => item.trim()).filter(Boolean).map((item) => numeric ? Number(item) : item).filter((item) => !numeric || Number.isFinite(item));
const splitCsvLine = (line: string) => {
  const cells: string[] = []; let cell = ""; let quoted = false;
  for (let index = 0; index < line.length; index += 1) {
    const char = line[index];
    if (char === '"' && line[index + 1] === '"' && quoted) { cell += char; index += 1; }
    else if (char === '"') quoted = !quoted;
    else if (char === "," && !quoted) { cells.push(cell.trim()); cell = ""; }
    else cell += char;
  }
  return [...cells, cell.trim()];
};
const parseRows = (value: string) => {
  const [header = "", ...lines] = value.trim().split(/\r?\n/).filter(Boolean);
  const columns = splitCsvLine(header).filter(Boolean);
  const rows = lines.map((line) => Object.fromEntries(columns.map((column, index) => {
    const raw = splitCsvLine(line)[index] ?? "";
    const numeric = Number(raw);
    return [column, raw !== "" && Number.isFinite(numeric) ? numeric : raw];
  }))).filter((row) => Object.keys(row).length);
  return { columns, rows };
};

function valuesToParams(inputs: SpecialistInput[], values: Values, skill: string) {
  const params: Record<string, unknown> = {};
  for (const input of inputs) {
    const value = values[input.name] ?? "";
    if (!value && !input.required) continue;
    if (input.kind === "number") params[input.name] = Number(value);
    else if (input.kind === "boolean") params[input.name] = value === "true";
    else if (input.kind === "list") params[input.name] = splitList(value, input.name === "values");
    else if (input.kind === "rows") {
      if (skill === "monthly_actual_forecast" && input.name === "rows") { params.rows = parseMonthlyForecastRows(value); continue; }
      const { columns, rows } = parseRows(value);
      if (input.name === "query_results") {
        params[input.name] = [{ success: true, task_id: "manual", task_description: "Manual dataset analysis", columns, rows, row_count: rows.length }];
      } else {
        params[input.name] = rows;
        if (inputs.some((candidate) => candidate.name === "columns") && !values.columns) params.columns = columns;
      }
    } else if (input.kind !== "object") params[input.name] = value;
  }
  return params;
}

function isDashboard(value: unknown): value is DashboardResult {
  return Boolean(value && typeof value === "object" && Array.isArray((value as DashboardResult).panels));
}

export default function SpecialistsPage() {
  const { getToken, isLoaded, userId } = useAuth();
  const owner = isLoaded ? userId ?? null : null;
  const ownerRef = useRef(owner);
  ownerRef.current = owner;
  if (!owner) return <div className="mx-auto max-w-[1440px] px-4 py-7 text-sm text-muted-fg" role="status">Sign in to use the specialist workbench.</div>;
  return <SpecialistWorkbench key={owner} ownerId={owner} getToken={getToken} isCurrent={() => ownerRef.current === owner}/>;
}

function SpecialistWorkbench({ownerId, getToken, isCurrent}: {ownerId:string; getToken:()=>Promise<string|null>; isCurrent:()=>boolean}) {
  const requestVersion = useRef(0);
  const mounted = useRef(false);
  useLayoutEffect(() => { mounted.current = true; return () => { mounted.current = false; requestVersion.current++; }; }, []);
  const active = (version:number) => mounted.current && isCurrent() && requestVersion.current === version;
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [skill, setSkill] = useState("");
  const [values, setValues] = useState<Values>({});
  const [result, setResult] = useState<unknown>(null);
  const [executionMode, setExecutionMode] = useState<"isolated_worker" | "local" | "local_fallback" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [invoking, setInvoking] = useState(false);
  const query = useQuery({ queryKey: ["specialists", ownerId], queryFn: async () => listSpecialists(await getToken()), retry: 1 });
  const specialists = query.data?.specialists ?? [];
  const selected = specialists.find((item) => item.id === selectedId) ?? null;
  const inputs = selected?.skill_inputs?.[skill] ?? FALLBACK_INPUTS[skill] ?? [];

  // Results belong to exactly one input revision and one signed-in workbench.
  // Editing an input immediately clears the prior output and invalidates any in-flight response.
  const invalidate = () => {
    requestVersion.current++;
    setInvoking(false); setResult(null); setExecutionMode(null); setError(null);
  };
  const selectSpecialist = (id:string) => {
    if (id === selectedId) return;
    invalidate();
    setSelectedId(id); setSkill(specialists.find(item => item.id === id)?.skills[0] ?? ""); setValues({});
  };
  const selectSkill = (next:string) => {
    if (next === skill) return;
    invalidate(); setSkill(next); setValues({});
  };
  const changeValue = (name:string, value:string) => {
    invalidate(); setValues(current => ({...current,[name]:value}));
  };
  const invoke = async () => {
    if (!selected || !skill || invoking || !mounted.current || !isCurrent()) return;
    const version = ++requestVersion.current;
    setInvoking(true); setError(null); setResult(null); setExecutionMode(null);
    try {
      const params = valuesToParams(inputs, values, skill);
      const token = await getToken();
      if (!active(version)) return;
      const response = await invokeSpecialist(selected.id, skill, params, token);
      if (!active(version)) return;
      setResult(response.result);
      setExecutionMode(response.execution_mode ?? "local");
    }
    catch (reason) { if (active(version)) setError(reason instanceof Error ? reason.message : "Invocation failed"); }
    finally { if (active(version)) setInvoking(false); }
  };

  const dashboard = isDashboard(result) ? result : null;
  const requiredMissing = inputs.some((input) => input.required && !values[input.name] && input.default == null);
  return <div className="mx-auto max-w-[1440px] space-y-8 px-4 py-7 md:px-6 lg:px-8">
    <Card><CardHeader className="border-b border-border pb-6"><div className="flex flex-col gap-7 lg:flex-row lg:items-end lg:justify-between"><div className="max-w-2xl"><Badge className="border-accent/20 bg-accent/10 text-accent">Specialist Agents</Badge><CardTitle className="mt-4 text-3xl">Specialist workbench</CardTitle><CardDescription className="mt-3 text-base text-fg/72">Choose an analytical skill, fill in its guided inputs, and inspect the result without writing JSON.</CardDescription></div><div className="grid gap-3 sm:grid-cols-3"><Metric label="Total" value={String(specialists.length)} icon={Brain}/><Metric label="Selected" value={selected?.name ?? "None"} icon={Wrench}/><Metric label="Status" value={invoking ? "Running" : "Ready"} icon={Play}/></div></div></CardHeader></Card>
    <SpecialistUseGuide />
    <SettlementReviewPanel getToken={getToken} isCurrent={isCurrent}/>
    <div className="grid min-w-0 items-start gap-6 xl:grid-cols-[minmax(320px,0.8fr)_minmax(0,1.2fr)]"><SpecialistList specialists={specialists} selectedId={selectedId} loading={query.isLoading} error={query.error instanceof Error ? query.error.message : null} onSelect={selectSpecialist}/><Card className="min-w-0"><CardHeader className="border-b border-border pb-6"><CardTitle>{selected?.name ?? "Specialist details"}</CardTitle><CardDescription className="mt-2">{selected?.description ?? "Select a specialist to view its skills."}</CardDescription></CardHeader><CardContent className="space-y-6 pt-6">{selected ? <><div className="flex flex-wrap gap-2">{selected.capabilities.map((item) => <Badge key={item} className="border-border bg-panel-secondary text-fg-secondary">{item}</Badge>)}</div>{selected.direct_invocation && selected.skills.length ? <><div className="space-y-3"><p className="text-xs font-medium uppercase tracking-[0.18em] text-muted-fg">Choose a skill</p><div className="flex flex-wrap gap-2">{selected.skills.map((item) => <Button key={item} variant={skill === item ? "secondary" : "outline"} size="sm" onClick={() => selectSkill(item)}>{humanize(item)}</Button>)}</div></div><div className="rounded-[6px] border border-border bg-white/[0.018] p-5"><div className="mb-5"><p className="text-sm font-semibold text-fg">Input details</p><p className="mt-1 text-sm text-muted-fg">Required fields are marked with an asterisk. Tables use a simple CSV format.</p></div>{skill === "monthly_actual_forecast" && <MonthlyForecastGuide/>}<SkillForm key={selected.id+":"+skill} inputs={inputs} values={values} onChange={changeValue} skill={skill}/><div className="mt-6 flex flex-wrap items-center gap-3"><Button onClick={invoke} disabled={invoking || !selected.available || requiredMissing}>{invoking ? <Loader2 className="h-4 w-4 animate-spin"/> : <Play className="h-4 w-4"/>}Run {humanize(skill)}</Button>{dashboard && <a className="text-sm font-medium text-accent underline underline-offset-4" href="#specialist-dashboard-result">View dashboard ↓</a>}{requiredMissing && <span className="text-xs text-muted-fg">Complete the required fields to run this skill.</span>}</div></div></> : <p className="rounded-[6px] border border-border bg-panel-secondary px-3 py-2 text-sm text-muted-fg">This specialist runs automatically as part of the analysis workflow.</p>}{error && <p className="rounded-[6px] border border-red-500/20 bg-red-500/10 px-3 py-2 text-sm text-red-400">{error}</p>}{result !== null && !dashboard && <><ExecutionModeBadge mode={executionMode}/>{skill === "conversion_experiment_review" ? <ConversionExperimentResult value={result}/> : <Result value={result}/> }</>}</> : <Empty>Select a specialist.</Empty>}</CardContent></Card></div>
    {dashboard && (
      <section id="specialist-dashboard-result" aria-label="Specialist dashboard result" className="min-w-0 scroll-mt-6 space-y-3">
        <ExecutionModeBadge mode={executionMode}/>
        <DashboardView dashboard={dashboard}/>
      </section>
    )}
  </div>;
}

function SpecialistUseGuide() {
  const steps = [
    { icon: MessageSquareText, title: "Ask in chat for automatic routing", detail: "Use a natural question when you want MetricTrace to select a bounded combination of specialists from actual query results." },
    { icon: Database, title: "Use this workbench for a focused check", detail: "Choose a direct specialist, paste CSV or values, then complete only the fields the selected skill needs." },
    { icon: CheckCircle2, title: "Review the returned evidence", detail: "Results are deterministic and read-only. The execution badge tells you whether an isolated worker or local fallback ran it." },
  ];
  return <section aria-labelledby="specialist-guide-title" className="rounded-[6px] border border-border bg-panel"><div className="border-b border-border px-5 py-3"><h2 id="specialist-guide-title" className="text-sm font-semibold text-fg">How to use specialists</h2><p className="mt-0.5 text-xs text-muted-fg">Choose automatic routing for an investigation, or a direct skill when you already know the focused analysis you need.</p></div><ol className="grid divide-y divide-border md:grid-cols-3 md:divide-x md:divide-y-0">{steps.map((step, index) => { const Icon = step.icon; return <li key={step.title} className="flex gap-3 px-5 py-4"><span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[5px] border border-border bg-panel-secondary text-accent"><Icon className="h-3.5 w-3.5" aria-hidden="true" /></span><div><p className="text-[11px] uppercase tracking-[0.16em] text-muted-fg">Step {index + 1}</p><h3 className="mt-1 text-[13px] font-medium text-fg">{step.title}</h3><p className="mt-1 text-[11.5px] leading-5 text-fg-secondary">{step.detail}</p></div></li>; })}</ol></section>;
}

function MonthlyForecastGuide() {
  return <section aria-label="Monthly actual forecast scope" className="mb-4 space-y-2 rounded-[6px] border border-border bg-panel-secondary p-3 text-xs leading-5 text-fg-secondary">
    <p className="font-semibold text-fg">Measured monthly actuals only</p>
    <p>Supply 6–120 contiguous closed UTC months through the last complete month before the as-of date. Forecast 1–3 months; no targets, open months, or missing values.</p>
    <p>CSV headers: <span className="break-all font-mono">month,actual,metric,unit,scope,evidence_id,kind,closed,calendar</span>. Use <strong>actual</strong>, <strong>true</strong>, and <strong>UTC</strong> for the last three fields. Scope and evidence references are caller assertions, not independently verified.</p>
    <p>Historical one-step errors compare the existing linear specialist with a last-value baseline. They do not establish future accuracy or confidence.</p>
  </section>;
}

function SkillForm({ inputs, values, onChange, onUpload: suppliedUpload, skill = "" }: { inputs: SpecialistInput[]; values: Values; onChange: (name: string, value: string) => void; onUpload?: (name: string, file?: File) => void | Promise<void>; skill?: string }) {
  const monthlyForecast = skill === "monthly_actual_forecast";
  const uploadVersion = useRef(0);
  const mounted = useRef(false);
  useLayoutEffect(() => { mounted.current = true; return () => { mounted.current = false; uploadVersion.current++; }; }, []);
  const edit = (name:string, value:string) => { uploadVersion.current++; setUploadStatus(null); onChange(name, value); };
  const [uploadStatus, setUploadStatus] = useState<{ name: string; tone: "error" | "success"; message: string } | null>(null);
  if (!inputs.length) return null;
  const handleUpload = async (name: string, file?: File) => {
    if (!file) return;
    const version = ++uploadVersion.current;
    const current = () => mounted.current && version === uploadVersion.current;
    // Choosing replacement evidence invalidates the previous answer immediately,
    // including while the local file is still being read or if validation fails.
    onChange(name, "");
    setUploadStatus(null);
    if (file.size > DIRECT_CSV_MAX_BYTES) {
      setUploadStatus({ name, tone: "error", message: "Choose a CSV file smaller than 1 MB, or paste a smaller sample." });
      return;
    }
    if (!file.name.toLowerCase().endsWith(".csv") || (file.type && file.type !== "text/csv" && file.type !== "application/vnd.ms-excel")) {
      setUploadStatus({ name, tone: "error", message: "Only .csv files can be used by this direct specialist input." });
      return;
    }
    try {
      if (suppliedUpload) await suppliedUpload(name, file);
      else { const value = (await file.text()).replace(/^\uFEFF/, ""); if (!current()) return; onChange(name, value); }
      if (!current()) return;
      setUploadStatus({ name, tone: "success", message: `${file.name} loaded locally. Review or edit the CSV before running.` });
    } catch {
      if (current()) setUploadStatus({ name, tone: "error", message: "The CSV could not be read in this browser. Paste its contents instead." });
    }
  };
  return <div className="grid gap-4 md:grid-cols-2">{inputs.map((input) => {
    const value = values[input.name] ?? (input.default == null ? "" : String(input.default));
    const csv = input.kind === "rows";
    const list = input.kind === "list";
    if (input.kind === "object") return <p key={input.name} className="md:col-span-2 text-xs text-muted-fg">{humanize(input.name)} is optional and is produced by the preceding specialist result.</p>;
    const label = input.name === "query_results" ? "Data rows" : monthlyForecast && input.name === "as_of_utc" ? "As-of UTC date (YYYY-MM-DD)" : monthlyForecast && input.name === "horizon" ? "Forecast horizon (1–3 months)" : humanize(input.name);
    return <label key={input.name} className={csv || input.name === "text" || list ? "space-y-2 md:col-span-2" : "space-y-2"}><span className="text-xs font-medium text-fg">{label}{input.required ? " *" : ""}</span>{input.kind === "boolean" ? <select value={value || "false"} onChange={(event) => edit(input.name, event.target.value)} className="h-11 w-full rounded-[6px] border border-border bg-panel-secondary px-4 text-sm text-fg"><option value="false">No</option><option value="true">Yes</option></select> : csv || input.name === "text" || list ? <Textarea className="resize-none" value={value} onChange={(event) => edit(input.name, event.target.value)} placeholder={csv ? monthlyForecast ? "month,actual,metric,unit,scope,evidence_id,kind,closed,calendar\n2025-01,100,Revenue,USD,All orders,ref-1,actual,true,UTC" : "region,revenue\nNorth,420\nSouth,280" : list ? "One value per line or comma-separated" : `Enter ${label.toLowerCase()}`} /> : <Input type={input.kind === "number" ? "number" : "text"} min={monthlyForecast && input.name === "horizon" ? 1 : undefined} max={monthlyForecast && input.name === "horizon" ? 3 : undefined} value={value} onChange={(event) => edit(input.name, event.target.value)} />}{csv && <><span className="block text-xs text-muted-fg">Paste CSV: the first row is column names. This becomes the data table for the specialist.</span><span className="flex flex-wrap items-center gap-3"><span className="inline-flex cursor-pointer rounded-[6px] border border-border bg-panel-secondary px-3 py-2 text-xs font-medium text-fg transition hover:-translate-y-0.5 hover:border-accent/50 hover:bg-accent/10">Choose CSV file<input className="sr-only" type="file" accept=".csv,text/csv" onChange={(event) => { const file = event.target.files?.[0]; event.currentTarget.value = ""; void handleUpload(input.name, file); }}/></span><span className="text-xs text-muted-fg">{monthlyForecast ? "The selected file stays in your browser. Parsed rows are sent to the authenticated MetricTrace API when you run the skill, not to a specialist worker." : "Read only in your browser; it is not uploaded or stored."}</span></span>{uploadStatus?.name === input.name && <span role={uploadStatus.tone === "error" ? "alert" : "status"} aria-live="polite" className={`block text-xs ${uploadStatus.tone === "error" ? "text-danger" : "text-success"}`}>{uploadStatus.message}</span>}</>}</label>;
  })}</div>;
}

function executionPreferenceLabel(preference: SpecialistInfo["execution_preference"]) {
  if (preference === "isolated_worker") return "Render worker preferred";
  if (preference === "pipeline") return "Chat pipeline";
  return "Local execution";
}

function SpecialistList({ specialists, selectedId, loading, error, onSelect }: { specialists: SpecialistInfo[]; selectedId: string | null; loading: boolean; error: string | null; onSelect: (id: string) => void }) {
  return <Card>
    <CardHeader className="pb-5">
      <CardTitle>Available specialists</CardTitle>
      <CardDescription className="mt-1">Direct skills accept your guided input. Pipeline roles are selected automatically in chat.</CardDescription>
    </CardHeader>
    <CardContent className="max-h-[680px] space-y-3 overflow-y-auto pt-0">
      {loading ? <p className="text-sm text-muted-fg">Loading...</p> : error ? <p className="rounded-[6px] bg-red-500/10 p-3 text-sm text-red-400">Could not load specialists: {error}</p> : specialists.map((item) => <button key={item.id} onClick={() => onSelect(item.id)} className={`w-full rounded-[6px] border p-4 text-left transition duration-200 hover:-translate-y-0.5 hover:shadow-[0_10px_24px_rgba(0,0,0,0.16)] ${selectedId === item.id ? "border-border bg-panel-secondary" : "border-border bg-panel-secondary hover:border-border hover:bg-panel-secondary"}`}>
        <div className="flex items-center justify-between gap-2"><p className="font-medium text-fg">{item.name}</p><Badge className={item.available ? "border-success/40 bg-success/10 text-success" : "border-border bg-panel-secondary text-fg/60"}>{item.available ? "Ready" : "Offline"}</Badge></div>
        <div className="mt-2 flex flex-wrap gap-1.5"><Badge variant={item.direct_invocation ? "accent" : "outline"}>{item.direct_invocation ? "Direct workbench" : "Automatic in chat"}</Badge><Badge variant="outline">{executionPreferenceLabel(item.execution_preference)}</Badge>{item.skills.length > 0 && <Badge variant="outline">{item.skills.length} skill{item.skills.length === 1 ? "" : "s"}</Badge>}</div>
        <p className="mt-2 text-xs text-muted-fg line-clamp-2">{item.description}</p>
      </button>)}
    </CardContent>
  </Card>;
}
function Metric({ label, value, icon: Icon }: { label: string; value: string; icon: React.ComponentType<{ className?: string }> }) { return <div className="rounded-[6px] border border-border bg-panel-secondary px-4 py-3 transition duration-200 hover:-translate-y-0.5 hover:border-border"><div className="flex items-center gap-2"><Icon className="h-4 w-4 text-accent"/><span className="text-[10px] uppercase tracking-[0.2em] text-muted-fg">{label}</span></div><p className="mt-2 text-sm font-semibold text-fg">{value}</p></div>; }
function ExecutionModeBadge({ mode }: { mode: "isolated_worker" | "local" | "local_fallback" | null }) { const label = mode === "isolated_worker" ? "Executed in isolated Render worker" : mode === "local_fallback" ? "Executed locally after worker fallback" : "Executed locally"; const className = mode === "isolated_worker" ? "border-info/30 bg-info/10 text-info" : mode === "local_fallback" ? "border-warning/30 bg-warning/10 text-warning" : "border-border bg-panel-secondary text-fg-secondary"; return <div className="flex items-center gap-2"><Badge className={className}>Execution</Badge><span className="text-xs text-muted-fg">{label}</span></div>; }
function Result({ value }: { value: unknown }) { return <pre className="overflow-x-auto rounded-[6px] border border-border bg-panel-secondary p-4 text-xs leading-5 text-fg/90">{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</pre>; }
function Empty({ children }: { children: React.ReactNode }) { return <div className="rounded-[6px] border border-dashed border-border px-4 py-10 text-center text-sm text-muted-fg">{children}</div>; }
