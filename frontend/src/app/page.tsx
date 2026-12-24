import Link from "next/link";
import {
  ArrowRight, Database, ShieldCheck, Workflow,
  SearchCode, GitMerge, TrendingDown, TrendingUp,
} from "lucide-react";

/* ─── Synthetic replay demo data ───────────────────────────────────────── */

const REPLAY_CELLS = [
  {
    label: "Segment A",
    metric: "Revenue",
    v1: 2_400_000,
    v2: 2_100_000,
    delta: -300_000,
    pct: -12.5,
    driver: "Data change",
    color: "text-danger",
  },
  {
    label: "Segment B",
    metric: "Revenue",
    v1: 2_100_000,
    v2: 2_100_000,
    delta: 0,
    pct: 0,
    driver: "No change",
    color: "text-fg-secondary",
  },
  {
    label: "Segment C",
    metric: "Revenue",
    v1: 2_220_000,
    v2: 2_100_000,
    delta: -120_000,
    pct: -5.4,
    driver: "Definition drift",
    color: "text-warning",
  },
  {
    label: "Segment D",
    metric: "Revenue",
    v1: 1_800_000,
    v2: 1_800_000,
    delta: 0,
    pct: 0,
    driver: "No change",
    color: "text-fg-secondary",
  },
];

const ATTRIBUTION = [
  { label: "Segment A — data change", value: -300_000, pct: 70.9 },
  { label: "Segment C — definition drift", value: -120_000, pct: 28.4 },
  { label: "Segments B, D — unchanged", value: 0, pct: 0.7 },
];

const TOTAL_DELTA = -420_000;

const CAPABILITIES = [
  {
    icon: SearchCode,
    title: "Schema-aware investigation",
    description:
      "Reads your table structure first, then plans SQL paths with real context — not guesswork.",
  },
  {
    icon: Workflow,
    title: "Four-way historical replay",
    description:
      "Separates data drift from definition changes by replaying frozen snapshots at the same point in time.",
  },
  {
    icon: ShieldCheck,
    title: "Evidence-bound conclusions",
    description:
      "Every answer cites page-verified documents, executed SQL, or immutable snapshot hashes.",
  },
  {
    icon: GitMerge,
    title: "Metric contracts and lineage",
    description:
      "Define invariants, trace version-bound dependency graphs, and promote definitions safely.",
  },
  {
    icon: Database,
    title: "Connected or document-only",
    description:
      "Works against a live database, uploaded CSVs and Parquet files, or business PDFs alone.",
  },
  {
    icon: TrendingDown,
    title: "Anomaly and incident tracking",
    description:
      "Monitors metric contracts automatically and surfaces evidence-bound incidents when they breach.",
  },
];

function fmt(n: number) {
  if (Math.abs(n) >= 1_000_000) return `$${(n / 1_000_000).toFixed(2)}M`;
  if (Math.abs(n) >= 1_000) return `$${(n / 1_000).toFixed(0)}K`;
  return `$${n}`;
}

function fmtPct(n: number) {
  if (n === 0) return "—";
  return `${n > 0 ? "+" : ""}${n.toFixed(1)}%`;
}

