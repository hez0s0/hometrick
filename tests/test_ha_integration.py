"""Unit tests for the Home Assistant HACS integration (coordinator, sensor, config_flow, setup)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from typing import Any, Generic, TypeVar
from unittest.mock import MagicMock, patch

import pytest

T = TypeVar("T")


def _stub_module(name: str, **attrs: Any) -> ModuleType:
    mod = ModuleType(name)
    mod.__dict__.update(attrs)
    return mod


def _build_ha_stubs() -> dict[str, ModuleType]:
    """Create minimal in-memory stubs for `homeassistant` and `voluptuous`."""
    vol_mod = _stub_module(
        "voluptuous",
        Schema=lambda schema: schema,
        Required=lambda key, default=None: ("required", key, default),
        Optional=lambda key, default=None: ("optional", key, default),
    )

    ha_mod = ModuleType("homeassistant")

    core_mod = _stub_module("homeassistant.core", HomeAssistant=object, ServiceCall=object)

    data_entry_flow_mod = _stub_module("homeassistant.data_entry_flow", FlowResult=dict)

    class _ConfigFlow:
        def __init_subclass__(cls, *, domain: str | None = None, **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)
            cls.DOMAIN = domain

        hass: Any = None
        _unique_id: str | None = None

        async def async_set_unique_id(self, unique_id: str) -> None:
            self._unique_id = unique_id

        def _abort_if_unique_id_configured(self) -> None:
            return None

        def async_show_form(
            self,
            *,
            step_id: str,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
            description_placeholders: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
                "description_placeholders": description_placeholders or {},
            }

        def async_create_entry(self, *, title: str, data: dict[str, Any]) -> dict[str, Any]:
            return {"type": "create_entry", "title": title, "data": data}

    config_entries_mod = _stub_module(
        "homeassistant.config_entries",
        ConfigEntry=object,
        ConfigFlow=_ConfigFlow,
        OptionsFlow=_ConfigFlow,
    )

    helpers_mod = ModuleType("homeassistant.helpers")
    device_registry_mod = _stub_module(
        "homeassistant.helpers.device_registry",
        DeviceInfo=lambda **kwargs: dict(kwargs),
    )
    entity_platform_mod = _stub_module("homeassistant.helpers.entity_platform", AddEntitiesCallback=Any)

    class _UpdateFailed(Exception):
        pass

    class _DataUpdateCoordinator(Generic[T]):
        def __init__(
            self,
            hass: Any,
            logger: Any,
            *,
            name: str,
            update_interval: timedelta | None = None,
        ) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.data: Any = None

        async def _async_update_data(self) -> Any:
            raise NotImplementedError

        async def async_config_entry_first_refresh(self) -> None:
            self.data = await self._async_update_data()

    class _CoordinatorEntity(Generic[T]):
        def __init__(self, coordinator: T) -> None:
            self.coordinator = coordinator

    uc_mod = _stub_module(
        "homeassistant.helpers.update_coordinator",
        DataUpdateCoordinator=_DataUpdateCoordinator,
        CoordinatorEntity=_CoordinatorEntity,
        UpdateFailed=_UpdateFailed,
    )

    components_mod = ModuleType("homeassistant.components")

    class _SensorEntity:
        pass

    class _BinarySensorEntity:
        pass

    sensor_device_class = SimpleNamespace(
        ENUM="enum",
        TIMESTAMP="timestamp",
        MONETARY="monetary",
    )
    sensor_state_class = SimpleNamespace(
        TOTAL="total",
        MEASUREMENT="measurement",
    )
    sensor_mod = _stub_module(
        "homeassistant.components.sensor",
        SensorEntity=_SensorEntity,
        SensorDeviceClass=sensor_device_class,
        SensorStateClass=sensor_state_class,
    )
    binary_sensor_mod = _stub_module(
        "homeassistant.components.binary_sensor",
        BinarySensorEntity=_BinarySensorEntity,
    )

    return {
        "voluptuous": vol_mod,
        "homeassistant": ha_mod,
        "homeassistant.core": core_mod,
        "homeassistant.data_entry_flow": data_entry_flow_mod,
        "homeassistant.config_entries": config_entries_mod,
        "homeassistant.helpers": helpers_mod,
        "homeassistant.helpers.device_registry": device_registry_mod,
        "homeassistant.helpers.entity_platform": entity_platform_mod,
        "homeassistant.helpers.update_coordinator": uc_mod,
        "homeassistant.components": components_mod,
        "homeassistant.components.sensor": sensor_mod,
        "homeassistant.components.binary_sensor": binary_sensor_mod,
    }


class _FakeHass:
    def __init__(self, config_dir: str = "/config") -> None:
        self.data: dict[str, Any] = {}
        self.config = SimpleNamespace(
            time_zone="Europe/Amsterdam",
            path=lambda *parts: str(Path(config_dir, *parts)),
        )
        self.fired_events: list[tuple[str, dict[str, Any]]] = []
        self.bus = SimpleNamespace(
            async_fire=lambda event_type, event_data: self.fired_events.append(
                (event_type, event_data)
            )
        )
        self._services: dict[tuple[str, str], Any] = {}
        self.services = SimpleNamespace(
            has_service=lambda domain, service: (domain, service) in self._services,
            async_register=lambda domain, service, handler: self._services.__setitem__(
                (domain, service), handler
            ),
            async_remove=lambda domain, service: self._services.pop((domain, service), None),
        )
        self.forwarded_platforms: list[str] = []

        async def _forward(entry: Any, platforms: list[str]) -> None:
            self.forwarded_platforms.extend(platforms)

        async def _unload(entry: Any, platforms: list[str]) -> bool:
            return True

        self.config_entries = SimpleNamespace(
            async_forward_entry_setups=_forward,
            async_unload_platforms=_unload,
        )

    async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
        return func(*args)


@pytest.fixture
def ha_modules():
    stubs = _build_ha_stubs()
    saved = {name: sys.modules.get(name) for name in stubs}
    ha_targets = [
        "custom_components.hometrick.coordinator",
        "custom_components.hometrick.entity",
        "custom_components.hometrick.sensor",
        "custom_components.hometrick.binary_sensor",
        "custom_components.hometrick.config_flow",
    ]
    saved_targets = {name: sys.modules.get(name) for name in ha_targets}
    try:
        sys.modules.update(stubs)
        for name in ha_targets:
            sys.modules.pop(name, None)
        coordinator_mod = importlib.import_module("custom_components.hometrick.coordinator")
        entity_mod = importlib.import_module("custom_components.hometrick.entity")
        sensor_mod = importlib.import_module("custom_components.hometrick.sensor")
        binary_sensor_mod = importlib.import_module("custom_components.hometrick.binary_sensor")
        config_flow_mod = importlib.import_module("custom_components.hometrick.config_flow")
        init_mod = importlib.import_module("custom_components.hometrick")
        yield SimpleNamespace(
            coordinator=coordinator_mod,
            entity=entity_mod,
            sensor=sensor_mod,
            binary_sensor=binary_sensor_mod,
            config_flow=config_flow_mod,
            init=init_mod,
        )
    finally:
        for name in ha_targets:
            sys.modules.pop(name, None)
            orig_target = saved_targets[name]
            if orig_target is not None:
                sys.modules[name] = orig_target
        for name, orig in saved.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig


def _status_payload(
    *,
    state: str,
    hours_until: float = 18.5,
    is_live: bool = False,
    minute: int = 0,
    home_goals: int = 0,
    away_goals: int = 0,
    last_event_id: int = 0,
    last_event_type: str = "",
    last_event_text: str = "",
    events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "state": state,
        "team_name": "My Team",
        "team_id": 123456,
        "league_position": 1,
        "series_name": "V.123",
        "cash_eur": 1250000,
        "expected_cash_eur": 1100000,
        "weekly_net_eur": -150000,
        "fan_mood": "Delirious",
        "team_spirit": "9 (Cloud Nine)",
        "confidence": "6 (Strong)",
        "training": {"type_id": 4, "type": "Scoring", "intensity": 100, "stamina_part": 15},
        "league_table": [
            {
                "position": 1,
                "team_id": 123456,
                "name": "My Team",
                "matches_played": 6,
                "points": 18,
                "goals_for": 20,
                "goals_against": 4,
            }
        ],
        "next_match": {
            "match_id": 98765432,
            "kickoff": "2026-11-14T20:00:00+01:00",
            "kickoff_label": "Sat 20:00",
            "opponent_name": "FC Opponent",
            "is_home": True,
            "lineup_set": False,
            "hours_until": hours_until,
        },
        "live": {
            "is_live": is_live,
            "match_id": 98765432,
            "minute": minute,
            "home_team": "My Team",
            "away_team": "FC Opponent",
            "home_goals": home_goals,
            "away_goals": away_goals,
            "last_event_id": last_event_id,
            "last_event_type": last_event_type,
            "last_event_text": last_event_text,
            "events": events or [],
        },
        "last_updated": "2026-11-14T20:00:00+01:00",
    }


def test_coordinator_dynamic_polling_events_and_post_match_export(ha_modules):
    hass = _FakeHass()
    client = MagicMock()
    client.fetch_status.side_effect = [
        _status_payload(state="SCHEDULED", hours_until=18.5),
        _status_payload(state="SCHEDULED", hours_until=0.05),
        _status_payload(
            state="LIVE",
            is_live=True,
            minute=12,
            home_goals=1,
            away_goals=0,
            last_event_id=1,
            last_event_type="GOAL",
            last_event_text="Jan Jansen scores 1-0!",
            events=[{"id": 1, "minute": 12, "type": "GOAL", "text": "Jan Jansen scores 1-0!"}],
        ),
        _status_payload(
            state="LIVE",
            is_live=True,
            minute=20,
            home_goals=1,
            away_goals=0,
            last_event_id=1,
            last_event_type="GOAL",
            last_event_text="Jan Jansen scores 1-0!",
            events=[{"id": 1, "minute": 12, "type": "GOAL", "text": "Jan Jansen scores 1-0!"}],
        ),
        _status_payload(
            state="LIVE",
            is_live=True,
            minute=44,
            home_goals=1,
            away_goals=0,
            last_event_id=2,
            last_event_type="CARD",
            last_event_text="Yellow card for Opponent.",
            events=[
                {"id": 1, "minute": 12, "type": "GOAL", "text": "Jan Jansen scores 1-0!"},
                {"id": 2, "minute": 44, "type": "CARD", "text": "Yellow card for Opponent."},
            ],
        ),
        _status_payload(state="FINISHED", is_live=False, minute=90, home_goals=1, away_goals=0),
    ]

    coordinator = ha_modules.coordinator.HattrickDataUpdateCoordinator(
        hass, client, auto_export=True
    )

    # 1. Idle/Scheduled far from kickoff -> 6h
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(hours=6)
    assert hass.fired_events == []

    # 2. Within 5 minutes of kickoff -> 60s
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(seconds=60)

    # 3. Live match + new GOAL event -> 60s + bus event fired
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(seconds=60)
    assert len(hass.fired_events) == 1
    event_name, event_data = hass.fired_events[0]
    assert event_name == "hometrick_match_event"
    assert event_data["type"] == "GOAL"
    assert event_data["text"] == "Jan Jansen scores 1-0!"
    assert event_data["home_goals"] == 1
    assert event_data["away_goals"] == 0
    assert event_data["minute"] == 12

    # 4. Same event_id -> no duplicate event fired
    asyncio.run(coordinator._async_update_data())
    assert len(hass.fired_events) == 1

    # 5. Next live event -> fires only the new event
    asyncio.run(coordinator._async_update_data())
    assert len(hass.fired_events) == 2
    assert hass.fired_events[1][1]["type"] == "CARD"
    assert hass.fired_events[1][1]["minute"] == 44
    client.export_markdown.assert_not_called()

    # 6. LIVE -> FINISHED transition -> 6h + automatic Markdown export to /config/exports/hometrick
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(hours=6)
    client.export_markdown.assert_called_once_with(Path("/config/exports/hometrick"))


def test_coordinator_smart_kickoff_wakeup_and_lineup_check(ha_modules):
    hass = _FakeHass()
    client = MagicMock()
    payload_lineup_set = _status_payload(state="SCHEDULED", hours_until=3.0)
    payload_lineup_set["next_match"]["lineup_set"] = True
    payload_lineup_unset = _status_payload(state="SCHEDULED", hours_until=3.0)
    payload_lineup_unset["next_match"]["lineup_set"] = False
    payload_close = _status_payload(state="SCHEDULED", hours_until=0.5)
    payload_close["next_match"]["lineup_set"] = False
    client.fetch_status.side_effect = [
        payload_lineup_set,
        payload_lineup_unset,
        payload_close,
    ]
    coordinator = ha_modules.coordinator.HattrickDataUpdateCoordinator(
        hass, client, auto_export=True
    )

    # 1. Lineup already set, 3h before kickoff -> wake up directly at kickoff - 5m (2h 55m)
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(hours=2, minutes=55)

    # 2. Lineup not set, 3h before kickoff -> hourly lineup check (1h)
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(hours=1)

    # 3. Lineup not set, 30m before kickoff -> wake up at kickoff - 5m (25m)
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(minutes=25)


def test_coordinator_live_next_event_sleep_and_opt_in_auto_export(ha_modules):
    hass = _FakeHass()
    client = MagicMock()
    live_short_gap = _status_payload(state="LIVE", is_live=True, minute=12)
    live_short_gap["live"]["next_event_minute"] = 15
    live_long_gap = _status_payload(state="LIVE", is_live=True, minute=45)
    live_long_gap["live"]["next_event_minute"] = 60
    live_no_hint = _status_payload(state="LIVE", is_live=True, minute=88)
    live_no_hint["live"]["next_event_minute"] = None
    finished = _status_payload(state="FINISHED", is_live=False, minute=90)
    client.fetch_status.side_effect = [live_short_gap, live_long_gap, live_no_hint, finished]

    # Default auto_export=False skips post-match export.
    coordinator = ha_modules.coordinator.HattrickDataUpdateCoordinator(hass, client)

    # 1. Next event in 3 minutes -> sleep 3m
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(minutes=3)

    # 2. Next event in 15 minutes (halftime) -> capped at 5m
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(minutes=5)

    # 3. No next_event_minute hint -> fallback to 60s
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(seconds=60)

    # 4. LIVE -> FINISHED with default auto_export=False -> no automatic export
    asyncio.run(coordinator._async_update_data())
    assert coordinator.update_interval == timedelta(hours=6)
    client.export_markdown.assert_not_called()


def test_options_flow_toggles_auto_export(ha_modules):
    entry = SimpleNamespace(options={})
    flow = ha_modules.config_flow.HattrickConfigFlow.async_get_options_flow(entry)

    form = asyncio.run(flow.async_step_init())
    assert form["type"] == "form"
    assert form["step_id"] == "init"

    saved = asyncio.run(flow.async_step_init({"auto_export_after_match": True}))
    assert saved["type"] == "create_entry"
    assert saved["data"] == {"auto_export_after_match": True}


def test_club_device_sensors_and_binary_sensor_states(ha_modules):
    hass = _FakeHass()
    client = MagicMock()
    coordinator = ha_modules.coordinator.HattrickDataUpdateCoordinator(
        hass, client, auto_export=True
    )
    coordinator.data = _status_payload(state="SCHEDULED")
    entry = SimpleNamespace(
        entry_id="entry_1",
        data={"team_id": 123456, "team_name": "My Team"},
    )

    match_status = ha_modules.sensor.HattrickMatchStatusSensor(coordinator, entry)
    next_kickoff = ha_modules.sensor.HattrickNextKickoffSensor(coordinator, entry)
    cash = ha_modules.sensor.HattrickCashSensor(coordinator, entry)
    league_pos = ha_modules.sensor.HattrickLeaguePositionSensor(coordinator, entry)
    lineup_set = ha_modules.binary_sensor.HattrickLineupSetBinarySensor(coordinator, entry)

    assert match_status._attr_has_entity_name is True
    assert not hasattr(match_status, "entity_id")
    assert match_status._attr_unique_id == "entry_1_match_status"
    assert match_status._attr_device_info["identifiers"] == {("hometrick", "123456")}
    assert match_status._attr_device_info["name"] == "My Team"
    assert match_status._attr_device_class == "enum"
    assert match_status._unrecorded_attributes == frozenset(
        {"live", "next_match", "league_table", "training"}
    )
    assert match_status.native_value == "SCHEDULED"
    attributes = match_status.extra_state_attributes
    assert set(attributes.keys()) == {
        "team_name",
        "team_id",
        "training",
        "league_table",
        "next_match",
        "live",
        "last_updated",
    }
    assert attributes["team_name"] == "My Team"
    assert attributes["training"]["type"] == "Scoring"
    assert attributes["league_table"][0]["points"] == 18
    assert attributes["next_match"]["opponent_name"] == "FC Opponent"
    assert attributes["live"]["is_live"] is False

    assert next_kickoff._attr_device_class == "timestamp"
    assert next_kickoff.native_value.isoformat() == "2026-11-14T20:00:00+01:00"

    assert cash._attr_device_class == "monetary"
    assert cash._attr_state_class == "total"
    assert cash._attr_native_unit_of_measurement == "EUR"
    assert cash.native_value == 1250000
    assert cash.extra_state_attributes == {
        "expected_cash_eur": 1100000,
        "weekly_net_eur": -150000,
    }

    assert league_pos._attr_state_class == "measurement"
    assert league_pos.native_value == 1
    assert league_pos.extra_state_attributes == {
        "series_name": "V.123",
        "team_spirit": "9 (Cloud Nine)",
        "confidence": "6 (Strong)",
        "fan_mood": "Delirious",
    }

    assert lineup_set._attr_unique_id == "entry_1_lineup_set"
    assert lineup_set.is_on is False
    coordinator.data["next_match"]["lineup_set"] = True
    assert lineup_set.is_on is True


def test_config_flow_oauth_pin_and_entry_creation(ha_modules, monkeypatch):
    monkeypatch.setenv("CHPP_CONSUMER_KEY", "app_ck")
    monkeypatch.setenv("CHPP_CONSUMER_SECRET", "app_cs")

    flow = ha_modules.config_flow.HattrickConfigFlow()
    flow.hass = _FakeHass()

    with (
        patch.object(ha_modules.config_flow, "default_proxy_url", return_value=""),
        patch.object(
            ha_modules.config_flow,
            "get_auth_url",
            return_value={
                "url": "https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=req_tok",
                "request_token": "req_tok",
                "request_token_secret": "req_sec",
            },
        ) as mock_auth,
        patch.object(
            ha_modules.config_flow,
            "exchange_pin",
            return_value={"access_token": "acc_tok", "access_token_secret": "acc_sec"},
        ) as mock_exchange,
        patch.object(ha_modules.config_flow, "HattrickClient") as mock_client_cls,
    ):
        mock_client_cls.return_value.fetch_status.return_value = {
            "team_id": 123456,
            "team_name": "My Team",
        }

        step1 = asyncio.run(flow.async_step_user())
        assert step1["type"] == "form"
        assert step1["step_id"] == "pin"
        assert (
            step1["description_placeholders"]["auth_url"]
            == "https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=req_tok"
        )
        mock_auth.assert_called_once_with("app_ck", "app_cs")

        step2 = asyncio.run(flow.async_step_pin({"pin_code": "654321"}))
        assert step2["type"] == "create_entry"
        assert step2["title"] == "My Team"
        assert step2["data"] == {
            "consumer_key": "app_ck",
            "consumer_secret": "app_cs",
            "access_token": "acc_tok",
            "access_token_secret": "acc_sec",
            "team_id": 123456,
            "team_name": "My Team",
        }
        mock_exchange.assert_called_once_with("app_ck", "app_cs", "req_tok", "req_sec", "654321")


def test_async_setup_entry_registers_export_service_and_unloads(ha_modules):
    hass = _FakeHass()
    entry = SimpleNamespace(
        entry_id="entry_1",
        data={
            "consumer_key": "ck",
            "consumer_secret": "cs",
            "access_token": "at",
            "access_token_secret": "as",
            "team_id": 123456,
        },
    )

    with patch.object(ha_modules.init, "HattrickClient") as mock_client_cls:
        client_inst = mock_client_cls.return_value
        client_inst.team_id = 123456
        client_inst.fetch_status.return_value = _status_payload(state="SCHEDULED")

        assert asyncio.run(ha_modules.init.async_setup_entry(hass, entry)) is True
        assert hass.forwarded_platforms == ["sensor", "binary_sensor"]
        assert hass.services.has_service("hometrick", "export_markdown")

        handler = hass._services[("hometrick", "export_markdown")]
        asyncio.run(handler(SimpleNamespace(data={"output_dir": "/tmp/out"})))
        client_inst.export_markdown.assert_called_once_with(Path("/tmp/out"))

        assert asyncio.run(ha_modules.init.async_unload_entry(hass, entry)) is True
        assert not hass.services.has_service("hometrick", "export_markdown")


def test_config_flow_manual_step_and_error_paths(ha_modules, monkeypatch):
    monkeypatch.delenv("HOMETRICK_PROXY_URL", raising=False)
    monkeypatch.delenv("CHPP_CONSUMER_KEY", raising=False)
    monkeypatch.delenv("CHPP_CONSUMER_SECRET", raising=False)
    monkeypatch.setattr(ha_modules.config_flow, "default_proxy_url", lambda: "")

    flow = ha_modules.config_flow.HattrickConfigFlow()
    flow.hass = _FakeHass()

    step1 = asyncio.run(flow.async_step_user())
    assert step1["type"] == "form"
    assert step1["step_id"] == "user"
    assert step1["errors"] == {}

    # Calling pin step before _auth is set redirects back to user step
    redirect = asyncio.run(flow.async_step_pin())
    assert redirect["step_id"] == "user"

    # Missing consumer credentials
    missing = asyncio.run(flow.async_step_user({"consumer_key": "", "consumer_secret": ""}))
    assert missing["errors"] == {"base": "missing_consumer_credentials"}

    # Cannot connect on get_auth_url failure
    with patch.object(ha_modules.config_flow, "get_auth_url", side_effect=RuntimeError("net")):
        conn_err = asyncio.run(flow.async_step_user({"consumer_key": "k", "consumer_secret": "s"}))
        assert conn_err["errors"] == {"base": "cannot_connect"}

    # Valid user step transitions to pin step
    with patch.object(
        ha_modules.config_flow,
        "get_auth_url",
        return_value={"url": "https://ht/auth", "request_token": "rt", "request_token_secret": "rs"},
    ):
        to_pin = asyncio.run(flow.async_step_user({"consumer_key": "k", "consumer_secret": "s", "team_id": 123}))
        assert to_pin["step_id"] == "pin"

    # Empty PIN yields invalid_auth
    empty_pin = asyncio.run(flow.async_step_pin({"pin_code": "   "}))
    assert empty_pin["errors"] == {"base": "invalid_auth"}

    # Failed exchange_pin yields invalid_auth
    with patch.object(ha_modules.config_flow, "exchange_pin", side_effect=RuntimeError("bad pin")):
        bad_pin = asyncio.run(flow.async_step_pin({"pin_code": "123456"}))
        assert bad_pin["errors"] == {"base": "invalid_auth"}

    # Override consumer credentials on PIN step re-requests OAuth URL
    with patch.object(
        ha_modules.config_flow,
        "get_auth_url",
        return_value={"url": "https://ht/auth2", "request_token": "rt2", "request_token_secret": "rs2"},
    ) as mock_auth:
        override = asyncio.run(
            flow.async_step_pin({"pin_code": "", "consumer_key": "k2", "consumer_secret": "s2"})
        )
        mock_auth.assert_called_once_with("k2", "s2")
        assert override["step_id"] == "pin"
        assert override["errors"] == {}


def test_coordinator_errors_match_switch_and_fallback_event(ha_modules):
    hass = _FakeHass()
    client = MagicMock()
    coord = ha_modules.coordinator.HattrickDataUpdateCoordinator(hass, client)

    # 1. Fetch error raises UpdateFailed
    client.fetch_status.side_effect = RuntimeError("timeout")
    coro = coord._async_update_data()
    with pytest.raises(ha_modules.coordinator.UpdateFailed):
        asyncio.run(coro)

    # 2. Fallback event when events=[] and watermark reset on new match_id
    p1 = _status_payload(
        state="LIVE",
        is_live=True,
        minute=15,
        home_goals=1,
        away_goals=0,
        last_event_id=5,
        last_event_type="GOAL",
        last_event_text="Fallback goal",
        events=[],
    )
    p1["live"]["match_id"] = 100

    p2 = _status_payload(
        state="LIVE",
        is_live=True,
        minute=5,
        home_goals=0,
        away_goals=0,
        last_event_id=1,
        last_event_type="GOAL",
        last_event_text="New match",
        events=[{"id": 1, "minute": 5, "type": "GOAL", "text": "New match"}],
    )
    p2["live"]["match_id"] = 200

    p3 = _status_payload(state="FINISHED", is_live=False, minute=90, home_goals=1, away_goals=0)
    p3["live"]["match_id"] = 200

    client.fetch_status.side_effect = [p1, p2, p3]
    client.export_markdown.side_effect = RuntimeError("disk full")

    asyncio.run(coord._async_update_data())
    asyncio.run(coord._async_update_data())
    assert len(hass.fired_events) == 2
    assert hass.fired_events[0][1]["event_id"] == 5
    assert hass.fired_events[0][1]["text"] == "Fallback goal"
    assert hass.fired_events[1][1]["match_id"] == 200
    assert hass.fired_events[1][1]["event_id"] == 1

    # 3. Post-match export failure is swallowed
    res = asyncio.run(coord._async_update_data())
    assert res["state"] == "FINISHED"


def test_export_service_filters_by_team_id_and_forwards_language(ha_modules):
    hass = _FakeHass()
    client1 = MagicMock()
    client1.team_id = 111
    client2 = MagicMock()
    client2.team_id = 222
    hass.data["hometrick"] = {
        "entry_1": ha_modules.coordinator.HattrickDataUpdateCoordinator(hass, client1),
        "entry_2": ha_modules.coordinator.HattrickDataUpdateCoordinator(hass, client2),
    }

    call = SimpleNamespace(data={"team_id": 222, "output_dir": "/tmp/out", "language": "nl"})
    asyncio.run(ha_modules.init._async_handle_export_markdown(hass, call))

    client1.export_markdown.assert_not_called()
    client2.export_markdown.assert_called_once_with(Path("/tmp/out"), language="nl")


def test_sensor_setup_entry_and_none_data_fallback(ha_modules):
    hass = _FakeHass()
    coord = ha_modules.coordinator.HattrickDataUpdateCoordinator(hass, MagicMock())
    coord.data = None
    hass.data["hometrick"] = {"entry_1": coord}
    entry = SimpleNamespace(entry_id="entry_1", data={"team_id": 123, "team_name": "My Team"})

    added_sensors: list[Any] = []
    asyncio.run(ha_modules.sensor.async_setup_entry(hass, entry, added_sensors.extend))
    added_binary: list[Any] = []
    asyncio.run(ha_modules.binary_sensor.async_setup_entry(hass, entry, added_binary.extend))

    assert len(added_sensors) == 5
    assert added_sensors[0]._attr_unique_id == "entry_1_match_status"
    assert added_sensors[0].native_value == "IDLE"
    assert all(v is None for v in added_sensors[0].extra_state_attributes.values())
    assert added_sensors[1]._attr_unique_id == "entry_1_next_kickoff"
    assert added_sensors[1].native_value is None
    assert added_sensors[2]._attr_unique_id == "entry_1_cash"
    assert added_sensors[2].native_value is None
    assert added_sensors[3]._attr_unique_id == "entry_1_league_position"
    assert added_sensors[3].native_value is None
    assert added_sensors[4]._attr_unique_id == "entry_1_reports"
    assert added_sensors[4].native_value is None
    assert added_sensors[4].extra_state_attributes == {
        "squad_md": None,
        "scouting_md": None,
        "series_md": None,
    }
    assert len(added_binary) == 1
    assert added_binary[0]._attr_unique_id == "entry_1_lineup_set"
    assert added_binary[0].is_on is None


def test_config_flow_proxy_mode_skips_consumer_keys_and_omits_secrets(ha_modules, monkeypatch):
    monkeypatch.setenv("HOMETRICK_PROXY_URL", "https://proxy.example.workers.dev/")
    monkeypatch.delenv("CHPP_CONSUMER_KEY", raising=False)
    monkeypatch.delenv("CHPP_CONSUMER_SECRET", raising=False)

    hass = _FakeHass()
    flow = ha_modules.config_flow.HattrickConfigFlow()
    flow.hass = hass

    fake_client = MagicMock()
    fake_client.fetch_status.return_value = {"team_id": 555777, "team_name": "Proxy FC"}

    with (
        patch.object(
            ha_modules.config_flow,
            "get_auth_url",
            return_value={
                "url": "https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=rt&scope=",
                "request_token": "rt",
                "request_token_secret": "rts",
            },
        ) as mock_get_auth,
        patch.object(
            ha_modules.config_flow,
            "exchange_pin",
            return_value={"access_token": "at", "access_token_secret": "ats"},
        ) as mock_exchange,
        patch.object(
            ha_modules.config_flow,
            "HattrickClient",
            return_value=fake_client,
        ) as mock_client_cls,
    ):
        step1 = asyncio.run(flow.async_step_user())
        assert step1["type"] == "form"
        assert step1["step_id"] == "pin"
        assert "oauth_token=rt" in step1["description_placeholders"]["auth_url"]

        step2 = asyncio.run(flow.async_step_pin({"pin_code": "654321"}))

    mock_get_auth.assert_called_once_with(proxy_url="https://proxy.example.workers.dev")
    mock_exchange.assert_called_once_with(
        request_token="rt",
        request_token_secret="rts",
        pin="654321",
        proxy_url="https://proxy.example.workers.dev",
    )
    assert mock_client_cls.call_args.kwargs["proxy_url"] == "https://proxy.example.workers.dev"
    assert step2["type"] == "create_entry"
    assert step2["title"] == "Proxy FC"
    assert step2["data"]["proxy_url"] == "https://proxy.example.workers.dev"
    assert step2["data"]["access_token"] == "at"
    assert step2["data"]["access_token_secret"] == "ats"
    assert step2["data"]["team_id"] == 555777
    assert "consumer_key" not in step2["data"]
    assert "consumer_secret" not in step2["data"]


def test_async_setup_entry_supports_proxy_and_legacy_four_credential_entries(ha_modules):
    hass = _FakeHass()

    proxy_entry = SimpleNamespace(
        entry_id="proxy_entry",
        data={
            "proxy_url": "https://proxy.example.workers.dev",
            "access_token": "at_proxy",
            "access_token_secret": "ats_proxy",
            "team_id": 111,
            "team_name": "Proxy FC",
        },
        options={},
    )
    legacy_entry = SimpleNamespace(
        entry_id="legacy_entry",
        data={
            "consumer_key": "ck_legacy",
            "consumer_secret": "cs_legacy",
            "access_token": "at_legacy",
            "access_token_secret": "ats_legacy",
            "team_id": 222,
            "team_name": "Legacy FC",
        },
        options={},
    )

    fake_client = MagicMock()
    fake_client.fetch_status.return_value = _status_payload(state="IDLE")

    with patch.object(ha_modules.init, "HattrickClient", return_value=fake_client) as mock_cls:
        assert asyncio.run(ha_modules.init.async_setup_entry(hass, proxy_entry)) is True
        assert asyncio.run(ha_modules.init.async_setup_entry(hass, legacy_entry)) is True

    proxy_kwargs = mock_cls.call_args_list[0].kwargs
    assert proxy_kwargs["proxy_url"] == "https://proxy.example.workers.dev"
    assert proxy_kwargs["consumer_key"] == ""
    assert proxy_kwargs["consumer_secret"] == ""
    assert proxy_kwargs["access_token"] == "at_proxy"

    legacy_kwargs = mock_cls.call_args_list[1].kwargs
    assert legacy_kwargs["proxy_url"] == ""
    assert legacy_kwargs["consumer_key"] == "ck_legacy"
    assert legacy_kwargs["consumer_secret"] == "cs_legacy"
    assert legacy_kwargs["access_token"] == "at_legacy"


def test_reports_sensor_loads_disk_and_updates_on_export(ha_modules, tmp_path):
    hass = _FakeHass(config_dir=str(tmp_path))
    export_dir = tmp_path / "exports" / "hometrick"
    export_dir.mkdir(parents=True)
    squad_file = export_dir / "01_squad_and_training.md"
    squad_file.write_text(
        '---\ngenerated_at: "2026-04-01T10:00:00+02:00"\nteam_id: 123\n---\n\n# Squad\n\nBody',
        encoding="utf-8",
    )

    client = MagicMock()
    coordinator = ha_modules.coordinator.HattrickDataUpdateCoordinator(
        hass, client, export_dir=export_dir
    )
    coordinator.async_update_listeners = MagicMock()
    entry = SimpleNamespace(entry_id="entry_reports")
    reports_sensor = ha_modules.sensor.HattrickReportsSensor(coordinator, entry)

    asyncio.run(coordinator.async_load_reports())

    assert reports_sensor._attr_unique_id == "entry_reports_reports"
    assert not hasattr(reports_sensor, "entity_id")
    assert reports_sensor._unrecorded_attributes == frozenset({"squad_md", "scouting_md", "series_md"})
    assert reports_sensor.native_value == "2026-04-01T10:00:00+02:00"
    assert reports_sensor.extra_state_attributes["squad_md"] == "# Squad\n\nBody"
    assert reports_sensor.extra_state_attributes["scouting_md"] is None
    assert reports_sensor.extra_state_attributes["series_md"] is None

    scouting_file = export_dir / "02_next_match_scouting.md"

    def _fake_export(target_dir: Path) -> dict[str, Path]:
        scouting_file.write_text(
            '---\ngenerated_at: "2026-04-02T12:30:00+02:00"\n---\n\n# Scouting\n\nRival notes',
            encoding="utf-8",
        )
        return {"squad": squad_file, "scouting": scouting_file}

    client.export_markdown.side_effect = _fake_export
    asyncio.run(coordinator.async_export_markdown())

    assert reports_sensor.native_value == "2026-04-02T12:30:00+02:00"
    assert reports_sensor.extra_state_attributes["scouting_md"] == "# Scouting\n\nRival notes"
    assert reports_sensor.extra_state_attributes["squad_md"] == "# Squad\n\nBody"
    coordinator.async_update_listeners.assert_called_once()
