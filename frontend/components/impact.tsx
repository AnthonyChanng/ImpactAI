"use client";
import type { Impact, PeerRanges } from "@/types/api";
import { useApi } from "@/hooks/use-api";
import { Card, Note, State } from "@/components/ui";
import { BarPlot } from "@/components/charts";
import { DASH, featureName, list, number, percent, ordinal } from "@/lib/format";

// Model inputs in the words a scoreboard uses.
const inputWords: Record<string, string> = {KPR: "kills", DPR: "deaths", APR: "assists", ADR: "damage per round", FKPR: "first kills", FDPR: "first deaths", ClutchRate: "clutches", ObjectiveRate: "plants and defuses", HS_Percent: "headshot rate"};

// Why the model estimate rests on less than usual, in one line; empty when nothing is missing.
export function lessInformation(impact: Pick<Impact, "missing_inputs" | "unseen_categories">) {
  const reasons: string[] = [];
  const missing = impact.missing_inputs.map(name => inputWords[name] ?? name);
  if (missing.length) reasons.push(missing.length <= 2 ? `this map’s scoreboard has no ${missing.join(" or ")}` : `this map’s scoreboard lacks ${missing.length} of the statistics the model uses`);
  for (const category of impact.unseen_categories) reasons.push(`the ${category.toLowerCase()} is newer than the seasons the model was trained on`);
  return reasons.length ? `This estimate was made with less information: ${reasons.join("; ")}.` : "";
}

export function ImpactBreakdown({impact}: {impact: Impact}) {
  const ranges = useApi<PeerRanges>(`/api/players/${impact.player_id}/peer-ranges?game_id=${impact.game_id}`);
  const scored = Object.keys(impact.components).length;
  const missing = impact.missing_components;
  const less = lessInformation(impact);
  return <><div className="grid-two"><Card title="Contextual performance" subtitle="Equal-weight heuristic · training-only reference"><div className="impact-hero"><div className="score-orbit" style={{"--score": `${impact.percentile * 3.6}deg`} as React.CSSProperties}><div><strong>{number(impact.score, 1)}</strong><span>CONTEXT INDEX</span></div></div><div><span className="percentile-large">{ordinal(impact.percentile)}<small> percentile</small></span><p>{number(impact.peer_count)} historical peer performances</p><span className="pill">{impact.peer_level.replaceAll("_", " + ")}</span></div></div><div className="components-list">{Object.entries(impact.components).map(([name, c]) => <div key={name}><span>{name}</span><div className="component-meter"><span style={{left: `${Math.min(50, 50+c.z/3*50)}%`, width: `${Math.abs(c.z)/3*50}%`, background: c.z >= 0 ? "var(--silver)" : "var(--red)"}}/><i/></div><strong className={c.z >= 0 ? "positive-text" : "red"}>{c.z >= 0 ? "+" : ""}{number(c.z, 2)}<small> σ</small></strong></div>)}</div>{missing.length > 0 && <p className="not-scored"><strong>Not scored for this map: {list(missing.map(name => name.toLowerCase()))}.</strong> The scoreboard for this map does not have the statistics {missing.length === 1 ? "it needs" : "they need"}, so the index uses the {scored === 1 ? "one part" : `${scored} parts`} above. A missing part is left out, not counted as zero.</p>}<p className="small-caption">Zero represents a smoothed reference for the same agent and map. Sparse groups fall back to the agent, then to all training peers.</p></Card>
    <Card title="What shaped the model estimate" subtitle="Local feature contributions · uncalibrated log-odds"><BarPlot horizontal data={impact.explanation.top.slice(0, 7).map(f => ({label: featureName(f.feature), value: f.contribution}))} label="Log-odds contribution"/><div className="association-footer"><span>Retrospective team-win association</span><strong>{percent(impact.association_probability)}</strong></div>{less && <p className="not-scored">{less}</p>}<p className="small-caption">{impact.explanation.method}. Positive values increase the model output relative to its baseline. This probability is separate from the index.</p></Card></div>
    <Card title="Observed performance and peer references" subtitle={`${number(impact.peer_count)} index peers · ${impact.peer_level.replaceAll("_", " + ")} · ${number(impact.exact_context_count)} exact-context records`}>
      <State loading={ranges.loading} error={ranges.error} retry={ranges.retry}/>
      <div className="table-scroll"><table><thead><tr><th>Component</th><th>Observed</th><th>Peer mean</th>{ranges.data?.available && <><th>Research median</th><th>Expected {percent(ranges.data.nominal_coverage)} range</th><th>Measured coverage</th></>}</tr></thead>
        <tbody>{Object.entries(impact.components).map(([name, c]) => {
          const interval = ranges.data?.available ? ranges.data.components[name] : undefined;
          return <tr key={name}><td>{name}</td><td>{number(c.value, 3)}</td><td>{number(c.peer_mean, 3)}</td>{interval && <><td>{number(interval.median, 3)}</td><td>{number(interval.low, 3)} – {number(interval.high, 3)}</td><td>{percent(interval.measured_coverage)}</td></>}</tr>;
        })}{missing.map(name => <tr key={name}><td>{name}</td><td>{DASH}</td><td>{DASH}</td>{ranges.data?.available && <><td>{DASH}</td><td>{DASH}</td><td>{DASH}</td></>}</tr>)}</tbody></table></div>
      <p className="small-caption">Component units: combat and openings are net events per round; damage is ADR; assists and objectives are per round; clutches are wins per round. Peer means are smoothed training references.</p>
      {ranges.data && <Note>{ranges.data.available ? <><strong>Experimental · {ranges.data.research_run}.</strong> Measured coverage describes the saved development sample. Index peer counts above do not describe the learned range model. </> : ranges.data.reason} {ranges.data.available && ranges.data.limitation}</Note>}
    </Card>
    <Note>The index weighs its parts equally: combat, openings, damage, assists, objectives and clutches, where the map’s scoreboard has them. Components overlap and opportunities are unobserved. The score is a descriptive heuristic; SHAP explains model behavior, not causal contributions.</Note></>;
}
