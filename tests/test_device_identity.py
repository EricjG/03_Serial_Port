"""Unit tests for devices.json and identity helpers (no hardware, no display)."""

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
DEVICES_JSON = ROOT / "data" / "devices.json"


class SerialException(Exception):
    """Stand-in for pyserial.SerialException so tests never need hardware."""


def _install_import_stubs():
    """serial_port_app imports tkinter/pyserial at load time."""
    serial_mod = MagicMock(name="serial")
    serial_mod.SerialException = SerialException
    serial_mod.STOPBITS_ONE = 1
    serial_mod.STOPBITS_ONE_POINT_FIVE = 1.5
    serial_mod.STOPBITS_TWO = 2
    sys.modules.setdefault("tkinter", MagicMock())
    sys.modules.setdefault("tkinter.ttk", MagicMock())
    sys.modules.setdefault("tkinter.font", MagicMock())
    sys.modules.setdefault("tkinter.messagebox", MagicMock())
    sys.modules.setdefault("serial", serial_mod)
    sys.modules.setdefault("serial.tools", MagicMock())
    sys.modules.setdefault("serial.tools.list_ports", MagicMock())


_install_import_stubs()

from serial_selector.device_data import (  # noqa: E402
    device_matches_ids,
    device_identity_fields,
    format_device_column,
    identified_connected_label,
    load_device_file,
    load_devices_info_file,
    match_device_info,
    load_serial_ports_file,
    scan_controller_ids,
)
from serial_selector.device_data import STANDARD_BAUD_RATES  # noqa: E402
from serial_selector.picker_logic import (  # noqa: E402
    AUTOMATED_SCANS_OFF_LABEL,
    AUTOMATED_SCANNING_LABEL,
    DATA_BITS_CHOICES,
    DEVICE_SCAN_DONE,
    count_in_use_ports,
    visible_tree_rows,
    DEVICE_SCANNING,
    DEVICE_STATUS_UNIDENTIFIED,
    SCAN_SKIPPED_OPEN,
    FLOW_CHOICES,
    MODE_AUTOMATIC,
    MODE_MANUAL,
    PARITY_CHOICES,
    STOP_BITS_CHOICES,
    bottom_port_status_text,
    device_status_size_samples,
    exit_handoff_payload,
    format_port_scan_header,
    format_scan_usb_id,
    grid_ceil_px,
    identify_attempt_message,
    port_status_size_samples,
    automated_identifying_label,
    automated_scanning_port_label,
)
from serial_port_app import (  # noqa: E402
    AUTO_PORT_SCAN_MS,
    AUTO_STATUS_RECHECK_MS,
    SerialPortApp,
    UI_CONTROL_H,
    UI_PAD,
)


def _load_definitions():
    payload, error = load_device_file(str(DEVICES_JSON))
    assert error is None, error
    return payload


def _device_by_model(model, baudrate=None):
    for device in _load_definitions()["devices"]:
        if device["model"] != model:
            continue
        rates = device["serial_parameters"]["baud_rates"]
        if baudrate is None or baudrate in rates:
            return device
    raise AssertionError(f"No devices.json entry for {model!r}")


def _devices_for_vid(vendor_id):
    return [
        device
        for device in _load_definitions()["devices"]
        if device_matches_ids(device, vendor_id)
    ]


def _bare_app():
    return SerialPortApp.__new__(SerialPortApp)


def _identify_step(send, regex, pause_ms=0, device_column="{model}", append=False, retries=0):
    return {
        "steps": [{"send": send, "pause_ms": pause_ms}],
        "pass": {"regex": regex} if regex else {},
        "device_column": device_column,
        "append_response": append,
        "retries": retries,
        "on_fail": "stop",
    }


def _sequence_device(
    *,
    manufacturer="X",
    model="Y",
    controllers=None,
    baud_rates=(9600,),
    identify=None,
    hw_init=None,
    power_on=None,
    power_off=None,
    parity="N",
    stopbits=1,
    bytesize=8,
):
    return {
        "manufacturer": manufacturer,
        "model": model,
        "type": "",
        "short_description": "",
        "long_description": "",
        "controllers": [] if controllers is None else controllers,
        "serial_parameters": {
            "baud_rates": list(baud_rates),
            "parity": parity,
            "stopbits": stopbits,
            "bytesize": bytesize,
        },
        "sequence": {
            "power_on": power_on,
            "hw_init": hw_init,
            "identify": identify,
            "power_off": power_off,
        },
    }


MB607_FLASH_REPLY = "Running Flash        REV= 0010, RevP1.01 003/09/24"
MB607_WAIT_FOR = "Press CR key for command Debug Mode"
MB607_EXPECT = "Enter Command"
MB607_PROBE_REPLY = f"{MB607_WAIT_FOR}\r\n{MB607_EXPECT}\r\n{MB607_FLASH_REPLY}"
MB607_NOISY_PROBE_REPLY = (
    f"boot junk\r\n{MB607_WAIT_FOR} !! extra\r\n{MB607_EXPECT}\r\n{MB607_FLASH_REPLY}"
)
MB607_RESET_TIMEOUT = (
    "DTR reset timeout waiting for 'Press CR key for command Debug Mode'"
)
MB607_INIT_WRITES = [b"\r", b"debug\r", b"\r", b"I\r"]
MB607_POWER_OFF = b"x\r\n"
HMP4040_POWER_OFF = b"SYST:LOC\n"
MB607_STEPS_TEXT = "\n".join(
    (
        "wait 10",
        "send \\r",
        "wait 10",
        "send debug\\r",
        "wait 10",
        "send \\r",
        "wait 100",
    )
)


class _Flag:
    """Minimal stand-in for tk.BooleanVar."""

    def __init__(self, value=False):
        self.value = bool(value)

    def get(self):
        return self.value

    def set(self, value):
        self.value = bool(value)


def _controller_id_text(device, vendor_id, product_id=None):
    ids = scan_controller_ids(device, vendor_id, product_id)
    if ids is None:
        return "any"
    return format_scan_usb_id(ids[0], ids[1], empty="any")


def _device_line(
    device,
    baud,
    frame,
    vendor_id,
    product_id=None,
    **result,
):
    return identify_attempt_message(
        device,
        baud,
        frame,
        _controller_id_text(device, vendor_id, product_id),
        **result,
    )


def _logged(mock_log):
    return [call.args[0] for call in mock_log.call_args_list if call.args]


class FakeSerial:
    """Context-manager stand-in for pyserial.Serial.

    Matches the idle-DTR open helper: construct closed, set dtr, then open().
    fail_open / fail_baudrates raise from open(), as a real port-busy error would.
    """

    fail_open = False
    fail_baudrates = ()
    response = b""
    responses_by_baud = {}
    instances = []

    def __init__(self, port=None, **kwargs):
        self.port = port
        self.kwargs = kwargs
        self.dsrdtr = bool(kwargs.get("dsrdtr", False))
        self.written = []
        self._dtr = True
        self._rts = True
        self.is_open = False
        self.events = []
        self.close_calls = 0
        baud = kwargs.get("baudrate")
        by_baud = FakeSerial.responses_by_baud or {}
        if baud in by_baud:
            data = by_baud[baud]
        else:
            data = FakeSerial.response
        self.response_data = data
        self.in_waiting = len(data)
        FakeSerial.instances.append(self)

    @property
    def dtr(self):
        return self._dtr

    @dtr.setter
    def dtr(self, value):
        self._dtr = bool(value)
        self.events.append(("dtr", self._dtr, self.is_open))

    @property
    def rts(self):
        return self._rts

    @rts.setter
    def rts(self, value):
        self._rts = bool(value)
        self.events.append(("rts", self._rts, self.is_open))

    def open(self):
        self.events.append(("open", self._dtr, self.is_open))
        baud = self.kwargs.get("baudrate")
        if FakeSerial.fail_open or baud in FakeSerial.fail_baudrates:
            raise SerialException("port busy")
        self.is_open = True

    def close(self):
        self.close_calls += 1
        self.is_open = False
        self.events.append(("close",))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def write(self, data):
        self.written.append(data)

    def read(self, size=1):
        return self.response_data


class FakeSerialTests(unittest.TestCase):
    def setUp(self):
        FakeSerial.fail_open = False
        FakeSerial.fail_baudrates = ()
        FakeSerial.response = b""
        FakeSerial.responses_by_baud = {}
        FakeSerial.instances = []


class DevicesJsonLoadTests(unittest.TestCase):
    def test_file_loads_a_devices_list(self):
        data = _load_definitions()
        self.assertIsInstance(data, dict)
        self.assertIn("devices", data)
        self.assertIsInstance(data["devices"], list)
        self.assertGreaterEqual(len(data["devices"]), 1)

    def test_each_device_has_the_fields_the_apps_read(self):
        required = (
            "controllers",
            "manufacturer",
            "model",
            "type",
            "serial_parameters",
            "sequence",
        )
        for device in _load_definitions()["devices"]:
            for field in required:
                self.assertIn(field, device, msg=f"missing {field} on {device}")
            self.assertIsInstance(device["controllers"], list)
            self.assertIsInstance(device["type"], str)
            self.assertIn("baud_rates", device["serial_parameters"])
            self.assertGreaterEqual(len(device["serial_parameters"]["baud_rates"]), 1)
            sequence = device["sequence"]
            for key in ("power_on", "hw_init", "identify", "power_off"):
                self.assertIn(key, sequence)
            identify = sequence["identify"]
            self.assertIsInstance(identify["steps"], list)
            self.assertIn("regex", identify["pass"])
            self.assertIn("device_column", identify)
            self.assertIsInstance(identify["append_response"], bool)
            self.assertIn(identify["on_fail"], ("stop", "continue"))
            self.assertIsInstance(identify["retries"], int)

    def test_response_regexes_compile(self):
        for device in _load_definitions()["devices"]:
            pattern = (device["sequence"]["identify"]["pass"].get("regex") or "")
            re.compile(pattern)


class VendorIdMatchTests(unittest.TestCase):
    def test_known_vendor_ids_select_the_expected_models(self):
        # VID only: a controller that lists a PID still matches when the port
        # PID is unknown. A different VID does not.
        self.assertEqual(
            [d["model"] for d in _devices_for_vid("1027")],
            ["SIM7080", "HMP4040"],
        )
        self.assertEqual(
            [
                (d["model"], d["serial_parameters"]["baud_rates"])
                for d in _devices_for_vid("4292")
            ],
            [
                ("MB607", [460800, 115200]),
            ],
        )
        self.assertEqual(
            [d["model"] for d in _devices_for_vid("0x10C4")],
            ["MB607"],
        )
        self.assertEqual(
            [d["model"] for d in _devices_for_vid("0x067B")],
            ["MB607", "HMP4040"],
        )
        self.assertEqual(
            [d["model"] for d in _devices_for_vid("4592")],
            ["S-Woom32"],
        )

    def test_hmp4040_matches_ho720_usb_and_prolific_rs232(self):
        """HO720 USB (0x0403:0xED72) and the Prolific RS-232 cable (0x067B:0x2303).

        The Prolific pair is the same cable the MB607 lists. Other adapters,
        and a port with no USB ID, are not probed.
        """
        hmp = _device_by_model("HMP4040")
        self.assertEqual(
            hmp["controllers"],
            [
                {"vid": "0x0403", "pid": "0xED72"},
                {"vid": "0x067B", "pid": "0x2303"},
            ],
        )
        self.assertEqual(hmp["serial_parameters"]["flow_control"], "RTS/CTS")
        self.assertEqual(
            hmp["serial_parameters"]["baud_rates"],
            [115200, 38400, 19200, 9600],
        )
        self.assertTrue(device_matches_ids(hmp, "0x0403", "0xED72"))
        self.assertTrue(device_matches_ids(hmp, "0x0403:0xED72"))
        self.assertTrue(device_matches_ids(hmp, "0x067B", "0x2303"))
        self.assertFalse(device_matches_ids(hmp, "0x0403", "0x6001"))
        self.assertFalse(device_matches_ids(hmp, "0x10C4", "0xEA60"))
        self.assertFalse(device_matches_ids(hmp, "9999"))
        self.assertFalse(device_matches_ids(hmp, "Unknown"))
        self.assertFalse(device_matches_ids(hmp, None))
        self.assertEqual([d["model"] for d in _devices_for_vid("9999")], [])
        self.assertEqual([d["model"] for d in _devices_for_vid("Unknown")], [])
        self.assertEqual([d["model"] for d in _devices_for_vid(None)], [])

    def test_vendor_id_int_and_str_are_the_same_match(self):
        self.assertTrue(SerialPortApp._vendor_id_in_list(4292, ["4292"]))
        self.assertTrue(SerialPortApp._vendor_id_in_list("4292", [4292]))
        self.assertTrue(SerialPortApp._vendor_id_in_list("0x10C4", ["4292"]))
        self.assertTrue(SerialPortApp._vendor_id_in_list(4292, ["0x10C4"]))
        self.assertFalse(SerialPortApp._vendor_id_in_list("1027", ["4292"]))


