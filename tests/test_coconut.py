"""WiFi Coconut en direct : lecture d'un pcap qui grandit, programme lancé et arrêté, import."""

import os
import re
import struct
import subprocess
import sys
import textwrap
import time

import pytest

from hackrf_spectra.hw.coconut import CoconutCapture, CoconutError, PcapTail, find_executable


def _radiotap(freq, rssi):
    # Même en-tête que wifi_coconut.c : flags, canal, signal (16 octets avec le bourrage).
    present = (1 << 1) | (1 << 3) | (1 << 5)
    body = struct.pack("<BBHHb", 0, 0, freq, 0x0080, rssi) + b"\x00"
    return struct.pack("<BBHI", 0, 0, 8 + len(body), present) + body


def _beacon(bssid, ssid):
    mac = bytes(int(x, 16) for x in bssid.split(":"))
    hdr = struct.pack("<HH", 0x0080, 0) + b"\xff" * 6 + mac + mac + b"\x00\x00"
    return hdr + b"\x00" * 12 + bytes([0, len(ssid)]) + ssid.encode()


HEADER = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 8192, 127)


def _record(t, pkt):
    return struct.pack("<IIII", int(t), 0, len(pkt), len(pkt)) + pkt


def test_tail_reads_only_complete_records(tmp_path):
    path = tmp_path / "c.pcap"
    tail = PcapTail(path)
    assert tail.poll() == 0  # fichier pas encore créé
    path.write_bytes(HEADER[:10])
    assert tail.poll() == 0
    rec = _record(time.time(), _radiotap(2437, -40) + _beacon("24:0a:c4:12:34:56", "cam"))
    with open(path, "wb") as f:
        f.write(HEADER + rec + rec[:20])  # le 2e enregistrement est coupé
    assert tail.poll() == 1
    with open(path, "ab") as f:
        f.write(rec[20:])
    assert tail.poll() == 1 and tail.aggregator.frames == 2
    obs = tail.aggregator.observations()[0]
    assert (obs.mac, obs.rssi, obs.freq_mhz, obs.nom) == ("24:0A:C4:12:34:56", -40, 2437, "cam")


FAKE_TOOL = textwrap.dedent('''
    import struct, sys, time
    path = [a for a in sys.argv if a.startswith("--pcap=")][0][7:]
    assert "--no-display" in sys.argv
    hdr = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 8192, 127)
    rt = struct.pack("<BBHI", 0, 0, 16, (1 << 1) | (1 << 3) | (1 << 5)) + struct.pack("<BBHHb", 0, 0, 2437, 0x80, -45) + b"\\x00"
    mac = bytes([0x24, 0x0A, 0xC4, 0x12, 0x34, 0x56])
    frame = struct.pack("<HH", 0x0080, 0) + b"\\xff" * 6 + mac + mac + b"\\x00\\x00" + b"\\x00" * 12 + bytes([0, 3]) + b"cam"
    with open(path, "wb") as f:
        f.write(hdr)
        f.flush()
        print("Opened PCAP file", flush=True)
        for _ in range(3):
            pkt = rt + frame
            f.write(struct.pack("<IIII", int(time.time()), 0, len(pkt), len(pkt)) + pkt)
            f.flush()
            time.sleep(0.05)
        time.sleep(30)
''')


def _fake_popen(script):
    def popen(args, **kwargs):
        kwargs.pop("creationflags", None)
        return subprocess.Popen([sys.executable, str(script)] + list(args[1:]), **kwargs)
    return popen


def test_capture_runs_and_stops(tmp_path):
    script = tmp_path / "fake_coconut.py"
    script.write_text(FAKE_TOOL, encoding="utf-8")
    cap = CoconutCapture(str(script), tmp_path / "mission" / "inventaire" / "coconut.pcap",
                         popen=_fake_popen(script))
    cap.start()
    deadline = time.monotonic() + 10
    while cap.frames < 3 and time.monotonic() < deadline:
        time.sleep(0.05)
        cap.poll()
    assert cap.running and cap.frames == 3
    assert [o.mac for o in cap.devices()] == ["24:0A:C4:12:34:56"]
    cap.stop()
    assert not cap.running and "Opened PCAP file" in cap.exit_message()


def test_missing_program():
    with pytest.raises(CoconutError, match="introuvable"):
        CoconutCapture("", __import__("pathlib").Path("x.pcap")).start()
    assert find_executable("/nexiste/pas/wifi_coconut.exe") is None


def test_dialog_imports_capture_into_mission(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from hackrf_spectra.mission.model import Mission
    from hackrf_spectra.ui.coconut_dialog import CoconutDialog

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    m = Mission.create(tmp_path, name="Coconut")
    script = tmp_path / "fake_coconut.py"
    script.write_text(FAKE_TOOL, encoding="utf-8")

    def do_import(path, zone, offset):
        rec, res = m.import_devices(path, zone, offset)
        return f"{rec.fichier} importé pour {rec.zone} ({len(res.observations)} observation(s))"

    dlg = CoconutDialog(None, ["Bureau"], "Bureau", m.inventory.folder, do_import,
                        capture_factory=lambda exe, path: CoconutCapture(exe, path, popen=_fake_popen(script)))
    dlg.exe.setText(str(script))
    assert dlg.start() == ""
    deadline = time.monotonic() + 10
    while dlg.capture.frames < 3 and time.monotonic() < deadline:
        time.sleep(0.05)
        dlg.refresh()
        app.processEvents()
    assert "1 appareil(s), 3 trame(s)" in dlg.status.text()
    assert "Espressif" in dlg.device_list.item(0).text()
    report = dlg.stop()
    # Les trames sont regroupées par période : selon l'heure, 3 trames donnent 1 ou 2 observations.
    assert re.search(r"importé pour Bureau \([12] observation\(s\)\)", report), report
    rec = m.inventory.imports[0]
    assert rec.source == "WiFi Coconut" and rec.fichier.startswith("coconut_") and rec.fichier.endswith(".pcap")
    assert (m.inventory.folder / rec.fichier).exists()
    assert len(list(m.inventory.folder.glob("coconut_*.pcap"))) == 1  # pas de copie en double
