"""CHPP dossier data fetching and report export orchestration."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from ..const import (
    CHPP_ACTION_DETAILS,
    CHPP_ACTION_VIEW,
    CHPP_FILE_MATCH_ORDERS,
    CHPP_MATCH_ORDERS_VERSION,
    CHPP_MATCH_STATUS_FINISHED,
    CHPP_SOURCE_SYSTEM_HATTRICK,
    EVENT_TYPE_CARD,
    EVENT_TYPE_GOAL,
    EVENT_TYPE_INJURY,
)
from ..formatting import (
    MAX_SCOUTING_MATCH_AGE_DAYS,
    MAX_SCOUTING_MATCHES,
    SCOUTING_REPORT_FILENAME,
    SERIES_REPORT_FILENAME,
    SQUAD_REPORT_FILENAME,
    _attr_int,
    _attr_str,
    _safe_call,
    _strip_html,
    _to_datetime,
    classify_event_type,
    format_skill,
    hattrick_season_week,
    partition_matches,
)
from ..i18n import Translator, default_translator
from .scouting import render_scouting_markdown
from .series import render_series_markdown
from .squad import render_squad_markdown

# CHPP matchlineup role IDs for set pieces taker and captain.
_ROLE_SET_PIECES_TAKER = 17
_ROLE_CAPTAIN = 18


def _fetch_youth_data(chpp: Any, team: Any) -> tuple[Any, list[Any]]:
    """Fetch youth team details and player list when the club has a youth academy."""
    youth_team_id = int(
        getattr(getattr(team, "youth_team", None), "id", 0)
        or getattr(team, "youth_team_id", 0)
        or 0
    )
    if youth_team_id <= 0:
        return None, []
    youth_team_response = _safe_call(chpp.xml_youth_team_details, youth_team_id=youth_team_id)
    youth_players_response = _safe_call(
        chpp.xml_youth_player_list,
        youth_team_id=youth_team_id,
        action_type=CHPP_ACTION_DETAILS,
    )
    return youth_team_response, list(getattr(youth_players_response, "list", None) or [])


def _parse_raw_match_orders(raw_xml: Any) -> Any:
    """Parse minimal match-orders attributes directly from raw CHPP XML."""
    if raw_xml is None or not hasattr(raw_xml, "findtext"):
        return None
    attitude = raw_xml.findtext(".//Attitude")
    tactic_type = raw_xml.findtext(".//TacticType")
    if attitude is None and tactic_type is None:
        return None
    set_pieces_player_id = int(raw_xml.findtext(".//SetPieces/PlayerID") or 0)
    captain_player_id = int(raw_xml.findtext(".//Captain/PlayerID") or 0)
    return SimpleNamespace(
        available=True,
        attitude=int(attitude or 0),
        tactic_type=int(tactic_type or 0),
        lineup=SimpleNamespace(
            positions=list(raw_xml.findall(".//Positions/*")),
            set_pieces=SimpleNamespace(id=set_pieces_player_id) if set_pieces_player_id else None,
            captain=SimpleNamespace(id=captain_player_id) if captain_player_id else None,
        ),
        player_orders=list(raw_xml.findall(".//PlayerOrders/*")),
    )


def _fetch_match_orders(chpp: Any, match_id: int, team_id: int) -> Any:
    """Fetch submitted match orders, falling back to raw XML on pychpp parse errors."""
    try:
        response = chpp.xml_match_orders(match_id=match_id, team_id=team_id)
        return getattr(response, "match_data", None)
    except ValueError:
        # pychpp raises ValueError when optional PlayerOrderExtraInteger is empty in XML.
        raw_xml = _safe_call(
            chpp.request,
            file=CHPP_FILE_MATCH_ORDERS,
            version=CHPP_MATCH_ORDERS_VERSION,
            actionType=CHPP_ACTION_VIEW,
            matchID=match_id,
            teamID=team_id,
            sourceSystem=CHPP_SOURCE_SYSTEM_HATTRICK,
        )
        return _parse_raw_match_orders(raw_xml)
    except Exception:
        # Match orders are optional; keep scouting export running without them.
        return None


def _is_hattrick_match(match: Any) -> bool:
    """Return True when a match belongs to the senior Hattrick system."""
    source_system = str(getattr(match, "source_system", "") or "").strip().lower()
    return not source_system or source_system == CHPP_SOURCE_SYSTEM_HATTRICK.lower()


def _recent_finished_matches(
    matches: list[Any],
    local_timezone: ZoneInfo,
    limit: int,
    reference_time: datetime | None = None,
    max_age_days: int = MAX_SCOUTING_MATCH_AGE_DAYS,
) -> list[Any]:
    """Return up to `limit` recent finished senior matches within `max_age_days`."""
    cutoff = reference_time - timedelta(days=max_age_days) if reference_time is not None else None
    finished: list[tuple[datetime, Any]] = []
    for match in matches:
        if (
            _is_hattrick_match(match)
            and str(getattr(match, "status", "") or "").strip().upper()
            == CHPP_MATCH_STATUS_FINISHED
        ):
            match_datetime = _to_datetime(getattr(match, "date", None), local_timezone)
            if cutoff is not None and (match_datetime is None or match_datetime < cutoff):
                continue
            finished.append(
                (match_datetime or datetime.min.replace(tzinfo=local_timezone), match)
            )
    finished.sort(key=lambda pair: pair[0], reverse=True)
    return [match for _, match in finished[:limit]]


def _extract_roles_from_list(players: Any) -> tuple[str, str]:
    """Extract set pieces taker and captain labels from a lineup player list."""
    set_pieces_taker = "-"
    captain = "-"
    for player in players or ():
        role = int(getattr(player, "role_id", 0) or 0)
        full_name = f"{getattr(player, 'first_name', '')} {getattr(player, 'last_name', '')}".strip()
        if role == _ROLE_SET_PIECES_TAKER:
            set_pieces_taker = f"{full_name} (#{getattr(player, 'id', 0)})"
        elif role == _ROLE_CAPTAIN:
            captain = f"{full_name} (#{getattr(player, 'id', 0)})"
    return set_pieces_taker, captain


def _merge_role(start_role: str, end_role: str) -> str:
    """Format a role across match start and end, tracking mid-match changes."""
    # Show "start -> end" when captain or set pieces taker changed mid-match.
    if start_role != "-" and end_role != "-" and start_role != end_role:
        return f"{start_role} -> {end_role}"
    return start_role if start_role != "-" else end_role


def _fetch_lineup_roles(
    chpp: Any,
    match_id: int,
    focus_team_id: int,
    match_cache: dict[tuple[Any, ...], Any] | None = None,
) -> tuple[str, str]:
    """Fetch set pieces taker and captain roles for one finished match lineup, with optional cache."""
    cache_key = ("lineup_roles", match_id, focus_team_id)
    if match_cache is not None and cache_key in match_cache:
        return match_cache[cache_key]
    try:
        lineup = chpp.xml_match_lineup(match_id=match_id, team_id=focus_team_id)
    except Exception:
        # Lineup details may be unavailable for some matches; degrade to placeholders.
        return "-", "-"
    team_lineup = getattr(lineup, "team", None)
    start_sp, start_cap = _extract_roles_from_list(getattr(team_lineup, "starting_lineup", None))
    end_sp, end_cap = _extract_roles_from_list(getattr(team_lineup, "lineup", None))
    roles = (_merge_role(start_sp, end_sp), _merge_role(start_cap, end_cap))
    if match_cache is not None:
        match_cache[cache_key] = roles
    return roles


def _fetch_match_details(
    chpp: Any,
    match_id: int,
    include_review: bool,
    match_cache: dict[tuple[Any, ...], Any] | None = None,
) -> Any:
    """Fetch immutable finished-match details, reusing cached XML when available."""
    if match_cache is not None:
        if ("details", match_id, True) in match_cache:
            return match_cache[("details", match_id, True)]
        if not include_review and ("details", match_id, False) in match_cache:
            return match_cache[("details", match_id, False)]
    details = chpp.xml_match_details(match_id=match_id, match_events=include_review)
    if match_cache is not None and getattr(details, "match", None) is not None:
        match_cache[("details", match_id, include_review)] = details
    return details


def _format_team_tactic(team_obj: Any, translator: Translator) -> str:
    """Format a team's tactic name and optional skill level."""
    tactic_type = _attr_int(team_obj, "tactic_type")
    tactic_skill = _attr_int(team_obj, "tactic_skill")
    tactic_name = translator.tactic_types.get(
        tactic_type, translator.t("type_fallback", type_id=tactic_type)
    )
    if tactic_type and tactic_skill:
        return f"{tactic_name} ({format_skill(tactic_skill, translator)})"
    return tactic_name