/* ─── Page ──────────────────────────────────────────────────────────────── */

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-bg font-sans text-fg antialiased">
      {/* Nav */}
      <header className="sticky top-0 z-40 border-b border-border bg-bg/90 backdrop-blur-[6px]">
        <div className="mx-auto flex h-12 max-w-6xl items-center justify-between px-6">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="inline-block h-2.5 w-2.5 rounded-[2px] bg-accent" />
            <span className="text-[14px] font-semibold tracking-tight text-fg">MetricTrace</span>
          </Link>
          <div className="flex items-center gap-4">
            <Link
              href="/sign-in"
              className="text-[13px] text-fg-secondary transition hover:text-fg"
            >
              Sign in
            </Link>
            <Link
              href="/sign-up"
              className="inline-flex items-center gap-1.5 rounded-[6px] border border-accent bg-accent px-3.5 py-1.5 text-[13px] font-medium text-accent-fg transition hover:brightness-105"
            >
              Get started
            </Link>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="border-b border-border">
        <div className="mx-auto max-w-6xl px-6 py-20 md:py-28">
          <div className="max-w-2xl">
            <p className="mb-4 font-mono text-[11px] uppercase tracking-[0.2em] text-accent">
              Business investigation platform
            </p>
            <h1 className="mb-6 text-[40px] font-semibold leading-[1.1] tracking-tight text-fg md:text-[52px]">
              Find out why the numbers changed.
            </h1>
            <p className="mb-10 max-w-xl text-[16px] leading-7 text-fg-secondary">
              MetricTrace investigates business metric shifts using deterministic replay, SQL
              verification, and evidence-cited document analysis. Replay findings carry their
              recorded inputs and reconciliation checks; missing historical evidence is not guessed.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <a
                href="/sample/index.html"
                className="inline-flex items-center gap-2 rounded-[6px] border border-accent bg-accent px-5 py-2.5 text-[14px] font-medium text-accent-fg transition hover:brightness-105"
              >
                Replay a sample · No sign-in
                <ArrowRight className="h-4 w-4" />
              </a>
              <Link
                href="/dashboard"
                className="inline-flex items-center gap-2 rounded-[6px] border border-border bg-panel px-5 py-2.5 text-[14px] font-medium text-fg-secondary transition hover:border-border-strong hover:text-fg"
              >
                Open workspace
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Investigation workflow steps */}
      <section className="border-b border-border">
        <div className="mx-auto max-w-6xl px-6 py-14">
          <div className="mb-10">
            <p className="mb-2 font-mono text-[11px] uppercase tracking-[0.2em] text-muted-fg">
              How it works
            </p>
            <h2 className="text-[22px] font-semibold tracking-tight text-fg">
              Understand → Plan → Execute → Verify → Explain → Monitor
            </h2>
          </div>

          <div className="grid gap-px border border-border bg-border md:grid-cols-6">
            {["Understand", "Plan", "Execute", "Verify", "Explain", "Monitor"].map((step, i) => (
              <div key={step} className="flex flex-col gap-1.5 bg-bg p-5">
                <span className="font-mono text-[10px] text-muted-fg">{String(i + 1).padStart(2, "0")}</span>
                <span className="text-[13px] font-medium text-fg">{step}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Four-way replay demo */}
      <section className="border-b border-border">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <div className="mb-8 flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="mb-2 font-mono text-[11px] uppercase tracking-[0.2em] text-muted-fg">
                Deterministic replay — synthetic demonstration data
              </p>
              <h2 className="text-[20px] font-semibold tracking-tight text-fg">
                Separate data drift from definition changes
              </h2>
              <p className="mt-2 text-[13.5px] text-fg-secondary">
                MetricTrace replays the same period with four controlled variable combinations.
                The illustration below separates accounting effects across those defined combinations.
              </p>
            </div>
            <div className="rounded-[6px] border border-border bg-panel px-4 py-3">
              <p className="font-mono text-[11px] text-muted-fg">Total delta</p>
              <p className="mt-0.5 font-mono text-[22px] font-semibold tabular-nums text-danger">
                {fmt(TOTAL_DELTA)}
              </p>
            </div>
          </div>

          {/* Replay cells grid */}
          <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {REPLAY_CELLS.map((cell) => (
              <div
                key={cell.label}
                className="rounded-[6px] border border-border bg-panel p-4"
              >
                <div className="mb-3 flex items-center justify-between">
                  <span className="text-[12px] font-medium text-fg">{cell.label}</span>
                  <span
                    className={`font-mono text-[11px] font-semibold ${cell.color}`}
                  >
                    {cell.driver}
                  </span>
                </div>
                <div className="space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[10.5px] text-muted-fg">Period 1</span>
                    <span className="font-mono text-[12px] tabular-nums text-fg-secondary">
                      {fmt(cell.v1)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[10.5px] text-muted-fg">Period 2</span>
                    <span className="font-mono text-[12px] tabular-nums text-fg-secondary">
                      {fmt(cell.v2)}
                    </span>
                  </div>
                  <div className="mt-2 flex items-center justify-between border-t border-border pt-2">
                    <span className="font-mono text-[10.5px] text-muted-fg">Change</span>
                    <div className="flex items-center gap-1.5">
                      {cell.delta < 0 ? (
                        <TrendingDown className="h-3 w-3 text-danger" />
                      ) : cell.delta > 0 ? (
                        <TrendingUp className="h-3 w-3 text-success" />
                      ) : null}
                      <span
                        className={`font-mono text-[12px] font-semibold tabular-nums ${
                          cell.delta < 0
                            ? "text-danger"
                            : cell.delta > 0
                              ? "text-success"
                              : "text-muted-fg"
                        }`}
                      >
                        {fmtPct(cell.pct)}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>

          {/* Attribution waterfall */}
          <div className="rounded-[6px] border border-border bg-panel">
            <div className="border-b border-border px-5 py-3">
              <p className="text-[12px] font-semibold text-fg">Attribution waterfall</p>
            </div>
            <div className="divide-y divide-border">
              {ATTRIBUTION.map((row) => (
                <div
                  key={row.label}
                  className="flex items-center justify-between gap-4 px-5 py-3"
                >
                  <span className="text-[13px] text-fg-secondary">{row.label}</span>
                  <div className="flex items-center gap-6">
                    <div className="hidden w-48 sm:block">
                      {row.pct > 0 && (
                        <div className="h-1.5 w-full rounded-full bg-panel-secondary">
                          <div
                            className="h-1.5 rounded-full bg-danger opacity-80"
                            style={{ width: `${row.pct}%` }}
                          />
                        </div>
                      )}
                    </div>
                    <span
                      className={`w-24 text-right font-mono text-[12px] tabular-nums ${
                        row.value < 0 ? "text-danger" : "text-muted-fg"
                      }`}
                    >
                      {row.value !== 0 ? fmt(row.value) : "—"}
                    </span>
                    <span className="w-12 text-right font-mono text-[11px] text-muted-fg">
                      {row.pct > 0 ? `${row.pct.toFixed(1)}%` : "—"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
            <div className="border-t border-border-strong px-5 py-3">
              <div className="flex items-center justify-between">
                <span className="text-[13px] font-semibold text-fg">Total explained</span>
                <span className="font-mono text-[14px] font-semibold tabular-nums text-danger">
                  {fmt(TOTAL_DELTA)}
                </span>
              </div>
            </div>
          </div>

          <p className="mt-3 font-mono text-[10.5px] text-muted-fg">
            Synthetic data for demonstration purposes only. All numbers are fixed constants, not live queries.
          </p>
        </div>
      </section>

      {/* Capabilities */}
      <section className="border-b border-border">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <div className="mb-10">
            <p className="mb-2 font-mono text-[11px] uppercase tracking-[0.2em] text-muted-fg">
              Capabilities
            </p>
            <h2 className="text-[22px] font-semibold tracking-tight text-fg">
              Deterministic tools, not decorative AI
            </h2>
          </div>

          <div className="grid gap-px border border-border bg-border sm:grid-cols-2 lg:grid-cols-3">
            {CAPABILITIES.map(({ icon: Icon, title, description }) => (
              <div key={title} className="bg-bg p-6">
                <Icon className="mb-4 h-5 w-5 text-accent" strokeWidth={1.6} />
                <h3 className="mb-2 text-[14px] font-semibold text-fg">{title}</h3>
                <p className="text-[13px] leading-6 text-fg-secondary">{description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* CTA */}
      <section>
        <div className="mx-auto max-w-6xl px-6 py-20">
          <div className="max-w-xl">
            <h2 className="mb-4 text-[28px] font-semibold tracking-tight text-fg">
              Every conclusion traces back to verified data.
            </h2>
            <p className="mb-8 text-[14.5px] leading-7 text-fg-secondary">
              Connect a database, upload documents, or ask a plain-language question.
              MetricTrace plans the investigation, cites every number, and shows its work.
            </p>
            <div className="flex flex-wrap gap-3">
              <a
                href="/sample/index.html"
                className="inline-flex items-center gap-2 rounded-[6px] border border-accent bg-accent px-5 py-2.5 text-[14px] font-medium text-accent-fg transition hover:brightness-105"
              >
                Replay a sample · No sign-in
                <ArrowRight className="h-4 w-4" />
              </a>
              <Link
                href="/dashboard"
                className="inline-flex items-center gap-2 rounded-[6px] border border-border bg-panel px-5 py-2.5 text-[14px] font-medium text-fg-secondary transition hover:border-border-strong hover:text-fg"
              >
                Open workspace
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
          <div className="flex items-center gap-2">
            <span className="inline-block h-2 w-2 rounded-[1px] bg-accent" />
            <span className="text-[12px] text-muted-fg">MetricTrace</span>
          </div>
          <p className="text-[12px] text-muted-fg">
            Business investigation and data reliability platform
          </p>
        </div>
      </footer>
    </div>
  );
}
