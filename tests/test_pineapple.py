"""WiFi Pineapple Mark VII en direct : appels autorisés, déroulé du scan Recon, import dans la mission."""

import io
import json
import re
import os
import time
import urllib.error

import pytest

from hackrf_spectra.hw.pineapple import (PineappleClient, PineappleError, allowed, estimate_clock_offset,
                                         run_recon)

NOW = time.time()
SCAN = {
    "APResults": [
        {"ssid": "cam-4821", "bssid": "24:0a:c4:12:34:56", "encryption": 0, "hidden": 0, "channel": 6,
         "signal": -41, "last_seen": int(NOW - 5),
         "clients": [{"client_mac": "da:a1:19:00:00:01", "ap_mac": "24:0a:c4:12:34:56", "ap_channel": 6,
                      "last_seen": int(NOW - 3)}]},
    ],
    "OutOfRangeClientResults": [],
    "UnassociatedClientResults": [],
}


class FakePineapple:
    """Imite l'API : garde chaque requête (méthode, chemin, corps, en-têtes)."""

    def __init__(self, scan=SCAN, password="secret", running_polls=2):
        self.calls = []
        self.scan = scan
        self.password = password
        self.running_polls = running_polls

    def __call__(self, req, timeout=None):
        path = req.full_url.split(":1471", 1)[1]
        body = json.loads(req.data.decode()) if req.data else None
        self.calls.append((req.get_method(), path, body, dict(req.header_items())))
        if path == "/api/login":
            if body["password"] != self.password:
                raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)
            return io.BytesIO(b'{"token":"abc="}')
        if path == "/api/recon/start":
            return io.BytesIO(b'{"scanRunning":true,"scanID":7}')
        if path == "/api/recon/status":
            running = self.running_polls > 0
            self.running_polls -= 1
            return io.BytesIO(json.dumps({"scanRunning": running, "scanPercent": 50, "scanID": 7}).encode())
        if path == "/api/recon/scans/7":
            return io.BytesIO(json.dumps(self.scan).encode())
        if path == "/api/recon/stop":
            return io.BytesIO(b'{"success":true}')
        raise AssertionError(path)


def test_only_recon_endpoints_are_allowed():
    assert allowed("POST", "/api/login") and allowed("GET", "/api/recon/scans/12")
    for method, path in [("POST", "/api/pineap/settings"), ("POST", "/api/pineap/deauth/ap"),
                         ("PUT", "/api/recon/start"), ("GET", "/api/recon/scans/1/../../pineap"),
                         ("DELETE", "/api/recon/scans/3"), ("POST", "/api/modules/install")]:
        assert not allowed(method, path)
    client = PineappleClient(opener=FakePineapple())
    with pytest.raises(PineappleError, match="refusé"):
        client.request("POST", "/api/pineap/deauth/client", {})
    assert client._open.calls == []
    with pytest.raises(PineappleError, match="invalide"):
        PineappleClient(host="172.16.42.1/../x")


def test_login_and_full_scan():
    fake = FakePineapple()
    client = PineappleClient(opener=fake)
    client.login("root", "secret")
    steps = []
    scan_id, data = run_recon(client, 30, "2", progress=steps.append, sleep=lambda s: None)
    assert scan_id == 7 and data["APResults"][0]["ssid"] == "cam-4821"
    start = next(c for c in fake.calls if c[1] == "/api/recon/start")
    assert start[2] == {"live": False, "autoHandshake": False, "scan_time": 30, "band": "2"}
    assert all(c[3].get("Authorization") == "Bearer abc=" for c in fake.calls[1:])
    assert {c[1] for c in fake.calls} <= {"/api/login", "/api/recon/start", "/api/recon/status", "/api/recon/scans/7"}
    assert any("50 %" in s for s in steps)


def test_bad_password_and_unreachable():
    with pytest.raises(PineappleError, match="mot de passe"):
        PineappleClient(opener=FakePineapple()).login("root", "faux")

    def down(req, timeout=None):
        raise urllib.error.URLError("refused")

    with pytest.raises(PineappleError, match="injoignable"):
        PineappleClient(opener=down).login("root", "x")


def test_cancel_stops_the_scan():
    fake = FakePineapple(running_polls=99)
    client = PineappleClient(opener=fake)
    client.login("root", "secret")
    with pytest.raises(PineappleError, match="interrompu"):
        run_recon(client, 30, cancelled=lambda: True, sleep=lambda s: None)
    assert fake.calls[-1][1] == "/api/recon/stop"


def test_clock_offset_estimate():
    assert estimate_clock_offset(SCAN, NOW) is None  # à l'heure
    late = {"APResults": [{"last_seen": NOW + 3600 - k} for k in range(8)]}
    assert estimate_clock_offset(late, NOW) == pytest.approx(3600, abs=10)
    assert estimate_clock_offset({"APResults": []}, NOW) is None


def test_dialog_scans_and_imports_into_mission(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from hackrf_spectra.mission.model import Mission
    from hackrf_spectra.ui.pineapple_dialog import PineappleDialog

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    m = Mission.create(tmp_path, name="Pineapple")
    late = json.loads(json.dumps(SCAN))
    late["APResults"][0]["last_seen"] = int(time.time() + 3600)
    fake = FakePineapple(scan=late, running_polls=0)

    def do_import(path, zone, offset):
        rec, res = m.import_devices(path, zone, offset)
        return f"{rec.fichier} importé ({len(res.observations)} observations)"

    dlg = PineappleDialog(None, ["Bureau"], "Bureau", do_import,
                          client_factory=lambda h, p: PineappleClient(h, p, opener=fake))
    dlg.password.setText("secret")
    assert dlg.start_scan() == ""
    dlg.wait()
    # Le scan prend du temps réel : l'écart mesuré vaut 3600 s à quelques secondes près.
    assert "importé (2 observations)" in dlg.report
    assert re.search(r"avançait de 3[56]\d\d s", dlg.report), dlg.report
    rec = m.inventory.imports[0]
    assert rec.source == "Pineapple Recon" and rec.zone == "Bureau" and rec.decalageS == pytest.approx(3600, abs=5)
    assert (m.folder / "inventaire" / rec.fichier).exists() and rec.fichier.startswith("pineapple-recon_")
    # L'horloge corrigée remet l'appareil à l'heure du PC.
    ap = next(o for o in m.inventory.observations if o.techno == "WIFI_AP")
    assert abs(ap.t - time.time()) < 60

    dlg.password.setText("faux")
    assert dlg.start_scan() == ""
    dlg.wait()
    assert dlg.report.startswith("Échec") and "mot de passe" in dlg.report
