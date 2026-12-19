"""Tests for i18n locale parity, CHPP translations caching, and localised Markdown dossiers."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

from custom_components.hometrick.client import HattrickClient
from custom_components.hometrick.i18n import SUPPORTED_LANGS, build_translator, resolve_language
from custom_components.hometrick.reports.scouting import render_scouting_markdown
from custom_components.hometrick.reports.series import render_series_markdown
from custom_components.hometrick.reports.squad import render_squad_markdown

_COMPONENT_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "hometrick"
_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z0-9_]+\}")


def _extract_placeholders(text: str) -> set[str]:
    return set(_PLACEHOLDER_RE.findall(text))


def _flatten_dict(data: dict, prefix: str = "") -> dict[str, str]:
    flattened: dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flattened.update(_flatten_dict(value, full_key))
        else:
            flattened[full_key] = str(value)
    return flattened


def test_markdown_locale_files_have_matching_keys_and_placeholders() -> None:
    english = json.loads((_COMPONENT_DIR / "locales" / "en.json").read_text(encoding="utf-8"))
    assert english
    for lang in SUPPORTED_LANGS:
        data = json.loads((_COMPONENT_DIR / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
        assert set(data.keys()) == set(english.keys()), f"Key mismatch in locales/{lang}.json"
        for key, value in data.items():
            assert isinstance(value, str), f"Non-string value for {lang}.{key}"
            assert value.strip(), f"Empty value for {lang}.{key}"
            assert _extract_placeholders(value) == _extract_placeholders(english[key]), (
                f"Placeholder mismatch for {lang}.{key}"
            )


def test_ha_translations_match_strings_json_structure() -> None:
    strings = _flatten_dict(json.loads((_COMPONENT_DIR / "strings.json").read_text(encoding="utf-8")))
    for lang in SUPPORTED_LANGS:
        translations = _flatten_dict(
            json.loads((_COMPONENT_DIR / "translations" / f"{lang}.json").read_text(encoding="utf-8"))
        )
        assert set(translations.keys()) == set(strings.keys()), f"Key mismatch in translations/{lang}.json"
        for key, value in translations.items():
            assert value.strip(), f"Empty HA translation for {lang}.{key}"
            assert _extract_placeholders(value) == _extract_placeholders(strings[key]), (
                f"Placeholder mismatch in HA translations/{lang}.json for {key}"
            )


def test_resolve_language_precedence_and_fallback() -> None:
    assert resolve_language("es", SimpleNamespace(id=10, name="Nederlands")) == ("es", 6)
    assert resolve_language(None, SimpleNamespace(id=10, name="Nederlands")) == ("nl", 10)
    assert resolve_language(None, SimpleNamespace(id=51, name="Español Latinoamericano")) == ("es", 51)
    assert resolve_language(None, SimpleNamespace(id=999, name="Nederlands (België)")) == ("nl", 999)
    assert resolve_language(None, SimpleNamespace(id=77, name="Svenska")) == ("en", 77)
    assert resolve_language(None, SimpleNamespace(id=3, name="Deutsch")) == ("de", 3)
    assert resolve_language(None, SimpleNamespace(id=999, name="Català")) == ("ca", 999)
    assert resolve_language(None, SimpleNamespace(id=998, name="Galego")) == ("gl", 998)
    assert resolve_language(None, SimpleNamespace(id=997, name="Euskara")) == ("eu", 997)
    assert resolve_language(None, None) == ("en", 2)


def test_build_translator_overlays_chpp_translations_and_caches() -> None:
    texts = SimpleNamespace(
        skill_levels=[SimpleNamespace(value=7, value_name="bueno")],
        skill_sub_levels=[
            SimpleNamespace(value=0.0, value_name="muy bajo"),
            SimpleNamespace(value=0.25, value_name="bajo"),
            SimpleNamespace(value=0.5, value_name="alto"),
            SimpleNamespace(value=0.75, value_name="muy alto"),
        ],
        player_specialties=SimpleNamespace(list=[SimpleNamespace(value=2, label="Rápido")]),
        tactic_types=SimpleNamespace(list=[SimpleNamespace(value=2, label="Contraataque")]),
        training_types=SimpleNamespace(list=[SimpleNamespace(value=8, label="Jugadas")]),
        team_spirit=SimpleNamespace(list=[SimpleNamespace(value=5, label="calmados")]),
        confidence=SimpleNamespace(list=[SimpleNamespace(value=5, label="fuerte")]),
        fan_mood=SimpleNamespace(list=[SimpleNamespace(value=6, label="Contentos")]),
        team_attitude=SimpleNamespace(list=[SimpleNamespace(value=0, label="Normal")]),
    )
    chpp = MagicMock()
    chpp.xml_translations.return_value = SimpleNamespace(texts=texts)
    cache: dict = {}

    first_translator = build_translator(chpp, user_language=SimpleNamespace(id=6, name="Español"), cache=cache)
    second_translator = build_translator(chpp, user_language=SimpleNamespace(id=6, name="Español"), cache=cache)

    assert first_translator is second_translator
    assert chpp.xml_translations.call_count == 1
    chpp.xml_translations.assert_called_once_with(language_id=6)
    assert first_translator.lang == "es"
    assert first_translator.skill_levels[7] == "bueno"
    assert first_translator.skill_sub_levels == ("muy bajo", "bajo", "alto", "muy alto")
    assert first_translator.specialties[2] == "Rápido"
    assert first_translator.fan_mood[6] == "Contentos"


def test_build_translator_falls_back_when_xml_translations_fails() -> None:
    chpp = MagicMock()
    chpp.xml_translations.side_effect = RuntimeError("CHPP down")
    translator = build_translator(chpp, explicit_lang="nl", cache={})
    assert translator.lang == "nl"
    assert translator.skill_levels[7] == "solid"
    assert translator.t("squad_sec_1") == "1. Club-, Trainings- & Economisch Overzicht"


def test_render_dossiers_in_es_and_nl(tmp_path: Path) -> None:
    local_timezone = ZoneInfo("Europe/Amsterdam")
    now = datetime(2026, 11, 29, 12, 0, 0, tzinfo=local_timezone)
    team = SimpleNamespace(
        id=123,
        name="FC Test",
        league=SimpleNamespace(name="España"),
        league_level_unit=SimpleNamespace(id=1, name="V.10"),
        arena=SimpleNamespace(name="Test Arena"),
        youth_team_id=0,
    )
    player = SimpleNamespace(
        id=1,
        number=10,
        first_name="Jan",
        last_name="Jansen",
        age=22,
        age_days=10,
        tsi=1200,
        form=6,
        specialty=2,
        experience=4,
        leadership=5,
        loyalty=8,
        mother_club_bonus=True,
        transfer_listed=False,
        injury_level=-1,
        cards=0,
        salary=900,
        agreeability=3,
        aggressiveness=2,
        honesty=4,
        career_goals=5,
        career_hattricks=1,
        last_match=None,
        player_skills=SimpleNamespace(
            stamina=7,
            keeper=1,
            defender=4,
            playmaker=8,
            winger=5,
            passing=6,
            scorer=7,
            set_pieces=4,
        ),
    )
    training = SimpleNamespace(
        training_type=8,
        training_level=100,
        stamina_training_part=10,
        trainer=SimpleNamespace(name="Coach"),
        morale=5,
        self_confidence=5,
        experience=SimpleNamespace(
            _442=8, _352=7, _451=4, _343=3, _433=3, _532=3, _541=3, _523=3, _550=3, _253=3
        ),
    )
    economy = SimpleNamespace(
        cash=100000,
        expected_cash=110000,
        expected_weeks_total=10000,
        income_spectators=0,
        last_income_spectators=0,
        income_sponsors=0,
        last_income_sponsors=0,
        income_sold_players=0,
        last_income_sold_players=0,
        income_sum=0,
        last_income_sum=0,
        costs_arena=0,
        last_costs_arena=0,
        costs_players=0,
        last_costs_players=0,
        costs_staff=0,
        last_costs_staff=0,
        costs_youth=0,
        last_costs_youth=0,
        costs_bought_players=0,
        last_costs_bought_players=0,
        costs_sum=0,
        last_costs_sum=0,
        last_weeks_total=0,
    )

    for lang, expected_squad, expected_scout, expected_series in (
        ("es", "Informe de Plantilla y Entrenamiento", "Análisis del Próximo Partido", "Informe de Serie y Estrategia"),
        ("nl", "Selectie- & Trainingsdossier", "Scouting Volgende Wedstrijd", "Reeks- & Strategiedossier"),
        ("de", "Kader- & Trainingsbericht", "Analyse des nächsten Spiels", "Liga- & Strategiebericht"),
        ("fr", "Dossier Effectif & Entraînement", "Analyse du prochain match", "Dossier Division & Stratégie"),
        ("it", "Dossier Rosa & Allenamento", "Analisi Prossima Partita", "Dossier Serie & Strategia"),
        ("pt", "Dossiê de Plantel e Treino", "Análise do Próximo Jogo", "Dossiê da Série e Estratégia"),
        ("ca", "Informe de Plantilla i Entrenament", "Anàlisi del Proper Partit", "Informe de Grup i Estratègia"),
        ("gl", "Informe de Cadro e Adestramento", "Análise do Próximo Partido", "Informe de Grupo e Estratexia"),
        ("eu", "Talde eta Entrenamendu Txostena", "Hurrengo Partidaren Azterketa", "Multzo eta Estrategia Txostena"),
    ):
        translator = build_translator(None, explicit_lang=lang)
        squad_md = render_squad_markdown(now, 90, 5, team, [player], training, economy, translator=translator)
        scout_md = render_scouting_markdown(
            now, 90, 5, team, None, {}, [], local_timezone, our_players=[player], translator=translator
        )
        series_md = render_series_markdown(
            now, 90, 5, team, None, None, [], None, local_timezone, translator=translator
        )
        assert f'language: "{lang}"' in squad_md
        assert expected_squad in squad_md
        assert expected_scout in scout_md
        assert expected_series in series_md


def test_client_auto_detects_user_language_and_caches_translations(tmp_path: Path) -> None:
    team_details = SimpleNamespace(
        user=SimpleNamespace(
            language=SimpleNamespace(id=10, name="Nederlands"),
            currency=SimpleNamespace(rate=1.0),
        ),
        teams=[
            SimpleNamespace(
                id=123,
                name="FC Oranje",
                is_primary_club=True,
                league=SimpleNamespace(name="Nederland"),
                league_level_unit=SimpleNamespace(id=1, name="V.1"),
                arena=SimpleNamespace(name="Oranje Arena"),
                youth_team_id=0,
            )
        ],
    )
    chpp = MagicMock()
    chpp.xml_team_details.return_value = team_details
    chpp.xml_league_details.return_value = SimpleNamespace(teams=[SimpleNamespace(id=123, position=1)])
    chpp.xml_economy.return_value = SimpleNamespace(team=SimpleNamespace(cash=50000, supporters_popularity=6))
    chpp.xml_matches.return_value = SimpleNamespace(team=SimpleNamespace(matches=[]))
    chpp.xml_translations.return_value = SimpleNamespace(
        texts=SimpleNamespace(
            skill_levels=[],
            skill_sub_levels=[],
            player_specialties=None,
            tactic_types=None,
            training_types=None,
            team_spirit=None,
            confidence=None,
            fan_mood=SimpleNamespace(list=[SimpleNamespace(value=6, label="Tevreden")]),
            team_attitude=None,
        )
    )

    client = HattrickClient(chpp_client=chpp)
    status = client.fetch_status()
    assert status["fan_mood"] == "Tevreden"
    assert chpp.xml_translations.call_count == 1

    # Second call reuses cached translations for language_id=10.
    client.fetch_status()
    assert chpp.xml_translations.call_count == 1
