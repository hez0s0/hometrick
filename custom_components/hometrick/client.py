"""Shared Hattrick CHPP client and Home Assistant state builder.

This module intentionally has zero Home Assistant imports so it can be imported
both by the HACS custom integration and by standalone CLI scripts.

xml_live gating & live fast-path inside fetch_status():
    cached active/pre-match fixture (and include_live != False)?
            |--(yes)--> poll ONLY xml_live (reuse cached club data; fallback >15m past kickoff)
            |--(no)---> full fetch (team, league, economy, training, matches):
                            include_live explicit? --(yes)--> use caller flag
                                    | (no)
                                    v
                            ongoing match OR next match <= PRE_MATCH_WINDOW_HOURS?
                                    |--(yes)--> poll xml_live & cache active match
                                    |--(no)---> skip xml_live -> LIVE | SCHEDULED | FINISHED | IDLE
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from pychpp import CHPP
import requests
from requests.adapters import HTTPAdapter
from requests.auth import AuthBase
from urllib3.util.retry import Retry

from .auth import build_proxy_headers, default_proxy_url, exchange_pin, get_auth_url
from .const import (
    CHPP_LIVE_ACTION_VIEW_ALL,
    HEADER_CHPP_TOKEN,
    HEADER_CHPP_TOKEN_SECRET,
    PRE_MATCH_WINDOW_HOURS,
    PROXY_ROUTE_CHPP,
    STATE_FINISHED,
    STATE_IDLE,
    STATE_LIVE,
    STATE_SCHEDULED,
)
from .formatting import (
    DEFAULT_TIMEZONE,
    FAN_MOOD_NAMES,
    MAX_SCOUTING_MATCHES,
    SCOUTING_REPORT_FILENAME,
    SERIES_REPORT_FILENAME,
    SQUAD_REPORT_FILENAME,
    _select_team,
    _strip_html,
    _to_datetime,
    classify_event_type,
    format_sector_rating,
    format_skill,
    hattrick_season_week,
    partition_matches,
    sector_rating_decimal,
)
from .i18n import Translator, build_translator
from .reports.fetch import export_dossiers

__all__ = [
    "DEFAULT_TIMEZONE",
    "MAX_SCOUTING_MATCHES",
    "SCOUTING_REPORT_FILENAME",
    "SERIES_REPORT_FILENAME",
    "SQUAD_REPORT_FILENAME",
    "HattrickClient",
    "ProxyCHPP",
    "classify_event_type",
    "default_proxy_url",
    "exchange_pin",
    "format_sector_rating",
    "format_skill",
    "get_auth_url",
    "hattrick_season_week",
    "sector_rating_decimal",
]


_FINISHED_MATCH_PART = 5
_REGULATION_MINUTES = 90
_PRE_MATCH_FALLBACK_GRACE = timedelta(minutes=15)


def _safe_int(value: Any) -> int | None:
    """Convert an int-like CHPP value to int, returning None for mocks or blanks."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _convert_currency(amount: int, rate: float) -> int:
    """Convert raw CHPP currency units to EUR using the user's exchange rate."""
    return round(amount / rate) if rate > 0 else amount


class _ProxyClientAuth(AuthBase):
    """Attach fresh per-request HomeTrick client and HMAC headers to proxy requests."""

    def __call__(self, request: requests.PreparedRequest) -> requests.PreparedRequest:
        """Sign the outgoing proxy request path and method with a current timestamp."""
        path = urlparse(request.url or "").path or PROXY_ROUTE_CHPP
        request.headers.update(build_proxy_headers(request.method or "GET", path))
        return request


class ProxyCHPP(CHPP):
    """CHPP subclass that routes XML requests through the stateless OAuth signing proxy."""

    def __init__(
        self,
        proxy_url: str,
        access_token_key: str,
        access_token_secret: str,
    ) -> None:
        """Initialise a proxy-backed CHPP client using only user access tokens."""
        super().__init__(
            consumer_key="",
            consumer_secret="",
            access_token_key=access_token_key,
            access_token_secret=access_token_secret,
        )
        self.proxy_url = proxy_url.strip().rstrip("/")
        self.base_url = f"{self.proxy_url}{PROXY_ROUTE_CHPP}"

    def open_session(self) -> None:
        """Open a plain HTTP session sending user OAuth tokens via proxy headers."""
        session = requests.Session()
        session.headers.update(
            {
                HEADER_CHPP_TOKEN: self.access_token_key or "",
                HEADER_CHPP_TOKEN_SECRET: self.access_token_secret or "",
            }
        )
        session.auth = _ProxyClientAuth()
        retry_strategy = Retry(total=5, redirect=5, backoff_factor=0.5)
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        self.session = session


