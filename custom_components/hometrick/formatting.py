"""Hattrick lookup tables, constants, and pure formatting/date helpers."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
import re
from typing import Any
from zoneinfo import ZoneInfo

from .const import (
    CHPP_MATCH_STATUS_FINISHED,
    CHPP_MATCH_STATUS_ONGOING,
    CHPP_MATCH_STATUS_UPCOMING,
    EVENT_TYPE_CARD,
    EVENT_TYPE_GOAL,
    EVENT_TYPE_INFO,
    EVENT_TYPE_INJURY,
)

DEFAULT_TIMEZONE = "Europe/Amsterdam"
SQUAD_REPORT_FILENAME = "01_squad_and_training.md"
SCOUTING_REPORT_FILENAME = "02_next_match_scouting.md"
SERIES_REPORT_FILENAME = "03_series_and_strategy.md"
MAX_SCOUTING_MATCHES = 5
MAX_SCOUTING_MATCH_AGE_DAYS = 180
_MARKDOWN_KV_SEPARATOR = "| :--- | :--- |"

# Hattrick Season 1 Week 1 started Monday 1997-09-22 00:00:00 UTC.
_HATTRICK_EPOCH = datetime(1997, 9, 22, 0, 0, 0, tzinfo=timezone.utc)
DAYS_PER_WEEK = 7
WEEKS_PER_SEASON = 16
DAYS_PER_SEASON = WEEKS_PER_SEASON * DAYS_PER_WEEK
# CHPP encodes sector ratings as 1-indexed quarter-levels (1 = 1.00 very low, 2 = 1.25 low).
SECTOR_SUB_LEVELS = 4
# CHPP injury levels: -1 = healthy, 0 = bruised, >0 = weeks injured.
INJURY_HEALTHY = -1
INJURY_BRUISED = 0
SUSPENSION_CARD_THRESHOLD = 3
# CHPP live event type ID ranges (prefix before '_' in event_key).
_EVENT_GOAL_RANGES = ((100, 189), (285, 289))
_EVENT_CARD_RANGES = ((510, 514),)
_EVENT_INJURY_RANGES = ((90, 97), (401, 426))

SKILL_NAMES: dict[int, str] = {
    0: "non-existent",
    1: "disastrous",
    2: "wretched",
    3: "poor",
    4: "weak",
    5: "inadequate",
    6: "passable",
    7: "solid",
    8: "excellent",
    9: "formidable",
    10: "outstanding",
    11: "brilliant",
    12: "magnificent",
    13: "world class",
    14: "supernatural",
    15: "titanic",
    16: "extra-terrestrial",
    17: "mythical",
    18: "magical",
    19: "utopian",
    20: "divine",
}

FAN_MOOD_NAMES: dict[int, str] = {
    0: "Murderous",
    1: "Furious",
    2: "Angry",
    3: "Irritated",
    4: "Disappointed",
    5: "Calm",
    6: "Content",
    7: "Satisfied",
    8: "Delirious",
    9: "High on life",
    10: "Dancing in the streets",
    11: "Sending love poems",
}

SPECIALTY_NAMES: dict[int, str] = {
    0: "-",
    1: "Technical",
    2: "Quick",
    3: "Powerful",
    4: "Unpredictable",
    5: "Head",
    6: "Resilient",
    8: "Support",
}

TRAINING_TYPE_NAMES: dict[int, str] = {
    2: "Set Pieces",
    3: "Defending",
    4: "Scoring",
    5: "Winger",
    6: "Shooting",
    7: "Short Passes",
    8: "Playmaking",
    9: "Goalkeeping",
    10: "Through Passes",
    11: "Defensive Positions",
    12: "Wing Attacks",
}

TACTIC_TYPE_NAMES: dict[int, str] = {
    0: "Normal",
    1: "Pressing",
    2: "Counter-attacks",
    3: "Attack in the middle",
    4: "Attack on wings",
    7: "Play creatively",
    8: "Long shots",
}

MATCH_TYPE_NAMES: dict[int, str] = {
    1: "League",
    2: "Qualification",
    3: "Cup",
    4: "Friendly (Normal)",
    5: "Friendly (Cup)",
    7: "Masters",
    8: "Intl Friendly (Normal)",
    9: "Intl Friendly (Cup)",
    50: "Tournament",
}

MORALE_NAMES: dict[int, str] = {
    0: "like the Cold War",
    1: "murderous",
    2: "furious",
    3: "irritated",
    4: "composed",
    5: "calm",
    6: "content",
    7: "satisfied",
    8: "delirious",
    9: "walking on clouds",
    10: "paradise on earth!",
}

CONFIDENCE_NAMES: dict[int, str] = {
    0: "non-existent",
    1: "disastrous",
    2: "wretched",
    3: "poor",
    4: "decent",
    5: "strong",
    6: "wonderful",
    7: "slightly exaggerated",
    8: "exaggerated",
    9: "completely exaggerated",
}

ATTITUDE_NAMES: dict[int, str] = {
    -1: "Play it Cool (PIC)",
    0: "Normal",
    1: "Match of the Season (MOTS)",
}

STAFF_TYPE_NAMES: dict[int, str] = {
    1: "Assistant Coach",
    2: "Medic",
    3: "Spokesperson",
    4: "Sports Psychologist",
    5: "Form Coach",
    6: "Financial Director",
    7: "Tactical Assistant",
}

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _attr_int(source: Any, attribute: str, default: int = 0) -> int:
    """Read an attribute from `source` as int, returning `default` when missing or None."""
    value = getattr(source, attribute, None)
    return int(value) if value is not None else default


def _attr_str(source: Any, attribute: str, default: str = "") -> str:
    """Read an attribute from `source` as str, returning `default` when falsy."""
    value = getattr(source, attribute, None)
    return str(value) if value else default


def _safe_call(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Invoke a CHPP endpoint, returning None if it raises."""
    try:
        return func(*args, **kwargs)
    except Exception:
        return None