class RegexAndDeviceColumnTests(unittest.TestCase):
    def test_mb607_regex_matches_revp_flash_line(self):
        device = _device_by_model("MB607", baudrate=460800)
        self.assertEqual(
            device["sequence"]["identify"]["pass"]["regex"],
            r"RevP(?P<revision>\d+\.\d+)\s+(?P<date>\d+/\d+/\d+)",
        )
        self.assertEqual(
            device["sequence"]["identify"]["device_column"], "Revision {revision}"
        )
        match = re.search(
            device["sequence"]["identify"]["pass"]["regex"], MB607_FLASH_REPLY
        )
        self.assertIsNotNone(match)
        self.assertEqual(match.group("revision"), "1.01")
        self.assertEqual(
            format_device_column(device, match.groupdict()),
            "Revision 1.01",
        )
        self.assertEqual(
            SerialPortApp._connected_device_label(device),
            "MUX Wiring MB607 - BCM with 7-Inputs 6-Outputs & CAN bus",
        )

    def test_sim7080_regex_fills_model_and_label_is_manufacturer_model(self):
        device = _device_by_model("SIM7080")
        match = re.search(
            device["sequence"]["identify"]["pass"]["regex"], "SIMCOM_SIM7080"
        )
        self.assertIsNotNone(match)
        self.assertEqual(match.group("model"), "SIM7080")
        self.assertEqual(
            format_device_column(device, match.groupdict()),
            "SIMCom SIM7080",
        )
        self.assertEqual(
            SerialPortApp._connected_device_label(device),
            "SIMCom SIM7080",
        )

    def test_hmp4040_real_reply_shows_the_catalog_label(self):
        device = _device_by_model("HMP4040")
        pattern = device["sequence"]["identify"]["pass"]["regex"]
        real = "HAMEG,HMP4040,023226339,HW50020001/SW2.51"
        match = re.search(pattern, real)
        self.assertIsNotNone(match)
        self.assertEqual(match.groupdict(), {})
        for reply in (
            "Rohde & Schwarz,HMP4040,055310003,HW50020001/SW2.41",
            "R&S,HMP4040,1",
            "HAMEG, HMP4040",
            "Rohde & Schwarz, HMP4040, 12345, 2.0",
        ):
            self.assertIsNotNone(re.search(pattern, reply), msg=reply)
        for reply in (
            "HAMEG,HMP3030,023226339,HW50020001/SW2.51",
            "HAMEG,HMP2020,1",
            "Agilent,HMP4040,023226339,HW50020001/SW2.51",
            "HAMEG HMP4040",
            "not an instrument",
        ):
            self.assertIsNone(re.search(pattern, reply), msg=reply)
        info_payload, error = load_devices_info_file(
            str(ROOT / "data" / "devices_info.json")
        )
        self.assertIsNone(error)
        info = match_device_info(info_payload["devices"], "R&S", "HMP4040")
        self.assertEqual(
            identified_connected_label(
                info, device, format_device_column(device, match.groupdict())
            ),
            "R&S HMP4040 4-CHN Power Supply",
        )
        self.assertEqual(
            device_identity_fields(info, device),
            {
                "manufacturer": "R&S",
                "model": "HMP4040",
                "short_description": "4-CHN Power Supply",
            },
        )
        self.assertEqual(
            SerialPortApp._connected_device_label(device),
            "R&S HMP4040",
        )

    def test_empty_regex_is_skipped_the_same_way_identify_does(self):
        device = _device_by_model("S-Woom32")
        pattern = device["sequence"]["identify"]["pass"].get("regex") or ""
        self.assertEqual(pattern, "")
        # An empty pattern would match anything; the app therefore skips it.
        self.assertFalse(bool(pattern))

    def test_identified_column_shows_device_not_usb_driver(self):
        app = _bare_app()
        app.serial_ports = {"serial_ports": []}
        app.devices_info = {"devices": []}
        usb = "CP210x USB to UART Bridge Controller"
        mb607 = {
            "manufacturer": "MUX Wiring",
            "model": "MB607",
            "short_description": "Body Control Module",
            "response": {"append_response": False},
        }
        self.assertEqual(
            app._driver_or_device_column(
                "Identified",
                "Revision 1.01",
                usb,
                identified_device=mb607,
            ),
            "MUX Wiring MB607 Body Control Module",
        )
        self.assertEqual(app._driver_or_device_column("Available", None, usb), usb)
        self.assertEqual(app._driver_or_device_column("In Use", None, usb), usb)
        self.assertEqual(
            app._driver_or_device_column("Identified", None, usb),
            usb,
        )
        self.assertEqual(
            app._driver_or_device_column("Available", None, None),
            "Unknown",
        )

    def test_available_row_uses_uart_ic_when_vid_pid_matches(self):
        app = _bare_app()
        app.serial_ports, error = load_serial_ports_file(str(ROOT / "data" / "serial_ports.json"))
        self.assertIsNone(error)
        app.devices_info = {"devices": []}
        self.assertEqual(
            app._driver_or_device_column(
                "Available",
                None,
                "USB Serial Port",
                "0x0403:0x6001",
            ),
            "FTDI FT232R/RL/RQ",
        )
        self.assertEqual(
            app._driver_or_device_column(
                "In Use",
                None,
                "USB-to-Serial Comm Port",
                "0x067B:0x2303",
            ),
            "Prolific PL2303HX/TA/SA/RA",
        )
        self.assertEqual(
            app._driver_or_device_column(
                "Available",
                None,
                "HAMEG HO720 USB Serial Port (VCP)",
                "0x0403:0xED72",
            ),
            "HAMEG HO720 USB Serial Port",
        )
        self.assertEqual(
            app._driver_or_device_column(
                "Available",
                None,
                "Some other adapter",
                "0x0000:0x0001",
            ),
            "Unknown Port",
        )
        self.assertEqual(
            app._driver_or_device_column(
                "Available",
                None,
                "no USB IDs",
                None,
            ),
            "Unknown Port",
        )

    def test_identified_row_prefers_devices_info_short_description(self):
        app = _bare_app()
        app.serial_ports = {"serial_ports": []}
        app.devices_info, error = load_devices_info_file(str(ROOT / "data" / "devices_info.json"))
        self.assertIsNone(error)
        mb607 = _device_by_model("MB607")
        self.assertEqual(
            app._driver_or_device_column(
                "Identified",
                "Revision 1.23 01/15/24",
                "CP210x USB to UART Bridge Controller",
                "0x10C4:0xEA60",
                mb607,
            ),
            "MUX Wiring MB607 Body Control Module - Revision 1.23 01/15/24",
        )

    def test_identified_device_status_matches_connected_device_column(self):
        app = _bare_app()
        app.serial_ports = {"serial_ports": []}
        app.devices_info, error = load_devices_info_file(str(ROOT / "data" / "devices_info.json"))
        self.assertIsNone(error)
        mb607 = _device_by_model("MB607")
        sim = _device_by_model("SIM7080")
        cases = (
            (mb607, "Revision 1.23 01/15/24", "CP210x USB to UART Bridge Controller"),
            (sim, "SIMCom SIM7080", "FTDI"),
        )
        for device, column, usb in cases:
            connected = app._driver_or_device_column(
                "Identified",
                column,
                usb,
                "0x10C4:0xEA60",
                device,
            )
            status = app._identified_connected_text(device, column)
            if status:
                self.assertEqual(connected, status)
            self.assertEqual(
                connected,
                app._driver_or_device_column(
                    "Identified", column, usb, "0x10C4:0xEA60", device
                ),
            )
        self.assertEqual(
            app._identified_connected_text(mb607, "Revision 1.23 01/15/24"),
            "MUX Wiring MB607 Body Control Module - Revision 1.23 01/15/24",
        )
        self.assertEqual(
            app._identified_connected_text(sim, "SIMCom SIM7080"),
            "SIMCom SIM7080",
        )
        self.assertIsNone(
            app._identified_connected_text(None, "Revision 1.0 01/01/26"),
        )

    def test_device_status_size_samples_include_catalog_labels(self):
        app = _bare_app()
        app.device_definitions, error = load_device_file(str(DEVICES_JSON))
        app.devices_info, info_error = load_devices_info_file(
            str(ROOT / "data" / "devices_info.json")
        )
        self.assertIsNone(error)
        self.assertIsNone(info_error)
        samples = app._device_status_size_samples()
        self.assertIn(
            "MUX Wiring MB607 Body Control Module - Revision 1.01", samples
        )
        self.assertIn("Nothing Identified", samples)
        self.assertIn("Identified", samples)
        self.assertIn("Unknown Device", samples)
        baseline = device_status_size_samples()
        for word in baseline:
            self.assertIn(word, samples)


class IdBaudColumnTests(unittest.TestCase):
    def test_identified_shows_short_baud_not_vendor_id(self):
        app = _bare_app()
        self.assertEqual(app._id_baud_column("Identified", "4292", 460800), "460,800")
        self.assertEqual(app._id_baud_column("Open", "4292", 460800), "460,800")
        self.assertEqual(app._id_baud_column("Identified", "1027", 115200), "115,200")
        self.assertEqual(app._id_baud_column("Identified", "1234", 9600), "9,600")

    def test_unidentified_shows_vendor_id(self):
        app = _bare_app()
        self.assertEqual(app._id_baud_column("Available", "4292", None), "4292")
        self.assertEqual(app._id_baud_column("In Use", "1027", None), "1027")
        self.assertEqual(app._id_baud_column("Identified", "4292", None), "4292")
        self.assertEqual(app._id_baud_column("Available", "", None), "Unknown")

    def test_format_baud_known_and_unknown_values(self):
        self.assertIsNone(SerialPortApp.format_baud(None))
        self.assertEqual(SerialPortApp.format_baud(115200), "115,200")
        self.assertEqual(SerialPortApp.format_baud(42), "42")
        self.assertEqual(SerialPortApp.format_baud("9,600"), "9,600")
        self.assertEqual(SerialPortApp.format_baud(1000000), "1,000,000")

    def test_parse_baud_strips_commas(self):
        app = _bare_app()
        self.assertEqual(app._parse_baud("115,200"), 115200)
        self.assertEqual(app._parse_baud("1,000,000"), 1000000)
        self.assertEqual(app._parse_baud("115.2K"), 115200)
        self.assertEqual(app._parse_baud("300"), 300)


class IdentifyWithMockSerialTests(FakeSerialTests):
    def _identify(self, port, vendor_id, definitions=None):
        app = _bare_app()
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            result = app._identify_device_with_defs(
                port, vendor_id, definitions or _load_definitions()
            )
            return result[0], result[1]

    def test_matching_reply_returns_label_and_baud(self):
        FakeSerial.response = MB607_PROBE_REPLY.encode()
        label, baud = self._identify("COM5", "4292")
        self.assertEqual(label, "Revision 1.01")
        self.assertEqual(baud, 460800)
        self.assertEqual(
            FakeSerial.instances[0].written, MB607_INIT_WRITES + [MB607_POWER_OFF]
        )

    def test_sim7080_identify_commands_and_label(self):
        FakeSerial.response = b"SIMCOM_SIM7080"
        label, baud = self._identify("/dev/ttyUSB0", "1027")
        self.assertEqual(label, "SIMCom SIM7080")
        self.assertEqual(baud, 115200)
        self.assertEqual(FakeSerial.instances[0].written, [b"AT\r", b"AT+GMM\r"])

    def test_unknown_vendor_id_does_not_probe_hmp4040(self):
        FakeSerial.response = b"HAMEG,HMP4040,023226339,HW50020001/SW2.51\n"
        label, baud = self._identify("COM5", "9999")
        self.assertIsNone(label)
        self.assertIsNone(baud)
        self.assertEqual(FakeSerial.instances, [])
        label, baud = self._identify("COM5", None)
        self.assertIsNone(label)
        self.assertIsNone(baud)
        self.assertEqual(FakeSerial.instances, [])

    def _assert_hmp_idn_open(self, port_id):
        hmp_opens = [
            inst
            for inst in FakeSerial.instances
            if b"*IDN?\n" in inst.written
        ]
        self.assertEqual(len(hmp_opens), 1)
        inst = hmp_opens[0]
        self.assertEqual(inst.kwargs.get("baudrate"), 115200)
        self.assertTrue(inst.kwargs.get("rtscts"))
        self.assertFalse(inst.kwargs.get("dsrdtr"))
        self.assertFalse(inst.kwargs.get("xonxoff"))
        self.assertEqual(inst.written, [b"*IDN?\n", HMP4040_POWER_OFF])
        self.assertEqual(port_id, inst.kwargs.get("port") or inst.port)

    def test_hmp4040_real_idn_identifies_on_ho720_and_prolific(self):
        reply = b"HAMEG,HMP4040,023226339,HW50020001/SW2.51\n"
        FakeSerial.response = reply
        label, baud = self._identify("COM13", "0x0403:0xED72")
        self.assertEqual(label, "R&S HMP4040")
        self.assertEqual(baud, 115200)
        self._assert_hmp_idn_open("COM13")
        # SIM7080 matches every 0x0403 product, so it is probed before the supply.
        self.assertEqual(FakeSerial.instances[0].written, [b"AT\r", b"AT+GMM\r"])
        self.assertFalse(FakeSerial.instances[0].kwargs.get("rtscts"))

        FakeSerial.instances = []
        label, baud = self._identify("COM8", "0x067B:0x2303")
        self.assertEqual(label, "R&S HMP4040")
        self.assertEqual(baud, 115200)
        self._assert_hmp_idn_open("COM8")
        # The Prolific cable is also the MB607's. That probe runs first and misses.
        self.assertGreaterEqual(len(FakeSerial.instances), 2)
        self.assertFalse(any(b"*IDN?\n" in inst.written for inst in FakeSerial.instances[:-1]))

    def test_other_hmp_model_does_not_identify(self):
        FakeSerial.response = b"HAMEG,HMP3030,023226339,HW50020001/SW2.51\n"
        label, baud = self._identify("COM13", "0x0403:0xED72")
        self.assertIsNone(label)
        self.assertIsNone(baud)
        idn_opens = [inst for inst in FakeSerial.instances if b"*IDN?\n" in inst.written]
        self.assertEqual(
            [inst.kwargs.get("baudrate") for inst in idn_opens],
            [115200, 38400, 19200, 9600],
        )
        FakeSerial.instances = []
        label, baud = self._identify("COM3", "0x0403:0x6001")
        self.assertIsNone(label)
        self.assertIsNone(baud)
        self.assertFalse(any(b"*IDN?\n" in inst.written for inst in FakeSerial.instances))

    def test_empty_controllers_are_tried_on_any_port(self):
        empty = {
            "devices": [
                _sequence_device(
                    manufacturer="Any",
                    model="Box",
                    controllers=[],
                    baud_rates=[9600],
                    identify=_identify_step("I\r", "HELLO", pause_ms=0),
                )
            ]
        }
        FakeSerial.response = b"HELLO"
        label, baud = self._identify("COM5", "9999", definitions=empty)
        self.assertEqual(label, "Box")
        self.assertEqual(baud, 9600)
        self.assertEqual(FakeSerial.instances[0].written, [b"I\r"])

    def test_identify_open_port_skips_serial_when_ids_do_not_match(self):
        app = _bare_app()
        app.port_data = [("Open", "COM3", "0x0403:0x6001", None, "FTDI", None)]
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app.root = MagicMock()
        mb607 = _device_by_model("MB607")
        FakeSerial.instances = []
        with patch("serial_port_app.serial.Serial", FakeSerial):
            app._connection_scan_worker(
                "COM3", {"baudrate": 9600}, mb607, True
            )
        self.assertEqual(FakeSerial.instances, [])
        app.root.after.assert_called()
        skip_logs = _logged(app._log_cont)
        self.assertIn(format_port_scan_header("COM3", "0x0403:0x6001"), skip_logs)
        self.assertIn(
            _device_line(mb607, 9600, "8N1", "0x0403:0x6001", skipped_vid_pid=True),
            skip_logs,
        )
        self.assertFalse(any("Trying " in text for text in skip_logs))
        self.assertFalse(any("does not match device" in text for text in skip_logs))

    def test_identify_logs_reply_when_regex_does_not_match(self):
        app = _bare_app()
        app.port_data = [("Open", "COM5", "0x10C4:0xEA60", None, "CP210x", None)]
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app.root = MagicMock()
        mb607 = _device_by_model("MB607")
        garbage = f"{MB607_WAIT_FOR}\r\n{MB607_EXPECT}\r\nRevPK garbage\r\n"
        FakeSerial.response = garbage.encode()
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._connection_scan_worker(
                "COM5",
                {
                    "baudrate": 115200,
                    "parity": "N",
                    "bytesize": 8,
                    "stopbits": 1,
                },
                mb607,
                True,
            )
        logs = _logged(app._log_cont)
        self.assertEqual(logs[0], format_port_scan_header("COM5", "0x10C4:0xEA60"))
        self.assertIn(
            _device_line(
                mb607, 115200, "8N1", "0x10C4:0xEA60", reply=garbage
            ),
            logs,
        )
        self.assertIn(DEVICE_SCAN_DONE, logs)
        self.assertFalse(any("NOT FOUND" in text for text in logs))
        self.assertFalse(any("Trying " in text for text in logs))
        app._log.assert_any_call(DEVICE_SCANNING)

    def test_scan_logs_each_baud_try_and_skip(self):
        app = _bare_app()
        app._log_cont = MagicMock()
        mb607 = _device_by_model("MB607")
        FakeSerial.response = b""
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            label, baud, device = app._identify_device_with_defs(
                "COM5",
                "4292",
                {"devices": [mb607]},
            )
        self.assertIsNone(label)
        self.assertIsNone(baud)
        self.assertIsNone(device)
        logs = _logged(app._log_cont)
        self.assertEqual(
            logs,
            [
                _device_line(mb607, 460800, "8N1", "4292", error=MB607_RESET_TIMEOUT),
                _device_line(mb607, 115200, "8N1", "4292", error=MB607_RESET_TIMEOUT),
            ],
        )

    def test_scan_logs_vid_pid_skip_without_opening_serial(self):
        app = _bare_app()
        app._log_cont = MagicMock()
        mb607 = _device_by_model("MB607")
        FakeSerial.instances = []
        with patch("serial_port_app.serial.Serial", FakeSerial):
            label, baud, _device = app._identify_device_with_defs(
                "COM5", "9999", {"devices": [mb607]}
            )
        self.assertIsNone(label)
        self.assertIsNone(baud)
        self.assertEqual(FakeSerial.instances, [])
        logs = _logged(app._log_cont)
        self.assertEqual(
            logs,
            [_device_line(mb607, 460800, "8N1", "9999", skipped_vid_pid=True)],
        )

    def test_identifying_label_only_while_a_port_is_actually_probed(self):
        app = _bare_app()
        app._log_cont = MagicMock()
        app._automated_scanning = True
        app._automated_identifying = None
        app._automated_title = MagicMock()
        app.root = MagicMock()
        app.root.after.side_effect = lambda _delay, fn, *args: fn(*args)
        seen = []
        mb607 = _device_by_model("MB607")
        original_init = FakeSerial.__init__

        def init(self, port=None, **kwargs):
            original_init(self, port, **kwargs)
            seen.append(app._automated_identifying)

        def run(vendor_id, devices):
            seen.clear()
            app._automated_title.configure.reset_mock()
            FakeSerial.instances = []
            FakeSerial.response = b""
            with patch.object(FakeSerial, "__init__", init), patch(
                "serial_port_app.serial.Serial", FakeSerial
            ), patch("serial_port_app.time.sleep"):
                app._identify_device_with_defs("COM4", vendor_id, {"devices": devices})

        run("9999", [mb607])
        self.assertEqual(seen, [])
        self.assertEqual(FakeSerial.instances, [])
        self.assertIsNone(app._automated_identifying)
        self.assertFalse(app._automated_title.configure.called)

        run(None, [mb607])
        self.assertEqual(seen, [])
        self.assertEqual(FakeSerial.instances, [])

        run("0x10C4:0xEA60", [mb607])
        self.assertEqual(
            [text.split(" at ")[-1] for text in seen],
            ["460,800", "115,200"],
        )
        for text in seen:
            self.assertTrue(text.startswith("Automated  Identifying Device "))
            self.assertIn("MUX Wiring MB607", text)
            self.assertIn("COM 4", text)
            self.assertFalse(text.startswith("Automated   Identifying"))
        self.assertIsNone(app._automated_identifying)
        shown = [
            call.kwargs.get("text")
            for call in app._automated_title.configure.call_args_list
        ]
        self.assertIn(
            "Automated  Identifying Device MUX Wiring MB607 on COM 4 at 460,800",
            shown,
        )
        self.assertEqual(shown[-1], "Automated   Scanning system Ports")

        any_device = {
            "manufacturer": "Any",
            "model": "Box",
            "controllers": [],
            "serial_parameters": {
                "baud_rates": [9600],
                "parity": "N",
                "stopbits": 1,
                "bytesize": 8,
            },
            "sequence": {
                "power_on": None,
                "hw_init": None,
                "identify": {
                    "steps": [{"send": "I\r", "pause_ms": 0}],
                    "pass": {"regex": "NOPE"},
                    "retries": 0,
                    "on_fail": "stop",
                },
                "power_off": None,
            },
        }
        run(None, [any_device])
        self.assertEqual(len(seen), 1)
        self.assertIn("Any Box", seen[0])
        self.assertIn("9,600", seen[0])

    def test_device_allowed_on_port_follows_controller_rule(self):
        app = _bare_app()
        app.port_data = [("Open", "COM3", "0x0403:0x6001", None, "FTDI", None)]
        self.assertTrue(app._device_allowed_on_port(_device_by_model("SIM7080"), "COM3"))
        self.assertFalse(app._device_allowed_on_port(_device_by_model("MB607"), "COM3"))
        self.assertFalse(app._device_allowed_on_port(_device_by_model("HMP4040"), "COM3"))
        self.assertTrue(app._device_allowed_on_port({"controllers": []}, "COM3"))
        self.assertTrue(app._device_allowed_on_port({}, "COM3"))
        app.port_data = [
            ("Available", "COM13", "0x0403:0xED72", None, "HAMEG HO720", None)
        ]
        self.assertTrue(app._device_allowed_on_port(_device_by_model("HMP4040"), "COM13"))
        self.assertTrue(app._device_allowed_on_port(_device_by_model("SIM7080"), "COM13"))
        self.assertFalse(app._device_allowed_on_port(_device_by_model("MB607"), "COM13"))
        app.port_data = [
            ("Available", "COM8", "0x067B:0x2303", None, "Prolific", None)
        ]
        self.assertTrue(app._device_allowed_on_port(_device_by_model("HMP4040"), "COM8"))
        self.assertTrue(app._device_allowed_on_port(_device_by_model("MB607"), "COM8"))
        self.assertFalse(app._device_allowed_on_port(_device_by_model("SIM7080"), "COM8"))

    def test_empty_regex_device_is_not_identified(self):
        FakeSerial.response = b"anything"
        label, baud = self._identify("COM5", "4592")
        self.assertIsNone(label)
        self.assertIsNone(baud)

    def test_open_failure_on_first_baud_tries_next_baud_in_the_list(self):
        FakeSerial.fail_baudrates = (460800,)
        FakeSerial.response = MB607_PROBE_REPLY.encode()
        label, baud = self._identify("COM5", "4292")
        self.assertEqual(label, "Revision 1.01")
        self.assertEqual(baud, 115200)

    def test_probe_open_port_uses_the_same_regex(self):
        app = _bare_app()
        device = _device_by_model("SIM7080")
        FakeSerial.response = b"SIMCOM_SIM7080"
        ser = FakeSerial("COM5")
        with patch("serial_port_app.time.sleep"):
            self.assertTrue(app._probe_open_port(ser, device))
        FakeSerial.response = b"nope"
        ser = FakeSerial("COM5")
        with patch("serial_port_app.time.sleep"):
            self.assertFalse(app._probe_open_port(ser, device))
        empty = _device_by_model("S-Woom32")
        self.assertFalse(app._probe_open_port(ser, empty))

    def test_old_format_does_not_identify_or_crash(self):
        old = {
            "devices": [
                {
                    "vendor_ids": ["4292"],
                    "manufacturer": "MUX Wiring",
                    "model": "MB607",
                    "serial_parameters": {
                        "baudrate": 115200,
                        "parity": "N",
                        "stopbits": 1,
                        "bytesize": 8,
                    },
                    "commands": {
                        "initialize": {"message": "\r\r", "pause": 1},
                        "identify": {"message": "I\r", "pause": 1},
                    },
                    "response": {
                        "regex": "RevPK(?P<revision>\\d+\\.\\d+ \\d{2}/\\d{2}/\\d{2})",
                        "device_column": "Revision {revision}",
                    },
                }
            ]
        }
        FakeSerial.response = b"RevPK1.23 01/15/24"
        label, baud = self._identify("COM5", "4292", definitions=old)
        self.assertIsNone(label)
        self.assertIsNone(baud)
        self.assertEqual(FakeSerial.instances, [])

    def test_identify_sleeps_pause_ms(self):
        """hw_init still sleeps its pause. Identify stops when the regex hits."""
        FakeSerial.response = b"SIMCOM_SIM7080"
        app = _bare_app()
        sim = _device_by_model("SIM7080")
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ) as slept:
            app._identify_device_with_defs(
                "COM5", "1027", {"devices": [sim]}
            )
        self.assertEqual([call.args[0] for call in slept.call_args_list], [0.25])

    def test_open_failure_logs_error_then_tries_next_baud(self):
        FakeSerial.fail_baudrates = (460800,)
        FakeSerial.response = MB607_PROBE_REPLY.encode()
        app = _bare_app()
        app._log_cont = MagicMock()
        mb607 = _device_by_model("MB607")
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            label, baud, device = app._identify_device_with_defs(
                "COM5", "4292", {"devices": [mb607]}
            )
        self.assertEqual(label, "Revision 1.01")
        self.assertEqual(baud, 115200)
        logs = _logged(app._log_cont)
        self.assertEqual(
            logs,
            [
                _device_line(mb607, 460800, "8N1", "4292", error="port busy"),
                _device_line(mb607, 115200, "8N1", "4292", matched=True),
            ],
        )


