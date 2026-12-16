"""WiFi Pineapple Mark VII en direct : scan Recon par son API REST, en réception seule.

API documentée par Hak5 (https://github.com/hak5/mk7-docs, docs/rest) :

- ``POST /api/login`` ``{"username", "password"}`` → ``{"token"}`` ; le jeton passe ensuite
  dans l'en-tête ``Authorization: Bearer …`` ;
- ``POST /api/recon/start`` ``{"live", "scan_time", "band"}`` → ``{"scanRunning", "scanID"}`` ;
- ``GET /api/recon/status`` → ``{"scanRunning", "scanPercent", "scanID", …}`` ;
- ``GET /api/recon/scans/<id>`` → ``{"APResults", "OutOfRangeClientResults", "UnassociatedClientResults"}``.

Le logiciel n'appelle **que** ces adresses (plus ``/api/recon/stop`` pour interrompre) :
toute autre est refusée avant l'envoi. Il n'utilise ni PineAP, ni la désauthentification,
ni les modules, et demande la capture automatique des poignées de main désactivée.
Recon ne fait qu'écouter les trames Wi-Fi.
"""

from __future__ import annotations

import json
import re
import statistics
import threading
import time
import urllib.error
import urllib.request
from typing import Callable, Optional

DEFAULT_HOST = "172.16.42.1"
DEFAULT_PORT = 1471
BANDS = {"2,4 GHz": "0", "5 GHz": "1", "2,4 et 5 GHz": "2"}
_ALLOWED = (
    ("POST", re.compile(r"^/api/login$")),
    ("POST", re.compile(r"^/api/recon/start$")),
    ("POST", re.compile(r"^/api/recon/stop$")),
    ("GET", re.compile(r"^/api/recon/status$")),
    ("GET", re.compile(r"^/api/recon/scans/\d+$")),
)


class PineappleError(RuntimeError):
    """Pineapple injoignable, identifiants refusés ou réponse inattendue."""


def allowed(method: str, path: str) -> bool:
    return any(method == m and rx.match(path) for m, rx in _ALLOWED)


