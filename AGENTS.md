# ⚽ Hattrick Personal Analytics & Marketplace Integration (Python) — Agent Guide

This repository contains a pure **Python 3.12+** **Home Assistant Marketplace Custom Integration** and standalone **CLI Markdown Exporter** connecting to the **Hattrick CHPP API** (OAuth 1.0a via `pychpp`) to:
1. **Generate AI-Ready Markdown Dossiers** (squad skills, training progression, economy, and opponent tactical scouting) for LLM analysis.
2. **Run Natively Inside Home Assistant** via `custom_components/hometrick/` (`DataUpdateCoordinator` exposing Club device entities — `match_status`, `next_kickoff`, `lineup_set`, `cash`, `league_position`, `reports` — with dynamic 6h idle / smart kickoff wakeup / 60s–5m event-aware `xml_live`-only live match polling — zero extra containers).

---

## 🗺️ Target Deployment & Home Assistant Environment Spec

| Component | Target Specification | Integration Impact |
| :--- | :--- | :--- |
| **Runtime** | Home Assistant (Python 3.12+) | Pure Python Marketplace integration; no cross-compilation or extra container |
| **Timezone** | Home Assistant local timezone (`zoneinfo`, e.g., `Europe/Amsterdam`) | All match kickoffs & timers normalised to local time |
| **HA Deployment Path** | `<ha-config>/custom_components/hometrick/` | Installed via Home Assistant Marketplace or copied manually, then restart Home Assistant |
| **Secrets Policy** | Stored securely outside git | HA stores OAuth tokens in `.storage/core.config_entries` (no consumer secrets in proxy mode); PC CLI loads `.env`; proxy holds consumer secrets in Scaleway Function Secrets |
| **Dashboard UI** | Lovelace dashboard (`examples/dashboards/hometrick_dashboard.yaml`) | Consumes Club device entities (`sensor.<club>_*`, `binary_sensor.<club>_lineup_set`) |

---

## 🏛️ Python Project Layout & Architecture

```text
hometrick/
├── AGENTS.md                        # Architecture & cross-repo context
├── pyproject.toml                   # Python 3.12+ metadata, dependencies (`pychpp`, `python-dotenv`), pytest config
├── hacs.json                        # Home Assistant Marketplace manifest
├── .env.example                     # Template for HOMETRICK_PROXY_URL, CHPP_ACCESS_TOKEN, CHPP_ACCESS_TOKEN_SECRET, TEAM_ID
├── custom_components/
│   └── hometrick/
│       ├── __init__.py              # HA-free top-level or guarded HA imports so CLI can import client.py cleanly
│       ├── auth.py                  # CHPP OAuth 1.0a PIN-flow helpers (`get_auth_url`, `exchange_pin`, direct or proxy)
│       ├── formatting.py            # Lookup tables, constants, and pure formatting/date helpers
│       ├── client.py                # Shared `HattrickClient`, `ProxyCHPP`, status payload builder & re-exports
│       ├── locales/                 # Flat UI/report strings for `i18n.py` (HA-free; used by CLI, dossiers, and tests)
│       ├── translations/            # Home Assistant config/options flow localisation (required HA schema, mirrors `strings.json`)
│       └── reports/                 # Dossier CHPP fetching (`fetch.py`) and Markdown renderers (`squad.py`, `scouting.py`, `series.py`)
├── proxy/                           # Stateless Scaleway Serverless Functions OAuth 1.0a signing proxy (TypeScript + Web Crypto)
├── cli/
│   ├── auth_cli.py                  # Interactive OAuth 1.0a PIN exchange for local `.env`
│   └── export_md.py                 # Standalone Markdown dossier exporter
├── exports/                         # Generated Markdown files for LLM analysis (gitignored)
├── tests/                           # pytest unit tests with mocked `pychpp` models
├── testdata/                        # Reference CHPP XML fixtures
└── docs/
    ├── setup-and-oauth.md           # Home Assistant Marketplace & CHPP OAuth setup guide (plus optional CLI)
    └── proxy-deployment.md          # Scaleway Serverless Functions proxy deployment & debugging guide
```

---

## 📐 Core Engineering Rules

1. **CHPP Rate-Limit & Polling Discipline:**
   * Keep CHPP strictly read-only (no write OAuth scopes).
   * Never poll Hattrick's `live` endpoint (`xml_live`) when no match is active or imminent (`kickoff - 5m`).
   * Home Assistant `DataUpdateCoordinator` polls every **6 hours** when idle/scheduled (1h within 6h of kickoff if lineup is unset, with automatic wakeup at `kickoff - 5m`) and switches to **60s–5m event-aware polling** (`xml_live` only after the first snapshot, sleeping to `next_event_minute`) while a match is live. Post-match Markdown export is opt-in and finished-match details/lineups are cached in memory.
2. **CLI / Home Assistant Decoupling:**
   * `custom_components/hometrick/client.py`, `auth.py`, `formatting.py`, and `reports/` must never import `homeassistant`, so `cli/auth_cli.py`, `cli/export_md.py`, and `pytest` run on any PC without Home Assistant installed.
3. **Zero-Knowledge Credentials (CRITICAL):**
   * **NEVER** read `.env` or any other file that might contain secrets (tokens, keys, `.storage/*`).
   * **NEVER** ask the user for licence keys, consumer keys/secrets, OAuth tokens, or similar credentials.
   * Never hardcode CHPP keys or tokens. Load from `.env` in CLI scripts and from Home Assistant config entries in the integration.
4. **LLM-Friendly Markdown Exports:**
   * Exported Markdown files in `exports/` must include YAML frontmatter (`generated_at`, `team_id`, `season`, `week`) and clean Markdown tables.
5. **British English Spelling:**
   * All documentation, code, comments, docstrings, and configuration must use British English spelling (e.g., `normalised`, `localisation`, `authorisation`, `defence`), except where keeping American spelling is required to avoid breaking Hattrick/CHPP, Home Assistant, or other third-party APIs, schemas, or URLs.
6. **Verification Gate:**
   * Run `pytest -v` before finishing any Python code change.
   * Always verify every Python function has cyclomatic complexity `< 15` and `< 13` arguments.
   * Write separate `assert` statements in tests rather than composite `and` assertions.
7. **Readable Naming:**
   * Prefer clear, descriptive, full-word identifiers over cryptic or single-letter abbreviations (e.g., `fixture`, `home_team`, `away_team`, `home_goals`, `away_goals`, `match_datetime`, `player`, `translator` instead of `fx`, `ht`, `at`, `hg`, `ag`, `dt`, `p`, `tr`).
   * Keep standard domain acronyms (`id`, `url`, `tsi`, `chpp`, `html`, `eur`), standard i18n `Translator.t(...)`, and third-party API/schema names intact.
