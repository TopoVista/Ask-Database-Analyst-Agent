/** Approved MetricTrace mark; currentColor supports the gold and mono surfaces. */
export function BrandMark({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-hidden="true" focusable="false">
      <path d="M45 10H14v44h31" stroke="currentColor" strokeWidth="6" strokeLinecap="square" strokeLinejoin="miter" />
      <path d="M21 40h9V28h9v7h8" stroke="currentColor" strokeWidth="6" strokeLinecap="square" strokeLinejoin="miter" />
      <circle cx="52" cy="35" r="5" fill="currentColor" />
    </svg>
  );
}
