"""Interactive CHPP OAuth 1.0a PIN exchange CLI for local `.env` setup."""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv

from custom_components.hometrick.client import exchange_pin, get_auth_url


def main() -> int:
    """Run the interactive OAuth 1.0a PIN exchange and print `.env` access tokens."""
    load_dotenv()
    consumer_key = os.getenv("CHPP_CONSUMER_KEY", "").strip()
    consumer_secret = os.getenv("CHPP_CONSUMER_SECRET", "").strip()
    if not (consumer_key and consumer_secret):
        print(
            "Error: set CHPP_CONSUMER_KEY and CHPP_CONSUMER_SECRET in .env first.",
            file=sys.stderr,
        )
        return 1

    auth = get_auth_url(consumer_key=consumer_key, consumer_secret=consumer_secret)
    print("\n1. Open this URL in your browser and authorise the application:\n")
    print(f"   {auth['url']}\n")
    pin = input("2. Enter the verification PIN from Hattrick: ").strip()
    if not pin:
        print("Error: PIN cannot be empty.", file=sys.stderr)
        return 1

    tokens = exchange_pin(
        consumer_key=consumer_key,
        consumer_secret=consumer_secret,
        request_token=auth["request_token"],
        request_token_secret=auth["request_token_secret"],
        pin=pin,
    )
    print("\nAdd these lines to your .env file (and back them up securely):\n")
    print(f"CHPP_ACCESS_TOKEN={tokens['access_token']}")
    print(f"CHPP_ACCESS_TOKEN_SECRET={tokens['access_token_secret']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
