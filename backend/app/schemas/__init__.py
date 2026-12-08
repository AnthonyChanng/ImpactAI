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
    components: dict[str, ComponentOut]
    association_probability: float = Field(ge=0, le=1)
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
    prior_count: int
    prior_below: int
    prior_median_z: float | None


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


class CoachRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    player_id: RecordId = Field(gt=0)
    game_id: RecordId = Field(gt=0)
    use_llm: bool = False


class RoundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    map: str = Field(min_length=1, max_length=40)
    patch: str | None = Field(default=None, max_length=300)
    round_number: int = Field(ge=1, le=100)
    team1_pre_score: int = Field(ge=0, le=99)
    team2_pre_score: int = Field(ge=0, le=99)
    team1_side: str = Field(pattern="^(attack|defend|unknown)$")
    previous_win: float = Field(ge=0, le=1)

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
        if self.round_number > 24 and self.team1_side != "unknown":
            raise ValueError("Overtime sides must remain unknown")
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
