"use client";
import { Suspense, useRef } from "react";
import { useQueryState } from "@/hooks/use-query-state";
import { useDebounced } from "@/hooks/use-debounced";
import { Search } from "lucide-react";
import { MatchList } from "@/components/match-list";
import { useApi } from "@/hooks/use-api";
import { Card, ClearFilters, Heading, Pagination, State } from "@/components/ui";
import type { Game, Overview, Tournament } from "@/types/api";

function MatchSearch() {
  const {params: query, update, page} = useQueryState();
  const map = query.get("map") || "";
  const season = query.get("season") || "";
  const tournamentId = query.get("tournament_id") || "";
  const search = query.get("tournament") || "";
  const searchInput = useRef<HTMLInputElement>(null);
  const settledSearch = useDebounced(search);
  // Only filters in use are sent: the API rejects a parameter it does not know.
  const params = new URLSearchParams({page: String(page)});
  for (const [key, value] of [["map", map], ["season", season], ["tournament_id", tournamentId], ["tournament", settledSearch]]) if (value) params.set(key, value);
  const api = useApi<Game[]>(`/api/matches?${params}`, {keepPreviousData: true});
  const overview = useApi<Overview>("/api/overview");
  const tournaments = useApi<Tournament[]>(`/api/tournaments${season ? `?season=${encodeURIComponent(season)}` : ""}`, {keepPreviousData: true});
  const listed = tournaments.data ?? [];
  const seasons = Array.from(new Set(listed.map(row => row.season)));
  return <><Heading eyebrow="PROFESSIONAL ESPORTS" title="Match archive" description="Explore scoreboards, contextual performances, and pre-round estimates."/>
    <Card><div className="filters match-filters">
      <label className="search-input"><Search size={17}/><input ref={searchInput} aria-label="Search tournaments" placeholder="Search a tournament…" value={search} onChange={e => {update({tournament: e.target.value, page: 1}, true);}}/></label>
      <select aria-label="Filter by season" value={season} onChange={e => {update({season: e.target.value, tournament_id: "", page: 1});}}><option value="">All seasons</option>{overview.data?.seasons.map(row => <option key={row.season} value={row.season}>{row.season}</option>)}</select>
      <select className="tournament-filter" aria-label="Filter by tournament" value={tournamentId} onChange={e => {update({tournament_id: e.target.value, page: 1});}}>
        <option value="">{season ? `All ${season} tournaments` : "All tournaments"}</option>
        {tournamentId && !listed.some(row => String(row.id) === tournamentId) && <option value={tournamentId}>Tournament {tournamentId}</option>}
        {season ? listed.map(row => <option key={row.id} value={row.id}>{row.name}</option>)
          : seasons.map(year => <optgroup key={year} label={String(year)}>{listed.filter(row => row.season === year).map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</optgroup>)}
      </select>
      <select aria-label="Filter by map" value={map} onChange={e => {update({map: e.target.value, page: 1});}}><option value="">All maps</option>{overview.data?.maps.map(m => <option key={m}>{m}</option>)}</select>
      {(search || map || season || tournamentId) && <ClearFilters onClick={() => {update({tournament: "", map: "", season: "", tournament_id: "", page: 1}); searchInput.current?.focus();}}/>}
    </div><div role="status" className="refresh-status">{api.refreshing || search !== settledSearch ? "Updating results…" : ""}</div><State loading={api.loading && !api.data} error={api.error} retry={api.retry} empty={api.data?.length === 0}/>{api.data && <><MatchList games={api.data}/><Pagination page={page} total={api.meta?.total || 0} setPage={page => update({page})} disabled={api.loading}/></>}</Card>
  </>;
}

export default function MatchesPage() {return <Suspense fallback={<State loading/>}><MatchSearch/></Suspense>;}
