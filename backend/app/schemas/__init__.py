from typing import Annotated, Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")
# Observation IDs use SQL INTEGER in both supported databases. Reject values
# outside that range before a database driver can overflow or fail binding them.
RecordId = Annotated[int, Field(ge=-(2**31), le=2**31 - 1)]
# A season is a year, such as 2024.
Season = Annotated[int, Field(ge=1, le=9999)]


class Envelope(BaseModel, Generic[T]):
    data: T
    meta: dict[str, Any] = Field(default_factory=dict)


class GameOut(BaseModel):
    """One map of a series. The dataset has no dates or patches; order is `series_sequence`
    (1 for the first series played) and `map_sequence` (1 for the first map played)."""

    id: int
    match_id: int
    map: str
    map_number: int
    map_sequence: int
    season: int
    tournament_id: int
    tournament_name: str
    stage: str
    round_name: str
    series_sequence: int
    split: str
    team1_name: str
    team2_name: str
    team1_score: int
    team2_score: int
    num_rounds: int
    outcome_reliable: bool


class TournamentOut(BaseModel):
    id: int
    season: int
    name: str
    series: int
    maps: int


class PlayerOut(BaseModel):
    id: int
    name: str
    games: int
    # Averages over the maps that have the value; null when none of the player's maps does.
    acs: float | None
    adr: float | None
    kills: float
    deaths: float
    score: float


class RoundOut(BaseModel):
    number: int
    team1_pre_score: int
    team2_pre_score: int
    team1_side: str
    team1_won: bool
    win_type: str
    # Buy-phase values. A round has all six or none: null where the dataset has no economy.
    team1_loadout_value: int | None
    team2_loadout_value: int | None
    team1_remaining_credits: int | None
    team2_remaining_credits: int | None
    team1_buy_class: str | None
    team2_buy_class: str | None
    probability: float | None


class NamedCount(BaseModel):
    name: str
    count: int


class ComponentOut(BaseModel):
    z: float
    value: float
    peer_mean: float


class ContributionOut(BaseModel):
    feature: str
    contribution: float


class ExplanationOut(BaseModel):
    method: str
    base_log_odds: float
    raw_log_odds: float
    temperature: float
    top: list[ContributionOut]
    other_contribution: float


class ImpactOut(BaseModel):
    game_id: int
    player_id: int
    model_version: str
    score: float = Field(ge=0, le=100)
    percentile: float = Field(ge=0, le=100)
    peer_count: int
    peer_level: str
    exact_context_count: int
    # Only the components the map's scoreboard could give. The rest are named in
    # `missing_components`; the score is made from the ones present.
    components: dict[str, ComponentOut]
    missing_components: list[str] = Field(default_factory=list)
    association_probability: float = Field(ge=0, le=1)
    # Model inputs the scoreboard lacked, and inputs whose value the model never saw in
    # training (such as a new agent). Both were treated as missing by the model.
    missing_inputs: list[str] = Field(default_factory=list)
    unseen_categories: list[str] = Field(default_factory=list)
    explanation: ExplanationOut


class PerformanceOut(BaseModel):
    player_id: int
    player_name: str
    agent: str
    team_side: int
    team: str
    team_won: bool | None
    kills: float
    deaths: float
    assists: float
    # Null where the dataset has no such statistic for the map. Never filled in.
    acs: float | None
    adr: float | None
    first_kills: float | None
    first_deaths: float | None
    hs_percent: float | None
    game: GameOut
    impact: ImpactOut


class PlayerDetailOut(PlayerOut):
    agents: list[NamedCount]
    historical_team_ids: list[int]


class TrendOut(BaseModel):
    game_id: int
    map_sequence: int
    season: int
    tournament_id: int
    tournament_name: str
    map: str
    agent: str
    score: float
    acs: float | None
    adr: float | None


class SeasonCount(BaseModel):
    season: int
    series: int
    maps: int
    rounds: int
    split: str


class OverviewOut(BaseModel):
    games: int
    series: int
    players: int
    rounds: int
    player_records: int
    agents: list[NamedCount]
    seasons: list[SeasonCount]
    distribution: list[NamedCount]
    maps: list[str]
    first_season: int | None
    last_season: int | None
    round_model: str
    player_model: str
    warnings: list[str]


class AgentOut(BaseModel):
    name: str
    selections: int
    # Averages over the maps that have the statistic; null when none does.
    adr: float | None
    score: float
    fkpr: float | None
    fdpr: float | None
    min_score: float
    max_score: float
    distribution: list[NamedCount]


