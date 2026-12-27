"use client";

type ObjectRecord = Record<string, unknown>;
const record = (value: unknown): ObjectRecord | null =>
  value !== null && typeof value === "object" && !Array.isArray(value) ? value as ObjectRecord : null;
const count = (value: unknown): number | null =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : null;
const stringList = (value: unknown): string[] | null =>
  Array.isArray(value) && value.length <= 16 && value.every(item => typeof item === "string") ? value as string[] : null;

export function MissingDataImpact({ descriptor, expectedRows }: { descriptor: Record<string, unknown> | null; expectedRows: number | null }) {
  const report = record(record(descriptor?.quality_report)?.missing_data_impact);
  if (!report) return <p className="text-xs leading-5 text-muted-fg">Run deep profiling to inspect missing-data impact.</p>;
  const total = count(report.rows_observed), complete = count(report.rows_complete), missing = count(report.rows_with_missing);
  const cells = count(report.total_missing_cells), affected = count(report.columns_with_missing), columns = count(report.columns_observed);
  if (total === null || complete === null || missing === null || cells === null || affected === null ||
      columns === null || complete + missing !== total || cells < missing || cells > total * columns || affected > columns ||
      (missing === 0) !== (cells === 0) || (missing === 0) !== (affected === 0) ||
      (expectedRows !== null && total !== expectedRows) || report.source_modified !== false) {
    return <p className="text-xs leading-5 text-muted-fg">Profile counts could not be verified. Run deep profiling again.</p>;
  }
  const patterns = record(report.pattern_analysis);
  const considered = stringList(patterns?.columns_considered);
  const omitted = count(patterns?.columns_omitted), selectedMissing = count(patterns?.rows_with_selected_missing);
  const other = count(patterns?.other_pattern_rows);
  const rawPatterns = patterns?.patterns;
  const items = Array.isArray(rawPatterns) && rawPatterns.length <= 10 ? rawPatterns.map(item => {
    const data = record(item);
    const names = stringList(data?.missing_columns), rows = count(data?.rows);
    return names && names.length > 0 && rows !== null && rows > 0 && names.every(name => considered?.includes(name)) ? { names, rows } : null;
  }) : null;
  const validPatterns = considered !== null && omitted !== null && selectedMissing !== null && other !== null && items !== null &&
    items.every(item => item !== null) && items.reduce((sum, item) => sum + (item?.rows ?? 0), other) === selectedMissing &&
    considered.length + omitted === affected && selectedMissing <= missing && (omitted !== 0 || selectedMissing === missing);
  return <section className="mt-3 space-y-3 border-t border-border pt-3" aria-label="Missing-data impact">
    <div>
      <h3 className="text-sm font-semibold text-fg">Missing-data impact</h3>
      <p className="mt-1 text-xs leading-5 text-muted-fg">Stored profile of {total.toLocaleString()} registered rows. NULL and empty strings only; no values changed.</p>
    </div>
    <dl className="grid grid-cols-2 gap-3">
      <div><dt className="text-xs text-muted-fg">Complete rows</dt><dd className="mt-1 text-lg font-semibold tabular-nums text-fg">{complete.toLocaleString()}</dd></div>
      <div><dt className="text-xs text-muted-fg">Rows with missing cells</dt><dd className="mt-1 text-lg font-semibold tabular-nums text-fg">{missing.toLocaleString()}</dd></div>
    </dl>
    <p className="text-xs leading-5 text-fg">
      {total ? <>Dropping every incomplete row would exclude <strong>{(100 * missing / total).toFixed(1)}%</strong> of the observed dataset ({missing.toLocaleString()} rows).</> : "No rows were observed; exclusion percentage is unavailable."}
      {" "}This is a hypothetical impact, not a recommendation.
    </p>
    <p className="text-xs leading-5 text-muted-fg">{cells.toLocaleString()} missing cells across {affected.toLocaleString()} columns. Missingness does not establish why data is absent.</p>
    {validPatterns ? <details className="border-t border-border pt-2">
      <summary className="cursor-pointer text-xs font-semibold text-fg">Missing-column patterns</summary>
      <p className="mt-2 text-xs leading-5 text-muted-fg">{omitted ? `Examined ${considered.length} missing-bearing columns, omitted ${omitted}. Pattern counts describe this selection only.` : "All missing-bearing columns examined."}</p>
      {items?.length ? <ul className="mt-2 space-y-2">{items.map((item, index) => item && <li key={index} className="flex items-start justify-between gap-3 text-xs">
        <span className="min-w-0 break-words text-fg">{item.names.join(", ")}</span><span className="shrink-0 tabular-nums text-muted-fg">{item.rows.toLocaleString()} {item.rows === 1 ? "row" : "rows"}</span>
      </li>)}</ul> : <p className="mt-2 text-xs text-muted-fg">No missing patterns in the examined columns.</p>}
      {!!other && <p className="mt-2 text-xs text-muted-fg">{other.toLocaleString()} rows in other patterns.</p>}
    </details> : <p className="text-xs leading-5 text-muted-fg">Run deep profiling to calculate bounded missing-column patterns.</p>}
  </section>;
}
