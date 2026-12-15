"""Configuration de l'intégration Ecole En Ligne depuis l'interface."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any
from urllib.parse import urlsplit

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import CannotConnect, EcoleEnLigneClient, EcoleEnLigneError, InvalidAuth
from .const import CONF_BASE_URL, CONF_ETP, CONF_URL, DOMAIN, EXAMPLE_URL
from .parsing import Child, parse_children, parse_portal_url

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
URL_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.URL))

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): URL_SELECTOR,
        vol.Optional(CONF_ETP): str,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
    }
)
REAUTH_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR})
RECONFIGURE_SCHEMA = vol.Schema(
    {vol.Required(CONF_URL): URL_SELECTOR, vol.Optional(CONF_ETP): str}
)


class NoChildren(EcoleEnLigneError):
    """Connexion réussie mais aucun enfant visible."""


class EcoleEnLigneConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _validate(
        self, base_url: str, etp: str, username: str, password: str
    ) -> tuple[dict[str, str], list[Child]]:
        """Teste la connexion avec une session temporaire, fermée ensuite.

        Session aiohttp propre au test (et non une session gérée par HA,
        que HA interdit de fermer soi-même).
        """
        session = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar())
        try:
            client = EcoleEnLigneClient(session, base_url, etp, username, password)
            children = parse_children(await client.login())
            if not children:
                raise NoChildren
        except InvalidAuth:
            return {"base": "invalid_auth"}, []
        except CannotConnect:
            return {"base": "cannot_connect"}, []
        except NoChildren:
            return {"base": "no_children"}, []
        except Exception:
            _LOGGER.exception("Erreur inattendue pendant la connexion au portail")
            return {"base": "unknown"}, []
        finally:
            await session.close()
        return {}, children

    @staticmethod
    def _parse_url(user_input: dict[str, Any]) -> tuple[dict[str, str], str, str]:
        try:
            base_url, etp_from_url = parse_portal_url(user_input[CONF_URL])
        except ValueError:
            return {CONF_URL: "invalid_url"}, "", ""
        etp = (user_input.get(CONF_ETP) or etp_from_url or "").strip()
        if not etp:
            return {CONF_ETP: "missing_etp"}, base_url, ""
        return {}, base_url, etp

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, base_url, etp = self._parse_url(user_input)
            if not errors:
                username = user_input[CONF_USERNAME].strip()
                errors, children = await self._validate(
                    base_url, etp, username, user_input[CONF_PASSWORD]
                )
                if not errors:
                    host = urlsplit(base_url).netloc
                    await self.async_set_unique_id(f"{host}_{etp}_{username.lower()}")
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title="Ecole En Ligne – " + ", ".join(c.prenom for c in children),
                        data={
                            CONF_BASE_URL: base_url,
                            CONF_ETP: etp,
                            CONF_USERNAME: username,
                            CONF_PASSWORD: user_input[CONF_PASSWORD],
                        },
                    )
        suggested = {k: v for k, v in (user_input or {}).items() if k != CONF_PASSWORD}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, suggested),
            errors=errors,
            # Les traductions ne peuvent pas contenir d'adresse web (règle hassfest).
            description_placeholders={"example_url": EXAMPLE_URL},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, _ = await self._validate(
                entry.data[CONF_BASE_URL],
                entry.data[CONF_ETP],
                entry.data[CONF_USERNAME],
                user_input[CONF_PASSWORD],
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            errors=errors,
            description_placeholders={"username": entry.data[CONF_USERNAME]},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Changer d'adresse, par ex. quand le portail passe à une nouvelle version."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, base_url, etp = self._parse_url(user_input)
            if not errors:
                errors, _ = await self._validate(
                    base_url, etp, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
                )
                if not errors:
                    return self.async_update_reload_and_abort(
                        entry, data_updates={CONF_BASE_URL: base_url, CONF_ETP: etp}
                    )
        suggested = user_input or {
            CONF_URL: entry.data[CONF_BASE_URL],
            CONF_ETP: entry.data[CONF_ETP],
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(RECONFIGURE_SCHEMA, suggested),
            errors=errors,
        )
