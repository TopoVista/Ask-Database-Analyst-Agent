import type { Input, Plan } from "./engine";

const DAY = 86400000;
export type Followup = {
  id: string; order: string; kind: "exception" | "delivery";
  scheduled: string; suggested: string; due: string; evidence: string;
};

export function validDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000")) return false;
  const time = Date.parse(value + "T00:00:00Z");
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === value;
}
function dayText(day: number): string {
  const value = new Date(day * DAY).toISOString().slice(0, 10);
  if (!validDate(value)) throw new Error("Plan date is outside the supported calendar range.");
  return value;
}
export function buildFollowups(input: Input, plan: Plan, anchor: string): Followup[] {
  if (!validDate(anchor)) throw new Error("Choose a valid review date.");
  const summary = new Map<string, { qty: number; late: number; last: number }>();
  for (const row of plan.rows) {
    const current = summary.get(row.order) ?? { qty: 0, late: 0, last: row.arrival };
    current.qty += row.qty;
    current.late += row.late > 0 ? row.qty : 0;
    current.last = Math.max(current.last, row.arrival);
    summary.set(row.order, current);
  }
  const shortages = new Map(plan.unfilled.map(row => [row.order, row.qty]));
  const tasks: Followup[] = [];
  for (const order of input.orders) {
    const allocated = summary.get(order.id);
    const unfilled = shortages.get(order.id) ?? 0;
    const due = dayText(order.due);
    const id = dayText(input.start) + "-" + order.id;
    if (unfilled || allocated?.late) {
      tasks.push({ id: id + "-exception", order: order.id, kind: "exception",
        scheduled: anchor, suggested: anchor, due,
        evidence: unfilled + " unfilled; " + (allocated?.late ?? 0) + " modeled late units." });
    }
    if (allocated) {
      const arrival = dayText(allocated.last);
      tasks.push({ id: id + "-delivery", order: order.id, kind: "delivery",
        scheduled: arrival, suggested: arrival, due,
        evidence: allocated.qty + " allocated units; latest modeled arrival " + arrival + "." });
    }
  }
  return sortFollowups(tasks);
}
export function sortFollowups(tasks: Followup[]): Followup[] {
  return [...tasks].sort((a, b) => a.scheduled.localeCompare(b.scheduled) ||
    (a.kind === b.kind ? 0 : a.kind === "exception" ? -1 : 1) || a.order.localeCompare(b.order));
}
export function changeFollowup(tasks: Followup[], id: string, value: string): Followup[] {
  if (!validDate(value)) return tasks;
  return sortFollowups(tasks.map(task => task.id === id ? { ...task, scheduled: value } : task));
}
export function monthCells(month: string): (string | null)[] {
  const first = month + "-01";
  if (!validDate(first)) return [];
  const start = new Date(first + "T00:00:00Z");
  const offset = (start.getUTCDay() + 6) % 7;
  const cells: (string | null)[] = Array(offset).fill(null);
  const date = new Date(start);
  while (date.getUTCMonth() === start.getUTCMonth()) {
    cells.push(date.toISOString().slice(0, 10));
    date.setUTCDate(date.getUTCDate() + 1);
  }
  while (cells.length % 7 !== 0) cells.push(null);
  return cells;
}
export function shiftMonth(month: string, delta: number): string {
  if (!validDate(month + "-01")) return month;
  const date = new Date(month + "-01T00:00:00Z");
  date.setUTCMonth(date.getUTCMonth() + delta);
  const next = date.toISOString().slice(0, 7);
  return validDate(next + "-01") ? next : month;
}
export function taskTitle(task: Followup): string {
  return (task.kind === "exception" ? "Review fulfillment exception" : "Verify proposed delivery") + " · " + task.order;
}
const escapeText = (value: string) => value.replace(/\\/g, "\\\\").replace(/\r?\n/g, "\\n").replace(/,/g, "\\,").replace(/;/g, "\\;");
function fold(line: string): string {
  let out = "", bytes = 0;
  for (const char of line) {
    const size = new TextEncoder().encode(char).length;
    if (bytes + size > 75) { out += "\r\n "; bytes = 1; }
    out += char; bytes += size;
  }
  return out;
}
export function exportFollowups(tasks: Followup[], synthetic: boolean, now = new Date()): string {
  const stamp = now.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MetricTrace//Draft Followups//EN", "CALSCALE:GREGORIAN"];
  for (const task of tasks) {
    if (!validDate(task.scheduled)) throw new Error("Invalid follow-up date.");
    const title = (synthetic ? "SYNTHETIC: " : "DRAFT: ") + taskTitle(task);
    lines.push("BEGIN:VEVENT", "UID:" + task.id + "@metrictrace.local", "DTSTAMP:" + stamp,
      "DTSTART;VALUE=DATE:" + task.scheduled.replace(/-/g, ""),
      "SUMMARY:" + escapeText(title),
      "DESCRIPTION:" + escapeText("Review reminder only. " + task.evidence + " Source order due " + task.due +
        ". Suggested reminder " + task.suggested + ". Not a shipment confirmation or change to the allocation."),
      "STATUS:TENTATIVE", "TRANSP:TRANSPARENT", "END:VEVENT");
  }
  lines.push("END:VCALENDAR");
  return lines.map(fold).join("\r\n") + "\r\n";
}
