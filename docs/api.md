# API reference

[Back to the project](../README.md) · [Development guide](development.md)

## API surface

All successful responses use `{data, meta}` with model/coverage metadata; errors use
`{error: {message, ...}}`. OpenAPI is generated at `/docs`.

With `CDN_CACHE_SECONDS` above zero, as on a public host, a 200 answer to a `GET` under `/api`
also carries `Cache-Control: public, max-age=60` and `CDN-Cache-Control: max-age=<seconds>`.
`/health`, `/ready`, `POST` requests and errors never do. See the
[deployment guide](deploy.md).

With the `RATE_LIMIT_*` settings above zero, as on a public host, a request under `/api` past a
limit gets status 429 with a `Retry-After` header and `{error: {message}}`. See
[request limits](deploy.md#request-limits). With `ORIGIN_SECRET` set, a request under `/api`
without the matching `X-Origin-Secret` header gets 403: the hosted API answers only the
dashboard's proxy, so the paths below are reached at the dashboard's address.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | That the process is up, and whether models are loaded. Does not query the database |
| GET | `/ready` | Complete observation, active-model prediction, and player-summary coverage; 503 until ready |
| GET | `/api/overview` | Counts, distributions, agents, and per-season series, maps, rounds and split |
| GET | `/api/matches` | Paginated maps, newest first; `map`, `agent`, `player`, `season`, `tournament_id` filters and `tournament`, a search of the tournament name |
| GET | `/api/tournaments` | Tournaments with their series and map counts, newest first; optional `season` |
| GET | `/api/matches/{game_id}` | One map: season, tournament, stage, round name, place in the series, final score |
| GET | `/api/matches/{game_id}/players` | Ten-player scoreboard, index, explanations |
| GET | `/api/matches/{game_id}/rounds` | Observations with economy where the dataset has it, and versioned pre-round probabilities |
| GET | `/api/players` | Name search; `agent`, `map` and `season` filters; pagination. All time by default; with `season`, only that season's players and their totals in it. Both read per-version totals built at import; agent and map filters aggregate live |
| GET | `/api/players/{player_id}` | All-time player summary |
| GET | `/api/players/{player_id}/matches` | Paginated performances, newest first; map/agent filters |
| GET | `/api/players/{player_id}/impact` | Latest or `?game_id=` contextual breakdown |
| GET | `/api/players/{player_id}/peer-ranges` | Optional saved experimental comparison; requires `?game_id=`. Answers "unavailable" for the current data, because the saved comparison was made on a previous dataset |
| GET | `/api/players/{player_id}/trends` | Latest 200 performances in order of play, each with its season and tournament |
| GET | `/api/agents` | Agent metrics and distributions, optional map filter; computed at most once in 120 seconds |
| GET | `/api/models` | Active model manifest and schema, including the round request contract |
| GET | `/api/models/metrics` | Baselines, calibration, test slices, limitations |
| GET | `/api/analysis/global-features` | Selected-model and research TreeSHAP importance |
| POST | `/api/analysis/round` | Validated pre-round inference, team-symmetric probabilities; optional economy |
| POST | `/api/analysis/coach` | `{player_id, game_id, use_llm?: false}` evidence report |

Pagination accepts `page` from 1 through 2,147,483,647 and `page_size` from 1 through 100.
Player/game identifiers must fit the database's signed 32-bit integer range; coaching request
identifiers must also be positive. Out-of-range values return 422 with a structured validation
error instead of reaching the database driver.

The dataset has no dates, events or patches. A map carries `season`, `tournament_id`,
`tournament_name`, `stage`, `round_name`, `map_number`, and its place in the order of play:
`series_sequence` and `map_sequence`, 1 for the first played. "Newest first", "latest" and
"earlier" all mean that order. The filters `event`, `date_from` and `date_to`, which an earlier
version of the API accepted, are refused with 422. A `season` is a year from 1 through 9999.

A value the dataset lacks is `null`, never zero or an average: `acs`, `adr`, `first_kills`,
`first_deaths` and `hs_percent` on a performance, a round's six economy fields, and the averages
of a player or agent with no map that has the statistic. An impact breakdown lists the
components it could compute in `components` and names the rest in `missing_components`;
`missing_inputs` and `unseen_categories` name the model inputs the prediction lacked.

`POST /api/analysis/round` takes `map`, `round_number`, `team1_pre_score`, `team2_pre_score`,
`team1_side` (`attack`, `defend` or `unknown`, in overtime too) and `previous_win` (0.5 in round
one, otherwise 0 or 1). Economy is optional and all-or-none: `team1_loadout_value`,
`team2_loadout_value`, `team1_remaining_credits` and `team2_remaining_credits`, in credits. A
partial set is a 422. `data_quality.economy_used` says whether the answer came from the model
that reads economy; `map_in_training` says whether the model saw the map when it was fitted.

`/api/matches` represents map-games; `match_id` identifies their shared esports series.
Coach source references point to player IDs, game IDs, observed component metrics, and model versions.
The coach compares up to nine same-agent games from strictly earlier series. A current component
at or below −0.5 standardized units is a review candidate; a repeated pattern requires at least
four prior games and at least 60% crossing that threshold. A component the performance lacks is
not assessed and is named in `missing_components`; an earlier game that lacks a component is left
out of that component's pattern and counted in `prior_missing`. Other cases are labeled isolated or
limited-history, and a performance can have no clear weakness. These thresholds are descriptive
heuristics awaiting human validation. Cached reports refresh when the evidence or coach revision
changes; with `STORE_COACH_REPORTS=false` no report is stored and each request computes its own. See [the fresh-data and reviewer protocol](validation-plan.md) for remaining validation.
Optional `COACH_LLM_URL`, `COACH_LLM_API_KEY`, and `COACH_LLM_MODEL` remain server-side. The provider
can order verified evidence IDs only; unsupported or malformed output falls back deterministically.
This deliberately avoids ungrounded free-form statistics and observations.
