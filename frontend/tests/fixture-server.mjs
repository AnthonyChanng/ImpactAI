// Artificial API fixtures for browser tests only. Never imported by the application.
// Shapes follow backend/app/schemas. The gaps the real dataset has are here on purpose:
//   - player 8428 has no ACS, ADR, first kills, first deaths or headshot rate on any map, so four
//     of the six index components cannot be scored for them;
//   - player 8427 plays an agent the model never saw in training;
//   - game 60896 goes to overtime, and its last two rounds have no economy;
//   - the agent "waylay" has no ADR or opening rates.
import { createServer } from 'node:http';
const version = 'fixture-only';
const meta = {model_version: version};
const componentNames = ['Combat', 'Openings', 'Damage', 'Assists', 'Objectives', 'Clutches'];
const components = Object.fromEntries(componentNames.map((name, i) => [name, {z: i === 0 ? 1 : -0.7, value: i === 2 ? 130 : 0.1, peer_mean: i === 2 ? 150 : 0.2}]));
const sparsePlayer = 8428, unseenAgentPlayer = 8427;
const sparseComponents = ['Combat', 'Assists'];
const tournaments = [
  {id: 601, season: 2026, name: 'Fixture Kickoff', series: 1, maps: 1},
  {id: 501, season: 2025, name: 'Fixture Masters', series: 1, maps: 2},
];
// Newest first, as the API lists maps.
const games = [
  {id: 60896, match_id: 2, map: 'Haven', map_number: 3, map_sequence: 3, season: 2026, tournament_id: 601, tournament_name: 'Fixture Kickoff', stage: 'Playoffs', round_name: 'Grand Final', series_sequence: 2, split: 'test', team1_score: 15, team2_score: 13, num_rounds: 28},
  {id: 60894, match_id: 1, map: 'Breeze', map_number: 2, map_sequence: 2, season: 2025, tournament_id: 501, tournament_name: 'Fixture Masters', stage: 'Group Stage', round_name: 'Week 1', series_sequence: 1, split: 'validation', team1_score: 13, team2_score: 7, num_rounds: 20},
  {id: 60895, match_id: 1, map: 'Ascent', map_number: 1, map_sequence: 1, season: 2025, tournament_id: 501, tournament_name: 'Fixture Masters', stage: 'Group Stage', round_name: 'Week 1', series_sequence: 1, split: 'validation', team1_score: 13, team2_score: 7, num_rounds: 20},
].map(game => ({...game, team1_name: 'Example One', team2_name: 'Example Two', outcome_reliable: true}));
const agentOf = i => 8419 + i === unseenAgentPlayer ? 'waylay' : i % 2 ? 'sage' : 'jett';
const players = Array.from({length: 10}, (_, i) => {
  const sparse = 8419 + i === sparsePlayer;
  return {id: 8419 + i, name: i ? `Example ${i}` : 'Example Player', games: games.length, kills: 30, deaths: 20, acs: sparse ? null : 210, adr: sparse ? null : 130, score: 55, agents: [{name: agentOf(i), count: games.length}], historical_team_ids: [1]};
});
function impact(player, game) {
  const sparse = player.id === sparsePlayer, unseen = player.id === unseenAgentPlayer;
  return {game_id: game.id, player_id: player.id, model_version: version, score: 55, percentile: 60, peer_count: 120, peer_level: unseen ? 'global' : 'agent_map', exact_context_count: unseen ? 0 : 20,
    components: sparse ? Object.fromEntries(sparseComponents.map(name => [name, components[name]])) : components,
    missing_components: sparse ? componentNames.filter(name => !sparseComponents.includes(name)) : [],
    association_probability: 0.6,
    missing_inputs: sparse ? ['ADR', 'FKPR', 'FDPR', 'ClutchRate', 'ObjectiveRate', 'HS_Percent'] : [],
    unseen_categories: unseen ? ['Agent'] : [],
    explanation: {method: 'Test fixture', base_log_odds: 0, raw_log_odds: 0.2, temperature: 1, other_contribution: 0, top: sparse ? [{feature: 'numeric__KPR', contribution: 0.2}, {feature: 'numeric__missingindicator_FKPR', contribution: 0.1}] : [{feature: 'ADR', contribution: 0.2}]}};
}
function performance(player, game) {
  const sparse = player.id === sparsePlayer;
  return {player_id: player.id, player_name: player.name, agent: player.agents[0].name, team: player.id < 8424 ? 'Example One' : 'Example Two', team_side: player.id < 8424 ? 1 : 2, team_won: player.id < 8424, kills: 15, deaths: 10, assists: 5,
    acs: sparse ? null : 210, adr: sparse ? null : 130, first_kills: sparse ? null : 2, first_deaths: sparse ? null : 3, hs_percent: sparse ? null : 20, game, impact: impact(player, game)};
}
function rounds(game) {
  const overtime = game.num_rounds > 24;
  // Regulation is 12-12 before overtime; otherwise team 1 takes the first twelve and the last.
  const team1Won = i => overtime ? (i < 24 ? i % 2 === 0 : i !== 25) : i < 12 || i === game.num_rounds - 1;
  let team1 = 0, team2 = 0;
  return Array.from({length: game.num_rounds}, (_, i) => {
    const number = i + 1, won = team1Won(i);
    const economy = !(overtime && number > 26);
    const pistol = number === 1 || number === 13;
    const row = {number, team1_pre_score: team1, team2_pre_score: team2,
      team1_side: number <= 12 ? 'attack' : number <= 24 ? 'defend' : number % 2 ? 'attack' : 'defend',
      team1_won: won, win_type: 'elim',
      team1_loadout_value: economy ? (pistol ? 4000 : 21400) : null, team2_loadout_value: economy ? (pistol ? 3900 : 9800) : null,
      team1_remaining_credits: economy ? (pistol ? 200 : 3200) : null, team2_remaining_credits: economy ? (pistol ? 300 : 900) : null,
      team1_buy_class: economy ? (pistol ? 'eco' : 'full-buy') : null, team2_buy_class: economy ? (pistol ? 'eco' : 'semi-eco') : null,
      probability: i % 2 ? 0.6 : 0.5};
    if (won) team1++; else team2++;
    return row;
  });
}
const distribution = [{name: '0–25', count: 2}, {name: '25–50', count: 5}, {name: '50–75', count: 10}, {name: '75–100', count: 3}];
const metric = {n: 20, log_loss: 0.6, brier: 0.2, roc_auc: 0.7, accuracy: 0.6, calibration: [{predicted: 0.3, observed: 0.3}, {predicted: 0.7, observed: 0.7}]};
// Candidates carry identifiers of the form the real model report uses; the page prints them in words.
const roundChosen = 'xgboost_depth5__economy_routed__2021-2024';
const roundCandidates = {prior: {...metric, log_loss: 0.69}, 'logistic__economy_nan__2023-2024': {...metric, log_loss: 0.62}, [roundChosen]: metric};
const playerChosen = 'xgboost__2023-2024';
const playerCandidates = {prior: {...metric, log_loss: 0.69}, 'kd_only__2023-2024': {...metric, log_loss: 0.65}, 'diagnostic_controls_only__2023-2024': {...metric, log_loss: 0.2}, [playerChosen]: metric};
const model = (selected, candidates) => ({selected, temperature: 1, selection_series: 1, calibration_series: 1, validation_selection: candidates,
  ranking: Object.keys(candidates).sort((a, b) => candidates[a].log_loss - candidates[b].log_loss), calibration_validation_before: metric, calibration_validation_after: metric,
  test_predeclared_models_uncalibrated: candidates, test_selected: metric, test_log_loss_95pct_series_bootstrap: [0.5, 0.7]});
