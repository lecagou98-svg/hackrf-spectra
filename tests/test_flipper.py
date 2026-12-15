"""Flipper Zero par USB : commandes de réception seules, lecture du niveau et des décodages."""

import os
import threading
import time

import pytest

from hackrf_spectra.hw.flipper import (ETX, FlipperError, FlipperReceiver, frequency_ok, safe_command)


class FakeSerial:
    """Port série simulé : garde ce qui est écrit, rend le texte qu'on lui donne."""

    def __init__(self):
        self.written = []
        self._out = bytearray()
        self._lock = threading.Lock()
        self.closed = False

    def write(self, data):
        self.written.append(bytes(data))

    def push(self, text):
        with self._lock:
            self._out += text.encode()

    def read(self, n):
        time.sleep(0.005)
        with self._lock:
            data, self._out = bytes(self._out[:n]), self._out[n:]
        return data

    def close(self):
        self.closed = True


def test_only_receive_commands_are_built():
    assert safe_command("rx_carrier", 433.92e6) == "subghz rx_carrier 433920000"
    assert safe_command("rx", 868.35e6) == "subghz rx 868350000 0"
    for bad in ("tx", "tx_carrier", "chat", "rx_raw", "tx_from_file", "rx_carrier; tx"):
        with pytest.raises(FlipperError, match="réception seule|refusée"):
            safe_command(bad, 433.92e6)
    with pytest.raises(FlipperError, match="bandes"):
        safe_command("rx", 2.4e9)
    assert frequency_ok(315e6) and frequency_ok(915e6) and not frequency_ok(370e6)


def test_last_lock_before_serial_port():
    rec = FlipperReceiver(FakeSerial(), "rx", 433.92e6)
    with pytest.raises(FlipperError):
        rec._write(b"subghz tx 0000AB 433920000 350 10\r")
    assert rec.port.written == []


class Clock:
    def __init__(self):
        self.t = 10.0

    def __call__(self):
        return self.t


def test_rssi_lines_overwritten_with_cr():
    clock = Clock()
    rec = FlipperReceiver(FakeSerial(), "rx_carrier", 433.92e6, clock=clock)
    rec.feed("subghz rx_carrier 433920000\r\nReceiving at frequency 433920000 Hz\r\nPress CTRL+C to stop\r\n")
    rec.feed("RSSI: -98.5dbm\rRSSI: -97.0dbm\rRSSI: -6")
    clock.t += 0.25
    rec.feed("1.5dbm\r")
    assert [v for _, v in rec.rssi] == [-98.5, -97.0, -61.5]
    assert rec.packets == [] and rec.error == ""
    assert len(rec.rssi_since(10.0)) == 1


def test_decoded_packets_grouped_by_silence():
    clock = Clock()
    rec = FlipperReceiver(FakeSerial(), "rx", 433.92e6, clock=clock)
    rec.feed("Listening at frequency: 433920000 device: 0. Press CTRL+C to stop\r\n")
    rec.feed("Princeton 24bit\r\nKey:0x00ABCD\r\nYek:0x00B3D5\r\nSn:0x000ABC Btn:0x0D\r\nTe:350us\r\n")
    clock.t += 0.5
    rec.feed("..")  # remises à zéro du décodeur
    rec.feed("\r\nNice FLO 12bit\r\nKey:0x0000000000000A1F\r\n")
    clock.t += 0.5
    rec._flush_packet()
    assert [p.protocol for p in rec.packets] == ["Princeton 24bit", "Nice FLO 12bit"]
    assert "Key:0x00ABCD" in rec.packets[0].text and rec.packets[0].frequency_hz == 433_920_000


def test_errors_reported_in_french():
    rec = FlipperReceiver(FakeSerial(), "rx_carrier", 433.92e6)
    rec.feed("subghz: command not found\r\n")
    assert "Debug" in rec.error
    rec2 = FlipperReceiver(FakeSerial(), "rx", 433.92e6)
    rec2.feed("Frequency must be in 299999755...348000000 range, not 1\r\n")
    assert "refusée" in rec2.error


def test_start_and_stop_send_ctrl_c():
    port = FakeSerial()
    rec = FlipperReceiver(port, "rx_carrier", 433.92e6)
    rec.start()
    assert port.written[:2] == [ETX, b"\r"] and port.written[2] == b"subghz rx_carrier 433920000\r"
    port.push("RSSI: -80.0dbm\r")
    for _ in range(100):
        if rec.rssi:
            break
        time.sleep(0.01)
    rec.stop()
    assert rec.rssi and port.written[-1] == ETX


