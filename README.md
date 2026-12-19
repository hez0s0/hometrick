# ⚽ HomeTrick — Hattrick for Home Assistant (`hometrick`)

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.1.0%2B-41BDF5.svg)
![Version](https://img.shields.io/badge/version-0.1.0-blue.svg)

A pure Python **HACS Custom Integration** and standalone **CLI report exporter** for the [Hattrick](https://www.hattrick.org/) CHPP API (read-only OAuth 1.0a via `pychpp`). Track live matches, trigger goal/card automations, and generate Markdown club & scouting reports natively inside Home Assistant — with zero extra containers.

> 📸 **Screenshot Placeholder — Dashboard & Live Match HUD**
> _Add a screenshot of the Lovelace dashboard card here (e.g., `docs/images/dashboard-preview.png`)._
<!-- ![Hattrick Lovelace Dashboard](https://raw.githubusercontent.com/hez0s0/hometrick/main/docs/images/dashboard-preview.png) -->

---

## ✨ Features

- **Smart Match Polling (`sensor.hometrick_status`)** — Polls every **6 hours** when idle (1h within 6h of kickoff if lineup is unset), wakes automatically at `kickoff - 5m`, and switches to **60s–5m event-aware polling** (`xml_live` only, sleeping to `next_event_minute`) during live matches.
- **Live Match Events (`hometrick_match_event`)** — Fires `GOAL`, `CARD`, `INJURY`, and `INFO` events for Home Assistant automations and notifications.
- **Matchday Radio Blueprint** — Included TTS + optional LLM commentary blueprint that announces live match events on your media players.
- **Markdown Reports** — Generates `01_squad_and_training.md`, `02_next_match_scouting.md`, and optional `03_series_and_strategy.md` on demand via `hometrick.export_markdown` / CLI, or optionally after matches (`LIVE -> FINISHED`, opt-in in integration options) with finished-match caching.
- **Multi-language (i18n)** — Supports **English (`en`)**, **Spanish (`es`)**, and **Dutch (`nl`)**. Game terms are auto-detected from your Hattrick account via CHPP `translations.xml`, with optional overrides (`--lang` / `HATTRICK_LANG` / service `language`).

---

## 📦 Installation (HACS)

1. Open **HACS** in Home Assistant → **Integrations** → **⋮** (top right) → **Custom repositories**.
2. Add `https://github.com/hez0s0/hometrick` with category **Integration**.
3. Search for **Hattrick** and click **Download**.
4. Restart Home Assistant.

---

## ⚙️ Configuration

HomeTrick supports two OAuth 1.0a modes (both strictly read-only):

- **Proxy Mode (recommended when `DEFAULT_PROXY_URL` or `HOMETRICK_PROXY_URL` is configured):** In Home Assistant, go to **Settings → Devices & Services → Add Integration → Hattrick**. You land directly on the OAuth authorisation link + PIN step — no CHPP Consumer Key or Secret is required.
- **Direct Developer Mode:** Request a **Consumer Key** and **Consumer Secret** from the [Hattrick CHPP Portal](https://chpp.hattrick.org/), add the integration in Home Assistant, enter your keys, open the authorisation link, and paste back the OAuth PIN.

> 🔒 **Privacy Disclosure (Proxy Mode):** When using the stateless OAuth signing proxy (Scaleway Serverless Functions, EU), your Hattrick OAuth access token and secret transit the proxy in memory on each CHPP request so the proxy can compute the OAuth 1.0a HMAC-SHA1 signature. The proxy stores no user tokens or secrets and logs only `{ file, action, client, status, ms }` where `client` is an 8-character SHA-256 prefix. If you prefer direct Hattrick-to-Home-Assistant communication, use Direct Developer Mode or self-host the proxy (see [Scaleway Proxy Deployment Guide](docs/proxy-deployment.md)).

> 📸 **Screenshot Placeholder — Config Flow & OAuth Setup**
> _Add a screenshot of the Home Assistant config flow / OAuth PIN step here (e.g., `docs/images/config-flow.png`)._
<!-- ![Hattrick Config Flow](https://raw.githubusercontent.com/hez0s0/hometrick/main/docs/images/config-flow.png) -->

---

## 🧩 Entities, Events & Services

| Type | Name | Description |
| :--- | :--- | :--- |
| **Sensor** | `sensor.hometrick_status` | Current match state, kickoff times, live score, and club status attributes. |
| **Event** | `hometrick_match_event` | Fired during live matches with `GOAL`, `CARD`, `INJURY`, or `INFO` payloads. |
| **Service** | `hometrick.export_markdown` | Generates Markdown squad, scouting, and optional series reports on demand (supports `language` override). |

---

## 🎨 Dashboards & Automations

Ready-to-use templates using only native Home Assistant features:

- **Stock Lovelace Dashboard:** [`examples/dashboards/hometrick_dashboard.yaml`](examples/dashboards/hometrick_dashboard.yaml) — Built with standard cards (`markdown`, `conditional`, `entities`). Create a new dashboard in HA, open **Edit → Raw configuration editor**, and paste the file contents.
- **Matchday Radio (TTS + Optional LLM):** [`blueprints/automation/hometrick_matchday_radio.yaml`](blueprints/automation/hometrick_matchday_radio.yaml) — Listens for `hometrick_match_event`, filters by event type, optionally rewrites the commentary via any HA Conversation/LLM agent (`conversation.process`), and speaks it via `tts.speak` on your `media_player`.

> 📸 **Screenshot Placeholder — Markdown Report Output**
> _Add a screenshot or preview of a generated Markdown report (`01_squad_and_training.md` or `02_next_match_scouting.md`) here (e.g., `docs/images/markdown-report.png`)._
<!-- ![Markdown Report Preview](https://raw.githubusercontent.com/hez0s0/hometrick/main/docs/images/markdown-report.png) -->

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
1. Copy `.env.example` to `.env` (`cp .env.example .env`) and set either `HOMETRICK_PROXY_URL` (proxy mode, no consumer keys needed) or `CHPP_CONSUMER_KEY` and `CHPP_CONSUMER_SECRET` (direct mode).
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
| `python -m cli.export_md --lang es --out exports/es` | Export reports in Spanish (supports `en`, `es`, `nl`) |
| `python -m pytest -v` | Runs unit tests against mocked `pychpp` responses |

Optional flags for `cli.export_md`: `--out <dir>` (default `exports`), `--team-id <id>` (overrides `TEAM_ID`), `--series`, and `--lang en|es|nl` (defaults to `HATTRICK_LANG` or your Hattrick account language).

</details>

---

## 📁 Project Layout

```text
hometrick/
├── custom_components/hometrick/  # HACS integration & shared HA-free CHPP client
├── proxy/                       # Stateless Scaleway Serverless Functions OAuth 1.0a signing proxy
├── blueprints/automation/       # Home Assistant automation blueprints (Matchday Radio)
├── examples/dashboards/         # Stock Home Assistant Lovelace dashboard YAML
├── cli/                         # Standalone PC scripts (auth_cli.py, export_md.py)
├── tests/                       # pytest unit tests
├── testdata/                    # Reference CHPP XML fixtures
├── docs/                        # Setup & OAuth documentation
├── hacs.json                    # HACS repository metadata
└── pyproject.toml               # Python packaging & pytest config
```

## 📚 Documentation

- [Setup & OAuth Guide](docs/setup-and-oauth.md)
- [Scaleway Proxy Deployment & Debugging Guide](docs/proxy-deployment.md)
- [Markdown Exports & CHPP Endpoint Reference](docs/markdown-exports.md)
- [Architecture & Design](docs/design.md)
- [Architecture & Agent Guide](AGENTS.md)