def hattrick_season_week(timestamp: datetime) -> tuple[int, int]:
    """Compute Hattrick (season, week 1..16) from a datetime."""
    utc_timestamp = (
        timestamp.astimezone(timezone.utc)
        if timestamp.tzinfo
        else timestamp.replace(tzinfo=timezone.utc)
    )
    days = int((utc_timestamp - _HATTRICK_EPOCH).total_seconds() // 86400)
    if days < 0:
        return 1, 1
    return (days // DAYS_PER_SEASON) + 1, ((days % DAYS_PER_SEASON) // DAYS_PER_WEEK) + 1


def format_skill(level: int | None, translator: Any | None = None) -> str:
    """Format a numeric Hattrick skill level with its localised label."""
    if level is None:
        return "-"
    skills = translator.skill_levels if translator is not None else SKILL_NAMES
    fallback = translator.t("level_fallback", level=level) if translator is not None else f"level {level}"
    name = skills.get(level, fallback)
    return f"{level} ({name})"


def sector_rating_decimal(raw: int | None) -> float:
    """Convert raw CHPP quarter-level sector rating to decimal (e.g. 1 -> 1.00)."""
    if not raw or raw <= 0:
        return 0.0
    return (raw - 1) / float(SECTOR_SUB_LEVELS) + 1.0


def format_sector_rating(raw: int | None, translator: Any | None = None) -> str:
    """Format raw CHPP sector rating as decimal plus localised level/sub-level label."""
    if not raw or raw <= 0:
        return "-"
    level = (raw - 1) // SECTOR_SUB_LEVELS + 1
    sub_level_index = (raw - 1) % SECTOR_SUB_LEVELS
    skills = translator.skill_levels if translator is not None else SKILL_NAMES
    sub_names = (
        translator.skill_sub_levels
        if translator is not None
        else ("very low", "low", "high", "very high")
    )
    return f"{sector_rating_decimal(raw):.2f} ({skills.get(level, str(level))} {sub_names[sub_level_index]})"


def _in_ranges(code: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    """Return True if `code` falls within any inclusive `(lower, upper)` pair."""
    return any(lower <= code <= upper for lower, upper in ranges)


def classify_event_type(event_key: int | str | None) -> str:
    """Classify a Hattrick live event type ID into GOAL, CARD, INJURY, or INFO."""
    if event_key is None:
        return EVENT_TYPE_INFO
    try:
        # CHPP event keys use '<type_id>_<variant>' format.
        code = int(str(event_key).split("_")[0])
    except ValueError:
        return EVENT_TYPE_INFO
    if _in_ranges(code, _EVENT_GOAL_RANGES):
        return EVENT_TYPE_GOAL
    if _in_ranges(code, _EVENT_CARD_RANGES):
        return EVENT_TYPE_CARD
    if _in_ranges(code, _EVENT_INJURY_RANGES):
        return EVENT_TYPE_INJURY
    return EVENT_TYPE_INFO


def _strip_html(text: str | None) -> str:
    """Remove HTML tags and collapse consecutive whitespace."""
    if not text:
        return ""
    return re.sub(r"\s+", " ", _HTML_TAG_RE.sub("", text)).strip()


def _to_datetime(value: Any, local_timezone: ZoneInfo) -> datetime | None:
    """Convert pychpp HTDatetime, datetime, or ISO/Hattrick string to tz-aware datetime."""
    if value is None:
        return None
    if hasattr(value, "datetime"):
        value = value.datetime
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=local_timezone)
        return value.astimezone(local_timezone)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                return None
        return (
            parsed.replace(tzinfo=local_timezone)
            if parsed.tzinfo is None
            else parsed.astimezone(local_timezone)
        )
    return None


def _select_team(team_details: Any, team_id: int | None) -> Any:
    """Select the matching team ID, primary club, or first team from team details."""
    teams = getattr(team_details, "teams", None) or []
    if not teams:
        raise ValueError("No teams returned by CHPP teamdetails")
    if team_id:
        for team in teams:
            if int(getattr(team, "id", 0)) == team_id:
                return team
    for team in teams:
        if getattr(team, "is_primary_club", False):
            return team
    return teams[0]


def _translate_or_default(translator: Any | None, key: str, default: str, **kwargs: Any) -> str:
    """Translate `key` using `translator` when available, otherwise return `default`."""
    return translator.t(key, **kwargs) if translator is not None else default


def _format_health_and_cards(
    injury_level: int | None, cards: int | None, translator: Any | None = None
) -> str:
    """Format injury status and yellow/red card suspension state into one summary."""
    parts: list[str] = []
    effective_injury_level = INJURY_HEALTHY if injury_level is None else injury_level
    if effective_injury_level == INJURY_BRUISED:
        parts.append(_translate_or_default(translator, "health_bruised", "Bruised"))
    elif effective_injury_level > INJURY_BRUISED:
        parts.append(
            _translate_or_default(
                translator,
                "health_injured",
                f"Injured +{effective_injury_level}w",
                weeks=effective_injury_level,
            )
        )
    else:
        parts.append(_translate_or_default(translator, "health_healthy", "Healthy"))

    card_count = cards or 0
    if card_count >= SUSPENSION_CARD_THRESHOLD:
        parts.append(_translate_or_default(translator, "health_suspended", "Suspended (Red/3Y)"))
    elif card_count > 0:
        parts.append(_translate_or_default(translator, "health_yellow_cards", f"{card_count}Y", count=card_count))
    return ", ".join(parts)


def partition_matches(
    matches: list[Any], local_timezone: ZoneInfo
) -> tuple[Any | None, Any | None, Any | None]:
    """Partition matches into (ongoing_match, next_upcoming_match, last_finished_match)."""
    ongoing: Any | None = None
    upcoming: list[tuple[datetime, Any]] = []
    finished: list[tuple[datetime, Any]] = []

    for match in matches:
        status = str(getattr(match, "status", "") or "").strip().upper()
        kickoff = _to_datetime(getattr(match, "date", None), local_timezone)
        if status == CHPP_MATCH_STATUS_ONGOING:
            ongoing = match
        elif status == CHPP_MATCH_STATUS_UPCOMING and kickoff is not None:
            upcoming.append((kickoff, match))
        elif status == CHPP_MATCH_STATUS_FINISHED and kickoff is not None:
            finished.append((kickoff, match))

    upcoming.sort(key=lambda pair: pair[0])
    finished.sort(key=lambda pair: pair[0], reverse=True)

    next_match = upcoming[0][1] if upcoming else None
    last_finished = finished[0][1] if finished else None
    return ongoing, next_match, last_finished
