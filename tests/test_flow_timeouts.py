"""RTS/CTS must not hang a probe: write timeout, CTS low, chatty banner.

No hardware. Fakes that would block are bounded, and each case has to
return inside the step budget.
"""

import time
import unittest
from unittest.mock import MagicMock, patch

from tests.test_device_identity import (  # installs tk/serial stubs first
    FakeSerial,
    FakeSerialTests,
    _bare_app,
    _device_by_model,
)
from serial_selector.device_data import (
    CTS_NOT_ASSERTED,
    WRITE_TIMEOUT_FLOOR_S,
    WRITE_TIMED_OUT,
    probe_write_timeout,
    run_device_sequence,
    run_sequence_step,
    write_timeout_for_item,
)
from serial_port_app import POWER_OFF_TIMEOUT_S, open_for_io


class SerialTimeoutException(Exception):
    """Same name pyserial uses. The runner matches on the class name."""


def _step(send, pause_ms, *, regex="HMP4040", expect=None, timeout_ms=None):
    item = {"send": send, "pause_ms": pause_ms}
    if timeout_ms is not None:
        item["timeout_ms"] = timeout_ms
    spec = {}
    if expect is not None:
        spec["expect"] = expect
    if regex is not None:
        spec["regex"] = regex
    return {
        "steps": [item],
        "pass": spec,
        "retries": 0,
        "on_fail": "stop",
        "device_column": "{model}",
        "append_response": False,
    }


def _device(**steps):
    sequence = {
        "power_on": None,
        "hw_init": None,
        "identify": None,
        "power_off": None,
    }
    sequence.update(steps)
    return {"manufacturer": "R&S", "model": "HMP4040", "sequence": sequence}


class _Port:
    """Serial double. A write or read blocks only when the app forgot the cap."""

    def __init__(
        self,
        *,
        cts=True,
        rtscts=False,
        chunk=b"",
        block_read_s=0.0,
        block_write_s=2.0,
        raise_on_write=False,
        force_block_write=False,
    ):
        self.cts = cts
        self.rtscts = rtscts
        self.chunk = chunk
        self.block_read_s = block_read_s
        self.block_write_s = block_write_s
        self.raise_on_write = raise_on_write
        self.force_block_write = force_block_write
        self.timeout = 2
        self.write_timeout = None
        self.in_waiting = 1 if chunk else 0
        self.written = []
        self.reads = 0
        self.timeouts_seen = []
        self.write_timeouts = []

    def write(self, data):
        used = self.write_timeout
        self.write_timeouts.append(used)
        self.written.append(bytes(data))
        if self.force_block_write or used is None:
            time.sleep(self.block_write_s)
            return len(data)
        if self.raise_on_write:
            raise SerialTimeoutException("Write timeout")
        return len(data)

    def read(self, size=1):
        del size
        self.reads += 1
        if self.reads > 40:
            raise RuntimeError("probe did not stop")
        self.timeouts_seen.append(self.timeout)
        if self.timeout not in (0, 0.0) and self.block_read_s:
            time.sleep(self.block_read_s)
        payload = self.chunk + bytes([self.reads & 0xFF])
        self.in_waiting = len(payload)
        return payload


class WriteTimeoutBudgetTests(unittest.TestCase):
    def test_floor_and_shorter_read_timeout(self):
        self.assertEqual(probe_write_timeout(None), WRITE_TIMEOUT_FLOOR_S)
        self.assertEqual(probe_write_timeout(2), WRITE_TIMEOUT_FLOOR_S)
        self.assertEqual(probe_write_timeout(POWER_OFF_TIMEOUT_S), POWER_OFF_TIMEOUT_S)
        self.assertEqual(probe_write_timeout(0.1), 0.1)
        self.assertEqual(probe_write_timeout(0), WRITE_TIMEOUT_FLOOR_S)
        self.assertEqual(write_timeout_for_item({"send": "x", "pause_ms": 0}), WRITE_TIMEOUT_FLOOR_S)
        self.assertEqual(write_timeout_for_item({"send": "x", "pause_ms": 10}), WRITE_TIMEOUT_FLOOR_S)
        self.assertEqual(write_timeout_for_item({"send": "x", "pause_ms": 1000}), 1.0)
        self.assertEqual(
            write_timeout_for_item({"send": "x", "timeout_ms": 5000}),
            5.0,
        )


