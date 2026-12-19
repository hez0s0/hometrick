# Architecture & Design (`hometrick`)

This document explains how the Home Assistant integration, standalone CLI, CHPP client, and Markdown report pipeline fit together, and the key invariants they maintain.

## 1. Layering & HA-Free Boundary

The codebase is split so the core CHPP client, localisation, and report generators have **zero Home Assistant imports**. This lets `cli/auth_cli.py`, `cli/export_md.py`, and `pytest` run on any machine without installing Home Assistant.

`custom_components/hometrick/__init__.py` keeps Home Assistant imports behind `TYPE_CHECKING` and function-local imports for the same reason.

```mermaid
flowchart TD
    subgraph HA["Home Assistant Layer (requires homeassistant)"]
        CF["config_flow.py (OAuth 1.0a PIN)"]
        COORD["coordinator.py (DataUpdateCoordinator)"]
        SENS["sensor.py (sensor.hometrick_status)"]
        BUS["HA Event Bus (hometrick_match_event)"]
    end

    subgraph CLI["Standalone CLI (no HA)"]
        AUTH_CLI["cli/auth_cli.py"]
        EXP_CLI["cli/export_md.py"]
    end

    subgraph CORE["HA-Free Core (custom_components/hometrick/)"]
        CLIENT["client.py (HattrickClient)"]
        AUTH["auth.py (OAuth PIN helpers)"]
        CONST["const.py & formatting.py"]
        I18N["i18n.py (Translator & locales)"]
        FETCH["reports/fetch.py"]
        REND["reports/squad.py, scouting.py, series.py"]
    end

    CHPP["Hattrick CHPP API (via pychpp)"]

    CF --> AUTH
    CF --> CLIENT
    COORD --> CLIENT
    COORD --> SENS
    COORD --> BUS
    AUTH_CLI --> AUTH
    EXP_CLI --> CLIENT

    CLIENT --> CONST
    CLIENT --> I18N
    CLIENT --> FETCH
    FETCH --> REND
    CLIENT --> CHPP
    AUTH --> CHPP
    I18N --> CHPP
    FETCH --> CHPP
```

## 2. State Machine & Dynamic Polling

To respect CHPP rate limits, `HattrickDataUpdateCoordinator` polls every **15 minutes** while idle or scheduled, and switches to **60 seconds** only while a match is live or within **5 minutes of kickoff** (`PRE_MATCH_WINDOW_HOURS`).

`HattrickClient._resolve_status_and_live` enforces the same guard before calling `xml_live`, so the live endpoint is never queried when no match is active or imminent.

```mermaid
stateDiagram-v2
    [*] --> IDLE: No upcoming or recent match
    [*] --> SCHEDULED: Upcoming match found (15m poll)

    IDLE --> SCHEDULED: New fixture scheduled (15m poll)
    SCHEDULED --> LIVE: kickoff - 5m or ONGOING (60s poll, xml_live enabled)
    LIVE --> FINISHED: Match ends (auto-export Markdown once, back to 15m poll)
    FINISHED --> SCHEDULED: Next fixture present (15m poll)
    FINISHED --> IDLE: No further fixtures (15m poll)
```

- **Entity contract:** `HattrickStatusSensor` pins `entity_id = "sensor.hometrick_status"` so Lovelace dashboards and automations can reference a stable entity ID.
- **Post-match export:** Triggered once on the `LIVE -> FINISHED` state transition via `_safe_export_markdown` (failures are logged and do not fail the coordinator refresh).

## 3. Live Event Pipeline

During `LIVE` polls, `HattrickClient._fetch_live_payload` normalises `xml_live` events and classifies each event key (`<type_id>_<variant>`) into `GOAL`, `CARD`, `INJURY`, or `INFO`.

`HattrickDataUpdateCoordinator._dispatch_live_events` guarantees at-most-once firing per event across 60-second polls:
1. If `match_id` changes, reset `_last_live_match_id` and `_last_event_id = 0`.
2. Ignore polls where `last_event_id <= _last_event_id`.
3. Fire `hometrick_match_event` on the HA bus for every event with `id > _last_event_id`, then advance `_last_event_id`.

Downstream automations (such as the Matchday Radio blueprint) subscribe directly to `hometrick_match_event`.

## 4. Internationalisation (i18n)

`i18n.py` combines two layers into an immutable `Translator`:
1. **Static UI/report labels** loaded from `custom_components/hometrick/locales/<lang>.json` (merged over `en.json` so missing keys fall back safely).
2. **Official Hattrick game terms** (skills, tactics, specialties, morale, confidence, fan mood) fetched once from CHPP `translations.xml` and overlaid on top of English defaults.

Language resolution order: explicit override (`--lang` / `HATTRICK_LANG` / service `language`) > CHPP `User.language` (`id`, then name prefix) > `"en"`. Results are cached per `(lang, chpp_id)` on the client. If `xml_translations` fails, the static fallback is used silently so status updates and exports never break.

## 5. Report Pipeline & CHPP Quirks

`reports/fetch.py` handles all CHPP I/O and passes plain data into pure Markdown renderers (`squad.py`, `scouting.py`, `series.py`):
- **Graceful degradation:** Optional endpoints (`staff`, `arena`, `fans`, `youth`, `league_details`, `transfers`) go through `_safe_call`, returning `None` on failure instead of aborting the export.
- **`matchorders` workaround:** `pychpp.xml_match_orders` raises `ValueError` when optional `PlayerOrderExtraInteger` elements are empty in XML. `_fetch_match_orders` catches `ValueError`, requests raw XML via `chpp.request`, and parses the needed fields directly.
- **Sector matchups:** `scouting.py` pairs mirrored pitch flanks (for example, our right defence against the opponent's left attack) to compute head-to-head sector deltas.
- **Series report opt-in:** `03_series_and_strategy.md` fetches squad data for every rival in the league, so it is opt-in (`--series`) to avoid unnecessary CHPP traffic on routine runs.

## 6. Design Constraints

- **Read-only OAuth:** Never request write scopes; OAuth 1.0a stays strictly read-only.
- **Zero extra containers:** Runs natively inside Home Assistant as a pure Python HACS custom integration.
- **Zero secrets in git:** Credentials live in HA `.storage/core.config_entries` (production) or gitignored `.env` (local CLI).
