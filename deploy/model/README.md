# The model version a hosted API serves

This directory is a complete `ARTIFACT_DIR` for the API. The backend image copies it to
`/app/deploy/model`, and [`render.yaml`](../../render.yaml) points the hosted API at it. A
local API keeps using `ml/artifacts/`, which is not in Git.

It is the one place where trained model files are committed. A free host builds the API from
this repository and has no other way to get them.

| File | Bytes | What it is |
|---|---:|---|
| `current.json` | 31 | Names the version to serve: `v1-4755c6c4a49d` |
| `v1-4755c6c4a49d/bundle.joblib` | 7,443,014 | The round model, the player model, their calibration and the peer references |
| `v1-4755c6c4a49d/metrics.json` | 269,526 | The evaluation the models page shows |
| `v1-4755c6c4a49d/audit.json` | 4,318 | Row counts and categories of the build the version was trained on |
| `v1-4755c6c4a49d/feature-schema.json` | 6,792 | The inputs of both models and the round request |
| `v1-4755c6c4a49d/manifest.json` | 1,189 | The version, the build's revision and a SHA-256 hash of every file of the version |

**What is not here.** The version's predictions for every round and player row
(`player-predictions.jsonl`, 377,689,041 bytes, and `round-predictions.parquet`) stay in
`ml/artifacts/`. The importer loads them into the database, and the API reads them from there.
No match data is in this directory: the files hold fitted models, metrics and counts.

**How it was made.** By the export command, from a version trained on this machine:

```bash
python -m scripts.export_serving_model --version v1-4755c6c4a49d --output deploy/model
```

The command checks the files against the manifest before and after copying them. When the API
starts it checks them again and refuses a file whose hash differs, a version that does not
match its directory name, or a manifest that names a path outside the directory.

`bundle.joblib` is a Joblib file, and Joblib can run code when a file is loaded. Load one only
if you trained it yourself or trust this repository. The hashes detect a corrupted or swapped
file; they are not signatures.

To release another version, see [docs/deploy.md](../../docs/deploy.md).
