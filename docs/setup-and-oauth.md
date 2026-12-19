# CHPP OAuth 1.0a Setup & CLI Usage

## 1. OAuth Signing Proxy

HomeTrick authenticates via a stateless OAuth 1.0a signing proxy (Scaleway Serverless Functions, EU) so no CHPP Consumer Key or Secret is required. Your OAuth access tokens transit the proxy in memory to sign CHPP requests and are never stored by the proxy.

See the [Scaleway Proxy Deployment Guide](proxy-deployment.md) if you want to deploy or self-host your own instance.

## 2. Set Up Python Environment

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

## 3. Configure `.env`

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

## 4. Generate Permanent Access Tokens (`cli.auth_cli`)

Run the interactive OAuth 1.0a out-of-band flow:

```bash
python -m cli.auth_cli
```

1. Open the printed `https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=...` URL in your browser.
2. Approve read-only access and copy the verification PIN code.
3. Paste the PIN into the terminal prompt.
4. Copy the printed `CHPP_ACCESS_TOKEN` and `CHPP_ACCESS_TOKEN_SECRET` values into `.env` (and back them up securely).

## 5. Export Markdown Dossiers (`cli.export_md`)

Generate AI-ready Markdown dossiers for squad analysis and next-match scouting:

```bash
python -m cli.export_md
```

Optional arguments:
- `--out <dir>`: custom output directory (default: `exports`).
- `--team-id <id>`: target a specific club ID if you manage multiple teams (default: `TEAM_ID` from `.env`, or primary club when `0`).
- `--series`: also generate `exports/03_series_and_strategy.md` (requires extra CHPP requests).
- `--lang en|es|nl`: override report language (defaults to `HATTRICK_LANG` or your Hattrick account language).

Outputs:
- `exports/01_squad_and_training.md`
- `exports/02_next_match_scouting.md`
- `exports/03_series_and_strategy.md` (when `--series` is passed)

## 6. Home Assistant Deployment

The integration runs natively inside Home Assistant's Python event loop — no separate container or cross-compilation is needed:

- **Via HACS:** Add this repository as a custom repository (Category: **Integration**), download **Hattrick**, and restart Home Assistant.
- **Manual deploy during development:**
  ```bash
  scp -r custom_components/hometrick <user>@<ha-host>:<ha-config>/custom_components/
  ```
  Then restart Home Assistant.
- **OAuth in Home Assistant:** Go to **Settings -> Devices & Services -> Add Integration -> Hattrick** and complete the PIN flow in the UI ConfigFlow (tokens are stored automatically in Home Assistant's `.storage/core.config_entries`).
