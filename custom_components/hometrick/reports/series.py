"""Markdown renderer for 03_series_and_strategy.md."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ..formatting import _to_datetime
from ..i18n import Translator, default_translator

_UNKNOWN_LEAGUE_POSITION = 99


def _render_series_schedule_rows(
    league_fixtures: Any, team_id_int: int, local_timezone: ZoneInfo
) -> list[str]:
    """Render Markdown schedule rows for our team's league fixtures."""
    rows: list[str] = []
    for fixture in getattr(league_fixtures, "matches", None) or ():
        home_team = getattr(fixture, "home_team", None)
        away_team = getattr(fixture, "away_team", None)
        if (
            int(getattr(home_team, "id", 0) or 0) != team_id_int
            and int(getattr(away_team, "id", 0) or 0) != team_id_int
        ):
            continue
        match_datetime = _to_datetime(getattr(fixture, "date", None), local_timezone)
        date_text = match_datetime.strftime("%Y-%m-%d %H:%M") if match_datetime else "-"
        home_goals = getattr(fixture, "home_goals", None)
        away_goals = getattr(fixture, "away_goals", None)
        result_text = (
            f"{home_goals}-{away_goals}"
            if home_goals is not None and away_goals is not None
            else "-"
        )
        rows.append(
            f"| {getattr(fixture, 'round', '-')} | {date_text} | "
            f"{getattr(home_team, 'name', '-')} | {getattr(away_team, 'name', '-')} | {result_text} |"
        )
    return rows


def _render_transfer_totals_section(transfers: Any, translator: Translator) -> list[str]:
    """Render the cumulative buys, sales, and net transfer balance table."""
    stats = getattr(transfers, "stats", None) if transfers else None
    total_buys = int(getattr(stats, "total_sum_of_buys", 0) or 0) if stats else 0
    total_sales = int(getattr(stats, "total_sum_of_sales", 0) or 0) if stats else 0
    buy_count = int(getattr(stats, "number_of_buys", 0) or 0) if stats else 0
    sale_count = int(getattr(stats, "number_of_sales", 0) or 0) if stats else 0
    return [
        "",
        f"## {translator.t('series_sec_4')}",
        "",
        f"| {translator.t('col_metric')} | {translator.t('col_value')} |",
        "| :--- | ---: |",
        f"| **{translator.t('label_total_buys', count=buy_count)}** | {total_buys} |",
        f"| **{translator.t('label_total_sales', count=sale_count)}** | {total_sales} |",
        f"| **{translator.t('label_net_transfer_balance')}** | {total_sales - total_buys} |",
    ]


def render_series_markdown(
    now: datetime,
    season: int,
    week: int,
    team: Any,
    league_details: Any,
    league_fixtures: Any,
    series_squads: list[dict[str, Any]],
    transfers: Any,
    local_timezone: ZoneInfo,
    translator: Translator | None = None,
) -> str:
    """Render `03_series_and_strategy.md` with standings, schedule, rival benchmarks, and transfer totals."""
    translator = translator or default_translator()
    series_name = str(
        getattr(league_details, "league_level_unit_name", "")
        or getattr(getattr(team, "league_level_unit", None), "name", "")
        or ""
    )
    standings = sorted(
        getattr(league_details, "teams", None) or (),
        key=lambda standing: int(
            getattr(standing, "position", _UNKNOWN_LEAGUE_POSITION) or _UNKNOWN_LEAGUE_POSITION
        ),
    )
    standings_rows = [
        f"| {getattr(standing, 'position', '-')} | {getattr(standing, 'name', '-')} | "
        f"{getattr(standing, 'matches', 0)} | {getattr(standing, 'won', 0)} | "
        f"{getattr(standing, 'draws', 0)} | {getattr(standing, 'lost', 0)} | "
        f"{getattr(standing, 'goals_for', 0)}-{getattr(standing, 'goals_against', 0)} | "
        f"{getattr(standing, 'points', 0)} |"
        for standing in standings
    ]
    benchmark_rows = [
        f"| {squad['name']} | {squad['squad_size']} | {squad['total_tsi']} | {squad['total_wage']} |"
        for squad in sorted(series_squads, key=lambda squad: squad["total_tsi"], reverse=True)
    ]

    standings_cols = " | ".join(
        translator.t(column_key)
        for column_key in ("col_pos", "col_team", "col_p", "col_w", "col_d", "col_l", "col_gf_ga", "col_pts")
    )
    schedule_cols = " | ".join(
        translator.t(column_key)
        for column_key in ("col_round", "col_date", "col_home", "col_away", "col_result")
    )
    benchmark_cols = " | ".join(
        translator.t(column_key)
        for column_key in ("col_team", "col_squad_size", "col_total_tsi", "col_total_wage")
    )

    lines = [
        "---",
        f'generated_at: "{now.isoformat(timespec="seconds")}"',
        f"team_id: {team.id}",
        f'team_name: "{team.name}"',
        f'series_name: "{series_name}"',
        f"season: {season}",
        f"week: {week}",
        'report: "03_series_and_strategy"',
        f'language: "{translator.lang}"',
        "---",
        "",
        f"# {translator.t('series_title', series_name=series_name, team_name=team.name)}",
        "",
        f"## {translator.t('series_sec_1')}",
        "",
        f"| {standings_cols} |",
        "| ---: | :--- | ---: | ---: | ---: | ---: | :---: | ---: |",
        *standings_rows,
        "",
        f"## {translator.t('series_sec_2')}",
        "",
        f"| {schedule_cols} |",
        "| ---: | :--- | :--- | :--- | :---: |",
        *_render_series_schedule_rows(league_fixtures, int(team.id), local_timezone),
        "",
        f"## {translator.t('series_sec_3')}",
        "",
        f"| {benchmark_cols} |",
        "| :--- | ---: | ---: | ---: |",
        *benchmark_rows,
        *_render_transfer_totals_section(transfers, translator),
    ]
    return "\n".join(lines) + "\n"
