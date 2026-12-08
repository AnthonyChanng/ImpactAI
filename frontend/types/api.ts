// Response shapes of the ImpactAI API (backend/app/schemas). A field the dataset can lack is
// `number | null` here, so a page cannot print or average it without deciding what a gap means.
export type Envelope<T> = { data: T; meta: { model_version?: string; total?: number; page?: number; page_size?: number; [key: string]: unknown } };

// One map of a series. The dataset has no dates or patches: order is `map_sequence`.
export type Game = { id: number; match_id: number; map: string; map_number: number; map_sequence: number; season: number; tournament_id: number; tournament_name: string; stage: string; round_name: string; series_sequence: number; split: string; team1_name: string; team2_name: string; team1_score: number; team2_score: number; num_rounds: number; outcome_reliable: boolean };
export type Tournament = { id: number; season: number; name: string; series: number; maps: number };
export type NamedCount = { name: string; count: number };

// `acs` and `adr` average the maps that have the value; null when none of the player's maps does.
export type Player = { id: number; name: string; games: number; acs: number | null; adr: number | null; kills: number; deaths: number; score: number };
export type PlayerDetail = Player & { agents: NamedCount[]; historical_team_ids: number[] };

export type Component = { z: number; value: number; peer_mean: number };
// `components` holds only what the map's scoreboard could give; the rest are named in
// `missing_components` and are not zero.
export type Impact = { game_id: number; player_id: number; model_version: string; score: number; percentile: number; peer_count: number; peer_level: string; exact_context_count: number; components: Record<string, Component>; missing_components: string[]; association_probability: number; missing_inputs: string[]; unseen_categories: string[]; explanation: { method: string; base_log_odds: number; raw_log_odds: number; temperature: number; top: {feature: string; contribution: number}[]; other_contribution: number } };
export type Performance = { player_id: number; player_name: string; agent: string; team_side: number; team: string; team_won: boolean | null; kills: number; deaths: number; assists: number; acs: number | null; adr: number | null; first_kills: number | null; first_deaths: number | null; hs_percent: number | null; game: Game; impact: Impact };
export type Trend = { game_id: number; map_sequence: number; season: number; tournament_id: number; tournament_name: string; map: string; agent: string; score: number; acs: number | null; adr: number | null };

// The six buy-phase values are all present or all null.
export type Round = { number: number; team1_pre_score: number; team2_pre_score: number; team1_side: string; team1_won: boolean; win_type: string; team1_loadout_value: number | null; team2_loadout_value: number | null; team1_remaining_credits: number | null; team2_remaining_credits: number | null; team1_buy_class: string | null; team2_buy_class: string | null; probability: number | null };

export type SeasonCount = { season: number; series: number; maps: number; rounds: number; split: string };
export type Overview = { games: number; series: number; players: number; rounds: number; player_records: number; agents: NamedCount[]; seasons: SeasonCount[]; distribution: NamedCount[]; maps: string[]; first_season: number | null; last_season: number | null; round_model: string; player_model: string; warnings: string[] };
export type Agent = { name: string; selections: number; adr: number | null; score: number; fkpr: number | null; fdpr: number | null; min_score: number; max_score: number; distribution: NamedCount[] };

export type Metric = { n: number; log_loss: number; brier: number; roc_auc: number | null; accuracy: number; calibration: {predicted: number; observed: number}[] };
export type SplitSummary = { seasons: number[]; first_sequence: number; last_sequence: number; series: number; games: number; player_rows: number; rounds: number; rounds_with_economy: number; team1_round_win_rate: number; team1_round_win_rate_with_economy: number; team1_map_win_rate: number };
type SplitName = "train" | "validation" | "test";
export type ModelReport = { selected: string; temperature: number; selection_series: number; calibration_series: number; validation_selection: Record<string, Metric>; ranking: string[]; calibration_validation_before: Metric; calibration_validation_after: Metric; test_predeclared_models_uncalibrated: Record<string, Metric>; test_selected: Metric; test_log_loss_95pct_series_bootstrap: number[]; slices: Record<string, Record<string, Metric>> };
export type RoundReport = ModelReport & { validation_selection_with_economy: Record<string, Metric>; validation_selection_without_economy: Record<string, Metric>; max_swap_error: number; rows_by_split: Record<SplitName, { rounds: number; predicted_without_economy: number; on_a_map_the_model_never_saw: number }> };
export type PlayerReport = ModelReport & { excluded_unreliable_outcome_rows: number; rows_by_split: Record<SplitName, { player_rows: number; with_a_missing_model_input: number; missing_by_input: Record<string, number>; with_an_unseen_category: number; unseen_by_input: Record<string, number>; score_from_fewer_than_six_components: number; peer_level: Record<string, number> }> };
export type Evaluation = { version: string; created_at: string; source_revision: string; splits: Record<SplitName, SplitSummary>; round: RoundReport; player: PlayerReport; global_features: {feature: string; importance: number}[]; global_explanation_method: string; xgboost_shap: {feature: string; importance: number}[]; xgboost_shap_sample_n: number; heuristic_leave_one_component_out_correlation: Record<string, number>; limitations: string[]; protocol: string };

// `prior_missing` counts earlier games that lack the component and were left out of the comparison.
export type Evidence = { id: string; component: string; category: string; pattern: string; prior_count: number; prior_below: number; prior_median_z: number | null; prior_missing: number; value: number; peer_mean: number; z: number; statement: string; suggestion: string; source: {game_id: number; player_id: number; metric: string; model_version: string} };
export type Coach = { coach_version: string; history_count: number; history_game_ids: number[]; assessment: string; player_id: number; player_name: string; game_id: number; agent: string; mode: string; model_version: string; score: number; percentile: number; peer_count: number; peer_level: string; evidence: Evidence[]; missing_components: string[]; limitations: string[]; llm_status?: string | null };

export type PeerRanges = {available: boolean; reason: string | null; research_run: string; nominal_coverage: number; limitation: string; components: Record<string, {low: number; median: number; high: number; measured_coverage: number}>};
