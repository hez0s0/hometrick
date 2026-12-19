"""Constants for the HomeTrick Home Assistant integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "hometrick"
PLATFORMS = ["sensor"]

CONF_CONSUMER_KEY = "consumer_key"
CONF_CONSUMER_SECRET = "consumer_secret"
CONF_ACCESS_TOKEN = "access_token"
CONF_ACCESS_TOKEN_SECRET = "access_token_secret"
CONF_TEAM_ID = "team_id"
CONF_TEAM_NAME = "team_name"
CONF_PIN_CODE = "pin_code"
CONF_AUTO_EXPORT = "auto_export_after_match"

# Optional app-level CHPP consumer credentials (leave empty in git; override via env or UI).
DEFAULT_CONSUMER_KEY = ""
DEFAULT_CONSUMER_SECRET = ""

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
