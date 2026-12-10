import hmac
import json
import logging
from contextlib import asynccontextmanager
from time import monotonic

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import and_, case, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.rate_limit import RateLimiter, client_address
from backend.app.models import (
    CoachingReport,
    Game,
    GamePlayer,
    ImpactPrediction,
    Match,
    ModelVersion,
    Player,
    Round,
    RoundPrediction,
    Tournament,
)
from backend.app.repositories.analytics import (
    earlier_performances,
    game_out,
    games_query,
    impact_rows,
    performance_out,
    player_list_queries,
    player_query,
    trend_rows,
)
from backend.app.repositories.release import verified_import_counts
from backend.app.schemas import (
    AgentOut,
    CoachOut,
    CoachRequest,
    Envelope,
    GameOut,
    OverviewOut,
    PeerRangesOut,
    PerformanceOut,
    PlayerDetailOut,
    PlayerOut,
    RecordId,
    RoundOut,
    RoundRequest,
    Season,
    TournamentOut,
    TrendOut,
)
from backend.app.services.artifacts import load_serving_bundle
from backend.app.services.coach import (
    COACH_VERSION,
    evidence_coach,
    evidence_signature,
    optional_narration,
)
from backend.app.services.peer_ranges import PeerRanges
from ml.models.inference import artifact_directory, probabilities

logger = logging.getLogger(__name__)


def coverage(audit):
    """What the data covers, from the seasons the active model's audit lists."""
    splits = (audit or {}).get("splits", {}).values()
    seasons = sorted({season for split in splits for season in split.get("seasons", [])})
    if not seasons:
        return "VCT professional matches"
    return f"VCT professional matches, seasons {seasons[0]}–{seasons[-1]}"


@asynccontextmanager
async def lifespan(app):
    app.state.bundle = None
    app.state.report = None
    app.state.audit = None
    app.state.version = None
    app.state.manifest = None
    app.state.coverage = coverage(None)
    app.state.overview_cache = None
    app.state.agents_cache = {}
    app.state.peer_ranges = PeerRanges(settings.peer_interval_dir)
    current = settings.artifact_dir / "current.json"
    if current.exists():
        version = json.loads(current.read_text())["version"]
        directory = artifact_directory(settings.artifact_dir, version)
        app.state.bundle, app.state.manifest = load_serving_bundle(directory)
        app.state.version = version
        app.state.report = json.loads((directory / "metrics.json").read_text())
        app.state.audit = json.loads((directory / "audit.json").read_text())
        app.state.coverage = coverage(app.state.audit)
        app.state.peer_ranges = PeerRanges(
            settings.peer_interval_dir, app.state.manifest.get("source_revision")
        )
    yield


app = FastAPI(title="ImpactAI Historical Esports Analytics", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def cache_headers(request, call_next):
    """Let a CDN keep successful GET /api responses, when the host asks for it.

    Off unless CDN_CACHE_SECONDS is set. A browser keeps a response for a minute and a CDN for
    the configured time. Never on /health or /ready, on a POST, or on an error response.
    """
    response = await call_next(request)
    seconds = settings.cdn_cache_seconds
    if (
        seconds > 0
        and request.method == "GET"
        and request.url.path.startswith("/api/")
        and response.status_code == 200
    ):
        response.headers["Cache-Control"] = "public, max-age=60"
        response.headers["CDN-Cache-Control"] = f"max-age={seconds}"
    return response


rate_limiter = RateLimiter()


@app.middleware("http")
async def public_host_guards(request, call_next):
    """Refuse a request under /api that skips the site's proxy (403) or is over a limit (429).

    Both are off unless their settings are set. /health and /ready are never refused: the
    host's health check must always get through. Added after cache_headers, so it runs first
    and a refused request costs no database query.
    """
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    if settings.origin_secret and not hmac.compare_digest(
        request.headers.get("x-origin-secret", "").encode(), settings.origin_secret.encode()
    ):
        return JSONResponse(
            status_code=403,
            content={"error": {"message": "This API answers requests made through the site."}},
            headers={"Cache-Control": "no-store"},
        )
    kind = {"GET": "reads", "POST": "compute"}.get(request.method)
    if kind:
        client = client_address(request)
        wait = rate_limiter.retry_after(
            kind,
            client,
            getattr(settings, f"rate_limit_client_{kind}"),
            getattr(settings, f"rate_limit_total_{kind}"),
        )
        if wait > 0:
            seconds = max(1, round(wait))
            logger.warning("Rate limit: %s %s refused for %s", kind, request.url.path, client)
            return JSONResponse(
                status_code=429,
                content={
                    "error": {"message": f"Too many requests. Try again in {seconds} seconds."}
                },
                headers={"Retry-After": str(seconds), "Cache-Control": "no-store"},
            )
    return await call_next(request)


@app.exception_handler(StarletteHTTPException)
async def http_error(_, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"message": exc.detail}},
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(_, exc):
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "message": "Invalid request",
                "fields": [{"location": list(e["loc"]), "message": e["msg"]} for e in exc.errors()],
            }
        },
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    # Clients get a generic message; the server log keeps the cause (for example, PostgreSQL
    # running out of shared memory under concurrent parallel queries).
    logger.error("Database error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=503,
        content={"error": {"message": "Database unavailable; run migrations and import."}},
    )


