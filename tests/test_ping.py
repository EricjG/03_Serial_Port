"""Optional sequence.ping: schema, recheck choice, and full-sequence fallback.

No hardware. Serial is a fake. Sleep is patched so timeouts do not wait.
"""

import json
import unittest
from unittest.mock import MagicMock, patch

from serial_selector.device_data import (
    SEQUENCE_KEYS,
    SEQUENCE_RUN_KEYS,
    load_device_file,
    migrate_device,
    run_device_sequence,
)
from tests.test_device_identity import (  # installs tk/serial stubs before serial_port_app
    DEVICES_JSON,
    DEVICE_SCAN_DONE,
    FakeSerial,
    FakeSerialTests,
    SCAN_SKIPPED_OPEN,
    _bare_app,
    _device_by_model,
    _identify_step,
    _logged,
    _sequence_device,
)
from serial_selector.picker_logic import (
    DEVICE_STATUS_UNIDENTIFIED,
    identified_device_message,
)
from serial_port_app import PING_FAIL_LOG, PING_OK_LOG, SerialPortApp

KEEP = "Revision 1.01 KEEP"


def _step(send, *, expect=None, regex=None, timeout_ms=None, retries=0, on_fail="stop", pause_ms=0):
    spec = {}
    if expect is not None:
        spec["expect"] = expect
    if regex is not None:
        spec["regex"] = regex
    if timeout_ms is not None:
        spec["timeout_ms"] = timeout_ms
    return {
        "steps": [{"send": send, "pause_ms": pause_ms}],
        "pass": spec,
        "retries": retries,
        "on_fail": on_fail,
    }


def _required_sequence(**overrides):
    sequence = {
        "power_on": None,
        "hw_init": None,
        "identify": None,
        "power_off": None,
    }
    sequence.update(overrides)
    return sequence


def _box(*, ping="default", controllers=None, model="PingBox"):
    """Device whose ping send is distinct from power_on / hw_init / identify."""
    if ping == "default":
        ping = _step("PING\r", expect="PONG", timeout_ms=200, pause_ms=100)
    device = _sequence_device(
        manufacturer="Mux",
        model=model,
        controllers=[{"vid": "0x10C4", "pid": "0xEA60"}] if controllers is None else controllers,
        baud_rates=[115200],
        power_on=_step("ON\r"),
        hw_init=_step("INIT\r"),
        identify=_identify_step("I\r", "HELLO"),
        power_off=_step("OFF\r"),
    )
    device["sequence"]["ping"] = ping
    return device


def _row(status="Identified", name=KEEP, baud=115200, port="COM8"):
    return (status, port, "0x10C4:0xEA60", name, "CP210x", baud)


def _written():
    out = []
    for ser in FakeSerial.instances:
        out.extend(ser.written)
    return out


