"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertCircle, Zap, ChevronDown,
  TrendingUp, Database, Sparkles, BarChart2, PieChart, Activity,
  ArrowRight, FileText,
} from "lucide-react";
import {
  BarChart, Bar, LineChart, Line, PieChart as RechartsPie, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from "recharts";
import { useChatStore } from "@/stores/chatStore";
import { useStreamingQuery } from "@/hooks/useStreamingQuery";
import { usePdfQuery } from "@/hooks/usePdfQuery";
import { QueryInput } from "./QueryInput";
import { MessageBubble } from "./MessageBubble";
import { ThinkingSteps } from "./ThinkingSteps";
import { ResultsPanel } from "@/components/results/ResultsPanel";
import { PdfUploadButton } from "./PdfUploadButton";

/* ─── Demo chart data ─────────────────────────────────────────────── */

const REVENUE_DATA = [
  { month: "Jan", revenue: 42000 },
  { month: "Feb", revenue: 51000 },
  { month: "Mar", revenue: 47000 },
  { month: "Apr", revenue: 63000 },
  { month: "May", revenue: 58000 },
  { month: "Jun", revenue: 71000 },
  { month: "Jul", revenue: 68000 },
];

const TREND_DATA = [
  { week: "W1", orders: 320, returns: 28 },
  { week: "W2", orders: 410, returns: 35 },
  { week: "W3", orders: 380, returns: 22 },
  { week: "W4", orders: 490, returns: 41 },
  { week: "W5", orders: 520, returns: 38 },
  { week: "W6", orders: 475, returns: 29 },
];

const PRODUCT_MIX = [
  { name: "Electronics",  value: 38 },
  { name: "Apparel",      value: 24 },
  { name: "Home & Garden",value: 19 },
  { name: "Sports",       value: 12 },
  { name: "Other",        value: 7  },
];

const PIE_COLORS = ["#60a5fa", "#fcba49", "#4ade80", "#a78bfa", "#f87171"];

const AXIS_TICK  = { fill: "#6b7a99", fontSize: 11 };
const GRID_LINE  = "rgba(255,255,255,0.055)";
const TOOLTIP_STYLE = {
  background: "rgba(10,14,28,0.97)",
  border: "1px solid rgba(255,255,255,0.1)",
  borderRadius: 12,
  padding: "8px 12px",
  fontSize: 12,
  color: "#e8edf4",
};

/* ─── Metric tiles ────────────────────────────────────────────────── */
const METRICS = [
  { label: "Total Revenue",  value: "$4.1M",  change: "+18%", up: true,  color: "accent"  },
  { label: "Avg Order Value",value: "$127",   change: "+6%",  up: true,  color: "blue"    },
  { label: "Return Rate",    value: "7.4%",   change: "-2.1%",up: false, color: "success" },
];

/* ─── Example queries ─────────────────────────────────────────────── */
const EXAMPLE_QUERIES = [
  { text: "Why did profit drop last month?",          icon: TrendingUp,  color: "text-accent",  bg: "bg-accent/8",  border: "border-accent/20"  },
  { text: "Which products have the highest return rate?", icon: AlertCircle, color: "text-blue",   bg: "bg-blue/8",    border: "border-blue/20"    },
  { text: "What if we increase prices by 10%?",       icon: Sparkles,    color: "text-purple",  bg: "bg-purple/8",  border: "border-purple/20"  },
  { text: "Show me anomalies in this week's orders",  icon: Database,    color: "text-success", bg: "bg-success/8", border: "border-success/20" },
];

/* ─── Component ───────────────────────────────────────────────────── */

export function ChatInterface() {
  const { messages, addMessage, activeConnectionId } = useChatStore();
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const shouldStickRef = useRef(true);
  const [autoScroll, setAutoScroll] = useState(true);
  const [pdfPanelOpen, setPdfPanelOpen] = useState(false);

  const { runQuery, isStreaming: isQueryStreaming, currentSteps: querySteps, currentResults: queryResults, currentDashboard: queryDashboard } = useStreamingQuery();
  const { runPdfQuery, isStreaming: isPdfStreaming, currentSteps: pdfSteps, currentResults: pdfResults, currentDashboard: pdfDashboard } = usePdfQuery();

  const isStreaming    = isQueryStreaming || isPdfStreaming;
  const currentSteps   = isPdfStreaming ? pdfSteps   : querySteps;
  const currentResults = isPdfStreaming ? pdfResults : queryResults;
  const currentDashboard = isPdfStreaming ? pdfDashboard : queryDashboard;

  useEffect(() => {
    if (!autoScroll || !shouldStickRef.current) return;
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, currentSteps, currentResults, currentDashboard, autoScroll]);

  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const onScroll = () => {
      const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
      const near = dist < 120;
      shouldStickRef.current = near;
      setAutoScroll(near);
    };
    onScroll();
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => el.removeEventListener("scroll", onScroll);
  }, [messages, currentSteps, currentResults]);

  const handleSubmit = async (question: string) => {
    if (!activeConnectionId) return;
    setPdfPanelOpen(false);
    shouldStickRef.current = true;
    setAutoScroll(true);
    addMessage({ role: "user", content: question });
    await runQuery(question, activeConnectionId);
  };

  const handlePdfUpload = async (file: File) => {
    if (!activeConnectionId) return;
    setPdfPanelOpen(false);
    shouldStickRef.current = true;
    setAutoScroll(true);
    await runPdfQuery(file, activeConnectionId);
  };

  const isEmpty = messages.length === 0;

  return (
    <div className="flex h-full flex-col">
      <div
        ref={scrollContainerRef}
        className="flex-1 overflow-y-auto px-4 py-6 md:px-6 lg:px-8"
      >
        {/* ── Empty state ─────────────────────────────────── */}
        {isEmpty && (
          <div className="mx-auto max-w-5xl space-y-8 pb-6">

            {/* Greeting header */}
            <div className="pt-4 text-center">
              <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-accent/20 bg-accent/8 px-4 py-1.5">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
                <span className="text-xs font-medium text-accent">Connected to MetricTrace</span>
              </div>
              <h1 className="text-3xl font-semibold text-fg md:text-4xl">
                Ask a question, get the proof.
              </h1>
              <p className="mx-auto mt-3 max-w-lg text-base text-fg/55">
                Type a business question below — MetricTrace runs the SQL, shows the charts, and explains what it found.
              </p>
            </div>

            {/* ── Live demo preview ─────────────────────── */}
            <div className="overflow-hidden rounded-2xl border border-white/8 bg-[rgba(14,19,36,0.92)] shadow-card backdrop-blur-xl">
              {/* Demo header */}
              <div className="flex items-center justify-between border-b border-white/8 px-5 py-4">
                <div className="flex items-center gap-2.5">
                  <div className="flex h-7 w-7 items-center justify-center rounded-lg border border-blue/25 bg-blue/10">
                    <BarChart2 className="h-3.5 w-3.5 text-blue" />
                  </div>
                  <div>
                    <p className="text-sm font-semibold text-fg">Example output</p>
                    <p className="text-[11px] text-muted-fg">This is what your analysis will look like</p>
                  </div>
                </div>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/5 px-2.5 py-1 text-[10px] text-muted-fg">
                  Demo data
                </span>
              </div>

              {/* Metric tiles */}
              <div className="grid grid-cols-3 gap-px border-b border-white/8 bg-white/[0.04]">
                {METRICS.map(({ label, value, change, up, color }) => {
                  const colorMap: Record<string, { val: string; change: string; bar: string }> = {
                    accent:  { val: "text-accent",  change: up ? "text-success" : "text-danger", bar: "from-accent/50 to-transparent"  },
                    blue:    { val: "text-blue",    change: up ? "text-success" : "text-danger", bar: "from-blue/50 to-transparent"    },
                    success: { val: "text-success", change: up ? "text-success" : "text-danger", bar: "from-success/50 to-transparent" },
                  };
                  const c = colorMap[color];
                  return (
                    <div key={label} className="relative overflow-hidden bg-[rgba(14,19,36,0.92)] p-4">
                      <div className={`absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r ${c.bar}`} />
                      <p className="text-[10px] uppercase tracking-[0.2em] text-muted-fg">{label}</p>
                      <p className={`mt-1.5 text-2xl font-semibold ${c.val}`}>{value}</p>
                      <span className={`text-xs font-medium ${c.change}`}>{change} vs last period</span>
                    </div>
                  );
                })}
              </div>

              {/* Charts row */}
              <div className="grid gap-px bg-white/[0.04] lg:grid-cols-3">

                {/* Bar chart — Revenue by month */}
                <div className="bg-[rgba(14,19,36,0.92)] p-4">
                  <div className="mb-3 flex items-center gap-2">
                    <BarChart2 className="h-3.5 w-3.5 text-blue/70" />
                    <p className="text-xs font-medium text-fg/80">Revenue by month</p>
                  </div>
                  <div className="h-[160px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={REVENUE_DATA} barCategoryGap="30%">
                        <CartesianGrid stroke={GRID_LINE} strokeDasharray="3 3" vertical={false} />
                        <XAxis dataKey="month" tick={AXIS_TICK} axisLine={false} tickLine={false} />
                        <YAxis tick={AXIS_TICK} axisLine={false} tickLine={false} tickFormatter={(v) => `$${(v/1000).toFixed(0)}k`} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v: number) => [`$${v.toLocaleString()}`, "Revenue"]} />
                        <Bar dataKey="revenue" fill="#60a5fa" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                {/* Line chart — Orders vs Returns */}
                <div className="bg-[rgba(14,19,36,0.92)] p-4">
                  <div className="mb-3 flex items-center gap-2">
                    <Activity className="h-3.5 w-3.5 text-accent/70" />
                    <p className="text-xs font-medium text-fg/80">Orders vs returns</p>
                  </div>
                  <div className="h-[160px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={TREND_DATA}>
                        <CartesianGrid stroke={GRID_LINE} strokeDasharray="3 3" vertical={false} />
                        <XAxis dataKey="week" tick={AXIS_TICK} axisLine={false} tickLine={false} />
                        <YAxis tick={AXIS_TICK} axisLine={false} tickLine={false} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Line type="monotone" dataKey="orders"  stroke="#fcba49" strokeWidth={2} dot={{ r: 2.5, fill: "#fcba49", strokeWidth: 0 }} />
                        <Line type="monotone" dataKey="returns" stroke="#f87171" strokeWidth={2} dot={{ r: 2.5, fill: "#f87171", strokeWidth: 0 }} strokeDasharray="4 3" />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="mt-2 flex gap-4">
                    <span className="flex items-center gap-1.5 text-[10px] text-muted-fg"><span className="inline-block h-0.5 w-4 rounded bg-accent" />Orders</span>
                    <span className="flex items-center gap-1.5 text-[10px] text-muted-fg"><span className="inline-block h-0.5 w-4 rounded bg-danger" style={{backgroundImage:"repeating-linear-gradient(90deg,#f87171 0,#f87171 4px,transparent 4px,transparent 7px)"}} />Returns</span>
                  </div>
                </div>

                {/* Pie chart — Product mix */}
                <div className="bg-[rgba(14,19,36,0.92)] p-4">
                  <div className="mb-3 flex items-center gap-2">
                    <PieChart className="h-3.5 w-3.5 text-purple/70" />
                    <p className="text-xs font-medium text-fg/80">Revenue by category</p>
                  </div>
                  <div className="flex items-center gap-4">
                    <div className="h-[140px] w-[140px] shrink-0">
                      <ResponsiveContainer width="100%" height="100%">
                        <RechartsPie>
                          <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v: number) => [`${v}%`, "Share"]} />
                          <Pie data={PRODUCT_MIX} dataKey="value" nameKey="name" outerRadius={68} innerRadius={36} paddingAngle={2}>
                            {PRODUCT_MIX.map((_, i) => (
                              <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                            ))}
                          </Pie>
                        </RechartsPie>
                      </ResponsiveContainer>
                    </div>
                    <div className="flex flex-col gap-1.5">
                      {PRODUCT_MIX.map(({ name, value }, i) => (
                        <div key={name} className="flex items-center gap-2">
                          <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: PIE_COLORS[i % PIE_COLORS.length] }} />
                          <span className="text-[10px] text-muted-fg">{name}</span>
                          <span className="ml-auto text-[10px] font-medium text-fg/70">{value}%</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>

              {/* CTA footer */}
              <div className="border-t border-white/8 bg-[rgba(10,14,26,0.6)] px-5 py-3">
                <p className="text-[11px] text-muted-fg/70">
                  ✦ Connect your database and ask a question to get charts like these from your own data
                </p>
              </div>
            </div>

            {/* ── Try these queries ──────────────────────── */}
            <div>
              <p className="mb-3 text-[11px] font-semibold uppercase tracking-[0.22em] text-muted-fg/60">
                Try asking
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                {EXAMPLE_QUERIES.map(({ text, icon: Icon, color, bg, border }) => (
                  <button
                    key={text}
                    onClick={() => handleSubmit(text)}
                    disabled={!activeConnectionId}
                    className={`group flex items-center gap-3 rounded-2xl border ${border} ${bg} px-4 py-3.5 text-left transition-all hover:scale-[1.01] hover:shadow-card disabled:cursor-not-allowed disabled:opacity-40`}
                  >
                    <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border ${border} ${bg}`}>
                      <Icon className={`h-3.5 w-3.5 ${color}`} />
                    </div>
                    <span className="flex-1 text-sm leading-6 text-fg/85">{text}</span>
                    <ArrowRight className={`h-4 w-4 shrink-0 ${color} opacity-0 transition group-hover:opacity-100`} />
                  </button>
                ))}
              </div>
            </div>

            {/* ── How it works strip ─────────────────────── */}
            <div className="grid grid-cols-4 gap-3">
              {[
                { step: "1", label: "Connect DB",    desc: "Link your Postgres, MySQL, or Snowflake database",  color: "text-blue",   bg: "bg-blue/8",    border: "border-blue/20"   },
                { step: "2", label: "Ask a question",desc: "Type any business question in plain English",        color: "text-accent", bg: "bg-accent/8",  border: "border-accent/20" },
                { step: "3", label: "See the SQL",   desc: "MetricTrace writes and runs the query for you",     color: "text-purple", bg: "bg-purple/8",  border: "border-purple/20" },
                { step: "4", label: "Get a chart",   desc: "Results come back as charts, tables, and insights", color: "text-success",bg: "bg-success/8", border: "border-success/20"},
              ].map(({ step, label, desc, color, bg, border }) => (
                <div key={step} className={`rounded-2xl border ${border} ${bg} p-4`}>
                  <span className={`text-2xl font-bold ${color}`}>{step}</span>
                  <p className="mt-2 text-[13px] font-semibold text-fg">{label}</p>
                  <p className="mt-1 text-[11px] leading-5 text-fg/50">{desc}</p>
                </div>
              ))}
            </div>

            {/* No connection warning */}
            {!activeConnectionId && (
              <div className="flex items-center gap-3 rounded-2xl border border-warning/20 bg-warning/8 px-5 py-4">
                <AlertCircle className="h-4 w-4 shrink-0 text-warning" />
                <p className="text-sm text-fg/75">
                  Connect a database first — go to{" "}
                  <a href="/connections" className="font-medium text-warning underline underline-offset-2">Connections</a>{" "}
                  to get started.
                </p>
              </div>
            )}
          </div>
        )}

        {/* ── Active conversation ──────────────────────────── */}
        {!isEmpty && (
          <div className="mx-auto max-w-4xl space-y-4">
            {messages.map((message) => (
              <MessageBubble key={message.id} message={message} />
            ))}
          </div>
        )}

        {/* Streaming state */}
        <div className="mx-auto mt-4 max-w-4xl space-y-4">
          {isStreaming && <ThinkingSteps steps={currentSteps} />}
          {currentResults && (
            <ResultsPanel results={currentResults} dashboard={currentDashboard} />
          )}
        </div>

        {/* Jump-to-bottom pill */}
        {isStreaming && !autoScroll && (
          <div className="sticky bottom-4 mt-4 flex justify-center">
            <button
              onClick={() => {
                shouldStickRef.current = true;
                setAutoScroll(true);
                messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
              }}
              className="inline-flex items-center gap-2 rounded-full border border-white/14 bg-[rgba(10,15,28,0.96)] px-4 py-2 text-xs text-fg shadow-card backdrop-blur transition hover:border-white/20"
            >
              <ChevronDown className="h-3.5 w-3.5" />
              Jump to latest
            </button>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* ── Input bar ───────────────────────────────────────── */}
      <div className="border-t border-white/8 bg-[rgba(8,12,24,0.88)] px-4 py-4 backdrop-blur-2xl md:px-6 lg:px-8">
        <div className="mx-auto max-w-4xl space-y-3">
          {/* PDF upload panel (toggled by paperclip) */}
          {pdfPanelOpen && (
            <PdfUploadButton
              onUpload={handlePdfUpload}
              isStreaming={isStreaming}
              disabled={!activeConnectionId}
              onClose={() => setPdfPanelOpen(false)}
            />
          )}
          <QueryInput
            onSubmit={handleSubmit}
            disabled={isStreaming || !activeConnectionId}
            onPdfClick={() => setPdfPanelOpen((o) => !o)}
            pdfActive={pdfPanelOpen}
            placeholder={
              !activeConnectionId
                ? "Connect a database first…"
                : "Ask a business question — or click 📎 to upload a PDF"
            }
          />
        </div>
      </div>
    </div>
  );
}
