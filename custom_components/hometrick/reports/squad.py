"""Markdown renderer for 01_squad_and_training.md."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..formatting import (
    _MARKDOWN_KV_SEPARATOR,
    _attr_int,
    _attr_str,
    _format_health_and_cards,
    format_skill,
)
from ..i18n import Translator, default_translator


# Hattrick uses >= 100 for unassigned shirt numbers; sort them after numbered players.
_MAX_SHIRT_NUMBER = 99
_UNASSIGNED_SHIRT_SORT_KEY = 999


def _player_sort_key(player: Any) -> tuple[int, int]:
    """Sort players by valid shirt number (1..99), placing unassigned numbers last."""
    shirt_number = int(getattr(player, "number", 0) or 0)
    return (
        _UNASSIGNED_SHIRT_SORT_KEY if not (1 <= shirt_number <= _MAX_SHIRT_NUMBER) else shirt_number,
        int(getattr(player, "id", 0) or 0),
    )


def _format_arena_summary(arena_name: str, arena: Any, translator: Translator) -> str:
    """Format arena name with total and per-stand seating capacity."""
    capacity = getattr(arena, "current_capacity", None) if arena else None
    if capacity is None or getattr(capacity, "total", None) is None:
        return arena_name
    return translator.t(
        "arena_summary",
        arena_name=arena_name,
        total=int(capacity.total),
        terraces=int(getattr(capacity, "terraces", 0) or 0),
        basic=int(getattr(capacity, "basic", 0) or 0),
        roof=int(getattr(capacity, "roof", 0) or 0),
        vip=int(getattr(capacity, "vip", 0) or 0),
    )


def _format_fan_summary(fans: Any, economy: Any, translator: Translator) -> str:
    """Format fan club name and member count from fans or economy data."""
    if fans is not None:
        fan_members = getattr(fans, "members", None)
        fan_club_name = str(getattr(fans, "fan_club_name", "") or "")
    elif economy is not None:
        fan_members = getattr(economy, "fan_club_size", None)
        fan_club_name = ""
    else:
        fan_members = None
        fan_club_name = ""
    if fan_members is None:
        return "-"
    return translator.t("fan_summary", fan_club_name=fan_club_name, members=int(fan_members)).strip()


def _format_roster_row(player: Any, translator: Translator) -> str:
    """Render one player row for the main squad skills Markdown table."""
    shirt_number = int(getattr(player, "number", 0) or 0)
    shirt_number_text = str(shirt_number) if 1 <= shirt_number <= _MAX_SHIRT_NUMBER else "-"
    name = f"{getattr(player, 'first_name', '')} {getattr(player, 'last_name', '')}".strip()
    age_days = f"{getattr(player, 'age', 0)}.{getattr(player, 'age_days', 0)}"
    skills = getattr(player, "player_skills", None)
    last_match = getattr(player, "last_match", None)
    if last_match and getattr(last_match, "id", None):
        last_match_text = (
            f"{float(getattr(last_match, 'rating', 0.0) or 0.0):.1f}★ "
            f"({getattr(last_match, 'played_minutes', 0)}')"
        )
    else:
        last_match_text = "-"
    cells = [
        shirt_number_text,
        name,
        age_days,
        str(getattr(player, "tsi", 0)),
        format_skill(getattr(player, "form", None), translator),
        format_skill(getattr(skills, "stamina", None), translator),
        translator.specialties.get(int(getattr(player, "specialty", 0) or 0), "-"),
        format_skill(getattr(skills, "keeper", None), translator),
        format_skill(getattr(skills, "defender", None), translator),
        format_skill(getattr(skills, "playmaker", None), translator),
        format_skill(getattr(skills, "winger", None), translator),
        format_skill(getattr(skills, "passing", None), translator),
        format_skill(getattr(skills, "scorer", None), translator),
        format_skill(getattr(skills, "set_pieces", None), translator),
        f"{format_skill(getattr(player, 'experience', None), translator)} / {format_skill(getattr(player, 'leadership', None), translator)}",
        _format_health_and_cards(getattr(player, "injury_level", None), getattr(player, "cards", None), translator),
        str(getattr(player, "salary", 0)),
        last_match_text,
    ]
    return "| " + " | ".join(cells) + " |"


def _format_player_details_row(player: Any, translator: Translator) -> str:
    """Render one player row for the personality, loyalty, and career stats table."""
    shirt_number = int(getattr(player, "number", 0) or 0)
    shirt_number_text = str(shirt_number) if 1 <= shirt_number <= _MAX_SHIRT_NUMBER else "-"
    name = f"{getattr(player, 'first_name', '')} {getattr(player, 'last_name', '')}".strip()
    personality = (
        f"{getattr(player, 'agreeability', '-')} / "
        f"{getattr(player, 'aggressiveness', '-')} / "
        f"{getattr(player, 'honesty', '-')}"
    )
    loyalty = format_skill(getattr(player, "loyalty", None), translator)
    mother_club = translator.t("yes") if getattr(player, "mother_club_bonus", False) else translator.t("no")
    goals = f"{getattr(player, 'career_goals', 0) or 0} / {getattr(player, 'career_hattricks', 0) or 0}"
    transfer_listed = translator.t("yes") if getattr(player, "transfer_listed", False) else translator.t("no")
    return (
        f"| {shirt_number_text} | {name} | {personality} | {loyalty} | "
        f"{mother_club} | {goals} | {transfer_listed} |"
    )


def _render_finances_section(economy: Any, translator: Translator) -> list[str]:
    """Render the this-week vs last-week finances Markdown table."""
    if economy is None:
        return []
    finance_rows = [
        ("fin_spectators", "income_spectators", "last_income_spectators"),
        ("fin_sponsors", "income_sponsors", "last_income_sponsors"),
        ("fin_sold_players", "income_sold_players", "last_income_sold_players"),
        ("fin_total_income", "income_sum", "last_income_sum"),
        ("fin_arena", "costs_arena", "last_costs_arena"),
        ("fin_player_wages", "costs_players", "last_costs_players"),
        ("fin_staff", "costs_staff", "last_costs_staff"),
        ("fin_youth", "costs_youth", "last_costs_youth"),
        ("fin_bought_players", "costs_bought_players", "last_costs_bought_players"),
        ("fin_total_costs", "costs_sum", "last_costs_sum"),
        ("fin_weekly_net", "expected_weeks_total", "last_weeks_total"),
    ]
    lines = [
        "",
        f"### {translator.t('sec_weekly_finances')}",
        "",
        f"| {translator.t('col_category')} | {translator.t('col_this_week')} | {translator.t('col_last_week')} |",
        "| :--- | ---: | ---: |",
    ]
    for label_key, current_attr, last_attr in finance_rows:
        current_value = int(getattr(economy, current_attr, 0) or 0)
        last_value = int(getattr(economy, last_attr, 0) or 0)
        lines.append(f"| **{translator.t(label_key)}** | {current_value} | {last_value} |")
    return lines


def _render_staff_section(staff: Any, translator: Translator) -> list[str]:
    """Render the club staff Markdown table when members exist."""
    staff_members = list(getattr(staff, "staff_members", None) or []) if staff else []
    if not staff_members:
        return []
    lines = [
        "",
        f"### {translator.t('sec_staff')}",
        "",
        f"| {translator.t('col_name')} | {translator.t('col_role')} | {translator.t('col_level')} | {translator.t('col_weekly_cost')} |",
        "| :--- | :--- | ---: | ---: |",
    ]
    for member in staff_members:
        staff_type = int(getattr(member, "type", 0) or 0)
        role = translator.staff_types.get(staff_type, translator.t("type_fallback", type_id=staff_type))
        lines.append(
            f"| {getattr(member, 'name', '-')} | {role} | "
            f"{getattr(member, 'level', 0)} | {getattr(member, 'cost', 0)} |"
        )
    return lines


def _format_youth_skill(youth_skills: Any, attribute: str) -> str:
    """Format a youth player's `current/max` skill level, using `?` for unknowns."""
    item = getattr(youth_skills, attribute, None) if youth_skills else None
    current_level = getattr(getattr(item, "skill", None), "level", None)
    max_level = getattr(getattr(item, "skill_max", None), "level", None)
    current_text = str(current_level) if current_level is not None else "?"
    max_text = str(max_level) if max_level is not None else "?"
    return f"{current_text}/{max_text}"


