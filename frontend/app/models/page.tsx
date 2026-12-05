"use client";
import { useState } from "react";
import { FlaskConical } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { Card, Heading, Note, Stat, State } from "@/components/ui";
import { BarPlot, Calibration } from "@/components/charts";
import { featureName, number, percent } from "@/lib/format";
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
    <Note>{task === "round" ? "Uses only map, patch, round number, pre-score, prior outcome, and regulation side. No current-round economy or outcome features. Predictions are symmetric under team swaps." : "Uses end-of-game player statistics. This is retrospective association with team victory, not a forecast or causal individual impact score. Other-nine-player diagnostics show how finished scoreboards reconstruct outcomes."}</Note>
    <div className="stats-grid"><Stat label="Held-out log loss" value={number(report.test_selected.log_loss, 4)} sub="Lower is better"/><Stat label="Brier score" value={number(report.test_selected.brier, 4)} sub="Probability error · lower is better"/><Stat label="ROC-AUC" value={report.test_selected.roc_auc === null ? "N/A" : number(report.test_selected.roc_auc, 4)} sub={`${number(report.test_selected.n)} test observations`}/><Stat label="Accuracy" value={percent(report.test_selected.accuracy)} sub={`${report.selected} · calibrated`} accent/></div>
    <div className="grid-two"><Card title="Calibration on unseen series" subtitle="X: predicted probability · Y: observed fraction"><Calibration data={report.test_selected.calibration}/><div className="chart-foot">Dashed line = perfect calibration · quantile bins</div></Card><Card title="Validation comparison" subtitle="Selection half of validation · lower log loss is better"><BarPlot horizontal label="Validation log loss" data={Object.entries(report.validation_selection).filter(([n]) => !n.startsWith("diagnostic")).map(([name, m]) => ({label: name.replaceAll("_", " "), value: m.log_loss}))}/></Card></div>
    <Card title="Predeclared model evaluation" subtitle="All candidates frozen before test evaluation · uncalibrated comparison"><div className="table-scroll"><table><thead><tr><th>Model</th><th>Validation loss</th><th>Test loss</th><th>Test AUC</th><th>Test Brier</th></tr></thead><tbody>{Object.entries(report.test_predeclared_models_uncalibrated).map(([name, m]) => <tr key={name}><td><strong>{name.replaceAll("_", " ")}</strong>{name === report.selected && <span className="inline-tag">SELECTED</span>}{name.startsWith("diagnostic") && <small className="table-sub">Scoreboard reconstruction diagnostic only</small>}</td><td>{number(report.validation_selection[name].log_loss, 4)}</td><td>{number(m.log_loss, 4)}</td><td>{m.roc_auc === null ? "N/A" : number(m.roc_auc, 4)}</td><td>{number(m.brier, 4)}</td></tr>)}</tbody></table></div></Card>
    <div className="grid-two"><Card title="Global player-model explanations" subtitle="Actual TreeSHAP · mean absolute log-odds contribution"><BarPlot horizontal label="Mean absolute SHAP" data={api.data.xgboost_shap.slice(0, 8).map(f => ({label: featureName(f.feature), value: f.importance}))}/><p className="small-caption">Deterministic sample of 2,000 held-out player records. Correlated features can share attribution. Model behavior is not causation.</p></Card><Card title="Generalization within historical contexts" subtitle="Selected calibrated model · held-out slices" action={<select aria-label="Evaluation slice" value={slice} onChange={e => setSlice(e.target.value)}>{Object.keys(report.slices).map(s => <option key={s}>{s}</option>)}</select>}><div className="slice-table table-scroll"><table><thead><tr><th>{slice}</th><th>Rows</th><th>Log loss</th><th>AUC</th></tr></thead><tbody>{Object.entries(report.slices[slice] || {}).map(([name, m]) => <tr key={name}><td>{name}</td><td>{number(m.n)}</td><td>{number(m.log_loss, 3)}</td><td>{m.roc_auc === null ? "N/A" : number(m.roc_auc, 3)}</td></tr>)}</tbody></table></div></Card></div>
    <Card title="Reproducible by design" subtitle="Chronological series grouping · deterministic seed 42"><div className="methodology"><div><span className="step-number">01</span><h3>Preserve chronology</h3><p>All maps and player records in a MatchID share one supplied partition. Peer references, medians, and encoders fit training data only.</p></div><div><span className="step-number">02</span><h3>Select, then calibrate</h3><p>{api.data.protocol}</p></div><div><span className="step-number">03</span><h3>Report uncertainty</h3><p>Series-cluster bootstrap 95% interval for selected test log loss: {report.test_log_loss_95pct_series_bootstrap.map(n => number(n, 4)).join(" – ")}. Map slices are not unseen-map transfer tests.</p></div></div></Card>
    <Card title="What this dataset cannot tell us"><ul className="limitations-list">{api.data.limitations.map(l => <li key={l}>{l}</li>)}</ul><Note>The source audit also identified a 14–14 draw and an incomplete 5–6 game with unreliable winner labels. Their 20 player rows are excluded from supervised outcome training; original observations remain preserved.</Note></Card>
    </div>
  </>}</>;
}
