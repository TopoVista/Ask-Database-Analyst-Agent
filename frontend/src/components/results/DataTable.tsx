"use client";

export function DataTable({
  rows,
  columns,
}: {
  rows: Record<string, unknown>[];
  columns: string[];
}) {
  if (!rows.length) {
    return (
      <div className="rounded-2xl border border-white/8 bg-[rgba(8,12,24,0.9)] px-5 py-6 text-sm text-muted-fg">
        No rows returned.
      </div>
    );
  }

  const headers = columns.length ? columns : Object.keys(rows[0] ?? {});

  return (
    <div className="overflow-hidden rounded-2xl border border-white/8 bg-[rgba(8,12,24,0.95)]">
      <div className="overflow-x-auto [scrollbar-width:thin]">
        <table className="min-w-full text-sm">
          <thead>
            <tr className="border-b border-white/8 bg-white/[0.03]">
              {headers.map((col) => (
                <th
                  key={col}
                  className="px-4 py-3 text-left text-[10px] font-semibold uppercase tracking-[0.22em] text-muted-fg/80"
                >
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, ri) => (
              <tr
                key={ri}
                className="border-b border-white/5 transition last:border-0 hover:bg-white/[0.025]"
              >
                {headers.map((col) => (
                  <td
                    key={col}
                    className="max-w-[18rem] truncate px-4 py-3 font-mono text-[12px] text-fg/82"
                  >
                    {formatCell(row[col])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return value.toLocaleString();
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
