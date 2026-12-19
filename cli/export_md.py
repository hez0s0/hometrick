"""Standalone CLI to export Hattrick squad and next-match scouting Markdown dossiers."""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

from custom_components.hometrick.client import DEFAULT_TIMEZONE, HattrickClient
from custom_components.hometrick.i18n import SUPPORTED_LANGS


def main(argv: list[str] | None = None) -> int:
    """Parse CLI flags, load `.env` credentials, and export Markdown dossiers."""
    load_dotenv()
    parser = argparse.ArgumentParser(description="Export Hattrick Markdown dossiers.")
    parser.add_argument("--out", default="exports", help="Output directory (default: exports)")
    parser.add_argument(
        "--team-id",
        type=int,
        default=int(os.getenv("TEAM_ID", "0") or "0"),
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
        default=os.getenv("HATTRICK_LANG", "").strip().lower() or None,
        help=f"Report language override ({', '.join(SUPPORTED_LANGS)}; defaults to Hattrick user language)",
    )
    args = parser.parse_args(argv)

    consumer_key = os.getenv("CHPP_CONSUMER_KEY", "").strip()
    consumer_secret = os.getenv("CHPP_CONSUMER_SECRET", "").strip()
    access_token = os.getenv("CHPP_ACCESS_TOKEN", "").strip()
    access_secret = os.getenv("CHPP_ACCESS_TOKEN_SECRET", "").strip()
    if not (consumer_key and consumer_secret and access_token and access_secret):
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
        timezone_name=os.getenv("HATTRICK_TIMEZONE", DEFAULT_TIMEZONE),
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
