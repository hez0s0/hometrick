"""Unit tests for the shared Hattrick CHPP client, exporter, and CLIs."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

import pytest

from cli import auth_cli, export_md
from custom_components.hometrick.client import (
    HattrickClient,
    ProxyCHPP,
    classify_event_type,
    exchange_pin,
    format_sector_rating,
    get_auth_url,
    hattrick_season_week,
)
from custom_components.hometrick.formatting import (
    _format_health_and_cards,
    _select_team,
    _to_datetime,
)
from custom_components.hometrick.reports.fetch import _fetch_match_orders
from custom_components.hometrick.reports.scouting import render_scouting_markdown
from custom_components.hometrick.reports.series import render_series_markdown
from custom_components.hometrick.reports.squad import render_squad_markdown

TZ = ZoneInfo("Europe/Amsterdam")


def _make_mock_chpp(
    *,
    matches: list[SimpleNamespace],
    live_matches: list[SimpleNamespace] | None = None,
) -> MagicMock:
    chpp = MagicMock()

    chpp.xml_team_details.return_value = SimpleNamespace(
        user=SimpleNamespace(currency=SimpleNamespace(name="€", rate=10.0)),
        teams=[
            SimpleNamespace(
                id=123456,
                name="My Team",
                is_primary_club=True,
                arena=SimpleNamespace(id=1, name="My Arena"),
                league=SimpleNamespace(id=12, name="Nederland"),
                league_level_unit=SimpleNamespace(id=555, name="V.123", level=5),
                youth_team_id=0,
                trainer=SimpleNamespace(id=50, name="Coach Piet", skill_level=7, leadership=6),
            )
        ],
    )

    chpp.xml_league_details.return_value = SimpleNamespace(
        league=SimpleNamespace(id=12, name="Nederland", level=5, max_level=8),
        league_level_unit_id=555,
        league_level_unit_name="V.123",
        current_match_round=3,
        teams=[
            SimpleNamespace(
                id=999999,
                name="Other FC",
                position=2,
                matches=3,
                won=2,
                draws=0,
                lost=1,
                goals_for=6,
                goals_against=3,
                points=6,
            ),
            SimpleNamespace(
                id=123456,
                name="My Team",
                position=1,
                matches=3,
                won=3,
                draws=0,
                lost=0,
                goals_for=9,
                goals_against=2,
                points=9,
            ),
        ],
    )

    chpp.xml_economy.return_value = SimpleNamespace(
        team=SimpleNamespace(
            id=123456,
            cash=12500000,  # 1,250,000 EUR at rate 10
            expected_cash=13000000,
            expected_weeks_total=500000,
            supporters_popularity=8,  # Delirious
            fan_club_size=1800,
            income_spectators=2000000,
            income_sponsors=800000,
            income_sponsors_bonus=0,
            income_financial=0,
            income_sold_players=0,
            income_sold_players_commission=0,
            income_sum=2800000,
            costs_arena=150000,
            costs_players=1800000,
            costs_financial=0,
            costs_bought_players=0,
            costs_arena_building=0,
            costs_staff=250000,
            costs_youth=100000,
            costs_sum=2300000,
            last_income_spectators=1900000,
            last_income_sponsors=800000,
            last_income_sum=2700000,
            last_costs_arena=150000,
            last_costs_players=1800000,
            last_costs_staff=250000,
            last_costs_youth=100000,
            last_costs_sum=2300000,
            last_weeks_total=400000,
        )
    )

    chpp.xml_staff_list.return_value = SimpleNamespace(
        trainer=SimpleNamespace(id=50, name="Coach Piet", type=2, skill_level=7, leadership=6, cost=100000),
        staff_members=[
            SimpleNamespace(id=201, name="Jan Assistent", type=1, level=5, cost=150000),
            SimpleNamespace(id=202, name="Dr. Med", type=2, level=4, cost=100000),
        ],
        total_staff_members=2,
        total_cost=250000,
    )

    chpp.xml_arena_details.return_value = SimpleNamespace(
        id=1,
        name="My Arena",
        current_capacity=SimpleNamespace(terraces=12000, basic=6000, roof=4000, vip=1000, total=23000),
    )

    chpp.xml_fans.return_value = SimpleNamespace(
        team=SimpleNamespace(
            id=123456,
            fan_club_name="My Fans",
            fan_mood=8,
            members=1800,
            fan_season_expectation=4,
        )
    )

    chpp.xml_match_orders.return_value = SimpleNamespace(
        match_data=SimpleNamespace(
            available=False,
            attitude=0,
            tactic_type=0,
            lineup=None,
            player_orders=[],
        )
    )

    def _matches_side_effect(team_id: int | None = None, **_kwargs):
        if team_id == 654321:
            return SimpleNamespace(
                team=SimpleNamespace(
                    id=654321,
                    matches=[
                        SimpleNamespace(
                            id=720001,
                            status="FINISHED",
                            date=datetime(2026, 11, 7, 20, 0, tzinfo=TZ),
                            home_team=SimpleNamespace(id=654321, name="FC Opponent"),
                            away_team=SimpleNamespace(id=111111, name="Other FC"),
                            home_goals=2,
                            away_goals=1,
                            orders_given=True,
                        )
                    ],
                )
            )
        return SimpleNamespace(team=SimpleNamespace(id=123456, matches=matches))

    chpp.xml_matches.side_effect = _matches_side_effect

    chpp.xml_live.return_value = SimpleNamespace(matches=live_matches or [])

    chpp.xml_players.return_value = SimpleNamespace(
        team=SimpleNamespace(
            id=123456,
            players=[
                SimpleNamespace(
                    id=1001,
                    number=9,
                    first_name="Jan",
                    last_name="Jansen",
                    age=24,
                    age_days=42,
                    tsi=14500,
                    form=7,
                    specialty=2,
                    experience=6,
                    leadership=5,
                    salary=35000,
                    injury_level=-1,
                    cards=1,
                    agreeability=3,
                    aggressiveness=2,
                    honesty=4,
                    loyalty=12,
                    mother_club_bonus=True,
                    career_goals=45,
                    career_hattricks=3,
                    transfer_listed=False,
                    player_skills=SimpleNamespace(
                        stamina=8,
                        keeper=1,
                        defender=5,
                        playmaker=7,
                        winger=6,
                        passing=8,
                        scorer=11,
                        set_pieces=6,
                    ),
                    last_match=SimpleNamespace(id=710001, rating=5.5, played_minutes=90),
                )
            ],
        )
    )

    chpp.xml_training.return_value = SimpleNamespace(
        training_type=8,
        training_level=100,
        stamina_training_part=15,
        trainer=SimpleNamespace(id=50, name="Coach Piet"),
        morale=6,
        self_confidence=5,
        experience=SimpleNamespace(
            _442=8,
            _352=9,
            _451=7,
            _343=6,
            _433=5,
            _532=4,
            _541=3,
            _523=3,
            _550=3,
            _253=6,
        ),
    )

    def _match_details_side_effect(match_id: int, **_kwargs):
        if match_id == 720001:
            return SimpleNamespace(
                match=SimpleNamespace(
                    id=720001,
                    type=1,
                    date=datetime(2026, 11, 7, 20, 0, tzinfo=TZ),
                    home_team=SimpleNamespace(
                        id=654321,
                        name="FC Opponent",
                        goals=2,
                        formation="3-5-2",
                        tactic_type=3,
                        tactic_skill=10,
                        ratings=SimpleNamespace(
                            midfield=24,
                            right_defense=22,
                            mid_defense=26,
                            left_defense=21,
                            right_attack=18,
                            mid_attack=25,
                            left_attack=19,
                        ),
                    ),
                    away_team=SimpleNamespace(
                        id=111111,
                        name="Other FC",
                        goals=1,
                        formation="4-4-2",
                        tactic_type=0,
                        tactic_skill=0,
                        ratings=SimpleNamespace(
                            midfield=20,
                            right_defense=20,
                            mid_defense=20,
                            left_defense=20,
                            right_attack=20,
                            mid_attack=20,
                            left_attack=20,
                        ),
                    ),
                )
            )
        return SimpleNamespace(
            match=SimpleNamespace(
                id=710001,
                type=1,
                date=datetime(2026, 11, 7, 20, 0, tzinfo=TZ),
                home_team=SimpleNamespace(
                    id=123456,
                    name="My Team",
                    goals=3,
                    formation="3-5-2",
                    tactic_type=4,
                    tactic_skill=11,
                    ratings=SimpleNamespace(
                        midfield=28,
                        right_defense=24,
                        mid_defense=27,
                        left_defense=23,
                        right_attack=26,
                        mid_attack=24,
                        left_attack=25,
                    ),
                ),
                away_team=SimpleNamespace(
                    id=222222,
                    name="Rival FC",
                    goals=0,
                    formation="4-4-2",
                    tactic_type=0,
                    tactic_skill=0,
                    ratings=SimpleNamespace(
                        midfield=18,
                        right_defense=18,
                        mid_defense=18,
                        left_defense=18,
                        right_attack=18,
                        mid_attack=18,
                        left_attack=18,
                    ),
                ),
            )
        )

    chpp.xml_match_details.side_effect = _match_details_side_effect
    chpp.xml_match_lineup.return_value = SimpleNamespace(
        team=SimpleNamespace(
            lineup=[
                SimpleNamespace(id=1001, role_id=17, first_name="Jan", last_name="Jansen"),
                SimpleNamespace(id=1002, role_id=18, first_name="Kees", last_name="Klaassen"),
            ]
        )
    )
    return chpp


def test_oauth_helpers_normalise_tokens():
    with patch("custom_components.hometrick.auth.CHPP") as mock_cls:
        client_instance = mock_cls.return_value
        client_instance.get_auth.return_value = {
            "oauth_token": "req_tok",
            "oauth_token_secret": "req_sec",
            "url": "https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=req_tok",
        }
        client_instance.get_access_token.return_value = {"key": "acc_tok", "secret": "acc_sec"}

        auth = get_auth_url("ck", "cs")
        assert auth == {
            "url": "https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=req_tok",
            "request_token": "req_tok",
            "request_token_secret": "req_sec",
        }

        tokens = exchange_pin("ck", "cs", "req_tok", "req_sec", " 123456 ")
        assert tokens == {"access_token": "acc_tok", "access_token_secret": "acc_sec"}
        client_instance.get_access_token.assert_called_once_with(
            request_token="req_tok", request_token_secret="req_sec", code="123456"
        )


def test_fetch_status_scheduled_contract_and_no_live_poll():
    now = datetime(2026, 11, 14, 1, 30, 0, tzinfo=TZ)
    next_match = SimpleNamespace(
        id=98765432,
        status="UPCOMING",
        date=datetime(2026, 11, 14, 20, 0, 0, tzinfo=TZ),
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=0,
        away_goals=0,
        orders_given=False,
    )
    chpp = _make_mock_chpp(matches=[next_match])
    client = HattrickClient(chpp_client=chpp, now_fn=lambda: now)

    status = client.fetch_status()

    assert status["state"] == "SCHEDULED"
    assert status["team_name"] == "My Team"
    assert status["team_id"] == 123456
    assert status["league_position"] == 1
    assert status["series_name"] == "V.123"
    assert status["cash_eur"] == 1250000
    assert status["fan_mood"] == "Delirious"
    assert status["next_match"] == {
        "match_id": 98765432,
        "kickoff": "2026-11-14T20:00:00+01:00",
        "kickoff_label": "Sat 20:00",
        "opponent_name": "FC Opponent",
        "is_home": True,
        "lineup_set": False,
        "hours_until": 18.5,
    }
    assert status["live"] == {
        "is_live": False,
        "match_id": 98765432,
        "minute": 0,
        "next_event_minute": None,
        "home_team": "My Team",
        "away_team": "FC Opponent",
        "home_goals": 0,
        "away_goals": 0,
        "last_event_id": 0,
        "last_event_type": "",
        "last_event_text": "",
        "events": [],
    }
    assert status["last_updated"] == "2026-11-14T01:30:00+01:00"
    chpp.xml_live.assert_not_called()


def test_fetch_status_live_goal_event():
    now = datetime(2026, 11, 14, 20, 35, 0, tzinfo=TZ)
    ongoing = SimpleNamespace(
        id=98765432,
        status="ONGOING",
        date=datetime(2026, 11, 14, 20, 0, 0, tzinfo=TZ),
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=1,
        away_goals=0,
        orders_given=True,
    )
    live_match = SimpleNamespace(
        id=98765432,
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=2,
        away_goals=0,
        next_event_minute=42,
        events=[
            SimpleNamespace(index=1, minute=12, match_part=1, key="110", text="<b>Goal!</b> 1-0"),
            SimpleNamespace(index=2, minute=34, match_part=1, key="115", text="Jan Jansen scores 2-0!"),
        ],
    )
    chpp = _make_mock_chpp(matches=[ongoing], live_matches=[live_match])
    client = HattrickClient(chpp_client=chpp, now_fn=lambda: now)

    status = client.fetch_status()

    assert status["state"] == "LIVE"
    assert status["live"]["is_live"] is True
    assert status["live"]["minute"] == 34
    assert status["live"]["home_goals"] == 2
    assert status["live"]["away_goals"] == 0
    assert status["live"]["last_event_id"] == 2
    assert status["live"]["last_event_type"] == "GOAL"
    assert status["live"]["last_event_text"] == "Jan Jansen scores 2-0!"
    assert len(status["live"]["events"]) == 2
    assert status["live"]["events"][0]["text"] == "Goal! 1-0"
    chpp.xml_live.assert_called_once()


def test_export_markdown_writes_both_dossiers(tmp_path):
    now = datetime(2026, 11, 13, 19, 0, 0, tzinfo=TZ)
    matches = [
        SimpleNamespace(
            id=710001,
            status="FINISHED",
            date=datetime(2026, 11, 7, 20, 0, 0, tzinfo=TZ),
            home_team=SimpleNamespace(id=123456, name="My Team"),
            away_team=SimpleNamespace(id=222222, name="Rival FC"),
            home_goals=3,
            away_goals=0,
            orders_given=True,
        ),
        SimpleNamespace(
            id=98765432,
            status="UPCOMING",
            date=datetime(2026, 11, 14, 20, 0, 0, tzinfo=TZ),
            home_team=SimpleNamespace(id=123456, name="My Team"),
            away_team=SimpleNamespace(id=654321, name="FC Opponent"),
            home_goals=0,
            away_goals=0,
            orders_given=True,
        ),
    ]
    chpp = _make_mock_chpp(matches=matches)
    client = HattrickClient(chpp_client=chpp, now_fn=lambda: now)

    paths = client.export_markdown(output_dir=tmp_path)

    squad_text = paths["squad"].read_text(encoding="utf-8")
    scouting_text = paths["scouting"].read_text(encoding="utf-8")

    assert paths["squad"].name == "01_squad_and_training.md"
    assert paths["scouting"].name == "02_next_match_scouting.md"
    assert 'report: "01_squad_and_training"' in squad_text
    assert "team_id: 123456" in squad_text
    assert "Jan Jansen" in squad_text
    assert "11 (brilliant)" in squad_text
    assert "| **3-5-2** | 9 (formidable) |" in squad_text

    assert 'report: "02_next_match_scouting"' in scouting_text
    assert 'opponent_name: "FC Opponent"' in scouting_text
    assert "Midfield" in scouting_text
    assert "Jan Jansen (#1001)" in scouting_text


def test_helpers():
    assert hattrick_season_week(datetime(1997, 9, 22, 0, 0, tzinfo=ZoneInfo("UTC"))) == (1, 1)
    assert classify_event_type(115) == "GOAL"
    assert classify_event_type(512) == "CARD"
    assert classify_event_type(405) == "INJURY"
    assert classify_event_type(20) == "INFO"
    assert format_sector_rating(28) == "7.75 (solid very high)"


def test_cli_entrypoints(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CHPP_CONSUMER_KEY", "ck")
    monkeypatch.setenv("CHPP_CONSUMER_SECRET", "cs")
    monkeypatch.setenv("CHPP_ACCESS_TOKEN", "at")
    monkeypatch.setenv("CHPP_ACCESS_TOKEN_SECRET", "as")
    monkeypatch.setenv("TEAM_ID", "123456")

    with (
        patch("cli.auth_cli.load_dotenv"),
        patch("cli.auth_cli.get_auth_url", return_value={"url": "https://ht/auth", "request_token": "rt", "request_token_secret": "rs"}),
        patch("cli.auth_cli.exchange_pin", return_value={"access_token": "at_new", "access_token_secret": "as_new"}),
        patch("builtins.input", return_value="999999"),
    ):
        assert auth_cli.main() == 0
        out = capsys.readouterr().out
        assert "CHPP_ACCESS_TOKEN=at_new" in out

    with (
        patch("cli.export_md.load_dotenv"),
        patch("cli.export_md.HattrickClient") as mock_client_cls,
    ):
        mock_client_cls.return_value.export_markdown.return_value = {
            "squad": tmp_path / "01_squad_and_training.md",
            "scouting": tmp_path / "02_next_match_scouting.md",
        }
        assert export_md.main(["--out", str(tmp_path)]) == 0
        out = capsys.readouterr().out
        assert "01_squad_and_training.md" in out


def test_export_markdown_enriches_squad_with_economy_staff_arena_fans_traits_and_youth(tmp_path):
    now = datetime(2026, 11, 13, 19, 0, 0, tzinfo=TZ)
    chpp = _make_mock_chpp(matches=[])
    chpp.xml_team_details.return_value.teams[0].youth_team_id = 888001
    chpp.xml_youth_team_details.return_value = SimpleNamespace(
        id=888001,
        name="My Youth Academy",
        league=SimpleNamespace(id=77, name="Youth League A", status=1),
        next_training_match_date=datetime(2026, 11, 15, 10, 0, 0, tzinfo=TZ),
    )
    chpp.xml_youth_player_list.return_value = SimpleNamespace(
        list=[
            SimpleNamespace(
                id=9001,
                first_name="Pietje",
                last_name="Puk",
                age=16,
                age_days=55,
                can_be_promoted_in=57,
                specialty=1,
                skills=SimpleNamespace(
                    keeper=SimpleNamespace(skill=SimpleNamespace(level=1, is_max_reached=False), skill_max=SimpleNamespace(level=2)),
                    defender=SimpleNamespace(skill=SimpleNamespace(level=4, is_max_reached=False), skill_max=SimpleNamespace(level=6)),
                    playmaker=SimpleNamespace(skill=SimpleNamespace(level=5, is_max_reached=False), skill_max=SimpleNamespace(level=7)),
                    winger=SimpleNamespace(skill=SimpleNamespace(level=3, is_max_reached=False), skill_max=SimpleNamespace(level=5)),
                    passing=SimpleNamespace(skill=SimpleNamespace(level=4, is_max_reached=False), skill_max=SimpleNamespace(level=6)),
                    scorer=SimpleNamespace(skill=SimpleNamespace(level=6, is_max_reached=False), skill_max=SimpleNamespace(level=8)),
                    set_pieces=SimpleNamespace(skill=SimpleNamespace(level=2, is_max_reached=False), skill_max=SimpleNamespace(level=4)),
                ),
            )
        ]
    )
    client = HattrickClient(chpp_client=chpp, now_fn=lambda: now)

    paths = client.export_markdown(output_dir=tmp_path)
    squad_text = paths["squad"].read_text(encoding="utf-8")

    # Weekly economy breakdown
    assert "Weekly Finances" in squad_text
    assert "Spectators" in squad_text
    assert "Sponsors" in squad_text
    assert "Player Wages" in squad_text

    # Staff, Arena & Fans
    assert "Staff" in squad_text
    assert "Jan Assistent" in squad_text
    assert "23000" in squad_text  # arena total capacity
    assert "1800" in squad_text   # fan club members

    # Extra player traits
    assert "Additional Player Details" in squad_text
    assert "Mother Club" in squad_text
    assert "45 / 3" in squad_text or "45" in squad_text  # career goals / hattricks

    # Youth Academy
    assert "Youth Academy" in squad_text
    assert "My Youth Academy" in squad_text
    assert "Pietje Puk" in squad_text
    assert "57" in squad_text  # days until promotion


def test_export_markdown_handles_no_youth_team_and_missing_match_orders(tmp_path):
    now = datetime(2026, 11, 13, 19, 0, 0, tzinfo=TZ)
    next_match = SimpleNamespace(
        id=98765432,
        status="UPCOMING",
        date=datetime(2026, 11, 14, 20, 0, 0, tzinfo=TZ),
        type=1,
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=0,
        away_goals=0,
        orders_given=False,
    )
    chpp = _make_mock_chpp(matches=[next_match])
    chpp.xml_team_details.return_value.teams[0].youth_team_id = 0
    chpp.xml_match_orders.side_effect = RuntimeError("No orders available")
    client = HattrickClient(chpp_client=chpp, now_fn=lambda: now)

    paths = client.export_markdown(output_dir=tmp_path)

    assert paths["squad"].exists()
    assert paths["scouting"].exists()
    chpp.xml_youth_team_details.assert_not_called()
    chpp.xml_youth_player_list.assert_not_called()


def test_export_markdown_enriches_scouting_with_rival_context_and_match_orders(tmp_path):
    now = datetime(2026, 11, 13, 19, 0, 0, tzinfo=TZ)
    next_match = SimpleNamespace(
        id=98765432,
        status="UPCOMING",
        date=datetime(2026, 11, 14, 20, 0, 0, tzinfo=TZ),
        type=3,  # Cup
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=0,
        away_goals=0,
        orders_given=True,
    )
    chpp = _make_mock_chpp(matches=[next_match])

    def _team_details_side_effect(team_id: int | None = None, **_kwargs):
        if team_id == 654321:
            return SimpleNamespace(
                user=SimpleNamespace(currency=SimpleNamespace(name="€", rate=10.0)),
                teams=[
                    SimpleNamespace(
                        id=654321,
                        name="FC Opponent",
                        is_primary_club=True,
                        league=SimpleNamespace(id=12, name="Nederland"),
                        league_level_unit=SimpleNamespace(id=777, name="VI.10", level=6),
                        trainer=SimpleNamespace(id=99, name="Coach Rival", skill_level=6, leadership=4),
                    )
                ],
            )
        return SimpleNamespace(
            user=SimpleNamespace(currency=SimpleNamespace(name="€", rate=10.0)),
            teams=[
                SimpleNamespace(
                    id=123456,
                    name="My Team",
                    is_primary_club=True,
                    arena=SimpleNamespace(id=1, name="My Arena"),
                    league=SimpleNamespace(id=12, name="Nederland"),
                    league_level_unit=SimpleNamespace(id=555, name="V.123", level=5),
                    youth_team_id=0,
                    trainer=SimpleNamespace(id=50, name="Coach Piet", skill_level=7, leadership=6),
                )
            ],
        )

    chpp.xml_team_details.side_effect = _team_details_side_effect
    chpp.xml_match_orders.return_value = SimpleNamespace(
        match_data=SimpleNamespace(
            available=True,
            attitude=-1,  # PIC
            tactic_type=4,  # Attack on wings
            lineup=SimpleNamespace(
                positions=[SimpleNamespace(id=1001, role_id=114, behaviour=0)],
                bench=[],
                set_pieces=SimpleNamespace(id=1001),
                captain=SimpleNamespace(id=1001),
            ),
            player_orders=[
                SimpleNamespace(
                    match_minute_criteria=65,
                    goal_diff_criteria=0,
                    order_type=1,
                    subject_player_id=1001,
                    object_player_id=1002,
                )
            ],
        )
    )
    client = HattrickClient(chpp_client=chpp, now_fn=lambda: now)

    paths = client.export_markdown(output_dir=tmp_path)
    scouting_text = paths["scouting"].read_text(encoding="utf-8")

    assert "Cup" in scouting_text
    assert "VI.10" in scouting_text
    assert "Coach Rival" in scouting_text
    assert "Submitted Match Orders" in scouting_text
    assert "Play it Cool" in scouting_text or "PIC" in scouting_text
    assert "Attack on wings" in scouting_text


def test_export_markdown_series_report_opt_in(tmp_path):
    now = datetime(2026, 11, 13, 19, 0, 0, tzinfo=TZ)
    chpp = _make_mock_chpp(matches=[])
    chpp.xml_league_fixtures.return_value = SimpleNamespace(
        id=555,
        name="V.123",
        season=96,
        matches=[
            SimpleNamespace(
                id=800001,
                round=4,
                home_team=SimpleNamespace(id=123456, name="My Team"),
                away_team=SimpleNamespace(id=999999, name="Other FC"),
                date=datetime(2026, 11, 21, 14, 0, 0, tzinfo=TZ),
                home_goals=None,
                away_goals=None,
            )
        ],
    )
    chpp.xml_transfers_team.return_value = SimpleNamespace(
        team=SimpleNamespace(id=123456, name="My Team"),
        stats=SimpleNamespace(
            total_sum_of_buys=5000000,
            total_sum_of_sales=8000000,
            number_of_buys=10,
            number_of_sales=12,
        ),
        transfers=[],
    )
    client = HattrickClient(chpp_client=chpp, now_fn=lambda: now)

    # Default: opt-out of heavy series report
    default_paths = client.export_markdown(output_dir=tmp_path)
    assert "series" not in default_paths
    assert not (tmp_path / "03_series_and_strategy.md").exists()
    chpp.xml_league_fixtures.assert_not_called()
    chpp.xml_transfers_team.assert_not_called()

    # Opt-in: include_series=True
    series_paths = client.export_markdown(output_dir=tmp_path, include_series=True)
    assert "series" in series_paths
    series_text = series_paths["series"].read_text(encoding="utf-8")

    assert series_paths["series"].name == "03_series_and_strategy.md"
    assert 'report: "03_series_and_strategy"' in series_text
    assert "V.123" in series_text
    assert "Other FC" in series_text
    assert "Round 4" in series_text or "| 4 |" in series_text
    assert "Transfer" in series_text


def test_cli_export_md_series_flag(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CHPP_CONSUMER_KEY", "ck")
    monkeypatch.setenv("CHPP_CONSUMER_SECRET", "cs")
    monkeypatch.setenv("CHPP_ACCESS_TOKEN", "at")
    monkeypatch.setenv("CHPP_ACCESS_TOKEN_SECRET", "as")
    monkeypatch.setenv("TEAM_ID", "123456")

    with (
        patch("cli.export_md.load_dotenv"),
        patch("cli.export_md.HattrickClient") as mock_client_cls,
    ):
        mock_client_cls.return_value.export_markdown.return_value = {
            "squad": tmp_path / "01_squad_and_training.md",
            "scouting": tmp_path / "02_next_match_scouting.md",
            "series": tmp_path / "03_series_and_strategy.md",
        }
        assert export_md.main(["--out", str(tmp_path), "--series"]) == 0
        mock_client_cls.return_value.export_markdown.assert_called_once_with(
            output_dir=str(tmp_path),
            team_id=123456,
            include_series=True,
        )
        out = capsys.readouterr().out
        assert "03_series_and_strategy.md" in out


def test_fetch_status_live_polling_guards_and_non_live_states():
    # 1. Imminent kickoff (<= 5m) polls xml_live and falls back when empty
    now_imminent = datetime(2026, 11, 14, 19, 58, 0, tzinfo=TZ)
    upcoming = SimpleNamespace(
        id=98765432,
        status="UPCOMING",
        date=datetime(2026, 11, 14, 20, 0, 0, tzinfo=TZ),
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=0,
        away_goals=0,
        orders_given=True,
    )
    chpp1 = _make_mock_chpp(matches=[upcoming], live_matches=[])
    status1 = HattrickClient(chpp_client=chpp1, now_fn=lambda: now_imminent).fetch_status()
    assert chpp1.xml_live.call_count == 1
    assert status1["state"] == "SCHEDULED"
    assert status1["live"]["is_live"] is False

    # 2. include_live=False suppresses xml_live even when ONGOING
    now_live = datetime(2026, 11, 14, 20, 15, 0, tzinfo=TZ)
    ongoing = SimpleNamespace(
        id=98765432,
        status="ONGOING",
        date=datetime(2026, 11, 14, 20, 0, 0, tzinfo=TZ),
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=1,
        away_goals=0,
        orders_given=True,
    )
    chpp2 = _make_mock_chpp(matches=[ongoing])
    status2 = HattrickClient(chpp_client=chpp2, now_fn=lambda: now_live).fetch_status(include_live=False)
    chpp2.xml_live.assert_not_called()
    assert status2["state"] == "LIVE"
    assert status2["live"]["is_live"] is False

    # 3. IDLE state when matches=[]
    chpp3 = _make_mock_chpp(matches=[])
    status3 = HattrickClient(chpp_client=chpp3, now_fn=lambda: now_live).fetch_status()
    assert status3["state"] == "IDLE"
    assert status3["next_match"] is None
    chpp3.xml_live.assert_not_called()

    # 4. Non-live FINISHED state when only a FINISHED match exists
    finished = SimpleNamespace(
        id=710001,
        status="FINISHED",
        date=datetime(2026, 11, 7, 20, 0, 0, tzinfo=TZ),
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=222222, name="Rival FC"),
        home_goals=3,
        away_goals=0,
        orders_given=True,
    )
    chpp4 = _make_mock_chpp(matches=[finished])
    status4 = HattrickClient(chpp_client=chpp4, now_fn=lambda: now_live).fetch_status()
    assert status4["state"] == "FINISHED"
    assert status4["next_match"] is None
    chpp4.xml_live.assert_not_called()


def test_fetch_status_live_match_finished_and_event_sorting():
    now = datetime(2026, 11, 14, 21, 50, 0, tzinfo=TZ)
    ongoing = SimpleNamespace(
        id=98765432,
        status="ONGOING",
        date=datetime(2026, 11, 14, 20, 0, 0, tzinfo=TZ),
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=1,
        away_goals=0,
        orders_given=True,
    )
    # 1. Finished via match_part >= 5 with unsorted events
    live_match_part = SimpleNamespace(
        id=98765432,
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=1,
        away_goals=0,
        next_event_minute=None,
        events=[
            SimpleNamespace(index=2, minute=88, match_part=2, key="115_1", text="Goal"),
            SimpleNamespace(index=1, minute=12, match_part=1, key="510_0", text="Yellow"),
            SimpleNamespace(index=3, minute=90, match_part=5, key="20", text="Full time"),
        ],
    )
    chpp1 = _make_mock_chpp(matches=[ongoing], live_matches=[live_match_part])
    status1 = HattrickClient(chpp_client=chpp1, now_fn=lambda: now).fetch_status()
    assert status1["state"] == "FINISHED"
    assert status1["live"]["is_live"] is False
    assert [e["id"] for e in status1["live"]["events"]] == [1, 2, 3]
    assert status1["live"]["last_event_id"] == 3

    # 2. Finished via minute >= 90 fallback (match_part=2, next_event_minute=None)
    live_match_min = SimpleNamespace(
        id=98765432,
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=1,
        away_goals=0,
        next_event_minute=None,
        events=[SimpleNamespace(index=1, minute=90, match_part=2, key="20", text="End")],
    )
    chpp2 = _make_mock_chpp(matches=[ongoing], live_matches=[live_match_min])
    status2 = HattrickClient(chpp_client=chpp2, now_fn=lambda: now).fetch_status()
    assert status2["state"] == "FINISHED"
    assert status2["live"]["is_live"] is False


def test_fetch_match_orders_raw_xml_fallback():
    chpp = MagicMock()
    chpp.xml_match_orders.side_effect = ValueError("empty int")
    chpp.request.return_value = ET.fromstring(
        """<HattrickData>
            <MatchData>
                <Attitude>-1</Attitude>
                <TacticType>4</TacticType>
                <Positions><Player/><Player/></Positions>
                <SetPieces><PlayerID>1001</PlayerID></SetPieces>
                <Captain><PlayerID>1002</PlayerID></Captain>
                <PlayerOrders><PlayerOrder/></PlayerOrders>
            </MatchData>
        </HattrickData>"""
    )

    orders = _fetch_match_orders(chpp, 98765432, 123456)
    assert orders is not None
    assert orders.available is True
    assert orders.attitude == -1
    assert orders.tactic_type == 4
    assert len(orders.lineup.positions) == 2
    assert orders.lineup.set_pieces.id == 1001
    assert orders.lineup.captain.id == 1002
    assert len(orders.player_orders) == 1
    chpp.request.assert_called_once_with(
        file="matchorders",
        version="3.1",
        actionType="view",
        matchID=98765432,
        teamID=123456,
        sourceSystem="Hattrick",
    )

    # Empty XML without Attitude or TacticType returns None
    chpp.request.return_value = ET.fromstring("<HattrickData/>")
    assert _fetch_match_orders(chpp, 98765432, 123456) is None


def test_formatting_helpers_edge_cases():
    # _to_datetime
    ht_dt = _to_datetime(SimpleNamespace(datetime=datetime(2026, 11, 14, 19, 0, tzinfo=ZoneInfo("UTC"))), TZ)
    assert ht_dt is not None
    assert ht_dt.hour == 20
    assert ht_dt.tzinfo == TZ

    naive_dt = _to_datetime(datetime(2026, 11, 14, 20, 0), TZ)
    assert naive_dt is not None
    assert naive_dt.tzinfo == TZ

    z_dt = _to_datetime("2026-11-14T19:00:00Z", TZ)
    assert z_dt is not None
    assert z_dt.hour == 20
    assert z_dt.tzinfo == TZ

    str_dt = _to_datetime("2026-11-14 20:00:00", TZ)
    assert str_dt is not None
    assert str_dt.hour == 20
    assert str_dt.tzinfo == TZ

    assert _to_datetime("", TZ) is None
    assert _to_datetime("not-a-date", TZ) is None
    assert _to_datetime(None, TZ) is None

    # _select_team
    td_multi = SimpleNamespace(
        teams=[
            SimpleNamespace(id=1, is_primary_club=False),
            SimpleNamespace(id=2, is_primary_club=True),
        ]
    )
    assert _select_team(td_multi, 1).id == 1
    assert _select_team(td_multi, None).id == 2
    assert _select_team(td_multi, 999).id == 2

    td_no_primary = SimpleNamespace(
        teams=[
            SimpleNamespace(id=10, is_primary_club=False),
            SimpleNamespace(id=20, is_primary_club=False),
        ]
    )
    assert _select_team(td_no_primary, None).id == 10

    with pytest.raises(ValueError):
        _select_team(SimpleNamespace(teams=[]), None)

    # classify_event_type
    assert classify_event_type("115_1") == "GOAL"
    assert classify_event_type("285_0") == "GOAL"
    assert classify_event_type("95") == "INJURY"
    assert classify_event_type(None) == "INFO"
    assert classify_event_type("bad") == "INFO"

    # _format_health_and_cards
    assert _format_health_and_cards(0, 0) == "Bruised"
    assert _format_health_and_cards(3, 2) == "Injured +3w, 2Y"
    assert _format_health_and_cards(-1, 3) == "Healthy, Suspended (Red/3Y)"

    # hattrick_season_week
    assert hattrick_season_week(datetime(1990, 1, 1, tzinfo=ZoneInfo("UTC"))) == (1, 1)
    assert hattrick_season_week(datetime(1998, 1, 12, tzinfo=ZoneInfo("UTC"))) == (2, 1)


def test_scouting_sector_deltas_away_fixture_and_squad_sorting():
    now = datetime(2026, 11, 13, 19, 0, 0, tzinfo=TZ)
    team = SimpleNamespace(
        id=123456,
        name="My Team",
        league=SimpleNamespace(name="Nederland"),
        league_level_unit=SimpleNamespace(id=555, name="V.123"),
        arena=SimpleNamespace(name="My Arena"),
    )

    # 1. Scouting mirrored deltas + away fixture + power rating fallback
    our_snaps = [
        {
            "match_id": 1,
            "date": "2026-11-07 20:00",
            "competition": "League",
            "venue": "Home",
            "opponent": "A (1)",
            "goals_for": 2,
            "goals_against": 1,
            "formation": "3-5-2",
            "tactic": "Normal",
            "set_pieces_taker": "-",
            "ratings": {
                "midfield": 28,
                "right_def": 24,
                "mid_def": 20,
                "left_def": 20,
                "right_att": 20,
                "mid_att": 20,
                "left_att": 20,
            },
        }
    ]
    opp_snaps = [
        {
            "match_id": 2,
            "date": "2026-11-07 20:00",
            "competition": "League",
            "venue": "Away",
            "opponent": "B (2)",
            "goals_for": 1,
            "goals_against": 1,
            "formation": "4-4-2",
            "tactic": "Normal",
            "set_pieces_taker": "-",
            "ratings": {
                "midfield": 24,
                "right_def": 20,
                "mid_def": 20,
                "left_def": 20,
                "right_att": 20,
                "mid_att": 20,
                "left_att": 20,
            },
        }
    ]
    opp_ctx = {
        "is_home_next": False,
        "opponent_id": 654321,
        "opponent_name": "FC Rival",
        "opponent_snapshots": opp_snaps,
        "opponent_team": SimpleNamespace(
            trainer=None,
            power_rating=SimpleNamespace(value=950),
            number_of_undefeated=4,
            league_level_unit=None,
        ),
        "match_orders": None,
    }
    next_match = SimpleNamespace(
        id=98765432,
        type=1,
        date=datetime(2026, 11, 14, 20, 0, 0, tzinfo=TZ),
        orders_given=True,
    )
    scouting_md = render_scouting_markdown(now, 96, 5, team, next_match, opp_ctx, our_snaps, TZ)
    assert "| **Venue** | Away |" in scouting_md
    assert "950" in scouting_md
    midfield_line = next(line for line in scouting_md.splitlines() if line.startswith("| Midfield |"))
    right_def_line = next(
        line for line in scouting_md.splitlines() if line.startswith("| Right Defence (vs Opp Left Att) |")
    )
    assert "+1.00 (+4)" in midfield_line
    assert "+1.00 (+4)" in right_def_line

    # 2. Squad shirt-number sorting (unassigned >= 100 sorted after numbered players)
    def _make_player(pid: int, num: int, first: str, last: str) -> SimpleNamespace:
        return SimpleNamespace(
            id=pid,
            number=num,
            first_name=first,
            last_name=last,
            age=20,
            age_days=0,
            tsi=100,
            form=6,
            specialty=0,
            experience=3,
            leadership=4,
            loyalty=5,
            mother_club_bonus=False,
            transfer_listed=False,
            injury_level=-1,
            cards=0,
            salary=500,
            agreeability=3,
            aggressiveness=3,
            honesty=3,
            career_goals=0,
            career_hattricks=0,
            last_match=None,
            player_skills=SimpleNamespace(
                stamina=6, keeper=1, defender=4, playmaker=5, winger=4, passing=4, scorer=4, set_pieces=3
            ),
        )

    squad_md = render_squad_markdown(
        now,
        96,
        5,
        team,
        [_make_player(1, 100, "Unassigned", "One"), _make_player(2, 7, "Seven", "Two")],
        SimpleNamespace(
            training_type=8,
            training_level=100,
            stamina_training_part=10,
            trainer=SimpleNamespace(name="Coach"),
            morale=5,
            self_confidence=5,
            experience=SimpleNamespace(
                _442=8, _352=7, _451=4, _343=3, _433=3, _532=3, _541=3, _523=3, _550=3, _253=3
            ),
        ),
        None,
    )
    assert squad_md.index("Seven Two") < squad_md.index("Unassigned One")
    assert "| - | Unassigned One" in squad_md

    # 3. Series schedule filtering excludes matches not involving our team
    fixtures = SimpleNamespace(
        matches=[
            SimpleNamespace(
                round=1,
                date=datetime(2026, 11, 7, 14, 0, tzinfo=TZ),
                home_team=SimpleNamespace(id=123456, name="My Team"),
                away_team=SimpleNamespace(id=999999, name="Other FC"),
                home_goals=2,
                away_goals=0,
            ),
            SimpleNamespace(
                round=1,
                date=datetime(2026, 11, 7, 14, 0, tzinfo=TZ),
                home_team=SimpleNamespace(id=999999, name="Other FC"),
                away_team=SimpleNamespace(id=888888, name="Third FC"),
                home_goals=1,
                away_goals=1,
            ),
        ]
    )
    series_md = render_series_markdown(now, 96, 5, team, None, fixtures, [], None, TZ)
    assert "Other FC" in series_md
    assert "Third FC" not in series_md


def test_auth_client_and_cli_error_paths(monkeypatch):
    # 1. Incomplete OAuth responses raise RuntimeError
    with patch("custom_components.hometrick.auth.CHPP") as mock_cls:
        inst = mock_cls.return_value
        inst.get_auth.return_value = {}
        with pytest.raises(RuntimeError):
            get_auth_url("ck", "cs")

        inst.get_access_token.return_value = {}
        with pytest.raises(RuntimeError):
            exchange_pin("ck", "cs", "rt", "rs", "123")

    # 2. HattrickClient without credentials or chpp_client raises ValueError
    with pytest.raises(ValueError):
        HattrickClient()

    # 3. Missing credentials in CLI entrypoints return 1
    for var in (
        "CHPP_CONSUMER_KEY",
        "CHPP_CONSUMER_SECRET",
        "CHPP_ACCESS_TOKEN",
        "CHPP_ACCESS_TOKEN_SECRET",
        "HATTRICK_LANG",
    ):
        monkeypatch.delenv(var, raising=False)

    monkeypatch.delenv("HOMETRICK_PROXY_URL", raising=False)
    with (
        patch("cli.auth_cli.load_dotenv"),
        patch("cli.auth_cli.default_proxy_url", return_value=""),
    ):
        assert auth_cli.main() == 1
    with (
        patch("cli.export_md.load_dotenv"),
        patch("cli.export_md.default_proxy_url", return_value=""),
    ):
        assert export_md.main([]) == 1

    # 4. Empty PIN in auth_cli returns 1
    monkeypatch.setenv("CHPP_CONSUMER_KEY", "ck")
    monkeypatch.setenv("CHPP_CONSUMER_SECRET", "cs")
    with (
        patch("cli.auth_cli.load_dotenv"),
        patch(
            "cli.auth_cli.get_auth_url",
            return_value={"url": "https://ht/auth", "request_token": "rt", "request_token_secret": "rs"},
        ),
        patch("builtins.input", return_value="   "),
    ):
        assert auth_cli.main() == 1

    # 5. export_md forwards --lang
    monkeypatch.setenv("CHPP_ACCESS_TOKEN", "at")
    monkeypatch.setenv("CHPP_ACCESS_TOKEN_SECRET", "as")
    with (
        patch("cli.export_md.load_dotenv"),
        patch("cli.export_md.HattrickClient") as mock_client_cls,
    ):
        mock_client_cls.return_value.export_markdown.return_value = {
            "squad": "01_squad_and_training.md",
            "scouting": "02_next_match_scouting.md",
        }
        assert export_md.main(["--lang", "es"]) == 0
        assert mock_client_cls.return_value.export_markdown.call_args.kwargs["language"] == "es"


def test_scouting_filters_non_hattrick_matches_and_guards_team_mismatch():
    from custom_components.hometrick.formatting import partition_matches
    from custom_components.hometrick.reports.fetch import _build_match_snapshot, _recent_finished_matches

    ht_match = SimpleNamespace(
        id=776194114,
        status="FINISHED",
        source_system="Hattrick",
        date=datetime(2026, 12, 2, 12, 0, 0, tzinfo=TZ),
    )
    hto_match = SimpleNamespace(
        id=42949112,
        status="FINISHED",
        source_system="HTOIntegrated",
        date=datetime(2026, 12, 4, 12, 0, 0, tzinfo=TZ),
    )
    unset_source_match = SimpleNamespace(
        id=773747804,
        status="FINISHED",
        date=datetime(2026, 11, 28, 14, 0, 0, tzinfo=TZ),
    )

    recent = _recent_finished_matches([ht_match, hto_match, unset_source_match], TZ, 5)
    assert [match.id for match in recent] == [776194114, 773747804]

    # Sensor partitioning still includes HTOIntegrated matches.
    _, _, last_finished = partition_matches([ht_match, hto_match], TZ)
    assert last_finished is hto_match

    # Snapshot builder rejects matches where focus_team_id did not play.
    chpp = MagicMock()
    chpp.xml_match_details.return_value = SimpleNamespace(
        match=SimpleNamespace(
            home_team=SimpleNamespace(id=138137, name="Geylang United"),
            away_team=SimpleNamespace(id=999999, name="Other FC"),
            date=datetime(2005, 8, 21, 4, 30, 0, tzinfo=TZ),
            type=1,
        )
    )
    assert _build_match_snapshot(chpp, TZ, 1581007, hto_match) is None


def test_youth_promote_in_reads_raw_xml_and_avoids_bool():
    import xml.etree.ElementTree as ElementTree
    from custom_components.hometrick.reports.squad import _format_promote_in

    with_days = SimpleNamespace(
        can_be_promoted_in=False,
        _data=ElementTree.fromstring("<YouthPlayer><CanBePromotedIn>42</CanBePromotedIn></YouthPlayer>"),
    )
    already_eligible = SimpleNamespace(
        can_be_promoted_in=False,
        _data=ElementTree.fromstring("<YouthPlayer><CanBePromotedIn>-1</CanBePromotedIn></YouthPlayer>"),
    )
    bool_only = SimpleNamespace(can_be_promoted_in=False)
    int_only = SimpleNamespace(can_be_promoted_in=15)

    assert _format_promote_in(with_days) == "42"
    assert _format_promote_in(already_eligible) == "0"
    assert _format_promote_in(bool_only) == "-"
    assert _format_promote_in(int_only) == "15"


def test_scouting_filters_stale_matches_and_renders_last_match_review(tmp_path):
    from custom_components.hometrick.reports.fetch import _build_match_snapshot, _recent_finished_matches

    now = datetime(2026, 12, 5, 20, 0, tzinfo=TZ)
    recent_match = SimpleNamespace(
        id=776194114,
        status="FINISHED",
        source_system="Hattrick",
        date=datetime(2026, 12, 2, 12, 0, tzinfo=TZ),
    )
    ancient_match = SimpleNamespace(
        id=42949112,
        status="FINISHED",
        source_system="Hattrick",
        date=datetime(2005, 8, 21, 4, 30, tzinfo=TZ),
    )
    recent_list = _recent_finished_matches([recent_match, ancient_match], TZ, 5, reference_time=now)
    assert [match.id for match in recent_list] == [776194114]

    chpp = _make_mock_chpp(matches=[])
    chpp.xml_matches.side_effect = lambda team_id=None: (
        SimpleNamespace(
            team=SimpleNamespace(
                matches=[
                    SimpleNamespace(
                        id=710001,
                        status="FINISHED",
                        source_system="Hattrick",
                        date=datetime(2026, 11, 7, 20, 0, tzinfo=TZ),
                        home_team=SimpleNamespace(id=123456, name="My Team"),
                        away_team=SimpleNamespace(id=222222, name="Rival FC"),
                    ),
                    ancient_match,
                    SimpleNamespace(
                        id=710002,
                        status="UPCOMING",
                        source_system="Hattrick",
                        date=datetime(2026, 11, 14, 20, 0, tzinfo=TZ),
                        home_team=SimpleNamespace(id=123456, name="My Team"),
                        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
                        orders_given=True,
                    ),
                ]
            )
        )
        if team_id == 123456
        else SimpleNamespace(
            team=SimpleNamespace(
                matches=[
                    SimpleNamespace(
                        id=720001,
                        status="FINISHED",
                        source_system="Hattrick",
                        date=datetime(2026, 11, 7, 20, 0, tzinfo=TZ),
                    )
                ]
            )
        )
    )

    def _rich_match_details(match_id: int, **_kwargs):
        if match_id == 42949112:
            return SimpleNamespace(
                match=SimpleNamespace(
                    id=42949112,
                    type=1,
                    date=datetime(2005, 8, 21, 4, 30, tzinfo=TZ),
                    home_team=SimpleNamespace(
                        id=123456,
                        name="My Team",
                        goals=5,
                        formation="4-4-2",
                        tactic_type=0,
                        tactic_skill=0,
                        ratings=SimpleNamespace(
                            midfield=40,
                            right_defense=40,
                            mid_defense=40,
                            left_defense=40,
                            right_attack=40,
                            mid_attack=40,
                            left_attack=40,
                        ),
                    ),
                    away_team=SimpleNamespace(id=999, name="Ancient FC", goals=0),
                )
            )
        if match_id == 720001:
            return SimpleNamespace(
                match=SimpleNamespace(
                    id=720001,
                    type=1,
                    date=datetime(2026, 11, 7, 20, 0, tzinfo=TZ),
                    home_team=SimpleNamespace(
                        id=654321,
                        name="FC Opponent",
                        goals=2,
                        formation="3-5-2",
                        tactic_type=3,
                        tactic_skill=10,
                        ratings=SimpleNamespace(
                            midfield=24,
                            right_defense=22,
                            mid_defense=26,
                            left_defense=21,
                            right_attack=18,
                            mid_attack=25,
                            left_attack=19,
                        ),
                    ),
                    away_team=SimpleNamespace(id=999, name="Other", goals=1),
                )
            )
        return SimpleNamespace(
            match=SimpleNamespace(
                id=710001,
                type=1,
                date=datetime(2026, 11, 7, 20, 0, tzinfo=TZ),
                home_team=SimpleNamespace(
                    id=123456,
                    name="My Team",
                    goals=3,
                    formation="3-5-2",
                    tactic_type=4,
                    tactic_skill=11,
                    team_attitude=-1,
                    chances=SimpleNamespace(left=2, center=3, right=1, special_events=1, other=0),
                    ratings=SimpleNamespace(
                        midfield=28,
                        right_defense=24,
                        mid_defense=27,
                        left_defense=23,
                        right_attack=26,
                        mid_attack=24,
                        left_attack=25,
                    ),
                ),
                away_team=SimpleNamespace(
                    id=222222,
                    name="Rival FC",
                    goals=1,
                    formation="4-4-2",
                    tactic_type=2,
                    tactic_skill=12,
                    team_attitude=None,
                    chances=SimpleNamespace(left=1, center=0, right=2, special_events=0, other=1),
                    ratings=SimpleNamespace(
                        midfield=18,
                        right_defense=20,
                        mid_defense=21,
                        left_defense=19,
                        right_attack=17,
                        mid_attack=16,
                        left_attack=18,
                    ),
                ),
                possession=SimpleNamespace(
                    first_half_home=58,
                    first_half_away=42,
                    second_half_home=61,
                    second_half_away=39,
                ),
                events=[
                    SimpleNamespace(
                        minute=14,
                        match_part=1,
                        type_id=100,
                        text="<b>Jan Jansen</b> scored a goal!",
                        subject_team_id=123456,
                    ),
                    SimpleNamespace(
                        minute=33,
                        match_part=1,
                        type_id=200,
                        text="Routine missed chance",
                        subject_team_id=222222,
                    ),
                    SimpleNamespace(
                        minute=60,
                        match_part=2,
                        type_id=350,
                        text="Substitution for My Team",
                        subject_team_id=123456,
                    ),
                    SimpleNamespace(
                        minute=75,
                        match_part=2,
                        type_id=510,
                        text="Yellow card for Rival Defender",
                        subject_team_id=222222,
                    ),
                ],
            )
        )

    chpp.xml_match_details.side_effect = _rich_match_details
    assert _build_match_snapshot(chpp, TZ, 123456, ancient_match, reference_time=datetime(2026, 11, 13, 19, 0, tzinfo=TZ)) is None

    client = HattrickClient(chpp_client=chpp, now_fn=lambda: datetime(2026, 11, 13, 19, 0, tzinfo=TZ))
    paths = client.export_markdown(output_dir=tmp_path, language="en")
    scouting_text = paths["scouting"].read_text(encoding="utf-8")

    assert "42949112" not in scouting_text
    assert "## 5. Last Match Review — My Team 3-1 Rival FC" in scouting_text
    assert "4-4-2" in scouting_text
    assert "Counter-attacks (12 (magnificent))" in scouting_text
    assert "Play it Cool (PIC)" in scouting_text
    assert "58% / 61%" in scouting_text
    assert "42% / 39%" in scouting_text
    assert "2 / 3 / 1 / 1 / 0" in scouting_text
    assert "1 / 0 / 2 / 0 / 1" in scouting_text
    assert "14' (My Team) Jan Jansen scored a goal!" in scouting_text
    assert "60' (My Team) Substitution for My Team" in scouting_text
    assert "75' (Rival FC) Yellow card for Rival Defender" in scouting_text
    assert "Routine missed chance" not in scouting_text


def test_last_match_review_fallback_events_when_event_list_empty():
    from custom_components.hometrick.i18n import default_translator
    from custom_components.hometrick.reports.fetch import _build_last_match_review

    translator = default_translator()
    match_data = SimpleNamespace(
        id=710009,
        type=1,
        home_team=SimpleNamespace(id=10, name="Home FC", goals=1, formation="3-5-2", tactic_type=0, tactic_skill=0),
        away_team=SimpleNamespace(id=20, name="Away FC", goals=0, formation="4-4-2", tactic_type=0, tactic_skill=0),
        goals=[SimpleNamespace(player_name="Striker", team_id=10, home_goals_after=1, away_goals_after=0, minute=22, match_part=1)],
        bookings=[SimpleNamespace(player_name="Defender", team_id=20, type=2, minute=55, match_part=2)],
        injuries=[SimpleNamespace(player_name="Keeper", team_id=10, type=1, minute=80, match_part=2)],
        events=[],
    )
    review = _build_last_match_review(
        match_data,
        datetime(2026, 11, 7, 20, 0, tzinfo=TZ),
        True,
        match_data.home_team,
        match_data.away_team,
        translator,
    )
    assert review["events"] == [
        "22' Home FC: Goal Striker (1-0)",
        "55' Away FC: Red card Defender",
        "80' Home FC: Injury Keeper",
    ]


def test_fetch_lineup_roles_uses_starting_lineup_and_tracks_changes():
    from custom_components.hometrick.reports.fetch import _fetch_lineup_roles

    chpp = MagicMock()
    chpp.xml_match_lineup.return_value = SimpleNamespace(
        team=SimpleNamespace(
            starting_lineup=[
                SimpleNamespace(id=101, role_id=17, first_name="Breogan", last_name="Silva"),
                SimpleNamespace(id=102, role_id=18, first_name="Cap", last_name="One"),
            ],
            lineup=[
                SimpleNamespace(id=201, role_id=17, first_name="Urgain", last_name="Artolatxipi"),
                SimpleNamespace(id=102, role_id=18, first_name="Cap", last_name="One"),
            ],
        )
    )
    sp_taker, captain = _fetch_lineup_roles(chpp, 773747806, 1581007)
    assert sp_taker == "Breogan Silva (#101) -> Urgain Artolatxipi (#201)"
    assert captain == "Cap One (#102)"

    chpp.xml_match_lineup.return_value = SimpleNamespace(
        team=SimpleNamespace(
            starting_lineup=[
                SimpleNamespace(id=101, role_id=17, first_name="Breogan", last_name="Silva"),
            ],
            lineup=[],
        )
    )
    sp_only_start, cap_missing = _fetch_lineup_roles(chpp, 773747806, 1581007)
    assert sp_only_start == "Breogan Silva (#101)"
    assert cap_missing == "-"


def test_fetch_status_enriches_economy_training_and_league_table():
    chpp = _make_mock_chpp(matches=[])
    chpp.xml_economy.return_value = SimpleNamespace(
        team=SimpleNamespace(
            cash=12500000,
            expected_cash=11000000,
            income_sum=1000000,
            costs_sum=2500000,
            supporters_popularity=8,
        )
    )
    chpp.xml_training.return_value = SimpleNamespace(
        training_type=4,
        training_level=100,
        stamina_training_part=15,
        morale=9,
        self_confidence=6,
    )
    chpp.xml_league_details.return_value = SimpleNamespace(
        teams=[
            SimpleNamespace(
                id=654321,
                name="FC Opponent",
                position=2,
                matches_played=6,
                points=12,
                goals_for=11,
                goals_against=7,
            ),
            SimpleNamespace(
                id=123456,
                name="My Team",
                position=1,
                matches_played=6,
                points=18,
                goals_for=19,
                goals_against=3,
            ),
        ]
    )
    client = HattrickClient(
        chpp_client=chpp,
        now_fn=lambda: datetime(2026, 11, 14, 12, 0, tzinfo=TZ),
        language="en",
    )

    status = client.fetch_status()

    assert status["cash_eur"] == 1250000
    assert status["expected_cash_eur"] == 1100000
    assert status["weekly_net_eur"] == -150000
    assert status["team_spirit"].startswith("9 (")
    assert status["confidence"].startswith("6 (")
    assert status["training"]["type_id"] == 4
    assert status["training"]["intensity"] == 100
    assert status["training"]["stamina_part"] == 15
    assert [row["team_id"] for row in status["league_table"]] == [123456, 654321]
    assert status["league_table"][0]["points"] == 18


def test_fetch_status_live_fast_path_polls_only_xml_live_until_finished():
    kickoff = datetime(2026, 11, 14, 20, 0, tzinfo=TZ)
    current_time = [datetime(2026, 11, 14, 20, 12, tzinfo=TZ)]
    ongoing = SimpleNamespace(
        id=98765432,
        status="ONGOING",
        date=kickoff,
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=0,
        away_goals=0,
        orders_given=True,
    )
    live_active_1 = SimpleNamespace(
        id=98765432,
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=1,
        away_goals=0,
        next_event_minute=25,
        events=[SimpleNamespace(index=1, minute=12, key=100, text="Goal 1-0!", match_part=1)],
    )
    live_active_2 = SimpleNamespace(
        id=98765432,
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=2,
        away_goals=0,
        next_event_minute=40,
        events=[
            SimpleNamespace(index=1, minute=12, key=100, text="Goal 1-0!", match_part=1),
            SimpleNamespace(index=2, minute=25, key=100, text="Goal 2-0!", match_part=1),
        ],
    )
    live_finished = SimpleNamespace(
        id=98765432,
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=2,
        away_goals=0,
        next_event_minute=None,
        events=[
            SimpleNamespace(index=1, minute=12, key=100, text="Goal 1-0!", match_part=1),
            SimpleNamespace(index=2, minute=25, key=100, text="Goal 2-0!", match_part=1),
            SimpleNamespace(index=3, minute=90, key=599, text="Full time!", match_part=5),
        ],
    )
    chpp = _make_mock_chpp(matches=[ongoing])
    chpp.xml_live.side_effect = [
        SimpleNamespace(matches=[live_active_1]),
        SimpleNamespace(matches=[live_active_2]),
        SimpleNamespace(matches=[live_finished]),
    ]
    client = HattrickClient(chpp_client=chpp, now_fn=lambda: current_time[0], language="en")

    # 1. First poll enters live mode (full fetch + xml_live).
    status1 = client.fetch_status()
    assert status1["state"] == "LIVE"
    assert status1["live"]["home_goals"] == 1
    assert chpp.xml_team_details.call_count == 1
    assert chpp.xml_live.call_count == 1

    # 2. Second live poll uses fast path: ONLY xml_live is called.
    current_time[0] = datetime(2026, 11, 14, 20, 26, tzinfo=TZ)
    status2 = client.fetch_status()
    assert status2["state"] == "LIVE"
    assert status2["live"]["home_goals"] == 2
    assert status2["cash_eur"] == status1["cash_eur"]
    assert chpp.xml_team_details.call_count == 1
    assert chpp.xml_league_details.call_count == 1
    assert chpp.xml_economy.call_count == 1
    assert chpp.xml_training.call_count == 1
    assert chpp.xml_matches.call_count == 1
    assert chpp.xml_live.call_count == 2

    # 3. Final whistle detected via fast path; clears live cache.
    current_time[0] = datetime(2026, 11, 14, 21, 50, tzinfo=TZ)
    status3 = client.fetch_status()
    assert status3["state"] == "FINISHED"
    assert status3["live"]["is_live"] is False
    assert chpp.xml_team_details.call_count == 1
    assert chpp.xml_live.call_count == 3

    # 4. Next idle poll after match finishes does a full refresh.
    current_time[0] = datetime(2026, 11, 14, 22, 5, tzinfo=TZ)
    chpp.xml_matches.side_effect = lambda **_kwargs: SimpleNamespace(
        team=SimpleNamespace(id=123456, matches=[])
    )
    status4 = client.fetch_status()
    assert status4["state"] == "IDLE"
    assert chpp.xml_team_details.call_count == 2
    assert chpp.xml_economy.call_count == 2
    assert chpp.xml_live.call_count == 3


def test_fetch_status_pre_match_fast_path_falls_back_after_grace_window():
    kickoff = datetime(2026, 11, 14, 20, 0, tzinfo=TZ)
    current_time = [datetime(2026, 11, 14, 19, 58, tzinfo=TZ)]
    upcoming = SimpleNamespace(
        id=98765432,
        status="UPCOMING",
        date=kickoff,
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=0,
        away_goals=0,
        orders_given=True,
    )
    chpp = _make_mock_chpp(matches=[upcoming], live_matches=[])
    client = HattrickClient(chpp_client=chpp, now_fn=lambda: current_time[0], language="en")

    # 1. Enters pre-match window (full fetch + xml_live).
    status1 = client.fetch_status()
    assert status1["state"] == "SCHEDULED"
    assert chpp.xml_team_details.call_count == 1
    assert chpp.xml_live.call_count == 1

    # 2. Still before kickoff -> fast path hits only xml_live.
    current_time[0] = datetime(2026, 11, 14, 19, 59, tzinfo=TZ)
    status2 = client.fetch_status()
    assert status2["state"] == "SCHEDULED"
    assert chpp.xml_team_details.call_count == 1
    assert chpp.xml_live.call_count == 2

    # 3. 20 min past kickoff with no live data -> falls back to full refresh.
    current_time[0] = datetime(2026, 11, 14, 20, 20, tzinfo=TZ)
    client.fetch_status()
    assert chpp.xml_team_details.call_count == 2


def test_export_markdown_caches_finished_match_details_and_lineups(tmp_path):
    finished = SimpleNamespace(
        id=710001,
        status="FINISHED",
        date=datetime(2026, 11, 7, 20, 0, tzinfo=TZ),
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=2,
        away_goals=1,
        orders_given=True,
    )
    upcoming = SimpleNamespace(
        id=98765432,
        status="UPCOMING",
        date=datetime(2026, 11, 14, 20, 0, tzinfo=TZ),
        home_team=SimpleNamespace(id=123456, name="My Team"),
        away_team=SimpleNamespace(id=654321, name="FC Opponent"),
        home_goals=0,
        away_goals=0,
        orders_given=True,
    )
    chpp = _make_mock_chpp(matches=[finished, upcoming])
    chpp.xml_match_lineup.return_value = SimpleNamespace(
        team=SimpleNamespace(starting_lineup=[], lineup=[])
    )
    client = HattrickClient(
        chpp_client=chpp,
        now_fn=lambda: datetime(2026, 11, 10, 12, 0, tzinfo=TZ),
        language="en",
    )

    client.export_markdown(output_dir=tmp_path)
    first_details_calls = chpp.xml_match_details.call_count
    first_lineup_calls = chpp.xml_match_lineup.call_count
    assert first_details_calls > 0
    assert first_lineup_calls > 0

    # Second export reuses cached immutable finished-match details and lineups.
    client.export_markdown(output_dir=tmp_path)
    assert chpp.xml_match_details.call_count == first_details_calls
    assert chpp.xml_match_lineup.call_count == first_lineup_calls


def test_proxy_oauth_helpers_call_worker_endpoints():
    proxy_url = "https://hometrick-proxy.example.workers.dev/"
    fake_request_response = MagicMock()
    fake_request_response.json.return_value = {
        "url": "https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=req1&scope=",
        "request_token": "req1",
        "request_token_secret": "reqsec1",
    }
    fake_access_response = MagicMock()
    fake_access_response.json.return_value = {
        "access_token": "acc1",
        "access_token_secret": "accsec1",
    }

    with patch(
        "custom_components.hometrick.auth.requests.post",
        side_effect=[fake_request_response, fake_access_response],
    ) as mock_post:
        auth = get_auth_url(proxy_url=proxy_url)
        tokens = exchange_pin(
            request_token=auth["request_token"],
            request_token_secret=auth["request_token_secret"],
            pin=" 123456 ",
            proxy_url=proxy_url,
        )

    assert auth["request_token"] == "req1"
    assert auth["request_token_secret"] == "reqsec1"
    assert "oauth_token=req1" in auth["url"]
    assert tokens["access_token"] == "acc1"
    assert tokens["access_token_secret"] == "accsec1"
    assert mock_post.call_count == 2
    assert mock_post.call_args_list[0].args[0] == (
        "https://hometrick-proxy.example.workers.dev/oauth/request_token"
    )
    req_headers = mock_post.call_args_list[0].kwargs["headers"]
    assert req_headers["X-HomeTrick-Client"].startswith("hometrick/")
    assert req_headers["X-HomeTrick-Client"].endswith(" (cli)")
    assert req_headers["X-HomeTrick-Timestamp"].isdigit()
    assert len(req_headers["X-HomeTrick-Signature"]) == 64
    assert mock_post.call_args_list[1].args[0] == (
        "https://hometrick-proxy.example.workers.dev/oauth/access_token"
    )
    acc_headers = mock_post.call_args_list[1].kwargs["headers"]
    assert acc_headers["X-HomeTrick-Client"] == req_headers["X-HomeTrick-Client"]
    assert len(acc_headers["X-HomeTrick-Signature"]) == 64
    assert mock_post.call_args_list[1].kwargs["json"] == {
        "request_token": "req1",
        "request_token_secret": "reqsec1",
        "pin": "123456",
    }


def test_proxy_chpp_routes_requests_and_headers():
    with pytest.raises(ValueError, match="Proxy mode requires"):
        HattrickClient(proxy_url="https://proxy.example.workers.dev")

    client = HattrickClient(
        access_token="user_tok",
        access_token_secret="user_sec",
        proxy_url="https://proxy.example.workers.dev/",
    )
    assert isinstance(client.chpp, ProxyCHPP)
    assert client.chpp.base_url == "https://proxy.example.workers.dev/chpp"

    client.chpp.open_session()
    assert client.chpp.session is not None
    assert client.chpp.session.headers["X-CHPP-Token"] == "user_tok"
    assert client.chpp.session.headers["X-CHPP-Token-Secret"] == "user_sec"
    assert client.chpp.session.auth is not None

    import requests

    prepared = requests.Request(
        "GET", "https://proxy.example.workers.dev/chpp?file=teamdetails&version=3.6"
    ).prepare()
    signed = client.chpp.session.auth(prepared)
    assert signed.headers["X-HomeTrick-Client"].startswith("hometrick/")
    assert signed.headers["X-HomeTrick-Timestamp"].isdigit()
    assert len(signed.headers["X-HomeTrick-Signature"]) == 64

    fake_response = SimpleNamespace(
        status_code=200,
        text="<HattrickData><FileName>teamdetails.xml</FileName><TeamID>123</TeamID></HattrickData>",
        url="https://proxy.example.workers.dev/chpp?file=teamdetails&version=3.6",
        encoding="UTF-8",
    )
    with patch.object(client.chpp.session, "get", return_value=fake_response) as mock_get:
        xml_root = client.chpp.request(file="teamdetails", version="3.6")

    mock_get.assert_called_once_with(
        "https://proxy.example.workers.dev/chpp",
        params={"file": "teamdetails", "version": "3.6"},
    )
    assert xml_root.findtext("TeamID") == "123"


def test_cli_entrypoints_proxy_mode(monkeypatch, tmp_path):
    monkeypatch.delenv("CHPP_CONSUMER_KEY", raising=False)
    monkeypatch.delenv("CHPP_CONSUMER_SECRET", raising=False)
    monkeypatch.setenv("HOMETRICK_PROXY_URL", "https://proxy.example.workers.dev")
    monkeypatch.setenv("CHPP_ACCESS_TOKEN", "acc_tok")
    monkeypatch.setenv("CHPP_ACCESS_TOKEN_SECRET", "acc_sec")

    with (
        patch("cli.auth_cli.load_dotenv"),
        patch(
            "cli.auth_cli.get_auth_url",
            return_value={
                "url": "https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=r1&scope=",
                "request_token": "r1",
                "request_token_secret": "s1",
            },
        ) as mock_get_auth,
        patch(
            "cli.auth_cli.exchange_pin",
            return_value={"access_token": "a1", "access_token_secret": "as1"},
        ) as mock_exchange,
        patch("builtins.input", return_value="999999"),
    ):
        assert auth_cli.main() == 0

    mock_get_auth.assert_called_once_with(
        consumer_key="",
        consumer_secret="",
        proxy_url="https://proxy.example.workers.dev",
    )
    mock_exchange.assert_called_once_with(
        consumer_key="",
        consumer_secret="",
        request_token="r1",
        request_token_secret="s1",
        pin="999999",
        proxy_url="https://proxy.example.workers.dev",
    )

    fake_client = MagicMock()
    fake_client.export_markdown.return_value = {
        "squad": tmp_path / "01_squad_and_training.md",
        "scouting": tmp_path / "02_next_match_scouting.md",
    }
    with (
        patch("cli.export_md.load_dotenv"),
        patch("cli.export_md.HattrickClient", return_value=fake_client) as mock_client_cls,
    ):
        assert export_md.main(["--out", str(tmp_path)]) == 0

    assert mock_client_cls.call_args.kwargs["proxy_url"] == "https://proxy.example.workers.dev"
    assert mock_client_cls.call_args.kwargs["consumer_key"] == ""
    assert mock_client_cls.call_args.kwargs["consumer_secret"] == ""
    assert mock_client_cls.call_args.kwargs["access_token"] == "acc_tok"
    assert mock_client_cls.call_args.kwargs["access_token_secret"] == "acc_sec"