class ScanLogLayoutTests(FakeSerialTests):
    def _scan_app(self, port_data, definitions, comports):
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app.root = MagicMock()
        app.port_data = port_data
        app.device_definitions = definitions
        by_device = {port.device: port for port in comports}
        app._comports_by_device = MagicMock(return_value=(comports, by_device))
        return app

    def test_eric_sample_layout_on_one_port(self):
        sim = _device_by_model("SIM7080")
        mb607 = _device_by_model("MB607")
        port = MagicMock(device="COM8", vid=0x10C4, pid=0xEA60)
        app = self._scan_app(
            [("Available", "COM8", "0x10C4:0xEA60", None, "CP210x", None)],
            {"devices": [sim, mb607]},
            [port],
        )
        FakeSerial.responses_by_baud = {
            460800: b"",
            115200: MB607_PROBE_REPLY.encode(),
        }
        FakeSerial.response = b""
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._scan_devices_worker()
        self.assertEqual(
            _logged(app._log_cont),
            [
                "Port: COM8 (0x10C4/0xEA60)",
                "Device: SIMCom SIM7080 115200 8N1 (0x0403): "
                "Skipped, port ID doesn't match",
                _device_line(mb607, 460800, "8N1", "0x10C4:0xEA60", error=MB607_RESET_TIMEOUT),
                "Device: MUX Wiring MB607 115200 8N1 (0x10C4/0xEA60): Matched",
                DEVICE_SCAN_DONE,
            ],
        )
        app._log.assert_any_call(DEVICE_SCANNING)

    def test_ports_are_outer_loop_then_devices_json_then_baud_list(self):
        sim = _device_by_model("SIM7080")
        mb607 = _device_by_model("MB607")
        p8 = MagicMock(device="COM8", vid=0x10C4, pid=0xEA60)
        p3 = MagicMock(device="COM3", vid=0x0403, pid=0x6001)
        app = self._scan_app(
            [
                ("Available", "COM8", "0x10C4:0xEA60", None, "CP210x", None),
                ("Available", "COM3", "0x0403:0x6001", None, "FTDI", None),
            ],
            {"devices": [sim, mb607]},
            [p8, p3],
        )
        FakeSerial.response = b""
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._scan_devices_worker()
        logs = _logged(app._log_cont)
        port_at = [i for i, line in enumerate(logs) if line.startswith("Port:")]
        self.assertEqual(
            [logs[i] for i in port_at],
            [
                "Port: COM8 (0x10C4/0xEA60)",
                "Port: COM3 (0x0403/0x6001)",
            ],
        )
        com8 = [line for line in logs[port_at[0] : port_at[1]] if line.startswith("Device:")]
        com3 = [line for line in logs[port_at[1] :] if line.startswith("Device:")]
        self.assertEqual(
            com8,
            [
                "Device: SIMCom SIM7080 115200 8N1 (0x0403): "
                "Skipped, port ID doesn't match",
                _device_line(mb607, 460800, "8N1", "0x10C4:0xEA60", error=MB607_RESET_TIMEOUT),
                _device_line(mb607, 115200, "8N1", "0x10C4:0xEA60", error=MB607_RESET_TIMEOUT),
            ],
        )
        self.assertEqual(
            com3,
            [
                "Device: SIMCom SIM7080 115200 8N1 (0x0403): No response",
                "Device: MUX Wiring MB607 460800 8N1 (0x10C4/0xEA60): "
                "Skipped, port ID doesn't match",
            ],
        )
        self.assertEqual(sum(1 for line in com3 if "MB607" in line), 1)
        self.assertFalse(any("FOUND" in line or "Trying " in line for line in logs))

    def test_match_stops_further_bauds_but_still_logs_later_devices(self):
        first = _sequence_device(
            manufacturer="First",
            model="A",
            controllers=[{"vid": "0x10C4", "pid": "0xEA60"}],
            baud_rates=[460800, 115200],
            identify=_identify_step("A\r", "HELLO"),
        )
        second = _sequence_device(
            manufacturer="Second",
            model="B",
            controllers=[{"vid": "0x10C4", "pid": "0xEA60"}],
            baud_rates=[9600],
            identify=_identify_step("B\r", "WORLD"),
        )
        app = _bare_app()
        app._log_cont = MagicMock()
        FakeSerial.response = b"HELLO"
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            label, baud, device = app._identify_device_with_defs(
                "COM8",
                0x10C4,
                {"devices": [first, second]},
                0xEA60,
            )
        self.assertEqual(label, "A")
        self.assertEqual(baud, 460800)
        self.assertEqual(device["model"], "A")
        self.assertEqual(
            [inst.kwargs.get("baudrate") for inst in FakeSerial.instances],
            [460800, 9600],
        )
        logs = _logged(app._log_cont)
        self.assertEqual(
            logs,
            [
                "Device: First A 460800 8N1 (0x10C4/0xEA60): Matched",
                "Device: Second B 9600 8N1 (0x10C4/0xEA60): No match: 'HELLO'",
            ],
        )

    def test_in_use_port_gets_header_and_summary(self):
        sim = _device_by_model("SIM7080")
        p3 = MagicMock(device="COM3", vid=0x0403, pid=0x6001)
        p8 = MagicMock(device="COM8", vid=0x10C4, pid=0xEA60)
        app = self._scan_app(
            [
                ("In Use", "COM3", "0x0403:0x6001", None, "FTDI", None),
                ("Available", "COM8", "0x10C4:0xEA60", None, "CP210x", None),
            ],
            {"devices": [sim]},
            [p3, p8],
        )
        FakeSerial.response = b""
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._scan_devices_worker()
        logs = _logged(app._log_cont)
        self.assertEqual(logs[0], "Port: COM3 (0x0403/0x6001)")
        self.assertEqual(logs[1], "  skipped (In Use)")
        self.assertEqual(logs[2], "Port: COM8 (0x10C4/0xEA60)")
        self.assertTrue(logs[3].startswith("Device: SIMCom SIM7080"))
        self.assertEqual(logs[-1], DEVICE_SCAN_DONE)

    def test_no_usb_id_port_header_and_any_controller(self):
        empty = _sequence_device(
            manufacturer="Any",
            model="Box",
            controllers=[],
            baud_rates=[9600],
            identify=_identify_step("I\r", "HELLO"),
        )
        port = MagicMock(device="COM9", vid=None, pid=None)
        app = self._scan_app(
            [("Available", "COM9", "Unknown", None, "mystery", None)],
            {"devices": [empty]},
            [port],
        )
        FakeSerial.response = b"HELLO"
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._scan_devices_worker()
        logs = _logged(app._log_cont)
        self.assertEqual(logs[0], "Port: COM9 (no USB ID)")
        self.assertEqual(logs[1], "Device: Any Box 9600 8N1 (any): Matched")

    def test_open_port_gets_header_and_is_not_identified(self):
        sim = _device_by_model("SIM7080")
        mb607 = _device_by_model("MB607")
        open_row = (
            "Open",
            "COM8",
            "0x10C4:0xEA60",
            "Revision 1.01",
            "CP210x",
            115200,
        )
        p8 = MagicMock(device="COM8", vid=0x10C4, pid=0xEA60)
        app = self._scan_app(
            [open_row],
            {"devices": [sim, mb607]},
            [p8],
        )
        app._held_port = "COM8"
        app._identified_device_by_port = {"COM8": mb607}
        app._identify_device_with_defs = MagicMock(
            side_effect=AssertionError("Open port must not be identified")
        )
        FakeSerial.response = b"HELLO"
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._scan_devices_worker()
        logs = _logged(app._log_cont)
        self.assertEqual(logs[0], "Port: COM8 (0x10C4/0xEA60)")
        self.assertEqual(logs[1], f"  {SCAN_SKIPPED_OPEN}")
        self.assertEqual(logs[-1], DEVICE_SCAN_DONE)
        app._identify_device_with_defs.assert_not_called()
        self.assertEqual(app.port_data[0], open_row)