def _extract_sector_ratings(ratings: Any) -> dict[str, int]:
    """Extract the seven CHPP sector rating values into a normalised dict."""
    return {
        "midfield": _attr_int(ratings, "midfield"),
        "right_def": _attr_int(ratings, "right_defense"),
        "mid_def": _attr_int(ratings, "mid_defense"),
        "left_def": _attr_int(ratings, "left_defense"),
        "right_att": _attr_int(ratings, "right_attack"),
        "mid_att": _attr_int(ratings, "mid_attack"),
        "left_att": _attr_int(ratings, "left_attack"),
    }


def _extract_chances(team_obj: Any) -> dict[str, int] | None:
    """Extract per-channel chance counts if present on `team_obj`."""
    chances = getattr(team_obj, "chances", None)
    if chances is None:
        return None
    fields = ("left", "center", "right", "special_events", "other")
    if all(getattr(chances, field, None) is None for field in fields):
        return None
    return {field: _attr_int(chances, field) for field in fields}


def _extract_team_review(team_obj: Any, translator: Translator) -> dict[str, Any]:
    """Build one team's post-match review dictionary (tactics, attitude, ratings, chances)."""
    raw_attitude = getattr(team_obj, "team_attitude", None)
    attitude = (
        translator.attitude.get(int(raw_attitude), str(raw_attitude))
        if raw_attitude is not None
        else "-"
    )
    return {
        "name": _attr_str(team_obj, "name", "-"),
        "formation": _attr_str(team_obj, "formation", "-"),
        "tactic": _format_team_tactic(team_obj, translator),
        "attitude": attitude,
        "ratings": _extract_sector_ratings(getattr(team_obj, "ratings", None)),
        "chances": _extract_chances(team_obj),
    }


