"""Kismet en direct : lecture des appareils vus par un serveur Kismet, par son API REST.

Kismet tourne sur un Raspberry Pi ou un PC Linux avec un adaptateur Wi-Fi en mode écoute ;
ce module l'interroge par le réseau. API documentée (https://www.kismetwireless.net/docs/api/)
et vérifiée sur un serveur 2026-10-R1 :

- ``GET /system/timestamp.json`` → heure du serveur (secondes et microsecondes) ;
- ``POST /devices/last-time/<heure>/devices.json`` ``{"fields": […]}`` → appareils entendus
  depuis cette heure. C'est une lecture : le corps ne sert qu'à choisir les champs.

Le logiciel n'appelle **que** ces deux adresses, toute autre est refusée avant l'envoi : il ne
change ni les sources, ni les canaux, ni les réglages de Kismet. Connexion par identifiant et
mot de passe, ou par clé d'API de rôle « readonly » (cookie ``KISMET``).

La liaison est en HTTP, non chiffrée. Les redirections sont refusées et le proxy du système est
ignoré, pour que les identifiants n'aillent qu'à l'adresse saisie.
"""

from __future__ import annotations

import base64
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from typing import Callable, Optional

from ..inventory.kismet import LIVE_FORMAT

DEFAULT_HOST = "kismet.local"
DEFAULT_PORT = 2501
POLL_S = 5.0
MAX_FAILURES = 3
_ALLOWED = (
    ("GET", re.compile(r"/system/timestamp\.json")),
    ("POST", re.compile(r"/devices/last-time/\d+/devices\.json")),
)
_B = "kismet.device.base."
FIELDS = [_B + n for n in ("macaddr", "phyname", "type", "name", "first_time", "last_time", "channel", "frequency",
                           "signal")] + [
    "dot11.device/dot11.device.last_bssid",
    "dot11.device/dot11.device.advertised_ssid_map",
    "dot11.device/dot11.device.probed_ssid_map",
    "btle.device",
    "bluetooth.device",
]


class KismetError(RuntimeError):
    """Kismet injoignable, identifiants refusés ou réponse inattendue."""


def allowed(method: str, path: str) -> bool:
    return any(method == m and rx.fullmatch(path) for m, rx in _ALLOWED)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _direct_open(req, timeout=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    return opener.open(req, timeout=timeout)


class KismetClient:
    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, timeout: float = 10.0,
                 opener: Optional[Callable] = None):
        host = host.strip()
        if not re.fullmatch(r"[A-Za-z0-9.\-]+", host):
            raise KismetError("adresse de Kismet invalide")
        self.base = f"http://{host}:{int(port)}"
        self.timeout = timeout
        self._open = opener or _direct_open
        self._headers: dict[str, str] = {}

    def use_password(self, username: str, password: str) -> None:
        token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        self._headers = {"Authorization": f"Basic {token}"}

    def use_api_key(self, key: str) -> None:
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z0-9]+", key):
            raise KismetError("clé d'API invalide : lettres et chiffres seulement")
        self._headers = {"Cookie": f"KISMET={key}"}

    def request(self, method: str, path: str, body: Optional[dict] = None):
        if not allowed(method, path):
            raise KismetError(f"appel {method} {path} refusé : lecture seule")
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=self._headers)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with self._open(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise KismetError("identifiant, mot de passe ou clé d'API refusé par Kismet") from exc
            raise KismetError(f"Kismet répond {exc.code} à {path}") from exc
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            raise KismetError(f"Kismet injoignable à {self.base} : vérifiez que Kismet tourne et que cette "
                              f"adresse s'ouvre dans le navigateur ({exc})") from exc
        try:
            return json.loads(raw.decode("utf-8", "replace"))
        except json.JSONDecodeError as exc:
            raise KismetError(f"réponse illisible de {path}") from exc

    def server_time(self) -> float:
        r = self.request("GET", "/system/timestamp.json")
        sec = r.get("kismet.system.timestamp.sec") if isinstance(r, dict) else None
        if not isinstance(sec, (int, float)) or sec <= 0:
            raise KismetError("heure du serveur Kismet illisible")
        return sec + (r.get("kismet.system.timestamp.usec") or 0) / 1e6

    def devices_since(self, t: float) -> list[dict]:
        r = self.request("POST", f"/devices/last-time/{max(0, int(t))}/devices.json", {"fields": FIELDS})
        if not isinstance(r, list):
            raise KismetError("liste des appareils Kismet illisible")
        return [d for d in r if isinstance(d, dict)]


def run_listen(client: KismetClient, seconds: float, progress: Callable[[str], None] = lambda _s: None,
               sleep: Callable[[float], None] = time.sleep, cancelled: Callable[[], bool] = lambda: False,
               clock: Callable[[], float] = time.time, poll_s: float = POLL_S) -> tuple[dict, float]:
    """Relève pendant ``seconds`` les appareils entendus ; renvoie (relevé, avance de l'horloge de Kismet).

    Seuls comptent les appareils entendus **depuis le début de l'écoute** : Kismet peut tourner
    depuis plus longtemps, dans une autre pièce. Une coupure réseau passagère est tolérée.
    """
    before = clock()
    now = client.server_time()
    offset = now - (before + clock()) / 2
    # « vu à » est en secondes entières : la seconde en cours peut dater d'avant le début.
    since = int(now) + 1
    polls: list[dict] = []
    macs: set[str] = set()
    failures = 0
    waited = 0.0
    while waited < seconds:
        progress(f"Écoute en cours… {int(waited)} s sur {int(seconds)} ({len(macs)} adresse(s))")
        step = min(poll_s, seconds - waited)
        until = waited + step
        while waited < until:      # petits pas : « Interrompre » répond vite
            if cancelled():
                raise KismetError("écoute interrompue")
            pause = min(0.5, until - waited)
            sleep(pause)
            waited += pause
        try:
            devices = client.devices_since(since)
        except KismetError:
            failures += 1
            if failures >= MAX_FAILURES or not polls and waited >= seconds:
                raise
            continue
        failures = 0
        devices = [d for d in devices if (d.get(_B + "last_time") or 0) >= since]
        # Recouvrement d'une seconde : la dernière seconde lue pouvait être incomplète.
        since = max([since] + [int(d[_B + "last_time"]) for d in devices])
        macs.update(str(d.get(_B + "macaddr")) for d in devices)
        polls.append({"devices": devices})
    return {"format": LIVE_FORMAT, "version": 1, "duree_s": seconds, "releves": polls}, offset