class OpenPortScanSkipTests(unittest.TestCase):
    """Open ports are never probed; each scan path logs Skipped, port is Open."""

    def _open_row(self):
        return (
            "Open",
            "COM8",
            "0x10C4:0xEA60",
            "Revision 1.01",
            "CP210x",
            115200,
        )

    def _open_app(self, *, comports=None):
        mb607 = _device_by_model("MB607")
        port = MagicMock(device="COM8", vid=0x10C4, pid=0xEA60)
        comports = comports if comports is not None else [port]
        by_device = {p.device: p for p in comports}
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app.root = MagicMock()
        app.root.after.side_effect = lambda _delay, fn: fn()
        app.port_data = [self._open_row()]
        app.known_ports = {p.device for p in comports}
        app.device_definitions = {"devices": [mb607]}
        app._held_port = "COM8"
        app._identified_device_by_port = {"COM8": mb607}
        app._port_bottom_status_by_port = {}
        app._comports_by_device = MagicMock(return_value=(comports, by_device))
        app._identify_device_with_defs = MagicMock(
            side_effect=AssertionError("Open port must not be identified")
        )
        app.is_port_available = MagicMock(
            side_effect=AssertionError("Open port must not be probed")
        )
        app.update_ports_from_data = MagicMock()
        app._refresh_settings_port_list = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        app._refresh_device_ui = MagicMock()
        app._finish_port_scan = MagicMock()
        app._finish_device_scan = MagicMock()
        app._finish_retest_scan = MagicMock()
        app._port_scan_lock = MagicMock()
        app._port_scan_lock.locked.return_value = False
        app._device_scan_lock = MagicMock()
        app._device_scan_lock.locked.return_value = False
        app._device_scan_after_port = False
        app._device_scan_running = False
        app.device_scan_var = _Flag(False)
        app.auto_port_scan_var = _Flag(False)
        app._devices_load_error = None
        app._serial_ports_error = None
        app._devices_info_error = None
        return app

    def test_scan_devices_worker_skips_open_and_does_not_identify(self):
        app = self._open_app()
        before = list(app.port_data)
        app._scan_devices_worker()
        app._identify_device_with_defs.assert_not_called()
        app.is_port_available.assert_not_called()
        self.assertEqual(app.port_data, before)
        logs = _logged(app._log_cont)
        self.assertEqual(logs[0], "Port: COM8 (0x10C4/0xEA60)")
        self.assertEqual(logs[1], f"  {SCAN_SKIPPED_OPEN}")

    def test_scan_ports_worker_skips_open_and_does_not_probe(self):
        app = self._open_app()
        app._port_scan_full = True
        before = list(app.port_data)
        identified = dict(app._identified_device_by_port)
        app._scan_ports_worker()
        app.is_port_available.assert_not_called()
        app._identify_device_with_defs.assert_not_called()
        self.assertEqual(app.port_data, before)
        self.assertEqual(app.port_data[0][0], "Open")
        self.assertEqual(app.port_data[0][3], "Revision 1.01")
        self.assertEqual(app._identified_device_by_port, identified)
        logs = _logged(app._log_cont)
        self.assertEqual(logs[0], "Port: COM8 (0x10C4/0xEA60)")
        self.assertEqual(logs[1], f"  {SCAN_SKIPPED_OPEN}")

    def test_retest_ports_worker_skips_open_and_does_not_identify(self):
        app = self._open_app()
        before = list(app.port_data)
        identified = dict(app._identified_device_by_port)
        app._retest_ports_worker()
        app._identify_device_with_defs.assert_not_called()
        app.is_port_available.assert_not_called()
        self.assertEqual(app.port_data, before)
        self.assertEqual(app.port_data[0][0], "Open")
        self.assertEqual(app.port_data[0][3], "Revision 1.01")
        self.assertEqual(app._identified_device_by_port, identified)
        logs = _logged(app._log_cont)
        self.assertEqual(logs[0], "Port: COM8 (0x10C4/0xEA60)")
        self.assertEqual(logs[1], f"  {SCAN_SKIPPED_OPEN}")
        self.assertFalse(any("held open" in line for line in logs))

    def test_unplugged_open_port_closes_cleanly(self):
        app = self._open_app()

        class Boom:
            def close(self):
                raise SerialException("device removed")

        app._open_serial = Boom()
        app._held_port = "COM8"
        app._ports_opened = {"COM8"}
        SerialPortApp._apply_port_scan_result(app, set(), [])
        self.assertIsNone(app._open_serial)
        self.assertIsNone(app._held_port)
        self.assertNotIn("COM8", app._ports_opened)
        app.update_ports_from_data.assert_called()
        app._log.assert_any_call("Closed COM8 (unplugged)")

    def test_scan_devices_identifies_available_but_not_open(self):
        app = self._open_app(
            comports=[
                MagicMock(device="COM8", vid=0x10C4, pid=0xEA60),
                MagicMock(device="COM3", vid=0x0403, pid=0x6001),
            ]
        )
        app.port_data = [
            self._open_row(),
            ("Available", "COM3", "0x0403:0x6001", None, "FTDI", None),
        ]
        app.known_ports = {"COM8", "COM3"}
        calls = []

        def identify(port, *args, **kwargs):
            calls.append(port)
            return None, None, None

        app._identify_device_with_defs = identify
        app._scan_devices_worker()
        self.assertEqual(calls, ["COM3"])
        logs = _logged(app._log_cont)
        self.assertIn(f"  {SCAN_SKIPPED_OPEN}", logs)
        self.assertEqual(app.port_data[0][0], "Open")
        self.assertEqual(app.port_data[0][3], "Revision 1.01")


class EmptyAutomatedListAppTests(unittest.TestCase):
    def _combo_store(self):
        store = {}
        combo = MagicMock()
        combo.__setitem__.side_effect = store.__setitem__
        combo.__getitem__.side_effect = store.__getitem__
        return combo, store

    def _empty_app(self):
        app = _bare_app()
        app.port_data = []
        app._held_port = None
        app.show_in_use_var = _Flag(False)
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = ""
        app.port_status_var = MagicMock()
        app.device_status_var = MagicMock()
        app.port_message_var = app.port_status_var
        app.device_message_var = app.device_status_var
        app._devices_load_error = None
        app._device_entries = [("device", {})]
        app._port_bottom_status_by_port = {}
        app._identified_device_by_port = {}
        return app

    def test_empty_refresh_blanks_dropdown_and_status(self):
        app = self._empty_app()
        combo, store = self._combo_store()
        app.settings_port_combo = combo
        app.settings_port_var.get.return_value = "No Ports Available"
        app._sync_port_selection_ui = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        SerialPortApp._refresh_settings_port_list(app)
        self.assertEqual(store.get("values"), [])
        app.settings_port_var.set.assert_called_with("")
        app.port_status_var.set.assert_called_with("No Ports available")

    def test_non_empty_refresh_keeps_ports_and_first_available(self):
        app = self._empty_app()
        combo, store = self._combo_store()
        app.settings_port_combo = combo
        app.port_data = [
            ("Available", "COM4", None, None, "d", None),
            ("In Use", "COM5", None, None, "d", None),
        ]
        app._sync_port_selection_ui = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        SerialPortApp._refresh_settings_port_list(app)
        self.assertEqual(store.get("values"), ["COM 4   d"])
        app.settings_port_var.set.assert_called_with("COM 4")
        self.assertNotIn("No Ports Available", store.get("values"))

    def test_in_use_filter_hiding_all_rows_is_empty(self):
        app = self._empty_app()
        combo, store = self._combo_store()
        app.settings_port_combo = combo
        app.port_data = [("In Use", "COM5", None, None, "d", None)]
        app.show_in_use_var = _Flag(False)
        app._sync_port_selection_ui = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        SerialPortApp._refresh_settings_port_list(app)
        self.assertEqual(store.get("values"), [])
        app.settings_port_var.set.assert_not_called()
        app.port_status_var.set.assert_called_with("No Ports available")

        app.show_in_use_var = _Flag(True)
        SerialPortApp._refresh_settings_port_list(app)
        self.assertEqual(store.get("values"), ["COM 5   d"])
        app.settings_port_var.set.assert_called_with("COM 5")

    def test_missing_selection_picks_the_first_visible_row(self):
        app = self._empty_app()
        combo, _store = self._combo_store()
        app.settings_port_combo = combo
        app.port_data = [
            ("Available", "COM10", None, None, "d", None),
            ("Identified", "COM4", None, "dev", "d", 115200),
        ]
        app.settings_port_var.get.return_value = "COM99"
        app._sync_port_selection_ui = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        SerialPortApp._refresh_settings_port_list(app)
        app.settings_port_var.set.assert_called_with("COM 4")

        app.settings_port_var.get.return_value = "COM10"
        app.settings_port_var.set.reset_mock()
        SerialPortApp._refresh_settings_port_list(app)
        app.settings_port_var.set.assert_called_with("COM 10")

    def test_show_status_empty_vs_non_empty(self):
        app = self._empty_app()
        SerialPortApp._show_bottom_port_status(app, "COM8")
        app.port_status_var.set.assert_called_with("No Ports available")
        app.port_data = [("Available", "COM8", None, None, "d", None)]
        SerialPortApp._show_bottom_port_status(app, "COM8")
        app.port_status_var.set.assert_called_with("COM 8")

    def test_held_port_missing_from_table_still_empty_final_state(self):
        app = self._empty_app()
        combo, store = self._combo_store()
        app.settings_port_combo = combo
        app._held_port = "COM4"
        app.settings_port_var.get.return_value = "COM4"
        app.port_data = []
        app._sync_port_selection_ui = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        SerialPortApp._refresh_settings_port_list(app)
        self.assertEqual(store.get("values"), [])
        app.settings_port_var.set.assert_called_with("")
        app.port_status_var.set.assert_called_with("No Ports available")

    def test_sync_disables_open_and_select_when_empty(self):
        app = self._empty_app()
        app.open_port_button = MagicMock()
        app.select_button = MagicMock()
        app.settings_port_combo = MagicMock()
        app.settings_baud_combo = MagicMock()
        app.settings_summary = MagicMock()
        app.settings_device_combo = MagicMock()
        app.identify_button = MagicMock()
        app.tree = None
        app._refresh_baud_dropdown = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        app._set_combo_enabled = MagicMock()
        app._set_button_enabled = MagicMock()
        app._highlight_tree_port = MagicMock()
        SerialPortApp._sync_port_selection_ui(app)
        open_calls = [
            call
            for call in app._set_button_enabled.call_args_list
            if call.args and call.args[0] is app.open_port_button
        ]
        select_calls = [
            call
            for call in app._set_button_enabled.call_args_list
            if call.args and call.args[0] is app.select_button
        ]
        self.assertTrue(open_calls)
        self.assertFalse(open_calls[-1].args[1])
        self.assertTrue(select_calls)
        self.assertFalse(select_calls[-1].args[1])

    def test_sync_reenables_open_and_select_when_ports_return(self):
        app = self._empty_app()
        app.port_data = [("Available", "COM4", None, None, "d", None)]
        app.settings_port_var.get.return_value = "COM4"
        app.open_port_button = MagicMock()
        app.select_button = MagicMock()
        app.settings_port_combo = MagicMock()
        app.settings_baud_combo = MagicMock()
        app.settings_summary = MagicMock()
        app.settings_device_combo = MagicMock()
        app.identify_button = MagicMock()
        app.tree = None
        app._refresh_baud_dropdown = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        app._set_combo_enabled = MagicMock()
        app._set_button_enabled = MagicMock()
        app._highlight_tree_port = MagicMock()
        SerialPortApp._sync_port_selection_ui(app)
        open_calls = [
            call
            for call in app._set_button_enabled.call_args_list
            if call.args and call.args[0] is app.open_port_button
        ]
        select_calls = [
            call
            for call in app._set_button_enabled.call_args_list
            if call.args and call.args[0] is app.select_button
        ]
        self.assertTrue(open_calls[-1].args[1])
        self.assertTrue(select_calls[-1].args[1])


class ManualPortDropdownWiringTests(unittest.TestCase):
    """FR-45: the Port combobox lists the driver label and still returns the OS port."""

    def _app(self, rows, serial_ports, current=""):
        app = _bare_app()
        app.serial_ports = serial_ports
        app.port_data = list(rows)
        app._held_port = None
        app.show_in_use_var = _Flag(False)
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = current
        app._manual_port_by_label = {}
        app._manual_port_hover = ""
        app._collapsing_port_field = False
        app._sync_port_selection_ui = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        app.port_status_var = MagicMock()
        app.device_status_var = MagicMock()
        combo, store = EmptyAutomatedListAppTests._combo_store(None)
        app.settings_port_combo = combo
        return app, store

    def test_identified_port_keeps_uart_label_and_maps_back(self):
        payload, error = load_serial_ports_file(str(ROOT / "data" / "serial_ports.json"))
        self.assertIsNone(error)
        app, store = self._app(
            [
                (
                    "Identified",
                    "COM5",
                    "0x0403:0x6001",
                    "MUX Wiring MB607",
                    "USB Serial Port",
                    115200,
                ),
                ("In Use", "COM7", None, None, "busy", None),
            ],
            payload,
        )
        SerialPortApp._refresh_settings_port_list(app)
        self.assertEqual(store.get("values"), ["COM 5   FTDI FT232R/RL/RQ"])
        self.assertNotIn("MB607", store["values"][0])
        self.assertNotIn("USB Serial", store["values"][0])
        app.settings_port_var.set.assert_called_with("COM 5")
        self.assertEqual(
            app._manual_port_by_label["COM 5   FTDI FT232R/RL/RQ"], "COM5"
        )
        app.settings_port_var.get.return_value = "COM 5   FTDI FT232R/RL/RQ"
        self.assertEqual(SerialPortApp._selected_port(app), "COM5")
        SerialPortApp._collapse_manual_port_field(app)
        app.settings_port_var.set.assert_called_with("COM 5")
        SerialPortApp._update_manual_port_hover(app, "COM5")
        self.assertEqual(app._manual_port_hover, "COM 5   FTDI FT232R/RL/RQ")
        self.assertEqual(
            SerialPortApp._port_combo_tooltip_text(app),
            "COM 5   FTDI FT232R/RL/RQ",
        )

        app.show_in_use_var = _Flag(True)
        app.settings_port_var.get.return_value = "COM5"
        SerialPortApp._refresh_settings_port_list(app)
        self.assertEqual(
            store.get("values"),
            ["COM 5   FTDI FT232R/RL/RQ", "COM 7   busy"],
        )
        self.assertNotIn("Unknown Port", store["values"][1])
        self.assertNotIn("MB607", store["values"][0])

    def test_no_vid_uses_description_not_unknown_port(self):
        payload, error = load_serial_ports_file(str(ROOT / "data" / "serial_ports.json"))
        self.assertIsNone(error)
        app, store = self._app(
            [
                ("Available", "COM2", None, None, "USB-SERIAL CH340", None),
                ("Available", "COM8", None, "Some Device", "", None),
            ],
            payload,
        )
        SerialPortApp._refresh_settings_port_list(app)
        self.assertEqual(
            store.get("values"),
            ["COM 2   USB-SERIAL CH340", "COM 8"],
        )
        joined = " ".join(store["values"])
        self.assertNotIn("Unknown Port", joined)
        self.assertNotIn("Some Device", joined)
        self.assertFalse(store["values"][1].endswith(" "))

    def test_no_driver_label_has_no_trailing_spaces(self):
        app, store = self._app(
            [("Available", "COM3", None, "MUX Wiring MB607", "", None)],
            {"serial_ports": []},
        )
        SerialPortApp._refresh_settings_port_list(app)
        self.assertEqual(store.get("values"), ["COM 3"])
        self.assertFalse(store["values"][0].endswith(" "))
        self.assertNotIn("   ", store["values"][0])
        self.assertNotIn("MB607", store["values"][0])
        SerialPortApp._update_manual_port_hover(app, "COM3")
        self.assertEqual(app._manual_port_hover, "")
        from serial_selector.tooltips import TOOLTIPS

        self.assertEqual(
            SerialPortApp._port_combo_tooltip_text(app),
            TOOLTIPS["port_dropdown"],
        )


def _standard_baud_labels():
    return [
        SerialPortApp.format_baud(baud) or str(baud)
        for baud in STANDARD_BAUD_RATES
    ]


class BaudDropdownTests(unittest.TestCase):
    def test_unknown_port_uses_standard_baud_labels(self):
        app = _bare_app()
        standard = _standard_baud_labels()
        self.assertEqual(app._baud_labels_for_device(None), standard)
        self.assertEqual(
            app._baud_labels_for_device(_device_by_model("SIM7080")),
            standard,
        )
        self.assertEqual(app._baud_labels_for_device(_device_by_model("MB607")), standard)
        self.assertEqual(standard[0], "300")
        self.assertNotIn("600", standard)
        self.assertIn("115,200", standard)
        self.assertIn("921,600", standard)

    def test_missing_devices_file_keeps_error_on_device_line(self):
        app = _bare_app()
        app._devices_load_error = "devices.json is missing — no known devices."
        app._device_entries = []
        app.port_message_var = MagicMock()
        app.device_message_var = MagicMock()
        app._set_message_lines(port_text="Port: None Available", device_text="Device:")
        app.device_message_var.set.assert_called_with(
            "devices.json is missing — no known devices."
        )


