"""Intégration Ecole En Ligne (portail scolaire eConcept), en lecture seule."""

from __future__ import annotations

import aiohttp

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import EcoleEnLigneClient
from .const import CONF_BASE_URL, CONF_ETP, PLATFORMS
from .coordinator import EcoleEnLigneConfigEntry, EcoleEnLigneCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: EcoleEnLigneConfigEntry) -> bool:
    """Ouvre une session dédiée (cookies propres à cette entrée) et lit le portail."""
    session = async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar())
    client = EcoleEnLigneClient(
        session,
        entry.data[CONF_BASE_URL],
        entry.data[CONF_ETP],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    coordinator = EcoleEnLigneCoordinator(hass, entry, client)
    await coordinator.async_load_seen()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EcoleEnLigneConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