def _format_promote_in(youth_player: Any) -> str:
    """Return days until youth promotion eligibility, avoiding pychpp's bool coercion."""
    # pychpp types CanBePromotedIn as bool, so read the integer element from raw XML when available.
    raw_xml = getattr(youth_player, "_data", None)
    if raw_xml is not None and hasattr(raw_xml, "findtext"):
        raw_days = raw_xml.findtext("CanBePromotedIn")
        if raw_days is not None and raw_days.strip():
            try:
                return str(max(int(raw_days), 0))
            except ValueError:
                pass
    promote_in = getattr(youth_player, "can_be_promoted_in", None)
    if isinstance(promote_in, int) and not isinstance(promote_in, bool):
        return str(max(promote_in, 0))
    return "-"


def _render_youth_section(
    youth_team: Any, youth_players: list[Any] | None, translator: Translator
) -> list[str]:
    """Render the youth academy roster Markdown table when a youth team exists."""
    if youth_team is None:
        return []
    youth_team_name = str(getattr(youth_team, "name", "") or translator.t("youth_academy_default"))
    youth_team_id = int(getattr(youth_team, "id", 0) or 0)
    youth_league_name = str(getattr(getattr(youth_team, "league", None), "name", "") or "-")
    youth_cols = " | ".join(
        translator.t(column_key)
        for column_key in (
            "col_name",
            "col_age_days",
            "col_promote_in",
            "col_specialty",
            "col_gk",
            "col_def",
            "col_pm",
            "col_win",
            "col_pas",
            "col_sco",
            "col_sp",
        )
    )
    lines = [
        "",
        f"## {translator.t('squad_sec_4', name=youth_team_name, id=youth_team_id)}",
        "",
        translator.t("label_league_line", league=youth_league_name),
        "",
        f"| {youth_cols} |",
        "| :--- | :--- | ---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    skill_keys = ("keeper", "defender", "playmaker", "winger", "passing", "scorer", "set_pieces")
    for youth_player in youth_players or ():
        player_name = f"{getattr(youth_player, 'first_name', '')} {getattr(youth_player, 'last_name', '')}".strip()
        player_age = f"{getattr(youth_player, 'age', 0)}.{getattr(youth_player, 'age_days', 0)}"
        promote_in = _format_promote_in(youth_player)
        specialty = translator.specialties.get(int(getattr(youth_player, "specialty", 0) or 0), "-")
        youth_skills = getattr(youth_player, "skills", None)
        skill_cells = " | ".join(_format_youth_skill(youth_skills, skill_key) for skill_key in skill_keys)
        lines.append(f"| {player_name} | {player_age} | {promote_in} | {specialty} | {skill_cells} |")
    return lines


def render_squad_markdown(
    now: datetime,
    season: int,
    week: int,
    team: Any,
    players: list[Any],
    training: Any,
    economy: Any,
    staff: Any = None,
    arena: Any = None,
    fans: Any = None,
    youth_team: Any = None,
    youth_players: list[Any] | None = None,
    translator: Translator | None = None,
) -> str:
    """Render `01_squad_and_training.md` with club summary, formations, roster, finances, staff, and youth."""
    translator = translator or default_translator()
    ordered_players = sorted(players, key=_player_sort_key)
    total_tsi = sum(_attr_int(player, "tsi") for player in ordered_players)
    total_wage = sum(_attr_int(player, "salary") for player in ordered_players)

    league_name = _attr_str(getattr(team, "league", None), "name")
    series_name = _attr_str(getattr(team, "league_level_unit", None), "name")
    arena_name = _attr_str(getattr(team, "arena", None), "name")

    training_type = _attr_int(training, "training_type")
    training_type_str = f"{training_type} ({translator.training_types.get(training_type, translator.t('unknown'))})"
    training_level = _attr_int(training, "training_level")
    stamina_share = _attr_int(training, "stamina_training_part")
    trainer_name = _attr_str(getattr(training, "trainer", None), "name", "-")

    morale = getattr(training, "morale", None)
    morale_text = (
        f"{morale} ({translator.morale.get(int(morale), translator.t('unknown_lower'))})"
        if morale is not None
        else translator.t("unavailable_match")
    )
    confidence = getattr(training, "self_confidence", None)
    confidence_text = (
        f"{confidence} ({translator.confidence.get(int(confidence), translator.t('unknown_lower'))})"
        if confidence is not None
        else translator.t("unavailable_match")
    )

    cash = _attr_int(economy, "cash")
    expected_cash = _attr_int(economy, "expected_cash")
    expected_weekly = _attr_int(economy, "expected_weeks_total")
    arena_summary = _format_arena_summary(arena_name, arena, translator)
    fan_summary = _format_fan_summary(fans, economy, translator)

    experience = getattr(training, "experience", None)
    formations = [
        ("4-4-2", getattr(experience, "_442", None)),
        ("3-5-2", getattr(experience, "_352", None)),
        ("4-5-1", getattr(experience, "_451", None)),
        ("3-4-3", getattr(experience, "_343", None)),
        ("4-3-3", getattr(experience, "_433", None)),
        ("5-3-2", getattr(experience, "_532", None)),
        ("5-4-1", getattr(experience, "_541", None)),
        ("5-2-3", getattr(experience, "_523", None)),
        ("5-5-0", getattr(experience, "_550", None)),
        ("2-5-3", getattr(experience, "_253", None)),
    ]

    roster_cols = " | ".join(
        translator.t(column_key)
        for column_key in (
            "col_num",
            "col_name",
            "col_age_days",
            "col_tsi",
            "col_form",
            "col_stamina",
            "col_specialty",
            "col_gk",
            "col_def",
            "col_pm",
            "col_win",
            "col_pas",
            "col_sco",
            "col_sp",
            "col_exp_lead",
            "col_health_cards",
            "col_wage",
            "col_last_match",
        )
    )
    detail_cols = " | ".join(
        translator.t(column_key)
        for column_key in (
            "col_num",
            "col_name",
            "col_aah",
            "col_loyalty",
            "col_mother_club",
            "col_career_goals",
            "col_transfer_listed",
        )
    )

    lines = [
        "---",
        f'generated_at: "{now.isoformat(timespec="seconds")}"',
        f"team_id: {team.id}",
        f'team_name: "{team.name}"',
        f"season: {season}",
        f"week: {week}",
        'report: "01_squad_and_training"',
        f'language: "{translator.lang}"',
        "---",
        "",
        f"# {translator.t('squad_title', team_name=team.name, team_id=team.id)}",
        "",
        f"## {translator.t('squad_sec_1')}",
        "",
        f"| {translator.t('col_metric')} | {translator.t('col_value')} |",
        _MARKDOWN_KV_SEPARATOR,
        f"| **{translator.t('label_club')}** | {team.name} (ID: {team.id}) |",
        f"| **{translator.t('label_league_series')}** | {league_name} ({series_name}) |",
        f"| **{translator.t('label_arena')}** | {arena_summary} |",
        f"| **{translator.t('label_fan_club')}** | {fan_summary} |",
        f"| **{translator.t('label_training_type')}** | {training_type_str} |",
        f"| **{translator.t('label_training_intensity')}** | {translator.t('training_intensity_val', level=training_level, stamina=stamina_share)} |",
        f"| **{translator.t('label_head_coach')}** | {trainer_name} |",
        f"| **{translator.t('label_team_spirit')}** | {morale_text} |",
        f"| **{translator.t('label_self_confidence')}** | {confidence_text} |",
        f"| **{translator.t('label_cash_expected')}** | {translator.t('cash_val', cash=cash, expected=expected_cash, weekly=expected_weekly)} |",
        f"| **{translator.t('label_squad_summary')}** | {translator.t('squad_summary_val', count=len(ordered_players), tsi=total_tsi, wage=total_wage)} |",
        "",
        f"## {translator.t('squad_sec_2')}",
        "",
        f"| {translator.t('col_formation')} | {translator.t('col_exp_level')} |",
        _MARKDOWN_KV_SEPARATOR,
        *(
            f"| **{formation_name}** | {format_skill(formation_level, translator)} |"
            for formation_name, formation_level in formations
        ),
        "",
        f"## {translator.t('squad_sec_3')}",
        "",
        f"| {roster_cols} |",
        "| :--- | :--- | :--- | ---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | ---: | :--- |",
        *(_format_roster_row(player, translator) for player in ordered_players),
        *_render_finances_section(economy, translator),
        *_render_staff_section(staff, translator),
        "",
        f"### {translator.t('sec_additional_player_details')}",
        "",
        f"| {detail_cols} |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        *(_format_player_details_row(player, translator) for player in ordered_players),
        *_render_youth_section(youth_team, youth_players, translator),
    ]
    return "\n".join(lines) + "\n"
