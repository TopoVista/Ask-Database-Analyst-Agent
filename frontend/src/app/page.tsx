import Link from "next/link";
import {
  ArrowRight, Database, ShieldCheck, Sparkles, Workflow,
  SearchCode, Zap, TrendingUp, Clock, GitMerge, BarChart3,
  ChevronRight, Play,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { ChartPreview } from "@/components/landing/ChartPreview";

/* ─── Static data ─────────────────────────────────────────────────── */

const STATS = [
  { value: "4-step",   label: "Traceable workflow",   color: "accent" },
  { value: "100%",     label: "SQL-grounded answers",  color: "blue"   },
  { value: "Exact",    label: "Metric replay",         color: "purple" },
  { value: "Zero",     label: "Fabricated numbers",    color: "green"  },
];

const FEATURES = [
  {
    icon: SearchCode,
    title: "Schema-aware planning",
    description: "Reads your table structure first, then picks SQL paths with real context — not guesswork.",
    color: "accent",
    glow: "shadow-glow-accent",
    border: "border-accent/20",
    bg: "bg-accent/10",
    text: "text-accent",
  },
  {
    icon: Workflow,
    title: "Full analytical chain",
    description: "Every answer carries its query steps, intermediate results, and the narrative built on evidence.",
    color: "blue",
    glow: "shadow-glow-blue",
    border: "border-blue/20",
    bg: "bg-blue/10",
    text: "text-blue",
  },
  {
    icon: ShieldCheck,
    title: "Controlled execution",
    description: "Credential handling, guarded SQL execution, and explicit connection management.",
    color: "purple",
    glow: "shadow-[0_0_30px_rgba(167,139,250,0.15)]",
    border: "border-purple/20",
    bg: "bg-purple/10",
    text: "text-purple",
  },
  {
    icon: GitMerge,
    title: "Immutable history",
    description: "Reproduce any reported number from frozen inputs. Separate data drift from definition changes.",
    color: "green",
    glow: "shadow-glow-green",
    border: "border-success/20",
    bg: "bg-success/10",
    text: "text-success",
  },
  {
    icon: TrendingUp,
    title: "Live metric contracts",
    description: "Version your data invariants and gate changes with SQL regression tests automatically.",
    color: "blue",
    glow: "shadow-glow-blue",
    border: "border-blue/20",
    bg: "bg-blue/10",
    text: "text-blue",
  },
  {
    icon: BarChart3,
    title: "Dashboard evidence",
    description: "Multi-panel dashboards assembled from query evidence, not static configurations.",
    color: "accent",
    glow: "shadow-glow-accent",
    border: "border-accent/20",
    bg: "bg-accent/10",
    text: "text-accent",
  },
];

const WORKFLOW_STEPS = [
  { step: "01", title: "Inspect schema",       description: "Reads table structure and active connection context.",    icon: Database,   color: "text-blue" },
  { step: "02", title: "Plan query tasks",      description: "Breaks the question into discrete, traceable SQL tasks.", icon: Workflow,   color: "text-purple" },
  { step: "03", title: "Execute & analyze",     description: "Runs best-fit SQL and analyzes the returned evidence.",   icon: Play,       color: "text-accent" },
  { step: "04", title: "Write narrative",       description: "Produces a business explanation grounded in the output.", icon: Sparkles,   color: "text-success" },
];

const EXAMPLE_QUESTIONS = [
  "Why did revenue drop last quarter?",
  "Which products have the highest return rate?",
  "Show anomalies in this week's orders",
  "What if we raise prices by 15%?",
];

/* ─── Component ───────────────────────────────────────────────────── */

export default function LandingPage() {
  return (
    <main className="relative min-h-screen overflow-x-hidden">
      {/* Background grid */}
      <div className="pointer-events-none fixed inset-0 bg-grid opacity-40" />

      {/* Ambient glows */}
      <div className="pointer-events-none fixed left-1/4 top-0 h-[600px] w-[600px] -translate-x-1/2 rounded-full bg-blue/[0.06] blur-[120px]" />
      <div className="pointer-events-none fixed right-0 top-1/3 h-[500px] w-[500px] rounded-full bg-accent/[0.05] blur-[120px]" />
      <div className="pointer-events-none fixed bottom-0 left-1/2 h-[400px] w-[800px] -translate-x-1/2 rounded-full bg-purple/[0.04] blur-[120px]" />

      <div className="relative mx-auto max-w-7xl px-4 md:px-6 lg:px-8">

        {/* ── Nav ─────────────────────────────────────────── */}
        <header className="flex h-16 items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-accent/30 bg-accent/15 shadow-glow-accent">
              <Zap className="h-4 w-4 text-accent" />
            </div>
            <span className="text-sm font-semibold text-fg">MetricTrace</span>
            <Badge variant="accent" className="hidden sm:inline-flex">Beta</Badge>
          </div>
          <nav className="hidden items-center gap-6 md:flex">
            {["Features", "How it works", "Pricing"].map((item) => (
              <a key={item} href="#" className="text-sm text-fg/60 transition hover:text-fg">{item}</a>
            ))}
          </nav>
          <div className="flex items-center gap-3">
            <Link
              href="/sign-in"
              className="inline-flex h-9 items-center justify-center rounded-xl border border-white/10 bg-white/5 px-4 text-sm text-fg/80 transition hover:border-white/18 hover:bg-white/8 hover:text-fg"
            >
              Sign in
            </Link>
            <Link
              href="/dashboard"
              className="inline-flex h-9 items-center justify-center gap-1.5 rounded-xl border border-accent/50 bg-accent px-4 text-sm font-medium text-accent-fg shadow-glow-accent transition hover:brightness-110"
            >
              Launch app <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </header>

        {/* ── Hero ────────────────────────────────────────── */}
        <section className="pt-20 pb-24 text-center lg:pt-32 lg:pb-32">
          <div className="mx-auto max-w-4xl">
            <Badge variant="blue" dot className="mb-6">
              Decision Intelligence Platform
            </Badge>

            <h1 className="text-5xl font-semibold leading-[1.05] text-fg md:text-7xl lg:text-8xl">
              Ask one question.
              <span className="block mt-2 bg-gradient-to-r from-accent via-warning to-accent bg-[length:200%_auto] bg-clip-text text-transparent animate-gradient-shift">
                See the proof.
              </span>
            </h1>

            <p className="mx-auto mt-7 max-w-2xl text-lg leading-8 text-fg/62">
              MetricTrace turns a business question into a traceable analytical workflow — schema inspection,
              SQL execution, evidence review, and a narrative you can defend.
            </p>

            <div className="mt-10 flex flex-wrap items-center justify-center gap-4">
              <Link
                href="/dashboard"
                className="group inline-flex h-13 items-center justify-center gap-2 rounded-2xl border border-accent/50 bg-accent px-7 text-base font-medium text-accent-fg shadow-glow-accent transition hover:brightness-110"
              >
                <Sparkles className="h-4 w-4" />
                Start analysing
                <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
              </Link>
              <Link
                href="/sign-up"
                className="inline-flex h-13 items-center justify-center rounded-2xl border border-white/12 bg-white/5 px-7 text-base text-fg transition hover:border-white/20 hover:bg-white/8"
              >
                Create free account
              </Link>
            </div>

            {/* Example questions */}
            <div className="mt-10 flex flex-wrap justify-center gap-2">
              {EXAMPLE_QUESTIONS.map((q) => (
                <div
                  key={q}
                  className="inline-flex items-center gap-2 rounded-full border border-white/8 bg-white/[0.03] px-4 py-2 text-sm text-fg/60"
                >
                  <span className="h-1 w-1 rounded-full bg-accent/60" />
                  {q}
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ── Stats bar ───────────────────────────────────── */}
        <section className="mb-24">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {STATS.map(({ value, label, color }) => {
              const gradMap: Record<string, string> = {
                accent: "from-accent/60 via-accent/30 to-transparent",
                blue:   "from-blue/60 via-blue/30 to-transparent",
                purple: "from-purple/60 via-purple/30 to-transparent",
                green:  "from-success/60 via-success/30 to-transparent",
              };
              const valMap: Record<string, string> = {
                accent: "metric-value-accent",
                blue:   "metric-value-blue",
                purple: "text-purple",
                green:  "text-success",
              };
              return (
                <div key={label} className="relative overflow-hidden rounded-2xl border border-white/8 bg-[rgba(14,19,36,0.9)] p-5 shadow-card backdrop-blur-xl">
                  <div className={`absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r ${gradMap[color]}`} />
                  <p className={`text-3xl font-semibold tracking-tight ${valMap[color]}`}>{value}</p>
                  <p className="mt-1.5 text-sm text-muted-fg">{label}</p>
                </div>
              );
            })}
          </div>
        </section>

        {/* ── Live chart preview ───────────────────────────── */}
        <ChartPreview />

        {/* ── Workflow ─────────────────────────────────────── */}
        <section className="mb-24">
          <div className="mb-10 text-center">
            <Badge variant="outline" className="mb-4">How it works</Badge>
            <h2 className="text-3xl font-semibold text-fg md:text-4xl">
              Four steps from question to proof
            </h2>
            <p className="mx-auto mt-3 max-w-xl text-base text-fg/58">
              Every analysis follows the same traceable path — no shortcuts, no fabricated numbers.
            </p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {WORKFLOW_STEPS.map(({ step, title, description, icon: Icon, color }) => (
              <div key={step} className="group relative overflow-hidden rounded-2xl border border-white/8 bg-[rgba(14,19,36,0.9)] p-5 shadow-card backdrop-blur-xl transition hover:border-white/14 hover:bg-[rgba(18,24,44,0.95)]">
                <div className="mb-4 flex items-start justify-between">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/10 bg-white/5">
                    <Icon className={`h-4 w-4 ${color}`} />
                  </div>
                  <span className="text-[11px] font-semibold text-muted-fg/40">{step}</span>
                </div>
                <h3 className="mb-2 text-sm font-semibold text-fg">{title}</h3>
                <p className="text-sm leading-6 text-fg/58">{description}</p>
              </div>
            ))}
          </div>
        </section>

        {/* ── Features grid ────────────────────────────────── */}
        <section className="mb-24">
          <div className="mb-10 text-center">
            <Badge variant="outline" className="mb-4">Capabilities</Badge>
            <h2 className="text-3xl font-semibold text-fg md:text-4xl">
              Built for teams that need to trust their numbers
            </h2>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(({ icon: Icon, title, description, glow, border, bg, text }) => (
              <div
                key={title}
                className={`group relative overflow-hidden rounded-2xl border ${border} bg-[rgba(14,19,36,0.9)] p-6 shadow-card backdrop-blur-xl transition hover:${glow}`}
              >
                <div className={`mb-5 flex h-11 w-11 items-center justify-center rounded-xl border ${border} ${bg}`}>
                  <Icon className={`h-5 w-5 ${text}`} />
                </div>
                <h3 className="mb-2 text-sm font-semibold text-fg">{title}</h3>
                <p className="text-sm leading-6 text-fg/60">{description}</p>
                <div className={`mt-5 flex items-center gap-1 text-[11px] font-medium ${text} opacity-0 transition group-hover:opacity-100`}>
                  Explore <ChevronRight className="h-3 w-3" />
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* ── CTA banner ───────────────────────────────────── */}
        <section className="mb-24">
          <div className="relative overflow-hidden rounded-3xl border border-accent/20 bg-[rgba(14,19,36,0.94)] p-10 shadow-glow-accent backdrop-blur-xl text-center">
            {/* Ambient glow inside banner */}
            <div className="pointer-events-none absolute inset-0 bg-gradient-to-br from-accent/8 via-transparent to-blue/5" />
            <div className="pointer-events-none absolute -top-20 left-1/2 h-40 w-80 -translate-x-1/2 rounded-full bg-accent/10 blur-[60px]" />

            <div className="relative">
              <Badge variant="accent" dot className="mb-6">Ready to start</Badge>
              <h2 className="text-3xl font-semibold text-fg md:text-5xl">
                Stop trusting dashboards.
                <span className="block mt-1 metric-value-accent">Start verifying them.</span>
              </h2>
              <p className="mx-auto mt-5 max-w-xl text-base text-fg/60">
                Connect your database in under a minute and ask your first evidence-backed question.
              </p>
              <div className="mt-8 flex flex-wrap justify-center gap-4">
                <Link
                  href="/dashboard"
                  className="inline-flex h-12 items-center gap-2 rounded-2xl border border-accent/50 bg-accent px-8 text-sm font-medium text-accent-fg shadow-glow-accent transition hover:brightness-110"
                >
                  <Zap className="h-4 w-4" />
                  Open dashboard
                </Link>
                <Link
                  href="/sign-up"
                  className="inline-flex h-12 items-center gap-2 rounded-2xl border border-white/12 bg-white/5 px-8 text-sm text-fg transition hover:bg-white/8"
                >
                  Create account — free forever
                </Link>
              </div>
            </div>
          </div>
        </section>

        {/* ── Footer ───────────────────────────────────────── */}
        <footer className="flex flex-col items-center gap-3 border-t border-white/8 py-10 text-center sm:flex-row sm:justify-between">
          <div className="flex items-center gap-2">
            <Zap className="h-3.5 w-3.5 text-accent" />
            <span className="text-sm font-medium text-fg/60">MetricTrace</span>
          </div>
          <p className="text-xs text-muted-fg">Time travel for business metrics. Evidence first, always.</p>
          <div className="flex gap-4">
            {["Privacy", "Terms", "Docs"].map((item) => (
              <a key={item} href="#" className="text-xs text-muted-fg transition hover:text-fg">{item}</a>
            ))}
          </div>
        </footer>

      </div>
    </main>
  );
}