const split = (seasons, series, maps, rounds, withEconomy) => ({seasons, first_sequence: 1, last_sequence: series, series, games: maps, player_rows: maps * 10, rounds, rounds_with_economy: withEconomy, team1_round_win_rate: 0.5, team1_round_win_rate_with_economy: 0.5, team1_map_win_rate: 0.5});
const evaluation = {version, created_at: '2026-01-01T00:00:00+00:00', source_revision: 'fixture', environment: {}, selection_record: {},
  splits: {train: split([2021, 2022, 2023, 2024], 5, 9, 190, 150), validation: split([2025], 1, 2, 40, 40), test: split([2026], 1, 1, 28, 26)},
  round: {...model(roundChosen, roundCandidates), validation_selection_with_economy: roundCandidates, validation_selection_without_economy: roundCandidates, max_swap_error: 0, slices: {Map: {Breeze: metric}, Economy: {with_economy: metric, without_economy: metric}},
    rows_by_split: Object.fromEntries(['train', 'validation', 'test'].map(name => [name, {rounds: 28, predicted_without_economy: 2, on_a_map_the_model_never_saw: 0}]))},
  player: {...model(playerChosen, playerCandidates), excluded_unreliable_outcome_rows: 0, slices: {Map: {Breeze: metric}, Inputs: {complete: metric, some_missing: metric}},
    rows_by_split: Object.fromEntries(['train', 'validation', 'test'].map(name => [name, {player_rows: 10, with_a_missing_model_input: 1, missing_by_input: {ADR: 1}, with_an_unseen_category: 1, unseen_by_input: {Agent: 1}, score_from_fewer_than_six_components: 1, peer_level: {agent_map: 9, global: 1}}]))},
  global_features: [], global_explanation_method: 'fixture', xgboost_shap: [{feature: 'ADR', importance: 0.2}], xgboost_shap_sample_n: 30,
  heuristic_leave_one_component_out_correlation: Object.fromEntries(componentNames.map(name => [name, 0.95])),
  protocol: 'Artificial browser fixture.', limitations: ['diagnostic controls only']};
