"""Constants for the HomeTrick Home Assistant integration and shared CHPP client."""

from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path

DOMAIN = "hometrick"
PLATFORMS = ["sensor"]
SENSOR_ENTITY_ID = "sensor.hometrick_status"
REPORTS_SENSOR_ENTITY_ID = "sensor.hometrick_reports"
REPORT_UNRECORDED_ATTRIBUTES = frozenset({"squad_md", "scouting_md", "series_md"})


def _load_manifest_version() -> str:
    """Read the integration version from manifest.json as the single source of truth."""
    manifest_path = Path(__file__).with_name("manifest.json")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        version = str(data.get("version", "")).strip()
        return version or "0.0.0"
    except (OSError, ValueError):
        return "0.0.0"


APP_VERSION = _load_manifest_version()

CONF_CONSUMER_KEY = "consumer_key"
CONF_CONSUMER_SECRET = "consumer_secret"
CONF_PROXY_URL = "proxy_url"
CONF_ACCESS_TOKEN = "access_token"
CONF_ACCESS_TOKEN_SECRET = "access_token_secret"
CONF_TEAM_ID = "team_id"
CONF_TEAM_NAME = "team_name"
CONF_PIN_CODE = "pin_code"
CONF_AUTO_EXPORT = "auto_export_after_match"

# Environment variable names shared by CLI and optional HA overrides.
ENV_PROXY_URL = "HOMETRICK_PROXY_URL"
ENV_CONSUMER_KEY = "CHPP_CONSUMER_KEY"
ENV_CONSUMER_SECRET = "CHPP_CONSUMER_SECRET"
ENV_ACCESS_TOKEN = "CHPP_ACCESS_TOKEN"
ENV_ACCESS_TOKEN_SECRET = "CHPP_ACCESS_TOKEN_SECRET"
ENV_TEAM_ID = "TEAM_ID"
ENV_TIMEZONE = "HATTRICK_TIMEZONE"
ENV_LANGUAGE = "HATTRICK_LANG"

# Stateless OAuth signing proxy routes and headers.
PROXY_ROUTE_REQUEST_TOKEN = "/oauth/request_token"
PROXY_ROUTE_ACCESS_TOKEN = "/oauth/access_token"
PROXY_ROUTE_CHPP = "/chpp"
HEADER_CHPP_TOKEN = "X-CHPP-Token"
HEADER_CHPP_TOKEN_SECRET = "X-CHPP-Token-Secret"
HEADER_PROXY_CLIENT = "X-HomeTrick-Client"
HEADER_PROXY_TIMESTAMP = "X-HomeTrick-Timestamp"
HEADER_PROXY_SIGNATURE = "X-HomeTrick-Signature"
# Public HMAC salt deters casual probes and replay, not a secret against repo readers.
PROXY_CLIENT_SALT = "hometrick-proxy-v1"

# Default stateless Scaleway Serverless Functions OAuth signing proxy URL (overridable via HOMETRICK_PROXY_URL).
DEFAULT_PROXY_URL = "https://hometrickokxtq32r-hometrick-proxy.functions.fnc.fr-par.scw.cloud"

# Optional app-level CHPP consumer credentials (leave empty in git; override via env or UI).
DEFAULT_CONSUMER_KEY = ""
DEFAULT_CONSUMER_SECRET = ""

# Sensor match states.
STATE_IDLE = "IDLE"
STATE_SCHEDULED = "SCHEDULED"
STATE_LIVE = "LIVE"
STATE_FINISHED = "FINISHED"

# Normalised live match event types.
EVENT_TYPE_GOAL = "GOAL"
EVENT_TYPE_CARD = "CARD"
EVENT_TYPE_INJURY = "INJURY"
EVENT_TYPE_INFO = "INFO"

# CHPP XML API status and endpoint literals.
CHPP_MATCH_STATUS_ONGOING = "ONGOING"
CHPP_MATCH_STATUS_UPCOMING = "UPCOMING"
CHPP_MATCH_STATUS_FINISHED = "FINISHED"
CHPP_SOURCE_SYSTEM_HATTRICK = "Hattrick"
CHPP_LIVE_ACTION_VIEW_ALL = "viewAll"
CHPP_FILE_MATCH_ORDERS = "matchorders"
CHPP_MATCH_ORDERS_VERSION = "3.1"
CHPP_ACTION_VIEW = "view"
CHPP_ACTION_DETAILS = "details"

# Home Assistant ConfigFlow step IDs and error keys (matching strings.json).
STEP_USER = "user"
STEP_PIN = "pin"
STEP_INIT = "init"
ERROR_CANNOT_CONNECT = "cannot_connect"
ERROR_INVALID_AUTH = "invalid_auth"
ERROR_MISSING_CONSUMER_CREDENTIALS = "missing_consumer_credentials"

POLL_INTERVAL_IDLE = timedelta(hours=6)
POLL_INTERVAL_LINEUP_CHECK = timedelta(hours=1)
POLL_INTERVAL_LIVE = timedelta(seconds=60)
POLL_INTERVAL_LIVE_MAX = timedelta(minutes=5)
PRE_MATCH_WINDOW_HOURS = 5.0 / 60.0

EVENT_MATCH_EVENT = "hometrick_match_event"
SERVICE_EXPORT_MARKDOWN = "export_markdown"
DEFAULT_EXPORT_SUBDIR = ("exports", "hometrick")

STATUS_ATTRIBUTES = (
    "team_name",
    "team_id",
    "league_position",
    "series_name",
    "cash_eur",
    "expected_cash_eur",
    "weekly_net_eur",
    "fan_mood",
    "team_spirit",
    "confidence",
    "training",
    "league_table",
    "next_match",
    "live",
    "last_updated",
)