class RtsCtsProbeTests(unittest.TestCase):
    def test_write_timeout_is_a_failed_step_not_a_hang(self):
        ser = _Port(cts=True, rtscts=True, raise_on_write=True, block_write_s=2.0)
        device = _device(
            identify=_step("*IDN?\n", 0, regex="HMP4040"),
            power_off=_step("SYST:LOC\n", 0, regex=None),
        )
        started = time.monotonic()
        match, _buf, error = run_device_sequence(ser, device, port="COM12")
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.5)
        self.assertIsNone(match)
        self.assertEqual(error, WRITE_TIMED_OUT)
        self.assertGreaterEqual(len(ser.written), 1)
        self.assertTrue(all(value is not None and value > 0 for value in ser.write_timeouts))
        self.assertTrue(all(value <= 5 for value in ser.write_timeouts))

    def test_cts_low_fails_before_any_write_or_pause(self):
        ser = _Port(cts=False, rtscts=True, force_block_write=True, block_write_s=2.0)
        device = _device(
            hw_init={
                "steps": [{"pause_ms": 500}],
                "pass": {},
                "retries": 0,
                "on_fail": "stop",
            },
            identify=_step("*IDN?\n", 500, regex="HMP4040"),
            power_off=_step("SYST:LOC\n", 500, regex=None),
        )
        started = time.monotonic()
        match, _buf, error = run_device_sequence(ser, device, port="COM12", sleep=time.sleep)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.2)
        self.assertIsNone(match)
        self.assertEqual(error, CTS_NOT_ASSERTED)
        self.assertEqual(ser.written, [])
        self.assertEqual(ser.reads, 0)

    def test_cts_low_without_rtscts_still_sends(self):
        ser = _Port(cts=False, rtscts=False, raise_on_write=False)
        device = _device(identify=_step("AT\r", 0, regex="SIMCOM"))
        match, _buf, error = run_device_sequence(
            ser, device, port="COM3", sleep=lambda _s: None
        )
        self.assertIsNone(match)
        self.assertIsNone(error)
        self.assertEqual(ser.written, [b"AT\r"])

    def test_shipped_hmp4040_fails_fast_when_cts_is_low(self):
        """The catalog supply opens with RTS/CTS. A VCP that reports CTS low
        never sends *IDN? or the ping. Flow control is unchanged; this locks
        the current fail-fast so a bench miss is explained by the log line.
        """
        hmp = _device_by_model("HMP4040")
        ser = _Port(cts=False, rtscts=True, force_block_write=True, block_write_s=2.0)
        started = time.monotonic()
        match, _buf, error = run_device_sequence(ser, hmp, port="COM13", sleep=time.sleep)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.2)
        self.assertIsNone(match)
        self.assertEqual(error, CTS_NOT_ASSERTED)
        self.assertEqual(ser.written, [])

        ping = hmp["sequence"]["ping"]
        ser = _Port(cts=False, rtscts=True, force_block_write=True, block_write_s=2.0)
        started = time.monotonic()
        ok, _buf, error, _match = run_sequence_step(
            ser, ping, port="COM13", sleep=time.sleep
        )
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.2)
        self.assertFalse(ok)
        self.assertEqual(error, CTS_NOT_ASSERTED)
        self.assertEqual(ser.written, [])

    def test_cts_high_still_sends(self):
        ser = _Port(cts=True, rtscts=True, raise_on_write=False)
        device = _device(identify=_step("*IDN?\n", 0, regex="HMP4040"))
        run_device_sequence(ser, device, port="COM12", sleep=lambda _s: None)
        self.assertEqual(ser.written, [b"*IDN?\n"])
        self.assertEqual(ser.write_timeouts, [write_timeout_for_item({"send": "*IDN?\n", "pause_ms": 0})])

    def test_chatty_banner_stays_inside_timeout_ms(self):
        pause_s = 0.15
        ser = _Port(
            cts=True,
            rtscts=True,
            chunk=b"\r\n\r    Flash Size: 4MB\r\n",
            block_read_s=1.5,
            raise_on_write=False,
        )
        device = _device(identify=_step("*IDN?\n", int(pause_s * 1000), regex="HMP4040"))
        slept = []

        def sleep(seconds):
            slept.append(seconds)
            time.sleep(seconds)

        started = time.monotonic()
        match, received, error = run_device_sequence(
            ser, device, port="COM4", sleep=sleep
        )
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.6)
        self.assertAlmostEqual(sum(slept), pause_s, places=2)
        self.assertLessEqual(sum(slept), pause_s + 0.02)
        self.assertIsNone(match)
        self.assertIsNone(error)
        self.assertIn("Flash S", received)
        self.assertGreaterEqual(ser.reads, 2)
        self.assertLessEqual(ser.reads, 20)
        self.assertTrue(ser.timeouts_seen)
        self.assertTrue(all(value == 0 for value in ser.timeouts_seen))
        self.assertEqual(ser.timeout, 2)
        self.assertEqual(ser.written, [b"*IDN?\n"])