class DevicePickAndHandoffTests(unittest.TestCase):
    def test_picking_a_device_does_not_write_baud_settings_or_port_status(self):
        app = _bare_app()
        mb607 = _device_by_model("MB607")
        app._suppress_device_apply = False
        app._identify_fail_count = 2
        app._identify_fail_key = ("SIMCom", "SIM7080")
        app._selected_device_key = ("SIMCom", "SIM7080")
        app._identified_device_by_port = {}
        app._devices_load_error = None
        app._device_entries = [("MUX Wiring  MB607  460,800 Baud", mb607)]
        app.device_definitions = {"devices": [mb607]}
        app.serial_ports = {"serial_ports": []}
        app.devices_info = {"devices": []}
        app.port_data = [("Open", "COM3", "0x0403:0x6001", None, "FTDI", None)]
        app._port_bottom_status_by_port = {"COM3": "Opened"}
        app.settings_device_var = MagicMock()
        app.settings_device_var.get.return_value = "MUX Wiring  MB607  460,800 Baud"
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM3"
        app.settings_baud_var = MagicMock()
        app.settings_parity_var = MagicMock()
        app.settings_data_var = MagicMock()
        app.settings_stop_var = MagicMock()
        app.settings_flow_var = MagicMock()
        app.port_status_var = MagicMock()
        app.device_status_var = MagicMock()
        app.port_message_var = app.port_status_var
        app.device_message_var = app.device_status_var
        app._refresh_baud_dropdown = MagicMock()
        app._mark_port_status_unknown = MagicMock()
        app._refresh_settings_summary = MagicMock()

        app._apply_selected_device_preferences()

        app.settings_baud_var.set.assert_not_called()
        app.settings_parity_var.set.assert_not_called()
        app.settings_data_var.set.assert_not_called()
        app.settings_stop_var.set.assert_not_called()
        app.settings_flow_var.set.assert_not_called()
        app._mark_port_status_unknown.assert_not_called()
        app._refresh_settings_summary.assert_not_called()
        app._refresh_baud_dropdown.assert_called_with(mb607, apply_default=False)
        self.assertEqual(app._identify_fail_count, 0)
        app.device_status_var.set.assert_called_with("Nothing Identified")

    def test_identified_refresh_sets_connected_device_label(self):
        app = _bare_app()
        mb607 = _device_by_model("MB607")
        app._devices_load_error = None
        app._device_entries = [("MUX Wiring  MB607  460,800 Baud", mb607)]
        app.device_definitions = {"devices": [mb607]}
        app.serial_ports = {"serial_ports": []}
        app.devices_info, error = load_devices_info_file(str(ROOT / "data" / "devices_info.json"))
        self.assertIsNone(error)
        app.port_data = [
            (
                "Identified",
                "COM3",
                "0x10C4:0xEA60",
                "Revision 1.23 01/15/24",
                "CP210x",
                460800,
            )
        ]
        app._identified_device_by_port = {"COM3": mb607}
        app._identify_fail_count = 0
        app._identify_fail_key = ("MUX Wiring", "MB607")
        app.settings_device_var = MagicMock()
        app.settings_device_var.get.return_value = "MUX Wiring  MB607  460,800 Baud"
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM3"
        app.port_status_var = MagicMock()
        app.device_status_var = MagicMock()
        app.port_message_var = app.port_status_var
        app.device_message_var = app.device_status_var

        column = app._driver_or_device_column(
            "Identified",
            "Revision 1.23 01/15/24",
            "CP210x",
            "0x10C4:0xEA60",
            mb607,
        )
        app._refresh_identified_device_message()
        app.device_status_var.set.assert_called_with(column)
        self.assertEqual(
            column, "MUX Wiring MB607 Body Control Module - Revision 1.23 01/15/24"
        )
        self.assertNotEqual(column, DEVICE_STATUS_UNIDENTIFIED)
        self.assertNotEqual(column, "Revision 1.23 01/15/24")

        app.settings_device_var.get.return_value = "SIMCom  SIM7080  115,200 Baud"
        app._device_entries = [
            ("MUX Wiring  MB607  460,800 Baud", mb607),
            ("SIMCom  SIM7080  115,200 Baud", _device_by_model("SIM7080")),
        ]
        app._refresh_identified_device_message()
        app.device_status_var.set.assert_called_with(DEVICE_STATUS_UNIDENTIFIED)

    def test_manual_open_keeps_identified_device_label(self):
        app = _bare_app()
        mb607 = _device_by_model("MB607")
        app.serial_ports = {"serial_ports": []}
        app.devices_info, error = load_devices_info_file(str(ROOT / "data" / "devices_info.json"))
        self.assertIsNone(error)
        app.port_data = [
            (
                "Identified",
                "COM8",
                "0x10C4:0xEA60",
                "Revision 1.01",
                "CP210x",
                115200,
            )
        ]
        app._identified_device_by_port = {"COM8": mb607}
        app._held_port = None
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM8"
        app._release_serial = MagicMock()
        app._reopen_held = MagicMock(return_value=True)
        app._serial_settings_from_ui = MagicMock(
            return_value={
                "baudrate": 115200,
                "bytesize": 8,
                "parity": "N",
                "stopbits": 1,
            }
        )
        app._format_settings_summary = MagicMock(return_value="8 - N - 1 - N")
        app._log = MagicMock()
        app.update_ports_from_data = MagicMock()
        app._sync_port_selection_ui = MagicMock()
        app._store_bottom_port_status = MagicMock()
        app._devices_load_error = None
        app._device_entries = [("MUX Wiring  MB607  460,800 Baud", mb607)]
        app.settings_device_var = MagicMock()
        app.settings_device_var.get.return_value = "MUX Wiring  MB607  460,800 Baud"
        app.device_status_var = MagicMock()
        app.port_status_var = MagicMock()
        app.device_message_var = app.device_status_var
        app.port_message_var = app.port_status_var

        SerialPortApp._on_open_port(app)

        row = app._port_row("COM8")
        self.assertEqual(row[0], "Open")
        self.assertEqual(row[3], "Revision 1.01")
        self.assertEqual(row[5], 115200)
        self.assertIs(app._identified_device_by_port["COM8"], mb607)
        connected = app._driver_or_device_column(
            "Open",
            row[3],
            "CP210x",
            "0x10C4:0xEA60",
            mb607,
        )
        self.assertEqual(
            connected,
            "MUX Wiring MB607 Body Control Module - Revision 1.01",
        )
        self.assertNotEqual(connected, "Revision 1.01")
        app._refresh_identified_device_message()
        app.device_status_var.set.assert_called_with(connected)

    def test_port_status_click_identify_open_and_fail_text(self):
        app = _bare_app()
        app._devices_load_error = None
        app._device_entries = [("MUX Wiring  MB607  460,800 Baud", _device_by_model("MB607"))]
        app._port_bottom_status_by_port = {}
        app.port_status_var = MagicMock()
        app.device_status_var = MagicMock()
        app.port_message_var = app.port_status_var
        app.device_message_var = app.device_status_var

        app._store_bottom_port_status("COM8")
        app.port_status_var.set.assert_called_with("COM 8")
        self.assertEqual(bottom_port_status_text("COM8", "selected"), "COM 8")

        app._store_bottom_port_status(
            "COM8",
            "identified",
            baud=115200,
            data_bits=8,
            parity="N",
            stop_bits=1,
        )
        app.port_status_var.set.assert_called_with("COM 8   115,200   8 - N - 1 - N")
        app._show_bottom_port_status("COM8")
        app.port_status_var.set.assert_called_with("COM 8   115,200   8 - N - 1 - N")

        app._store_bottom_port_status(
            "COM8",
            "opened",
            baud=460800,
            data_bits=8,
            parity="N",
            stop_bits=1,
        )
        app.port_status_var.set.assert_called_with("COM 8   460,800   8 - N - 1 - N")

        app._store_bottom_port_status("COM8", "failed")
        app.port_status_var.set.assert_called_with("COM 8 - Failed to open")

        app._store_bottom_port_status("COM256", "failed")
        app.port_status_var.set.assert_called_with("COM 256 - Failed to open")
        self.assertIn("COM 256 - Failed to open", port_status_size_samples())

    def test_manual_device_pick_does_not_apply_port_settings(self):
        app = _bare_app()
        mb607 = _device_by_model("MB607")
        app._suppress_device_apply = False
        app._identify_fail_count = 0
        app._identify_fail_key = None
        app._selected_device_key = None
        app._identified_device_by_port = {}
        app._devices_load_error = None
        app._device_entries = [("MUX Wiring  MB607  460,800 Baud", mb607)]
        app.settings_device_var = MagicMock()
        app.settings_device_var.get.return_value = "MUX Wiring  MB607  460,800 Baud"
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM3"
        app.settings_baud_var = MagicMock()
        app.settings_parity_var = MagicMock()
        app.settings_data_var = MagicMock()
        app.settings_stop_var = MagicMock()
        app.settings_flow_var = MagicMock()
        app.port_status_var = MagicMock()
        app.device_status_var = MagicMock()
        app.port_message_var = app.port_status_var
        app.device_message_var = app.device_status_var
        app._refresh_baud_dropdown = MagicMock()
        app._apply_device_serial_settings = MagicMock()
        app._refresh_identified_device_message = MagicMock()

        app._apply_selected_device_preferences(mode=MODE_MANUAL)

        app._refresh_baud_dropdown.assert_called_with(mb607, apply_default=False)
        app._apply_device_serial_settings.assert_not_called()
        app.settings_baud_var.set.assert_not_called()
        app.settings_parity_var.set.assert_not_called()
        app.settings_data_var.set.assert_not_called()
        app.settings_stop_var.set.assert_not_called()
        app.settings_flow_var.set.assert_not_called()

    def test_automatic_device_pick_applies_baud_and_settings(self):
        app = _bare_app()
        mb607 = _device_by_model("MB607")
        app._suppress_device_apply = False
        app._identify_fail_count = 0
        app._identify_fail_key = None
        app._selected_device_key = None
        app._identified_device_by_port = {}
        app._devices_load_error = None
        app._device_entries = [("MUX Wiring  MB607  460,800 Baud", mb607)]
        app.settings_device_var = MagicMock()
        app.settings_device_var.get.return_value = "MUX Wiring  MB607  460,800 Baud"
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM3"
        app.settings_baud_var = MagicMock()
        app.settings_parity_var = MagicMock()
        app.settings_data_var = MagicMock()
        app.settings_stop_var = MagicMock()
        app.settings_flow_var = MagicMock()
        app.settings_summary_var = MagicMock()
        app.port_status_var = MagicMock()
        app.device_status_var = MagicMock()
        app.port_message_var = app.port_status_var
        app.device_message_var = app.device_status_var
        app._refresh_baud_dropdown = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        app.settings_summary = None

        app._apply_selected_device_preferences(mode=MODE_AUTOMATIC)

        app._refresh_baud_dropdown.assert_called_with(mb607, apply_default=True)
        app.settings_data_var.set.assert_called_with("8")
        app.settings_stop_var.set.assert_called_with("1")
        app.settings_parity_var.set.assert_called_with("None")
        app.settings_flow_var.set.assert_called_with("None")
        app.settings_summary_var.set.assert_called()

    def test_select_payload_with_and_without_catalog_matches(self):
        app = _bare_app()
        mb607 = _device_by_model("MB607")
        app.serial_ports, uart_error = load_serial_ports_file(str(ROOT / "data" / "serial_ports.json"))
        app.devices_info, info_error = load_devices_info_file(str(ROOT / "data" / "devices_info.json"))
        self.assertIsNone(uart_error)
        self.assertIsNone(info_error)
        app.device_definitions = {"devices": [mb607]}
        app._device_entries = [("MUX Wiring  MB607  460,800 Baud", mb607)]
        app._identified_device_by_port = {"COM3": mb607}
        app._identify_fail_count = 0
        app._identify_fail_key = ("MUX Wiring", "MB607")
        app._matched_port_hardware = None
        app._matched_device_attributes = None
        app._matched_device_column = "Revision 1.0 01/01/26"
        app.port_data = [
            ("Identified", "COM3", "0x0403:0x6001", "Revision 1.0 01/01/26", "FTDI", 115200)
        ]
        app._port_bottom_status_by_port = {"COM3": "Opened"}
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM3"
        app.settings_device_var = MagicMock()
        app.settings_device_var.get.return_value = "MUX Wiring  MB607  460,800 Baud"
        app.settings_baud_var = MagicMock()
        app.settings_baud_var.get.return_value = "115,200"
        app.settings_summary_var = MagicMock()
        app.settings_summary_var.get.return_value = "8 - N - 1 - N"
        app.settings_data_var = MagicMock()
        app.settings_data_var.get.return_value = "8"
        app.settings_stop_var = MagicMock()
        app.settings_stop_var.get.return_value = "1"
        app.settings_parity_var = MagicMock()
        app.settings_parity_var.get.return_value = "None"
        app.settings_flow_var = MagicMock()
        app.settings_flow_var.get.return_value = "None"
        app.device_status_var = MagicMock()
        app.device_status_var.get.return_value = "Identified"

        payload = app._select_handoff_payload()
        self.assertEqual(list(payload), ["port_settings", "device_identified"])
        settings = payload["port_settings"]
        self.assertEqual(
            list(settings),
            ["port", "baud", "data_bits", "stop_bits", "parity", "flow_control"],
        )
        self.assertEqual(settings["port"], "COM3")
        app.settings_port_var.get.return_value = "COM 3"
        self.assertEqual(
            app._select_handoff_payload()["port_settings"]["port"], "COM3"
        )
        self.assertEqual(SerialPortApp._selected_port(app), "COM3")
        self.assertEqual(settings["baud"], 115200)
        self.assertEqual(settings["data_bits"], 8)
        self.assertEqual(settings["stop_bits"], 1)
        self.assertEqual(settings["parity"], "None")
        self.assertEqual(settings["flow_control"], "None")
        self.assertEqual(
            payload["device_identified"],
            {
                "manufacturer": "MUX Wiring",
                "model": "MB607",
                "short_description": "Body Control Module",
            },
        )
        for dropped in (
            "result",
            "device",
            "settings",
            "port_status",
            "device_status",
            "port_hardware",
            "device_attributes",
        ):
            self.assertNotIn(dropped, payload)
        self.assertNotIn("type", payload["device_identified"])
        self.assertNotIn("long_description", payload["device_identified"])
        self.assertNotIn("device_column", payload["device_identified"])

        app._identified_device_by_port = {}
        unidentified = app._select_handoff_payload()
        self.assertEqual(unidentified["port_settings"]["port"], "COM3")
        self.assertEqual(unidentified["port_settings"]["baud"], 115200)
        self.assertEqual(
            unidentified["device_identified"],
            {
                "manufacturer": None,
                "model": None,
                "short_description": None,
            },
        )
        self.assertNotIn("Null", json.dumps(unidentified))

        app.settings_port_var.get.return_value = ""
        app.port_data = []
        empty = app._select_handoff_payload()
        self.assertIsNone(empty["port_settings"]["port"])
        self.assertEqual(empty["port_settings"]["baud"], 115200)
        self.assertEqual(
            empty["device_identified"],
            {
                "manufacturer": None,
                "model": None,
                "short_description": None,
            },
        )

    def test_exit_payload_is_both_groups_null(self):
        payload = exit_handoff_payload()
        self.assertEqual(
            payload,
            {
                "port_settings": {
                    "port": None,
                    "baud": None,
                    "data_bits": None,
                    "stop_bits": None,
                    "parity": None,
                    "flow_control": None,
                },
                "device_identified": {
                    "manufacturer": None,
                    "model": None,
                    "short_description": None,
                },
            },
        )
        text = json.dumps(payload, indent=2)
        self.assertNotIn('"result"', text)
        self.assertNotIn("Null", text)
        self.assertIn("\n  ", text)

    def test_status_fields_size_from_label_reqwidth(self):
        app = _bare_app()

        def make_value():
            wrap = MagicMock()
            wrap.cget.side_effect = lambda key: 1 if key == "highlightthickness" else 0
            label = MagicMock()
            label.master = wrap
            return wrap, label

        device_wrap, device_label = make_value()
        port_wrap, port_label = make_value()
        app.device_status_entry = device_label
        app.port_status_entry = port_label
        app._bottom_bar = None
        app._status_label_reqwidth = lambda widget, samples: (
            100 if widget is device_label else 80
        )

        app._size_status_fields()

        device_w = grid_ceil_px(100 + 2, UI_PAD)
        port_w = grid_ceil_px(80 + 2, UI_PAD)
        device_wrap.configure.assert_called_with(width=device_w, height=UI_CONTROL_H)
        port_wrap.configure.assert_called_with(width=port_w, height=UI_CONTROL_H)
        self.assertGreaterEqual(device_w, 100)
        self.assertGreaterEqual(port_w, 80)
        self.assertEqual(device_w % UI_PAD, 0)

    def test_unknown_port_without_device_uses_standard_baud_dropdown(self):
        app = _bare_app()
        labels = app._baud_labels_for_device(None, uart_ic=None)
        expected = _standard_baud_labels()
        self.assertEqual(labels, expected)
        self.assertNotIn("600", labels)

    def test_known_chip_baud_list_is_used_even_when_a_device_is_selected(self):
        app = _bare_app()
        device = _device_by_model("MB607")
        chip = {"serial_parameters": {"baud_rates": [9600, 115200, 460800]}}
        self.assertEqual(
            app._baud_labels_for_device(device, uart_ic=chip),
            ["9,600", "115,200", "460,800"],
        )
        self.assertEqual(
            app._baud_labels_for_device(None, uart_ic=chip),
            ["9,600", "115,200", "460,800"],
        )
        self.assertEqual(
            app._baud_labels_for_device(device, uart_ic=None),
            _standard_baud_labels(),
        )

    def test_refresh_preselects_device_baud_when_it_is_in_the_chip_list(self):
        app = _bare_app()
        device = _device_by_model("MB607")
        combo = {}
        baud_var = MagicMock()
        app.settings_baud_combo = combo
        app.settings_baud_var = baud_var
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM3"
        app.port_data = [
            ("Available", "COM3", "0x0403:0x6001", None, "FTDI", None)
        ]
        app.serial_ports, error = load_serial_ports_file(str(ROOT / "data" / "serial_ports.json"))
        self.assertIsNone(error)
        app._log = MagicMock()

        app._refresh_baud_dropdown(device, apply_default=True)

        expected = _standard_baud_labels()
        self.assertEqual(combo["values"], expected)
        baud_var.set.assert_called_with("460,800")
        app._log.assert_not_called()

    def test_refresh_keeps_chip_list_and_logs_when_device_baud_is_missing(self):
        app = _bare_app()
        device = {
            "manufacturer": "Odd",
            "model": "Box",
            "serial_parameters": {"baud_rates": [50]},
        }
        combo = {}
        baud_var = MagicMock()
        app.settings_baud_combo = combo
        app.settings_baud_var = baud_var
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM99"
        app.port_data = [
            ("Available", "COM99", "0x1234:0x5678", None, "unknown chip", None)
        ]
        app.serial_ports, error = load_serial_ports_file(str(ROOT / "data" / "serial_ports.json"))
        self.assertIsNone(error)
        app._log = MagicMock()

        app._refresh_baud_dropdown(device, apply_default=True)

        self.assertEqual(combo["values"], _standard_baud_labels())
        baud_var.set.assert_not_called()
        app._log.assert_called()
        self.assertIn("50", app._log.call_args[0][0])
        self.assertIn("leaving Baud unchanged", app._log.call_args[0][0])

    def test_unknown_port_without_identified_device_uses_slide_settings(self):
        app = _bare_app()
        app.port_data = [
            ("Available", "COM99", "0x1234:0x5678", None, "unknown chip", None)
        ]
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM99"
        app._identified_device_by_port = {}
        app.serial_ports, _error = load_serial_ports_file(str(ROOT / "data" / "serial_ports.json"))
        app.devices_info = {"devices": []}
        expected = {
            "data_bits": DATA_BITS_CHOICES,
            "stop_bits": STOP_BITS_CHOICES,
            "parity": PARITY_CHOICES,
            "flow_control": FLOW_CHOICES,
        }
        self.assertEqual(app._settings_choices_for_current_port(), expected)
        # Known chip, still unidentified: catalog lists must not replace the slide.
        app.port_data = [
            ("Available", "COM3", "0x0403:0x6001", None, "FTDI", None)
        ]
        app.settings_port_var.get.return_value = "COM3"
        self.assertEqual(app._settings_choices_for_current_port(), expected)

    def test_identified_device_settings_lists_win_on_unknown_port(self):
        app = _bare_app()
        device = {
            "manufacturer": "MUX Wiring",
            "model": "MB607",
            "serial_parameters": {
                "data_bits": [8],
                "stop_bits": [1],
                "parity": ["None"],
                "flow_control": ["None", "XON/XOFF"],
            },
        }
        app.port_data = [
            ("Identified", "COM99", "0x1234:0x5678", "MB607", "unknown chip", None)
        ]
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM99"
        app._identified_device_by_port = {"COM99": device}
        app.serial_ports, _error = load_serial_ports_file(str(ROOT / "data" / "serial_ports.json"))
        app.devices_info = {"devices": []}
        # A one-entry field is the value in use, not the menu. Parity stored
        # as only None must not be the whole dropdown. A two-entry flow list
        # is a real allowed set and stays.
        choices = app._settings_choices_for_current_port()
        self.assertEqual(choices["data_bits"], DATA_BITS_CHOICES)
        self.assertEqual(choices["stop_bits"], STOP_BITS_CHOICES)
        self.assertEqual(choices["parity"], PARITY_CHOICES)
        self.assertEqual(choices["flow_control"], ("None", "xOff/xOn"))
        self.assertNotEqual(list(choices["parity"]), ["None"])


