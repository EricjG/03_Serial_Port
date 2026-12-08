"""Per-device reset sequence: schema, TTL mapping, mock-serial identify."""

import unittest
from unittest.mock import MagicMock, patch

from serial_selector.device_data import (
    POWER_OFF_ALWAYS_RUNS,
    WAIT_FOR_POLL_S,
    format_sent_message,
    load_device_file,
    matched_text,
    migrate_device,
    prompt_found,
    run_device_sequence,
    run_sequence_step,
    set_control_line,
    ttl_level_to_pyserial,
    wait_for_prompt,
    wait_for_text,
)
from tests.test_device_identity import (
    DEVICES_JSON,
    FakeSerial,
    FakeSerialTests,
    MB607_EXPECT,
    MB607_INIT_WRITES,
    MB607_POWER_OFF,
    MB607_NOISY_PROBE_REPLY,
    MB607_PROBE_REPLY,
    MB607_RESET_TIMEOUT,
    MB607_STEPS_TEXT,
    MB607_WAIT_FOR,
    _bare_app,
    _device_by_model,
)
from serial_port_app import SerialPortApp


def _log_lines(mock_log):
    return [call.args[0] for call in mock_log.call_args_list if call.args]


def _mb607():
    return _device_by_model("MB607")


class QueueSerial:
    """Serial stand-in that yields one RX chunk per read (for split-match tests)."""

    def __init__(self, chunks):
        self.chunks = [bytes(chunk) if not isinstance(chunk, bytes) else chunk for chunk in chunks]
        self.written = []
        self.in_waiting = 1 if self.chunks else 0

    def write(self, data):
        self.written.append(data)

    def read(self, size=1):
        del size
        if not self.chunks:
            self.in_waiting = 0
            return b""
        chunk = self.chunks.pop(0)
        self.in_waiting = 1 if self.chunks else 0
        return chunk


class TtlMappingTests(unittest.TestCase):
    def test_high_is_pyserial_false_low_is_true(self):
        self.assertFalse(ttl_level_to_pyserial("High"))
        self.assertFalse(ttl_level_to_pyserial("high"))
        self.assertTrue(ttl_level_to_pyserial("Low"))
        self.assertTrue(ttl_level_to_pyserial("low"))

    def test_dtr_write_is_skipped_while_dsrdtr_handshake_is_on(self):
        ser = FakeSerial("COM8", dsrdtr=True)
        set_control_line(ser, "DTR", "Low")
        set_control_line(ser, "DTR", "High")
        self.assertFalse(any(event[0] == "dtr" for event in ser.events))
        set_control_line(ser, "RTS", "Low")
        self.assertEqual(ser.events[-1][0], "rts")
        logs = []
        _match, _received, error = run_device_sequence(
            ser,
            _mb607(),
            port="COM8",
            log=logs.append,
            sleep=lambda _s: None,
        )
        ok = error is None
        self.assertFalse(ok)
        self.assertEqual(error, "DTR is the handshake line")
        self.assertTrue(any("handshake" in line for line in logs))
        self.assertFalse(any(event[0] == "dtr" for event in ser.events))

    def test_dtr_and_rts_use_the_same_mapping(self):
        ser = FakeSerial("COM8")
        ser.events.clear()
        set_control_line(ser, "DTR", "Low")
        set_control_line(ser, "DTR", "High")
        set_control_line(ser, "RTS", "Low")
        set_control_line(ser, "RTS", "High")
        self.assertEqual(
            ser.events,
            [
                ("dtr", True, False),
                ("dtr", False, False),
                ("rts", True, False),
                ("rts", False, False),
            ],
        )
        self.assertFalse(ser.dtr)
        self.assertFalse(ser.rts)