def _extract_possession(match_data: Any, is_home: bool) -> dict[str, int | None] | None:
    """Extract first- and second-half possession percentages relative to our team."""
    possession = getattr(match_data, "possession", None)
    if possession is None:
        return None
    first_home = getattr(possession, "first_half_home", None)
    first_away = getattr(possession, "first_half_away", None)
    second_home = getattr(possession, "second_half_home", None)
    second_away = getattr(possession, "second_half_away", None)
    if all(value is None for value in (first_home, first_away, second_home, second_away)):
        return None
    return {
        "first_our": first_home if is_home else first_away,
        "first_opp": first_away if is_home else first_home,
        "second_our": second_home if is_home else second_away,
        "second_opp": second_away if is_home else second_home,
    }


def _is_key_event(type_id: int) -> bool:
    """Return True for match events worth keeping in the post-match review."""
    if classify_event_type(type_id) in (EVENT_TYPE_GOAL, EVENT_TYPE_CARD, EVENT_TYPE_INJURY):
        return True
    # CHPP EventTypeIDs: 350-379 are substitutions/tactical order triggers; 301-315 are weather/special events.
    if 350 <= type_id <= 379 or 301 <= type_id <= 315:
        return True
    # Include key chance variants in 205-284 beyond goal/card/injury ranges.
    return 205 <= type_id <= 284 and (type_id % 10 >= 5)