class _CtsLowSerial(FakeSerial):
    def __init__(self, port=None, **kwargs):
        super().__init__(port, **kwargs)
        self.cts = False
        self.rtscts = bool(kwargs.get("rtscts"))

    def write(self, data):
        time.sleep(2)
        super().write(data)


class _TimeoutWriteSerial(FakeSerial):
    def __init__(self, port=None, **kwargs):
        super().__init__(port, **kwargs)
        self.cts = True
        self.rtscts = bool(kwargs.get("rtscts"))
        self.write_timeouts = []

    def write(self, data):
        used = self.write_timeout
        if used is None:
            used = self.kwargs.get("write_timeout")
        self.write_timeouts.append(used)
        if used is None:
            time.sleep(2)
            return
        raise SerialTimeoutException("Write timeout")


class OpenWriteTimeoutTests(FakeSerialTests):
    def test_scan_identify_ping_and_terminal_set_write_timeout(self):
        hmp = _device_by_model("HMP4040")
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app.root = MagicMock()
        FakeSerial.response = b"nope"
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._identify_device_with_defs(
                "COM12", "0x067B", {"devices": [hmp]}, "0x2303"
            )
        self.assertGreaterEqual(len(FakeSerial.instances), 4)
        for ser in FakeSerial.instances:
            self.assertEqual(ser.kwargs.get("write_timeout"), probe_write_timeout(2))
            self.assertEqual(ser.kwargs.get("timeout"), 2)
            self.assertTrue(ser.kwargs.get("rtscts"))

        FakeSerial.instances = []
        FakeSerial.response = b"1\n"
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            self.assertTrue(app._run_ping("COM12", hmp, 115200))
        ping = FakeSerial.instances[0]
        self.assertEqual(ping.kwargs.get("write_timeout"), probe_write_timeout(2))
        self.assertTrue(ping.kwargs.get("rtscts"))

        FakeSerial.instances = []
        app._serial_settings_from_ui = lambda: {
            "baudrate": 115200,
            "parity": "N",
            "bytesize": 8,
            "stopbits": 1,
            "rtscts": True,
            "dsrdtr": False,
            "xonxoff": False,
        }
        with patch("serial_port_app.serial.Serial", FakeSerial):
            self.assertTrue(app._reopen_held("COM12"))
        held = FakeSerial.instances[0]
        self.assertEqual(held.kwargs.get("write_timeout"), probe_write_timeout(1))
        self.assertEqual(held.kwargs.get("timeout"), 1)
        self.assertTrue(held.kwargs.get("rtscts"))

    def test_identify_button_open_sets_write_timeout(self):
        hmp = _device_by_model("HMP4040")
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        app._log_lock = __import__("threading").Lock()
        app.root = MagicMock()
        app.port_data = [
            ("Available", "COM12", "0x0403:0xED72", None, "HAMEG HO720", None)
        ]
        settings = {
            "baudrate": 115200,
            "parity": "N",
            "bytesize": 8,
            "stopbits": 1,
            "rtscts": True,
            "dsrdtr": False,
            "xonxoff": False,
        }
        FakeSerial.response = b"\r\n\r    Flash Size"
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._connection_scan_worker("COM12", settings, hmp, False)
        self.assertTrue(FakeSerial.instances)
        ser = FakeSerial.instances[0]
        self.assertEqual(ser.kwargs.get("write_timeout"), probe_write_timeout(2))
        self.assertTrue(ser.kwargs.get("rtscts"))
        self.assertFalse(ser.is_open)

    def test_power_off_cts_low_closes_without_blocking(self):
        hmp = _device_by_model("HMP4040")
        app = _bare_app()
        app._log = MagicMock()
        app._port_bottom_status_by_port = {}
        row = ("Identified", "COM12", "0x067B:0x2303", "R&S HMP4040", "Prolific", 115200)
        started = time.monotonic()
        with patch("serial_port_app.serial.Serial", _CtsLowSerial):
            app._send_one_power_off("COM12", hmp, row)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.5)
        self.assertEqual(len(_CtsLowSerial.instances), 1)
        ser = _CtsLowSerial.instances[0]
        self.assertEqual(ser.written, [])
        self.assertFalse(ser.is_open)
        self.assertGreaterEqual(ser.close_calls, 1)
        self.assertEqual(
            ser.kwargs.get("write_timeout"),
            probe_write_timeout(POWER_OFF_TIMEOUT_S),
        )
        self.assertEqual(ser.kwargs.get("timeout"), POWER_OFF_TIMEOUT_S)
        self.assertTrue(ser.kwargs.get("rtscts"))
        logged = " ".join(call.args[0] for call in app._log.call_args_list if call.args)
        self.assertIn(CTS_NOT_ASSERTED, logged)

    def test_power_off_write_timeout_is_logged_and_port_closes(self):
        hmp = _device_by_model("HMP4040")
        app = _bare_app()
        app._log = MagicMock()
        app._port_bottom_status_by_port = {}
        row = ("Identified", "COM12", "0x067B:0x2303", "R&S HMP4040", "Prolific", 115200)
        started = time.monotonic()
        with patch("serial_port_app.serial.Serial", _TimeoutWriteSerial), patch(
            "serial_port_app.time.sleep"
        ):
            app._send_one_power_off("COM12", hmp, row)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.5)
        ser = _TimeoutWriteSerial.instances[0]
        self.assertFalse(ser.is_open)
        self.assertGreaterEqual(ser.close_calls, 1)
        self.assertTrue(all(value is not None for value in ser.write_timeouts))
        logged = " ".join(call.args[0] for call in app._log.call_args_list if call.args)
        self.assertIn(WRITE_TIMED_OUT, logged)

    def test_open_for_io_always_sets_write_timeout(self):
        with patch("serial_port_app.serial.Serial", FakeSerial):
            ser = open_for_io("COM12", 2, baudrate=115200, rtscts=True)
        self.assertEqual(ser.kwargs.get("timeout"), 2)
        self.assertEqual(ser.kwargs.get("write_timeout"), WRITE_TIMEOUT_FLOOR_S)
        self.assertTrue(ser.kwargs.get("rtscts"))
        self.assertNotIn("read_timeout", ser.kwargs)


if __name__ == "__main__":
    unittest.main()