class ResetSchemaTests(unittest.TestCase):
    def test_repo_file_loads_mb607_pulse_inside_hw_init(self):
        payload, error = load_device_file(str(DEVICES_JSON))
        self.assertIsNone(error)
        by_model = {d["model"]: d for d in payload["devices"]}
        hw = by_model["MB607"]["sequence"]["hw_init"]
        pulse = hw["steps"][0]
        self.assertEqual(pulse["pulse"], "DTR")
        self.assertEqual(pulse["run_state"], "High")
        self.assertEqual(pulse["reset_state"], "Low")
        self.assertEqual(pulse["pulse_ms"], 100)
        self.assertEqual(pulse["expect"], MB607_WAIT_FOR)
        self.assertEqual(pulse["timeout_ms"], 1000)
        self.assertEqual(hw["pass"]["expect"], MB607_EXPECT)
        self.assertEqual(hw["pass"]["timeout_ms"], 1000)
        self.assertEqual(hw["retries"], 0)
        self.assertEqual(hw["on_fail"], "stop")
        self.assertEqual(
            hw["steps"][1:],
            [
                {"pause_ms": 10},
                {"send": "\r", "pause_ms": 10},
                {"send": "debug\r", "pause_ms": 10},
                {"send": "\r", "pause_ms": 100},
            ],
        )
        for model in ("SIM7080", "HMP4040", "S-Woom32"):
            sequence = by_model[model]["sequence"]
            self.assertIsNone(sequence["power_on"])
            for step in (sequence["hw_init"], sequence["identify"]):
                self.assertTrue(all("pulse" not in item for item in step["steps"]))
        for model in ("SIM7080", "S-Woom32"):
            self.assertIsNone(by_model[model]["sequence"]["power_off"])
        hmp_off = by_model["HMP4040"]["sequence"]["power_off"]
        self.assertEqual(
            hmp_off["steps"], [{"send": "SYST:LOC\n", "pause_ms": 0}]
        )
        self.assertEqual(hmp_off["pass"], {})
        mb_off = by_model["MB607"]["sequence"]["power_off"]
        self.assertEqual(mb_off["steps"], [{"send": "x\r\n", "pause_ms": 0}])
        self.assertEqual(mb_off["pass"], {})

    def test_old_commands_are_rejected(self):
        migrated, error = migrate_device(
            {
                "model": "X",
                "commands": {
                    "initialize": {"message": "A", "pause_ms": 10},
                    "identify": {"message": "B", "pause_ms": 10},
                },
            }
        )
        self.assertIsNone(migrated)
        self.assertIn("sequence", error)

    def test_invalid_pulse_rejects_the_device(self):
        migrated, error = migrate_device(
            {
                "model": "X",
                "sequence": {
                    "power_on": None,
                    "hw_init": {
                        "steps": [{"pulse": "TX", "run_state": "High", "reset_state": "Low"}],
                        "pass": {},
                        "retries": 0,
                        "on_fail": "stop",
                    },
                    "identify": None,
                    "power_off": None,
                },
            }
        )
        self.assertIsNone(migrated)
        self.assertIn("pulse", error)

    def test_missing_sequence_key_is_an_error(self):
        migrated, error = migrate_device(
            {"model": "X", "sequence": {"power_on": None, "identify": None}}
        )
        self.assertIsNone(migrated)
        self.assertIn("hw_init", error)
        self.assertIn("power_off", error)

    def test_sent_message_logs_cr_tokens(self):
        self.assertEqual(format_sent_message("\r\r"), "CR CR")
        self.assertEqual(format_sent_message("AT\r"), "AT CR")
        self.assertEqual(format_sent_message("debug\r"), "debug CR")
        self.assertEqual(
            matched_text("xx Press CR key for command Debug Mode yy", MB607_WAIT_FOR),
            MB607_WAIT_FOR,
        )

    def test_invalid_pass_regex_rejects_the_step(self):
        migrated, error = migrate_device(
            {
                "sequence": {
                    "power_on": None,
                    "hw_init": {
                        "steps": [
                            {
                                "pulse": "DTR",
                                "run_state": "High",
                                "reset_state": "Low",
                                "pulse_ms": 1,
                                "expect": "Hi",
                                "timeout_ms": 10,
                            }
                        ],
                        "pass": {"regex": "("},
                        "retries": 0,
                        "on_fail": "stop",
                    },
                    "identify": None,
                    "power_off": None,
                }
            }
        )
        self.assertIsNone(migrated)
        self.assertIn("regex", error)


