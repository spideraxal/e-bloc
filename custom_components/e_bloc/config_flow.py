"""Fluxul de configurare pentru integrarea E-bloc.ro."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    Apartment,
    EBlocAuthError,
    EBlocClient,
    EBlocConnectionError,
    EBlocTwoFactorError,
)
from .const import (
    CONF_ID_AP,
    CONF_ID_ASOC,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

CONF_APARTMENT = "apartment"

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

ACCOUNT_SCHEMA = vol.Schema(
    {vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): _PASSWORD}
)
REAUTH_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD})
MANUAL_SCHEMA = vol.Schema(
    {vol.Required(CONF_ID_ASOC): str, vol.Required(CONF_ID_AP): str}
)
OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): NumberSelector(
            NumberSelectorConfig(
                min=MIN_SCAN_INTERVAL,
                max=MAX_SCAN_INTERVAL,
                step=1,
                unit_of_measurement="s",
                mode=NumberSelectorMode.BOX,
            )
        ),
    }
)


class EBlocConfigFlow(ConfigFlow, domain=DOMAIN):
    """Gestionarea fluxului de configurare."""

    VERSION = 1

    def __init__(self) -> None:
        """Inițializare flux."""
        self._account: dict[str, Any] = {}
        self._apartments: list[Apartment] = []

    async def _async_find_apartments(self, account: Mapping[str, Any]) -> str | None:
        """Verifică datele și citește apartamentele; returnează codul erorii."""
        client = EBlocClient(
            async_create_clientsession(self.hass),
            account[CONF_USERNAME],
            account[CONF_PASSWORD],
        )
        try:
            self._apartments = await client.async_get_apartments()
        except EBlocTwoFactorError:
            return "two_factor"
        except EBlocAuthError:
            return "invalid_auth"
        except EBlocConnectionError as err:
            _LOGGER.debug("Validare eșuată: %s", err)
            return "cannot_connect"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Contul e-bloc.ro."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if error := await self._async_find_apartments(user_input):
                errors["base"] = error
            else:
                self._account = user_input
                if not self._apartments:
                    return await self.async_step_manual()
                if len(self._apartments) == 1:
                    return await self._async_create(self._apartments[0])
                return await self.async_step_apartment()
        return self._show_account_form("user", user_input or {}, errors)

    async def async_step_apartment(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Alegerea apartamentului, dacă sunt mai multe."""
        apartments = {apartment.key: apartment for apartment in self._apartments}
        if user_input is not None:
            return await self._async_create(apartments[user_input[CONF_APARTMENT]])
        options = [
            SelectOptionDict(value=key, label=_label(apartment))
            for key, apartment in apartments.items()
        ]
        return self.async_show_form(
            step_id="apartment",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_APARTMENT): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Rezervă: ID-urile introduse manual, dacă lista nu poate fi citită."""
        errors: dict[str, str] = {}
        if user_input is not None:
            # Se acceptă și valoarea întreagă a cookie-ului (asociație_apartament)
            apartment = Apartment(
                user_input[CONF_ID_ASOC].strip(),
                user_input[CONF_ID_AP].strip().rsplit("_", 1)[-1],
            )
            client = EBlocClient(
                async_create_clientsession(self.hass),
                self._account[CONF_USERNAME],
                self._account[CONF_PASSWORD],
                apartment.id_asoc,
                apartment.id_ap,
            )
            try:
                home = await client.async_get_home()
            except EBlocAuthError:
                errors["base"] = "invalid_auth"
            except EBlocConnectionError:
                errors["base"] = "cannot_connect"
            else:
                if home:
                    return await self._async_create(apartment)
                errors["base"] = "no_data"
        return self.async_show_form(
            step_id="manual",
            data_schema=self.add_suggested_values_to_schema(
                MANUAL_SCHEMA, user_input or {}
            ),
            errors=errors,
        )

    async def _async_create(self, apartment: Apartment) -> ConfigFlowResult:
        """Creează intrarea pentru apartament."""
        await self.async_set_unique_id(apartment.key)
        self._abort_if_unique_id_configured()
        # Titlul dă numele dispozitivului și deci entity_id-urile. Primul apartament
        # păstrează prefixul sensor.e_bloc_ro_ din versiunile anterioare.
        title = "E-bloc.ro"
        if self._async_current_entries():
            title = f"{title} ap. {apartment.number or apartment.id_ap}"
        return self.async_create_entry(
            title=title,
            data={
                **self._account,
                CONF_ID_ASOC: apartment.id_asoc,
                CONF_ID_AP: apartment.id_ap,
            },
            options={CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL},
        )

    async def _async_check_same_apartment(
        self, entry: ConfigEntry, account: Mapping[str, Any]
    ) -> str | None:
        """Verifică datele noi și că dau acces la apartamentul deja configurat."""
        if error := await self._async_find_apartments(account):
            return error
        keys = {apartment.key for apartment in self._apartments}
        return "wrong_account" if keys and entry.unique_id not in keys else None

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Modificarea contului pentru același apartament."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            if error := await self._async_check_same_apartment(entry, user_input):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
        return self._show_account_form("reconfigure", user_input or entry.data, errors)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Pornit automat când e-bloc.ro respinge parola."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Cere parola nouă."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            account = {**entry.data, **user_input}
            if error := await self._async_check_same_apartment(entry, account):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
        )

    def _show_account_form(
        self, step_id: str, values: Mapping[str, Any], errors: dict[str, str]
    ) -> ConfigFlowResult:
        """Formularul de cont; parola nu este trimisă înapoi în browser."""
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                ACCOUNT_SCHEMA, {CONF_USERNAME: values.get(CONF_USERNAME)}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Returnează fluxul de opțiuni."""
        return EBlocOptionsFlow()


class EBlocOptionsFlow(OptionsFlowWithReload):
    """Opțiuni; integrarea se reîncarcă automat după salvare."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Intervalul de actualizare."""
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])}
            )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )


def _label(apartment: Apartment) -> str:
    """Textul afișat în lista de apartamente."""
    label = f"Ap. {apartment.number or apartment.id_ap}"
    return f"{label}, bloc {apartment.building}" if apartment.building else label