class HattrickClient:
    """High-level CHPP wrapper shared by Home Assistant and the standalone CLI.

    Responsibilities:
    - Own the CHPP session, timezone normalisation, and Translator cache.
    - Build the `sensor.hometrick_status` payload with `xml_live` rate-limit gating.
    - Delegate Markdown dossier exports to `reports.fetch.export_dossiers`.
    - Remain Home Assistant-free so CLI scripts and tests run standalone.
    """

    def __init__(
        self,
        consumer_key: str = "",
        consumer_secret: str = "",
        access_token: str = "",
        access_token_secret: str = "",
        team_id: int | None = None,
        timezone_name: str = DEFAULT_TIMEZONE,
        chpp_client: Any | None = None,
        now_fn: Callable[[], datetime] | None = None,
        language: str | None = None,
        proxy_url: str = "",
    ) -> None:
        """Initialise the CHPP client, timezone, and translator cache."""
        self.team_id = team_id or None
        self.language = language
        self.timezone = ZoneInfo(timezone_name)
        self._now_fn = now_fn or (lambda: datetime.now(self.timezone))
        self._translator_cache: dict[tuple[str, int | None], Translator] = {}
        self._match_cache: dict[tuple[Any, ...], Any] = {}
        self._last_status: dict[str, Any] | None = None
        self._active_live_match: Any | None = None
        self._active_match_kickoff: datetime | None = None
        clean_proxy = proxy_url.strip().rstrip("/")
        if chpp_client is not None:
            self.chpp = chpp_client
        elif clean_proxy:
            if not (access_token and access_token_secret):
                raise ValueError("Proxy mode requires access_token and access_token_secret")
            self.chpp = ProxyCHPP(
                proxy_url=clean_proxy,
                access_token_key=access_token,
                access_token_secret=access_token_secret,
            )
        else:
            if not (consumer_key and consumer_secret and access_token and access_token_secret):
                raise ValueError(
                    "All four CHPP OAuth credentials or proxy_url with access tokens are required"
                )
            self.chpp = CHPP(
                consumer_key=consumer_key,
                consumer_secret=consumer_secret,
                access_token_key=access_token,
                access_token_secret=access_token_secret,
            )

    def _now(self) -> datetime:
        """Return the current time normalised to the client timezone."""
        now = self._now_fn()
        return (
            now.replace(tzinfo=self.timezone)
            if now.tzinfo is None
            else now.astimezone(self.timezone)
        )

    def _resolve_team(self, team_id: int | None = None) -> tuple[Any, Any]:
        """Fetch team details XML and select the target or primary team."""
        target_id = team_id or self.team_id
        team_details = (
            self.chpp.xml_team_details(team_id=target_id)
            if target_id
            else self.chpp.xml_team_details()
        )
        return team_details, _select_team(team_details, target_id)

    def _get_translator(self, team_details: Any, language: str | None = None) -> Translator:
        """Resolve and cache a Translator for the requested or user CHPP language."""
        user_language = getattr(getattr(team_details, "user", None), "language", None)
        return build_translator(
            self.chpp,
            explicit_lang=language or self.language,
            user_language=user_language,
            cache=self._translator_cache,
        )

    def _extract_economy_summary(
        self, team_details: Any, resolved_team_id: int, translator: Translator | None = None
    ) -> tuple[int, int | None, int | None, str]:
        """Fetch economy, convert raw cash metrics to EUR, and resolve fan mood."""
        economy = self.chpp.xml_economy(team_id=resolved_team_id)
        economy_team = getattr(economy, "team", None)
        currency = getattr(getattr(team_details, "user", None), "currency", None)
        rate = float(getattr(currency, "rate", 1.0) or 1.0)

        raw_cash = _safe_int(getattr(economy_team, "cash", None)) or 0
        raw_expected = _safe_int(getattr(economy_team, "expected_cash", None))
        raw_income = _safe_int(getattr(economy_team, "income_sum", None))
        raw_costs = _safe_int(getattr(economy_team, "costs_sum", None))

        cash_eur = _convert_currency(raw_cash, rate)
        expected_cash_eur = (
            _convert_currency(raw_expected, rate) if raw_expected is not None else None
        )
        weekly_net_eur = (
            _convert_currency(raw_income - raw_costs, rate)
            if raw_income is not None and raw_costs is not None
            else None
        )

        supporters_popularity = _safe_int(getattr(economy_team, "supporters_popularity", None))
        fan_mood_map = translator.fan_mood if translator is not None else FAN_MOOD_NAMES
        unknown_label = translator.t("unknown") if translator is not None else "Unknown"
        fan_mood = (
            fan_mood_map.get(supporters_popularity, str(supporters_popularity))
            if supporters_popularity is not None
            else unknown_label
        )
        return cash_eur, expected_cash_eur, weekly_net_eur, fan_mood

    def _fetch_training_summary(
        self, resolved_team_id: int, translator: Translator
    ) -> tuple[dict[str, Any] | None, str | None, str | None]:
        """Fetch training settings, team spirit, and confidence safely."""
        try:
            training = self.chpp.xml_training(team_id=resolved_team_id)
        except Exception:
            # Degrade gracefully so status still renders if xml_training fails.
            return None, None, None

        training_type_id = _safe_int(getattr(training, "training_type", None))
        training_level = _safe_int(getattr(training, "training_level", None))
        stamina_part = _safe_int(getattr(training, "stamina_training_part", None))
        training_payload = (
            {
                "type_id": training_type_id,
                "type": translator.training_types.get(training_type_id, str(training_type_id)),
                "intensity": training_level,
                "stamina_part": stamina_part,
            }
            if training_type_id is not None
            else None
        )

        unknown_label = translator.t("unknown_lower")
        morale_id = _safe_int(getattr(training, "morale", None))
        team_spirit = (
            f"{morale_id} ({translator.morale.get(morale_id, unknown_label)})"
            if morale_id is not None
            else None
        )
        confidence_id = _safe_int(getattr(training, "self_confidence", None))
        confidence = (
            f"{confidence_id} ({translator.confidence.get(confidence_id, unknown_label)})"
            if confidence_id is not None
            else None
        )
        return training_payload, team_spirit, confidence

    def _resolve_status_and_live(
        self,
        ongoing_match: Any | None,
        next_match: Any | None,
        last_finished: Any | None,
        next_match_payload: dict[str, Any] | None,
        include_live: bool | None,
    ) -> tuple[str, dict[str, Any]]:
        """Derive sensor state and poll `xml_live` only when a match is active or imminent."""
        should_poll_live = include_live
        if should_poll_live is None:
            # Guard xml_live to active or pre-match window to respect CHPP rate limits.
            should_poll_live = ongoing_match is not None or (
                next_match_payload is not None
                and next_match_payload["hours_until"] <= PRE_MATCH_WINDOW_HOURS
            )

        active_match = ongoing_match or next_match
        live_payload = self._empty_live_payload(active_match)

        if should_poll_live and active_match is not None:
            live_payload, live_active, live_finished = self._fetch_live_payload(active_match)
            # State precedence: LIVE > FINISHED > SCHEDULED > IDLE.
            if live_active:
                return STATE_LIVE, live_payload
            if live_finished:
                return STATE_FINISHED, live_payload
            return (STATE_SCHEDULED if next_match is not None else STATE_IDLE), live_payload

        if ongoing_match is not None:
            return STATE_LIVE, live_payload
        if next_match is not None:
            return STATE_SCHEDULED, live_payload
        if last_finished is not None:
            return STATE_FINISHED, live_payload
        return STATE_IDLE, live_payload

    def _resolve_fast_path_state(
        self, live_active: bool, live_finished: bool, now: datetime
    ) -> str | None:
        """Return next state for a live fast-path poll, or None to fall back to full fetch."""
        if live_active:
            return STATE_LIVE
        if live_finished:
            self._active_live_match = None
            self._active_match_kickoff = None
            return STATE_FINISHED
        # Fall back to full refresh if kickoff passed without live data (e.g. walkover).
        if (
            self._active_match_kickoff is not None
            and now > self._active_match_kickoff + _PRE_MATCH_FALLBACK_GRACE
        ):
            self._active_live_match = None
            self._active_match_kickoff = None
            return None
        return (
            STATE_SCHEDULED
            if self._last_status and self._last_status.get("next_match")
            else STATE_IDLE
        )

    def _try_live_fast_path(
        self,
        team_id: int | None,
        include_live: bool | None,
        now: datetime,
    ) -> dict[str, Any] | None:
        """Poll only `xml_live` during an active/pre-match window, reusing cached club data."""
        if include_live is False or self._last_status is None or self._active_live_match is None:
            return None
        requested_team_id = team_id or self.team_id
        if requested_team_id and requested_team_id != self._last_status.get("team_id"):
            return None

        live_payload, live_active, live_finished = self._fetch_live_payload(
            self._active_live_match
        )
        next_state = self._resolve_fast_path_state(live_active, live_finished, now)
        if next_state is None:
            return None

        updated = dict(self._last_status)
        if updated.get("next_match") and self._active_match_kickoff is not None:
            next_match = dict(updated["next_match"])
            next_match["hours_until"] = round(
                (self._active_match_kickoff - now).total_seconds() / 3600.0, 1
            )
            updated["next_match"] = next_match
        updated["state"] = next_state
        updated["live"] = live_payload
        updated["last_updated"] = now.isoformat(timespec="seconds")
        self._last_status = updated
        return updated

    def _update_live_cache(
        self,
        status: dict[str, Any],
        ongoing_match: Any | None,
        next_match: Any | None,
        next_match_payload: dict[str, Any] | None,
        include_live: bool | None,
    ) -> None:
        """Cache status and active match so subsequent 60s polls hit only `xml_live`."""
        self._last_status = status
        imminent = (
            next_match_payload is not None
            and next_match_payload["hours_until"] <= PRE_MATCH_WINDOW_HOURS
        )
        active_match = ongoing_match or (next_match if imminent else None)
        if include_live is not False and active_match is not None and status["state"] != STATE_FINISHED:
            self._active_live_match = active_match
            self._active_match_kickoff = _to_datetime(
                getattr(active_match, "date", None), self.timezone
            )
        else:
            self._active_live_match = None
            self._active_match_kickoff = None

    def fetch_status(
        self,
        team_id: int | None = None,
        include_live: bool | None = None,
    ) -> dict[str, Any]:
        """Fetch consolidated status matching the `sensor.hometrick_status` contract."""
        now = self._now()
        fast_status = self._try_live_fast_path(team_id, include_live, now)
        if fast_status is not None:
            return fast_status

        # 1. Resolve team and league standings.
        team_details, team = self._resolve_team(team_id)
        resolved_team_id = int(team.id)
        team_name = str(getattr(team, "name", ""))

        league_unit = getattr(team, "league_level_unit", None)
        series_name = str(getattr(league_unit, "name", "") or "")
        league_position, league_table = self._fetch_league_summary(
            getattr(league_unit, "id", None), resolved_team_id
        )
        # 2. Localise and fetch club economy and training state.
        translator = self._get_translator(team_details)
        cash_eur, expected_cash_eur, weekly_net_eur, fan_mood = self._extract_economy_summary(
            team_details, resolved_team_id, translator=translator
        )
        training, team_spirit, confidence = self._fetch_training_summary(
            resolved_team_id, translator
        )

        # 3. Partition fixtures and conditionally poll xml_live.
        matches_response = self.chpp.xml_matches(team_id=resolved_team_id)
        matches = list(getattr(getattr(matches_response, "team", None), "matches", None) or [])
        ongoing_match, next_match, last_finished = partition_matches(matches, self.timezone)
        next_match_payload = self._build_next_match_payload(next_match, resolved_team_id, now)
        state, live_payload = self._resolve_status_and_live(
            ongoing_match, next_match, last_finished, next_match_payload, include_live
        )

        status = {
            "state": state,
            "team_name": team_name,
            "team_id": resolved_team_id,
            "league_position": league_position,
            "series_name": series_name,
            "cash_eur": cash_eur,
            "expected_cash_eur": expected_cash_eur,
            "weekly_net_eur": weekly_net_eur,
            "fan_mood": fan_mood,
            "team_spirit": team_spirit,
            "confidence": confidence,
            "training": training,
            "league_table": league_table,
            "next_match": next_match_payload,
            "live": live_payload,
            "last_updated": now.isoformat(timespec="seconds"),
        }
        self._update_live_cache(
            status, ongoing_match, next_match, next_match_payload, include_live
        )
        return status

    def _fetch_league_summary(
        self, league_unit_id: int | None, team_id: int
    ) -> tuple[int | None, list[dict[str, Any]]]:
        """Fetch league position and sorted standings table from `xml_league_details`."""
        if not league_unit_id:
            return None, []
        try:
            details = self.chpp.xml_league_details(league_level_unit_id=league_unit_id)
        except Exception:
            # League table is optional for sensor state.
            return None, []
        league_position: int | None = None
        standings: list[dict[str, Any]] = []
        for item in getattr(details, "teams", None) or []:
            item_id = _safe_int(getattr(item, "id", None)) or 0
            position = _safe_int(getattr(item, "position", None))
            if item_id == team_id and position is not None:
                league_position = position
            standings.append(
                {
                    "position": position,
                    "team_id": item_id,
                    "name": str(getattr(item, "name", "") or ""),
                    "matches_played": _safe_int(getattr(item, "matches_played", None)) or 0,
                    "points": _safe_int(getattr(item, "points", None)) or 0,
                    "goals_for": _safe_int(getattr(item, "goals_for", None)) or 0,
                    "goals_against": _safe_int(getattr(item, "goals_against", None)) or 0,
                }
            )
        standings.sort(key=lambda row: row["position"] if row["position"] is not None else 999)
        return league_position, standings

    def _build_next_match_payload(
        self, match: Any | None, team_id: int, now: datetime
    ) -> dict[str, Any] | None:
        """Build the `next_match` attribute dictionary with kickoff countdown."""
        if match is None:
            return None
        kickoff = _to_datetime(getattr(match, "date", None), self.timezone)
        home_team = getattr(match, "home_team", None)
        away_team = getattr(match, "away_team", None)
        is_home = int(getattr(home_team, "id", 0)) == team_id
        opponent_name = str(getattr(away_team if is_home else home_team, "name", "") or "")
        hours_until = round((kickoff - now).total_seconds() / 3600.0, 1) if kickoff else 0.0
        return {
            "match_id": int(getattr(match, "id", 0)),
            "kickoff": kickoff.isoformat(timespec="seconds") if kickoff else "",
            "kickoff_label": kickoff.strftime("%a %H:%M") if kickoff else "",
            "opponent_name": opponent_name,
            "is_home": is_home,
            "lineup_set": bool(getattr(match, "orders_given", False)),
            "hours_until": hours_until,
        }

    def _empty_live_payload(self, match: Any | None) -> dict[str, Any]:
        """Build a default non-live match payload seeded from match metadata."""
        home_name = str(getattr(getattr(match, "home_team", None), "name", "") or "") if match else ""
        away_name = str(getattr(getattr(match, "away_team", None), "name", "") or "") if match else ""
        return {
            "is_live": False,
            "match_id": int(getattr(match, "id", 0)) if match else 0,
            "minute": 0,
            "next_event_minute": None,
            "home_team": home_name,
            "away_team": away_name,
            "home_goals": int(getattr(match, "home_goals", 0) or 0) if match else 0,
            "away_goals": int(getattr(match, "away_goals", 0) or 0) if match else 0,
            "last_event_id": 0,
            "last_event_type": "",
            "last_event_text": "",
            "events": [],
        }

    @staticmethod
    def _select_live_match(live_matches: list[Any], match_id: int) -> Any | None:
        """Select the live match matching `match_id`, or fall back to the first entry."""
        for match in live_matches:
            if int(getattr(match, "id", 0)) == match_id:
                return match
        return live_matches[0] if live_matches else None

    @staticmethod
    def _normalise_live_events(raw_events: list[Any]) -> list[dict[str, Any]]:
        """Normalise raw CHPP live events and sort them by ascending event ID."""
        events = [
            {
                "id": int(getattr(event, "index", 0) or 0),
                "minute": int(getattr(event, "minute", 0) or 0),
                "type": classify_event_type(getattr(event, "key", None)),
                "text": _strip_html(getattr(event, "text", "")),
            }
            for event in raw_events
        ]
        events.sort(key=lambda event: event["id"])
        return events

    @staticmethod
    def _is_live_match_finished(live_match: Any, raw_events: list[Any]) -> bool:
        """Detect match completion from `next_event_minute` or final-whistle event markers."""
        next_event_minute = getattr(live_match, "next_event_minute", None)
        if next_event_minute is not None and int(next_event_minute) >= 0:
            return False
        # Hattrick omits next_event_minute or sets match_part >= 5 once finished.
        return any(
            int(getattr(event, "match_part", 0) or 0) >= _FINISHED_MATCH_PART
            or int(getattr(event, "minute", 0) or 0) >= _REGULATION_MINUTES
            for event in raw_events
        )

    @staticmethod
    def _resolve_next_event_minute(live_match: Any, is_live: bool) -> int | None:
        """Return the next scheduled live event minute when the match is live."""
        if not is_live:
            return None
        next_minute = _safe_int(getattr(live_match, "next_event_minute", None))
        return next_minute if (next_minute is not None and next_minute >= 0) else None

    def _fetch_live_payload(self, match: Any) -> tuple[dict[str, Any], bool, bool]:
        """Poll CHPP `file=live` for an active match and normalise events."""
        match_id = int(getattr(match, "id", 0))
        payload = self._empty_live_payload(match)
        live_response = self.chpp.xml_live(
            action_type=CHPP_LIVE_ACTION_VIEW_ALL,
            match_id=match_id,
            use_live_events_and_texts=True,
        )
        live_match = self._select_live_match(
            list(getattr(live_response, "matches", None) or []), match_id
        )
        if live_match is None:
            return payload, False, False

        raw_events = list(getattr(live_match, "events", None) or [])
        events = self._normalise_live_events(raw_events)
        last_event = events[-1] if events else None
        is_finished = self._is_live_match_finished(live_match, raw_events)
        is_live = not is_finished

        payload.update(
            {
                "is_live": is_live,
                "match_id": int(getattr(live_match, "id", match_id)),
                "minute": last_event["minute"] if last_event else 0,
                "next_event_minute": self._resolve_next_event_minute(live_match, is_live),
                "home_team": str(getattr(getattr(live_match, "home_team", None), "name", payload["home_team"]) or ""),
                "away_team": str(getattr(getattr(live_match, "away_team", None), "name", payload["away_team"]) or ""),
                "home_goals": int(getattr(live_match, "home_goals", 0) or 0),
                "away_goals": int(getattr(live_match, "away_goals", 0) or 0),
                "last_event_id": last_event["id"] if last_event else 0,
                "last_event_type": last_event["type"] if last_event else "",
                "last_event_text": last_event["text"] if last_event else "",
                "events": events,
            }
        )
        return payload, is_live, is_finished

    def export_markdown(
        self,
        output_dir: str | Path = "exports",
        team_id: int | None = None,
        include_series: bool = False,
        language: str | None = None,
    ) -> dict[str, Path]:
        """Generate `01_squad_and_training.md`, `02_next_match_scouting.md`, and optionally `03_series_and_strategy.md`."""
        now = self._now()
        team_details, team = self._resolve_team(team_id)
        translator = self._get_translator(team_details, language=language)
        return export_dossiers(
            chpp=self.chpp,
            local_timezone=self.timezone,
            now=now,
            team=team,
            resolved_team_id=int(team.id),
            output_dir=output_dir,
            include_series=include_series,
            translator=translator,
            match_cache=self._match_cache,
        )
