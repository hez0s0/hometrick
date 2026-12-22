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
        SENS["sensor.py & binary_sensor.py (Club device entities)"]
        BUS["HA Event Bus (hometrick_match_event)"]
    end

    subgraph CLI["Standalone CLI (no HA)"]
        AUTH_CLI["cli/auth_cli.py"]
        EXP_CLI["cli/export_md.py"]
    end

    subgraph CORE["HA-Free Core (custom_components/hometrick/)"]
        CLIENT["client.py (HattrickClient & ProxyCHPP)"]
        AUTH["auth.py (OAuth PIN helpers)"]
        CONST["const.py & formatting.py"]
        I18N["i18n.py (Translator & locales)"]
        FETCH["reports/fetch.py"]
        REND["reports/squad.py, scouting.py, series.py"]
    end

    PROXY["Scaleway Proxy (proxy/, optional stateless EU OAuth signer)"]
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
    CLIENT --> PROXY
    AUTH --> PROXY
    PROXY --> CHPP
    CLIENT --> CHPP
    AUTH --> CHPP
    I18N --> CHPP
    FETCH --> CHPP
```

## 2. State Machine & Dynamic Polling

To respect CHPP rate limits, `HattrickDataUpdateCoordinator` polls every **6 hours** while idle or far from kickoff (`POLL_INTERVAL_IDLE`), schedules a **smart kickoff wakeup** directly for `kickoff - 5m` (or checks every **1 hour** within 6 hours of kickoff if `lineup_set` is still `False`), and switches to **60s–5m event-aware live polling** while a match is live or within **5 minutes of kickoff** (`PRE_MATCH_WINDOW_HOURS`) — sleeping until `next_event_minute` (capped at `POLL_INTERVAL_LIVE_MAX` = 5 minutes).

`HattrickClient._resolve_status_and_live` enforces the same guard before calling `xml_live`, so the live endpoint is never queried when no match is active or imminent. Once a match enters the pre-match or live window, `HattrickClient._try_live_fast_path` reuses cached club data (team, league, economy, training, and fixtures) and queries **only `xml_live`** on subsequent 60-second polls until the match finishes (or falls back to a full refresh if kickoff passes by more than 15 minutes with no live data).

```mermaid
stateDiagram-v2
    [*] --> IDLE: No upcoming or recent match
    [*] --> SCHEDULED: Upcoming match found (6h idle / smart kickoff wakeup)

    IDLE --> SCHEDULED: New fixture scheduled (6h poll)
    SCHEDULED --> LIVE: kickoff - 5m or ONGOING (60s..5m via next_event_minute, xml_live only after first snapshot)
    LIVE --> FINISHED: Match ends (opt-in Markdown export, back to 6h poll)
    FINISHED --> SCHEDULED: Next fixture present (6h poll)
    FINISHED --> IDLE: No further fixtures (6h poll)
```

- **Entity contract:** All entities inherit from `HattrickEntity` (`_attr_has_entity_name = True` + Club `DeviceInfo` keyed by `team_id`), creating `sensor.<club>_match_status`, `sensor.<club>_next_kickoff`, `binary_sensor.<club>_lineup_set`, `sensor.<club>_cash`, `sensor.<club>_league_position`, and `sensor.<club>_reports` without hardcoded entity ID collisions across multiple teams. Heavy display blobs (`live`, `next_match`, `league_table`, `training`, and report bodies) are marked `_unrecorded_attributes`.
- **Post-match export (opt-in):** Disabled by default (`auto_export_after_match` in integration options); when enabled, triggered once on the `LIVE -> FINISHED` transition via `_safe_export_markdown` (failures are logged and do not fail the coordinator refresh). Finished match details and lineups are cached in memory across exports.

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

`custom_components/hometrick/translations/` is separate from `locales/`: Home Assistant requires `translations/<lang>.json` (mirroring `strings.json`) with its strict config/options flow schema for the UI, whereas `locales/<lang>.json` holds flat report/dossier strings so `i18n.py`, the standalone CLI, and tests stay decoupled from Home Assistant.

## 5. Report Pipeline & CHPP Quirks

`reports/fetch.py` handles all CHPP I/O and passes plain data into pure Markdown renderers (`squad.py`, `scouting.py`, `series.py`):
- **Graceful degradation:** Optional endpoints (`staff`, `arena`, `fans`, `youth`, `league_details`, `transfers`) go through `_safe_call`, returning `None` on failure instead of aborting the export.
- **`matchorders` workaround:** `pychpp.xml_match_orders` raises `ValueError` when optional `PlayerOrderExtraInteger` elements are empty in XML. `_fetch_match_orders` catches `ValueError`, requests raw XML via `chpp.request`, and parses the needed fields directly.
- **Sector matchups:** `scouting.py` pairs mirrored pitch flanks (for example, our right defence against the opponent's left attack) to compute head-to-head sector deltas.
- **Series report:** `03_series_and_strategy.md` is generated alongside the squad and scouting dossiers on every export (fetching rival squads, league fixtures, and club transfers); routine status polling never calls these endpoints.

## 6. Stateless OAuth Signing Proxy & Privacy

To let Marketplace and CLI users authorise via OAuth PIN without distributing the developer's CHPP consumer secret, HomeTrick supports an optional stateless TypeScript proxy in `proxy/` (deployed on Scaleway Serverless Functions in the EU):

- **`ProxyCHPP` transport (`client.py`):** Subclasses `pychpp.CHPP`, points `base_url` at `<proxy_url>/chpp`, and replaces `open_session()` with a plain `requests.Session` carrying `X-CHPP-Token` and `X-CHPP-Token-Secret`. All existing `pychpp` XML models (`xml_team_details`, `xml_live`, `xml_players`, etc.) continue working unchanged.
- **Zero consumer secrets in HA storage:** Proxy-mode config entries store only `proxy_url`, `access_token`, `access_token_secret`, `team_id`, and `team_name`. Legacy 4-credential entries remain supported in `async_setup_entry`.
- **Privacy model:** User access tokens transit the proxy in memory strictly to compute the OAuth 1.0a HMAC-SHA1 signature and are never persisted, cached, or logged. Logs contain only `{ file, action, client, status, ms }` with an 8-character SHA-256 hash prefix for `client`. See [proxy-deployment.md](proxy-deployment.md) for deployment and debugging instructions.

## 7. Design Constraints

- **Read-only OAuth:** Never request write scopes; OAuth 1.0a stays strictly read-only.
- **Zero extra containers:** Runs natively inside Home Assistant as a pure Python Marketplace custom integration.
- **Zero secrets in git:** Credentials live in HA `.storage/core.config_entries` (production), gitignored `.env` (local CLI), or Scaleway Function Secrets.
