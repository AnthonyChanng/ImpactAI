# API benchmark on the VCT 2021–2026 data: every endpoint, three runs

Native uvicorn (one worker) at commit `4e38a5b`, PostgreSQL 17.11, build `f79f87ff5c34`, model
`v1-4755c6c4a49d`. 20 warmup and 500 timed requests per endpoint and concurrency. Each value is
the median of three runs, with the fastest and slowest run in parentheses. Setup and limits are
in the [results log](../results.md#rebuild-stage-3a-the-api-on-the-vct-build-and-the-new-model-measured-again-2026-12-08).
The Stage column holds the label these runs were given when they were compared; "stage 3a" is
the name of that results-log entry.

| Endpoint | Concurrency | Stage | Runs | p50 ms | p95 ms | p99 ms | req/s | errors |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| GET /api/overview (cached) | 1 | stage 3a | 3 | 1.9 (1.8–1.9) | 2.3 (2.0–2.7) | 3.4 (2.9–3.9) | 511.5 (497.3–522.8) | 0 / 1500 |
| GET /api/overview (cached) | 8 | stage 3a | 3 | 7.3 (7.1–7.3) | 12.0 (11.8–12.3) | 19.7 (17.9–33.9) | 1003.6 (999.4–1014.1) | 0 / 1500 |
| GET /api/matches | 1 | stage 3a | 3 | 4.2 (4.2–4.2) | 5.8 (5.7–6.2) | 6.2 (6.1–7.5) | 221.5 (219.0–223.8) | 0 / 1500 |
| GET /api/matches | 8 | stage 3a | 3 | 11.6 (11.6–11.7) | 16.4 (15.9–17.5) | 23.8 (21.1–74.8) | 655.2 (609.4–662.8) | 0 / 1500 |
| GET /api/matches?season=2021&tournament=challengers | 1 | stage 3a | 3 | 15.9 (15.9–16.1) | 17.4 (17.3–18.0) | 19.7 (18.8–19.9) | 62.1 (61.3–62.9) | 0 / 1500 |
| GET /api/matches?season=2021&tournament=challengers | 8 | stage 3a | 3 | 24.2 (23.9–24.8) | 32.1 (31.1–34.3) | 36.0 (34.3–101.1) | 321.4 (301.1–326.4) | 0 / 1500 |
| GET /api/tournaments | 1 | stage 3a | 3 | 21.3 (21.3–21.6) | 23.0 (22.9–24.9) | 25.0 (24.6–29.0) | 46.5 (45.6–47.1) | 0 / 1500 |
| GET /api/tournaments | 8 | stage 3a | 3 | 32.3 (31.9–32.5) | 48.0 (44.7–48.3) | 76.6 (67.4–87.3) | 232.3 (231.0–233.9) | 0 / 1500 |
| GET /api/matches/207219 | 1 | stage 3a | 3 | 2.1 (2.1–2.2) | 2.9 (2.9–3.2) | 3.4 (3.3–4.5) | 440.6 (427.5–467.1) | 0 / 1500 |
| GET /api/matches/207219 | 8 | stage 3a | 3 | 8.2 (8.0–8.3) | 13.3 (11.2–15.7) | 18.5 (18.0–18.6) | 904.9 (888.4–950.6) | 0 / 1500 |
| GET /api/matches/207219/players | 1 | stage 3a | 3 | 4.8 (4.8–4.9) | 6.3 (6.0–6.4) | 7.7 (7.2–7.8) | 196.5 (193.0–202.5) | 0 / 1500 |
| GET /api/matches/207219/players | 8 | stage 3a | 3 | 18.2 (18.1–18.3) | 29.3 (27.1–34.5) | 56.2 (50.7–73.9) | 393.7 (391.2–409.1) | 0 / 1500 |
| GET /api/matches/207219/rounds | 1 | stage 3a | 3 | 3.8 (3.7–3.8) | 5.4 (5.1–5.5) | 6.1 (5.9–10.9) | 250.4 (244.3–256.1) | 0 / 1500 |
| GET /api/matches/207219/rounds | 8 | stage 3a | 3 | 15.4 (15.2–15.9) | 21.2 (19.3–25.4) | 46.4 (45.5–74.3) | 490.4 (452.5–498.9) | 0 / 1500 |
| GET /api/players | 1 | stage 3a | 3 | 4.1 (3.8–4.2) | 5.6 (5.5–5.7) | 6.1 (5.8–6.4) | 226.6 (222.4–240.0) | 0 / 1500 |
| GET /api/players | 8 | stage 3a | 3 | 11.6 (11.4–11.6) | 15.5 (14.8–16.5) | 21.9 (19.9–41.2) | 658.5 (640.3–675.4) | 0 / 1500 |
| GET /api/players?season=2021 | 1 | stage 3a | 3 | 3.9 (3.8–4.4) | 5.6 (5.4–7.7) | 6.3 (5.8–12.5) | 223.9 (202.0–233.9) | 0 / 1500 |
| GET /api/players?season=2021 | 8 | stage 3a | 3 | 11.7 (11.6–11.7) | 15.2 (13.9–15.9) | 22.0 (20.6–23.8) | 660.5 (649.4–676.6) | 0 / 1500 |
| GET /api/players?season=2026 | 1 | stage 3a | 3 | 3.1 (3.1–3.2) | 4.5 (4.5–4.5) | 5.0 (4.9–5.1) | 301.5 (299.0–313.0) | 0 / 1500 |
| GET /api/players?season=2026 | 8 | stage 3a | 3 | 11.7 (11.7–11.8) | 15.0 (14.9–15.3) | 21.1 (20.3–22.2) | 657.9 (657.0–658.9) | 0 / 1500 |
| GET /api/players/9801 | 1 | stage 3a | 3 | 6.2 (5.8–6.2) | 7.4 (7.2–7.7) | 8.3 (7.7–8.4) | 173.0 (169.2–174.5) | 0 / 1500 |
| GET /api/players/9801 | 8 | stage 3a | 3 | 14.9 (14.8–15.0) | 18.5 (18.1–18.6) | 23.9 (23.7–24.0) | 524.9 (524.4–527.3) | 0 / 1500 |
| GET /api/players/9801/matches | 1 | stage 3a | 3 | 11.7 (11.3–12.1) | 14.5 (14.1–14.7) | 15.8 (15.7–21.5) | 81.0 (80.4–82.1) | 0 / 1500 |
| GET /api/players/9801/matches | 8 | stage 3a | 3 | 30.1 (30.1–30.3) | 60.6 (60.6–60.8) | 67.9 (65.3–68.6) | 242.9 (242.5–245.3) | 0 / 1500 |
| GET /api/players/9801/impact | 1 | stage 3a | 3 | 7.8 (7.7–7.9) | 9.2 (9.0–9.5) | 11.1 (10.3–15.7) | 129.0 (126.9–130.0) | 0 / 1500 |
| GET /api/players/9801/impact | 8 | stage 3a | 3 | 14.9 (14.9–15.0) | 21.4 (20.5–22.4) | 75.9 (27.3–78.3) | 488.3 (477.7–518.8) | 0 / 1500 |
| GET /api/players/9801/trends | 1 | stage 3a | 3 | 8.2 (8.1–8.2) | 10.2 (10.1–10.4) | 11.0 (10.9–11.5) | 116.9 (116.8–119.2) | 0 / 1500 |
| GET /api/players/9801/trends | 8 | stage 3a | 3 | 20.9 (20.3–22.5) | 32.5 (27.5–33.1) | 55.0 (50.1–63.7) | 353.9 (327.7–374.2) | 0 / 1500 |
| GET /api/players/1139/peer-ranges | 1 | stage 3a | 3 | 3.4 (3.3–3.4) | 5.2 (5.0–5.2) | 5.8 (5.3–6.4) | 273.7 (262.7–274.7) | 0 / 1500 |
| GET /api/players/1139/peer-ranges | 8 | stage 3a | 3 | 11.2 (11.1–11.4) | 15.3 (14.4–15.6) | 22.2 (20.4–48.3) | 684.7 (648.7–690.2) | 0 / 1500 |
| GET /api/players/41694 | 1 | stage 3a | 3 | 4.0 (4.0–4.1) | 5.9 (5.7–6.0) | 6.3 (6.0–8.1) | 230.7 (221.0–232.2) | 0 / 1500 |
| GET /api/players/41694 | 8 | stage 3a | 3 | 14.7 (14.6–16.3) | 19.9 (18.2–23.3) | 25.5 (24.3–32.6) | 521.3 (467.6–537.4) | 0 / 1500 |
| GET /api/agents | 1 | stage 3a | 3 | 2.1 (2.1–2.2) | 2.5 (2.5–3.3) | 4.3 (2.7–4.8) | 436.5 (424.4–445.1) | 0 / 1500 |
| GET /api/agents | 8 | stage 3a | 3 | 9.6 (9.5–9.9) | 17.1 (15.8–20.8) | 56.0 (46.8–64.8) | 717.5 (668.5–730.4) | 0 / 1500 |
| GET /api/models | 1 | stage 3a | 3 | 1.9 (1.8–1.9) | 2.1 (2.0–2.2) | 2.6 (2.1–3.5) | 515.1 (511.7–550.0) | 0 / 1500 |
| GET /api/models | 8 | stage 3a | 3 | 6.9 (6.9–7.0) | 9.2 (9.0–10.1) | 15.3 (15.2–16.7) | 1101.3 (1085.3–1109.4) | 0 / 1500 |
| GET /api/models/metrics | 1 | stage 3a | 3 | 2.2 (2.2–2.2) | 2.4 (2.4–2.5) | 2.8 (2.7–2.9) | 440.7 (439.0–443.9) | 0 / 1500 |
| GET /api/models/metrics | 8 | stage 3a | 3 | 10.4 (10.4–10.5) | 13.2 (13.1–13.5) | 17.8 (16.8–18.1) | 749.9 (743.2–751.6) | 0 / 1500 |
| GET /api/analysis/global-features | 1 | stage 3a | 3 | 1.9 (1.8–1.9) | 2.0 (2.0–2.1) | 2.4 (2.2–2.7) | 530.1 (519.5–548.9) | 0 / 1500 |
| GET /api/analysis/global-features | 8 | stage 3a | 3 | 6.9 (6.9–7.0) | 9.2 (9.0–10.0) | 15.0 (14.6–15.9) | 1095.6 (1084.8–1111.3) | 0 / 1500 |
| POST /api/analysis/round | 1 | stage 3a | 3 | 8.4 (8.4–8.4) | 9.4 (9.3–10.9) | 11.5 (10.2–20.1) | 117.2 (113.0–117.5) | 0 / 1500 |
| POST /api/analysis/round | 8 | stage 3a | 3 | 59.9 (59.8–60.0) | 78.0 (77.3–78.3) | 103.3 (87.6–110.6) | 130.6 (130.3–131.2) | 0 / 1500 |
| POST /api/analysis/round (with economy) | 1 | stage 3a | 3 | 8.3 (8.2–8.4) | 9.3 (9.1–10.1) | 12.9 (9.8–12.9) | 116.7 (115.7–118.4) | 0 / 1500 |
| POST /api/analysis/round (with economy) | 8 | stage 3a | 3 | 58.5 (58.0–59.4) | 75.9 (73.9–81.2) | 97.3 (81.2–103.0) | 133.8 (131.3–136.5) | 0 / 1500 |
| POST /api/analysis/coach | 1 | stage 3a | 3 | 9.3 (8.8–9.5) | 12.0 (11.7–12.0) | 13.3 (12.8–15.8) | 103.4 (102.3–105.3) | 0 / 1500 |
| POST /api/analysis/coach | 8 | stage 3a | 3 | 24.1 (24.0–24.2) | 34.3 (31.8–36.2) | 58.9 (58.1–58.9) | 311.6 (309.1–315.1) | 0 / 1500 |

Values are the median across runs, with the fastest–slowest run in parentheses.
- stage 3a: 3 run(s) at 4e38a5b62c90; PostgreSQL 17.11 (throwaway postgres:17 container on the same machine, /dev/shm 256 MB)