class PineappleClient:
    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, timeout: float = 10.0,
                 opener: Optional[Callable] = None):
        host = host.strip()
        if not re.fullmatch(r"[A-Za-z0-9.\-]+", host):
            raise PineappleError("adresse du Pineapple invalide")
        self.base = f"http://{host}:{int(port)}"
        self.timeout = timeout
        self._open = opener or urllib.request.urlopen
        self.token: Optional[str] = None

    def request(self, method: str, path: str, body: Optional[dict] = None):
        if not allowed(method, path):
            raise PineappleError(f"appel {method} {path} refusé : réception seule")
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with self._open(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise PineappleError("identifiant ou mot de passe refusé par le Pineapple") from exc
            raise PineappleError(f"le Pineapple répond {exc.code} à {path}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise PineappleError(f"Pineapple injoignable à {self.base} : branchez-le en USB-C et vérifiez "
                                 f"que son interface s'ouvre dans le navigateur ({exc})") from exc
        try:
            return json.loads(raw.decode("utf-8") or "null")
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PineappleError(f"réponse illisible de {path}") from exc

    def login(self, username: str, password: str) -> None:
        r = self.request("POST", "/api/login", {"username": username, "password": password})
        token = r.get("token") if isinstance(r, dict) else None
        if not token:
            raise PineappleError("identifiant ou mot de passe refusé par le Pineapple")
        self.token = str(token)

    def start_scan(self, seconds: int, band: str = "2") -> Optional[int]:
        body = {"live": False, "autoHandshake": False, "scan_time": int(seconds), "band": str(band)}
        r = self.request("POST", "/api/recon/start", body)
        if not isinstance(r, dict) or not r.get("scanRunning", True):
            raise PineappleError("le Pineapple n'a pas lancé le scan (un autre scan est peut-être en cours)")
        sid = r.get("scanID")
        return int(sid) if isinstance(sid, (int, float)) else None

    def status(self) -> dict:
        r = self.request("GET", "/api/recon/status")
        return r if isinstance(r, dict) else {}

    def stop_scan(self) -> None:
        self.request("POST", "/api/recon/stop", {})

    def scan(self, scan_id: int) -> dict:
        r = self.request("GET", f"/api/recon/scans/{int(scan_id)}")
        if not isinstance(r, dict) or "APResults" not in r:
            raise PineappleError("résultats du scan illisibles")
        return r


def run_recon(client: PineappleClient, seconds: int, band: str = "2",
              progress: Callable[[str], None] = lambda _s: None, sleep: Callable[[float], None] = time.sleep,
              cancelled: Callable[[], bool] = lambda: False) -> tuple[int, dict]:
    """Lance un scan Recon, attend sa fin, et renvoie (numéro, résultats)."""
    scan_id = client.start_scan(seconds, band)
    waited = 0.0
    limit = seconds + 60
    while True:
        if cancelled():
            client.stop_scan()
            raise PineappleError("scan interrompu")
        st = client.status()
        if scan_id is None and isinstance(st.get("scanID"), (int, float)):
            scan_id = int(st["scanID"])
        if not st.get("scanRunning", False):
            break
        pct = st.get("scanPercent")
        progress(f"Scan Recon en cours… {int(pct)} %" if isinstance(pct, (int, float)) else "Scan Recon en cours…")
        if waited > limit:
            client.stop_scan()
            break
        sleep(1.0)
        waited += 1.0
    if scan_id is None:
        raise PineappleError("numéro du scan inconnu")
    progress("Lecture des résultats…")
    return scan_id, client.scan(scan_id)


def estimate_clock_offset(data: dict, now: float, threshold_s: float = 120.0) -> Optional[float]:
    """Avance de l'horloge du Pineapple, déduite des « vu à » d'un scan qui vient de finir.

    Les appareils vus pendant le scan ont un ``last_seen`` proche de maintenant. Si la
    médiane des plus récents s'en écarte de plus de ``threshold_s``, l'horloge du
    Pineapple n'est pas à l'heure : on renvoie l'écart (positif s'il avance), sinon None.
    """
    times = []
    for ap in data.get("APResults") or []:
        if isinstance(ap, dict) and isinstance(ap.get("last_seen"), (int, float)) and ap["last_seen"] > 0:
            t = float(ap["last_seen"])
            times.append(t / 1000.0 if t > 1e11 else t)
    if not times:
        return None
    recent = sorted(times)[-max(1, len(times) // 4):]
    offset = statistics.median(recent) - now
    return offset if abs(offset) > threshold_s else None


TRACK_SCAN_S = 600     # scan Recon relancé à la fin de chaque période tant que le suivi tourne
TRACK_POLL_S = 2.0


class ReconTracker:
    """Mode localisation : signal des points d'accès en continu, par un scan Recon long
    dont les résultats sont relus toutes les ``TRACK_POLL_S`` secondes.

    Une mesure n'est retenue que si le « vu à » (``last_seen``) du point d'accès a changé :
    sinon c'est la même valeur relue, pas une nouvelle réception. Mêmes appels que
    ``run_recon`` (réception seule). Le Pineapple ne donne pas de signal pour les clients.
    """

    def __init__(self, client: PineappleClient, band: str = "2", clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, poll_s: float = TRACK_POLL_S):
        self.client = client
        self.band = band
        self.clock = clock
        self.sleep = sleep
        self.poll_s = poll_s
        self.error = ""
        self.status = ""
        self.polls = 0
        self.aps: dict[str, dict] = {}                    # BSSID → {"ssid", "channel", "signal", "t"}
        self.lines: list[tuple[float, str, float]] = []    # (heure PC, BSSID, signal dBm)
        self._seen: dict[str, object] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self, username: str, password: str) -> None:
        def work():
            try:
                self.status = "Connexion au Pineapple…"
                self.client.login(username, password)
                self._loop()
            except PineappleError as exc:
                self.error = str(exc)
        self._thread = threading.Thread(target=work, name="pineapple-suivi", daemon=True)
        self._thread.start()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=15)
            self._thread = None

    def _loop(self) -> None:
        failures = 0
        while not self._stop.is_set():
            scan_id = self.client.start_scan(TRACK_SCAN_S, self.band)
            self.status = "Scan Recon en cours (suivi des points d'accès)…"
            while not self._stop.is_set():
                self.sleep(self.poll_s)
                if self._stop.is_set():
                    break
                st = self.client.status()
                if scan_id is None and isinstance(st.get("scanID"), (int, float)):
                    scan_id = int(st["scanID"])
                if scan_id is not None:
                    try:
                        self.ingest(self.client.scan(scan_id))
                        failures = 0
                    except PineappleError as exc:
                        failures += 1
                        if failures >= 3:
                            self.status = f"Résultats illisibles pendant le scan ({exc})"
                if not st.get("scanRunning", False):
                    break
            if self._stop.is_set():
                try:
                    self.client.stop_scan()
                except PineappleError:
                    pass

    def ingest(self, data: dict) -> None:
        now = self.clock()
        self.polls += 1
        with self._lock:
            for ap in data.get("APResults") or []:
                if not isinstance(ap, dict):
                    continue
                bssid = str(ap.get("bssid") or "").upper()
                sig = ap.get("signal")
                if not bssid or not isinstance(sig, (int, float)) or isinstance(sig, bool):
                    continue
                stamp = ap.get("last_seen")
                prev = self.aps.get(bssid)
                if prev is None:
                    new = True
                elif stamp is None:   # pas de « vu à » : seul un changement de valeur compte
                    new = prev["signal"] != float(sig)
                else:
                    new = self._seen.get(bssid) != stamp
                self._seen[bssid] = stamp
                self.aps[bssid] = {"ssid": str(ap.get("ssid") or ""), "channel": ap.get("channel"),
                                   "signal": float(sig), "t": now if new else self.aps[bssid]["t"]}
                if new:
                    self.lines.append((now, bssid, float(sig)))

    def snapshot(self) -> tuple[dict[str, dict], list[tuple[float, str, float]]]:
        with self._lock:
            return {k: dict(v) for k, v in self.aps.items()}, list(self.lines)