def _format_fallback_events(
    match_data: Any, team_names: dict[int, str], translator: Translator
) -> list[str]:
    """Build key event lines from goals, bookings, and injuries when events list is empty."""
    entries: list[tuple[int, int, str]] = []
    for goal in getattr(match_data, "goals", None) or ():
        minute = _attr_int(goal, "minute")
        team_label = team_names.get(_attr_int(goal, "team_id"), "")
        score = f"{_attr_int(goal, 'home_goals_after')}-{_attr_int(goal, 'away_goals_after')}"
        prefix = f"{team_label}: " if team_label else ""
        text = f"{minute}' {prefix}{translator.t('event_goal')} {getattr(goal, 'player_name', '')} ({score})".strip()
        entries.append((_attr_int(goal, "match_part"), minute, text))
    for booking in getattr(match_data, "bookings", None) or ():
        minute = _attr_int(booking, "minute")
        team_label = team_names.get(_attr_int(booking, "team_id"), "")
        card_key = "event_red_card" if _attr_int(booking, "type") == 2 else "event_yellow_card"
        prefix = f"{team_label}: " if team_label else ""
        text = f"{minute}' {prefix}{translator.t(card_key)} {getattr(booking, 'player_name', '')}".strip()
        entries.append((_attr_int(booking, "match_part"), minute, text))
    for injury in getattr(match_data, "injuries", None) or ():
        minute = _attr_int(injury, "minute")
        team_label = team_names.get(_attr_int(injury, "team_id"), "")
        prefix = f"{team_label}: " if team_label else ""
        text = f"{minute}' {prefix}{translator.t('event_injury')} {getattr(injury, 'player_name', '')}".strip()
        entries.append((_attr_int(injury, "match_part"), minute, text))
    entries.sort(key=lambda item: (item[0], item[1]))
    return [line for _, _, line in entries[:20]]


def _extract_match_events(
    match_data: Any, team_names: dict[int, str], translator: Translator
) -> list[str]:
    """Return up to 20 chronological key event lines for the post-match review."""
    raw_events = list(getattr(match_data, "events", None) or ())
    if not raw_events:
        return _format_fallback_events(match_data, team_names, translator)
    entries: list[tuple[int, int, str]] = []
    for event in raw_events:
        if not _is_key_event(_attr_int(event, "type_id")):
            continue
        minute = _attr_int(event, "minute")
        team_label = team_names.get(_attr_int(event, "subject_team_id"), "")
        description = _strip_html(getattr(event, "text", ""))
        if not description:
            continue
        prefix = f"({team_label}) " if team_label else ""
        entries.append((_attr_int(event, "match_part"), minute, f"{minute}' {prefix}{description}"))
    entries.sort(key=lambda item: (item[0], item[1]))
    return [line for _, _, line in entries[:20]]


def _build_last_match_review(
    match_data: Any,
    match_datetime: datetime | None,
    is_home: bool,
    focus_team: Any,
    opponent_team: Any,
    translator: Translator,
) -> dict[str, Any]:
    """Assemble the complete post-match review payload for our latest match."""
    team_names = {
        _attr_int(focus_team, "id"): _attr_str(focus_team, "name", "-"),
        _attr_int(opponent_team, "id"): _attr_str(opponent_team, "name", "-"),
    }
    return {
        "match_id": _attr_int(match_data, "id"),
        "date": match_datetime.strftime("%Y-%m-%d %H:%M") if match_datetime else "-",
        "competition": translator.match_types.get(
            _attr_int(match_data, "type"), translator.t("match_type_other")
        ),
        "venue": translator.t("venue_home") if is_home else translator.t("venue_away"),
        "goals_for": _attr_int(focus_team, "goals"),
        "goals_against": _attr_int(opponent_team, "goals"),
        "our": _extract_team_review(focus_team, translator),
        "opponent": _extract_team_review(opponent_team, translator),
        "possession": _extract_possession(match_data, is_home),
        "events": _extract_match_events(match_data, team_names, translator),
    }


def _is_stale_match(
    match_datetime: datetime | None, reference_time: datetime | None, max_age_days: int
) -> bool:
    """Return True when a match date is missing or older than `max_age_days`."""
    if reference_time is None:
        return False
    return match_datetime is None or match_datetime < reference_time - timedelta(days=max_age_days)