def metadata(request, **kwargs):
    return {
        "model_version": request.app.state.version,
        "coverage": request.app.state.coverage,
        "score_kind": "heuristic contextual index",
        "player_prediction_kind": "retrospective association",
        **kwargs,
    }


def ready(request: Request, db: Session = Depends(get_db)):
    if request.app.state.bundle is None:
        raise HTTPException(503, "Models not trained. Run python -m ml.train and import data.")
    if (
        db.scalar(select(ModelVersion.id).where(ModelVersion.id == request.app.state.version))
        is None
    ):
        raise HTTPException(
            503, "Active model predictions are not imported. Run python -m scripts.import_data."
        )
    return request.app.state.version


DB = Depends(get_db)
Version = Depends(ready)


def require_player(db, player_id):
    player = db.get(Player, player_id)
    if player is None:
        raise HTTPException(404, "Player not found")
    return player


def require_game(db, game_id):
    game = db.get(Game, game_id)
    if game is None:
        raise HTTPException(404, "Game not found")
    return game


@app.get("/health", response_model=Envelope[dict])
def health(request: Request):
    """Says the process is up and whether models are loaded. Asks the database nothing.

    A host's health check and a keep-awake ping call this every few minutes. A query here
    would keep a database that sleeps when idle awake all month; /ready is the check that
    reads the database.
    """
    return {
        "data": {"status": "ok", "models_loaded": request.app.state.bundle is not None},
        "meta": metadata(request),
    }


@app.get("/ready", response_model=Envelope[dict])
def readiness(request: Request, db: Session = DB, version: str = Version):
    """Deployment readiness requires complete observations and active-version predictions."""
    expected = request.app.state.audit["counts"]
    counts = verified_import_counts(db, version, expected)
    if counts is None:
        raise HTTPException(
            503, "Import incomplete for active model. Run python -m scripts.import_data."
        )
    return {"data": {"status": "ready", "counts": counts}, "meta": metadata(request)}


# Observations do not change after import and predictions are fixed per version, so the two
# endpoints that aggregate every player record are computed at most once in this many seconds.
CACHE_SECONDS = 120


@app.get("/api/overview", response_model=Envelope[OverviewOut])
def overview(request: Request, db: Session = DB, version: str = Version):
    cache = request.app.state.overview_cache
    if cache is not None and monotonic() - cache[0] < CACHE_SECONDS:
        return cache[1]

    def count(model):
        return db.scalar(select(func.count()).select_from(model))

    agents = (
        db.execute(
            select(GamePlayer.agent.label("name"), func.count().label("count"))
            .group_by(GamePlayer.agent)
            .order_by(func.count().desc())
        )
        .mappings()
        .all()
    )
    seasons = db.execute(
        select(
            Match.season,
            func.count(func.distinct(Match.id)).label("series"),
            func.count(Game.id).label("maps"),
            func.min(Match.split).label("first_split"),
            func.max(Match.split).label("last_split"),
        )
        .join(Game, Game.match_id == Match.id)
        .group_by(Match.season)
        .order_by(Match.season)
    ).all()
    # Every round belongs to one map of one series, so these add up to all rounds.
    rounds = dict(
        db.execute(
            select(Match.season, func.count())
            .select_from(Round)
            .join(Game, Game.id == Round.game_id)
            .join(Match, Match.id == Game.match_id)
            .group_by(Match.season)
        ).all()
    )
    bucket = case(
        *[(ImpactPrediction.score < end, end - 10) for end in range(10, 100, 10)], else_=90
    )
    histogram = dict(
        db.execute(
            select(bucket, func.count()).where(ImpactPrediction.version == version).group_by(bucket)
        ).all()
    )
    bins = [{"name": f"{a}–{a + 10}", "count": histogram.get(a, 0)} for a in range(0, 100, 10)]
    result = {
        "data": {
            "games": count(Game),
            "series": count(Match),
            "players": count(Player),
            "rounds": sum(rounds.values()),
            "player_records": count(GamePlayer),
            "agents": [dict(x) for x in agents],
            "seasons": [
                {
                    "season": row.season,
                    "series": row.series,
                    "maps": row.maps,
                    "rounds": rounds.get(row.season, 0),
                    "split": row.first_split if row.first_split == row.last_split else "mixed",
                }
                for row in seasons
            ],
            "distribution": bins,
            "maps": db.scalars(select(Game.map).distinct().order_by(Game.map)).all(),
            "first_season": seasons[0].season if seasons else None,
            "last_season": seasons[-1].season if seasons else None,
            "round_model": request.app.state.report["round"]["selected"],
            "player_model": request.app.state.report["player"]["selected"],
            "warnings": request.app.state.audit["warnings"],
        },
        "meta": metadata(request),
    }
    request.app.state.overview_cache = (monotonic(), result)
    return result


