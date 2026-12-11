"use client";
import Link from "next/link";
import { ArrowRight, ArrowUpRight, Crosshair, FlaskConical, Layers3, Swords, Users } from "lucide-react";
import { MatchList } from "@/components/match-list";
import { useApi } from "@/hooks/use-api";
import { BarPlot } from "@/components/charts";
import { SeasonActivity } from "@/components/season-activity";
import { Card, Note, Stat, State } from "@/components/ui";
import { number } from "@/lib/format";
import type { Game, Overview } from "@/types/api";

export default function OverviewPage() {
  const {data, meta, loading, error, retry} = useApi<Overview>("/api/overview");
  const recent = useApi<Game[]>("/api/matches?page_size=5");
  return <div className="overview-page">
    <section className="archive-hero" aria-labelledby="archive-title">
      <div className="archive-intro">
        <div className="archive-kicker"><Crosshair size={15} aria-hidden="true"/> VALORANT <span>/</span> PRO ESPORTS</div>
        <h1 id="archive-title">Performance <em>archive.</em></h1>
        <p>Explore players, match results, and round-by-round performance in professional VALORANT.</p>
        <div className="archive-actions">
          <Link className="button primary" href="/players">Explore players <ArrowUpRight size={16}/></Link>
          <Link className="button secondary" href="/matches">Browse matches <ArrowRight size={15}/></Link>
        </div>
      </div>
      {data && <SeasonActivity seasons={data.seasons}/>}
    </section>
    <State loading={loading} error={error} retry={retry}/>{data && <>
      <div className="stats-grid">
        <Stat label="Games analyzed" value={number(data.games)} sub={`${number(data.series)} professional series`} icon={<Swords size={18}/>}/>
        <Stat label="Players in the dataset" value={number(data.players)} sub={`${number(data.player_records)} player performances`} icon={<Users size={18}/>}/>
        <Stat label="Rounds observed" value={number(data.rounds)} sub={data.first_season === null || data.last_season === null ? "Round-by-round score progression" : `Seasons ${data.first_season}–${data.last_season}`} icon={<Layers3 size={18}/>}/>
        <Stat label="Model pipeline" value="Trained" sub={meta?.model_version || "Versioned artifacts"} icon={<FlaskConical size={18}/>} accent/>
      </div>
      <div className="overview-main">
        <Card className="distribution-card" title="Performance distribution" subtitle="Player performances by contextual index">
          <BarPlot data={data.distribution.map(d => ({label: d.name, value: d.count}))} label="Player performances"/>
          <div className="chart-foot"><span>Below peer reference</span><span>Above peer reference</span></div>
        </Card>
        <Card className="agent-card" title="Most selected agents" subtitle="Ranked by player appearances">
          <div className="agent-list">{data.agents.slice(0, 6).map(agent => <Link key={agent.name} href={`/players?${new URLSearchParams({agent: agent.name})}`} className="agent-item">
            <span className={`agent-avatar agent-${agent.name}`}>{agent.name.slice(0, 2).toUpperCase()}</span>
            <div className="agent-info"><div><strong>{agent.name}</strong><span>{number(agent.count)}</span></div>
              <div className="agent-track"><span style={{width: `${agent.count / Math.max(1, data.agents[0].count) * 100}%`}}/></div>
            </div><ArrowUpRight size={15} aria-hidden="true"/>
          </Link>)}</div>
          <Link href="/agents" className="text-link">View agent analytics <ArrowRight size={15}/></Link>
        </Card>
      </div>
      <Card title="Latest in the archive" subtitle="The last maps played, in order of play" action={<Link className="text-link" href="/matches">All matches <ArrowRight size={15}/></Link>}>
        <State loading={recent.loading} error={recent.error} retry={recent.retry}/>{recent.data && <MatchList games={recent.data}/>}
      </Card>
      <Card title="Model methodology" action={<Link className="text-link" href="/models">Model insights <ArrowUpRight size={15}/></Link>}>
        <div className="model-mini"><div><span>Round outcome</span><strong>{data.round_model.replaceAll("_", " ")}</strong></div><div><span>Player association</span><strong>{data.player_model.replaceAll("_", " ")}</strong></div></div>
        <Note>The contextual index compares six components with historical peers. It does not measure causal contribution, rank, or kill-by-kill win probability added.</Note>
      </Card>
    </>}
  </div>;
}