def _build_match_snapshot(
    chpp: Any,
    local_timezone: ZoneInfo,
    focus_team_id: int,
    match_item: Any,
    translator: Translator | None = None,
    reference_time: datetime | None = None,
    max_age_days: int = MAX_SCOUTING_MATCH_AGE_DAYS,
    include_review: bool = False,
    match_cache: dict[tuple[Any, ...], Any] | None = None,
) -> dict[str, Any] | None:
    """Build normalised ratings, tactics, and role snapshot for one finished match."""
    translator = translator or default_translator()
    match_id = int(getattr(match_item, "id", 0))
    details = _fetch_match_details(chpp, match_id, include_review, match_cache=match_cache)
    match_data = getattr(details, "match", None)
    if match_data is None:
        return None

    home_team = getattr(match_data, "home_team", None)
    away_team = getattr(match_data, "away_team", None)
    home_team_id = _attr_int(home_team, "id")
    away_team_id = _attr_int(away_team, "id")
    if focus_team_id not in (home_team_id, away_team_id):
        return None
    is_home = home_team_id == focus_team_id
    focus_team = home_team if is_home else away_team
    opponent_team = away_team if is_home else home_team
    match_datetime = _to_datetime(
        getattr(match_data, "date", None) or getattr(match_item, "date", None), local_timezone
    )
    if _is_stale_match(match_datetime, reference_time, max_age_days):
        return None

    set_pieces_taker, captain = _fetch_lineup_roles(
        chpp, match_id, focus_team_id, match_cache=match_cache
    )
    snapshot: dict[str, Any] = {
        "match_id": match_id,
        "date": match_datetime.strftime("%Y-%m-%d %H:%M") if match_datetime else "-",
        "competition": translator.match_types.get(
            _attr_int(match_data, "type"), translator.t("match_type_other")
        ),
        "venue": translator.t("venue_home") if is_home else translator.t("venue_away"),
        "opponent": f"{getattr(opponent_team, 'name', '')} ({getattr(opponent_team, 'id', 0)})",
        "goals_for": _attr_int(focus_team, "goals"),
        "goals_against": _attr_int(opponent_team, "goals"),
        "formation": _attr_str(focus_team, "formation", "-"),
        "tactic": _format_team_tactic(focus_team, translator),
        "set_pieces_taker": set_pieces_taker,
        "captain": captain,
        "ratings": _extract_sector_ratings(getattr(focus_team, "ratings", None)),
    }
    if include_review:
        snapshot["_review"] = _build_last_match_review(
            match_data, match_datetime, is_home, focus_team, opponent_team, translator
        )
    return snapshot


