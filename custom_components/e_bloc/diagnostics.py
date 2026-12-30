"""Diagnosticare pentru integrarea E-bloc.ro."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_ID_AP, CONF_ID_ASOC
from .coordinator import EBlocConfigEntry

# `descriere` conține numele proprietarilor
TO_REDACT = {
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_ID_ASOC,
    CONF_ID_AP,
    "ap",
    "cod_client",
    "descriere",
    "numar",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EBlocConfigEntry
) -> dict[str, Any]:
    """Răspunsurile brute ale site-ului, fără date personale."""
    coordinator = entry.runtime_data
    return {
        "entry_data": async_redact_data(entry.data, TO_REDACT),
        "options": dict(entry.options),
        "last_update_success": coordinator.last_update_success,
        "data": async_redact_data(asdict(coordinator.data), TO_REDACT),
    }
