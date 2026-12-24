import Link from "next/link";
import { ArrowRight } from "lucide-react";

// Fixed browser sample, not a database query. The SSR regression compares these
// values and derived arithmetic to the real sample's computeSample() result.
const cells = {
  old_data_old_definition: 2_400_000,
  old_data_new_definition: 2_100_000,
  new_data_old_definition: 2_220_000,
  new_data_new_definition: 1_800_000,
} as const;
const [A, B, C, D] = Object.values(cells);
const delta = D - A;
const attribution = {
  data_effect: C - A,
  definition_effect: B - A,
  interaction_effect: D - C - B + A,
};
const symmetric = {
  data_contribution: (attribution.data_effect + D - B) / 2,
  definition_contribution: (attribution.definition_effect + D - C) / 2,
};
const declinePercent = Math.abs(delta / A) * 100;
const lakhs = (value: number) => `${value < 0 ? "−" : ""}₹${(Math.abs(value) / 100_000).toFixed(2)}L`;
const exactINR = (value: number) => `${value < 0 ? "minus " : ""}${new Intl.NumberFormat("en-IN").format(Math.abs(value))} Indian rupees`;
const sampleHref = "/sample/index.html";
const primary = "inline-flex min-h-11 items-center justify-center gap-2 rounded-[6px] border border-accent bg-accent px-5 py-3 text-sm font-semibold text-accent-fg transition hover:brightness-105 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-accent";
const secondary = "inline-flex min-h-11 items-center justify-center rounded-[6px] border border-border bg-panel px-5 py-3 text-sm font-medium text-fg-secondary transition hover:border-border-strong hover:text-fg focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-accent";

