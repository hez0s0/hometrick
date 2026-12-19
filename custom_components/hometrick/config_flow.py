"""Config flow for the Hattrick CHPP OAuth 1.0a integration.

Two-step OAuth flow:
    async_step_user (consumer key/secret, optional team_id)
            |  (auto-skipped when default/env keys exist and auth succeeds)
            v
    request OAuth URL -> async_step_pin (PIN or credential override)
            |
            v
    exchange PIN -> fetch_status(include_live=False) -> create config entry
"""

from __future__ import annotations

import os
from typing import Any

from homeassistant import config_entries  # type: ignore
from homeassistant.data_entry_flow import FlowResult  # type: ignore
import voluptuous as vol  # type: ignore

from .client import DEFAULT_TIMEZONE, HattrickClient, default_proxy_url, exchange_pin, get_auth_url
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_ACCESS_TOKEN_SECRET,
    CONF_AUTO_EXPORT,
    CONF_CONSUMER_KEY,
    CONF_CONSUMER_SECRET,
    CONF_PIN_CODE,
    CONF_PROXY_URL,
    CONF_TEAM_ID,
    CONF_TEAM_NAME,
    DEFAULT_CONSUMER_KEY,
    DEFAULT_CONSUMER_SECRET,
    DOMAIN,
    ENV_CONSUMER_KEY,
    ENV_CONSUMER_SECRET,
    ERROR_CANNOT_CONNECT,
    ERROR_INVALID_AUTH,
    ERROR_MISSING_CONSUMER_CREDENTIALS,
    STEP_INIT,
    STEP_PIN,
    STEP_USER,
)


def _default_consumer_credentials() -> tuple[str, str]:
    """Read default CHPP consumer credentials from constants or environment variables."""
    key = (DEFAULT_CONSUMER_KEY or os.getenv(ENV_CONSUMER_KEY, "")).strip()
    secret = (DEFAULT_CONSUMER_SECRET or os.getenv(ENV_CONSUMER_SECRET, "")).strip()
    return key, secret


class HattrickConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a 2-step CHPP OAuth 1.0a config flow for Hattrick.

    Responsibilities:
    - Collect consumer credentials and obtain an OAuth 1.0a authorisation URL.
    - Auto-skip Step 1 when default or environment consumer keys succeed.
    - Exchange the PIN for access tokens and verify team ID uniqueness before entry creation.
    """

    VERSION = 1

    def __init__(self) -> None:
        """Initialise transient OAuth flow state."""
        self._consumer_key: str = ""
        self._consumer_secret: str = ""
        self._proxy_url: str = ""
        self._team_id: int | None = None
        self._auth: dict[str, str] | None = None

    async def _async_request_auth(
        self, key: str = "", secret: str = "", proxy_url: str = ""
    ) -> str | None:
        """Store OAuth mode settings and fetch an OAuth 1.0a authorisation URL."""
        self._consumer_key = key
        self._consumer_secret = secret
        self._proxy_url = proxy_url.strip().rstrip("/")
        try:
            if self._proxy_url:
                self._auth = await self.hass.async_add_executor_job(
                    lambda: get_auth_url(proxy_url=self._proxy_url)
                )
            else:
                self._auth = await self.hass.async_add_executor_job(
                    get_auth_url, self._consumer_key, self._consumer_secret
                )
        except Exception:
            return ERROR_CANNOT_CONNECT
        return None

    async def _async_exchange_pin(
        self, pin_code: str
    ) -> tuple[dict[str, str], dict[str, Any]]:
        """Exchange an OAuth PIN for access tokens and fetch initial team status."""
        assert self._auth is not None
        if self._proxy_url:
            tokens = await self.hass.async_add_executor_job(
                lambda: exchange_pin(
                    request_token=self._auth["request_token"],
                    request_token_secret=self._auth["request_token_secret"],
                    pin=pin_code,
                    proxy_url=self._proxy_url,
                )
            )
        else:
            tokens = await self.hass.async_add_executor_job(
                exchange_pin,
                self._consumer_key,
                self._consumer_secret,
                self._auth["request_token"],
                self._auth["request_token_secret"],
                pin_code,
            )
        timezone_name = getattr(self.hass.config, "time_zone", None) or DEFAULT_TIMEZONE
        client = HattrickClient(
            consumer_key=self._consumer_key,
            consumer_secret=self._consumer_secret,
            access_token=tokens["access_token"],
            access_token_secret=tokens["access_token_secret"],
            team_id=self._team_id,
            timezone_name=timezone_name,
            proxy_url=self._proxy_url,
        )
        status = await self.hass.async_add_executor_job(
            client.fetch_status, self._team_id, False
        )
        return tokens, status

    async def _async_handle_user_input(
        self, user_input: dict[str, Any], default_key: str, default_secret: str
    ) -> str | None:
        """Validate submitted consumer credentials and request an OAuth URL."""
        key = str(user_input.get(CONF_CONSUMER_KEY, "") or default_key).strip()
        secret = str(user_input.get(CONF_CONSUMER_SECRET, "") or default_secret).strip()
        raw_team_id = user_input.get(CONF_TEAM_ID, 0)
        self._team_id = int(raw_team_id) if raw_team_id else None
        if not (key and secret):
            return ERROR_MISSING_CONSUMER_CREDENTIALS
        return await self._async_request_auth(key, secret)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 1: resolve proxy or CHPP consumer credentials and request an OAuth 1.0a URL."""
        errors: dict[str, str] = {}
        proxy_url = default_proxy_url()
        default_key, default_secret = _default_consumer_credentials()

        # Skip Step 1 when a signing proxy or default/env consumer credentials exist.
        if user_input is None and proxy_url:
            error = await self._async_request_auth(proxy_url=proxy_url)
            if not error:
                return await self.async_step_pin()
            errors["base"] = error
        elif user_input is None and default_key and default_secret:
            error = await self._async_request_auth(default_key, default_secret)
            if not error:
                return await self.async_step_pin()
            errors["base"] = error
        elif user_input is not None:
            error = await self._async_handle_user_input(user_input, default_key, default_secret)
            if not error:
                return await self.async_step_pin()
            errors["base"] = error

        schema = vol.Schema(
            {
                vol.Required(CONF_CONSUMER_KEY, default=default_key): str,
                vol.Required(CONF_CONSUMER_SECRET, default=default_secret): str,
                vol.Optional(CONF_TEAM_ID, default=0): int,
            }
        )
        return self.async_show_form(step_id=STEP_USER, data_schema=schema, errors=errors)

    def _has_override_credentials(self, user_input: dict[str, Any]) -> tuple[str, str] | None:
        """Return new consumer credentials if Step 2 submitted different non-empty keys."""
        override_key = str(user_input.get(CONF_CONSUMER_KEY, "") or "").strip()
        override_secret = str(user_input.get(CONF_CONSUMER_SECRET, "") or "").strip()
        if not (override_key and override_secret):
            return None
        if override_key == self._consumer_key and override_secret == self._consumer_secret:
            return None
        return override_key, override_secret

    async def _async_create_team_entry(
        self, tokens: dict[str, str], status: dict[str, Any]
    ) -> FlowResult:
        """Enforce team ID uniqueness and create the Home Assistant config entry."""
        team_id = int(status["team_id"])
        team_name = str(status["team_name"] or f"Team {team_id}")
        await self.async_set_unique_id(str(team_id))
        self._abort_if_unique_id_configured()
        entry_data: dict[str, Any] = {
            CONF_ACCESS_TOKEN: tokens["access_token"],
            CONF_ACCESS_TOKEN_SECRET: tokens["access_token_secret"],
            CONF_TEAM_ID: team_id,
            CONF_TEAM_NAME: team_name,
        }
        if self._proxy_url:
            entry_data[CONF_PROXY_URL] = self._proxy_url
        else:
            entry_data[CONF_CONSUMER_KEY] = self._consumer_key
            entry_data[CONF_CONSUMER_SECRET] = self._consumer_secret
        return self.async_create_entry(title=team_name, data=entry_data)

    async def _async_handle_pin_input(
        self, user_input: dict[str, Any]
    ) -> tuple[FlowResult | None, str | None]:
        """Process PIN submission or consumer-credential override."""
        # Allow switching consumer keys on Step 2 if default/env credentials fail or user prefers their own app.
        override = self._has_override_credentials(user_input)
        if override is not None:
            return None, await self._async_request_auth(*override)

        pin_code = str(user_input.get(CONF_PIN_CODE, "") or "").strip()
        if not pin_code:
            return None, ERROR_INVALID_AUTH

        try:
            tokens, status = await self._async_exchange_pin(pin_code)
        except Exception:
            return None, ERROR_INVALID_AUTH

        return await self._async_create_team_entry(tokens, status), None

    async def async_step_pin(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 2: display OAuth URL, exchange PIN for access tokens, verify team."""
        if self._auth is None:
            return await self.async_step_user()

        errors: dict[str, str] = {}
        if user_input is not None:
            result, error = await self._async_handle_pin_input(user_input)
            if result is not None:
                return result
            if error:
                errors["base"] = error

        schema = vol.Schema(
            {
                vol.Required(CONF_PIN_CODE): str,
                vol.Optional(CONF_CONSUMER_KEY, default=""): str,
                vol.Optional(CONF_CONSUMER_SECRET, default=""): str,
            }
        )
        return self.async_show_form(
            step_id=STEP_PIN,
            data_schema=schema,
            description_placeholders={"auth_url": self._auth["url"]},
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> HattrickOptionsFlow:
        """Return the options flow handler for HomeTrick."""
        return HattrickOptionsFlow(config_entry)


class HattrickOptionsFlow(config_entries.OptionsFlow):
    """Handle HomeTrick runtime options (opt-in post-match Markdown export)."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Store the config entry being configured."""
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage HomeTrick options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_options = getattr(self._config_entry, "options", None) or {}
        current_auto_export = bool(current_options.get(CONF_AUTO_EXPORT, False))
        schema = vol.Schema(
            {
                vol.Optional(CONF_AUTO_EXPORT, default=current_auto_export): bool,
            }
        )
        return self.async_show_form(step_id=STEP_INIT, data_schema=schema)
