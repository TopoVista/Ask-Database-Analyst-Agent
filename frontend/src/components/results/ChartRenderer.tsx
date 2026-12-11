"use client";

import {
  BarChart, Bar, CartesianGrid, ResponsiveContainer, Tooltip,
  XAxis, YAxis, LineChart, Line, ScatterChart, Scatter,
  PieChart, Pie, Cell, Area, AreaChart,
} from "recharts";
import { AlertTriangle, BarChart3, TrendingUp } from "lucide-react";
import type { ChartSpec } from "@/types/agent";
import { cn } from "@/lib/utils";

/* ─── Design tokens ─────────────────────────────────────────────── */

const AXIS_TICK  = { fill: "#8b9bb8", fontSize: 11 };
const AXIS_NUMBERS = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
const formatAxisNumber = (value: number) => AXIS_NUMBERS.format(value);
const formatCategory = (value: unknown) => {
  const label = String(value ?? "");
  return label.length > 18 ? label.slice(0, 17) + "…" : label;
};
const GRID_LINE  = "rgba(255,255,255,0.055)";
const TOOLTIP_STYLE = {
  background: "rgba(10,14,28,0.97)",
  border: "1px solid rgba(255,255,255,0.1)",
  borderRadius: 14,
  boxShadow: "0 8px 32px rgba(0,0,0,0.4)",
  padding: "10px 14px",
  fontSize: 12,
  color: "#e8edf4",
};
const CURSOR_STYLE = { fill: "rgba(255,255,255,0.03)" };

const PALETTE   = ["#60a5fa", "#fcba49", "#4ade80", "#a78bfa", "#f87171", "#34d399"];
const LINE_COLOR  = "#fcba49";   // amber
const BAR_COLOR   = "#60a5fa";   // blue
const AREA_FILL   = "rgba(96,165,250,0.12)";
const AREA_STROKE = "#60a5fa";

/* ─── Helpers ───────────────────────────────────────────────────── */

function getChartData(rows: Record<string, unknown>[]) {
  return rows.map((r) => ({ ...r }));
}

function inferNumericKeys(rows: Record<string, unknown>[]) {
  const first = rows[0] ?? {};
  return Object.keys(first).filter(
    (k) => Number.isFinite(Number(first[k])) && first[k] !== ""
  );
}

/* ─── Sub-components ────────────────────────────────────────────── */

function HeadlineMetric({ label, value }: { label: string; value: unknown }) {
  const display =
    typeof value === "number"
      ? value.toLocaleString()
      : String(value ?? "—");

  const isNull = value === null || value === undefined || value === "";

  return (
    <div className="flex h-[220px] flex-col justify-center px-6">
      <p className="text-[10px] uppercase tracking-[0.26em] text-muted-fg">Headline metric</p>
      <p className={cn(
        "mt-4 text-6xl font-semibold tracking-tight",
        isNull ? "text-muted-fg" : "metric-value"
      )}>
        {isNull ? "—" : display}
      </p>
      <p className="mt-3 text-sm text-muted-fg/70">
        A single-row result is clearer as a metric card.
      </p>
      {label ? (
        <p className="mt-3 text-[10px] uppercase tracking-[0.26em] text-muted-fg">{label}</p>
      ) : null}
    </div>
  );
}

function ChartCaption({ spec, showTitle }: { spec: ChartSpec; showTitle: boolean }) {
  return (
    <div className="flex min-w-0 items-start gap-2 px-3 pb-2 sm:gap-3 sm:px-5">
      <TrendingUp className="mt-0.5 h-4 w-4 shrink-0 text-blue/60" />
      <div className="min-w-0 break-words">
        {showTitle && spec.title && <p className="text-sm font-medium text-fg">{spec.title}</p>}
        {spec.rationale && (
          <p className="mt-0.5 text-xs leading-5 text-muted-fg/70">{spec.rationale}</p>
        )}
      </div>
    </div>
  );
}

function EmptyChart({ message }: { message: string }) {
  return (
    <div className="flex h-[200px] flex-col items-center justify-center gap-3 px-6">
      <div className="flex h-10 w-10 items-center justify-center rounded-[6px] border border-border bg-white/5">
        <BarChart3 className="h-4 w-4 text-muted-fg" />
      </div>
      <p className="text-center text-sm text-muted-fg">{message}</p>
    </div>
  );
}

/* ─── Main export ───────────────────────────────────────────────── */

