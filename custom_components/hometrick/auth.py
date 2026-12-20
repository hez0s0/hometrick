"""OAuth 1.0a PIN-flow helpers for the Hattrick CHPP API (direct or proxy mode)."""

from __future__ import annotations

import hashlib
import hmac
import os
import sys
import time

from pychpp import CHPP
import requests

from .const import (
    APP_VERSION,
    DEFAULT_PROXY_URL,
    ENV_PROXY_URL,
    HEADER_PROXY_CLIENT,
    HEADER_PROXY_SIGNATURE,
    HEADER_PROXY_TIMESTAMP,
    PROXY_CLIENT_SALT,
    PROXY_ROUTE_ACCESS_TOKEN,
    PROXY_ROUTE_REQUEST_TOKEN,
)

_PROXY_TIMEOUT_SECONDS = 15


def proxy_client_header() -> str:
    """Build the HomeTrick proxy client identifier with runtime tag (`ha` or `cli`)."""
    runtime = "ha" if "homeassistant" in sys.modules else "cli"
    return f"hometrick/{APP_VERSION} ({runtime})"


def build_proxy_headers(
    method: str,
    path: str,
    timestamp: int | None = None,
) -> dict[str, str]:
    """Build client identification and timestamped HMAC-SHA256 headers for proxy calls."""
    timestamp_str = str(int(time.time()) if timestamp is None else timestamp)
    client_header = proxy_client_header()
    payload = f"{timestamp_str}:{method.upper()}:{path}:{client_header}"
    signature = hmac.new(
        PROXY_CLIENT_SALT.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return {
        HEADER_PROXY_CLIENT: client_header,
        HEADER_PROXY_TIMESTAMP: timestamp_str,
        HEADER_PROXY_SIGNATURE: signature,
    }


def default_proxy_url() -> str:
    """Return the configured OAuth signing proxy base URL, or empty string if unset."""
    return (os.getenv(ENV_PROXY_URL, "") or DEFAULT_PROXY_URL).strip().rstrip("/")


def get_auth_url(
    consumer_key: str = "",
    consumer_secret: str = "",
    callback_url: str = "oob",
    scope: str = "",
    proxy_url: str = "",
) -> dict[str, str]:
    """Start OAuth 1.0a flow and return authorisation URL and request token pair."""
    clean_proxy = proxy_url.strip().rstrip("/")
    if clean_proxy:
        response = requests.post(
            f"{clean_proxy}{PROXY_ROUTE_REQUEST_TOKEN}",
            headers=build_proxy_headers("POST", PROXY_ROUTE_REQUEST_TOKEN),
            timeout=_PROXY_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        auth = response.json()
    else:
        chpp = CHPP(consumer_key=consumer_key, consumer_secret=consumer_secret)
        auth = chpp.get_auth(callback_url=callback_url, scope=scope)

    request_token = auth.get("request_token") or auth.get("oauth_token") or ""
    request_token_secret = (
        auth.get("request_token_secret") or auth.get("oauth_token_secret") or ""
    )
    url = auth.get("url") or ""
    if not (request_token and request_token_secret and url):
        raise RuntimeError(f"Incomplete OAuth request token response: {auth!r}")
    return {
        "url": url,
        "request_token": request_token,
        "request_token_secret": request_token_secret,
    }


def exchange_pin(
    consumer_key: str = "",
    consumer_secret: str = "",
    request_token: str = "",
    request_token_secret: str = "",
    pin: str = "",
    proxy_url: str = "",
) -> dict[str, str]:
    """Exchange OAuth 1.0a verifier PIN for permanent access token and secret."""
    clean_proxy = proxy_url.strip().rstrip("/")
    if clean_proxy:
        response = requests.post(
            f"{clean_proxy}{PROXY_ROUTE_ACCESS_TOKEN}",
            headers=build_proxy_headers("POST", PROXY_ROUTE_ACCESS_TOKEN),
            json={
                "request_token": request_token,
                "request_token_secret": request_token_secret,
                "pin": pin.strip(),
            },
            timeout=_PROXY_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        tokens = response.json()
    else:
        chpp = CHPP(consumer_key=consumer_key, consumer_secret=consumer_secret)
        tokens = chpp.get_access_token(
            request_token=request_token,
            request_token_secret=request_token_secret,
            code=pin.strip(),
        )

    access_token = (
        tokens.get("access_token")
        or tokens.get("key")
        or tokens.get("oauth_token")
        or ""
    )
    access_secret = (
        tokens.get("access_token_secret")
        or tokens.get("secret")
        or tokens.get("oauth_token_secret")
        or ""
    )
    if not (access_token and access_secret):
        raise RuntimeError(f"Incomplete OAuth access token response: {tokens!r}")
    return {
        "access_token": access_token,
        "access_token_secret": access_secret,
    }
