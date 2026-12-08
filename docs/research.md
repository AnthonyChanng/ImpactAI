# Training and research guide

[Back to the project](../README.md) · [Methodology](methodology.md) · [Results log](results.md)

## Training and evaluation

Training reads the tables in `data/normalized/`, which `scripts.build_vct` writes from the
Kaggle download (see the [development guide](development.md)). It has two steps.

```bash
python -I -m ml.train --development   # loads no 2026 row; writes the selection record
python -I -m ml.train                 # checks the record, then scores 2026 once
python -I -m ml.evaluate --version v1-4755c6c4a49d
```

The development step trains every candidate declared in `ml/candidates.py` on the training
seasons (2021–2024). The first half of the 2025 series, in order of play, chooses one candidate
per model; the second half fits its calibration. The step writes what it chose, and every
candidate's validation score, to `ml/selection.json`. That file is the *selection record*, and
it is committed before the second step is run.

The second step repeats the selection and stops if it differs from the committed record. Only
then does it load the 2026 season, score it once and write the model version. If the version
directory already exists, the step only verifies its checksums and loads nothing from 2026.
`ml.evaluate` compares the chosen models with baselines on the 2026 season, with intervals from
1,000 resamples of whole series, and stops if it cannot reproduce the test score stored in the
version.

A version's name is a hash of the build's revision, the training code, `requirements.lock` and
the selection record. A new development run writes a new record, with its own time and commit,
and so leads to a new version. To check that a selection can be reproduced without changing the
committed record, write the new one elsewhere with `--selection /some/other/path.json`.

Do not tune anything against the 2026 results. A change that is chosen by looking at them needs
a new season to test on.

Files written:

```text
data/normalized/*.csv, quality_report.json           the build; ignored by Git
ml/selection.json                                    the selection record; committed
ml/data/<version>/round.parquet, player.parquet      the models' input tables
ml/artifacts/<version>/bundle.joblib, manifest.json
ml/artifacts/<version>/feature-schema.json, audit.json, metrics.json
ml/artifacts/<version>/player-predictions.jsonl, round-predictions.parquet
ml/artifacts/<version>/calibration.png, feature-importance.png
ml/artifacts/current.json                            written when a version is activated
docs/vct-model-evaluation.json, docs/figures/vct-round-calibration.png
```

Do not load Joblib files from anyone else. Joblib can run code when a file is loaded. The
manifest's hashes detect corruption; they are not signatures. No API accepts an uploaded model.
The dataset and everything made from it stay out of Git.

## Research experiments on the previous dataset

**The rest of this page is a record. It describes experiments run in October 2026 on the
project's previous dataset (13,228 maps, July 2020 to January 2022), and it is kept as written.**
The scripts it names were not moved to the current data, so its commands do not reproduce
anything on the VCT build, and "the active model" and "the original test partition" in it mean
the model and split of that time. The same holds for the reports in
[`experiments/`](experiments/), for [`evaluation.md`](evaluation.md) and for the JSON files
beside it: `evaluation.json`, `baseline-evaluation.json`, `research-diagnostics.json` and
`data-audit.json`. Current results are in the [results log](results.md).

For the separate, bounded improvement experiment (42 configurations across two chronological
training folds), run:

```bash
python -m ml.improve --output ml/artifacts/research/my-new-run --task both
python -m scripts.verify_research ml/artifacts/research/my-new-run
```

This excludes the original test partition from fitting, selection, calibration, and prediction.
Its confirmation segment is previously inspected validation data, so the results are development
evidence rather than a new independent test. Use a new output directory for each run. Research
bundles include additional historical/context inputs and are not automatically activated in the
dashboard. See the [declared protocol](experiments/2026-10-15-plan.md) and
[executed results](experiments/2026-10-15-results.md). A fresh chronological holdout is needed
before making new generalization claims.

For the subsequent **postgame player** experiment, including detailed individual features,
chronological early stopping, model averaging, and outcome-free peer-mean regression:

```bash
python -m ml.player_research --output ml/artifacts/research/my-player-run
python -m scripts.verify_player_research ml/artifacts/research/my-player-run --report docs/experiments/my-player-results.md
```

The [player research protocol](experiments/2026-10-16-plan.md) keeps outcome association and
expected-statistic benchmarks separate. It excludes original test rows and preserves a source
snapshot in each run. Models and keyed player comparisons are saved for review; research runs
do not replace the application's active model or turn win probabilities into impact scores.
See the [executed player results](experiments/2026-10-16-results.md) and the
[component-specific peer follow-up](experiments/2026-10-16-peer-followup-results.md).

The optional peer follow-up preserves a learned benchmark only where it improves every training
fold and the earlier selection segment:

```bash
python -m scripts.refine_peer_benchmarks ml/artifacts/research/my-player-run --output data/research/my-peer-run
```

The subsequent [alternative learner and calibration search](experiments/2026-10-16-final-search-results.md)
compares native categorical histogram boosting with the frozen XGBoost ensemble, then selects
calibration using chronologically separate fit/selection segments:

```bash
python -m scripts.optimize_player --parent ml/artifacts/research/player-20261016-v2 --output ml/artifacts/research/my-calibration-run
python -m scripts.verify_player_optimization ml/artifacts/research/my-calibration-run --report docs/experiments/my-calibration-results.md
```

`--parent` must point to a trusted completed `ml.player_research` run; substitute its path when
reproducing on another machine. This search retained the XGBoost ensemble and found only a tiny
calibration improvement on reused development validation. It does not update the active app.

The [contextual peer-range experiment](experiments/2026-10-17-peer-interval-results.md)
estimates 10th/50th/90th percentiles for six performance components using context only. It compares
72 quantile-regressor fits with empirical peer ranges, calibrates intervals on a separate period,
and reports coverage, tail misses, and interval scores, including components that worsened:

```bash
python -m scripts.peer_intervals ml/artifacts/research/player-20261016-v2 --output data/research/my-interval-run
python -m scripts.verify_peer_intervals data/research/my-interval-run --report docs/experiments/my-interval-results.md
```

The original test split is excluded. The dashboard can display the saved, experimental comparisons
for matching player-games in this research sample. `PEER_INTERVAL_DIR` defaults to
`data/research/peer-intervals-20261017`; it must contain `checksums.json`, `results.json`, and
`diagnostic-predictions.parquet`. The API verifies hashes and observation context before displaying
ranges and measured development coverage. Missing or invalid files leave ranges unavailable without
blocking ordinary analysis. Restart the API after changing research files. No research Joblib bundle
is loaded, no new research predictions are made, and the active score/model is not replaced.
Empirical coverage is not a guarantee for new matches or a validated causal-impact score.
