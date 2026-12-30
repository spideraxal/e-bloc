"""Integrarea E-bloc.ro pentru Home Assistant."""

from __future__ import annotations

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import EBlocClient
from .const import CONF_ID_AP, CONF_ID_ASOC
from .coordinator import EBlocConfigEntry, EBlocCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: EBlocConfigEntry) -> bool:
    """Configurează integrarea."""
    client = EBlocClient(
        async_create_clientsession(hass),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        entry.data[CONF_ID_ASOC],
        entry.data[CONF_ID_AP],
    )
    coordinator = EBlocCoordinator(hass, entry, client)
    # Înainte de platforme: dacă site-ul e indisponibil, HA reîncearcă singur
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EBlocConfigEntry) -> bool:
    """Descarcă integrarea."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
