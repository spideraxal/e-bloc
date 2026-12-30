"""Coordonatorul de date pentru integrarea E-bloc.ro."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import EBlocAuthError, EBlocClient, EBlocConnectionError, parse_index
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN, RETRY_INTERVAL

_LOGGER = logging.getLogger(__name__)

type EBlocConfigEntry = ConfigEntry[EBlocCoordinator]


@dataclass(slots=True)
class EBlocData:
    """Datele citite la o actualizare."""

    home: dict[str, Any]
    meters: dict[str, dict[str, Any]]
    receipts: dict[str, dict[str, Any]]


class EBlocCoordinator(DataUpdateCoordinator[EBlocData]):
    """Citește periodic datele de pe e-bloc.ro."""

    config_entry: EBlocConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: EBlocConfigEntry, client: EBlocClient
    ) -> None:
        """Inițializare coordonator."""
        self._normal_interval = timedelta(
            seconds=int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=self._normal_interval,
        )
        self._client = client

    async def _async_update_data(self) -> EBlocData:
        """Citește toate datele; orice eșec face actualizarea să eșueze explicit."""
        try:
            data = EBlocData(
                home=await self._client.async_get_home(),
                meters=await self._async_get_meters(),
                receipts=await self._client.async_get_receipts(),
            )
        except EBlocAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EBlocConnectionError as err:
            self.update_interval = min(
                self._normal_interval, timedelta(seconds=RETRY_INTERVAL)
            )
            raise UpdateFailed(str(err)) from err

        self.update_interval = self._normal_interval
        return data

    async def _async_get_meters(self) -> dict[str, dict[str, Any]]:
        """Ultimul index cunoscut al fiecărui contor.

        Indexurile se transmit la începutul lunii pentru luna precedentă. Până
        atunci site-ul nu are valori pentru ea, deci folosim luna dinainte.
        """
        last_month = dt_util.now().replace(day=1) - timedelta(days=1)
        latest = await self._client.async_get_meters(last_month.strftime("%Y-%m"))
        with_index = {
            key: meter
            for key, meter in latest.items()
            if parse_index(meter.get("index_nou")) is not None
            or parse_index(meter.get("index_vechi")) is not None
        }
        if with_index and len(with_index) == len(latest):
            return latest

        month_before = last_month.replace(day=1) - timedelta(days=1)
        previous = await self._client.async_get_meters(month_before.strftime("%Y-%m"))
        return {**latest, **previous, **with_index}