class EvidenceSource(BaseModel):
    game_id: int
    player_id: int
    metric: str
    model_version: str


class EvidenceOut(BaseModel):
    id: str
    component: str
    category: str
    value: float
    peer_mean: float
    z: float
    statement: str
    suggestion: str
    source: EvidenceSource
    pattern: str
    # Earlier games that have this component, and how many lack it and were left out.
    prior_count: int
    prior_below: int
    prior_median_z: float | None
    prior_missing: int


class CoachOut(BaseModel):
    player_id: int
    game_id: int
    player_name: str
    agent: str
    mode: str
    model_version: str
    score: float
    percentile: float
    peer_count: int
    peer_level: str
    evidence: list[EvidenceOut]
    limitations: list[str]
    llm_status: str | None = None
    coach_version: str
    history_count: int
    history_game_ids: list[int]
    assessment: str
    # Components this performance lacks. They are not assessed and not counted as zero.
    missing_components: list[str]


class CoachRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    player_id: RecordId = Field(gt=0)
    game_id: RecordId = Field(gt=0)
    use_llm: bool = False


# Request field -> model input, for the four buy-phase values a round request may carry.
ROUND_ECONOMY_FIELDS = {
    "team1_loadout_value": "Team1_LoadoutValue",
    "team2_loadout_value": "Team2_LoadoutValue",
    "team1_remaining_credits": "Team1_RemainingCredits",
    "team2_remaining_credits": "Team2_RemainingCredits",
}
Credits = Annotated[float | None, Field(ge=0, allow_inf_nan=False)]


class RoundRequest(BaseModel):
    """The round request contract of the model version (feature-schema.json, round_request).

    Economy is optional and all-or-none: the four buy-phase values, in credits, or none of
    them. A value that is not known is left out, never sent as 0, which is a real value.
    """

    model_config = ConfigDict(extra="forbid")
    map: str = Field(min_length=1, max_length=40)
    round_number: int = Field(ge=1, le=100)
    team1_pre_score: int = Field(ge=0, le=99)
    team2_pre_score: int = Field(ge=0, le=99)
    team1_side: str = Field(pattern="^(attack|defend|unknown)$")
    previous_win: float = Field(ge=0, le=1)
    team1_loadout_value: Credits = None
    team2_loadout_value: Credits = None
    team1_remaining_credits: Credits = None
    team2_remaining_credits: Credits = None

    @property
    def economy(self):
        """The four values keyed by model input, or None when the request carries none."""
        values = {column: getattr(self, name) for name, column in ROUND_ECONOMY_FIELDS.items()}
        return None if None in values.values() else values

    @model_validator(mode="after")
    def coherent_history(self):
        if self.team1_pre_score + self.team2_pre_score != self.round_number - 1:
            raise ValueError("Pre-scores must sum to round_number - 1")
        if self.round_number == 1 and self.previous_win != 0.5:
            raise ValueError("Round one previous_win must be 0.5 (unavailable)")
        if self.round_number > 1 and self.previous_win not in [0.0, 1.0]:
            raise ValueError("Previous round outcome must be 0 or 1")
        scores = [self.team1_pre_score, self.team2_pre_score]
        if max(scores) >= 13 and abs(scores[0] - scores[1]) >= 2:
            raise ValueError("Pre-scores describe a completed game")
        if self.round_number > 1:
            previous_winner = 0 if self.previous_win == 1 else 1
            if scores[previous_winner] == 0:
                raise ValueError("The previous round winner must have at least one round win")
            scores[previous_winner] -= 1
            if max(scores) >= 13 and abs(scores[0] - scores[1]) >= 2:
                raise ValueError("The game would have ended before the previous round")
        return self

    @model_validator(mode="after")
    def economy_all_or_none(self):
        sent = [name for name in ROUND_ECONOMY_FIELDS if getattr(self, name) is not None]
        if sent and len(sent) != len(ROUND_ECONOMY_FIELDS):
            missing = [name for name in ROUND_ECONOMY_FIELDS if name not in sent]
            # A partial set must not fall back silently to the prediction made without economy.
            raise ValueError(
                "Send all four economy values or none of them; missing: " + ", ".join(missing)
            )
        return self


class PeerRangeComponent(BaseModel):
    low: float
    median: float
    high: float
    measured_coverage: float = Field(ge=0, le=1)


class PeerRangesOut(BaseModel):
    available: bool
    reason: str | None
    research_run: str
    nominal_coverage: float = Field(gt=0, lt=1)
    components: dict[str, PeerRangeComponent]
    limitation: str