def _header_app(*, in_use=False, scan_ports=False, scan_devices=False):
    app = _bare_app()
    app._suppress_auto_toggle = False
    app.show_in_use_var = _Flag(in_use)
    app.auto_port_scan_var = _Flag(scan_ports)
    app.device_scan_var = _Flag(scan_devices)
    app._log = MagicMock()
    app.update_ports_from_data = MagicMock()
    app._refresh_settings_port_list = MagicMock()
    app.start_auto_port_scan = MagicMock()
    app._cancel_auto_port_scan = MagicMock()
    app._cancel_auto_device_scan = MagicMock()
    app.scan_ports = MagicMock()
    app.retest_available_ports = MagicMock()
    app.root = MagicMock()
    app._auto_port_after_id = None
    app._auto_device_after_id = None
    app._device_scan_after_port = False
    app._port_scan_running = False
    app._device_scan_running = False
    return app


class InUseFilterAndHeaderButtonTests(unittest.TestCase):
    def test_toggle_in_use_only_refreshes_view(self):
        app = _header_app(in_use=True, scan_ports=False)
        SerialPortApp.toggle_ports_in_use(app)
        app.update_ports_from_data.assert_called_once()
        app._refresh_settings_port_list.assert_called_once()
        app.start_auto_port_scan.assert_not_called()
        app._cancel_auto_port_scan.assert_not_called()
        app.scan_ports.assert_not_called()

    def test_unchecking_in_use_does_not_stop_scan_ports_loop(self):
        app = _header_app(in_use=False, scan_ports=True)
        SerialPortApp.toggle_ports_in_use(app)
        app.start_auto_port_scan.assert_not_called()
        app._cancel_auto_port_scan.assert_not_called()

    def test_toggle_auto_port_scan_off_stops_even_if_in_use_checked(self):
        app = _header_app(in_use=True, scan_ports=False)
        SerialPortApp.toggle_auto_port_scan(app)
        app.start_auto_port_scan.assert_not_called()
        app._cancel_auto_port_scan.assert_called_once()

    def test_toggle_auto_port_scan_on_starts_loop(self):
        app = _header_app(in_use=False, scan_ports=True)
        SerialPortApp.toggle_auto_port_scan(app)
        app.start_auto_port_scan.assert_called_once()
        app._cancel_auto_port_scan.assert_not_called()

    def test_start_auto_port_scan_ignores_in_use_checkbox(self):
        app = _header_app(in_use=True, scan_ports=False)
        app._auto_port_after_id = "old"
        SerialPortApp.start_auto_port_scan(app)
        self.assertIsNone(app._auto_port_after_id)
        app.scan_ports.assert_not_called()
        app.root.after.assert_not_called()

    def test_start_auto_port_scan_runs_when_scan_ports_checked(self):
        app = _header_app(in_use=False, scan_ports=True)
        app.root.after.return_value = "after-id"
        SerialPortApp.start_auto_port_scan(app)
        app.scan_ports.assert_called_once_with(full=False)
        app.root.after.assert_called_once()
        self.assertEqual(app._auto_port_after_id, "after-id")

    def test_in_use_button_checks_in_use_and_stops_scan_ports(self):
        app = _header_app(in_use=False, scan_ports=True, scan_devices=True)
        SerialPortApp.on_in_use_button(app)
        self.assertTrue(app.show_in_use_var.get())
        self.assertFalse(app.auto_port_scan_var.get())
        self.assertFalse(app.device_scan_var.get())
        app._cancel_auto_port_scan.assert_called_once()
        app.update_ports_from_data.assert_called_once()
        app._refresh_settings_port_list.assert_called_once()
        app.scan_ports.assert_called_once_with(full=True)

    def test_scan_ports_button_leaves_in_use_and_does_one_shot_scan(self):
        app = _header_app(in_use=True, scan_ports=True, scan_devices=True)
        SerialPortApp.on_scan_ports_button(app)
        self.assertTrue(app.show_in_use_var.get())
        self.assertFalse(app.auto_port_scan_var.get())
        self.assertFalse(app.device_scan_var.get())
        app.scan_ports.assert_called_once_with(full=True)

    def test_scan_devices_button_leaves_in_use(self):
        app = _header_app(in_use=True, scan_ports=True, scan_devices=True)
        SerialPortApp.on_scan_devices_button(app)
        self.assertTrue(app.show_in_use_var.get())
        self.assertFalse(app.auto_port_scan_var.get())
        self.assertFalse(app.device_scan_var.get())
        app.retest_available_ports.assert_called_once()
        app.scan_ports.assert_not_called()