class WaitForTextTests(unittest.TestCase):
    def test_empty_needle_succeeds(self):
        ser = FakeSerial("COM8")
        found, buf = wait_for_text(ser, "", 1000, sleep=lambda _s: None)
        self.assertTrue(found)
        self.assertEqual(buf, "")

    def test_timeout_counts_sleep_not_wall_clock(self):
        slept = []
        ser = FakeSerial("COM8")
        FakeSerial.response = b""
        ser.response_data = b""
        ser.in_waiting = 0
        found, buf = wait_for_text(
            ser, "never", 100, sleep=lambda s: slept.append(s)
        )
        self.assertFalse(found)
        self.assertEqual(buf, "")
        self.assertAlmostEqual(sum(slept), 0.1, places=6)

    def test_prompt_found_amid_extra_text(self):
        noisy = "boot...\r\n" + MB607_WAIT_FOR + " !! extra"
        self.assertTrue(prompt_found(noisy, MB607_WAIT_FOR, ""))
        ser = QueueSerial([noisy.encode()])
        found, buf = wait_for_prompt(
            ser, 1000, sleep=lambda _s: None, wait_for=MB607_WAIT_FOR
        )
        self.assertTrue(found)
        self.assertIn(MB607_WAIT_FOR, buf)

    def test_prompt_split_across_reads(self):
        ser = QueueSerial(
            [b"xx Press CR key for com", b"mand Debug Mode yy"]
        )
        found, buf = wait_for_prompt(
            ser, 1000, sleep=lambda _s: None, wait_for=MB607_WAIT_FOR
        )
        self.assertTrue(found)
        self.assertEqual(buf, "xx Press CR key for command Debug Mode yy")
        self.assertEqual(ser.chunks, [])

    def test_wait_for_regex_is_optional_and_case_insensitive(self):
        ser = QueueSerial([b"aa Press CR key for command Debug Mode zz"])
        found, buf = wait_for_prompt(
            ser,
            1000,
            sleep=lambda _s: None,
            wait_for_regex=r"press CR key for command Debug Mode",
        )
        self.assertTrue(found)
        self.assertIn("Press CR key for command Debug Mode", buf)