// Season counts for 2021 to 2024 are invented so the chart has six bars; the fixture has maps
// only in 2025 and 2026.
const seasons = [[2021, 4, 6, 'train'], [2022, 3, 4, 'train'], [2023, 1, 1, 'train'], [2024, 1, 1, 'train'], [2025, 1, 2, 'validation'], [2026, 1, 1, 'test']]
  .map(([season, series, maps, splitName]) => ({season, series, maps, rounds: maps * 20, split: splitName}));
const overview = {games: games.length, series: 2, players: 10, rounds: 68, player_records: 30, agents: [{name: 'jett', count: 12}, {name: 'sage', count: 15}, {name: 'waylay', count: 3}], seasons, distribution, maps: ['Ascent', 'Breeze', 'Haven'], first_season: 2021, last_season: 2026, round_model: 'fixture__2021-2024', player_model: 'fixture__2021-2024', warnings: ['Artificial browser test data']};
const envelope = (data, extra = {}) => ({data, meta: {...meta, ...extra}});
class Rejected extends Error {}
function paginate(rows, url, extra = {}) {
  const page = Number(url.searchParams.get('page') || 1), size = Number(url.searchParams.get('page_size') || 20);
  return envelope(rows.slice((page-1)*size, page*size), {total: rows.length, page, page_size: size, ...extra});
}
const unavailable = 'Experimental ranges are unavailable; no research sample exists for the dataset build this model was trained on.';
function ranges(gameId) {
  return {available: gameId === 60894, reason: gameId === 60894 ? null : unavailable, research_run: 'browser-fixture', nominal_coverage: 0.8, limitation: 'Experimental fixture: reused development validation; coverage is not guaranteed.', components: gameId === 60894 ? Object.fromEntries(Object.keys(components).map(c => [c, {low: 0, median: c === 'Damage' ? 130 : 0.2, high: c === 'Damage' ? 180 : 0.4, measured_coverage: 0.78}])) : {}};
}
async function respond(req, url) {
  const path = url.pathname;
  const q = url.searchParams;
  if (path === '/health') return envelope({status: 'fixture'});
  if (path === '/api/overview') return envelope(overview);
  if (path === '/api/models/metrics') return envelope(evaluation);
  if (path === '/api/agents') return envelope(overview.agents.map(a => ({name: a.name, selections: a.count, adr: a.name === 'waylay' ? null : 130, score: 55, fkpr: a.name === 'waylay' ? null : 0.1, fdpr: a.name === 'waylay' ? null : 0.1, min_score: 20, max_score: 80, distribution})));
  if (path === '/api/tournaments') {
    const rows = tournaments.filter(t => !q.get('season') || t.season === Number(q.get('season')));
    return envelope(rows, {total: rows.length});
  }
  if (path === '/api/players') {
    const season = q.get('season');
    const played = season ? games.filter(g => g.season === Number(season)).length : games.length;
    const rows = played ? players.filter(p => p.name.toLowerCase().includes((q.get('q') || '').toLowerCase()) && (!q.get('agent') || p.agents[0].name === q.get('agent'))) : [];
    return paginate(rows.map(p => ({id: p.id, name: p.name, games: played, kills: p.kills, deaths: p.deaths, acs: p.acs, adr: p.adr, score: p.score})), url, {season: season ? Number(season) : null});
  }
  if (path === '/api/matches') {
    // The API rejects the filters the old dataset had; so does the fixture, so a page that
    // still sends one fails its test.
    for (const gone of ['event', 'date_from', 'date_to']) if (q.has(gone)) throw new Rejected(`Unknown query parameter: ${gone}`);
    return paginate(games.filter(g => (!q.get('map') || g.map === q.get('map'))
      && (!q.get('season') || g.season === Number(q.get('season')))
      && (!q.get('tournament_id') || g.tournament_id === Number(q.get('tournament_id')))
      && g.tournament_name.toLowerCase().includes((q.get('tournament') || '').toLowerCase())), url);
  }
  const match = path.match(/^\/api\/matches\/(\d+)(?:\/(players|rounds))?$/);
  if (match) {
    const game = games.find(g => g.id === Number(match[1]));
    if (!game) return null;
    if (match[2] === 'players') return envelope(players.map(p => performance(p, game)));
    if (match[2] === 'rounds') return envelope(rounds(game), {split: game.split, prediction_timing: 'before the round'});
    return envelope(game);
  }
  const playerRoute = path.match(/^\/api\/players\/(\d+)(?:\/(matches|impact|trends|peer-ranges))?$/);
  if (playerRoute) {
    const player = players.find(p => p.id === Number(playerRoute[1]));
    if (!player) return null;
    if (!playerRoute[2]) return envelope(player);
    if (playerRoute[2] === 'matches') return paginate(games.map(g => performance(player, g)), url);
    if (playerRoute[2] === 'trends') return envelope([...games].reverse().map(g => ({game_id: g.id, map_sequence: g.map_sequence, season: g.season, tournament_id: g.tournament_id, tournament_name: g.tournament_name, map: g.map, agent: player.agents[0].name, score: 50 + g.map_sequence * 2, acs: player.acs, adr: player.adr})), {window: 'latest 200 maps', order: 'order of play'});
    const game = q.get('game_id') ? games.find(g => g.id === Number(q.get('game_id'))) : games[0];
    if (!game) return null;
    if (playerRoute[2] === 'peer-ranges') return envelope(ranges(game.id));
    return envelope(performance(player, game));
  }
  if (path === '/api/analysis/coach' && req.method === 'POST') {
    let body = '';
    for await (const chunk of req) body += chunk;
    const {player_id, game_id} = JSON.parse(body);
    const player = players.find(p => p.id === player_id), game = games.find(g => g.id === game_id);
    if (!player || !game) return null;
    const scored = impact(player, game);
    return envelope({player_id, game_id, player_name: player.name, agent: player.agents[0].name, mode: 'deterministic_evidence', model_version: version, coach_version: 'patterns-v3', history_count: 0, history_game_ids: [], assessment: 'Review priorities are descriptive heuristics.', score: 55, percentile: 60, peer_count: 120, peer_level: scored.peer_level, missing_components: scored.missing_components, limitations: ['Artificial browser test data.'], llm_status: null,
      evidence: Object.keys(scored.components).slice(0, 3).map((component, i) => ({id: component.toLowerCase(), component, category: i ? 'review_priority' : 'strength', ...components[component], pattern: 'limited_history', prior_count: 0, prior_below: 0, prior_median_z: null, prior_missing: component === 'Openings' ? 1 : 0, statement: `${component}: fixture observation.`, suggestion: 'Review the source record.', source: {game_id, player_id, metric: component, model_version: version}}))});
  }
  return null;
}
const server = createServer(async (req, res) => {
  try {
    const result = await respond(req, new URL(req.url, 'http://127.0.0.1'));
    res.writeHead(result ? 200 : 404, {'Content-Type': 'application/json'});
    res.end(JSON.stringify(result || {error: {message: 'Fixture route not found'}}));
  } catch (error) {
    const rejected = error instanceof Rejected;
    res.writeHead(rejected ? 422 : 500, {'Content-Type': 'application/json'});
    res.end(JSON.stringify({error: {message: rejected ? error.message : 'Invalid fixture request'}}));
  }
});
server.listen(18001, '127.0.0.1');
for (const signal of ['SIGTERM', 'SIGINT']) process.on(signal, () => server.close());