class AutoStatusRecheckWorkerTests(unittest.TestCase):
    """Fast auto scan rechecks Available/In Use at most every 5 seconds."""

    def _row(self, status, port, device=None, baud=None):
        return (status, port, "0x10C4:0xEA60", device, "CP210x", baud)

    def _port(self, device, description="CP210x"):
        return MagicMock(
            device=device, vid=0x10C4, pid=0xEA60, description=description
        )

    def _app(self, rows, comports=None, *, last_ms=None, auto=True, full=False, held=None):
        if comports is None:
            comports = [self._port(row[1]) for row in rows]
        by_device = {p.device: p for p in comports}
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app.root = MagicMock()
        app.root.after.side_effect = lambda _delay, fn: fn()
        app.port_data = [tuple(row) for row in rows]
        app.known_ports = {row[1] for row in rows}
        app._held_port = held
        app._identified_device_by_port = {}
        app._port_bottom_status_by_port = {}
        app._comports_by_device = MagicMock(return_value=(list(comports), by_device))
        app.is_port_available = MagicMock(return_value=True)
        app.update_ports_from_data = MagicMock()
        app._refresh_settings_port_list = MagicMock()
        app._finish_port_scan = MagicMock()
        app._port_scan_full = full
        app.auto_port_scan_var = _Flag(auto and not full)
        app._last_status_recheck_ms = last_ms
        app.device_scan_var = _Flag(False)
        app._device_scan_after_port = False
        app._device_scan_running = False
        return app

    def _run(self, app, now_s):
        with patch("serial_port_app.time.monotonic", return_value=now_s):
            app._scan_ports_worker()

    def _probed(self, app):
        return [call.args[0] for call in app.is_port_available.call_args_list]

    def test_status_recheck_interval_is_five_seconds(self):
        self.assertEqual(AUTO_STATUS_RECHECK_MS, 5000)
        self.assertEqual(AUTO_PORT_SCAN_MS, 1000)
        self.assertGreater(AUTO_STATUS_RECHECK_MS, AUTO_PORT_SCAN_MS)

    def test_fast_scan_does_not_probe_known_ports_before_five_seconds(self):
        row = self._row("Available", "COM3")
        app = self._app([row], last_ms=95_001)
        app.is_port_available.side_effect = AssertionError("probed too soon")
        self._run(app, 100.0)
        app.is_port_available.assert_not_called()
        app.update_ports_from_data.assert_not_called()
        app._finish_port_scan.assert_called()
        self.assertEqual(app.port_data, [row])
        self.assertEqual(app._last_status_recheck_ms, 95_001)
        self.assertFalse(any("->" in line for line in _logged(app._log)))

    def test_due_recheck_with_no_change_does_not_refresh_or_log(self):
        available = self._row("Available", "COM3")
        busy = self._row("In Use", "COM4")
        app = self._app([available, busy], last_ms=95_000)

        def probe(port):
            return port == "COM3"

        app.is_port_available.side_effect = probe
        self._run(app, 100.0)
        self.assertEqual(self._probed(app), ["COM3", "COM4"])
        app.update_ports_from_data.assert_not_called()
        self.assertFalse(any("->" in line for line in _logged(app._log)))
        self.assertEqual(app.port_data, [available, busy])
        self.assertEqual(app._last_status_recheck_ms, 100_000)

    def test_status_change_updates_count_filter_and_logs_once(self):
        rows = [
            self._row("Available", "COM3"),
            self._row("Identified", "COM5", device="MB607", baud=115200),
            self._row("Open", "COM8", device="Revision 1.01", baud=115200),
        ]
        app = self._app(rows, last_ms=95_000, held="COM8")
        app.is_port_available.return_value = False
        seen = {}

        def grab():
            seen["count"] = count_in_use_ports(app.port_data)
            seen["off"] = [row[1] for row in visible_tree_rows(app.port_data, False)]
            seen["on"] = [
                (row[0], row[1]) for row in visible_tree_rows(app.port_data, True)
            ]

        app.update_ports_from_data.side_effect = grab
        self._run(app, 100.0)
        self.assertEqual(self._probed(app), ["COM3"])
        self.assertEqual(
            [line for line in _logged(app._log) if "->" in line],
            ["COM3: Available -> In Use"],
        )
        self.assertNotIn(f"  {SCAN_SKIPPED_OPEN}", _logged(app._log_cont))
        self.assertEqual(seen["count"], 1)
        self.assertEqual(seen["off"], ["COM8", "COM5"])
        self.assertEqual(
            seen["on"],
            [("Open", "COM8"), ("Identified", "COM5"), ("In Use", "COM3")],
        )
        by_port = {row[1]: row for row in app.port_data}
        self.assertEqual(by_port["COM3"][0], "In Use")
        self.assertIsNone(by_port["COM3"][5])
        self.assertEqual(by_port["COM5"][0], "Identified")
        self.assertEqual(by_port["COM5"][3], "MB607")
        self.assertEqual(by_port["COM5"][5], 115200)
        self.assertEqual(by_port["COM8"][0], "Open")
        self.assertEqual(by_port["COM8"][3], "Revision 1.01")

    def test_in_use_port_becomes_available(self):
        app = self._app([self._row("In Use", "COM4")], last_ms=0)
        app.is_port_available.return_value = True
        self._run(app, 5.0)
        self.assertEqual(self._probed(app), ["COM4"])
        self.assertEqual(app.port_data[0][0], "Available")
        self.assertIn("COM4: In Use -> Available", _logged(app._log))
        self.assertEqual(count_in_use_ports(app.port_data), 0)
        shown = [row[1] for row in visible_tree_rows(app.port_data, False)]
        self.assertIn("COM4", shown)
        app.update_ports_from_data.assert_called_once()

    def test_new_port_before_interval_does_not_recheck_known_ports(self):
        known = self._row("Available", "COM3")
        app = self._app(
            [known],
            comports=[self._port("COM3"), self._port("COM4", "FTDI")],
            last_ms=100_000,
        )

        def probe(port):
            if port == "COM3":
                raise AssertionError("known port probed before interval")
            return False

        app.is_port_available.side_effect = probe
        self._run(app, 101.0)
        self.assertEqual(self._probed(app), ["COM4"])
        self.assertEqual(app.port_data[0], known)
        self.assertEqual(app.port_data[1][0], "In Use")
        self.assertEqual(app.port_data[1][1], "COM4")
        self.assertEqual(app._last_status_recheck_ms, 100_000)
        app.update_ports_from_data.assert_called_once()
        self.assertFalse(any("->" in line for line in _logged(app._log)))

    def test_due_recheck_runs_when_the_port_set_also_changes(self):
        app = self._app(
            [self._row("Available", "COM3")],
            comports=[self._port("COM3"), self._port("COM7")],
            last_ms=95_000,
        )
        app.is_port_available.side_effect = lambda port: port != "COM3"
        self._run(app, 100.0)
        self.assertEqual(self._probed(app), ["COM3", "COM7"])
        self.assertEqual(
            {row[1]: row[0] for row in app.port_data},
            {"COM3": "In Use", "COM7": "Available"},
        )
        self.assertIn("COM3: Available -> In Use", _logged(app._log))

    def test_held_port_is_not_probed_on_the_fast_recheck(self):
        row = self._row("Available", "COM3")
        app = self._app([row], last_ms=0, held="COM3")
        app.is_port_available.side_effect = AssertionError("held port probed")
        self._run(app, 10.0)
        app.is_port_available.assert_not_called()
        app.update_ports_from_data.assert_not_called()
        self.assertEqual(app.port_data[0], row)
        self.assertNotIn(SCAN_SKIPPED_OPEN, " ".join(_logged(app._log_cont)))

    def test_full_scan_arms_the_interval_and_still_skips_open(self):
        rows = [
            self._row("Open", "COM8", device="Revision 1.01", baud=115200),
            self._row("Available", "COM3"),
        ]
        app = self._app(rows, last_ms=None, auto=False, full=True, held="COM8")
        app.is_port_available.return_value = True
        self._run(app, 50.0)
        self.assertEqual(self._probed(app), ["COM3"])
        logs = _logged(app._log_cont)
        self.assertEqual(logs[0], "Port: COM8 (0x10C4/0xEA60)")
        self.assertEqual(logs[1], f"  {SCAN_SKIPPED_OPEN}")
        self.assertEqual(app._last_status_recheck_ms, 50_000)

        app.is_port_available.reset_mock()
        app._log_cont.reset_mock()
        app.update_ports_from_data.reset_mock()
        app._port_scan_full = False
        app.auto_port_scan_var.set(True)
        self._run(app, 51.0)
        app.is_port_available.assert_not_called()
        app.update_ports_from_data.assert_not_called()
        self.assertNotIn(f"  {SCAN_SKIPPED_OPEN}", _logged(app._log_cont))

        app.is_port_available.return_value = False
        self._run(app, 55.0)
        self.assertEqual(self._probed(app), ["COM3"])
        statuses = {row[1]: row[0] for row in app.port_data}
        self.assertEqual(statuses["COM8"], "Open")
        self.assertEqual(statuses["COM3"], "In Use")
        self.assertIn("COM3: Available -> In Use", _logged(app._log))

    def _watch_scanning_title(self, app):
        app._automated_scanning = True
        app._automated_identifying = None
        app._automated_scanning_port = None
        app._automated_title = MagicMock()
        shown = []

        def probe(port):
            shown.append(app._automated_scanning_port)
            return True

        app.is_port_available.side_effect = probe
        return shown

    def _title_texts(self, app):
        return [
            call.kwargs.get("text")
            for call in app._automated_title.configure.call_args_list
        ]

    def test_recheck_names_only_the_port_being_checked(self):
        rows = [
            self._row("Open", "COM8", device="Revision 1.01", baud=115200),
            self._row("Identified", "COM5", device="MB607", baud=115200),
            self._row("Available", "COM3"),
            self._row("In Use", "COM4"),
        ]
        app = self._app(rows, last_ms=0, held="COM8")
        shown = self._watch_scanning_title(app)
        self._run(app, 10.0)
        self.assertEqual(self._probed(app), ["COM3", "COM4"])
        self.assertEqual(
            shown,
            [
                "Automated   Scanning Port COM3",
                "Automated   Scanning Port COM4",
            ],
        )
        self.assertIsNone(app._automated_scanning_port)
        self.assertEqual(
            self._title_texts(app),
            [
                "Automated   Scanning Port COM3",
                AUTOMATED_SCANNING_LABEL,
                "Automated   Scanning Port COM4",
                AUTOMATED_SCANNING_LABEL,
            ],
        )

    def test_full_scan_and_new_port_name_the_port_being_checked(self):
        rows = [
            self._row("Open", "COM8", device="Revision 1.01", baud=115200),
            self._row("Identified", "COM5", device="MB607", baud=115200),
            self._row("Available", "COM3"),
        ]
        app = self._app(
            rows,
            comports=[
                self._port("COM8"),
                self._port("COM5"),
                self._port("COM3"),
                self._port("COM9"),
            ],
            last_ms=None,
            auto=False,
            full=True,
            held="COM8",
        )
        shown = self._watch_scanning_title(app)
        self._run(app, 50.0)
        self.assertEqual(self._probed(app), ["COM3", "COM9"])
        self.assertEqual(
            shown,
            [
                "Automated   Scanning Port COM3",
                "Automated   Scanning Port COM9",
            ],
        )
        self.assertNotIn("COM8", " ".join(shown))
        self.assertNotIn("COM5", " ".join(shown))
        self.assertIsNone(app._automated_scanning_port)
        self.assertEqual(self._title_texts(app)[-1], AUTOMATED_SCANNING_LABEL)

    def test_idle_fast_pass_does_not_name_a_port(self):
        app = self._app([self._row("Available", "COM3")], last_ms=95_001)
        self._watch_scanning_title(app)
        app.is_port_available.side_effect = AssertionError("probed too soon")
        self._run(app, 100.0)
        app.is_port_available.assert_not_called()
        self.assertIsNone(app._automated_scanning_port)
        app._automated_title.configure.assert_not_called()

    def test_port_label_clears_when_the_check_raises(self):
        app = self._app([self._row("Available", "COM3")], last_ms=0)
        self._watch_scanning_title(app)
        app.is_port_available.side_effect = RuntimeError("port open failed hard")
        self._run(app, 10.0)
        self.assertIsNone(app._automated_scanning_port)
        self.assertEqual(
            self._title_texts(app),
            [
                "Automated   Scanning Port COM3",
                AUTOMATED_SCANNING_LABEL,
            ],
        )


class ScanningPortLabelPriorityTests(unittest.TestCase):
    def test_identifying_label_beats_the_port_being_checked(self):
        app = _bare_app()
        app._automated_scanning = True
        app.auto_port_scan_var = _Flag(True)
        app.device_scan_var = _Flag(False)
        app._automated_identifying = None
        app._automated_scanning_port = None
        self.assertEqual(app._automated_label_text(), AUTOMATED_SCANNING_LABEL)

        port_label = automated_scanning_port_label("COM5")
        identifying = automated_identifying_label(
            {"manufacturer": "MUX Wiring", "model": "MB607"},
            "COM5",
            115200,
        )
        app._automated_scanning_port = port_label
        self.assertEqual(app._automated_label_text(), "Automated   Scanning Port COM5")
        app._automated_identifying = identifying
        self.assertEqual(
            app._automated_label_text(),
            "Automated  Identifying Device MUX Wiring MB607 on COM 5 at 115,200",
        )
        app._automated_identifying = None
        self.assertEqual(app._automated_label_text(), port_label)
        app._automated_scanning_port = None
        self.assertEqual(app._automated_label_text(), AUTOMATED_SCANNING_LABEL)
        app._automated_scanning = False
        app.auto_port_scan_var = _Flag(False)
        self.assertEqual(app._automated_label_text(), AUTOMATED_SCANS_OFF_LABEL)

    def test_scanning_port_label_is_published_on_the_ui_thread(self):
        app = _bare_app()
        app._automated_scanning = True
        app._automated_identifying = None
        app._automated_scanning_port = None
        app.auto_port_scan_var = _Flag(True)
        app.device_scan_var = _Flag(False)
        app._automated_title = MagicMock()
        app.root = MagicMock()
        queued = []
        app.root.after.side_effect = lambda delay, fn: queued.append((delay, fn))

        SerialPortApp._show_scanning_port(app, "COM5")
        app._automated_title.configure.assert_not_called()
        self.assertEqual(queued, [(0, queued[0][1])])
        queued[0][1]()
        app._automated_title.configure.assert_called_once_with(
            text="Automated   Scanning Port COM5"
        )

        identifying = automated_identifying_label(
            {"manufacturer": "MUX Wiring", "model": "MB607"},
            "COM5",
            9600,
        )
        app._automated_identifying = identifying
        queued.clear()
        app._automated_title.configure.reset_mock()
        SerialPortApp._publish_automated_label(app)
        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0][0], 0)
        app._automated_title.configure.assert_not_called()
        queued[0][1]()
        app._automated_title.configure.assert_called_once_with(text=identifying)
        self.assertEqual(app._automated_scanning_port, "Automated   Scanning Port COM5")


class StartupDeviceScanTests(unittest.TestCase):
    """One device scan after the first port scan, even if the box is off."""

    def _app(self):
        app = _bare_app()
        app._log = MagicMock()
        app.root = MagicMock()
        app._set_automated_scanning = MagicMock()
        app._port_scan_lock = MagicMock()
        app._port_scan_lock.locked.return_value = True
        app._port_scan_running = True
        app._device_scan_running = False
        app._device_scan_after_port = False
        app._startup_device_scan_pending = True
        app.device_scan_var = _Flag(False)
        app.auto_port_scan_var = _Flag(True)
        app.scan_available_ports = MagicMock()
        app.start_device_scan = MagicMock()
        app._auto_device_after_id = None
        return app

    def test_first_port_scan_runs_one_device_scan_without_the_box(self):
        app = self._app()
        SerialPortApp._finish_port_scan(app)
        app.scan_available_ports.assert_called_once_with()
        self.assertFalse(app.device_scan_var.get())
        app.start_device_scan.assert_not_called()
        app.root.after.assert_not_called()
        self.assertIsNone(app._auto_device_after_id)
        self.assertFalse(app._startup_device_scan_pending)
        SerialPortApp._finish_port_scan(app)
        app.scan_available_ports.assert_called_once_with()

    def test_box_already_on_does_not_scan_twice(self):
        app = self._app()
        app.device_scan_var = _Flag(True)
        app._device_scan_enabled = True
        app._device_scan_after_port = True
        SerialPortApp._finish_port_scan(app)
        app.scan_available_ports.assert_called_once_with()
        self.assertFalse(app._startup_device_scan_pending)
        self.assertFalse(app._device_scan_after_port)

    def test_running_auto_scan_consumes_the_one_shot(self):
        app = self._app()
        app.device_scan_var = _Flag(True)
        app._device_scan_enabled = True
        app._device_scan_running = True
        SerialPortApp._finish_port_scan(app)
        app.scan_available_ports.assert_not_called()
        self.assertFalse(app._startup_device_scan_pending)

    def test_manual_identify_in_progress_keeps_the_one_shot_for_later(self):
        app = self._app()
        app._device_scan_running = True
        SerialPortApp._finish_port_scan(app)
        app.scan_available_ports.assert_not_called()
        self.assertTrue(app._startup_device_scan_pending)
        app._device_scan_lock = MagicMock()
        app._device_scan_lock.locked.return_value = False
        SerialPortApp._finish_device_scan(app)
        app.scan_available_ports.assert_called_once_with()
        self.assertFalse(app.device_scan_var.get())
        self.assertFalse(app._startup_device_scan_pending)

    def test_start_initial_scan_arms_the_one_shot(self):
        app = _bare_app()
        app._log = MagicMock()
        app._startup_device_scan_pending = False
        app.scan_ports = MagicMock()
        app.auto_port_scan_var = _Flag(False)
        SerialPortApp.start_initial_scan(app)
        self.assertTrue(app._startup_device_scan_pending)
        app.scan_ports.assert_called_once_with(full=True)

    def test_retest_does_not_also_run_the_startup_scan(self):
        app = _bare_app()
        app._startup_device_scan_pending = True
        app._device_scan_after_port = True
        app._finish_port_scan = MagicMock()
        app._finish_device_scan = MagicMock()
        SerialPortApp._finish_retest_scan(app)
        self.assertFalse(app._startup_device_scan_pending)
        self.assertFalse(app._device_scan_after_port)
        app._finish_port_scan.assert_called_once_with()