def test_panel_with_fake_flipper(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from hackrf_spectra.ui.flipper_panel import LOG_NAME, FlipperPanel

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    port = FakeSerial()
    panel = FlipperPanel(mission_info=lambda: (tmp_path, "Bureau"), port_factory=lambda name: port,
                         list_ports=lambda: [("COM5", "Flipper Zero")])
    assert panel.port_box.currentData() == "COM5"
    panel.freq_box.setEditText("2400")
    assert "bandes" in panel.start()
    panel.freq_box.setEditText("433,92")
    panel.mode_box.setCurrentIndex(1)  # décodage
    assert panel.start() == ""
    assert b"subghz rx 433920000 0\r" in port.written and not panel.freq_box.isEnabled()
    port.push("Princeton 24bit\r\nKey:0x00ABCD\r\nTe:350us\r\n")
    deadline = time.monotonic() + 3
    while panel.packet_list.count() == 0 and time.monotonic() < deadline:
        time.sleep(0.05)
        panel.refresh()
        app.processEvents()
    assert panel.packet_list.count() == 1 and "Princeton" in panel.packet_list.item(0).text()
    log = (tmp_path / LOG_NAME).read_text(encoding="utf-8-sig")
    assert "Bureau" in log and "Princeton 24bit" in log and "433,920" in log
    panel.stop()
    assert port.closed and port.written[-1] == ETX and panel.freq_box.isEnabled()


def test_momentum_startup_lines_and_colours_are_hidden():
    clock = Clock()
    rec = FlipperReceiver(FakeSerial(), "rx", 433.92e6, clock=clock)
    rec.feed("Load_keystore keeloq_mfcodes \x1b[0;32mOK\x1b[0m\r\n"
             "Load_keystore keeloq_mfcodes_user \x1b[0;33mAbsent\x1b[0m\r\n"
             "Listening at frequency: 433920000 device: 0. Press CTRL+C to stop\r\n")
    clock.t += 0.5
    rec._flush_packet()
    assert rec.packets == [] and rec.error == ""
    rec.feed("...Princeton 24bit\r\nKey:0x00ABCD\r\n")
    clock.t += 0.5
    rec.feed("\r\nPackets received \x1b[0;32m1\x1b[0m\r\n")
    clock.t += 0.5
    rec._flush_packet()
    assert [p.text for p in rec.packets] == ["Princeton 24bit\nKey:0x00ABCD"]


def test_repeated_frames_without_silence_are_split():
    clock = Clock()
    rec = FlipperReceiver(FakeSerial(), "rx", 433.92e6, clock=clock)
    frame = "Nice FloR-S 52bit\r\nKey:0x287228A2A9571\r\nSn:1DC6387 Cnt:19F9 Btn:02\r\n"
    rec.feed(frame + frame)
    clock.t += 0.5
    rec._flush_packet()
    assert len(rec.packets) == 2 and all(p.text.startswith("Nice FloR-S 52bit") for p in rec.packets)


def test_rfid_read_only_and_never_write_or_emulate():
    assert safe_command("rfid") == "rfid read"
    rec = FlipperReceiver(FakeSerial(), "rfid", 0)
    for bad in (b"rfid write EM4100 0102030405\r", b"rfid emulate EM4100 0102030405\r", b"nfc field\r",
                b"rfid raw_emulate x\r"):
        with pytest.raises(FlipperError, match="refusée"):
            rec._write(bad)
    for bad in ("rfid_write", "emulate", "nfc"):
        with pytest.raises(FlipperError):
            safe_command(bad, 433.92e6)


def test_rfid_badge_read_then_restarted_without_duplicates():
    clock = Clock()
    port = FakeSerial()
    rec = FlipperReceiver(port, "rfid", 0, clock=clock)
    badge = "Reading RFID...\r\nPress Ctrl+C to abort\r\nEM4100 0102030405\r\nFC: 2 Card: 1029 (RW)\r\nReading stopped\r\n"
    rec.feed(badge)
    rec.tick()
    assert port.written[-1] == b"rfid read\r"
    clock.t += 1
    rec.feed(badge)  # même badge toujours posé
    clock.t += 10
    rec.feed(badge.replace("0102030405", "0A0B0C0D0E"))
    assert [p.text.splitlines()[0] for p in rec.packets] == ["EM4100 0102030405", "EM4100 0A0B0C0D0E"]
    assert rec.packets[0].frequency_hz == 125_000 and "Card: 1029" in rec.packets[0].text


def test_sweep_steps_through_frequencies_and_keeps_levels():
    clock = Clock()
    port = FakeSerial()
    rec = FlipperReceiver(port, "sweep", 0, clock=clock, sweep_mhz=(433.92, 868.35), dwell_s=1.0)
    rec._write(b"subghz rx_carrier 433920000\r")
    rec._step_t0 = clock.t
    clock.t += 0.15
    rec.feed("RSSI: -20.0dbm\r")  # juste après le changement : ignoré
    for v in (-80, -45, -60):
        clock.t += 0.25
        rec.feed(f"RSSI: {v}.0dbm\r")
    clock.t += 0.2
    rec.tick()
    assert port.written[-2:] == [ETX, b"subghz rx_carrier 868350000\r"]
    for v in (-95, -94):
        clock.t += 0.3
        rec.feed(f"RSSI: {v}.0dbm\r")
    clock.t += 0.5
    rec.tick()
    assert port.written[-1] == b"subghz rx_carrier 433920000\r"
    s1, s2 = rec.steps
    assert (s1.frequency_hz, s1.max_dbm, s1.samples) == (433_920_000, -45.0, 3)
    assert (s2.frequency_hz, s2.max_dbm) == (868_350_000, -94.0)
    with pytest.raises(FlipperError, match="bandes"):
        FlipperReceiver(FakeSerial(), "sweep", 0, sweep_mhz=(433.92, 2400.0))


def test_panel_sweep_and_rfid_modes(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from hackrf_spectra.hw.flipper import SweepStep
    from hackrf_spectra.ui.flipper_panel import RFID_LOG_NAME, SWEEP_LOG_NAME, FlipperPanel

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    port = FakeSerial()
    panel = FlipperPanel(mission_info=lambda: (tmp_path, "Salon"), port_factory=lambda name: port,
                         list_ports=lambda: [("COM5", "Flipper Zero")])
    panel.mode_box.setCurrentIndex(panel.mode_box.findData("sweep"))
    assert not panel.freq_box.isEnabled() and not panel.sweep_table.isHidden()
    assert panel.start() == ""
    assert b"subghz rx_carrier 315000000\r" in port.written
    rec = panel.receiver
    with rec._lock:
        rec.steps.append(SweepStep(1e12, 433_920_000, -52.5, -70.0, 4))
    panel.refresh()
    assert panel.sweep_table.rowCount() == 1 and panel.sweep_table.item(0, 2).text() == "-52,5"
    assert "433,920;-52,5" in (tmp_path / SWEEP_LOG_NAME).read_text(encoding="utf-8-sig")
    panel.stop()
    panel.mode_box.setCurrentIndex(panel.mode_box.findData("rfid"))
    assert panel.start() == "" and port.written[-1] == b"rfid read\r"
    port.push("EM4100 0102030405\r\nFC: 2 Card: 1029\r\nReading stopped\r\n")
    deadline = time.monotonic() + 3
    while panel.packet_list.count() == 0 and time.monotonic() < deadline:
        time.sleep(0.05)
        panel.refresh()
    assert "Badge 125 kHz : EM4100 0102030405" in panel.packet_list.item(0).text()
    assert "EM4100 0102030405" in (tmp_path / RFID_LOG_NAME).read_text(encoding="utf-8-sig")
    panel.stop()


def test_button_and_status_follow_start_and_stop():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from hackrf_spectra.ui.flipper_panel import FlipperPanel

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    port = FakeSerial()
    panel = FlipperPanel(port_factory=lambda name: port, list_ports=lambda: [("COM4", "Flipper Zero")])
    panel.mode_box.setCurrentIndex(panel.mode_box.findData("sweep"))
    panel.start_button.click()
    assert panel.start_button.text() == "Arrêter" and "Balayage en cours" in panel.status.text()
    panel.start_button.click()
    assert panel.start_button.text() == "Démarrer la réception" and panel.status.text().startswith("Arrêté")
