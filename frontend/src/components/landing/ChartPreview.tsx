"use client";

import {
  BarChart, Bar, LineChart, Line, PieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Area, AreaChart,
} from "recharts";
import { TrendingUp, TrendingDown, BarChart2, Activity, PieChart as PieIcon, ArrowUpRight } from "lucide-react";

/* ─── Static demo data ─────────────────────────────────────────────── */

const REVENUE = [
  { q: "Q1 '23", val: 1.2 }, { q: "Q2 '23", val: 1.5 },
  { q: "Q3 '23", val: 1.4 }, { q: "Q4 '23", val: 1.9 },
  { q: "Q1 '24", val: 2.1 }, { q: "Q2 '24", val: 1.8 },
  { q: "Q3 '24", val: 2.4 }, { q: "Q4 '24", val: 2.9 },
];

const CHURN = [
  { month: "Jul", rate: 4.2 }, { month: "Aug", rate: 3.9 },
  { month: "Sep", rate: 4.6 }, { month: "Oct", rate: 5.1 },
  { month: "Nov", rate: 4.8 }, { month: "Dec", rate: 3.7 },
  { month: "Jan", rate: 3.2 }, { month: "Feb", rate: 2.9 },
];

const CHANNELS = [
  { name: "Direct",    value: 34 },
  { name: "Organic",   value: 27 },
  { name: "Paid",      value: 21 },
  { name: "Referral",  value: 11 },
  { name: "Social",    value: 7  },
];

const PIE_COLORS = ["#60a5fa", "#fcba49", "#4ade80", "#a78bfa", "#f87171"];

const AXIS = { fill: "#6b7a99", fontSize: 11 };
const GRID = "rgba(255,255,255,0.055)";
const TT   = {
  background: "rgba(10,14,28,0.97)",
  border: "1px solid rgba(255,255,255,0.1)",
  borderRadius: 12,
  padding: "8px 12px",
  fontSize: 12,
  color: "#e8edf4",
};

