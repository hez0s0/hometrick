# ⚽ HomeTrick — Hattrick for Home Assistant (`hometrick`)

[![marketplace_badge](https://img.shields.io/badge/Marketplace-Custom-41BDF5.svg)](https://github.com/hacs/integration)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.1.0%2B-41BDF5.svg)
![Version](https://img.shields.io/badge/version-1.0.0-blue.svg)

A **Home Assistant Marketplace Integration** and standalone **CLI report exporter** for the [Hattrick](https://www.hattrick.org/) CHPP API (read-only OAuth 1.0a via `pychpp`). Track live matches, trigger goal/card automations, and generate Markdown club & scouting reports natively inside Home Assistant — with zero extra containers.

![HomeTrick Home Dashboard Showcase](docs/images/home-showcase.jpg)

---

## ✨ Features

- **Smart Match Polling (`sensor.<club>_match_status`)** — Polls every **6 hours** when idle (1h within 6h of kickoff if lineup is unset), wakes automatically at `kickoff - 5m`, and switches to **60s–5m event-aware polling** (`xml_live` only, sleeping to `next_event_minute`) during live matches.
- **Live Match Events (`hometrick_match_event`)** — Fires `GOAL`, `CARD`, `INJURY`, and `INFO` events for Home Assistant automations and notifications.
- **Matchday Radio Blueprint** — Included TTS + optional LLM commentary blueprint that announces live match events on your media players.
- **Markdown Reports** — Generates `01_squad_and_training.md`, `02_next_match_scouting.md`, and optional `03_series_and_strategy.md` on demand via `hometrick.export_markdown` / CLI, or optionally after matches (`LIVE -> FINISHED`, opt-in in integration options) with finished-match caching.
- **Multi-language (i18n)** — Supports 10 languages: **English (`en`)**, **Spanish (`es`)**, **Dutch (`nl`)**, **German (`de`)**, **French (`fr`)**, **Italian (`it`)**, **Portuguese (`pt`)**, **Catalan (`ca`)**, **Galician (`gl`)**, and **Basque (`eu`)**. Game terms are auto-detected from your Hattrick account via CHPP `translations.xml`, with optional overrides (`--lang` / `HATTRICK_LANG` / service `language`).

---

## 📦 Installation (Home Assistant Marketplace)

1. Open **Home Assistant Marketplace** in Home Assistant → **Integrations** → **⋮** (top right) → **Custom repositories**.
2. Add `https://github.com/hez0s0/hometrick` with category **Integration**.
3. Search for **HomeTrick** and click **Download**.
4. Restart Home Assistant.

---

## ⚙️ Configuration

HomeTrick uses a strictly read-only OAuth 1.0a flow via its stateless signing proxy (no CHPP Consumer Key or Secret required):

- In Home Assistant, go to **Settings → Devices & Services → Add Integration → HomeTrick**.
- Open the OAuth authorisation link, approve read-only access, and paste back the OAuth PIN.

> 🔒 **Privacy Disclosure (Proxy Mode):** Your Hattrick OAuth access token and secret transit the stateless OAuth signing proxy (Scaleway Serverless Functions, EU) in memory on each CHPP request so the proxy can compute the OAuth 1.0a HMAC-SHA1 signature. The proxy stores no user tokens or secrets and logs only anonymous action data. If you prefer not to use the default proxy, and you own a Consumer Key and Secret, self-host your own instance (see [Scaleway Proxy Deployment Guide](docs/proxy-deployment.md)).

![HomeTrick Config Flow](docs/images/config-flow.png)

To enable automatic post-match Markdown dossier exports, open **Settings → Devices & Services → HomeTrick → Configure** and tick **Automatically export Markdown dossiers after matches finish**.

![HomeTrick Options — Automatic Markdown Export](docs/images/options-export-md.png)

---

## 🧩 Entities, Events & Services

Each configured team creates a Club device (`<team_name>`) with native Home Assistant entities:

| Type | Name | Description |
| :--- | :--- | :--- |
| **Sensor** | `sensor.<club>_match_status` | Match state (`IDLE`, `SCHEDULED`, `LIVE`, `FINISHED`) plus unrecorded `live`, `next_match`, `league_table`, and `training` attributes. |
| **Sensor** | `sensor.<club>_next_kickoff` | Next scheduled match kickoff (`timestamp`) for native countdowns and time triggers. |
| **Binary Sensor** | `binary_sensor.<club>_lineup_set` | `on` when match orders are submitted for the next fixture, `off` when missing. |
| **Sensor** | `sensor.<club>_cash` | Club cash balance in `EUR` (`monetary`, `total`) with `expected_cash_eur` and `weekly_net_eur` attributes. |
| **Sensor** | `sensor.<club>_league_position` | Current league table rank (`measurement`) with `series_name`, `team_spirit`, `confidence`, and `fan_mood` attributes. |
| **Sensor** | `sensor.<club>_reports` | Latest exported Markdown dossiers (`squad_md`, `scouting_md`, `series_md`, excluded from Recorder) for Lovelace `markdown` cards. |
| **Event** | `hometrick_match_event` | Fired during live matches with `GOAL`, `CARD`, `INJURY`, or `INFO` payloads. |
| **Service** | `hometrick.export_markdown` | Generates Markdown squad, scouting, and optional series reports on demand (supports `language` override). |

---

## 🎨 Dashboards & Automations

Ready-to-use templates using only native Home Assistant features:

- **Minimal Starter Dashboard:** [`examples/dashboards/hometrick_dashboard.yaml`](examples/dashboards/hometrick_dashboard.yaml) — Simple stock cards (`markdown`, `conditional`, `entities`). Create a new dashboard in HA, open **Edit → Raw configuration editor**, and paste the file contents.
- **Matchday Command Centre:** [`examples/dashboards/hometrick_matchday_dashboard.yaml`](examples/dashboards/hometrick_matchday_dashboard.yaml) — `sections` view focused on live matchday: adaptive scoreboard (`LIVE`, `FINISHED`, `SCHEDULED`), conditional match events timeline, economy/morale snapshot, training, sync status, and league standings (includes a sample `LIVE` state snippet for previewing/screenshots; HA's Markdown sanitiser renders HTML tables with default styling).
- **Home Dashboard Showcase (Compact Widget):** [`examples/dashboards/hometrick_home_showcase.yaml`](examples/dashboards/hometrick_home_showcase.yaml) — Example everyday Home Assistant dashboard showing a drop-in compact HomeTrick HUD card alongside native clock, weather, lights, thermostat, and energy distribution cards. Optional `card-mod` (Marketplace) adds the dark frosted glass look shown above and is safely ignored without it. Replace the placeholder entity IDs (`my_club`, `climate.living_room`, `light.entrance`, `light.garden_floodlight`, `weather.home`) with your own.
- **Matchday Radio (TTS + Optional LLM):** [`examples/automation/hometrick_matchday_radio.yaml`](examples/automation/hometrick_matchday_radio.yaml) — Listens for `hometrick_match_event`, filters by event type, optionally rewrites the commentary via any HA Conversation/LLM agent (`conversation.process`), and speaks it via `tts.speak` on your `media_player`.
- **Matchday Lights:** [`examples/automation/hometrick_matchday_lights.yaml`](examples/automation/hometrick_matchday_lights.yaml) — Flashes selected RGB lights on live `GOAL`, `CARD`, and `INJURY` events plus optional full-time win/draw/loss pulses, restoring the previous light state via `scene.create`.

> **Two-tab layout (`hometrick_dashboard.yaml`):**
> - **Matchday & Club** (`⚽` icon, `/<dashboard>/hometrick`) — Live/next match, club economy, training, league standings, and the **Export** button (`hometrick.export_markdown`).
> - **Reports** (`📄` icon, `/<dashboard>/reports`) — Displays the exported Markdown dossiers (`scouting_md`, `squad_md`, and optional `series_md`) from `sensor.<club>_reports`. If you use `?kiosk=`, the top tab bar is hidden; open `/<dashboard>/reports` directly to view reports.

![Matchday & Club Tab](docs/images/dashboard-matchday-tab-v2.png)

![Reports Tab — Exported Markdown Dossiers](docs/images/dashboard-reports-tab-v2.jpg)

---

## 💻 Standalone PC CLI (Optional)

You can run the OAuth helper and Markdown report exporter directly on a PC without Home Assistant installed.

<details>
<summary>CLI setup, commands, and options</summary>

### 1. Install Dependencies

Create and activate a virtual environment:

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Then install dependencies (same command on all platforms once activated):

```bash
python -m pip install -e ".[dev]"
```

### 2. Configure `.env` & Authorise
1. Copy `.env.example` to `.env` (`cp .env.example .env`). `HOMETRICK_PROXY_URL` is preconfigured; override it only if self-hosting the proxy.
2. Run the interactive OAuth PIN exchange:
   ```bash
   python -m cli.auth_cli
   ```
3. Paste the returned `CHPP_ACCESS_TOKEN` and `CHPP_ACCESS_TOKEN_SECRET` into `.env`.

### 3. CLI Commands

With `.venv` activated:

| Command | Description |
| :--- | :--- |
| `python -m cli.auth_cli` | Interactive OAuth 1.0a flow (`request_token` -> PIN -> `access_token`) |
| `python -m cli.export_md` | Generates `exports/01_squad_and_training.md` and `exports/02_next_match_scouting.md` |
| `python -m cli.export_md --series` | Also generates `exports/03_series_and_strategy.md` (extra CHPP requests) |
| `python -m cli.export_md --lang es --out exports/es` | Export reports in Spanish (supports `en`, `es`, `nl`, `de`, `fr`, `it`, `pt`, `ca`, `gl`, `eu`) |
| `python -m pytest -v` | Runs unit tests against mocked `pychpp` responses |

Optional flags for `cli.export_md`: `--out <dir>` (default `exports`), `--team-id <id>` (overrides `TEAM_ID`), `--series`, and `--lang <code>` (`en`, `es`, `nl`, `de`, `fr`, `it`, `pt`, `ca`, `gl`, `eu`; defaults to `HATTRICK_LANG` or your Hattrick account language).

</details>

---

## 📁 Project Layout

```text
hometrick/
├── custom_components/hometrick/  # Home Assistant Marketplace integration & shared HA-free CHPP client
├── proxy/                       # Stateless Scaleway Serverless Functions OAuth 1.0a signing proxy
├── examples/automation/         # Home Assistant automation blueprints (Matchday Radio, Matchday Lights)
├── examples/dashboards/         # Stock Home Assistant Lovelace dashboard YAML
├── cli/                         # Standalone PC scripts (auth_cli.py, export_md.py)
├── tests/                       # pytest unit tests
├── testdata/                    # Reference CHPP XML fixtures
├── docs/                        # Setup & OAuth documentation
├── hacs.json                    # Home Assistant Marketplace repository metadata
└── pyproject.toml               # Python packaging & pytest config
```

## 📚 Documentation

- [Setup & OAuth Guide](docs/setup-and-oauth.md)
- [Scaleway Proxy Deployment & Debugging Guide](docs/proxy-deployment.md)
- [Markdown Exports & CHPP Endpoint Reference](docs/markdown-exports.md)
- [Architecture & Design](docs/design.md)
- [Architecture & Agent Guide](AGENTS.md)
