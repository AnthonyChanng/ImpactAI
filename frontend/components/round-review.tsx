"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useQueryState } from "@/hooks/use-query-state";
import { buyClass, number, percent } from "@/lib/format";
import type { Game, Round } from "@/types/api";
import { TrendChart } from "./charts";

const phases = [
  {label: "First half", start: 1, end: 12},
  {label: "Second half", start: 13, end: 24},
  {label: "Overtime", start: 25, end: Infinity},
];

// A round has all its buy-phase values or none. Without them nothing is said about the buy:
// an absent value is not an eco round.
function buys(round: Round) {
  if (round.team1_buy_class === null || round.team2_buy_class === null) return null;
  return [
    {buy: round.team1_buy_class, loadout: round.team1_loadout_value, credits: round.team1_remaining_credits},
    {buy: round.team2_buy_class, loadout: round.team2_loadout_value, credits: round.team2_remaining_credits},
  ];
}

export function RoundReview({game, rounds}: {game: Game; rounds: Round[]}) {
  const {params, update} = useQueryState();
  if (!rounds.length) return <p className="round-empty">No rounds were recorded for this game.</p>;
  const requested = params.get("round");
  const index = requested === null ? 0 : rounds.findIndex(row => String(row.number) === requested);
  const round = rounds[index];
  function select(number: number) { update({round: number}); }
  const economy = round && buys(round);
  const teams = [game.team1_name, game.team2_name];

  return <>
    <TrendChart data={rounds.map(row => ({label: `R${row.number}`, value: row.probability === null ? null : row.probability * 100}))}
      label="Team 1 pre-round probability (%)" selectedLabel={round && `R${round.number}`} percent/>
    <div className="round-legend"><span><i className="team1-dot"/>{game.team1_name}</span><span><i className="team2-dot"/>{game.team2_name}</span></div>
    <div className="round-groups" role="toolbar" aria-label="Choose a round">
      {phases.map(phase => {
        const rows = rounds.filter(row => row.number >= phase.start && row.number <= phase.end);
        if (!rows.length) return null;
        const won = rows.filter(row => row.team1_won).length;
        return <div className="round-phase" role="group" aria-label={phase.label} key={phase.start}>
          <div className="round-phase-heading"><strong>{phase.label}</strong><span aria-label={`${game.team1_name} won ${won} rounds, ${game.team2_name} won ${rows.length - won}`}>{won} – {rows.length - won}</span></div>
          <div className="round-timeline">{rows.map(row => <button type="button" key={row.number} id={`round-choice-${row.number}`}
            className={row.team1_won ? "round-team1" : "round-team2"} aria-label={`Round ${row.number}: team ${row.team1_won ? 1 : 2} won`}
            title={`Round ${row.number} · ${row.team1_won ? game.team1_name : game.team2_name}${row.team1_buy_class !== null && row.team2_buy_class !== null ? ` · ${buyClass(row.team1_buy_class)} vs ${buyClass(row.team2_buy_class)}` : ""}`} aria-pressed={round?.number === row.number}
            tabIndex={row.number === (round ?? rounds[0]).number ? 0 : -1} onClick={() => select(row.number)}
            onKeyDown={event => {
              const here = rounds.indexOf(row);
              let next: Round | undefined;
              switch (event.key) {
                case "ArrowLeft": next = rounds[here - 1]; break;
                case "ArrowRight": next = rounds[here + 1]; break;
                case "Home": next = rounds[0]; break;
                case "End": next = rounds.at(-1); break;
                default: return;
              }
              event.preventDefault();
              if (next) { select(next.number); document.getElementById(`round-choice-${next.number}`)?.focus(); }
            }}>{row.number}</button>)}</div>
        </div>;
      })}
    </div>
    {round ? <div className="round-inspector">
      <div className="round-inspector-heading"><h3>ROUND {round.number}</h3><div className="round-stepper">
        <button type="button" className="icon-button" aria-label="Previous round" disabled={index === 0} onClick={() => select(rounds[index - 1].number)}><ChevronLeft size={17}/></button>
        <button type="button" className="icon-button" aria-label="Next round" disabled={index === rounds.length - 1} onClick={() => select(rounds[index + 1].number)}><ChevronRight size={17}/></button>
      </div></div>
      <dl className="round-facts" aria-live="polite" aria-atomic="true">
        <div><dt>Pre-round score</dt><dd>{round.team1_pre_score} : {round.team2_pre_score}</dd></div>
        <div><dt>Team 1 side</dt><dd className="capitalize">{round.team1_side}</dd></div>
        <div><dt>Team 1 win estimate</dt><dd>{round.probability === null ? "Unavailable" : percent(round.probability)}</dd></div>
        <div><dt>Round winner</dt><dd>{round.team1_won ? game.team1_name : game.team2_name}<small>{round.win_type}</small></dd></div>
        {economy && economy.map((side, i) => <div key={i}><dt>{teams[i]} buy</dt><dd>{buyClass(side.buy)}<small>Loadout {number(side.loadout)} · {number(side.credits)} credits left</small></dd></div>)}
      </dl>
    </div> : <div className="round-unavailable"><p>This round is unavailable for this match.</p><button type="button" className="button secondary" onClick={() => select(rounds[0].number)}>View round {rounds[0].number}</button></div>}
  </>;
}
