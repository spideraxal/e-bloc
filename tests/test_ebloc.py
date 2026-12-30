"""Teste cu un server e-bloc.ro simulat."""

from datetime import timedelta
import json

from custom_components.e_bloc.diagnostics import async_get_config_entry_diagnostics
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse
import pytest
from yarl import URL

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

DOMAIN = "e_bloc"
BASE = "https://www.e-bloc.ro"
LOGIN = {"username": "u@x.ro", "password": "good"}
ACCOUNT = LOGIN | {"id_asoc": "100", "id_ap": "7"}
OPTIONS = {"scan_interval": 3600}
LOGIN_FORM = '<form><input name="pUser" id="pUser"><input name="pPass" type="password"></form>'
NOLOGIN = {"1": {"status": "nologin"}}


def receipt(luna, numar="111", suma="1000"):
    return {"luna": luna, "numar": numar, "suma": suma, "data": f"{luna}-05", "descriere": "Nume"}


class FakeServer:
    """Imită e-bloc.ro: login-ul răspunde 200 și pentru o parolă greșită."""

    def __init__(self, mock):
        self.logged_in = False
        self.password = "good"
        self.status = 200
        self.apartments = [("100", "7", "74", "A\\u0219")]
        self.page = None
        self.calls = []
        self.home = {"1": {"datorie": "-273", "cod_client": "ABC", "ap": "7", "contoare_citite": "0"}}
        self.index = {
            "1": {"id_contor": "0", "titlu": "x"},
            "2": {"id_contor": "721", "titlu": "AR buc.", "index_vechi": "1519000", "index_nou": "1522000"},
            "3": {"id_contor": "723", "titlu": "AR baie", "index_vechi": "910000", "index_nou": "0"},
        }
        self.index_by_month = {}
        self.receipts = {"1": receipt("2026-11"), "2": receipt("2026-12", " - ", "0")}
        for path in ("index.php", "ajax/AjaxGetHomeApInfo.php", "ajax/AjaxGetIndexContoare.php", "ajax/AjaxGetPlatiChitante.php"):
            mock.post(f"{BASE}/{path}", side_effect=self.handle)
        mock.get(f"{BASE}/index.php?page=19", side_effect=self.handle)

    def account_page(self):
        lines = []
        for i, (asoc, ap, number, building) in enumerate(self.apartments):
            for key, value in (("id_asoc", asoc), ("id_ap", ap), ("ap", number), ("bloc", building)):
                lines.append(f'gInfoAp[ {i} ][ "{key}" ] = "{value}";')
        return "<script>var gInfoAp = new Array();" + "\n".join(lines) + "</script>"

    async def handle(self, method, url, data):
        name = URL(url).name
        self.calls.append((name, data))
        if name == "index.php":
            if data:
                self.logged_in = data["pPass"] == self.password
            body = self.page or (self.account_page() if self.logged_in else LOGIN_FORM)
        elif not self.logged_in:
            body = json.dumps(NOLOGIN)
        else:
            body = json.dumps(
                {"AjaxGetHomeApInfo.php": self.home, "AjaxGetIndexContoare.php": self.index_by_month.get(data.get("pLuna"), self.index), "AjaxGetPlatiChitante.php": self.receipts}[name]
            )
        return AiohttpClientMockResponse(method, url, status=self.status, text=body)


@pytest.fixture
def server(aioclient_mock):
    return FakeServer(aioclient_mock)


