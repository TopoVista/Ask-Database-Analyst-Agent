"use client";
import { useMemo, useState } from "react";
import type { Input, Plan } from "@/lib/planner/engine";
import { buildFollowups, changeFollowup, exportFollowups, monthCells, shiftMonth, taskTitle, validDate, type Followup } from "@/lib/planner/schedule";
import { CalendarDays, ChevronLeft, ChevronRight, Download } from "lucide-react";

const control = "min-h-10 border border-[#b2b5b1] bg-[#fbfaf4] px-2 py-2 text-sm font-medium text-[#22332d] hover:bg-[#e5e8e1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#264f46] disabled:opacity-45 [color-scheme:light]";
const primary = "min-h-10 bg-[#234d43] px-3 py-2 text-sm font-semibold text-white hover:bg-[#183a32] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#264f46] disabled:opacity-45";
const weekdays = ["M", "T", "W", "T", "F", "S", "S"];
const monthFormat = new Intl.DateTimeFormat("en", { month: "long", year: "numeric", timeZone: "UTC" });

export default function Schedule({ input, plan, synthetic }: { input: Input; plan: Plan; synthetic: boolean }) {
  const [anchor, setAnchor] = useState("");
  const [tasks, setTasks] = useState<Followup[] | null>(null);
  const [month, setMonth] = useState("");
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [showAll, setShowAll] = useState(false);
  const days = useMemo(() => monthCells(month), [month]);
  const counts = useMemo(() => {
    const map = new Map<string, { all: number; exceptions: number }>();
    for (const task of tasks ?? []) {
      const day = map.get(task.scheduled) ?? { all: 0, exceptions: 0 };
      day.all++; day.exceptions += Number(task.kind === "exception");
      map.set(task.scheduled, day);
    }
    return map;
  }, [tasks]);
  const visible = tasks?.filter(task => showAll || task.scheduled === selected) ?? [];
  function generate() {
    try {
      const next = buildFollowups(input, plan, anchor);
      setTasks(next); setMonth(anchor.slice(0, 7)); setSelected(anchor); setShowAll(false); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Could not create reminders."); setTasks(null); }
  }
  function navigate(delta: number) {
    const next = shiftMonth(month, delta);
    setMonth(next); setSelected(next + "-01"); setShowAll(false);
  }
  function download() {
    if (!tasks?.length) return;
    const url = URL.createObjectURL(new Blob([exportFollowups(tasks, synthetic)], { type: "text/calendar;charset=utf-8" }));
    const link = document.createElement("a"); link.href = url; link.download = "draft-fulfillment-followups.ics"; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <section className="mt-8 border-t-2 border-[#234d43] pt-5" aria-labelledby="followup-heading">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h3 id="followup-heading" className="flex items-center gap-2 text-xl font-semibold"><CalendarDays aria-hidden="true" size={21}/> Fulfillment follow-ups</h3>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-[#435a50]">Create draft reminders from this allocation: one review per order with shortages or late units, and a delivery check on the latest modeled arrival per allocated order. Reminder changes never modify shipping dates or the solver result.</p>
      </div>
      {tasks && <button className={control+" inline-flex items-center gap-2"} onClick={download} disabled={!tasks.length}><Download aria-hidden="true" size={16}/> Export reminders (.ics)</button>}
    </div>
    <div className="my-4 flex flex-wrap items-end gap-3 border-y border-[#b8bcb1] py-3">
      <label className="grid gap-1 text-xs font-semibold">Exception review date
        <input type="date" className={control} value={anchor} onChange={e => {setAnchor(e.target.value);setTasks(null);setError("");}} />
      </label>
      <button className={primary} disabled={!validDate(anchor)} onClick={generate}>{tasks ? "Regenerate reminders" : "Generate draft reminders"}</button>
      <p className="basis-full text-xs text-[#52665e] sm:basis-auto">Choose the review date yourself. Generate or change it to reset manual edits.</p>
    </div>
    {error && <p role="alert" className="text-sm text-[#93402b]">{error}</p>}
    {tasks && <div className="grid min-w-0 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="min-w-0 border border-[#b8bcb1] bg-[#fbfaf4] p-3">
        <div className="flex items-center justify-between gap-2 border-b border-[#b8bcb1] pb-3">
          <h4 className="font-semibold" aria-live="polite">{monthFormat.format(new Date(month + "-01T00:00:00Z"))}</h4>
          <div className="flex gap-2"><button aria-label="Previous month" className={control+" px-2"} disabled={shiftMonth(month,-1)===month} onClick={()=>navigate(-1)}><ChevronLeft aria-hidden="true" size={18}/></button>
            <button aria-label="Next month" className={control+" px-2"} disabled={shiftMonth(month,1)===month} onClick={()=>navigate(1)}><ChevronRight aria-hidden="true" size={18}/></button></div>
        </div>
        <div className="mt-3 grid grid-cols-7 gap-1 text-center text-xs font-medium text-[#52665e]" aria-hidden="true">{weekdays.map((day,i)=><span key={i}>{day}</span>)}</div>
        <div className="mt-2 grid grid-cols-7 gap-1">
          {days.map((date,i)=>{
            if (!date) return <div key={i}/>;
            const count=counts.get(date);
            return <button key={i} type="button" aria-label={date + ": " +(count?.all??0)+" reminders, "+(count?.exceptions??0)+" exception reviews"} aria-pressed={!showAll&&selected===date}
              onClick={()=>{setSelected(date);setShowAll(false)}} className={"flex min-h-12 min-w-0 flex-col items-center justify-center border px-0.5 py-1 text-xs focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#264f46] "+
                (!showAll&&date===selected?"border-[#234d43] bg-[#dce8dd] font-semibold":"border-[#d2d5ca] hover:bg-[#e5e8e1]")}>
              <span>{Number(date.slice(-2))}</span>
              {count && <span className={"mt-1 text-[10px] font-semibold "+(count.exceptions?"text-[#93402b]":"text-[#234d43]")}>{count.all}</span>}
            </button>;
          })}
        </div>
        <p className="mt-3 text-xs text-[#52665e]">Numbers denote reminders; highlighted dates select the agenda. Exception dates are labeled with their counts.</p>
      </div>
      <div className="min-w-0 border border-[#b8bcb1] bg-[#fbfaf4]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#b8bcb1] p-3"><div><h4 className="font-semibold">{showAll ? "All reminders" : selected}</h4><p className="text-xs text-[#52665e]" aria-live="polite">{visible.length} shown • {tasks.length} total draft reminders</p></div><button className={control} aria-pressed={showAll} onClick={()=>setShowAll(v=>!v)}>{showAll?"Selected day":"All reminders"}</button></div>
        {!visible.length && <p className="p-4 text-sm text-[#52665e]">No reminders on this day. Pick a date with a count or view all reminders.</p>}
        <ul className="max-h-[32rem] divide-y divide-[#d2d5ca] overflow-y-auto">
          {visible.map(task=><li key={task.id} className="grid min-w-0 gap-2 p-3"><div className="flex flex-wrap gap-2"><span className={"text-xs font-semibold "+(task.kind==="exception"?"text-[#93402b]":"text-[#234d43]")}>{task.kind==="exception"?"Exception review":"Delivery verification"}</span><span className="text-xs text-[#52665e]">Source due {task.due}</span></div>
            <p className="break-all text-sm font-semibold">{taskTitle(task)}</p><p className="text-xs leading-5 text-[#52665e]">{task.evidence}{task.suggested!==task.scheduled?" Suggested reminder: "+task.suggested+".":""}</p>
            <label className="grid max-w-52 gap-1 text-xs font-medium">Reminder date for {task.order} ({task.kind})
              <input type="date" value={task.scheduled} className={control} onChange={e=>{if(validDate(e.target.value)){setTasks(old=>old?changeFollowup(old,task.id,e.target.value):null);setSelected(e.target.value);setMonth(e.target.value.slice(0,7));}}}/>
            </label></li>)}
        </ul>
      </div>
      <p className="text-xs leading-5 text-[#52665e] lg:col-span-2">Draft only. Export includes order IDs and plan evidence; check confidentiality before importing or sharing. No calendar is connected, no invitations are sent, and no shipment is scheduled automatically.</p>
    </div>}
  </section>
}
