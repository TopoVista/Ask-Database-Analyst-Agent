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
      <div className="rounded-[6px] border border-border bg-panel px-5 py-6 text-sm text-muted-fg">
        No rows returned.
      </div>
    );
  }

  const headers = columns.length ? columns : Object.keys(rows[0] ?? {});

  return (
    <div className="overflow-hidden rounded-[6px] border border-border bg-panel">
      <div className="overflow-x-auto [scrollbar-width:thin]">
        <table className="min-w-full text-sm">
          <thead>
            <tr className="border-b border-border bg-panel-secondary">
              {headers.map((col) => (
                <th
                  key={col}
                  className="px-4 py-3 text-left font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-muted-fg"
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
                className="border-b border-border transition last:border-0 hover:bg-panel-secondary"
              >
                {headers.map((col) => (
                  <td
                    key={col}
                    className="max-w-[18rem] truncate px-4 py-3 font-mono text-[12px] text-fg-secondary"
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