async def setup(hass, **kwargs):
    kwargs = {"data": ACCOUNT, "options": OPTIONS, "unique_id": "100_7", "title": "E-bloc.ro"} | kwargs
    entry = MockConfigEntry(domain=DOMAIN, **kwargs)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def tick(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def state(hass, name):
    return hass.states.get(f"sensor.e_bloc_ro_{name}").state


async def test_sensors_keep_ids_and_formats(hass, server, freezer):
    freezer.move_to("2026-12-30 12:00:00+02:00")
    await setup(hass)
    assert state(hass, "date_client") == "-2.73 RON"
    attributes = hass.states.get("sensor.e_bloc_ro_date_client").attributes
    assert attributes["Restanță de plată"] == "-2.73 RON"
    assert attributes["Contor trimis"] == "Nu"
    assert state(hass, "sold_de_plata") == "-2.73"
    assert state(hass, "index_ar_buc") == "1522"
    assert state(hass, "index_ar_baie") == "910"  # necitit încă -> indexul vechi
    assert state(hass, "arhiva_plati_2026") == "1"  # regularizarea nu e chitanță
    registry = er.async_get(hass)
    assert {e.unique_id for e in registry.entities.values()} == {
        "100_7_home", "100_7_sold", "100_7_index_721", "100_7_index_723", "100_7_arhiva_plati_2026",
    }
    sent = dict(server.calls)
    assert sent["AjaxGetIndexContoare.php"]["pLuna"] == "2026-11"
    assert sent["AjaxGetHomeApInfo.php"]["pIdAp"] == "7"


async def test_outage_is_unavailable_then_recovers_quickly(hass, server, freezer):
    await setup(hass)
    server.status = 526
    await tick(hass, freezer, 3601)
    for name in ("date_client", "index_ar_buc", "arhiva_plati_2026"):
        assert state(hass, name) == "unavailable"
    server.status = 200
    await tick(hass, freezer, 301)
    assert state(hass, "index_ar_buc") == "1522"
    calls = len(server.calls)
    await tick(hass, freezer, 301)  # revine la intervalul normal
    assert len(server.calls) == calls


async def test_site_down_at_boot_is_retried(hass, server, freezer):
    server.status = 500
    entry = await setup(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    server.status = 200
    await tick(hass, freezer, 60)
    assert entry.state is ConfigEntryState.LOADED


async def test_expired_session_logs_in_once(hass, server, freezer):
    await setup(hass)
    server.logged_in = False
    server.calls.clear()
    await tick(hass, freezer, 3601)
    assert [name for name, _ in server.calls].count("index.php") == 1
    assert state(hass, "index_ar_buc") == "1522"


async def test_changed_password_starts_reauth(hass, server, freezer):
    entry = await setup(hass)
    server.password, server.logged_in = "new", False
    server.calls.clear()
    await tick(hass, freezer, 3601)
    assert len(server.calls) == 2  # o cerere și o singură încercare de login
    flow = hass.config_entries.flow.async_progress()[0]
    assert flow["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"password": "wrong"})
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"password": "new"})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.data == ACCOUNT | {"password": "new"}
    assert entry.state is ConfigEntryState.LOADED


async def test_new_year_and_new_meter_appear_without_restart(hass, server, freezer):
    await setup(hass)
    server.receipts = {"1": receipt("2027-01"), "2": receipt("2026-11")}
    server.index["4"] = {"id_contor": "800", "titlu": "AC", "index_nou": "1500"}
    await tick(hass, freezer, 3601)
    assert state(hass, "arhiva_plati_2027") == "1"
    assert state(hass, "index_ac") == "1.5"


@pytest.mark.parametrize(
    "unset",
    [
        None,
        [],
        {"1": {"id_contor": "721", "titlu": "AR buc.", "index_vechi": None, "index_nou": None}},
        {"1": {"id_contor": "721", "titlu": "AR buc.", "index_vechi": "-999999999", "index_nou": "-999999999"}},
    ],
)
async def test_month_without_reading_keeps_last_index(hass, server, freezer, unset):
    """La 1 ianuarie se cere luna decembrie, care nu are încă index."""
    await hass.config.async_set_time_zone("Europe/Bucharest")
    freezer.move_to("2026-12-31 23:30:00+02:00")
    server.index_by_month["2026-12"] = unset
    entry = await setup(hass)
    await tick(hass, freezer, 3601)
    assert ("AjaxGetIndexContoare.php", "2026-12") in [(n, d.get("pLuna")) for n, d in server.calls if d]
    assert state(hass, "index_ar_buc") == "1522"
    assert state(hass, "index_ar_baie") == "910"
    assert hass.states.get("sensor.e_bloc_ro_index_ar_buc").attributes["Luna index"] == "2026-11"
    await hass.config_entries.async_reload(entry.entry_id)  # și după o repornire
    await hass.async_block_till_done()
    assert state(hass, "index_ar_buc") == "1522"
    server.index_by_month["2026-12"] = {
        "1": {"id_contor": "721", "titlu": "AR buc.", "index_vechi": "1522000", "index_nou": "1526000"},
        "2": {"id_contor": "723", "titlu": "AR baie", "index_vechi": "910000", "index_nou": "914000"},
    }
    await tick(hass, freezer, 3601)
    assert state(hass, "index_ar_buc") == "1526"
    assert hass.states.get("sensor.e_bloc_ro_index_ar_buc").attributes["Luna index"] == "2026-12"


async def test_reordered_meters_do_not_swap(hass, server, freezer):
    await setup(hass)
    server.index = {"2": server.index["3"], "3": server.index["2"]}
    await tick(hass, freezer, 3601)
    assert state(hass, "index_ar_buc") == "1522"
    assert state(hass, "index_ar_baie") == "910"


async def test_empty_responses(hass, server):
    server.home = server.index = None
    server.receipts = []
    await setup(hass)
    assert state(hass, "date_client") == "Necunoscut"
    assert state(hass, "sold_de_plata") == "unknown"


async def start(hass, user_input):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


@pytest.mark.parametrize(
    ("password", "status", "page", "error"),
    [
        ("wrong", 200, None, "invalid_auth"),
        ("good", 500, None, "cannot_connect"),
        ("good", 200, '<input type="text" name="pCod2FA">', "two_factor"),
    ],
)
async def test_user_flow_errors_then_success(hass, server, password, status, page, error):
    server.status, server.page = status, page
    result = await start(hass, LOGIN | {"password": password})
    assert result["errors"] == {"base": error}
    server.status, server.page = 200, None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["type"] == "create_entry"
    assert result["title"] == "E-bloc.ro"
    assert result["data"] == ACCOUNT
    assert result["options"] == OPTIONS
    await hass.async_block_till_done()
    assert state(hass, "index_ar_buc") == "1522"


async def test_several_apartments(hass, server):
    server.apartments.append(("100", "8", "75", ""))
    for key, title in (("100_7", "E-bloc.ro"), ("100_8", "E-bloc.ro ap. 75")):
        result = await start(hass, LOGIN)
        assert result["step_id"] == "apartment"
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"apartment": key})
        assert result["title"] == title
        await hass.async_block_till_done()
    assert state(hass, "date_client") == "-2.73 RON"
    assert state(hass, "ap_75_date_client") == "-2.73 RON"
    assert len(er.async_get(hass).entities) == 10
    result = await start(hass, LOGIN)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"apartment": "100_8"})
    assert result["reason"] == "already_configured"


