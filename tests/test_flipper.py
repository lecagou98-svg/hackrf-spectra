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
