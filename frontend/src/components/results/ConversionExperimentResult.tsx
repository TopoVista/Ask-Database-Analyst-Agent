type RecordValue = Record<string, unknown>;
const record = (value: unknown): RecordValue | null => value !== null && typeof value === "object" && !Array.isArray(value) ? value as RecordValue : null;
const numeric = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const names: Record<string,string> = {
  randomized_assignment: "Randomized assignment",
  independent_unique_units: "Independent, unique units",
  fixed_horizon_single_outcome: "Fixed horizon and one prespecified outcome",
  complete_comparable_measurement: "Complete, comparable measurement",
};
const decisions: Record<string,string> = {
  descriptive_only: "Descriptive results only",
  insufficient_for_z_test: "Insufficient counts for significance test",
  practical_improvement_supported: "Practical improvement supported",
  practical_decline_supported: "Practical decline supported",
  interval_within_practical_range: "Interval within practical range — not an equivalence test",
  inconclusive_practical_effect: "Practical effect inconclusive",
};
function arm(value: unknown) {
  const obj = record(value);
  if (!obj || !numeric(obj.visitors) || !numeric(obj.successes) || !numeric(obj.conversion_pct)
      || !Number.isInteger(obj.visitors) || !Number.isInteger(obj.successes)
      || obj.visitors <= 0 || obj.successes < 0 || obj.successes > obj.visitors
      || obj.conversion_pct < 0 || obj.conversion_pct > 100
      || Math.abs(obj.conversion_pct - 100*obj.successes/obj.visitors) > 1e-5) return null;
  return { visitors: obj.visitors, successes: obj.successes, conversion_pct: obj.conversion_pct };
}
const fixed = (value: number) => value.toFixed(2);
const signed = (value: number) => (value > 0 ? "+" : "") + fixed(value);

export function ConversionExperimentResult({value}: {value: unknown}) {
  const data = record(value);
  const control = arm(data?.control), variant = arm(data?.variant);
  const confirmations = record(data?.design_confirmations);
  const missing = Object.keys(names).filter(name=>confirmations?.[name] !== true);
  const interval = record(data?.confidence_interval_pp), test = record(data?.significance_test);
  const hasInterval = interval && numeric(interval.lower) && numeric(interval.upper) && interval.lower <= interval.upper && interval.nominal_level === 0.95
    ? { lower: interval.lower, upper: interval.upper } : null;
  const validP = test && numeric(test.p_value) && test.p_value > 0 && test.p_value <= 1 ? test.p_value : null;
  const pBound = test && test.p_value === null && numeric(test.p_value_upper_bound) && test.p_value_upper_bound > 0 && test.p_value_upper_bound < 1 ? test.p_value_upper_bound : null;
  const rawLimitations = data?.limitations;
  const limitations = Array.isArray(rawLimitations) ? rawLimitations.filter((item): item is string=>typeof item === "string") : [];
  if (!data || !control || !variant || !numeric(data.effect_pp) || !numeric(data.practical_threshold_pp)
      || data.practical_threshold_pp <= 0 || data.practical_threshold_pp > 100
      || Math.abs(data.effect_pp - (variant.conversion_pct-control.conversion_pct)) > 1e-5
      || typeof data.decision !== "string" || !decisions[data.decision] || typeof data.decision_reason !== "string"
      || !confirmations || !Object.keys(names).every(name=>typeof confirmations[name] === "boolean")
      || !limitations.length || (missing.length > 0 && data.decision !== "descriptive_only")
      || (missing.length === 0 && (!hasInterval || hasInterval.lower < -100 || hasInterval.upper > 100 || data.effect_pp < hasInterval.lower || data.effect_pp > hasInterval.upper))
      || (data.decision === "practical_improvement_supported" && (test?.reject_equal_rates !== true || !hasInterval || hasInterval.lower <= data.practical_threshold_pp))
      || (data.decision === "practical_decline_supported" && (test?.reject_equal_rates !== true || !hasInterval || hasInterval.upper >= -data.practical_threshold_pp))
      || (missing.length === 0 && data.decision !== "insufficient_for_z_test" && (!test || (validP===null && pBound===null) || typeof test.reject_equal_rates !== "boolean"))) {
    return <p role="alert" className="rounded-md border border-border p-4 text-sm text-muted-fg">The experiment response was incomplete. No inferential conclusion is displayed.</p>;
  }
  return <section aria-label="Conversion experiment results" className="min-w-0 space-y-4 rounded-md border border-border bg-panel p-4">
    <div className="space-y-1">
      <p className="text-xs font-medium text-muted-fg">Aggregate experiment · decision support</p>
      <h3 className="text-lg font-semibold text-fg">{decisions[data.decision]}</h3>
      <p className="text-sm leading-6 text-fg-secondary">{data.decision_reason}</p>
    </div>
    <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
      {([["Control conversion",control],["Variant conversion",variant]] as const).map(([label,group])=>{
        return <div className="rounded-md border border-border bg-panel-secondary p-3" key={String(label)}><dt className="text-xs text-muted-fg">{String(label)}</dt><dd className="mt-1 text-2xl font-semibold tabular-nums">{fixed(group.conversion_pct)}%</dd><p className="text-xs text-muted-fg">{group.successes.toLocaleString("en-US")} / {group.visitors.toLocaleString("en-US")} visitors</p></div>;
      })}
      <div className="rounded-md border border-border bg-panel-secondary p-3"><dt className="text-xs text-muted-fg">Absolute effect</dt><dd className="mt-1 text-2xl font-semibold tabular-nums">{signed(data.effect_pp)} pp</dd><p className="text-xs text-muted-fg">Worthwhile threshold: {fixed(data.practical_threshold_pp)} pp</p></div>
    </dl>
    <div className="space-y-2 border-t border-border pt-4 text-sm">
      <h4 className="font-semibold text-fg">Statistical evidence</h4>
      {missing.length ? <><p>Confidence interval and significance test withheld. These design confirmations remain unverified:</p><ul className="list-disc space-y-1 pl-5 text-muted-fg">{missing.map(name=><li key={name}>{names[name]}</li>)}</ul></> :
        <><p>Nominal 95% approximate interval: <strong className="tabular-nums">{signed(hasInterval!.lower)} to {signed(hasInterval!.upper)} pp</strong></p><p className="text-xs text-muted-fg">Newcombe hybrid Wilson score interval; fixed horizon.</p>
        {data.decision === "insufficient_for_z_test" ? <p>Significance test withheld: at least one required cell count is too small.</p> :
          <><p>Two-sided pooled z test (α = 0.05): <strong>{validP !== null ? "p = "+validP.toPrecision(3) : "p < "+pBound!.toExponential(0)}</strong></p><p>{test?.reject_equal_rates ? "Equality test rejects equal conversion rates." : "Equality test does not reject equal conversion rates; this does not establish equivalence."}</p></>}
        </>}
    </div>
    <details open className="border-t border-border pt-3"><summary className="cursor-pointer text-sm font-semibold text-fg">Limitations and design assumptions</summary><ul className="mt-2 list-disc space-y-1 pl-5 text-xs leading-5 text-muted-fg">{limitations.map((item,index)=><li key={index}>{item}</li>)}</ul></details>
  </section>;
}