async def test_manual_ids_when_list_is_missing(hass, server):
    server.apartments = []
    result = await start(hass, LOGIN)
    assert result["step_id"] == "manual"
    home, server.home = server.home, None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"id_asoc": "1", "id_ap": "2"})
    assert result["errors"] == {"base": "no_data"}
    server.home = home
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"id_asoc": "100", "id_ap": "100_7"})
    assert result["data"] == ACCOUNT
    await hass.async_block_till_done()


async def test_reconfigure(hass, server):
    entry = await setup(hass)
    result = await entry.start_reconfigure_flow(hass)
    server.apartments = [("100", "9", "1", "")]
    new = {"username": "other@x.ro", "password": "good"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], new)
    assert result["errors"] == {"base": "wrong_account"}
    server.apartments = [("100", "7", "74", "")]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], new)
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data == ACCOUNT | new


async def test_options_apply_immediately(hass, server, freezer):
    entry = await setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(result["flow_id"], {"scan_interval": 600})
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval == timedelta(seconds=600)


async def test_diagnostics_hide_personal_data(hass, server):
    entry = await setup(hass)
    text = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    for secret in ("u@x.ro", "good", "ABC", "Nume", '"111"'):
        assert secret not in text
    assert "1522000" in text


@pytest.mark.parametrize("image", ["icon.png", "dark_icon.png", "icon@2x.png", "dark_icon@2x.png", "logo.png", "dark_logo.png"])
async def test_brand_images_are_served(hass, hass_client, image):
    """Imaginile vin din `brand/`, fără apel către serverul public."""
    assert await async_setup_component(hass, "brands", {})
    response = await (await hass_client()).get(f"/api/brands/integration/{DOMAIN}/{image}")
    assert response.status == 200
    body = await response.read()
    assert body.startswith(b"\x89PNG")
    assert body[25] == 6  # RGBA: fundal transparent
