"use client";
import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useQueryState } from "@/hooks/use-query-state";
import { useDebounced } from "@/hooks/use-debounced";
import { ArrowUpRight, Bot, Check, ChevronLeft, ChevronRight, LoaderCircle, Search, Sparkles } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { Card, Heading, Note, Stat, State } from "@/components/ui";
import { list, number, ordinal, stageLine } from "@/lib/format";
import { fetchEnvelope } from "@/lib/api";
import type { Coach, Performance, Player } from "@/types/api";

function validReport(report: Coach, playerId: number, gameId: number) {
  if (report.player_id !== playerId || report.game_id !== gameId) return false;
  if (![report.player_name, report.agent, report.assessment, report.model_version].every(value => typeof value === "string")) return false;
  if (![report.score, report.percentile, report.peer_count].every(Number.isFinite)) return false;
  if (!Array.isArray(report.history_game_ids) || report.history_game_ids.length !== report.history_count
      || !report.history_game_ids.every(Number.isSafeInteger)) return false;
  if (!Array.isArray(report.limitations) || !report.limitations.every(value => typeof value === "string")) return false;
  if (!Array.isArray(report.missing_components) || !report.missing_components.every(value => typeof value === "string")) return false;
  return Array.isArray(report.evidence) && report.evidence.length > 0 && report.evidence.every(item =>
    typeof item?.id === "string" && typeof item.component === "string"
    && typeof item.statement === "string" && typeof item.suggestion === "string"
    && ["strength", "context", "review_priority"].includes(item.category)
    && ["repeated", "isolated", "limited_history", "within_reference"].includes(item.pattern)
    && item.source?.player_id === playerId && item.source.game_id === gameId
    && item.source.metric === item.component && item.source.model_version === report.model_version
  );
}

const historyPageSize = 100;

// Inside a season-and-tournament group the stage tells maps apart; on its own an option also
// names the tournament.
function gameLabel(performance: Performance, grouped = true) {
  const {game} = performance;
  return `${game.map} · ${grouped ? stageLine(game) : `${game.season} ${game.tournament_name}`} · ${performance.agent}`;
}