/* ─── Metric tile ───────────────────────────────────────────────────── */
function MetricTile({
  label, value, change, up, color,
}: { label: string; value: string; change: string; up: boolean; color: string }) {
  const bar = { accent: "from-accent/60 via-accent/30 to-transparent", blue: "from-blue/60 via-blue/30 to-transparent", green: "from-success/60 via-success/30 to-transparent" }[color] ?? "";
  const val = { accent: "text-accent", blue: "text-blue", green: "text-success" }[color] ?? "text-fg";
  return (
    <div className="relative overflow-hidden rounded-2xl border border-white/8 bg-[rgba(14,19,36,0.9)] p-5">
      <div className={`absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r ${bar}`} />
      <p className="text-[10px] uppercase tracking-[0.2em] text-muted-fg">{label}</p>
      <p className={`mt-2 text-3xl font-semibold ${val}`}>{value}</p>
      <div className={`mt-1.5 flex items-center gap-1 text-xs font-medium ${up ? "text-success" : "text-danger"}`}>
        {up ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
        {change}
      </div>
    </div>
  );
}

/* ─── Main export ──────────────────────────────────────────────────── */
export function ChartPreview() {
  return (
    <section className="mb-24">
      <div className="mb-10 text-center">
        <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-blue/20 bg-blue/8 px-4 py-1.5">
          <BarChart2 className="h-3.5 w-3.5 text-blue" />
          <span className="text-xs font-medium text-blue">Live output preview</span>
        </div>
        <h2 className="text-3xl font-semibold text-fg md:text-4xl">
          Ask a question. Get a chart.
        </h2>
        <p className="mx-auto mt-3 max-w-xl text-base text-fg/58">
          Every answer comes back as charts, tables, and a written narrative — all grounded in the SQL that produced it.
        </p>
      </div>

      {/* Simulated query result card */}
      <div className="overflow-hidden rounded-3xl border border-white/8 bg-[rgba(14,19,36,0.92)] shadow-card backdrop-blur-xl">

        {/* Fake question bar */}
        <div className="flex items-center gap-3 border-b border-white/8 bg-[rgba(10,14,26,0.6)] px-6 py-4">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-accent/25 bg-accent/10">
            <span className="text-[11px] font-bold text-accent">Q</span>
          </div>
          <p className="text-sm text-fg/80 italic">&ldquo;How has revenue trended over the last 8 quarters, and what&apos;s driving churn?&rdquo;</p>
          <div className="ml-auto flex items-center gap-1.5 rounded-full border border-success/20 bg-success/8 px-2.5 py-1">
            <span className="h-1.5 w-1.5 rounded-full bg-success" />
            <span className="text-[10px] font-medium text-success">Answered in 3.2s</span>
          </div>
        </div>

        {/* Metric summary row */}
        <div className="grid grid-cols-3 gap-4 border-b border-white/8 p-5">
          <MetricTile label="Total Revenue (TTM)"  value="$9.1M"  change="+22% YoY"      up={true}  color="accent" />
          <MetricTile label="Avg Quarterly Growth" value="18.4%"  change="+4.2pp vs prior" up={true}  color="blue"   />
          <MetricTile label="Churn Rate (latest)"  value="2.9%"   change="-1.3pp MoM"     up={false} color="green"  />
        </div>

        {/* Charts row */}
        <div className="grid gap-px bg-white/[0.04] lg:grid-cols-3">

          {/* Revenue trend — area chart */}
          <div className="bg-[rgba(14,19,36,0.92)] p-5">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Activity className="h-3.5 w-3.5 text-accent/70" />
                <p className="text-xs font-medium text-fg/80">Revenue trend (quarterly)</p>
              </div>
              <span className="flex items-center gap-1 text-[10px] font-medium text-success">
                <ArrowUpRight className="h-3 w-3" /> +141%
              </span>
            </div>
            <div className="h-[180px]">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={REVENUE}>
                  <defs>
                    <linearGradient id="revGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%"   stopColor="#fcba49" stopOpacity={0.3} />
                      <stop offset="100%" stopColor="#fcba49" stopOpacity={0.0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke={GRID} strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="q" tick={AXIS} axisLine={false} tickLine={false} />
                  <YAxis tick={AXIS} axisLine={false} tickLine={false} tickFormatter={(v) => `$${v}M`} />
                  <Tooltip contentStyle={TT} formatter={(v: number) => [`$${v}M`, "Revenue"]} />
                  <Area type="monotone" dataKey="val" stroke="#fcba49" strokeWidth={2.5} fill="url(#revGrad)" dot={{ r: 3, fill: "#fcba49", strokeWidth: 0 }} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Churn rate — bar chart */}
          <div className="bg-[rgba(14,19,36,0.92)] p-5">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <BarChart2 className="h-3.5 w-3.5 text-blue/70" />
                <p className="text-xs font-medium text-fg/80">Monthly churn rate (%)</p>
              </div>
              <span className="flex items-center gap-1 text-[10px] font-medium text-success">
                <TrendingDown className="h-3 w-3 text-success" /> Improving
              </span>
            </div>
            <div className="h-[180px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={CHURN} barCategoryGap="32%">
                  <CartesianGrid stroke={GRID} strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="month" tick={AXIS} axisLine={false} tickLine={false} />
                  <YAxis tick={AXIS} axisLine={false} tickLine={false} tickFormatter={(v) => `${v}%`} domain={[0, 6]} />
                  <Tooltip contentStyle={TT} formatter={(v: number) => [`${v}%`, "Churn"]} />
                  <Bar dataKey="rate" fill="#60a5fa" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Revenue by channel — donut */}
          <div className="bg-[rgba(14,19,36,0.92)] p-5">
            <div className="mb-3 flex items-center gap-2">
              <PieIcon className="h-3.5 w-3.5 text-purple/70" />
              <p className="text-xs font-medium text-fg/80">Revenue by channel</p>
            </div>
            <div className="flex items-center gap-4">
              <div className="h-[160px] w-[160px] shrink-0">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Tooltip contentStyle={TT} formatter={(v: number) => [`${v}%`, "Share"]} />
                    <Pie data={CHANNELS} dataKey="value" nameKey="name" outerRadius={76} innerRadius={42} paddingAngle={2}>
                      {CHANNELS.map((_, i) => (
                        <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="flex flex-col gap-2">
                {CHANNELS.map(({ name, value }, i) => (
                  <div key={name} className="flex items-center gap-2">
                    <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: PIE_COLORS[i % PIE_COLORS.length] }} />
                    <span className="text-[11px] text-muted-fg">{name}</span>
                    <span className="ml-auto pl-3 text-[11px] font-medium text-fg/70">{value}%</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* SQL evidence strip */}
        <div className="border-t border-white/8 bg-[rgba(8,12,24,0.7)]">
          <div className="flex items-start gap-3 px-6 py-4">
            <div className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded border border-blue/20 bg-blue/8">
              <span className="font-mono text-[9px] font-bold text-blue">SQL</span>
            </div>
            <pre className="flex-1 overflow-x-auto font-mono text-[11px] leading-6 text-fg/50">
{`SELECT date_trunc('quarter', order_date) AS q,
       SUM(revenue) AS val
FROM   orders
WHERE  order_date >= NOW() - INTERVAL '2 years'
GROUP  BY 1 ORDER BY 1`}
            </pre>
            <div className="flex shrink-0 items-center gap-1.5 self-start rounded-full border border-success/20 bg-success/8 px-2.5 py-1">
              <span className="h-1.5 w-1.5 rounded-full bg-success" />
              <span className="text-[10px] font-medium text-success">8 rows</span>
            </div>
          </div>
        </div>
      </div>

      {/* Caption */}
      <p className="mt-4 text-center text-xs text-muted-fg/60">
        Simulated output — your real data replaces this when you connect a database
      </p>
    </section>
  );
}
