import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { stageLine } from "@/lib/format";
import type { Game } from "@/types/api";

export function MatchList({games}: {games: Game[]}) {
  if (!games.length) return null;
  return <div className="match-list">
    <div className="match-list-head" aria-hidden="true"><span>Teams / Score</span><span>Map</span><span>Tournament / Stage</span><span>Partition</span></div>
    <ul aria-label="Matches">{games.map(game => <li key={game.id}>
      <Link href={`/matches/${game.id}`} className="match-result">
        <div className="match-result-teams">
          <div><span>{game.team1_name}</span><strong>{game.team1_score}</strong></div>
          <div><span>{game.team2_name}</span><strong>{game.team2_score}</strong></div>
          {!game.outcome_reliable && <small>Unreliable outcome</small>}
        </div>
        <span className={`map-chip map-${game.map.toLowerCase()}`}>{game.map}</span>
        <span className="match-context"><span>{game.tournament_name}</span><small>{game.season} · {stageLine(game)}</small></span>
        <span className="partition">{game.split}</span>
        <ArrowUpRight className="match-open" size={17} aria-hidden="true"/>
      </Link>
    </li>)}</ul>
  </div>;
}
