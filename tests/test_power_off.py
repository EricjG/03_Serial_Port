"""Close-time power_off: Exit, window close, and Select. No hardware."""

import inspect
import threading
import unittest
from unittest.mock import MagicMock, patch

from tests.test_device_identity import (  # installs tk/serial stubs first
    DEVICES_JSON,
    FakeSerial,
    FakeSerialTests,
    SerialException,
    _device_by_model,
)
from serial_selector.device_data import load_device_file
from serial_selector.picker_logic import PORT_STATUS_KIND_IDENTIFIED
from serial_port_app import POWER_OFF_TIMEOUT_S, SerialPortApp


class _Flag:
    def __init__(self, value=False):
        self.value = bool(value)

    def get(self):
        return self.value

    def set(self, value):
        self.value = bool(value)


class _Text:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class GateSerial(FakeSerial):
    """FakeSerial that can fail open or write on named ports."""

    fail_open_ports = set()
    fail_write_ports = set()

    def open(self):
        if self.port in GateSerial.fail_open_ports:
            raise SerialException(f"{self.port} busy")
        super().open()

    def write(self, data):
        if self.port in GateSerial.fail_write_ports:
            raise OSError(f"{self.port} write failed")
        super().write(data)


def _row(status, port, baud, name="device"):
    return (status, port, "0x10C4:0xEA60", name, "CP210x", baud)


def _mux_devices(devices):
    """Entries whose ping sends CR and expects the MUX command prompt."""
    found = []
    for device in devices:
        ping = (device.get("sequence") or {}).get("ping")
        if not isinstance(ping, dict):
            continue
        sends = [
            item.get("send")
            for item in ping.get("steps") or []
            if isinstance(item, dict)
        ]
        expect = (ping.get("pass") or {}).get("expect")
        if "\r" in sends and expect == "Enter Command":
            found.append(device)
    return found


def _written():
    out = []
    for ser in FakeSerial.instances:
        out.extend(ser.written)
    return out


def _logs(app):
    return [call.args[0] for call in app._log.call_args_list if call.args]


class PowerOffSchemaTests(unittest.TestCase):
    def test_shipped_power_off_commands(self):
        payload, error = load_device_file(str(DEVICES_JSON))
        self.assertIsNone(error)
        devices = payload["devices"]
        by_model = {device["model"]: device for device in devices}
        muxes = _mux_devices(devices)
        self.assertEqual([device["model"] for device in muxes], ["MB607"])
        mux_off = muxes[0]["sequence"]["power_off"]
        self.assertEqual(mux_off["steps"], [{"send": "x\r\n", "pause_ms": 0}])
        self.assertEqual(mux_off["pass"], {})
        self.assertNotIn("expect", mux_off["pass"])
        self.assertEqual(mux_off["retries"], 0)
        self.assertEqual(mux_off["on_fail"], "stop")
        hmp_off = by_model["HMP4040"]["sequence"]["power_off"]
        self.assertEqual(hmp_off["steps"], [{"send": "SYST:LOC\n", "pause_ms": 0}])
        self.assertEqual(hmp_off["pass"], {})
        self.assertNotIn("expect", hmp_off["pass"])
        self.assertNotIn("regex", hmp_off["pass"])
        for model in ("SIM7080", "S-Woom32"):
            self.assertIsNone(by_model[model]["sequence"]["power_off"])


