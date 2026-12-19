"""Standalone CLI to export Hattrick squad and next-match scouting Markdown dossiers."""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

from custom_components.hometrick.client import (
    DEFAULT_TIMEZONE,
    HattrickClient,
    default_proxy_url,
)
from custom_components.hometrick.const import (
    ENV_ACCESS_TOKEN,
    ENV_ACCESS_TOKEN_SECRET,
    ENV_CONSUMER_KEY,
    ENV_CONSUMER_SECRET,
    ENV_LANGUAGE,
    ENV_PROXY_URL,
    ENV_TEAM_ID,
    ENV_TIMEZONE,
)
from custom_components.hometrick.i18n import SUPPORTED_LANGS


def _resolve_cli_credentials() -> tuple[str, str, str, str, str]:
    """Return `(proxy_url, consumer_key, consumer_secret, access_token, access_secret)`."""
    explicit_proxy = os.getenv(ENV_PROXY_URL, "").strip().rstrip("/")
    consumer_key = os.getenv(ENV_CONSUMER_KEY, "").strip()
    consumer_secret = os.getenv(ENV_CONSUMER_SECRET, "").strip()
    access_token = os.getenv(ENV_ACCESS_TOKEN, "").strip()
    access_secret = os.getenv(ENV_ACCESS_TOKEN_SECRET, "").strip()
    if explicit_proxy:
        return explicit_proxy, "", "", access_token, access_secret
    if consumer_key and consumer_secret:
        return "", consumer_key, consumer_secret, access_token, access_secret
    return default_proxy_url(), "", "", access_token, access_secret


def main(argv: list[str] | None = None) -> int:
    """Parse CLI flags, load `.env` credentials, and export Markdown dossiers."""
    load_dotenv()
    parser = argparse.ArgumentParser(description="Export Hattrick Markdown dossiers.")
    parser.add_argument("--out", default="exports", help="Output directory (default: exports)")
    parser.add_argument(
        "--team-id",
        type=int,
        default=int(os.getenv(ENV_TEAM_ID, "0") or "0"),
        help="Target Hattrick team ID (0 = primary club)",
    )
    parser.add_argument(
        "--series",
        action="store_true",
        default=False,
        help="Also export 03_series_and_strategy.md (extra CHPP requests)",
    )
    parser.add_argument(
        "--lang",
        choices=list(SUPPORTED_LANGS),
        default=os.getenv(ENV_LANGUAGE, "").strip().lower() or None,
        help=f"Report language override ({', '.join(SUPPORTED_LANGS)}; defaults to Hattrick user language)",
    )
    args = parser.parse_args(argv)

    proxy_url, consumer_key, consumer_secret, access_token, access_secret = (
        _resolve_cli_credentials()
    )
    has_auth = bool(proxy_url or (consumer_key and consumer_secret))
    if not (has_auth and access_token and access_secret):
        print(
            "Error: missing CHPP credentials in .env. Run `python -m cli.auth_cli` first.",
            file=sys.stderr,
        )
        return 1

    client = HattrickClient(
        consumer_key=consumer_key,
        consumer_secret=consumer_secret,
        access_token=access_token,
        access_token_secret=access_secret,
        team_id=args.team_id or None,
        timezone_name=os.getenv(ENV_TIMEZONE, DEFAULT_TIMEZONE),
        proxy_url=proxy_url,
    )
    export_kwargs: dict = {
        "output_dir": args.out,
        "team_id": args.team_id or None,
        "include_series": args.series,
    }
    if args.lang:
        export_kwargs["language"] = args.lang
    paths = client.export_markdown(**export_kwargs)
    print(f"Squad dossier:    {paths['squad']}")
    print(f"Scouting dossier: {paths['scouting']}")
    if "series" in paths:
        print(f"Series dossier:   {paths['series']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
