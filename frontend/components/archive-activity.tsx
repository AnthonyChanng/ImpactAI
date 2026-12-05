"use client";

import Link from "next/link";
import { useQueryState } from "@/hooks/use-query-state";
import { ArrowRight } from "lucide-react";
import { number } from "@/lib/format";
import type { Overview } from "@/types/api";

const monthFormat = new Intl.DateTimeFormat("en-US", {month: "short", year: "numeric", timeZone: "UTC"});
const monthLabel = (month: string) => monthFormat.format(new Date(`${month}-01T00:00:00Z`));

export function ArchiveActivity({months}: {months: Overview["trends"]}) {
  const {params, update} = useQueryState();
  const current = months.find(row => row.month === params.get("month")) ?? months.at(-1);
  if (!current) return null;
  const maxGames = Math.max(1, ...months.map(row => row.games));
  const [year, month] = current.month.split("-").map(Number);
  const end = new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
  return <section className="archive-activity" aria-labelledby="activity-title">
    <div className="activity-heading">
      <h2 id="activity-title">Match activity</h2>
      <select aria-label="Match activity month" value={current.month} onChange={event => update({month: event.target.value})}>
        {months.map(row => <option key={row.month} value={row.month}>{monthLabel(row.month)}</option>)}
      </select>
    </div>
    <div className="activity-reading" aria-live="polite"><strong>{number(current.games)}</strong> {current.games === 1 ? "game" : "games"} in {monthLabel(current.month)}</div>
    <div className="activity-bars" aria-hidden="true">
      {months.map(row => <div key={row.month} className={row.month === current.month ? "current-month" : undefined} title={`${monthLabel(row.month)} · ${number(row.games)} games`} style={{height: `${row.games / maxGames * 100}%`}}/>)}
    </div>
    <div className="activity-axis" aria-hidden="true"><span>{monthLabel(months[0].month)}</span>{months.length > 1 && <span>{monthLabel(months[months.length - 1].month)}</span>}</div>
    <Link href={`/matches?date_from=${current.month}-01&date_to=${end}`} className="activity-link">View this month’s matches <ArrowRight size={15}/></Link>
  </section>;
}