export function ChartRenderer({
  rows,
  chartSpec,
  showTitle = true,
}: {
  rows: Record<string, unknown>[];
  chartSpec?: ChartSpec | null;
  showTitle?: boolean;
}) {
  if (!rows.length) {
    return <EmptyChart message="No chart preview — this result returned no rows." />;
  }

  const chartData   = getChartData(rows);
  const numericKeys = inferNumericKeys(rows);
  const catKey      = Object.keys(rows[0] ?? {}).find((k) => !numericKeys.includes(k));

  if (!numericKeys.length && chartSpec?.chart_type !== "bar") {
    return <EmptyChart message="No numeric fields found — data is not in a chartable shape." />;
  }

  const spec: ChartSpec = chartSpec ?? {
    chart_type:
      rows.length === 1 && numericKeys.length === 1
        ? "metric"
        : chartData.length > 1
          ? "line"
          : "bar",
    x: catKey ?? null,
    y: numericKeys[0] ?? null,
    title: "Query result",
    rationale: "",
  };

  const metricKey = spec.y && numericKeys.includes(spec.y) ? spec.y : numericKeys[0];
  const xAxisKey  = spec.x && spec.x in (rows[0] ?? {}) ? spec.x : (catKey ?? metricKey);

  /* Metric card */
  if (spec.chart_type === "metric") {
    return (
      <div className="rounded-[6px] border border-border bg-[rgba(12,17,32,0.9)]">
        <HeadlineMetric label={spec.title} value={rows[0]?.[metricKey]} />
      </div>
    );
  }

  /* Table defer */
  if (spec.chart_type === "table") {
    return (
      <div className="rounded-[6px] border border-border bg-[rgba(12,17,32,0.9)]">
        {(showTitle && spec.title) || spec.rationale ? <ChartCaption spec={spec} showTitle={showTitle} /> : null}
        <div className="flex h-[120px] items-center justify-center text-sm text-muted-fg px-5">
          Best viewed in the table below.
        </div>
      </div>
    );
  }

  let chart: React.ReactNode;

  switch (spec.chart_type) {
    case "scatter":
      chart = (
        <ScatterChart>
          <CartesianGrid stroke={GRID_LINE} strokeDasharray="3 3" />
          <XAxis type="number" dataKey={xAxisKey} tick={AXIS_TICK} tickFormatter={formatAxisNumber} />
          <YAxis type="number" dataKey={metricKey} tick={AXIS_TICK} tickFormatter={formatAxisNumber} width={45} />
          <Tooltip contentStyle={TOOLTIP_STYLE} cursor={CURSOR_STYLE} />
          <Scatter data={chartData} fill={BAR_COLOR} />
        </ScatterChart>
      );
      break;

    case "pie":
      chart = (
        <PieChart>
          <Tooltip contentStyle={TOOLTIP_STYLE} />
          <Pie
            data={chartData}
            dataKey={metricKey}
            nameKey={xAxisKey}
            outerRadius="72%"
            innerRadius="34%"
            paddingAngle={2}
          >
            {chartData.map((_, i) => (
              <Cell key={i} fill={PALETTE[i % PALETTE.length]} />
            ))}
          </Pie>
        </PieChart>
      );
      break;

    case "bar":
      chart = (
        <BarChart data={chartData} barCategoryGap="28%">
          <CartesianGrid stroke={GRID_LINE} strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey={xAxisKey} tick={AXIS_TICK} tickFormatter={formatCategory} tickMargin={8} minTickGap={9} axisLine={false} tickLine={false} />
          <YAxis tick={AXIS_TICK} tickFormatter={formatAxisNumber} width={45} axisLine={false} tickLine={false} />
          <Tooltip contentStyle={TOOLTIP_STYLE} cursor={CURSOR_STYLE} />
          <Bar dataKey={metricKey} fill={BAR_COLOR} radius={[6, 6, 0, 0]} maxBarSize={56} />
        </BarChart>
      );
      break;

    case "area":
      chart = (
        <AreaChart data={chartData}>
          <defs>
            <linearGradient id="areaGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%"   stopColor={AREA_STROKE} stopOpacity={0.3} />
              <stop offset="100%" stopColor={AREA_STROKE} stopOpacity={0.0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke={GRID_LINE} strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey={xAxisKey} tick={AXIS_TICK} tickFormatter={formatCategory} tickMargin={8} minTickGap={9} axisLine={false} tickLine={false} />
          <YAxis tick={AXIS_TICK} tickFormatter={formatAxisNumber} width={45} axisLine={false} tickLine={false} />
          <Tooltip contentStyle={TOOLTIP_STYLE} cursor={CURSOR_STYLE} />
          <Area
            type="monotone"
            dataKey={metricKey}
            stroke={AREA_STROKE}
            strokeWidth={2.5}
            fill="url(#areaGradient)"
            dot={false}
          />
        </AreaChart>
      );
      break;

    case "line":
    default:
      chart = (
        <LineChart data={chartData}>
          <CartesianGrid stroke={GRID_LINE} strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey={xAxisKey} tick={AXIS_TICK} tickFormatter={formatCategory} tickMargin={8} minTickGap={9} axisLine={false} tickLine={false} />
          <YAxis tick={AXIS_TICK} tickFormatter={formatAxisNumber} width={45} axisLine={false} tickLine={false} />
          <Tooltip contentStyle={TOOLTIP_STYLE} cursor={CURSOR_STYLE} />
          <Line
            type="monotone"
            dataKey={metricKey}
            stroke={LINE_COLOR}
            strokeWidth={2.5}
            dot={{ fill: LINE_COLOR, r: 3, strokeWidth: 0 }}
            activeDot={{ r: 5, fill: LINE_COLOR, stroke: "rgba(252,185,60,0.4)", strokeWidth: 4 }}
          />
        </LineChart>
      );
  }

  return (
    <div className="rounded-[6px] border border-border bg-[rgba(12,17,32,0.9)]">
      {(showTitle && spec.title) || spec.rationale ? (
        <div className="pt-4">
          <ChartCaption spec={spec} showTitle={showTitle} />
        </div>
      ) : null}
      <div className="h-[250px] min-w-0 pb-2 pr-2 sm:h-[320px] sm:pb-3 sm:pr-4">
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          {chart as React.ReactElement}
        </ResponsiveContainer>
      </div>
    </div>
  );
}