class NewPortIdentifyPriorityTests(unittest.TestCase):
    """While Scan Devices is on, a new port is identified before the rest."""

    def _port(self, name, description="FTDI"):
        return MagicMock(device=name, vid=0x0403, pid=0x6001, description=description)

    def _row(self, name, status="Available"):
        return (status, name, "0x0403:0x6001", None, "FTDI", None)

    def _app(self, rows, comports):
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app.root = MagicMock()
        app.root.after.side_effect = lambda _delay, fn, *args: fn(*args)
        app.port_data = [tuple(row) for row in rows]
        app.known_ports = {row[1] for row in rows}
        app.device_definitions = {"devices": []}
        app._identified_device_by_port = {}
        app._port_bottom_status_by_port = {}
        app._held_port = None
        app._pending_priority_ports = []
        app._device_scan_enabled = False
        app.device_scan_var = _Flag(False)
        app.update_ports_from_data = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        app._show_bottom_port_status = MagicMock()
        app._release_serial = MagicMock()
        app._device_scan_running = True
        app._device_scan_lock = MagicMock()
        app._device_scan_lock.locked.return_value = False
        by_device = {port.device: port for port in comports}
        app._comports_by_device = MagicMock(return_value=(list(comports), by_device))
        app.is_port_available = MagicMock(return_value=True)
        return app

    def test_new_port_is_probed_before_ports_still_waiting(self):
        p3, p4, p9 = self._port("COM3"), self._port("COM4"), self._port("COM9", "new")
        calls = {"n": 0}

        def comports():
            calls["n"] += 1
            ports = [p3, p4, p9] if calls["n"] > 1 else [p3, p4]
            return ports, {port.device: port for port in ports}

        app = self._app([self._row("COM3"), self._row("COM4")], [p3, p4])
        app._comports_by_device = MagicMock(side_effect=comports)
        app._device_scan_enabled = True
        app.device_scan_var = _Flag(True)
        order = []
        pinged = []

        def ping(port, _vid, _pid, _defs, status, _baud):
            pinged.append((port, status))
            return None

        def identify(port, *_args, **_kwargs):
            order.append(port)
            return ("Box", 9600, {"manufacturer": "X", "model": "Y"})

        app._ping_if_already_identified = ping
        app._identify_device_with_defs = identify
        app._scan_devices_worker()
        self.assertEqual(order, ["COM3", "COM9", "COM4"])
        self.assertIn(("COM9", "Available"), pinged)
        added = next(row for row in app.port_data if row[1] == "COM9")
        self.assertEqual(added[0], "Identified")
        self.assertEqual(added[3], "Box")
        app._release_serial.assert_not_called()

    def test_result_is_shown_before_the_next_port_is_probed(self):
        p3, p4 = self._port("COM3"), self._port("COM4")
        app = self._app(
            [
                ("Identified", "COM3", "0x0403:0x6001", "Old", "FTDI", 9600),
                self._row("COM4"),
            ],
            [p3, p4],
        )
        seen = {}

        def identify(port, *_args, **_kwargs):
            if port == "COM4":
                seen["com3"] = app.port_data[0][0]
            return None, None, None

        app._identify_device_with_defs = identify
        app._scan_devices_worker()
        self.assertEqual(seen["com3"], "Available")
        self.assertEqual(app.port_data[0][0], "Available")
        self.assertIsNone(app.port_data[0][3])

    def test_checkbox_off_does_not_pull_a_new_port_ahead(self):
        p3, p4, p9 = self._port("COM3"), self._port("COM4"), self._port("COM9")
        calls = {"n": 0}

        def comports():
            calls["n"] += 1
            ports = [p3, p4, p9] if calls["n"] > 1 else [p3, p4]
            return ports, {port.device: port for port in ports}

        app = self._app([self._row("COM3"), self._row("COM4")], [p3, p4])
        app._comports_by_device = MagicMock(side_effect=comports)
        order = []
        app._identify_device_with_defs = (
            lambda port, *_a, **_k: order.append(port) or (None, None, None)
        )
        app._scan_devices_worker()
        self.assertEqual(order, ["COM3", "COM4"])
        self.assertEqual(calls["n"], 1)
        app.is_port_available.assert_not_called()

    def test_new_in_use_port_is_not_identified(self):
        p3, p9 = self._port("COM3"), self._port("COM9")
        calls = {"n": 0}

        def comports():
            calls["n"] += 1
            ports = [p3, p9] if calls["n"] > 1 else [p3]
            return ports, {port.device: port for port in ports}

        app = self._app([self._row("COM3")], [p3])
        app._comports_by_device = MagicMock(side_effect=comports)
        app._device_scan_enabled = True
        app.is_port_available = MagicMock(return_value=False)
        order = []
        app._identify_device_with_defs = (
            lambda port, *_a, **_k: order.append(port) or (None, None, None)
        )
        app._scan_devices_worker()
        self.assertEqual(order, ["COM3"])
        self.assertEqual(app.port_data[-1][0], "In Use")
        self.assertEqual(app.port_data[-1][1], "COM9")
        self.assertIn("  skipped (In Use)", _logged(app._log_cont))

    def test_new_open_port_is_not_opened_or_identified(self):
        p3, p8 = self._port("COM3"), self._port("COM8")
        calls = {"n": 0}

        def comports():
            calls["n"] += 1
            ports = [p3, p8] if calls["n"] > 1 else [p3]
            return ports, {port.device: port for port in ports}

        app = self._app([self._row("COM3")], [p3])
        app._comports_by_device = MagicMock(side_effect=comports)
        app._device_scan_enabled = True
        app._held_port = "COM8"

        def available(port):
            if port == "COM8":
                raise AssertionError("Open port must not be probed")
            return True

        app.is_port_available = available
        order = []
        app._identify_device_with_defs = (
            lambda port, *_a, **_k: order.append(port) or (None, None, None)
        )
        app._scan_devices_worker()
        self.assertEqual(order, ["COM3"])
        app._release_serial.assert_not_called()
        self.assertIn(f"  {SCAN_SKIPPED_OPEN}", _logged(app._log_cont))

    def test_unchecking_after_the_new_port_skips_the_rest(self):
        p3, p4, p9 = self._port("COM3"), self._port("COM4"), self._port("COM9")
        calls = {"n": 0}

        def comports():
            calls["n"] += 1
            ports = [p3, p4, p9] if calls["n"] > 1 else [p3, p4]
            return ports, {port.device: port for port in ports}

        app = self._app([self._row("COM3"), self._row("COM4")], [p3, p4])
        app._comports_by_device = MagicMock(side_effect=comports)
        app._device_scan_enabled = True
        order = []

        def identify(port, *_args, **_kwargs):
            order.append(port)
            if port == "COM9":
                app._device_scan_enabled = False
            return None, None, None

        app._identify_device_with_defs = identify
        app._scan_devices_worker()
        self.assertEqual(order, ["COM3", "COM9"])
        missed = next(row for row in app.port_data if row[1] == "COM9")
        self.assertEqual(missed[0], "Available")

    def test_port_scan_records_a_new_port_for_the_front_of_the_queue(self):
        p3, p9 = self._port("COM3"), self._port("COM9")
        app = self._app([self._row("COM3")], [p3, p9])
        app._device_scan_enabled = True
        app._port_scan_full = True
        app.auto_port_scan_var = _Flag(False)
        app._port_scan_running = True
        app.root.after = MagicMock()
        app._scan_ports_worker()
        self.assertEqual(app._pending_priority_ports, ["COM9"])

        app._device_scan_enabled = False
        app.device_scan_var = _Flag(False)
        app.known_ports = {"COM3"}
        app._scan_ports_worker()
        self.assertEqual(app._pending_priority_ports, [])

    def test_queued_new_port_is_identified_before_older_ports(self):
        p3, p4, p9 = self._port("COM3"), self._port("COM4"), self._port("COM9")
        app = self._app(
            [self._row("COM3"), self._row("COM4"), self._row("COM9")],
            [p3, p4, p9],
        )
        app._device_scan_enabled = True
        app._pending_priority_ports = ["COM9"]
        order = []
        app._identify_device_with_defs = (
            lambda port, *_a, **_k: order.append(port) or (None, None, None)
        )
        app._scan_devices_worker()
        self.assertEqual(order, ["COM9", "COM3", "COM4"])
        self.assertEqual(app._pending_priority_ports, [])


def _mb607_params(data_bits=8, parity="None", stop_bits=1, flow="None", bauds=(460800, 115200)):
    return {
        "manufacturer": "MUX Wiring",
        "model": "MB607",
        "type": "",
        "serial_parameters": {
            "baud_rates": list(bauds),
            "data_bits": data_bits,
            "parity": parity,
            "stop_bits": stop_bits,
            "flow_control": flow,
        },
    }


class BaudPairedDeviceDropdownTests(unittest.TestCase):
    def test_two_bauds_and_one_settings_set_make_two_rows(self):
        app = _bare_app()
        app.device_definitions = {"devices": [_mb607_params()]}
        app._rebuild_device_entries()
        labels = [row[0] for row in app._device_entries]
        self.assertEqual(
            labels,
            [
                "MUX Wiring  MB607  460,800 Baud  (8 - None - 1 - None)",
                "MUX Wiring  MB607  115,200 Baud  (8 - None - 1 - None)",
            ],
        )
        self.assertEqual(app._device_entries[0][3], app._device_entries[1][3])
        self.assertEqual(app._device_entries[0][2], 460800)
        self.assertEqual(app._device_entries[1][2], 115200)

    def test_two_bauds_and_two_settings_are_not_four_rows(self):
        app = _bare_app()
        app.device_definitions = {
            "devices": [
                _mb607_params(
                    data_bits=[8, 7],
                    parity=["None", "Even"],
                    stop_bits=[1, 2],
                    flow=["None", "RTS/CTS"],
                )
            ]
        }
        app._rebuild_device_entries()
        self.assertEqual(len(app._device_entries), 2)
        self.assertEqual(
            app._device_entries[0][0],
            "MUX Wiring  MB607  460,800 Baud  (8 - None - 1 - None)",
        )
        self.assertEqual(
            app._device_entries[1][0],
            "MUX Wiring  MB607  115,200 Baud  (7 - Even - 2 - RTS/CTS)",
        )
        self.assertEqual(app._device_entries[1][3]["data_bits"], "7")
        self.assertEqual(app._device_entries[1][3]["parity"], "Even")
        self.assertEqual(app._device_entries[1][3]["stop_bits"], "2")
        self.assertEqual(app._device_entries[1][3]["flow_control"], "RTS/CTS")

    def test_shipped_catalog_has_one_row_per_baud(self):
        app = _bare_app()
        app.device_definitions = _load_definitions()
        app._rebuild_device_entries()
        labels = [row[0] for row in app._device_entries]
        self.assertEqual(len(labels), 8)
        self.assertEqual(
            [label for label in labels if "MB607" in label],
            [
                "MUX Wiring  MB607  460,800 Baud  (8 - None - 1 - None)",
                "MUX Wiring  MB607  115,200 Baud  (8 - None - 1 - None)",
            ],
        )
        self.assertEqual(
            [label for label in labels if "HMP4040" in label],
            [
                "R&S  HMP4040  115,200 Baud  (8 - None - 1 - RTS/CTS)",
                "R&S  HMP4040  38,400 Baud  (8 - None - 1 - RTS/CTS)",
                "R&S  HMP4040  19,200 Baud  (8 - None - 1 - RTS/CTS)",
                "R&S  HMP4040  9,600 Baud  (8 - None - 1 - RTS/CTS)",
            ],
        )
        self.assertIn(
            "SIMCom  SIM7080  115,200 Baud  (8 - None - 1 - None)",
            labels,
        )

    def test_identify_at_the_second_baud_selects_that_label(self):
        device = _mb607_params(
            data_bits=[8, 7],
            parity=["None", "Even"],
            stop_bits=[1, 2],
            flow=["None", "RTS/CTS"],
        )
        app = _bare_app()
        app.device_definitions = {"devices": [device]}
        app._rebuild_device_entries()
        app._suppress_device_apply = False
        app.settings_device_var = MagicMock()
        app._refresh_baud_dropdown = MagicMock()
        app._set_port_row = MagicMock()
        app._store_bottom_port_status = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        app._finish_device_scan = MagicMock()
        app._hold_select_matches = MagicMock()
        app._identify_fail_count = 0
        app._identify_fail_key = None
        app._identified_device_by_port = {}
        app._apply_connection_scan(
            "COM8",
            "Found",
            {"baudrate": 115200, "bytesize": 7, "parity": "E", "stopbits": 2},
            False,
            device,
        )
        app.settings_device_var.set.assert_called_with(
            "MUX Wiring  MB607  115,200 Baud  (7 - Even - 2 - RTS/CTS)"
        )
        app.settings_baud_var = MagicMock()
        self.assertFalse(app.settings_baud_var.set.called)

    def test_manual_pick_leaves_baud_and_settings_unchanged(self):
        device = _mb607_params(
            data_bits=[8, 7],
            parity=["None", "Even"],
            stop_bits=[1, 2],
            flow=["None", "DTR/DSR"],
        )
        app = _bare_app()
        app.device_definitions = {"devices": [device]}
        app._rebuild_device_entries()
        app._suppress_device_apply = False
        app._held_port = None
        app._identify_fail_count = 0
        app._identify_fail_key = None
        app._selected_device_key = None
        app._identified_device_by_port = {}
        app._devices_load_error = None
        app.settings_device_var = MagicMock()
        app.settings_device_var.get.return_value = app._device_entries[1][0]
        app.settings_port_var = MagicMock()
        app.settings_port_var.get.return_value = "COM8"
        app.settings_baud_var = MagicMock()
        app.settings_data_var = MagicMock()
        app.settings_stop_var = MagicMock()
        app.settings_parity_var = MagicMock()
        app.settings_flow_var = MagicMock()
        app._refresh_baud_dropdown = MagicMock()
        app._refresh_identified_device_message = MagicMock()
        app._apply_selected_device_preferences(mode=MODE_MANUAL)
        app.settings_baud_var.set.assert_not_called()
        app.settings_data_var.set.assert_not_called()
        app.settings_stop_var.set.assert_not_called()
        app.settings_parity_var.set.assert_not_called()
        app.settings_flow_var.set.assert_not_called()
        app._refresh_baud_dropdown.assert_called_with(device, apply_default=False)

    def test_scan_opens_each_baud_with_its_settings_and_flow(self):
        device = _mb607_params(
            data_bits=[8, 7],
            parity=["None", "Even"],
            stop_bits=[1, 2],
            flow=["None", "RTS/CTS"],
        )
        device["controllers"] = [{"vid": "0x10C4", "pid": "0xEA60"}]
        device["sequence"] = {
            "power_on": None,
            "hw_init": None,
            "identify": _identify_step("I\r", "NOPE"),
            "power_off": None,
        }
        app = _bare_app()
        app._log_cont = MagicMock()
        FakeSerial.fail_open = False
        FakeSerial.fail_baudrates = ()
        FakeSerial.response = b""
        FakeSerial.responses_by_baud = {}
        FakeSerial.instances = []
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._identify_device_with_defs(
                "COM8", 0x10C4, {"devices": [device]}, 0xEA60
            )
        self.assertEqual(
            [item.kwargs.get("baudrate") for item in FakeSerial.instances],
            [460800, 115200],
        )
        first, second = FakeSerial.instances
        self.assertEqual(first.kwargs.get("bytesize"), 8)
        self.assertEqual(first.kwargs.get("parity"), "N")
        self.assertEqual(first.kwargs.get("stopbits"), 1)
        self.assertEqual(second.kwargs.get("bytesize"), 7)
        self.assertEqual(second.kwargs.get("parity"), "E")
        self.assertEqual(second.kwargs.get("stopbits"), 2)
        self.assertFalse(first.kwargs.get("rtscts"))
        self.assertFalse(first.kwargs.get("dsrdtr"))
        self.assertFalse(first.kwargs.get("xonxoff"))
        self.assertTrue(second.kwargs.get("rtscts"))
        self.assertFalse(second.kwargs.get("dsrdtr"))
        self.assertFalse(second.kwargs.get("xonxoff"))


class _TextVar:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class RowDeviceLineTests(unittest.TestCase):
    def _app(self):
        device = _mb607_params(
            data_bits=[8, 7],
            parity=["None", "Even"],
            stop_bits=[1, 2],
            flow=["None", "RTS/CTS"],
        )
        app = _bare_app()
        app.device_definitions = {"devices": [device]}
        app.devices_info = {"devices": []}
        app.serial_ports = {"serial_ports": []}
        app._devices_load_error = None
        app._rebuild_device_entries()
        app._suppress_device_apply = False
        app._identified_device_by_port = {}
        app._port_bottom_status_by_port = {}
        app._held_port = None
        app.show_in_use_var = _Flag(False)
        app.settings_port_var = _TextVar("COM 3")
        app.settings_device_var = _TextVar(app._device_entries[0][0])
        app.settings_baud_var = MagicMock()
        app.settings_data_var = MagicMock()
        app.settings_stop_var = MagicMock()
        app.settings_parity_var = MagicMock()
        app.settings_flow_var = MagicMock()
        app.port_status_var = _TextVar("")
        app.device_status_var = _TextVar("stale")
        app.port_message_var = app.port_status_var
        app.device_message_var = app.device_status_var
        app.port_data = [
            ("Available", "COM3", "0x0403:0x6001", None, "FTDI", None),
            (
                "Identified",
                "COM8",
                "0x10C4:0xEA60",
                "Revision 1.01",
                "CP210x",
                115200,
            ),
        ]
        app._identified_device_by_port["COM8"] = device
        tree = MagicMock()
        app.tree = tree
        return app, device, tree

    def test_clicking_an_identified_row_sets_device_line_and_baud_entry(self):
        app, _device, tree = self._app()
        tree.selection.return_value = ("COM8",)
        app._on_tree_select()
        self.assertEqual(
            app.device_status_var.get(),
            "MUX Wiring MB607",
        )
        self.assertNotIn("Baud", app.device_status_var.get())
        self.assertEqual(
            app.settings_device_var.get(),
            "MUX Wiring  MB607  115,200 Baud  (7 - Even - 2 - RTS/CTS)",
        )
        app.settings_baud_var.set.assert_not_called()
        app.settings_data_var.set.assert_not_called()
        app.settings_parity_var.set.assert_not_called()
        app.settings_stop_var.set.assert_not_called()
        app.settings_flow_var.set.assert_not_called()

    def test_clicking_a_port_with_no_device_says_nothing_identified(self):
        app, _device, tree = self._app()
        app.settings_port_var.set("COM 8")
        app.device_status_var.set("MUX Wiring MB607")
        tree.selection.return_value = ("COM3",)
        app._on_tree_select()
        self.assertEqual(app.device_status_var.get(), DEVICE_STATUS_UNIDENTIFIED)
        self.assertEqual(app.device_status_var.get(), "Nothing Identified")
        self.assertNotEqual(app.device_status_var.get(), "")
        app.settings_baud_var.set.assert_not_called()
        app.settings_data_var.set.assert_not_called()
        self.assertEqual(
            app.settings_device_var.get(),
            app._device_entries[0][0],
        )


if __name__ == "__main__":
    unittest.main()