def _fetch_match_snapshots(
    chpp: Any,
    local_timezone: ZoneInfo,
    focus_team_id: int,
    matches: list[Any],
    translator: Translator | None = None,
    reference_time: datetime | None = None,
    capture_first_review: bool = False,
    match_cache: dict[tuple[Any, ...], Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Fetch snapshots for finished matches and optionally capture the newest match review."""
    snapshots: list[dict[str, Any]] = []
    first_review: dict[str, Any] | None = None
    for match in matches:
        want_review = capture_first_review and first_review is None
        snapshot = _build_match_snapshot(
            chpp,
            local_timezone,
            focus_team_id,
            match,
            translator=translator,
            reference_time=reference_time,
            include_review=want_review,
            match_cache=match_cache,
        )
        if snapshot is not None:
            if want_review:
                first_review = snapshot.pop("_review", None)
            snapshots.append(snapshot)
    return snapshots, first_review


def _fetch_opponent_context(
    chpp: Any,
    local_timezone: ZoneInfo,
    next_match: Any | None,
    resolved_team_id: int,
    translator: Translator | None = None,
    reference_time: datetime | None = None,
    match_cache: dict[tuple[Any, ...], Any] | None = None,
) -> dict[str, Any]:
    """Gather next opponent details, recent match snapshots, and our submitted match orders."""
    context: dict[str, Any] = {
        "opponent_id": 0,
        "opponent_name": "",
        "is_home_next": True,
        "opponent_snapshots": [],
        "opponent_team": None,
        "match_orders": None,
    }
    if next_match is None:
        return context

    home_team = getattr(next_match, "home_team", None)
    away_team = getattr(next_match, "away_team", None)
    is_home_next = int(getattr(home_team, "id", 0)) == resolved_team_id
    opponent = away_team if is_home_next else home_team
    opponent_id = int(getattr(opponent, "id", 0) or 0)
    context["is_home_next"] = is_home_next
    context["opponent_id"] = opponent_id
    context["opponent_name"] = str(getattr(opponent, "name", "") or "")

    if opponent_id > 0:
        opponent_team_details = _safe_call(chpp.xml_team_details, team_id=opponent_id)
        opponent_teams = list(getattr(opponent_team_details, "teams", None) or [])
        context["opponent_team"] = opponent_teams[0] if opponent_teams else None
        opponent_matches_response = chpp.xml_matches(team_id=opponent_id)
        opponent_matches = list(
            getattr(getattr(opponent_matches_response, "team", None), "matches", None) or []
        )
        opponent_finished_matches = _recent_finished_matches(
            opponent_matches,
            local_timezone,
            MAX_SCOUTING_MATCHES,
            reference_time=reference_time,
        )
        opponent_snapshots, _ = _fetch_match_snapshots(
            chpp,
            local_timezone,
            opponent_id,
            opponent_finished_matches,
            translator=translator,
            reference_time=reference_time,
            match_cache=match_cache,
        )
        context["opponent_snapshots"] = opponent_snapshots

    next_match_id = int(getattr(next_match, "id", 0) or 0)
    if next_match_id > 0:
        context["match_orders"] = _fetch_match_orders(chpp, next_match_id, resolved_team_id)
    return context


def _build_series_squad_benchmarks(
    chpp: Any, league_details: Any, resolved_team_id: int, our_players: list[Any]
) -> list[dict[str, Any]]:
    """Aggregate squad size, total TSI, and total wages for every team in the series."""
    series_squads: list[dict[str, Any]] = []
    for rival in getattr(league_details, "teams", None) or ():
        rival_id = int(getattr(rival, "id", 0) or 0)
        rival_name = str(getattr(rival, "name", "") or f"Team {rival_id}")
        if rival_id == resolved_team_id:
            rival_players = our_players
        elif rival_id > 0:
            rival_players_response = _safe_call(chpp.xml_players, team_id=rival_id)
            rival_players = list(
                getattr(getattr(rival_players_response, "team", None), "players", None) or []
            )
        else:
            rival_players = []
        series_squads.append(
            {
                "id": rival_id,
                "name": rival_name,
                "squad_size": len(rival_players),
                "total_tsi": sum(int(getattr(player, "tsi", 0) or 0) for player in rival_players),
                "total_wage": sum(int(getattr(player, "salary", 0) or 0) for player in rival_players),
            }
        )
    return series_squads


def _export_series_report(
    chpp: Any,
    local_timezone: ZoneInfo,
    output_path: Path,
    now: datetime,
    season: int,
    week: int,
    team: Any,
    resolved_team_id: int,
    our_players: list[Any],
    translator: Translator | None = None,
) -> Path:
    """Fetch series standings, fixtures, rival squads, and transfers, then write report 03."""
    league_unit_id = int(getattr(getattr(team, "league_level_unit", None), "id", 0) or 0)
    league_details = (
        _safe_call(chpp.xml_league_details, league_level_unit_id=league_unit_id)
        if league_unit_id > 0
        else None
    )
    league_fixtures = (
        _safe_call(chpp.xml_league_fixtures, league_level_unit_id=league_unit_id)
        if league_unit_id > 0
        else None
    )
    transfers_response = _safe_call(chpp.xml_transfers_team, team_id=resolved_team_id)
    series_squads = _build_series_squad_benchmarks(chpp, league_details, resolved_team_id, our_players)
    series_markdown = render_series_markdown(
        now=now,
        season=season,
        week=week,
        team=team,
        league_details=league_details,
        league_fixtures=league_fixtures,
        series_squads=series_squads,
        transfers=transfers_response,
        local_timezone=local_timezone,
        translator=translator,
    )
    series_path = output_path / SERIES_REPORT_FILENAME
    series_path.write_text(series_markdown, encoding="utf-8")
    return series_path


def export_dossiers(
    chpp: Any,
    local_timezone: ZoneInfo,
    now: datetime,
    team: Any,
    resolved_team_id: int,
    output_dir: str | Path = "exports",
    include_series: bool = False,
    translator: Translator | None = None,
    match_cache: dict[tuple[Any, ...], Any] | None = None,
) -> dict[str, Path]:
    """Generate `01_squad_and_training.md`, `02_next_match_scouting.md`, and optionally `03_series_and_strategy.md`."""
    translator = translator or default_translator()
    season, week = hattrick_season_week(now)

    # 1. Fetch core club data (players, training, economy, fixtures).
    players_response = chpp.xml_players(team_id=resolved_team_id, include_match_info=True)
    our_players = list(getattr(getattr(players_response, "team", None), "players", None) or [])
    training_response = chpp.xml_training(team_id=resolved_team_id)
    economy_response = chpp.xml_economy(team_id=resolved_team_id)
    matches_response = chpp.xml_matches(team_id=resolved_team_id)

    # 2. Fetch optional enrichment endpoints (best-effort).
    staff_response = _safe_call(chpp.xml_staff_list, team_id=resolved_team_id)
    arena_response = _safe_call(chpp.xml_arena_details, team_id=resolved_team_id)
    fans_response = _safe_call(chpp.xml_fans, team_id=resolved_team_id)
    youth_team_response, youth_players = _fetch_youth_data(chpp, team)

    # 3. Build recent match snapshots and next-opponent scouting context.
    matches = list(getattr(getattr(matches_response, "team", None), "matches", None) or [])
    _, next_match, _ = partition_matches(matches, local_timezone)
    our_finished = _recent_finished_matches(
        matches, local_timezone, MAX_SCOUTING_MATCHES, reference_time=now
    )
    our_snapshots, last_match_review = _fetch_match_snapshots(
        chpp,
        local_timezone,
        resolved_team_id,
        our_finished,
        translator=translator,
        reference_time=now,
        capture_first_review=True,
        match_cache=match_cache,
    )
    opponent_context = _fetch_opponent_context(
        chpp,
        local_timezone,
        next_match,
        resolved_team_id,
        translator=translator,
        reference_time=now,
        match_cache=match_cache,
    )

    # 4. Render and write Markdown dossiers.
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    squad_markdown = render_squad_markdown(
        now=now,
        season=season,
        week=week,
        team=team,
        players=our_players,
        training=training_response,
        economy=getattr(economy_response, "team", None),
        staff=staff_response,
        arena=arena_response,
        fans=getattr(fans_response, "team", None),
        youth_team=youth_team_response,
        youth_players=youth_players,
        translator=translator,
    )
    scouting_markdown = render_scouting_markdown(
        now=now,
        season=season,
        week=week,
        team=team,
        next_match=next_match,
        opponent_context=opponent_context,
        our_snapshots=our_snapshots,
        local_timezone=local_timezone,
        our_players=our_players,
        translator=translator,
        last_match_review=last_match_review,
    )

    squad_path = output_path / SQUAD_REPORT_FILENAME
    scouting_path = output_path / SCOUTING_REPORT_FILENAME
    squad_path.write_text(squad_markdown, encoding="utf-8")
    scouting_path.write_text(scouting_markdown, encoding="utf-8")

    result: dict[str, Path] = {"squad": squad_path, "scouting": scouting_path}
    if include_series:
        result["series"] = _export_series_report(
            chpp,
            local_timezone,
            output_path,
            now,
            season,
            week,
            team,
            resolved_team_id,
            our_players,
            translator=translator,
        )
    return result