class ResetSequenceSuccessTests(FakeSerialTests):
    def test_full_mb607_sequence_success(self):
        FakeSerial.response = MB607_PROBE_REPLY.encode()
        app = _bare_app()
        app._log = MagicMock()
        mb607 = _mb607()
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            label, baud, device = SerialPortApp._identify_device_with_defs(
                app, "COM8", "4292", {"devices": [mb607]}
            )
        self.assertEqual(label, "Revision 1.01")
        self.assertEqual(baud, 460800)
        self.assertEqual(device["model"], "MB607")
        ser = FakeSerial.instances[0]
        self.assertEqual(ser.written, MB607_INIT_WRITES + [MB607_POWER_OFF])
        dtr_open = [
            event[1] for event in ser.events if event[0] == "dtr" and event[2] is True
        ]
        self.assertEqual(dtr_open, [False, True, False])
        self.assertFalse(any(event[0] == "rts" for event in ser.events))
        logs = _log_lines(app._log)
        self.assertIn("COM8 - DTR reset pulse 100 ms", logs)
        self.assertIn(f"COM8 - Received: {MB607_WAIT_FOR}", logs)
        self.assertIn("COM8 - Wait 10 ms", logs)
        self.assertIn("COM8 - Sent: CR", logs)
        self.assertIn("COM8 - Sent: debug CR", logs)
        self.assertIn("COM8 - Wait 100 ms", logs)
        self.assertNotIn("COM8 - Sent: CR CR", logs)
        self.assertIn(f"COM8 - Received: {MB607_EXPECT}", logs)

    def test_wait_for_timeout_is_identify_failure(self):
        FakeSerial.response = b""
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        mb607 = _mb607()
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            label, baud, device = SerialPortApp._identify_device_with_defs(
                app, "COM8", "4292", {"devices": [mb607]}
            )
        self.assertIsNone(label)
        self.assertIsNone(baud)
        self.assertIsNone(device)
        logs = _log_lines(app._log)
        self.assertTrue(any("DTR reset pulse 100 ms" in line for line in logs))
        self.assertTrue(
            any("DTR reset timeout waiting for" in line for line in logs)
        )
        attempt_logs = _log_lines(app._log_cont)
        self.assertTrue(any("Error:" in line for line in attempt_logs))
        self.assertTrue(any(MB607_RESET_TIMEOUT[:20] in line for line in attempt_logs))
        self.assertEqual(FakeSerial.instances[0].written, [MB607_POWER_OFF])

    def test_expect_timeout_is_identify_failure(self):
        FakeSerial.response = MB607_WAIT_FOR.encode()
        app = _bare_app()
        app._log = MagicMock()
        app._log_cont = MagicMock()
        mb607 = _mb607()
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            label, baud, device = SerialPortApp._identify_device_with_defs(
                app, "COM8", "4292", {"devices": [mb607]}
            )
        self.assertIsNone(label)
        self.assertIsNone(device)
        logs = _log_lines(app._log)
        self.assertIn("COM8 - Sent: CR", logs)
        self.assertIn("COM8 - Sent: debug CR", logs)
        self.assertTrue(
            any("Timeout waiting for 'Enter Command'" in line for line in logs)
        )
        # Shipped MB607 retries is 0, so the failed hw_init step runs once.
        self.assertEqual(
            FakeSerial.instances[0].written,
            [b"\r", b"debug\r", b"\r", MB607_POWER_OFF],
        )

    def test_device_without_reset_unchanged(self):
        FakeSerial.response = b"SIMCOM_SIM7080"
        app = _bare_app()
        app._log = MagicMock()
        sim = _device_by_model("SIM7080")
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ) as slept:
            label, baud, device = SerialPortApp._identify_device_with_defs(
                app, "COM3", "1027", {"devices": [sim]}
            )
        self.assertEqual(device["model"], "SIM7080")
        self.assertIsNotNone(label)
        ser = FakeSerial.instances[0]
        self.assertEqual(ser.written, [b"AT\r", b"AT+GMM\r"])
        self.assertEqual([call.args[0] for call in slept.call_args_list], [0.25])
        dtr_open = [
            event[1] for event in ser.events if event[0] == "dtr" and event[2] is True
        ]
        self.assertEqual(dtr_open, [False])
        self.assertFalse(any(event[0] == "rts" for event in ser.events))
        self.assertEqual(
            _log_lines(app._log),
            [
                "COM3 - Sent: AT CR",
                "COM3 - Wait 250 ms",
                "COM3 - Sent: AT+GMM CR",
                "COM3 - Wait 250 ms",
            ],
        )

    def test_mb607_prompt_amid_extra_text_still_identifies(self):
        FakeSerial.response = MB607_NOISY_PROBE_REPLY.encode()
        app = _bare_app()
        app._log = MagicMock()
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ) as slept:
            label, baud, device = SerialPortApp._identify_device_with_defs(
                app, "COM8", "4292", {"devices": [_mb607()]}
            )
        self.assertEqual(label, "Revision 1.01")
        self.assertEqual(device["model"], "MB607")
        self.assertEqual(
            FakeSerial.instances[0].written, MB607_INIT_WRITES + [MB607_POWER_OFF]
        )
        self.assertEqual(
            [call.args[0] for call in slept.call_args_list[:5]],
            [0.1, 0.01, 0.01, 0.01, 0.1],
        )

    def test_hw_init_steps_run_in_order_then_expect(self):
        FakeSerial.response = MB607_PROBE_REPLY.encode()
        ser = FakeSerial("COM8")
        slept = []
        logs = []
        step = _mb607()["sequence"]["hw_init"]
        ok, received, error, _match = run_sequence_step(
            ser,
            step,
            port="COM8",
            log=logs.append,
            sleep=lambda s: slept.append(s),
        )
        self.assertTrue(ok)
        self.assertIsNone(error)
        self.assertIn(MB607_EXPECT, received)
        self.assertEqual(ser.written, [b"\r", b"debug\r", b"\r"])
        self.assertEqual(slept[:5], [0.1, 0.01, 0.01, 0.01, 0.1])
        self.assertIn("COM8 - DTR reset pulse 100 ms", logs)
        self.assertEqual(
            [
                line
                for line in logs
                if line.startswith("COM8 - Wait") or line.startswith("COM8 - Sent")
            ],
            [
                "COM8 - Wait 10 ms",
                "COM8 - Sent: CR",
                "COM8 - Wait 10 ms",
                "COM8 - Sent: debug CR",
                "COM8 - Wait 10 ms",
                "COM8 - Sent: CR",
                "COM8 - Wait 100 ms",
            ],
        )
        self.assertIn(f"COM8 - Received: {MB607_EXPECT}", logs)

    def test_send_then_pause_then_pass_expect(self):
        step = {
            "steps": [{"send": "\r\r", "pause_ms": 10}],
            "pass": {"expect": "Enter command", "timeout_ms": 500},
            "retries": 0,
            "on_fail": "stop",
        }
        FakeSerial.response = b"xx Enter command yy"
        ser = FakeSerial("COM8")
        logs = []
        ok, received, error, _match = run_sequence_step(
            ser, step, port="COM8", log=logs.append, sleep=lambda _s: None
        )
        self.assertTrue(ok)
        self.assertIsNone(error)
        self.assertEqual(ser.written, [b"\r\r"])
        self.assertIn("COM8 - Sent: CR CR", logs)
        self.assertIn("COM8 - Received: Enter command", logs)
        self.assertIn("Enter command", received)

    def test_null_sequence_is_a_noop(self):
        device = {
            "sequence": {
                "power_on": None,
                "hw_init": None,
                "identify": None,
                "power_off": None,
            }
        }
        ser = FakeSerial("COM8")
        match, received, error = run_device_sequence(ser, device, port="COM8")
        self.assertIsNone(match)
        self.assertEqual(received, "")
        self.assertIsNone(error)
        self.assertEqual(ser.written, [])

    def test_retries_are_extra_tries_of_the_whole_step(self):
        step = {
            "steps": [{"send": "A\r", "pause_ms": 0}],
            "pass": {"regex": "NEVER"},
            "retries": 2,
            "on_fail": "stop",
        }
        FakeSerial.response = b"nope"
        ser = FakeSerial("COM8")
        ok, _received, error, match = run_sequence_step(
            ser, step, port="COM8", sleep=lambda _s: None
        )
        self.assertFalse(ok)
        self.assertIsNone(error)
        self.assertIsNone(match)
        self.assertEqual(ser.written, [b"A\r", b"A\r", b"A\r"])

    def test_power_off_runs_after_on_fail_stop(self):
        self.assertTrue(POWER_OFF_ALWAYS_RUNS)
        device = {
            "sequence": {
                "power_on": None,
                "hw_init": {
                    "steps": [{"send": "INIT\r", "pause_ms": 0}],
                    "pass": {"expect": "READY", "timeout_ms": 0},
                    "retries": 0,
                    "on_fail": "stop",
                },
                "identify": {
                    "steps": [{"send": "ID\r", "pause_ms": 0}],
                    "pass": {"regex": "OK"},
                    "retries": 0,
                    "on_fail": "stop",
                },
                "power_off": {
                    "steps": [{"send": "OFF\r", "pause_ms": 0}],
                    "pass": {},
                    "retries": 0,
                    "on_fail": "stop",
                },
            }
        }
        FakeSerial.response = b""
        ser = FakeSerial("COM8")
        match, _received, error = run_device_sequence(
            ser, device, port="COM8", sleep=lambda _s: None
        )
        self.assertIsNone(match)
        self.assertIsNotNone(error)
        self.assertEqual(ser.written, [b"INIT\r", b"OFF\r"])
        self.assertNotIn(b"ID\r", ser.written)

    def test_rts_reset_pulses_rts_not_dtr(self):
        FakeSerial.response = b"HELLO"
        device = {
            "manufacturer": "X",
            "model": "Y",
            "controllers": [],
            "serial_parameters": {
                "baud_rates": [9600],
                "parity": "N",
                "stopbits": 1,
                "bytesize": 8,
            },
            "sequence": {
                "power_on": None,
                "hw_init": {
                    "steps": [
                        {
                            "pulse": "RTS",
                            "run_state": "High",
                            "reset_state": "Low",
                            "pulse_ms": 50,
                        }
                    ],
                    "pass": {},
                    "retries": 0,
                    "on_fail": "stop",
                },
                "identify": {
                    "steps": [{"send": "I\r", "pause_ms": 0}],
                    "pass": {"regex": "HELLO"},
                    "device_column": "{model}",
                    "append_response": False,
                    "retries": 0,
                    "on_fail": "stop",
                },
                "power_off": None,
            },
        }
        app = _bare_app()
        app._log = MagicMock()
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ) as slept:
            label, baud, found = SerialPortApp._identify_device_with_defs(
                app, "COM4", "9999", {"devices": [device]}
            )
        self.assertEqual(label, "Y")
        ser = FakeSerial.instances[0]
        rts_open = [
            event[1] for event in ser.events if event[0] == "rts" and event[2] is True
        ]
        self.assertEqual(rts_open, [True, False])
        dtr_open = [
            event[1] for event in ser.events if event[0] == "dtr" and event[2] is True
        ]
        self.assertEqual(dtr_open, [False])
        slept.assert_any_call(0.05)
        self.assertIn("COM4 - RTS reset pulse 50 ms", _log_lines(app._log))
        self.assertEqual(ser.written, [b"I\r"])

    def test_blank_sequence_does_not_touch_control_lines(self):
        ser = FakeSerial("COM8")
        ser.events.clear()
        match, received, error = run_device_sequence(
            ser,
            {
                "sequence": {
                    "power_on": None,
                    "hw_init": None,
                    "identify": None,
                    "power_off": None,
                }
            },
            port="COM8",
        )
        self.assertIsNone(match)
        self.assertEqual(received, "")
        self.assertIsNone(error)
        self.assertEqual(ser.events, [])