class PowerOffCloseTests(FakeSerialTests):
    def setUp(self):
        super().setUp()
        GateSerial.fail_open_ports = set()
        GateSerial.fail_write_ports = set()

    def _app(self, rows, identified, *, port="COM8", held=None, record=None):
        app = SerialPortApp.__new__(SerialPortApp)
        app.port_data = list(rows)
        app._identified_device_by_port = dict(identified)
        app._port_bottom_status_by_port = {} if record is None else dict(record)
        app._held_port = None if held is None else held[0]
        app._open_serial = None if held is None else held[1]
        app._power_off_done = False
        app._open_wait_pending = False
        app._open_wait_port = None
        app._open_wait_after_id = None
        app._auto_port_after_id = None
        app._auto_device_after_id = None
        app._device_scan_after_port = False
        app._device_scan_enabled = False
        app._suppress_auto_toggle = False
        app.show_in_use_var = _Flag(False)
        app.auto_port_scan_var = _Flag(False)
        app.device_scan_var = _Flag(False)
        app._log = MagicMock()
        app._log_lock = threading.Lock()
        app.root = MagicMock()
        app.settings_port_var = _Text(port)
        app._manual_port_by_label = {}
        app.devices_info = None
        app.device_definitions = {"devices": list(identified.values())}
        app._devices_load_error = None
        app._device_entries = []
        app._printed = []

        def capture(payload):
            app._printed.append(
                {
                    "payload": payload,
                    "held": app._held_port,
                    "open_serial": app._open_serial,
                    "still_open": [
                        ser.port for ser in FakeSerial.instances if ser.is_open
                    ],
                }
            )

        app._print_handoff_json = capture
        return app

    def _run(self, app, method):
        with patch("serial_port_app.serial.Serial", GateSerial), patch(
            "serial_port_app.time.sleep"
        ):
            method()

    def test_exit_sends_power_off_and_closes_before_the_null_json(self):
        mb607 = _device_by_model("MB607")
        held = MagicMock()
        app = self._app(
            [_row("Open", "COM8", 115200, "Revision 1.01")],
            {"COM8": mb607},
            held=("COM8", held),
        )
        self._run(app, app._on_exit)
        self.assertEqual(_written(), [b"x\r\n"])
        self.assertEqual(FakeSerial.instances[0].kwargs.get("baudrate"), 115200)
        self.assertEqual(FakeSerial.instances[0].kwargs.get("timeout"), POWER_OFF_TIMEOUT_S)
        self.assertLess(POWER_OFF_TIMEOUT_S, 1)
        held.close.assert_called()
        self.assertEqual(len(app._printed), 1)
        self.assertIsNone(app._printed[0]["held"])
        self.assertIsNone(app._printed[0]["open_serial"])
        self.assertEqual(app._printed[0]["still_open"], [])
        self.assertIsNone(app._printed[0]["payload"]["port_settings"]["port"])
        app.root.destroy.assert_called_once()
        self.assertIn("COM8 - Sent: x CR LF", _logs(app))

    def test_window_close_uses_exit_and_sends_power_off(self):
        init_source = inspect.getsource(SerialPortApp.__init__)
        self.assertIn('protocol("WM_DELETE_WINDOW", self._on_exit)', init_source)
        bar_source = inspect.getsource(SerialPortApp._build_bottom_bar)
        self.assertIn('command=self._on_exit', bar_source)
        hmp = _device_by_model("HMP4040")
        app = self._app(
            [_row("Identified", "COM5", 9600, "R&S HMP4040")],
            {"COM5": hmp},
            port="COM5",
        )
        self._run(app, app._on_exit)
        self.assertEqual(_written(), [b"SYST:LOC\n"])
        self.assertEqual(FakeSerial.instances[0].kwargs.get("baudrate"), 9600)
        self.assertTrue(FakeSerial.instances[0].kwargs.get("rtscts"))
        self.assertFalse(FakeSerial.instances[0].kwargs.get("dsrdtr"))
        self.assertFalse(FakeSerial.instances[0].kwargs.get("xonxoff"))
        self.assertIn("COM5 - Sent: SYST:LOC LF", _logs(app))
        self.assertEqual(app._printed[0]["still_open"], [])
        app.root.destroy.assert_called_once()

    def test_select_sends_power_off_and_releases_before_handoff(self):
        mb607 = _device_by_model("MB607")
        hmp = _device_by_model("HMP4040")
        events = []
        held = MagicMock()

        def close_held():
            events.append("release")

        held.close.side_effect = close_held
        app = self._app(
            [
                _row("Open", "COM4", 115200, "held"),
                _row("Identified", "COM8", 115200, "Revision 1.01"),
                _row("Identified", "COM5", 19200, "R&S HMP4040"),
            ],
            {"COM8": mb607, "COM5": hmp},
            port="COM4",
            held=("COM4", held),
        )
        real_open = GateSerial.open

        def open_and_note(ser):
            events.append(("open", ser.port))
            return real_open(ser)

        with patch.object(GateSerial, "open", open_and_note):
            self._run(app, app._on_select_port)
        self.assertEqual(events[0], "release")
        self.assertIn(("open", "COM8"), events)
        self.assertIn(("open", "COM5"), events)
        self.assertLess(events.index("release"), events.index(("open", "COM8")))
        self.assertEqual(_written(), [b"x\r\n", b"SYST:LOC\n"])
        self.assertEqual(len(app._printed), 1)
        snap = app._printed[0]
        self.assertEqual(snap["payload"]["port_settings"]["port"], "COM4")
        self.assertIsNone(snap["held"])
        self.assertIsNone(snap["open_serial"])
        self.assertEqual(snap["still_open"], [])
        self.assertFalse(any(ser.is_open for ser in FakeSerial.instances))
        app.root.destroy.assert_called_once()
        # Shutdown runs the same helper again and must not send a second time.
        self.assertEqual(_written().count(b"x\r\n"), 1)
        self.assertEqual(_written().count(b"SYST:LOC\n"), 1)
        self.assertIn("COM8 - Sent: x CR LF", _logs(app))
        self.assertIn("COM5 - Sent: SYST:LOC LF", _logs(app))

    def test_select_with_no_port_does_not_power_off_or_quit(self):
        mb607 = _device_by_model("MB607")
        app = self._app(
            [_row("Identified", "COM8", 115200)],
            {"COM8": mb607},
            port="",
        )
        self._run(app, app._on_select_port)
        self.assertEqual(FakeSerial.instances, [])
        self.assertEqual(_written(), [])
        self.assertEqual(len(app._printed), 1)
        self.assertIsNone(app._printed[0]["payload"]["port_settings"]["port"])
        app.root.destroy.assert_not_called()
        self.assertFalse(getattr(app, "_power_off_done", False))

    def test_null_power_off_is_not_opened(self):
        sim = _device_by_model("SIM7080")
        mb607 = _device_by_model("MB607")
        app = self._app(
            [
                _row("Identified", "COM3", 115200, "SIMCom SIM7080"),
                _row("Identified", "COM8", 460800, "Revision 1.01"),
            ],
            {"COM3": sim, "COM8": mb607},
            port="COM8",
        )
        self._run(app, app._on_select_port)
        self.assertEqual([ser.port for ser in FakeSerial.instances], ["COM8"])
        self.assertEqual(_written(), [b"x\r\n"])
        app.root.destroy.assert_called_once()

    def test_in_use_port_is_skipped(self):
        mb607 = _device_by_model("MB607")
        hmp = _device_by_model("HMP4040")
        app = self._app(
            [
                _row("In Use", "COM3", 460800, "Revision 1.01"),
                _row("Identified", "COM8", 115200, "R&S HMP4040"),
            ],
            {"COM3": mb607, "COM8": hmp},
            port="COM8",
        )
        self._run(app, app._on_exit)
        self.assertEqual([ser.port for ser in FakeSerial.instances], ["COM8"])
        self.assertEqual(_written(), [b"SYST:LOC\n"])
        self.assertNotIn(b"x\r\n", _written())
        app.root.destroy.assert_called_once()

    def test_error_on_one_port_does_not_stop_the_others_or_the_close(self):
        mb607 = _device_by_model("MB607")
        hmp = _device_by_model("HMP4040")
        swoom = _device_by_model("S-Woom32")
        GateSerial.fail_open_ports = {"COM3"}
        GateSerial.fail_write_ports = {"COM5"}
        app = self._app(
            [
                _row("Identified", "COM3", 115200, "Revision 1.01"),
                _row("Identified", "COM5", 115200, "R&S HMP4040"),
                _row("Identified", "COM7", 9600, "ESO"),
            ],
            {"COM3": mb607, "COM5": hmp, "COM7": swoom},
            port="COM7",
        )
        self._run(app, app._on_select_port)
        self.assertEqual(_written(), [])
        self.assertIn("COM3 - power off failed:", " ".join(_logs(app)))
        self.assertIn("COM5 - power off failed:", " ".join(_logs(app)))
        opened = {ser.port: ser for ser in FakeSerial.instances}
        self.assertIn("COM5", opened)
        self.assertFalse(opened["COM5"].is_open)
        self.assertGreaterEqual(opened["COM5"].close_calls, 1)
        self.assertNotIn("COM7", opened)
        self.assertEqual(len(app._printed), 1)
        self.assertEqual(app._printed[0]["still_open"], [])
        app.root.destroy.assert_called_once()

    def test_open_failure_still_powers_off_the_next_port(self):
        mb607 = _device_by_model("MB607")
        hmp = _device_by_model("HMP4040")
        GateSerial.fail_open_ports = {"COM3"}
        app = self._app(
            [
                _row("Identified", "COM3", 460800),
                _row("Identified", "COM8", 57600),
            ],
            {"COM3": mb607, "COM8": hmp},
        )
        self._run(app, app._on_exit)
        self.assertEqual(_written(), [b"SYST:LOC\n"])
        self.assertTrue(any("COM3 - power off failed:" in line for line in _logs(app)))
        self.assertEqual(app._printed[0]["still_open"], [])
        app.root.destroy.assert_called_once()

    def test_identified_record_settings_win_over_the_catalog_baud(self):
        mb607 = _device_by_model("MB607")
        app = self._app(
            [_row("Identified", "COM8", 115200)],
            {"COM8": mb607},
            record={
                "COM8": {
                    "kind": PORT_STATUS_KIND_IDENTIFIED,
                    "baud": 9600,
                    "data_bits": 7,
                    "parity": "E",
                    "stop_bits": 2,
                    "flow_control": "None",
                }
            },
        )
        self._run(app, app._on_exit)
        kwargs = FakeSerial.instances[0].kwargs
        self.assertEqual(kwargs.get("baudrate"), 9600)
        self.assertEqual(kwargs.get("bytesize"), 7)
        self.assertEqual(kwargs.get("parity"), "E")
        self.assertEqual(kwargs.get("stopbits"), 2)
        self.assertEqual(kwargs.get("timeout"), POWER_OFF_TIMEOUT_S)
        self.assertNotEqual(kwargs.get("baudrate"), 460800)

    def test_row_baud_is_used_when_identify_settings_were_overwritten(self):
        mb607 = _device_by_model("MB607")
        app = self._app(
            [_row("Open", "COM8", 115200)],
            {"COM8": mb607},
            record={"COM8": {"kind": "opened", "baud": 9600}},
        )
        self._run(app, app._on_exit)
        kwargs = FakeSerial.instances[0].kwargs
        self.assertEqual(kwargs.get("baudrate"), 115200)
        self.assertEqual(kwargs.get("bytesize"), 8)
        self.assertEqual(kwargs.get("parity"), "N")
        self.assertEqual(kwargs.get("stopbits"), 1)


if __name__ == "__main__":
    unittest.main()
