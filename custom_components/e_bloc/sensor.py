"""Senzorii integrării E-bloc.ro."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, URL_BASE
from .coordinator import EBlocConfigEntry, EBlocCoordinator

PARALLEL_UPDATES = 0

UNKNOWN = "Necunoscut"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EBlocConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Creează senzorii, inclusiv pe cei care apar ulterior (an sau contor nou)."""
    coordinator = entry.runtime_data
    known_meters: set[str] = set()
    known_years: set[str] = set()

    @callback
    def _add_new_entities() -> None:
        data = coordinator.data
        meters = data.meters.keys() - known_meters
        years = {
            year for item in data.receipts.values() if (year := _receipt_year(item))
        } - known_years
        known_meters.update(meters)
        known_years.update(years)
        async_add_entities(
            [EBlocContorSensor(coordinator, meter_id) for meter_id in sorted(meters)]
            + [EBlocArhivaPlatiSensor(coordinator, year) for year in sorted(years)]
        )

    async_add_entities([EBlocHomeSensor(coordinator, "home"), EBlocSoldSensor(coordinator, "sold")])
    _add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_entities))


class EBlocEntity(CoordinatorEntity[EBlocCoordinator], SensorEntity):
    """Bază comună pentru senzorii E-bloc."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: EBlocCoordinator, key: str) -> None:
        """Inițializare: `key` este unic în cadrul apartamentului."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            name=entry.title,
            manufacturer="E-bloc.ro",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=URL_BASE,
        )


class EBlocHomeSensor(EBlocEntity):
    """Datele apartamentului; starea este restanța ca text ("221.75 RON")."""

    _attr_icon = "mdi:account-file"
    _attr_name = "Date client"

    @property
    def native_value(self) -> str:
        """Restanța de plată."""
        return _format_money(self.coordinator.data.home.get("datorie"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Detaliile apartamentului."""
        data = self.coordinator.data.home
        return {
            "Cod client": data.get("cod_client") or UNKNOWN,
            "Apartament": data.get("ap") or UNKNOWN,
            "Persoane declarate": data.get("nr_pers_afisat") or UNKNOWN,
            "Restanță de plată": _format_money(data.get("datorie")),
            "Ultima zi de plată": data.get("ultima_zi_plata") or UNKNOWN,
            "Contor trimis": "Da" if str(data.get("contoare_citite")) == "1" else "Nu",
            "Începere citire contoare": data.get("citire_contoare_start") or UNKNOWN,
            "Încheiere citire contoare": data.get("citire_contoare_end") or UNKNOWN,
            "Luna cu datoria cea mai veche": data.get("luna_veche") or UNKNOWN,
            "Luna afișată": data.get("luna_afisata") or UNKNOWN,
            "Nivel restanță": data.get("nivel_restanta") or UNKNOWN,
        }


class EBlocSoldSensor(EBlocEntity):
    """Restanța ca număr, pentru grafice și automatizări (negativ = avans)."""

    _attr_icon = "mdi:cash"
    _attr_name = "Sold de plată"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "RON"
    _attr_suggested_display_precision = 2

    @property
    def native_value(self) -> float | None:
        """Restanța în RON."""
        bani = _to_int(self.coordinator.data.home.get("datorie"))
        return None if bani is None else bani / 100


class EBlocContorSensor(EBlocEntity):
    """Indexul unui contor de apă."""

    _attr_icon = "mdi:counter"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS

    def __init__(self, coordinator: EBlocCoordinator, meter_id: str) -> None:
        """Inițializare senzor contor."""
        super().__init__(coordinator, f"index_{meter_id}")
        self._meter_id = meter_id
        self._attr_name = f"Index {self._meter.get('titlu') or f'Contor {meter_id}'}"

    @property
    def _meter(self) -> dict[str, Any]:
        """Contorul, căutat după ID, nu după poziția din răspuns."""
        return self.coordinator.data.meters.get(self._meter_id, {})

    @property
    def native_value(self) -> float | None:
        """Indexul nou sau, dacă nu a fost încă citit, cel vechi."""
        new = _parse_index(self._meter.get("index_nou"))
        return new if new is not None else _parse_index(self._meter.get("index_vechi"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Detaliile contorului."""
        data = self._meter
        return {
            "Titlu": data.get("titlu") or UNKNOWN,
            "Index vechi": _format_index(data.get("index_vechi")),
            "Index nou": _format_index(data.get("index_nou")),
            "Data citire": data.get("data") or UNKNOWN,
            "ID contor": data.get("id_contor") or UNKNOWN,
        }


class EBlocArhivaPlatiSensor(EBlocEntity):
    """Plățile dintr-un an; starea este numărul de chitanțe."""

    _attr_icon = "mdi:credit-card-check-outline"

    def __init__(self, coordinator: EBlocCoordinator, year: str) -> None:
        """Inițializare senzor arhivă."""
        super().__init__(coordinator, f"arhiva_plati_{year}")
        self._year = year
        self._attr_name = f"Arhivă plăți {year}"

    @property
    def _receipts(self) -> dict[str, dict[str, Any]]:
        return {
            key: item
            for key, item in self.coordinator.data.receipts.items()
            if _receipt_year(item) == self._year
        }

    @property
    def native_value(self) -> int:
        """Numărul de chitanțe, fără regularizări (acestea au numărul " - ")."""
        return sum(_is_receipt(item) for item in self._receipts.values())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Toate înregistrările anului, inclusiv regularizările."""
        attributes: dict[str, Any] = {"Număr chitanțe": self.native_value}
        total = 0
        for key, item in self._receipts.items():
            total += _to_int(item.get("suma")) or 0
            attributes[f"Chitanță {key}"] = item.get("numar", UNKNOWN)
            attributes[f"Luna {key}"] = item.get("luna", UNKNOWN)
            attributes[f"Data {key}"] = item.get("data", UNKNOWN)
            attributes[f"Sumă plătită {key}"] = _format_money(item.get("suma", 0))
            attributes[f"Descriere {key}"] = item.get("descriere", "")
        attributes["Total plătit"] = _format_money(total)
        return attributes


def _to_int(value: Any) -> int | None:
    """Convertește la int sau returnează None."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _format_money(value: Any) -> str:
    """Formatează o sumă în bani ca "12.34 RON"."""
    bani = _to_int(value)
    return UNKNOWN if bani is None else f"{bani / 100:.2f} RON"


def _parse_index(value: Any) -> float | None:
    """Convertește indexul din litri în m³; 0 sau gol înseamnă necitit."""
    try:
        liters = float(value)
    except (TypeError, ValueError):
        return None
    if not liters:
        return None
    cubic_meters = liters / 1000
    return int(cubic_meters) if cubic_meters.is_integer() else cubic_meters


def _format_index(value: Any) -> str:
    """Formatează un index pentru atribute."""
    index = _parse_index(value)
    return UNKNOWN if index is None else f"{index} m³"


def _receipt_year(item: dict[str, Any]) -> str | None:
    """Anul din câmpul `luna` (YYYY-MM)."""
    year = str(item.get("luna") or "")[:4]
    return year if len(year) == 4 else None


def _is_receipt(item: dict[str, Any]) -> bool:
    """Regularizările interne au numărul de chitanță gol sau "-"."""
    return str(item.get("numar") or "").strip() not in ("", "-")