class IdleDtrStillUsedTests(FakeSerialTests):
    def test_identify_still_opens_idle_high(self):
        FakeSerial.response = MB607_PROBE_REPLY.encode()
        app = _bare_app()
        with patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.time.sleep"
        ):
            SerialPortApp._identify_device_with_defs(
                app, "COM8", "4292", {"devices": [_mb607()]}
            )
        ser = FakeSerial.instances[0]
        dtr_before = [
            event for event in ser.events if event[0] == "dtr" and event[2] is False
        ]
        opens = [event for event in ser.events if event[0] == "open"]
        self.assertEqual(dtr_before[0][1], False)
        self.assertEqual(opens[0][1], False)


def _regex_step(send, regex, pause_ms, *, timeout_ms=None, expect=None):
    item = {"send": send, "pause_ms": pause_ms}
    if expect is not None:
        item["expect"] = expect
    spec = {"regex": regex}
    if timeout_ms is not None:
        spec["timeout_ms"] = timeout_ms
    return {
        "steps": [item],
        "pass": spec,
        "retries": 0,
        "on_fail": "stop",
    }


def _sequence_with(**steps):
    sequence = {
        "power_on": None,
        "hw_init": None,
        "identify": None,
        "power_off": None,
    }
    sequence.update(steps)
    return {"manufacturer": "X", "model": "Y", "sequence": sequence}


