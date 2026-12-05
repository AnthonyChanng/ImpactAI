import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { date } from "@/lib/format";
import type { Game } from "@/types/api";

export function MatchList({games}: {games: Game[]}) {
  if (!games.length) return null;
  return <div className="match-list">
    <div className="match-list-head" aria-hidden="true"><span>Teams / Score</span><span>Map</span><span>Date</span><span>Partition</span></div>
    <ul aria-label="Matches">{games.map(game => <li key={game.id}>
      <Link href={`/matches/${game.id}`} className="match-result">
        <div className="match-result-teams">
          <div><span>{game.team1_name}</span><strong>{game.team1_score}</strong></div>
          <div><span>{game.team2_name}</span><strong>{game.team2_score}</strong></div>
          <small>{game.event}{!game.outcome_reliable && " · Unreliable outcome"}</small>
        </div>
        <span className={`map-chip map-${game.map.toLowerCase()}`}>{game.map}</span>
        <time dateTime={game.date.slice(0, 10)}>{date(game.date)}</time>
        <span className="partition">{game.split}</span>
        <ArrowUpRight className="match-open" size={17} aria-hidden="true"/>
      </Link>
    </li>)}</ul>
  </div>;
}
