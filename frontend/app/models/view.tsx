"use client";
import { useState } from "react";
import { FlaskConical } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { Card, Heading, Note, Stat, State } from "@/components/ui";
import { BarPlot, Calibration } from "@/components/charts";
import { candidateKind, candidateName, featureName, number, percent, seasonRange } from "@/lib/format";
import type { Evaluation } from "@/types/api";

export default function ModelsPage() {
  const api = useApi<Evaluation>("/api/models/metrics");
  const [task, setTask] = useState<"round" | "player">("round");
  const [slice, setSlice] = useState("Map");
  const report = api.data?.[task];
  function selectTask(next: "round" | "player") {
    setTask(next);
    setSlice("Map");
  }
  const splits = api.data?.splits;
  const splitRows = splits ? ([["Training", splits.train], ["Validation", splits.validation], ["Test", splits.test]] as const) : [];
  // The best candidates on the selection half of validation; the table below lists them all.
  const ranked = report ? (report.ranking.length ? report.ranking : Object.keys(report.validation_selection)).filter(name => name in report.validation_selection && !name.startsWith("diagnostic")).slice(0, 8) : [];
  const candidates = report ? Object.keys(report.validation_selection).length : 0;
  return <><Heading eyebrow="TRANSPARENCY IS A FEATURE" title="Inside the models" description="Real experiments. Held-out results. Limitations that stay visible." action={<span className="pill"><FlaskConical size={14}/>{api.data?.version || "Versioned pipeline"}</span>}/><State loading={api.loading} error={api.error} retry={api.retry}/>{api.data && report && <>
    <div className="tabs" role="tablist" aria-label="Model task">
      {(["round", "player"] as const).map(id => <button type="button" key={id} role="tab" id={`task-${id}`} aria-controls="model-results" aria-selected={task === id} tabIndex={task === id ? 0 : -1}
        onClick={() => selectTask(id)} onKeyDown={event => {
          const other = id === "round" ? "player" : "round";
          const next = {ArrowLeft: other, ArrowRight: other, Home: "round", End: "player"} as const;
          if (!Object.hasOwn(next, event.key)) return;
          event.preventDefault();
          const target = next[event.key as keyof typeof next];
          document.getElementById(`task-${target}`)?.focus();
          selectTask(target);
        }}>{id === "round" ? "Pre-round outcome" : "Postgame player association"}</button>)}
    </div>
    <div id="model-results" role="tabpanel" aria-labelledby={`task-${task}`} tabIndex={0}>
    <Note>{task === "round" ? <>Estimates Team 1’s chance of winning a round before it is played. It uses the map, the side, the round number and phase, the score so far, who won the previous round and, when the dataset has them, each team’s loadout value and remaining credits. A round without economy data is scored by a fallback fitted without those values: {number(api.data.round.rows_by_split.test.predicted_without_economy)} of {number(api.data.round.rows_by_split.test.rounds)} test rounds. Nothing from the round’s own result is used.</> : "Uses end-of-game player statistics. This is retrospective association with team victory, not a forecast or causal individual impact score. Other-nine-player diagnostics show how finished scoreboards reconstruct outcomes."}</Note>
    <div className="stats-grid"><Stat label="Held-out log loss" value={number(report.test_selected.log_loss, 4)} sub="Lower is better"/><Stat label="Brier score" value={number(report.test_selected.brier, 4)} sub="Probability error · lower is better"/><Stat label="ROC-AUC" value={report.test_selected.roc_auc === null ? "N/A" : number(report.test_selected.roc_auc, 4)} sub={`${number(report.test_selected.n)} test observations`}/><Stat label="Accuracy" value={percent(report.test_selected.accuracy)} sub={`${candidateKind(report.selected)} · calibrated`} accent/></div>
    <Card title="Seasons used" subtitle="Whole seasons, never split: every map of a series is in one partition"><div className="table-scroll"><table><thead><tr><th>Partition</th><th>Seasons</th><th>Series</th><th>Maps</th><th>Rounds</th><th>Rounds with economy</th><th>Player records</th></tr></thead><tbody>{splitRows.map(([name, row]) => <tr key={name}><td><strong>{name}</strong></td><td>{seasonRange(row.seasons)}</td><td>{number(row.series)}</td><td>{number(row.games)}</td><td>{number(row.rounds)}</td><td>{number(row.rounds_with_economy)}</td><td>{number(row.player_rows)}</td></tr>)}</tbody></table></div></Card>
    <div className="grid-two"><Card title="Calibration on unseen series" subtitle="X: predicted probability · Y: observed fraction"><Calibration data={report.test_selected.calibration}/><div className="chart-foot">Dashed line = perfect calibration · quantile bins</div></Card><Card title="Validation comparison" subtitle={`Best ${ranked.length} of ${candidates} candidates on the selection half of validation · lower log loss is better`}><div className="table-scroll"><table><thead><tr><th>Rank</th><th>Candidate</th><th>Log loss</th><th>Behind the best</th></tr></thead><tbody>{ranked.map((name, i) => <tr key={name}><td>{i + 1}</td><td><strong>{candidateName(name)}</strong>{name === report.selected && <span className="inline-tag">SELECTED</span>}</td><td>{number(report.validation_selection[name].log_loss, 4)}</td><td>{i === 0 ? "Best" : `+${number(report.validation_selection[name].log_loss - report.validation_selection[ranked[0]].log_loss, 4)}`}</td></tr>)}</tbody></table></div></Card></div>
    <Card title="Predeclared model evaluation" subtitle="All candidates frozen before test evaluation · uncalibrated comparison"><div className="table-scroll"><table><thead><tr><th>Model</th><th>Validation loss</th><th>Test loss</th><th>Test AUC</th><th>Test Brier</th></tr></thead><tbody>{Object.entries(report.test_predeclared_models_uncalibrated).map(([name, m]) => <tr key={name}><td><strong>{candidateName(name)}</strong>{name === report.selected && <span className="inline-tag">SELECTED</span>}{name.startsWith("diagnostic") && <small className="table-sub">Scoreboard reconstruction diagnostic only</small>}</td><td>{number(report.validation_selection[name]?.log_loss, 4)}</td><td>{number(m.log_loss, 4)}</td><td>{m.roc_auc === null ? "N/A" : number(m.roc_auc, 4)}</td><td>{number(m.brier, 4)}</td></tr>)}</tbody></table></div></Card>
    <div className="grid-two"><Card title="Global player-model explanations" subtitle="Actual TreeSHAP · mean absolute log-odds contribution"><BarPlot horizontal label="Mean absolute SHAP" data={api.data.xgboost_shap.slice(0, 8).map(f => ({label: featureName(f.feature), value: f.importance}))}/><p className="small-caption">Deterministic sample of {number(api.data.xgboost_shap_sample_n)} held-out player records. Correlated features can share attribution. Model behavior is not causation.</p></Card><Card title="Generalization within known contexts" subtitle="Selected calibrated model · held-out slices" action={<select aria-label="Evaluation slice" value={slice} onChange={e => setSlice(e.target.value)}>{Object.keys(report.slices).map(s => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}</select>}><div className="slice-table table-scroll"><table><thead><tr><th>{slice.replaceAll("_", " ")}</th><th>Rows</th><th>Log loss</th><th>AUC</th></tr></thead><tbody>{Object.entries(report.slices[slice] || {}).map(([name, m]) => <tr key={name}><td>{name.replaceAll("_", " ")}</td><td>{number(m.n)}</td><td>{number(m.log_loss, 3)}</td><td>{m.roc_auc === null ? "N/A" : number(m.roc_auc, 3)}</td></tr>)}</tbody></table></div></Card></div>
    <Card title="Reproducible by design" subtitle="Seasons kept whole · order of play preserved"><div className="methodology"><div><span className="step-number">01</span><h3>Keep seasons apart</h3><p>{splits && <>The models learn from {seasonRange(splits.train.seasons)}, are chosen and calibrated on {seasonRange(splits.validation.seasons)}, and are tested once on {seasonRange(splits.test.seasons)}. </>}All maps and player records of a series share one partition. Peer references, medians and encoders are fitted on the training seasons only.</p></div><div><span className="step-number">02</span><h3>Select, then calibrate</h3><p>{api.data.protocol}</p></div><div><span className="step-number">03</span><h3>Report uncertainty</h3><p>Series-cluster bootstrap 95% interval for selected test log loss: {report.test_log_loss_95pct_series_bootstrap.map(n => number(n, 4)).join(" – ")}. Map slices are not unseen-map transfer tests.</p></div></div></Card>
    <Card title="What this dataset cannot tell us"><ul className="limitations-list">{api.data.limitations.map(l => <li key={l}>{l}</li>)}</ul><Note>{api.data.player.excluded_unreliable_outcome_rows > 0 ? `${number(api.data.player.excluded_unreliable_outcome_rows)} player records from maps with an unreliable final score are left out of outcome training; the observations themselves are kept.` : "No player record was left out of outcome training for an unreliable final score."} {api.data.player.rows_by_split.test.with_a_missing_model_input > 0 && `${number(api.data.player.rows_by_split.test.with_a_missing_model_input)} of ${number(api.data.player.rows_by_split.test.player_rows)} test player records lack at least one scoreboard statistic the model uses; it is left missing, never filled in as zero.`}</Note></Card>
    </div>
  </>}</>;
}
