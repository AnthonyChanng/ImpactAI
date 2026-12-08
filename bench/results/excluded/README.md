# Excluded benchmark runs

These five runs started after the Mac entered clamshell sleep at 2026-12-07 22:46:54 UTC (lid
closed, on battery; recorded in `pmset -g log`). The benchmark kept running during brief
maintenance wake-ups until the lid was opened at 2026-12-08 01:43:11 UTC. Their timings do not
describe an awake machine, so no reported number uses them.

| File | Stage | Wall-clock duration |
|---|---|---:|
| `2026-12-07T225317Z-c70e69b1a86b.json` | before | 611 s |
| `2026-12-07T230332Z-c70e69b1a86b.json` | before | 169 s |
| `2026-12-07T235016Z-67d16d11c7d4.json` | shared-memory fix | 2,554 s |
| `2026-12-08T003254Z-67d16d11c7d4.json` | shared-memory fix | 883 s |
| `2026-12-08T005435Z-67d16d11c7d4.json` | shared-memory fix | 1,198 s |

Awake runs of the same code took 136–201 seconds. The 169-second run looks normal but is
excluded anyway, because it started while the lid was closed. The harness version used here did not yet record
`suspended_seconds`; later runs do and exit with code 3 if the machine was suspended. The M2
results in [docs/results.md](../../../docs/results.md) come from a later session with sleep
checks.
