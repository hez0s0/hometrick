"""OAuth 1.0a PIN-flow helpers for the Hattrick CHPP API."""

from __future__ import annotations

from pychpp import CHPP


def get_auth_url(
    consumer_key: str,
    consumer_secret: str,
    callback_url: str = "oob",
    scope: str = "",
) -> dict[str, str]:
    """Start OAuth 1.0a flow and return authorisation URL and request token pair."""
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
    consumer_key: str,
    consumer_secret: str,
    request_token: str,
    request_token_secret: str,
    pin: str,
) -> dict[str, str]:
    """Exchange OAuth 1.0a verifier PIN for permanent access token and secret."""
    chpp = CHPP(consumer_key=consumer_key, consumer_secret=consumer_secret)
    tokens = chpp.get_access_token(
        request_token=request_token,
        request_token_secret=request_token_secret,
        code=pin.strip(),
    )
    access_token = tokens.get("key") or tokens.get("oauth_token") or ""
    access_secret = tokens.get("secret") or tokens.get("oauth_token_secret") or ""
    if not (access_token and access_secret):
        raise RuntimeError(f"Incomplete OAuth access token response: {tokens!r}")
    return {
        "access_token": access_token,
        "access_token_secret": access_secret,
    }
