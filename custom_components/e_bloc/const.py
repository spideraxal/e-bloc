"""Constante pentru integrarea E-bloc.ro."""

DOMAIN = "e_bloc"

CONF_ID_ASOC = "id_asoc"
CONF_ID_AP = "id_ap"
CONF_SCAN_INTERVAL = "scan_interval"

# Intervale de actualizare (în secunde)
DEFAULT_SCAN_INTERVAL = 3600
MIN_SCAN_INTERVAL = 300
MAX_SCAN_INTERVAL = 86400
# După o eroare de conexiune reîncercăm mai repede decât la intervalul normal
RETRY_INTERVAL = 300

# URL-uri
URL_BASE = "https://www.e-bloc.ro"
URL_LOGIN = f"{URL_BASE}/index.php"
URL_ACCOUNT = f"{URL_LOGIN}?page=19"
URL_HOME = f"{URL_BASE}/ajax/AjaxGetHomeApInfo.php"
URL_INDEX = f"{URL_BASE}/ajax/AjaxGetIndexContoare.php"
URL_RECEIPTS = f"{URL_BASE}/ajax/AjaxGetPlatiChitante.php"

# Anteturi pentru cererile HTTP
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"

HEADERS_LOGIN = {
    "User-Agent": USER_AGENT,
    "Referer": URL_LOGIN,
}

HEADERS_POST = {
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": URL_LOGIN,
    "User-Agent": USER_AGENT,
}