class PingSchemaTests(unittest.TestCase):
    def test_missing_and_null_ping_become_none_in_stored_order(self):
        missing, error = migrate_device(
            {"model": "X", "sequence": _required_sequence()}
        )
        self.assertIsNone(error)
        self.assertIsNone(missing["sequence"]["ping"])
        self.assertEqual(tuple(missing["sequence"]), SEQUENCE_KEYS)
        explicit, error = migrate_device(
            {"model": "X", "sequence": _required_sequence(ping=None)}
        )
        self.assertIsNone(error)
        self.assertIsNone(explicit["sequence"]["ping"])
        self.assertEqual(tuple(explicit["sequence"]), SEQUENCE_KEYS)
        self.assertEqual(
            SEQUENCE_RUN_KEYS,
            ("power_on", "hw_init", "identify", "power_off"),
        )
        self.assertNotIn("ping", SEQUENCE_RUN_KEYS)

    def test_ping_block_normalizes_like_hw_init(self):
        migrated, error = migrate_device(
            {
                "model": "X",
                "sequence": _required_sequence(
                    ping={
                        "steps": [{"send": "\r", "pause_ms": 100}],
                        "pass": {"expect": "Enter Command", "timeout_ms": 200},
                        "retries": 0,
                        "on_fail": "stop",
                    }
                ),
            }
        )
        self.assertIsNone(error)
        ping = migrated["sequence"]["ping"]
        self.assertEqual(ping["steps"], [{"send": "\r", "pause_ms": 100}])
        self.assertEqual(
            ping["pass"], {"expect": "Enter Command", "timeout_ms": 200}
        )
        self.assertEqual(ping["retries"], 0)
        self.assertEqual(ping["on_fail"], "stop")
        self.assertNotIn("device_column", ping)
        self.assertNotIn("append_response", ping)

    def test_invalid_ping_rejects_the_device(self):
        bad_regex, error = migrate_device(
            {
                "model": "X",
                "sequence": _required_sequence(
                    ping={
                        "steps": [{"send": "\r"}],
                        "pass": {"regex": "("},
                        "retries": 0,
                        "on_fail": "stop",
                    }
                ),
            }
        )
        self.assertIsNone(bad_regex)
        self.assertIn("ping", error)
        self.assertIn("regex", error)

        bad_retries, error = migrate_device(
            {
                "model": "X",
                "sequence": _required_sequence(
                    ping={"steps": [], "pass": {}, "on_fail": "stop"}
                ),
            }
        )
        self.assertIsNone(bad_retries)
        self.assertIn("ping", error)
        self.assertIn("retries", error)

        bad_fail, error = migrate_device(
            {
                "model": "X",
                "sequence": _required_sequence(
                    ping={
                        "steps": [],
                        "pass": {},
                        "retries": 0,
                        "on_fail": "explode",
                    }
                ),
            }
        )
        self.assertIsNone(bad_fail)
        self.assertIn("ping", error)
        self.assertIn("on_fail", error)

    def test_repo_file_ping_blocks(self):
        with open(DEVICES_JSON, encoding="utf-8") as handle:
            raw = json.load(handle)
        for device in raw["devices"]:
            self.assertEqual(tuple(device["sequence"]), SEQUENCE_KEYS)
        payload, error = load_device_file(str(DEVICES_JSON))
        self.assertIsNone(error)
        by_model = {device["model"]: device for device in payload["devices"]}
        ping = by_model["MB607"]["sequence"]["ping"]
        self.assertEqual(ping["steps"], [{"send": "\r", "pause_ms": 100}])
        self.assertEqual(
            ping["pass"], {"expect": "Enter Command", "timeout_ms": 200}
        )
        self.assertEqual(ping["retries"], 0)
        self.assertEqual(ping["on_fail"], "stop")
        hmp = by_model["HMP4040"]["sequence"]["ping"]
        self.assertEqual(hmp["steps"], [{"send": "*OPC?\n", "pause_ms": 50}])
        self.assertEqual(hmp["pass"], {"expect": "1", "timeout_ms": 100})
        self.assertEqual(hmp["retries"], 0)
        self.assertEqual(hmp["on_fail"], "stop")
        for model in ("SIM7080", "S-Woom32"):
            self.assertIsNone(by_model[model]["sequence"]["ping"])

    def test_identify_run_does_not_send_ping(self):
        migrated, error = migrate_device(_box())
        self.assertIsNone(error)
        self.assertIsNotNone(migrated["sequence"]["ping"])
        FakeSerial.response = b"HELLO"
        ser = FakeSerial("COM8")
        match, _received, run_error = run_device_sequence(
            ser, migrated, port="COM8", sleep=lambda _s: None
        )
        self.assertIsNotNone(match)
        self.assertIsNone(run_error)
        self.assertEqual(ser.written, [b"ON\r", b"INIT\r", b"I\r", b"OFF\r"])
        self.assertNotIn(b"PING\r", ser.written)