function CoachView() {
  const {params, update, page} = useQueryState();
  const player = params.get("player") || "";
  const game = params.get("game") || "";
  const query = params.get("q") || "";
  const settledQuery = useDebounced(query);
  const [report, setReport] = useState<Coach>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const activeRequest = useRef<AbortController | null>(null);
  // Leaving the page aborts the request. React may also run this cleanup and then the effect
  // again while the page stays, as it does on every mount in development, so the abort waits
  // a microtask to see which it was. Aborting at once left a request that was started before
  // the first effects ran cancelled, with the button stuck on "Preparing evidence…".
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      queueMicrotask(() => { if (!mounted.current) activeRequest.current?.abort(); });
    };
  }, []);
  const search = useApi<Player[]>(`/api/players?q=${encodeURIComponent(settledQuery)}&page_size=8`, {keepPreviousData: true});
  const historyUrl = player ? `/api/players/${player}/matches?page_size=${historyPageSize}` : null;
  const recent = useApi<Performance[]>(historyUrl);
  const total = recent.meta?.total ?? 0;
  const lastPage = Math.max(1, Math.ceil(total / historyPageSize));
  const historyPage = Math.min(page, lastPage);
  const older = useApi<Performance[]>(historyUrl && historyPage > 1 ? `${historyUrl}&page=${historyPage}` : null);
  const history = historyPage === 1 ? recent : older;
  // Paging the menu must not change the performance being reviewed.
  const gameId = game || String(recent.data?.[0]?.game.id || "");
  const pinned = recent.data?.find(row => String(row.game.id) === gameId);
  // History arrives newest first, so the maps of one tournament are next to each other.
  const groups = new Map<string, {label: string; rows: Performance[]}>();
  for (const row of history.data ?? []) {
    const key = `${row.game.season}:${row.game.tournament_id}`;
    if (!groups.has(key)) groups.set(key, {label: `${row.game.season} · ${row.game.tournament_name}`, rows: []});
    groups.get(key)!.rows.push(row);
  }
  function resetReport() {
    activeRequest.current?.abort();
    activeRequest.current = null;
    setPending(false); setError(""); setReport(undefined);
  }
  async function generate() {
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setPending(true); setError(""); setReport(undefined);
    try {
      const body = await fetchEnvelope<Coach>("/api/analysis/coach", {method: "POST", signal: controller.signal, headers: {"Content-Type": "application/json"}, body: JSON.stringify({player_id: Number(player), game_id: Number(gameId)})});
      if (activeRequest.current !== controller || controller.signal.aborted) return;
      if (!validReport(body.data, Number(player), Number(gameId))) {
        throw new Error("Unexpected coaching response. Please retry.");
      }
      setReport(body.data);
    } catch (e) {
      if (activeRequest.current === controller && !controller.signal.aborted) {
        setError(e instanceof Error ? e.message : "Unexpected error");
      }
    } finally {
      if (activeRequest.current === controller && !controller.signal.aborted) setPending(false);
    }
  }
  return <><Heading eyebrow="PLAYER ANALYSIS" title="Performance coach" description="Review a player’s strengths and priorities against historical peers."/>
    <div className="coach-layout"><Card title="Choose a performance" subtitle="Historical players and matches">
      <label className="field-label" htmlFor="coach-search">Find a player</label>
      <label className="search-input"><Search size={17}/><input id="coach-search" value={query} placeholder="Search player name…" onChange={e => update({q: e.target.value}, true)}/></label>
      <div className="coach-player-list"><State loading={search.loading && !search.data} error={search.error} retry={search.retry}/>
        {search.data?.map(p => <button type="button" key={p.id} className={player === String(p.id) ? "chosen" : ""} aria-pressed={player === String(p.id)}
          onClick={() => {if (player !== String(p.id)) update({player: p.id, game: "", page: 1});}}>
          <strong>{p.name}</strong><small>{number(p.games)} maps</small>{player === String(p.id) && <Check size={15}/>}
        </button>)}
      </div>
      <label className="field-label" htmlFor="coach-match">Select a match</label>
      <State error={history.error} retry={history.retry}/>
      <select id="coach-match" value={gameId} onChange={e => {resetReport(); update({game: e.target.value});}} disabled={!player || history.loading || (!history.data?.length && !gameId)}>
        {!gameId && <option value="">{!player ? "Choose a player first" : history.loading ? "Loading matches…" : history.error ? "Matches unavailable" : "No matches available"}</option>}
        {gameId && !history.data?.some(p => String(p.game.id) === gameId) && <option value={gameId}>{pinned ? gameLabel(pinned, false) : `Game ${gameId}`}</option>}
        {Array.from(groups, ([key, group]) => <optgroup key={key} label={group.label}>
          {group.rows.map(row => <option key={row.game.id} value={row.game.id}>{gameLabel(row)}</option>)}
        </optgroup>)}
      </select>
      {lastPage > 1 && <div className="history-pager" aria-label="Match history pages" role="group">
        <button className="icon-button" type="button" aria-label="Newer matches" title="Newer matches" disabled={historyPage === 1} onClick={() => update({page: historyPage - 1})}><ChevronLeft size={16}/></button>
        <span aria-live="polite">{number((historyPage - 1) * historyPageSize + 1)}–{number(Math.min(historyPage * historyPageSize, total))} of {number(total)} matches</span>
        <button className="icon-button" type="button" aria-label="Older matches" title="Older matches" disabled={historyPage === lastPage} onClick={() => update({page: historyPage + 1})}><ChevronRight size={16}/></button>
      </div>}
      <button type="button" className="button primary full-width" disabled={!player || !gameId || pending} onClick={generate}>
        {pending ? <LoaderCircle className="spin" size={16}/> : <Sparkles size={16}/>}
        {pending ? "Preparing evidence…" : "Analyze performance"}
      </button>
    </Card>
    <div><State loading={pending} error={error} retry={generate}/>{!report && !pending && !error && <div className="coach-empty"><span className="coach-symbol"><Bot size={38}/></span><h2>A clearer next step.</h2><p>Select a player and a match to see strengths, review priorities, and the numbers supporting each observation.</p><div className="coach-guarantees"><span><Check size={14}/> Real source statistics</span><span><Check size={14}/> Historical peer comparisons</span><span><Check size={14}/> No invented gameplay events</span></div></div>}{report && <div className="coach-report"><div className="section-title"><div><div className="eyebrow">PERFORMANCE REVIEW</div><h2>{report.player_name} <span className="muted">/ {report.agent}</span></h2></div><Link className="button secondary" href={`/matches/${report.game_id}?player=${report.player_id}`}>Source match <ArrowUpRight size={14}/></Link></div><div className="stats-grid compact"><Stat label="Contextual index" value={number(report.score, 1)} sub="Heuristic composite"/><Stat label="Peer percentile" value={ordinal(report.percentile)} sub={`${number(report.peer_count)} historical references`}/>{report.missing_components.length > 0 && <Stat label="Not assessed" value={`${report.missing_components.length} ${report.missing_components.length === 1 ? "part" : "parts"}`} sub={`No ${list(report.missing_components.map(name => name.toLowerCase()))} statistics on this map’s scoreboard. Left out, not counted as zero.`}/>}</div><Note><strong>{report.assessment}</strong><br/>Compared with {report.history_count} earlier same-agent games. {report.history_game_ids.map(id => <Link key={id} href={`/matches/${id}?player=${report.player_id}`}>Game #{id}</Link>)}</Note>{report.evidence.map((e, i) => <Card className="evidence-card" key={e.id}><div className="evidence-heading"><span className={`evidence-number ${e.category === "strength" ? "positive-text" : e.category === "context" ? "muted" : "red"}`}>0{i+1}</span><div><div className="eyebrow">{e.category === "strength" ? "RELATIVE STRENGTH" : e.category === "context" ? "CONTEXT" : e.pattern === "repeated" ? "REPEATED REVIEW PRIORITY" : e.pattern === "isolated" ? "ISOLATED DIP" : "REVIEW PRIORITY · LIMITED HISTORY"}</div><h3>{e.component}</h3></div></div><p>{e.statement}</p>{e.prior_missing > 0 && <p className="small-caption">{number(e.prior_missing)} earlier {e.prior_missing === 1 ? "game has" : "games have"} no {e.component.toLowerCase()} statistics and {e.prior_missing === 1 ? "was" : "were"} left out of this comparison.</p>}<div className="suggestion">{e.suggestion}</div><Link className="evidence-source" href={`/matches/${e.source.game_id}?player=${e.source.player_id}`}>Evidence: game #{e.source.game_id} · {e.source.metric} <ArrowUpRight size={12}/></Link></Card>)}<Note>{report.limitations.join(" ")}</Note></div>}</div></div>
  </>;
}
function SelectedCoach() {
  const {params} = useQueryState();
  // Remount the report/request lifecycle when a link or browser history changes performance.
  return <CoachView key={`${params.get("player")}:${params.get("game")}`}/>;
}
export default function CoachPage() {return <Suspense fallback={<State loading/>}><SelectedCoach/></Suspense>;}
