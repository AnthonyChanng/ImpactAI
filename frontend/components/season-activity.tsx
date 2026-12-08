import Link from "next/link";
import { number, seasonRange } from "@/lib/format";
import type { Overview } from "@/types/api";

const splitWords: Record<string, string> = {train: "model training", validation: "validation", test: "held-out test"};

// One bar per season, each a link to that season's matches. The dataset has no dates, so the
// season is the only calendar there is.
export function SeasonActivity({seasons}: {seasons: Overview["seasons"]}) {
  if (!seasons.length) return null;
  const maxMaps = Math.max(1, ...seasons.map(row => row.maps));
  const total = seasons.reduce((sum, row) => sum + row.maps, 0);
  const splits = Object.keys(splitWords).map(split => ({split, seasons: seasons.filter(row => row.split === split).map(row => row.season)})).filter(group => group.seasons.length);
  return <section className="archive-activity" aria-labelledby="activity-title">
    <div className="activity-heading"><h2 id="activity-title">Maps per season</h2></div>
    <div className="activity-reading"><strong>{number(total)}</strong> {total === 1 ? "map" : "maps"} in {seasons.length} {seasons.length === 1 ? "season" : "seasons"}</div>
    <ol className="season-bars" aria-label="Maps per season">
      {seasons.map(row => <li key={row.season}>
        <Link href={`/matches?season=${row.season}`} aria-label={`${row.season}: ${number(row.maps)} ${row.maps === 1 ? "map" : "maps"}. View matches.`} title={`${row.season} · ${number(row.maps)} maps in ${number(row.series)} series`}>
          <span className="season-count">{number(row.maps)}</span>
          <span className="season-track"><span style={{height: `${row.maps / maxMaps * 100}%`}}/></span>
          <span className="season-label">{row.season}</span>
        </Link>
      </li>)}
    </ol>
    {splits.length > 0 && <p className="activity-axis">{splits.map(group => `${seasonRange(group.seasons)} ${splitWords[group.split]}`).join(" · ")}</p>}
  </section>;
}
