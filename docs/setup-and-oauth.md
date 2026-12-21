# Home Assistant Marketplace & CHPP OAuth Setup

The preferred way to install and run **HomeTrick** is directly inside Home Assistant via the **Home Assistant Marketplace**. The standalone Python CLI is also available as a secondary method if you want to export Markdown dossiers on a PC without Home Assistant.

## 1. Install via Home Assistant Marketplace (Recommended)

1. Open **Home Assistant Marketplace** in Home Assistant -> **Integrations** -> **⋮** (top right) -> **Custom repositories**.
2. Add `https://github.com/hez0s0/hometrick` with category **Integration**.
3. Search for **HomeTrick** and click **Download**.
4. Restart Home Assistant.

*(For manual deployment during development, copy `custom_components/hometrick` to `<ha-config>/custom_components/` and restart Home Assistant.)*

```bash
scp -r custom_components/hometrick <user>@<ha-host>:<ha-config>/custom_components/
```

## 2. Authorise with Hattrick (OAuth 1.0a PIN)

HomeTrick authenticates via a stateless OAuth 1.0a signing proxy (Scaleway Serverless Functions, EU), so no CHPP Consumer Key or Secret is required. Your OAuth access tokens transit the proxy in memory to sign CHPP requests and are never stored by the proxy.

1. In Home Assistant, go to **Settings -> Devices & Services -> Add Integration -> HomeTrick**.
2. Open the printed OAuth authorisation link in your browser.
3. Approve read-only access and copy the verification PIN code.
4. Paste the PIN back into the Home Assistant setup flow.

Tokens are stored automatically in Home Assistant's `.storage/core.config_entries`.

To enable automatic post-match Markdown dossier exports, open **Settings -> Devices & Services -> HomeTrick -> Configure** and tick **Automatically export Markdown dossiers after matches finish**.

See the [Scaleway Proxy Deployment Guide](proxy-deployment.md) if you want to deploy or self-host your own proxy instance.

---

## 3. Standalone Python CLI (Secondary / Optional)

If you want to run the OAuth helper or export Markdown dossiers on a PC without Home Assistant installed, you can use the standalone CLI.

### 3.1 Set Up Python Environment

Requires Python 3.12+.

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

Once activated, all remaining commands are identical on Linux, macOS, and Windows:

```bash
python -m pip install -e ".[dev]"
```

*(On Windows, `tzdata` is installed automatically via `pyproject.toml` so `zoneinfo.ZoneInfo("Europe/Amsterdam")` works out of the box.)*

### 3.2 Configure `.env`

```bash
cp .env.example .env
```

*(In PowerShell, `cp` is an alias for `Copy-Item`.)*

`HOMETRICK_PROXY_URL` is preconfigured by default via `DEFAULT_PROXY_URL`. Override it in `.env` only if self-hosting:

```dotenv
# Stateless OAuth signing proxy (override here only if self-hosting):
HOMETRICK_PROXY_URL=https://hometrickokxtq32r-hometrick-proxy.functions.fnc.fr-par.scw.cloud

TEAM_ID=0
HATTRICK_TIMEZONE=Europe/Amsterdam
```

### 3.3 Generate Permanent Access Tokens (`cli.auth_cli`)

Run the interactive OAuth 1.0a out-of-band flow:

```bash
python -m cli.auth_cli
```

1. Open the printed `https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=...` URL in your browser.
2. Approve read-only access and copy the verification PIN code.
3. Paste the PIN into the terminal prompt.
4. Copy the printed `CHPP_ACCESS_TOKEN` and `CHPP_ACCESS_TOKEN_SECRET` values into `.env` (and back them up securely).

### 3.4 Export Markdown Dossiers (`cli.export_md`)

Generate AI-ready Markdown dossiers for squad analysis and next-match scouting:

```bash
python -m cli.export_md
```

Optional arguments:
- `--out <dir>`: custom output directory (default: `exports`).
- `--team-id <id>`: target a specific club ID if you manage multiple teams (default: `TEAM_ID` from `.env`, or primary club when `0`).
- `--series`: also generate `exports/03_series_and_strategy.md` (requires extra CHPP requests).
- `--lang <code>`: override report language (`en`, `es`, `nl`, `de`, `fr`, `it`, `pt`, `ca`, `gl`, `eu`; defaults to `HATTRICK_LANG` or your Hattrick account language).

Outputs:
- `exports/01_squad_and_training.md`
- `exports/02_next_match_scouting.md`
- `exports/03_series_and_strategy.md` (when `--series` is passed)