REMOVED_MATCH_FILTERS = {"event", "date_from", "date_to"}


@app.get("/api/matches", response_model=Envelope[list[GameOut]])
def matches(
    request: Request,
    page: int = Query(1, ge=1, le=2**31 - 1),
    page_size: int = Query(20, ge=1, le=100),
    map: str | None = None,
    agent: str | None = None,
    player: RecordId | None = None,
    season: Season | None = None,
    tournament_id: RecordId | None = None,
    tournament: str | None = Query(None, max_length=150),
    db: Session = DB,
):
    """Maps, the newest first in order of play. `tournament` searches the tournament name."""
    removed = sorted(REMOVED_MATCH_FILTERS & set(request.query_params))
    if removed:
        # An ignored filter would return every map as if it had matched.
        raise HTTPException(
            422,
            f"Unsupported filter: {', '.join(removed)}. The dataset has no dates or events; "
            "use season, tournament_id or tournament.",
        )
    conditions = []
    if map:
        conditions.append(Game.map == map)
    if season is not None:
        conditions.append(Match.season == season)
    if tournament_id is not None:
        conditions.append(Match.tournament_id == tournament_id)
    if tournament:
        conditions.append(Tournament.name.icontains(tournament, autoescape=True))
    if player or agent:
        sub = select(GamePlayer.game_id)
        if player:
            sub = sub.where(GamePlayer.player_id == player)
        if agent:
            sub = sub.where(GamePlayer.agent == agent)
        conditions.append(Game.id.in_(sub))
    # The count joins only the tables its filters name.
    count = select(func.count()).select_from(Game)
    if season is not None or tournament_id is not None or tournament:
        count = count.join(Match, Match.id == Game.match_id)
    if tournament:
        count = count.join(Tournament, Tournament.id == Match.tournament_id)
    total = db.scalar(count.where(*conditions))
    rows = db.execute(
        games_query()
        .where(*conditions)
        .order_by(Game.sequence.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "data": [game_out(*r) for r in rows],
        "meta": metadata(request, total=total, page=page, page_size=page_size),
    }


@app.get("/api/tournaments", response_model=Envelope[list[TournamentOut]])
def tournaments(request: Request, season: Season | None = None, db: Session = DB):
    """Tournaments that have maps, the newest first in order of play: the filter list for
    GET /api/matches."""
    first_series = func.min(Match.sequence)
    query = (
        select(
            Tournament.id,
            Tournament.season,
            Tournament.name,
            func.count(func.distinct(Match.id)).label("series"),
            func.count(Game.id).label("maps"),
        )
        .join(Match, Match.tournament_id == Tournament.id)
        .join(Game, Game.match_id == Match.id)
        .group_by(Tournament.id, Tournament.season, Tournament.name)
        .order_by(first_series.desc(), Tournament.id)
    )
    if season is not None:
        query = query.where(Tournament.season == season)
    rows = db.execute(query).mappings().all()
    return {"data": [dict(r) for r in rows], "meta": metadata(request, total=len(rows))}


@app.get("/api/matches/{game_id}", response_model=Envelope[GameOut])
def match_detail(game_id: RecordId, request: Request, db: Session = DB):
    row = db.execute(games_query().where(Game.id == game_id)).first()
    if row is None:
        raise HTTPException(404, "Game not found")
    return {"data": game_out(*row), "meta": metadata(request)}


@app.get("/api/matches/{game_id}/players", response_model=Envelope[list[PerformanceOut]])
def match_players(game_id: RecordId, request: Request, db: Session = DB, version: str = Version):
    require_game(db, game_id)
    return {
        "data": [performance_out(r) for r in db.execute(impact_rows(db, version, game_id=game_id))],
        "meta": metadata(request),
    }


@app.get("/api/matches/{game_id}/rounds", response_model=Envelope[list[RoundOut]])
def match_rounds(game_id: RecordId, request: Request, db: Session = DB, version: str = Version):
    game = require_game(db, game_id)
    rows = db.execute(
        select(Round, RoundPrediction.probability)
        .outerjoin(
            RoundPrediction,
            and_(
                RoundPrediction.game_id == Round.game_id,
                RoundPrediction.round_number == Round.number,
                RoundPrediction.version == version,
            ),
        )
        .where(Round.game_id == game_id)
        .order_by(Round.number)
    ).all()
    return {
        "data": [
            {
                "number": r.number,
                "team1_pre_score": r.team1_pre_score,
                "team2_pre_score": r.team2_pre_score,
                "team1_side": r.team1_side,
                "team1_won": r.team1_won,
                "win_type": r.win_type,
                "team1_loadout_value": r.team1_loadout_value,
                "team2_loadout_value": r.team2_loadout_value,
                "team1_remaining_credits": r.team1_remaining_credits,
                "team2_remaining_credits": r.team2_remaining_credits,
                "team1_buy_class": r.team1_buy_class,
                "team2_buy_class": r.team2_buy_class,
                "probability": p,
            }
            for r, p in rows
        ],
        "meta": metadata(
            request,
            split=db.get(Match, game.match_id).split,
            prediction_timing="pre-round; prior recorded outcomes allowed",
        ),
    }


@app.get("/api/players", response_model=Envelope[list[PlayerOut]])
def players(
    request: Request,
    q: str | None = Query(None, max_length=100),
    map: str | None = None,
    agent: str | None = None,
    season: Season | None = None,
    page: int = Query(1, ge=1, le=2**31 - 1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = DB,
    version: str = Version,
):
    """All-time totals by default. With `season`, only the players who played in that season,
    with totals over that season's maps."""
    total_query, rows_query = player_list_queries(version, q, agent, map, season)
    total = db.scalar(total_query)
    rows = db.execute(rows_query.offset((page - 1) * page_size).limit(page_size)).mappings().all()
    return {
        "data": [dict(r) for r in rows],
        "meta": metadata(request, total=total, page=page, page_size=page_size, season=season),
    }


@app.get("/api/players/{player_id}", response_model=Envelope[PlayerDetailOut])
def player_detail(player_id: RecordId, request: Request, db: Session = DB, version: str = Version):
    require_player(db, player_id)
    summary = db.execute(player_query(version).where(Player.id == player_id)).mappings().first()
    if summary is None:
        raise HTTPException(
            503,
            "Player predictions are not imported for the active model. Run python -m scripts.import_data.",
        )
    agents = (
        db.execute(
            select(GamePlayer.agent.label("name"), func.count().label("count"))
            .where(GamePlayer.player_id == player_id)
            .group_by(GamePlayer.agent)
        )
        .mappings()
        .all()
    )
    teams = db.scalars(
        select(GamePlayer.team_id).where(GamePlayer.player_id == player_id).distinct()
    ).all()
    return {
        "data": {
            **dict(summary),
            "agents": [dict(a) for a in agents],
            "historical_team_ids": teams,
        },
        "meta": metadata(request),
    }


@app.get("/api/players/{player_id}/matches", response_model=Envelope[list[PerformanceOut]])
def player_matches(
    player_id: RecordId,
    request: Request,
    page: int = Query(1, ge=1, le=2**31 - 1),
    page_size: int = Query(20, ge=1, le=100),
    map: str | None = None,
    agent: str | None = None,
    db: Session = DB,
    version: str = Version,
):
    require_player(db, player_id)
    query = impact_rows(db, version, player_id=player_id)
    if map:
        query = query.where(Game.map == map)
    if agent:
        query = query.where(GamePlayer.agent == agent)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = db.execute(query.offset((page - 1) * page_size).limit(page_size))
    return {
        "data": [performance_out(r) for r in rows],
        "meta": metadata(request, total=total, page=page, page_size=page_size),
    }


@app.get("/api/players/{player_id}/impact", response_model=Envelope[PerformanceOut])
def player_impact(
    player_id: RecordId,
    request: Request,
    game_id: RecordId | None = None,
    db: Session = DB,
    version: str = Version,
):
    require_player(db, player_id)
    row = db.execute(
        impact_rows(db, version, player_id=player_id, game_id=game_id).limit(1)
    ).first()
    if not row:
        raise HTTPException(404, "Player performance not found")
    return {"data": performance_out(row), "meta": metadata(request)}


@app.get("/api/players/{player_id}/peer-ranges", response_model=Envelope[PeerRangesOut])
def player_peer_ranges(
    player_id: RecordId,
    game_id: RecordId,
    request: Request,
    db: Session = DB,
    version: str = Version,
):
    row = db.execute(impact_rows(db, version, player_id=player_id, game_id=game_id)).first()
    if row is None:
        raise HTTPException(404, "Player performance not found")
    return {
        "data": request.app.state.peer_ranges.for_performance(performance_out(row)),
        "meta": metadata(request),
    }


TREND_WINDOW = 200


@app.get("/api/players/{player_id}/trends", response_model=Envelope[list[TrendOut]])
def player_trends(player_id: RecordId, request: Request, db: Session = DB, version: str = Version):
    """The player's latest 200 maps in order of play, the earliest of them first."""
    require_player(db, player_id)
    rows = db.execute(trend_rows(version, player_id, TREND_WINDOW)).mappings().all()[::-1]
    return {
        "data": [dict(r) for r in rows],
        "meta": metadata(request, window=f"latest {TREND_WINDOW} maps", order="order of play"),
    }


@app.get("/api/models", response_model=Envelope[dict])
def models(request: Request, version: str = Version):
    report = request.app.state.report
    schema = dict(request.app.state.bundle["schema"])
    if "round_request" in schema:
        # The version's files describe the endpoint as it was when they were written, before
        # it followed this contract. That note is no longer true, so it is not served.
        schema["round_request"] = {
            key: value
            for key, value in schema["round_request"].items()
            if key != "the_endpoint_today"
        }
    return {
        "data": {
            "version": version,
            "round": report["round"]["selected"],
            "player": report["player"]["selected"],
            "feature_schema": schema,
            "manifest": request.app.state.manifest,
        },
        "meta": metadata(request),
    }


@app.get("/api/models/metrics", response_model=Envelope[dict])
def model_metrics(request: Request, version: str = Version):
    return {"data": request.app.state.report, "meta": metadata(request)}


@app.get("/api/analysis/global-features", response_model=Envelope[dict])
def global_features(request: Request, version: str = Version):
    report = request.app.state.report
    return {
        "data": {
            "selected_model": report["global_features"],
            "method": report["global_explanation_method"],
            "xgboost_shap": report["xgboost_shap"],
            "sample_n": report["xgboost_shap_sample_n"],
        },
        "meta": metadata(request),
    }


@app.get("/api/agents", response_model=Envelope[list[AgentOut]])
def agents(request: Request, map: str | None = None, db: Session = DB, version: str = Version):
    """Per-agent totals over every player record, or over one map's. Cached in process for
    CACHE_SECONDS per version and map, like the overview."""
    cache = request.app.state.agents_cache
    hit = cache.get((version, map))
    if hit is not None and monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    query = (
        select(
            GamePlayer.agent.label("name"),
            func.count().label("selections"),
            func.avg(GamePlayer.adr).label("adr"),
            func.avg(ImpactPrediction.score).label("score"),
            func.avg(GamePlayer.first_kills / (Game.num_rounds * 1.0)).label("fkpr"),
            func.avg(GamePlayer.first_deaths / (Game.num_rounds * 1.0)).label("fdpr"),
            func.min(ImpactPrediction.score).label("min_score"),
            func.max(ImpactPrediction.score).label("max_score"),
            *[
                func.sum(
                    case(
                        (
                            and_(
                                ImpactPrediction.score >= a,
                                ImpactPrediction.score < a + 10
                                if a < 90
                                else ImpactPrediction.score <= 100,
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ).label(f"bin_{a}")
                for a in range(0, 100, 10)
            ],
        )
        .join(Game, Game.id == GamePlayer.game_id)
        .join(
            ImpactPrediction,
            and_(
                ImpactPrediction.game_id == GamePlayer.game_id,
                ImpactPrediction.player_id == GamePlayer.player_id,
                ImpactPrediction.version == version,
            ),
        )
        .group_by(GamePlayer.agent)
    )
    if map:
        query = query.where(Game.map == map)
    rows = db.execute(query.order_by(func.count().desc())).mappings().all()
    result = []
    for row in rows:
        item = dict(row)
        item["distribution"] = [
            {"name": f"{a}–{a + 10}", "count": item.pop(f"bin_{a}")} for a in range(0, 100, 10)
        ]
        result.append(item)
    response = {
        "data": result,
        "meta": metadata(
            request, interpretation="Selections and observed performance, not causal agent strength"
        ),
    }
    if result:
        # A map nobody played has no rows and is not kept, so the cache holds at most one
        # entry per map of the dataset.
        cache[(version, map)] = (monotonic(), response)
    return response


def maps_seen_in_training(bundle):
    """The maps the served round model was fitted on, or None if the bundle does not say.

    The audit lists every map of the dataset; the model saw only those of its training seasons.
    """
    try:
        encoders = bundle["round_model"].primary.named_steps["pre"]
        columns = next(cols for name, _, cols in encoders.transformers_ if name == "category")
        fitted = encoders.named_transformers_["category"].categories_
        return {str(name) for name in fitted[list(columns).index("Map")]}
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, StopIteration):
        return None


@app.post("/api/analysis/round", response_model=Envelope[dict])
def predict_round(body: RoundRequest, request: Request, version: str = Version):
    """P(Team 1 wins the round), under the active version's round request contract.

    With all four economy values the model that uses them answers; with none, the fallback
    trained without economy does. `data_quality.economy_used` says which.
    """
    b = body
    row = {
        "Map": b.map,
        "RoundNumber": b.round_number,
        "Team1_PreScore": b.team1_pre_score,
        "Team2_PreScore": b.team2_pre_score,
        "ScoreDiff": b.team1_pre_score - b.team2_pre_score,
        "Team1_Side": b.team1_side,
        "Phase": "first_half"
        if b.round_number <= 12
        else "second_half"
        if b.round_number <= 24
        else "overtime",
        "PreviousWin": b.previous_win,
    }
    # Economy columns are present only when all four values were sent. Without them the model
    # sees economy as missing; it is never given zeros.
    economy = b.economy
    x = pd.DataFrame([{**row, **(economy or {})}])
    bundle = request.app.state.bundle
    p = probabilities(bundle["round_model"], x, True, bundle["round_temperature"])[0]
    contract = bundle["schema"].get("round_request", {}).get("economy", {})
    known_maps = request.app.state.audit["profiles"]["rounds"]["categories"]["Map"]
    trained_maps = maps_seen_in_training(bundle)
    return {
        "data": {
            "team1_probability": float(p),
            "team2_probability": float(1 - p),
            "context": b.model_dump(),
            "data_quality": {
                "side_known": b.team1_side != "unknown",
                "map_in_dataset": b.map in known_maps,
                "map_in_training": None if trained_maps is None else b.map in trained_maps,
                "economy_sent": economy is not None,
                "economy_used": economy is not None
                and bool(contract.get("used_by_the_selected_model")),
                "historical_only": True,
            },
        },
        "meta": metadata(request),
    }


@app.post("/api/analysis/coach", response_model=Envelope[CoachOut])
def coach(body: CoachRequest, request: Request, db: Session = DB, version: str = Version):
    row = db.execute(
        impact_rows(db, version, player_id=body.player_id, game_id=body.game_id).limit(1)
    ).first()
    if not row:
        raise HTTPException(404, "Player performance not found")
    # With storage off the report is computed and returned, and the table is neither read
    # nor written.
    store = settings.store_coach_reports
    cached = None
    if store:
        cached = db.scalar(
            select(CoachingReport).where(
                CoachingReport.game_id == body.game_id,
                CoachingReport.player_id == body.player_id,
                CoachingReport.version == version,
            )
        )
    performance = performance_out(row)
    history = earlier_performances(db, version, row)
    signature = evidence_signature(performance, history)
    fresh = (
        cached is not None
        and cached.report.get("coach_version") == COACH_VERSION
        and cached.report.get("history_signature") == signature
    )
    report = cached.report if fresh else evidence_coach(performance, history)
    if store and not fresh:
        if cached:
            cached.report = report
        else:
            db.add(
                CoachingReport(
                    game_id=body.game_id, player_id=body.player_id, version=version, report=report
                )
            )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # Concurrent identical requests are safe; evidence is deterministic.
    if body.use_llm:
        # Release the read transaction before waiting on the provider. Cached
        # reports otherwise hold SQLite's sole pooled connection for the timeout.
        db.close()
        report = optional_narration(report)
    return {"data": report, "meta": metadata(request)}