class PingRecheckTests(FakeSerialTests):
    def _port(self, vid=0x10C4, pid=0xEA60):
        return MagicMock(device="COM8", vid=vid, pid=pid, description="CP210x")

    def _scan_app(self, row, device, *, identified=True, definitions=None, vid=0x10C4, pid=0xEA60):
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app.root = MagicMock()
        app.root.after.side_effect = lambda _delay, fn: fn()
        app.port_data = [row]
        app.device_definitions = (
            {"devices": [device]} if definitions is None else definitions
        )
        app._identified_device_by_port = {row[1]: device} if identified else {}
        app._port_bottom_status_by_port = {}
        app._held_port = None
        app._devices_load_error = None
        port = self._port(vid, pid)
        app._comports_by_device = MagicMock(return_value=([port], {port.device: port}))
        app.update_ports_from_data = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        app._device_scan_lock = MagicMock()
        app._device_scan_lock.locked.return_value = False
        app._device_scan_running = True
        return app

    def _run_scan(self, app):
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._scan_devices_worker()
        self._assert_no_scan_error(app)

    def _retest_app(self, row, device):
        app = self._scan_app(row, device)
        app._refresh_device_ui = MagicMock()
        app._refresh_settings_port_list = MagicMock()
        app._finish_retest_scan = MagicMock()
        app.known_ports = {row[1]}
        return app

    def _run_retest(self, app, device):
        with patch(
            "serial_port_app.load_device_file",
            return_value=({"devices": [device]}, None),
        ), patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._retest_ports_worker()
        self._assert_no_scan_error(app)

    def _assert_no_scan_error(self, app):
        logs = _logged(app._log_cont)
        self.assertFalse(
            any(line.startswith("Device scan failed") for line in logs), logs
        )

    def test_scan_ping_ok_keeps_text_and_does_not_run_init(self):
        mb607 = _device_by_model("MB607")
        row = _row(baud=115200)
        app = self._scan_app(row, mb607)
        FakeSerial.response = b"Enter Command"
        self._run_scan(app)
        self.assertEqual(app.port_data[0], row)
        self.assertEqual(app.port_data[0][0], "Identified")
        self.assertEqual(app.port_data[0][3], KEEP)
        self.assertIn("COM8", app._identified_device_by_port)
        self.assertEqual(_written(), [b"\r"])
        self.assertNotIn(b"debug\r", _written())
        self.assertNotIn(b"I\r", _written())
        ser = FakeSerial.instances[0]
        self.assertEqual(ser.port, "COM8")
        self.assertEqual(ser.kwargs.get("baudrate"), 115200)
        self.assertEqual(ser.kwargs.get("parity"), "N")
        self.assertEqual(ser.kwargs.get("bytesize"), 8)
        self.assertEqual(ser.kwargs.get("stopbits"), 1)
        self.assertFalse(ser.kwargs.get("rtscts"))
        self.assertFalse(ser.kwargs.get("dsrdtr"))
        self.assertFalse(ser.kwargs.get("xonxoff"))
        # Same open as identify: DTR idle HIGH (False) before open, no reset pulse.
        dtr_before = [event for event in ser.events if event[0] == "dtr" and event[2] is False]
        opens = [event for event in ser.events if event[0] == "open"]
        self.assertEqual(dtr_before[0][1], False)
        self.assertEqual(opens[0][1], False)
        self.assertFalse(any(event[0] == "dtr" and event[1] is True for event in ser.events))
        logs = _logged(app._log_cont)
        self.assertIn(PING_OK_LOG, logs)
        self.assertNotIn(PING_FAIL_LOG, logs)
        self.assertFalse(any(line.startswith("Device:") for line in logs))
        self.assertEqual(logs[-1], DEVICE_SCAN_DONE)

    def test_scan_ping_fail_falls_back_to_full_sequence(self):
        device = _box()
        app = self._scan_app(_row(), device)
        FakeSerial.response = b"HELLO"
        self._run_scan(app)
        logs = _logged(app._log_cont)
        self.assertIn(PING_FAIL_LOG, logs)
        self.assertNotIn(PING_OK_LOG, logs)
        self.assertTrue(any(line.startswith("Device:") and "Matched" in line for line in logs))
        self.assertEqual(_written(), [b"PING\r", b"ON\r", b"INIT\r", b"I\r", b"OFF\r"])
        self.assertEqual(app.port_data[0][0], "Identified")
        self.assertEqual(app.port_data[0][3], "PingBox")
        self.assertNotEqual(app.port_data[0][3], KEEP)

    def test_scan_demotes_only_when_ping_and_full_sequence_fail(self):
        device = _box()
        app = self._scan_app(_row(), device)
        FakeSerial.response = b"NOPE"
        self._run_scan(app)
        self.assertIn(PING_FAIL_LOG, _logged(app._log_cont))
        self.assertIn(b"PING\r", _written())
        self.assertIn(b"INIT\r", _written())
        self.assertIn(b"I\r", _written())
        self.assertEqual(app.port_data[0][0], "Available")
        self.assertIsNone(app.port_data[0][3])
        self.assertIsNone(app.port_data[0][5])
        self.assertNotIn("COM8", app._identified_device_by_port)

    def test_identified_device_without_ping_runs_the_full_sequence(self):
        device = _box(ping=None)
        app = self._scan_app(_row(), device)
        FakeSerial.response = b"HELLO"
        self._run_scan(app)
        logs = _logged(app._log_cont)
        self.assertFalse(any(line.startswith("Ping:") for line in logs))
        self.assertEqual(_written(), [b"ON\r", b"INIT\r", b"I\r", b"OFF\r"])
        self.assertEqual(app.port_data[0][0], "Identified")
        self.assertEqual(app.port_data[0][3], "PingBox")

    def test_available_row_runs_the_full_sequence_even_with_a_ping(self):
        device = _box()
        app = self._scan_app(_row("Available", name=None, baud=None), device)
        FakeSerial.response = b"HELLO"
        self._run_scan(app)
        self.assertFalse(any(line.startswith("Ping:") for line in _logged(app._log_cont)))
        self.assertEqual(_written(), [b"ON\r", b"INIT\r", b"I\r", b"OFF\r"])
        self.assertEqual(app.port_data[0][0], "Identified")
        self.assertEqual(app.port_data[0][3], "PingBox")

    def test_open_port_is_not_pinged(self):
        device = _box()
        row = _row("Open")
        app = self._scan_app(row, device)
        app._held_port = "COM8"
        FakeSerial.response = b"PONG"
        self._run_scan(app)
        self.assertEqual(FakeSerial.instances, [])
        logs = _logged(app._log_cont)
        self.assertIn(f"  {SCAN_SKIPPED_OPEN}", logs)
        self.assertFalse(any(line.startswith("Ping:") for line in logs))
        self.assertEqual(app.port_data[0], row)

    def test_different_port_ids_skip_ping_and_fall_back(self):
        device = _box(controllers=[{"vid": "0x0403"}])
        app = self._scan_app(_row(), device)
        FakeSerial.response = b"HELLO"
        self._run_scan(app)
        self.assertEqual(FakeSerial.instances, [])
        self.assertFalse(any(line.startswith("Ping:") for line in _logged(app._log_cont)))
        self.assertTrue(
            any("Skipped, port ID doesn't match" in line for line in _logged(app._log_cont))
        )
        self.assertEqual(app.port_data[0][0], "Available")
        self.assertIsNone(app.port_data[0][3])

    def test_scan_uses_the_catalog_ping_when_the_stored_device_has_none(self):
        stale = _box(ping=None)
        current = _box()
        app = self._scan_app(_row(), stale, definitions={"devices": [current]})
        FakeSerial.response = b"PONG"
        self._run_scan(app)
        self.assertEqual(_written(), [b"PING\r"])
        self.assertIn(PING_OK_LOG, _logged(app._log_cont))
        self.assertEqual(app.port_data[0][3], KEEP)
        self.assertEqual(app.port_data[0][0], "Identified")

    def test_retest_ping_ok_keeps_the_device_text(self):
        device = _box()
        app = self._retest_app(_row(baud=115200), device)
        FakeSerial.response = b"PONG"
        self._run_retest(app, device)
        row = app.port_data[0]
        self.assertEqual(row[0], "Identified")
        self.assertEqual(row[3], KEEP)
        self.assertEqual(row[5], 115200)
        self.assertIn("COM8", app._identified_device_by_port)
        self.assertEqual(_written(), [b"PING\r"])
        logs = _logged(app._log_cont)
        self.assertIn(PING_OK_LOG, logs)
        self.assertFalse(any(line.startswith("Device:") for line in logs))
        ping_ser = next(ser for ser in FakeSerial.instances if ser.written)
        self.assertEqual(ping_ser.kwargs.get("baudrate"), 115200)
        self.assertFalse(
            any(event[0] == "dtr" and event[1] is True for event in ping_ser.events)
        )

    def test_retest_ping_fail_falls_back_and_demotes_when_that_fails(self):
        device = _box()
        app = self._retest_app(_row(), device)
        FakeSerial.response = b"HELLO"
        self._run_retest(app, device)
        self.assertEqual(app.port_data[0][0], "Identified")
        self.assertEqual(app.port_data[0][3], "PingBox")
        self.assertIn(PING_FAIL_LOG, _logged(app._log_cont))
        self.assertEqual(
            [chunk for chunk in _written() if chunk != b""],
            [b"PING\r", b"ON\r", b"INIT\r", b"I\r", b"OFF\r"],
        )

        FakeSerial.instances = []
        FakeSerial.response = b"NOPE"
        app = self._retest_app(_row(), device)
        self._run_retest(app, device)
        self.assertEqual(app.port_data[0][0], "Available")
        self.assertIsNone(app.port_data[0][3])
        self.assertNotIn("COM8", app._identified_device_by_port)
        self.assertIn(PING_FAIL_LOG, _logged(app._log_cont))
        self.assertIn(b"INIT\r", _written())

    def test_hmp_ping_ok_keeps_the_identified_row(self):
        hmp = _device_by_model("HMP4040")
        label = "R&S HMP4040 4-CHN Power Supply"
        row = _row(name=label, baud=115200)
        app = self._scan_app(row, hmp, vid=0x067B, pid=0x2303)
        FakeSerial.response = b"1\n"
        self._run_scan(app)
        self.assertEqual(app.port_data[0], row)
        self.assertEqual(app.port_data[0][0], "Identified")
        self.assertEqual(app.port_data[0][3], label)
        self.assertEqual(app._identified_device_by_port["COM8"], hmp)
        self.assertEqual(_written(), [b"*OPC?\n"])
        self.assertNotIn(b"*IDN?\n", _written())
        self.assertEqual(FakeSerial.instances[0].kwargs.get("baudrate"), 115200)
        self.assertTrue(FakeSerial.instances[0].kwargs.get("rtscts"))
        self.assertFalse(FakeSerial.instances[0].kwargs.get("dsrdtr"))
        self.assertFalse(FakeSerial.instances[0].kwargs.get("xonxoff"))
        self.assertIn(PING_OK_LOG, _logged(app._log_cont))
        self.assertNotIn(PING_FAIL_LOG, _logged(app._log_cont))

    def test_hmp_ping_no_reply_clears_the_identified_row(self):
        hmp = _device_by_model("HMP4040")
        label = "R&S HMP4040 4-CHN Power Supply"
        app = self._scan_app(
            _row(name=label, baud=115200), hmp, vid=0x067B, pid=0x2303
        )
        app.serial_ports = {"serial_ports": []}
        app.devices_info = {"devices": []}
        app._device_entries = [label]
        app._identify_fail_count = 0
        app._identify_fail_key = None
        app.settings_device_var = None
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM8"
        app._manual_port_by_label = {}
        app.device_status_var = MagicMock()
        FakeSerial.response = b""
        self._run_scan(app)
        row = app.port_data[0]
        self.assertEqual(row[0], "Available")
        self.assertIsNone(row[3])
        self.assertIsNone(row[5])
        self.assertNotIn("COM8", app._identified_device_by_port)
        self.assertEqual(
            _written(), [b"*OPC?\n"] + [b"*IDN?\n", b"SYST:LOC\n"] * 4
        )
        self.assertIn(PING_FAIL_LOG, _logged(app._log_cont))
        column = app._driver_or_device_column(
            row[0], row[3], row[4], row[2], None
        )
        self.assertNotIn("HMP4040", column)
        self.assertNotIn("R&S", column)
        SerialPortApp._refresh_identified_device_message(app)
        app.device_status_var.set.assert_called_with(DEVICE_STATUS_UNIDENTIFIED)
        self.assertEqual(
            identified_device_message(None, hmp),
            DEVICE_STATUS_UNIDENTIFIED,
        )

    def test_manual_identify_runs_the_full_sequence(self):
        device = _box()
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app.root = MagicMock()
        app.port_data = [_row("Open")]
        app._held_port = "COM8"
        FakeSerial.response = b"HELLO"
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            SerialPortApp._connection_scan_worker(
                app,
                "COM8",
                {
                    "baudrate": 115200,
                    "parity": "N",
                    "bytesize": 8,
                    "stopbits": 1,
                },
                device,
                True,
            )
        self.assertEqual(_written(), [b"ON\r", b"INIT\r", b"I\r", b"OFF\r"])
        logs = _logged(app._log_cont) + _logged(app._log)
        self.assertFalse(any("Ping:" in line for line in logs))
        self.assertTrue(any("Matched" in line for line in logs))


if __name__ == "__main__":
    unittest.main()