class _DelayedRx:
    """in_waiting stays up, then one payload, then the buffer is consumed."""

    def __init__(self, payload, skip_reads):
        self.payload = payload
        self.skip_reads = skip_reads
        self.reads = 0
        self.in_waiting = 1
        self.written = []

    def write(self, data):
        self.written.append(data)

    def read(self, size=1):
        del size
        self.reads += 1
        if self.reads <= self.skip_reads:
            self.in_waiting = 1
            return b""
        self.in_waiting = 0
        data = self.payload
        self.payload = b""
        return data


class IdentifyEarlyStopTests(FakeSerialTests):
    """Identify pass.regex (no expect): pause_ms is a max wait."""

    def test_match_already_waiting_does_not_sleep_the_pause(self):
        device = _sequence_with(
            identify=_regex_step("AT+GMM\r", "SIMCOM_SIM7080", 500)
        )
        FakeSerial.response = b"SIMCOM_SIM7080"
        ser = FakeSerial("COM3")
        slept = []
        logs = []
        match, received, error = run_device_sequence(
            ser,
            device,
            port="COM3",
            log=logs.append,
            sleep=slept.append,
        )
        self.assertIsNotNone(match)
        self.assertIsNone(error)
        self.assertIn("SIMCOM_SIM7080", received)
        self.assertEqual(slept, [])
        self.assertIn("COM3 - Wait 500 ms", logs)
        self.assertEqual(ser.written, [b"AT+GMM\r"])

    def test_match_mid_pause_returns_before_the_cap(self):
        device = _sequence_with(identify=_regex_step("I\r", "HELLO", 1000))
        ser = _DelayedRx(b"HELLO", skip_reads=2)
        slept = []
        match, _received, error = run_device_sequence(
            ser, device, port="COM4", sleep=slept.append
        )
        self.assertIsNotNone(match)
        self.assertIsNone(error)
        self.assertEqual(slept, [WAIT_FOR_POLL_S, WAIT_FOR_POLL_S])
        self.assertLess(sum(slept), 1.0)

    def test_miss_waits_the_full_pause_and_keeps_one_copy_of_the_reply(self):
        device = _sequence_with(identify=_regex_step("I\r", "HELLO", 200))
        FakeSerial.response = b"NOPE"
        ser = FakeSerial("COM5")
        slept = []
        match, received, error = run_device_sequence(
            ser, device, port="COM5", sleep=slept.append
        )
        self.assertIsNone(match)
        self.assertIsNone(error)
        self.assertEqual(received, "NOPE")
        self.assertAlmostEqual(sum(slept), 0.2, places=6)
        self.assertTrue(all(step <= WAIT_FOR_POLL_S for step in slept))

    def test_timeout_ms_is_not_added_after_pause_ms(self):
        device = _sequence_with(
            identify=_regex_step("I\r", "HELLO", 200, timeout_ms=5000)
        )
        FakeSerial.response = b"NOPE"
        ser = FakeSerial("COM5")
        slept = []
        match, received, error = run_device_sequence(
            ser, device, port="COM5", sleep=slept.append
        )
        self.assertIsNone(match)
        self.assertIsNone(error)
        self.assertEqual(received, "NOPE")
        self.assertAlmostEqual(sum(slept), 0.2, places=6)
        self.assertFalse(any(step >= 1.0 for step in slept))

    def test_hw_init_regex_still_sleeps_the_full_pause(self):
        hw = _regex_step("AT\r", "NOW", 500)
        device = _sequence_with(hw_init=hw)
        FakeSerial.response = b"NOW"
        ser = FakeSerial("COM3")
        slept = []
        match, _received, error = run_device_sequence(
            ser, device, port="COM3", sleep=slept.append
        )
        self.assertIsNone(match)
        self.assertIsNone(error)
        self.assertEqual(slept, [0.5])

    def test_ping_step_still_sleeps_the_full_pause(self):
        step = _regex_step("PING\r", "PONG", 100)
        FakeSerial.response = b"PONG"
        ser = FakeSerial("COM8")
        slept = []
        ok, _buf, error, match = run_sequence_step(
            ser, step, port="COM8", sleep=slept.append
        )
        self.assertTrue(ok)
        self.assertIsNone(error)
        self.assertIsNotNone(match)
        self.assertEqual(slept, [0.1])

    def test_expect_item_on_an_identify_step_still_sleeps_the_pause(self):
        step = _regex_step("I\r", "READY", 300, expect="READY")
        device = _sequence_with(identify=step)
        FakeSerial.response = b"READY"
        ser = FakeSerial("COM8")
        slept = []
        match, _received, error = run_device_sequence(
            ser, device, port="COM8", sleep=slept.append
        )
        self.assertIsNotNone(match)
        self.assertIsNone(error)
        self.assertEqual(slept, [0.3])

    def test_pass_expect_does_not_early_stop(self):
        step = {
            "steps": [{"send": "I\r", "pause_ms": 200}],
            "pass": {"expect": "Enter Command", "regex": "Enter", "timeout_ms": 50},
            "retries": 0,
            "on_fail": "stop",
        }
        device = _sequence_with(identify=step)
        FakeSerial.response = b"Enter Command"
        ser = FakeSerial("COM8")
        slept = []
        match, _received, error = run_device_sequence(
            ser, device, port="COM8", sleep=slept.append
        )
        self.assertIsNotNone(match)
        self.assertIsNone(error)
        self.assertEqual(slept, [0.2])

    def test_empty_regex_still_sleeps_the_pause(self):
        step = _regex_step("", "", 400)
        device = _sequence_with(identify=step)
        FakeSerial.response = b"anything"
        ser = FakeSerial("COM9")
        slept = []
        run_device_sequence(ser, device, port="COM9", sleep=slept.append)
        self.assertEqual(slept, [0.4])

    def test_power_off_still_runs_after_an_early_match(self):
        device = _sequence_with(
            identify=_regex_step("I\r", "HELLO", 500),
            power_off={
                "steps": [{"send": "OFF\r", "pause_ms": 0}],
                "pass": {},
                "retries": 0,
                "on_fail": "stop",
            },
        )
        FakeSerial.response = b"HELLO"
        ser = FakeSerial("COM8")
        match, _received, error = run_device_sequence(
            ser, device, port="COM8", sleep=lambda _s: None
        )
        self.assertIsNotNone(match)
        self.assertIsNone(error)
        self.assertEqual(ser.written, [b"I\r", b"OFF\r"])

    def test_later_identify_sends_still_run_after_an_early_match(self):
        step = {
            "steps": [
                {"send": "A\r", "pause_ms": 500},
                {"send": "B\r", "pause_ms": 500},
            ],
            "pass": {"regex": "HELLO"},
            "retries": 0,
            "on_fail": "stop",
        }
        device = _sequence_with(identify=step)
        FakeSerial.response = b"HELLO"
        ser = FakeSerial("COM8")
        slept = []
        match, _received, error = run_device_sequence(
            ser, device, port="COM8", sleep=slept.append
        )
        self.assertIsNotNone(match)
        self.assertIsNone(error)
        self.assertEqual(ser.written, [b"A\r", b"B\r"])
        self.assertEqual(slept, [])


if __name__ == "__main__":
    unittest.main()
