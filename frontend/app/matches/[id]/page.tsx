"use client";
import { Suspense, useEffect, useRef } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Activity, Bot, List, Users } from "lucide-react";
import { useQueryState } from "@/hooks/use-query-state";
import { useApi } from "@/hooks/use-api";
import { Card, Heading, Note, Scoreboard, State } from "@/components/ui";
import { ImpactBreakdown } from "@/components/impact";
import { RoundReview } from "@/components/round-review";
import { mapNumber, stageLine } from "@/lib/format";
import type { Game, Performance, Round } from "@/types/api";

function Analysis() {
  const {id} = useParams<{id: string}>();
  const {params, update} = useQueryState();
  const player = params.get("player") || "";
  const game = useApi<Game>(`/api/matches/${id}`);
  const players = useApi<Performance[]>(`/api/matches/${id}/players`);
  const rounds = useApi<Round[]>(`/api/matches/${id}/rounds`);
  const g = game.data;
  const performance = player ? players.data?.find(p => String(p.player_id) === player) : players.data?.[0];
  const breakdownHeading = useRef<HTMLHeadingElement>(null);
  const initialAnchor = useRef<string | null>(null);
  useEffect(() => {
    // Capture the arrival fragment before async sections acquire their final heights.
    initialAnchor.current = window.location.hash.slice(1);
  }, [id]);
  useEffect(() => {
    const anchor = initialAnchor.current;
    if (!g || rounds.loading || players.loading || !anchor) return;
    if (window.location.hash === `#${anchor}`) document.getElementById(anchor)?.scrollIntoView();
    initialAnchor.current = null;
  }, [g, rounds.loading, players.loading]);
  function inspectPlayer(playerId: number) {
    update({player: playerId}, false, "player-breakdown");
    breakdownHeading.current?.focus({preventScroll: true});
    breakdownHeading.current?.scrollIntoView({block: "start"});
  }
  return <><Heading eyebrow={`MATCH ${id}`} title={g ? `${g.map} / Match analysis` : "Match analysis"} description={g ? `${g.season} · ${g.tournament_name} · ${stageLine(g)} · ${mapNumber(g)}` : "Loading historical game"}/>
    <State loading={game.loading} error={game.error} retry={game.retry}/>{g && <>
      <section className="match-scorecard" aria-label="Match score">
        <div className="scorecard-meta"><strong>{g.outcome_reliable ? "Final score" : "Unreliable final outcome"}</strong><span>{g.map} · {g.num_rounds} rounds</span></div>
        <div className="scorecard-matchup">{[1, 2].map(side => <div key={side} className={`scorecard-team team-${side}`}>
          <div><small>Team {side}</small><h2>{side === 1 ? g.team1_name : g.team2_name}</h2></div>
          <strong>{side === 1 ? g.team1_score : g.team2_score}</strong>
        </div>)}</div>
        <div className="scorecard-foot"><span>{stageLine(g)} · {mapNumber(g)}</span><span>{g.split} partition</span></div>
      </section>
      <nav className="match-jumps" aria-label="Match sections">
        <a href="#rounds"><Activity size={15}/> Rounds</a><a href="#scoreboards"><List size={15}/> Scoreboards</a><a href="#player-breakdown"><Users size={15}/> Player breakdown</a>
      </nav>
      <div id="rounds" tabIndex={-1}><Card title="Round-by-round" subtitle="Team 1’s win estimate before each round. Gaps indicate unavailable estimates. Buys are shown for rounds that have economy data.">
        <State loading={rounds.loading} error={rounds.error} retry={rounds.retry}/>{rounds.data && <RoundReview game={g} rounds={rounds.data}/>}
      </Card></div>
      <h2 className="scoreboards-heading" id="scoreboards" tabIndex={-1}>Team scoreboards</h2>
      <State loading={players.loading} error={players.error} retry={players.retry}/>{players.data && [1, 2].map(side => {
        const team = players.data!.filter(p => p.team_side === side);
        return <Card key={side} title={side === 1 ? g.team1_name : g.team2_name} subtitle={`Team ${side} · ${team.length} players`}>
          <Scoreboard players={team} selected={performance?.player_id} onInspect={inspectPlayer}/>
        </Card>;
      })}
      {players.data && player && !performance && <Note>The selected player is not in this match. Choose a player below.</Note>}
      <div className="section-title"><div><h2 id="player-breakdown" tabIndex={-1} ref={breakdownHeading}>Player breakdown</h2><p>Choose a player to inspect their contextual estimate.</p></div>
        <div className="inline-controls"><select aria-label="Select player for breakdown" value={performance?.player_id || ""} onChange={e => update({player: e.target.value})} disabled={players.loading || !players.data?.length}>
          {!performance && <option value="" disabled>Choose a player</option>}{players.data?.map(p => <option key={p.player_id} value={p.player_id}>{p.player_name} · {p.agent}</option>)}
        </select>{performance && <Link className="button primary" href={`/coach?player=${performance.player_id}&game=${id}`}><Bot size={16}/> Coach</Link>}</div>
      </div>
      {performance && <ImpactBreakdown impact={performance.impact}/>}
      <Note>{g.split === "test" ? "This series belongs to the held-out test partition." : `This series belongs to the ${g.split} partition. Only test-partition games have held-out test predictions.`} Team numbers follow the source record. Attacking and defending sides can change during play.</Note>
    </>}
  </>;
}
export default function MatchPage() {return <Suspense fallback={<State loading/>}><Analysis/></Suspense>;}
