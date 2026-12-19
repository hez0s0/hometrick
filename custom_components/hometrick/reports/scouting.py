"""Markdown renderer for 02_next_match_scouting.md."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ..formatting import (
    _MARKDOWN_KV_SEPARATOR,
    _attr_int,
    _attr_str,
    _to_datetime,
    format_sector_rating,
    sector_rating_decimal,
)
from ..i18n import Translator, default_translator

# Pair mirrored flanks (our right defence vs opponent left attack, etc.) for head-to-head delta.
_SECTOR_MATCHUPS: tuple[tuple[str, str, str], ...] = (
    ("sector_midfield", "midfield", "midfield"),
    ("sector_right_def", "right_def", "left_att"),
    ("sector_mid_def", "mid_def", "mid_att"),
    ("sector_left_def", "left_def", "right_att"),
    ("sector_right_att", "right_att", "left_def"),
    ("sector_mid_att", "mid_att", "mid_def"),
    ("sector_left_att", "left_att", "right_def"),
)


def _format_opponent_coach(opponent_team: Any, translator: Translator) -> str:
    """Format opponent coach summary, falling back to power rating and unbeaten streak."""
    if opponent_team is None:
        return "-"
    opponent_trainer = getattr(opponent_team, "trainer", None)
    if opponent_trainer and getattr(opponent_trainer, "skill_level", None) is not None:
        return translator.t(
            "opp_coach_fmt",
            name=getattr(opponent_trainer, "name", "-"),
            skill=getattr(opponent_trainer, "skill_level", "-"),
            lead=getattr(opponent_trainer, "leadership", "-"),
        )
    opponent_power = getattr(getattr(opponent_team, "power_rating", None), "value", None)
    if opponent_power is not None:
        unbeaten_streak = getattr(opponent_team, "number_of_undefeated", None)
        unbeaten_text = unbeaten_streak if unbeaten_streak is not None else "-"
        return translator.t("opp_power_fmt", power=opponent_power, unbeaten=unbeaten_text)
    return "-"


def _format_match_result(goals_for: int, goals_against: int, translator: Translator) -> str:
    """Format match score prefixed with localised win/draw/loss marker."""
    if goals_for > goals_against:
        outcome = translator.t("res_w")
    elif goals_for < goals_against:
        outcome = translator.t("res_l")
    else:
        outcome = translator.t("res_d")
    return f"{outcome} {goals_for}-{goals_against}"


def _render_match_orders_section(
    match_orders: Any, our_players: list[Any] | None, translator: Translator
) -> list[str]:
    """Render the submitted match orders Markdown table when available."""
    if match_orders is None or getattr(match_orders, "available", True) is False:
        return []
    attitude_code = _attr_int(match_orders, "attitude")
    tactic_code = _attr_int(match_orders, "tactic_type")
    player_map = {
        _attr_int(player, "id"): f"{getattr(player, 'first_name', '')} {getattr(player, 'last_name', '')}".strip()
        for player in (our_players or ())
    }
    lineup = getattr(match_orders, "lineup", None)
    positions = list(getattr(lineup, "positions", None) or ())
    set_pieces_player_id = _attr_int(getattr(lineup, "set_pieces", None), "id")
    captain_player_id = _attr_int(getattr(lineup, "captain", None), "id")
    conditional_orders = list(getattr(match_orders, "player_orders", None) or ())
    set_pieces_label = player_map.get(
        set_pieces_player_id, str(set_pieces_player_id) if set_pieces_player_id else "-"
    )
    captain_label = player_map.get(
        captain_player_id, str(captain_player_id) if captain_player_id else "-"
    )
    return [
        f"### {translator.t('sec_match_orders')}",
        "",
        f"| {translator.t('col_setting')} | {translator.t('col_value')} |",
        _MARKDOWN_KV_SEPARATOR,
        f"| **{translator.t('label_attitude')}** | {translator.attitude.get(attitude_code, str(attitude_code))} |",
        f"| **{translator.t('label_tactic')}** | {translator.tactic_types.get(tactic_code, str(tactic_code))} |",
        f"| **{translator.t('label_starters_assigned')}** | {len(positions)} |",
        f"| **{translator.t('label_sp_captain')}** | {set_pieces_label} / {captain_label} |",
        f"| **{translator.t('label_conditional_orders')}** | {len(conditional_orders)} |",
        "",
    ]


def _render_sector_comparison(
    our_snapshots: list[dict[str, Any]], opponent_snapshots: list[dict[str, Any]], translator: Translator
) -> list[str]:
    """Render head-to-head mirrored sector rating averages and deltas."""
    def _average(snapshots: list[dict[str, Any]], sector_key: str) -> int:
        return round(sum(snapshot["ratings"][sector_key] for snapshot in snapshots) / len(snapshots)) if snapshots else 0

    def _latest(snapshots: list[dict[str, Any]], sector_key: str) -> int:
        return snapshots[0]["ratings"][sector_key] if snapshots else 0

    def _delta(ours: int, theirs: int) -> str:
        if not ours or not theirs:
            return "-"
        return f"{sector_rating_decimal(ours) - sector_rating_decimal(theirs):+.2f} ({ours - theirs:+d})"

    lines = [
        f"## {translator.t('scouting_sec_2')}",
        "",
        f"| {translator.t('col_sector')} | {translator.t('col_our_latest')} | {translator.t('col_our_avg')} | {translator.t('col_opp_latest')} | {translator.t('col_opp_avg')} | {translator.t('col_avg_delta')} |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for label_key, our_sector, opponent_sector in _SECTOR_MATCHUPS:
        our_average = _average(our_snapshots, our_sector)
        opponent_average = _average(opponent_snapshots, opponent_sector)
        lines.append(
            f"| {translator.t(label_key)} | {format_sector_rating(_latest(our_snapshots, our_sector), translator)} | "
            f"{format_sector_rating(our_average, translator)} | {format_sector_rating(_latest(opponent_snapshots, opponent_sector), translator)} | "
            f"{format_sector_rating(opponent_average, translator)} | {_delta(our_average, opponent_average)} |"
        )
    return lines


def _render_match_table(title: str, snapshots: list[dict[str, Any]], translator: Translator) -> list[str]:
    """Render a recent-matches Markdown table with tactics and sector ratings."""
    cols = " | ".join(
        translator.t(column_key)
        for column_key in (
            "col_match_id",
            "col_date",
            "col_comp",
            "col_venue",
            "col_opponent",
            "col_result",
            "col_form_short",
            "col_tactic",
            "col_sp_taker",
            "col_midfield_short",
            "col_rdef",
            "col_cdef",
            "col_ldef",
            "col_ratt",
            "col_catt",
            "col_latt",
        )
    )
    lines = [
        "",
        f"## {title}",
        "",
        f"| {cols} |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for snapshot in snapshots:
        ratings = snapshot["ratings"]
        cells = [
            str(snapshot["match_id"]),
            snapshot["date"],
            snapshot["competition"],
            snapshot["venue"],
            snapshot["opponent"],
            _format_match_result(snapshot["goals_for"], snapshot["goals_against"], translator),
            snapshot["formation"],
            snapshot["tactic"],
            snapshot["set_pieces_taker"],
            format_sector_rating(ratings["midfield"], translator),
            format_sector_rating(ratings["right_def"], translator),
            format_sector_rating(ratings["mid_def"], translator),
            format_sector_rating(ratings["left_def"], translator),
            format_sector_rating(ratings["right_att"], translator),
            format_sector_rating(ratings["mid_att"], translator),
            format_sector_rating(ratings["left_att"], translator),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _fixture_overview_fields(
    next_match: Any | None,
    is_home_next: bool,
    opponent_id: int,
    opponent_name: str,
    opponent_team: Any,
    local_timezone: ZoneInfo,
    translator: Translator,
) -> dict[str, Any]:
    """Build formatted overview fields for the next fixture summary table."""
    kickoff_datetime = _to_datetime(getattr(next_match, "date", None), local_timezone) if next_match else None
    kickoff_text = (
        kickoff_datetime.isoformat(timespec="seconds")
        if kickoff_datetime
        else translator.t("none_scheduled")
    )
    if next_match is None:
        venue = "-"
        orders_text = "-"
    else:
        venue = translator.t("venue_home") if is_home_next else translator.t("venue_away")
        orders_text = translator.t("yes") if getattr(next_match, "orders_given", False) else translator.t("no")

    competition_id = _attr_int(next_match, "type")
    competition_fallback = str(competition_id) if competition_id else "-"
    opponent_series = _attr_str(getattr(opponent_team, "league_level_unit", None), "name", "-")
    return {
        "match_id": _attr_int(next_match, "id"),
        "competition": translator.match_types.get(competition_id, competition_fallback),
        "kickoff": kickoff_text,
        "venue": venue,
        "orders": orders_text,
        "opponent_coach": _format_opponent_coach(opponent_team, translator),
        "opponent_display": translator.t(
            "opponent_series_fmt",
            name=opponent_name or "-",
            id=opponent_id,
            series=opponent_series,
        ),
    }


def _format_possession_pair(first: int | None, second: int | None) -> str:
    """Format first- and second-half possession percentages as `X% / Y%`."""
    if first is None and second is None:
        return "-"
    first_text = f"{first}%" if first is not None else "-"
    second_text = f"{second}%" if second is not None else "-"
    return f"{first_text} / {second_text}"


def _format_chances_summary(chances: dict[str, int] | None) -> str:
    """Format left/centre/right/special/other chance counts."""
    if not chances:
        return "-"
    return (
        f"{chances['left']} / {chances['center']} / {chances['right']} / "
        f"{chances['special_events']} / {chances['other']}"
    )


def _render_last_match_review(review: dict[str, Any] | None, translator: Translator) -> list[str]:
    """Render concise post-match review for our most recent completed match."""
    if not review:
        return []
    our = review["our"]
    opp = review["opponent"]
    lines = [
        "",
        f"## {translator.t('scouting_sec_5', our_name=our['name'], goals_for=review['goals_for'], goals_against=review['goals_against'], opponent_name=opp['name'])}",
        f"{review['date']} · {review['competition']} · {review['venue']} (#{review['match_id']})",
        "",
        f"| {translator.t('col_metric')} | {our['name']} | {opp['name']} |",
        "| :--- | :--- | :--- |",
        f"| {translator.t('col_formation')} | {our['formation']} | {opp['formation']} |",
        f"| {translator.t('label_tactic')} | {our['tactic']} | {opp['tactic']} |",
        f"| {translator.t('label_attitude')} | {our['attitude']} | {opp['attitude']} |",
    ]
    possession = review.get("possession")
    if possession:
        lines.append(
            f"| {translator.t('label_possession')} | "
            f"{_format_possession_pair(possession.get('first_our'), possession.get('second_our'))} | "
            f"{_format_possession_pair(possession.get('first_opp'), possession.get('second_opp'))} |"
        )
    if our.get("chances") or opp.get("chances"):
        lines.append(
            f"| {translator.t('label_chances')} | "
            f"{_format_chances_summary(our.get('chances'))} | "
            f"{_format_chances_summary(opp.get('chances'))} |"
        )
    for label_key, our_sector, opponent_sector in _SECTOR_MATCHUPS:
        lines.append(
            f"| {translator.t(label_key)} | "
            f"{format_sector_rating(our['ratings'][our_sector], translator)} | "
            f"{format_sector_rating(opp['ratings'][opponent_sector], translator)} |"
        )
    events = review.get("events") or []
    if events:
        lines.extend(["", f"### {translator.t('sec_key_events')}", ""])
        lines.extend(f"- {event_line}" for event_line in events)
    return lines


def render_scouting_markdown(
    now: datetime,
    season: int,
    week: int,
    team: Any,
    next_match: Any | None,
    opponent_context: dict[str, Any],
    our_snapshots: list[dict[str, Any]],
    local_timezone: ZoneInfo,
    our_players: list[Any] | None = None,
    translator: Translator | None = None,
    last_match_review: dict[str, Any] | None = None,
) -> str:
    """Render `02_next_match_scouting.md` with fixture overview, orders, sector deltas, and recent matches."""
    translator = translator or default_translator()
    is_home_next = bool(opponent_context.get("is_home_next", True))
    opponent_id = int(opponent_context.get("opponent_id", 0) or 0)
    opponent_name = str(opponent_context.get("opponent_name", "") or "")
    opponent_snapshots: list[dict[str, Any]] = opponent_context.get("opponent_snapshots") or []
    opponent_team = opponent_context.get("opponent_team")
    match_orders = opponent_context.get("match_orders")

    fixture_overview = _fixture_overview_fields(
        next_match, is_home_next, opponent_id, opponent_name, opponent_team, local_timezone, translator
    )

    lines = [
        # Frontmatter and next fixture overview.
        "---",
        f'generated_at: "{now.isoformat(timespec="seconds")}"',
        f"team_id: {team.id}",
        f'team_name: "{team.name}"',
        f"opponent_id: {opponent_id}",
        f'opponent_name: "{opponent_name}"',
        f"season: {season}",
        f"week: {week}",
        'report: "02_next_match_scouting"',
        f'language: "{translator.lang}"',
        "---",
        "",
        f"# {translator.t('scouting_title', team_name=team.name, opponent_name=opponent_name or translator.t('tbd'))}",
        "",
        f"## {translator.t('scouting_sec_1')}",
        "",
        f"| {translator.t('col_field')} | {translator.t('col_value')} |",
        _MARKDOWN_KV_SEPARATOR,
        f"| **{translator.t('label_match_id')}** | {fixture_overview['match_id']} |",
        f"| **{translator.t('label_competition')}** | {fixture_overview['competition']} |",
        f"| **{translator.t('label_kickoff')}** | {fixture_overview['kickoff']} |",
        f"| **{translator.t('label_venue')}** | {fixture_overview['venue']} |",
        f"| **{translator.t('label_opponent')}** | {fixture_overview['opponent_display']} |",
        f"| **{translator.t('label_opponent_coach')}** | {fixture_overview['opponent_coach']} |",
        f"| **{translator.t('label_lineup_orders_given')}** | {fixture_overview['orders']} |",
        "",
        # Orders, head-to-head mirrored sector deltas, and recent form tables.
        *_render_match_orders_section(match_orders, our_players, translator),
        *_render_sector_comparison(our_snapshots, opponent_snapshots, translator),
        *_render_match_table(translator.t("scouting_sec_3", team_name=team.name), our_snapshots, translator),
        *_render_match_table(
            translator.t("scouting_sec_4", opponent_name=opponent_name or translator.t("opponent_default")),
            opponent_snapshots,
            translator,
        ),
        # Post-match review of our latest finished match.
        *_render_last_match_review(last_match_review, translator),
    ]
    return "\n".join(lines) + "\n"