function Amount({ id, value, className = "" }: { id: string; value: number; className?: string }) {
  return <span data-metrictrace-value={id} data-inr={value} className={className}><span aria-hidden="true">{lakhs(value)}</span><span className="sr-only">{exactINR(value)}</span></span>;
}
function Cell({ letter, field, kind }: { letter: string; field: keyof typeof cells; kind: "Observed fixture" | "Counterfactual" }) {
  return <td className={`border border-border p-3 text-left align-top sm:p-4 ${kind === "Observed fixture" ? "bg-panel-secondary" : "bg-panel"}`}>
    <span className="block font-mono text-[11px] font-medium text-muted-fg">Cell {letter}</span>
    <Amount id={field} value={cells[field]} className="mt-2 block whitespace-nowrap font-mono text-[15px] font-semibold tabular-nums text-fg sm:text-lg" />
    <span className="mt-1 block text-[11px] leading-4 text-fg-secondary">{kind}</span>
  </td>;
}
function EffectRow({ label, id, value, share }: { label: string; id: string; value: number; share?: number }) {
  return <div className="flex items-baseline justify-between gap-3 border-b border-border py-3 last:border-0">
    <dt className="min-w-0 text-sm text-fg-secondary">{label}{share !== undefined && <span className="ml-2 text-xs text-muted-fg">{share}% of decline</span>}</dt>
    <dd className="shrink-0"><Amount id={id} value={value} className="font-mono text-sm font-medium tabular-nums text-fg" /></dd>
  </div>;
}

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-bg font-sans text-fg antialiased">
      <header className="border-b border-border bg-bg">
        <nav aria-label="Public navigation" className="mx-auto flex min-h-14 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-2 sm:px-6">
          <Link href="/" className="flex min-h-11 items-center gap-2.5 text-sm font-semibold"><span aria-hidden="true" className="inline-block h-2.5 w-2.5 rounded-[2px] bg-accent" />MetricTrace</Link>
          <div className="flex items-center gap-4 text-sm"><Link href="/sign-in" className="flex min-h-11 items-center text-fg-secondary hover:text-fg">Sign in</Link><Link href="/replay" className="flex min-h-11 items-center gap-1.5 font-medium text-accent hover:underline">Workspace<ArrowRight aria-hidden="true" className="h-4 w-4" /></Link></div>
        </nav>
      </header>

      <main id="main" className="mx-auto max-w-6xl px-4 sm:px-6">
        <section aria-labelledby="headline" className="grid items-center gap-10 border-b border-border py-12 sm:py-20 lg:grid-cols-[0.9fr_1.1fr] lg:gap-12">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.16em] text-accent">Historical metric replay</p>
            <h1 id="headline" className="mt-4 text-[38px] font-semibold leading-[1.1] tracking-tight sm:text-5xl">When the number drops, <span className="text-fg-secondary">what changed?</span></h1>
            <p className="mt-5 max-w-xl text-base leading-7 text-fg-secondary">Compare the original and corrected data with both metric definitions. MetricTrace separates their measured effects, keeps the evidence inspectable, and refuses to guess when required history is missing.</p>
            <div className="mt-7 flex flex-wrap gap-3"><a href={sampleHref} className={primary}>Replay the sample<ArrowRight aria-hidden="true" className="h-4 w-4" /></a><Link href="/replay" className={secondary}>Open workspace</Link></div>
            <p className="mt-3 text-xs leading-5 text-muted-fg">Public sample: no sign-in, no live data, no model calls. Private workspace access depends on configured authentication and services.</p>
          </div>
          <figure className="min-w-0 rounded-[8px] border border-border bg-panel p-3 sm:p-5">
            <figcaption className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
              <div><p className="font-mono text-[11px] uppercase tracking-widest text-muted-fg">Fictional completed Monday · paid revenue</p><p className="mt-2 text-sm font-medium">Original to corrected report</p></div>
              <p className="rounded border border-accent/30 bg-accent/10 px-2 py-1 text-[11px] font-medium text-accent">Synthetic fixture</p>
            </figcaption>
            <div className="py-5"><p className="flex flex-wrap items-baseline gap-2 font-mono text-2xl font-semibold tabular-nums sm:text-3xl"><Amount id="headline_a" value={A} /><span aria-label="to" className="text-muted-fg">→</span><Amount id="headline_d" value={D} /></p><p className="mt-2 flex flex-wrap items-baseline gap-2 text-sm text-fg-secondary"><Amount id="total_change" value={delta} className="font-mono font-semibold text-danger" /><span>({declinePercent}% lower)</span></p></div>
            <table aria-label="Four controlled replay cells; values in lakh INR" className="w-full table-fixed border-collapse rounded text-left">
              <colgroup><col className="w-[25%]" /><col /><col /></colgroup>
              <thead><tr className="text-[11px] text-muted-fg"><th scope="col" className="p-2 font-medium">Data</th><th scope="col" className="p-2 font-medium">Original definition</th><th scope="col" className="p-2 font-medium">Proposed definition</th></tr></thead>
              <tbody><tr><th scope="row" className="border border-border p-2 text-xs font-medium text-fg-secondary">Original</th><Cell letter="A" field="old_data_old_definition" kind="Observed fixture" /><Cell letter="B" field="old_data_new_definition" kind="Counterfactual" /></tr><tr><th scope="row" className="border border-border p-2 text-xs font-medium text-fg-secondary">Corrected</th><Cell letter="C" field="new_data_old_definition" kind="Counterfactual" /><Cell letter="D" field="new_data_new_definition" kind="Observed fixture" /></tr></tbody>
            </table>
            <p className="mt-3 text-xs leading-5 text-muted-fg">₹ lakh = 100,000 INR. A and D are fixture endpoints; B and C are counterfactual combinations. The sample filters four fixed aggregate rows locally, not live SQL.</p>
          </figure>
        </section>

        <section aria-labelledby="attribution" className="border-b border-border py-12 sm:py-16">
          <p className="font-mono text-xs uppercase tracking-[0.16em] text-accent">Reconciled change · same fixture</p>
          <h2 id="attribution" className="mt-3 text-2xl font-semibold tracking-tight sm:text-3xl">Two valid views of the same decline.</h2>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-fg-secondary">The additive decomposition keeps the interaction visible. The symmetric allocation distributes that interaction equally across both drivers. Do not add the two views together.</p>
          <div className="mt-7 grid gap-4 md:grid-cols-2">
            <article className="rounded-[6px] border border-border bg-panel p-4 sm:p-6"><h3 className="text-base font-semibold">Additive decomposition</h3><p className="mt-1 text-xs text-muted-fg">Relative to the original data and definition.</p><dl className="mt-3"><EffectRow id="data_effect" label="Data effect (C − A)" value={attribution.data_effect}/><EffectRow id="definition_effect" label="Definition effect (B − A)" value={attribution.definition_effect}/><EffectRow id="interaction_effect" label="Interaction (D − C − B + A)" value={attribution.interaction_effect}/><EffectRow id="additive_total" label="Total (D − A)" value={delta}/></dl></article>
            <article className="rounded-[6px] border border-border bg-panel p-4 sm:p-6"><h3 className="text-base font-semibold">Symmetric allocation</h3><p className="mt-1 text-xs text-muted-fg">Half of the interaction assigned to each driver.</p><dl className="mt-3"><EffectRow id="data_contribution" label="Data contribution" value={symmetric.data_contribution} share={Math.abs(symmetric.data_contribution / delta) * 100}/><EffectRow id="definition_contribution" label="Definition contribution" value={symmetric.definition_contribution} share={Math.abs(symmetric.definition_contribution / delta) * 100}/><EffectRow id="symmetric_total" label="Total (D − A)" value={delta}/></dl></article>
          </div>
          <p className="mt-4 text-xs leading-5 text-muted-fg">These arithmetic effects explain the controlled fixture, not economic causality or a business forecast.</p>
        </section>

        <section aria-labelledby="workflow" className="py-12 sm:py-16">
          <div className="flex flex-wrap items-baseline justify-between gap-4"><h2 id="workflow" className="text-2xl font-semibold tracking-tight">Inspect the evidence yourself.</h2><a href={sampleHref} className="inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-accent hover:underline">Open the interactive sample<ArrowRight aria-hidden="true" className="h-4 w-4"/></a></div>
          <ol className="mt-6 grid gap-0 border-y border-border sm:grid-cols-3 sm:divide-x sm:divide-border">
            {[ ["01", "Replay", "See all four combinations and inspect the exact included rows and definition rules."], ["02", "Withhold history", "Watch the sample refuse a missing original snapshot instead of producing a fabricated result."], ["03", "Export evidence", "Download the local sample result or an optional human-marked review worksheet; neither proves a live business outcome."] ].map(([number,title,description])=><li key={number} className="py-5 sm:px-5 first:sm:pl-0"><span className="font-mono text-xs text-accent">{number}</span><h3 className="mt-2 text-base font-semibold">{title}</h3><p className="mt-2 text-sm leading-6 text-fg-secondary">{description}</p></li>)}
          </ol>
          <div className="mt-8 flex flex-wrap items-start justify-between gap-4 rounded-[6px] border border-border p-4 sm:p-5"><div className="max-w-2xl"><h3 className="text-base font-semibold">Working with your own historical versions?</h3><p className="mt-2 text-sm leading-6 text-fg-secondary">The authenticated workspace exposes source registration, replay, receipts and health views. Actual capture, storage and scheduled or AI-assisted functions depend on operator configuration, permissions and available services.</p></div><Link href="/replay" className={secondary}>Open workspace</Link></div>
        </section>
      </main>
      <footer className="border-t border-border"><div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-5 text-xs text-muted-fg sm:px-6"><span>MetricTrace</span><span>Historical metric comparison · evidence review</span><a href={sampleHref} className="text-fg-secondary hover:underline">Synthetic sample</a></div></footer>
    </div>
  );
}
