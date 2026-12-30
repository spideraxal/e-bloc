"""Client HTTP pentru e-bloc.ro."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import re
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from .const import (
    HEADERS_LOGIN,
    HEADERS_POST,
    URL_ACCOUNT,
    URL_HOME,
    URL_INDEX,
    URL_LOGIN,
    URL_RECEIPTS,
)

_LOGGER = logging.getLogger(__name__)

_TIMEOUT = ClientTimeout(total=30)

_INPUT_NAME = re.compile(r"""<input\b[^>]*?\bname\s*=\s*["']?(\w+)""", re.IGNORECASE)
# gInfoAp[ 0 ][ "id_ap" ] = "496";
_APARTMENT_FIELD = re.compile(
    r"""gInfoAp\s*\[\s*(\d+)\s*\]\s*\[\s*["'](\w+)["']\s*\]\s*=\s*"""
    r"""(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|(\d+))"""
)


class EBlocError(Exception):
    """Eroare generică e-bloc.ro."""


class EBlocConnectionError(EBlocError):
    """Serverul nu poate fi contactat sau a răspuns neașteptat."""


class EBlocAuthError(EBlocError):
    """Utilizatorul sau parola nu sunt acceptate."""


class EBlocTwoFactorError(EBlocAuthError):
    """Contul cere un cod de verificare la autentificare."""


@dataclass(frozen=True, slots=True)
class Apartment:
    """Un apartament la care contul are acces."""

    id_asoc: str
    id_ap: str
    number: str = ""
    building: str = ""

    @property
    def key(self) -> str:
        """Identificator unic."""
        return f"{self.id_asoc}_{self.id_ap}"


class EBlocClient:
    """Client pentru endpoint-urile AJAX ale e-bloc.ro.

    Sesiunea trebuie să aibă propriul cookie jar (autentificarea e pe cookie).
    """

    def __init__(
        self,
        session: ClientSession,
        username: str,
        password: str,
        id_asoc: str = "",
        id_ap: str = "",
    ) -> None:
        """Inițializare client."""
        self._session = session
        self._username = username
        self._password = password
        self._id_asoc = id_asoc
        self._id_ap = id_ap
        self._logged_in = False

    async def async_get_apartments(self) -> list[Apartment]:
        """Autentifică și citește lista de apartamente din pagina contului."""
        page = await self._login()
        return _parse_apartments(page) or _parse_apartments(
            await self._request("GET", URL_ACCOUNT, HEADERS_LOGIN)
        )

    async def async_get_home(self) -> dict[str, Any]:
        """Date generale despre apartament."""
        data = await self._post_ajax(
            URL_HOME, {"pIdAsoc": self._id_asoc, "pIdAp": self._id_ap}
        )
        first = next(iter(data.values()), None)
        return first if isinstance(first, dict) else {}

    async def async_get_meters(self, month: str) -> dict[str, dict[str, Any]]:
        """Contoarele pentru luna dată (YYYY-MM), indexate după id_contor."""
        data = await self._post_ajax(
            URL_INDEX, {"pIdAsoc": self._id_asoc, "pLuna": month, "pIdAp": "-1"}
        )
        # Câmpul `data` din răspuns este data curentă, nu data citirii
        return {
            str(meter["id_contor"]): {**meter, "luna": month}
            for meter in data.values()
            if isinstance(meter, dict)
            and str(meter.get("id_contor") or "0") != "0"
        }

    async def async_get_receipts(self) -> dict[str, dict[str, Any]]:
        """Plățile și chitanțele, în ordinea dată de server."""
        data = await self._post_ajax(
            URL_RECEIPTS, {"pIdAsoc": self._id_asoc, "pIdAp": self._id_ap}
        )
        return {key: item for key, item in data.items() if isinstance(item, dict)}

    async def _login(self) -> str:
        """Trimite formularul de autentificare și returnează pagina primită.

        Site-ul răspunde cu 200 și pentru o parolă greșită; diferența este că
        pagina conține din nou formularul de autentificare.
        """
        page = await self._request(
            "POST",
            URL_LOGIN,
            HEADERS_LOGIN,
            {"pUser": self._username, "pPass": self._password},
        )
        inputs = {name.lower() for name in _INPUT_NAME.findall(page)}
        if "pcod2fa" in inputs:
            raise EBlocTwoFactorError("Contul cere un cod de verificare")
        if {"puser", "ppass"} <= inputs:
            raise EBlocAuthError("e-bloc.ro a respins utilizatorul sau parola")
        self._logged_in = True
        return page

    async def _post_ajax(self, url: str, payload: dict[str, str]) -> dict[str, Any]:
        """Cerere AJAX, cu cel mult o re-autentificare dacă sesiunea a expirat."""
        if not self._logged_in:
            await self._login()

        data = await self._request("POST", url, HEADERS_POST, payload, as_json=True)
        if _is_nologin(data):
            _LOGGER.debug("Sesiune expirată, re-autentificare")
            self._logged_in = False
            await self._login()
            data = await self._request("POST", url, HEADERS_POST, payload, as_json=True)
            if _is_nologin(data):
                self._logged_in = False
                raise EBlocAuthError("e-bloc.ro nu acceptă sesiunea nouă")

        # null înseamnă "fără date"; PHP serializează listele secvențiale ca array
        if data is None:
            return {}
        if isinstance(data, list):
            return {str(index): item for index, item in enumerate(data)}
        if not isinstance(data, dict):
            raise EBlocConnectionError(f"Răspuns neașteptat de la {url}")
        return data

    async def _request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        payload: dict[str, str] | None = None,
        *,
        as_json: bool = False,
    ) -> Any:
        """Execută cererea și ridică EBlocConnectionError la orice eșec."""
        try:
            async with self._session.request(
                method, url, data=payload, headers=headers, timeout=_TIMEOUT
            ) as response:
                if response.status != 200:
                    raise EBlocConnectionError(
                        f"{url} a răspuns cu status {response.status}"
                    )
                if as_json:
                    return await response.json(content_type=None)
                return await response.text()
        except (ClientError, TimeoutError, ValueError) as err:
            raise EBlocConnectionError(f"Eroare la accesarea {url}: {err}") from err


def parse_index(value: Any) -> float | None:
    """Convertește indexul din litri în m³; gol, 0 sau negativ înseamnă nesetat."""
    try:
        liters = float(value)
    except (TypeError, ValueError):
        return None
    if liters <= 0:
        return None
    cubic_meters = liters / 1000
    return int(cubic_meters) if cubic_meters.is_integer() else cubic_meters


def _is_nologin(data: Any) -> bool:
    """Adevărat pentru {"1": {"status": "nologin"}}."""
    if not isinstance(data, dict):
        return False
    first = next(iter(data.values()), None)
    return isinstance(first, dict) and first.get("status") == "nologin"


def _parse_apartments(page: str) -> list[Apartment]:
    """Citește variabila JavaScript `gInfoAp`, prezentă în paginile contului."""
    rows: dict[int, dict[str, str]] = {}
    for index, field, double, single, number in _APARTMENT_FIELD.findall(page):
        value = _js_string(double or single) or number
        rows.setdefault(int(index), {})[field] = value.strip()
    return [
        Apartment(
            row["id_asoc"], row["id_ap"], row.get("ap", ""), row.get("bloc", "")
        )
        for _, row in sorted(rows.items())
        if row.get("id_asoc") and row.get("id_ap")
    ]


def _js_string(value: str) -> str:
    """Decodează secvențele escape (\\u0219, \\/) dintr-un șir JavaScript."""
    try:
        return json.loads(f'"{value}"', strict=False)
    except ValueError:
        return value
