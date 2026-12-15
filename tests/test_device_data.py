"""Headless tests for devices.json load / migrate / validate."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from serial_selector.picker_logic import (
    FLOW_CHOICES,
    FLOW_XOFF_XON,
    normalize_flow_choice,
    select_handoff_payload,
    settings_choices_for_picker,
    ui_settings_from_device,
)
from serial_selector.device_data import (
    SEQUENCE_KEYS,
    STANDARD_BAUD_RATES,
    baud_rates_for_device,
    baud_rates_for_picker,
    connected_device_label,
    ttl_level_to_pyserial,
    default_baud,
    default_db9_hardware,
    device_identity_fields,
    device_matches_ids,
    format_device_column,
    format_usb_id,
    catalog_identified_labels,
    identified_connected_label,
    load_device_file,
    load_devices_info_file,
    load_serial_ports_file,
    match_device_info,
    is_unknown_uart_ic,
    match_uart_ic,
    migrate_device,
    migrate_devices_info_payload,
    serial_profiles,
    unknown_uart_ic,
    unknown_uart_ic_entry,
    migrate_payload,
    parse_usb_id,
    parse_vid_pid,
    response_append_enabled,
    sample_device_column,
    scan_controller_ids,
    uart_ic_label,
)

ROOT = Path(__file__).resolve().parents[1]
DEVICES_JSON = ROOT / "data" / "devices.json"
SERIAL_PORTS_JSON = ROOT / "data" / "serial_ports.json"
DEVICES_INFO_JSON = ROOT / "data" / "devices_info.json"


def _raw_file():
    with open(DEVICES_JSON, encoding="utf-8") as handle:
        return json.load(handle)


def _loaded():
    payload, error = load_device_file(str(DEVICES_JSON))
    return payload, error


class FlowControlJsonTests(unittest.TestCase):
    def test_device_and_info_files_round_trip_new_flow_values(self):
        folder = Path(tempfile.mkdtemp())
        devices_path = folder / "devices.json"
        info_path = folder / "devices_info.json"
        devices = {
            "devices": [
                {
                    "manufacturer": "A",
                    "model": "DtrBox",
                    "serial_parameters": {
                        "baud_rates": [9600],
                        "data_bits": 8,
                        "parity": "None",
                        "stop_bits": 1,
                        "flow_control": "DTR/DSR",
                    },
                },
                {
                    "manufacturer": "A",
                    "model": "FullBox",
                    "serial_parameters": {"flow_control": "Full"},
                },
                {
                    "manufacturer": "A",
                    "model": "XonBox",
                    "serial_parameters": {"flow_control": "xOff/xOn"},
                },
                {
                    "manufacturer": "A",
                    "model": "OldXon",
                    "serial_parameters": {"flow_control": "XON/XOFF"},
                },
                {
                    "manufacturer": "A",
                    "model": "ShownXon",
                    "serial_parameters": {"flow_control": "xON/xOFF"},
                },
            ]
        }
        info = {
            "devices": [
                {
                    "manufacturer": "A",
                    "model": "DtrBox",
                    "serial_parameters": {
                        "flow_control": [
                            "None",
                            "XON/XOFF",
                            "RTS/CTS",
                            "DTR/DSR",
                            "Full",
                        ]
                    },
                }
            ]
        }
        try:
            devices_path.write_text(json.dumps(devices), encoding="utf-8")
            info_path.write_text(json.dumps(info), encoding="utf-8")
            loaded, error = load_device_file(str(devices_path))
            self.assertIsNone(error)
            by_model = {item["model"]: item for item in loaded["devices"]}
            self.assertEqual(
                by_model["DtrBox"]["serial_parameters"]["flow_control"],
                "DTR/DSR",
            )
            self.assertEqual(
                by_model["FullBox"]["serial_parameters"]["flow_control"],
                "Full",
            )
            self.assertEqual(
                by_model["XonBox"]["serial_parameters"]["flow_control"],
                "xOff/xOn",
            )
            # Old spellings stay in the file; the UI maps them to xOff/xOn.
            self.assertEqual(
                by_model["OldXon"]["serial_parameters"]["flow_control"],
                "XON/XOFF",
            )
            self.assertEqual(
                ui_settings_from_device(by_model["DtrBox"])["flow_control"],
                "DTR/DSR",
            )
            self.assertEqual(
                ui_settings_from_device(by_model["FullBox"])["flow_control"],
                "Full",
            )
            self.assertEqual(
                ui_settings_from_device(by_model["OldXon"])["flow_control"],
                FLOW_XOFF_XON,
            )
            self.assertEqual(
                ui_settings_from_device(by_model["ShownXon"])["flow_control"],
                FLOW_XOFF_XON,
            )
            self.assertEqual(normalize_flow_choice("xON/xOFF"), FLOW_XOFF_XON)
            for model, flow in (
                ("DtrBox", "DTR/DSR"),
                ("FullBox", "Full"),
                ("XonBox", FLOW_XOFF_XON),
            ):
                choice = ui_settings_from_device(by_model[model])["flow_control"]
                self.assertEqual(choice, flow)
                payload = select_handoff_payload(
                    port="COM4",
                    baud=9600,
                    data_bits=8,
                    stop_bits=1,
                    parity="None",
                    flow_control=choice,
                )
                self.assertEqual(payload["port_settings"]["flow_control"], flow)

            again = folder / "devices_round.json"
            again.write_text(json.dumps(loaded), encoding="utf-8")
            reloaded, reload_error = load_device_file(str(again))
            self.assertIsNone(reload_error)
            re_by_model = {item["model"]: item for item in reloaded["devices"]}
            self.assertEqual(
                re_by_model["DtrBox"]["serial_parameters"]["flow_control"],
                "DTR/DSR",
            )
            self.assertEqual(
                re_by_model["FullBox"]["serial_parameters"]["flow_control"],
                "Full",
            )

            info_loaded, info_error = load_devices_info_file(str(info_path))
            self.assertIsNone(info_error)
            listed = info_loaded["devices"][0]["serial_parameters"]["flow_control"]
            self.assertEqual(
                listed,
                ["None", "XON/XOFF", "RTS/CTS", "DTR/DSR", "Full"],
            )
            choices = settings_choices_for_picker(device=info_loaded["devices"][0])
            self.assertEqual(choices["flow_control"], FLOW_CHOICES)
        finally:
            for path in folder.iterdir():
                path.unlink()
            folder.rmdir()


class UsbIdTests(unittest.TestCase):
    def test_hex_decimal_and_combined_forms(self):
        self.assertEqual(parse_usb_id("0x10C4"), 0x10C4)
        self.assertEqual(parse_usb_id(4292), 0x10C4)
        self.assertEqual(parse_usb_id("4292"), 0x10C4)
        self.assertEqual(parse_usb_id("0x10C4:0xEA60"), 0x10C4)
        self.assertEqual(parse_vid_pid("0x10C4:0xEA60"), (0x10C4, 0xEA60))
        self.assertEqual(format_usb_id(4292), "0x10C4")
        self.assertEqual(format_usb_id("1027"), "0x0403")
        self.assertIsNone(parse_usb_id(None))
        self.assertIsNone(parse_usb_id("Unknown"))


def _step(send, regex, retries=0, on_fail="stop", pause_ms=0):
    return {
        "steps": [{"send": send, "pause_ms": pause_ms}],
        "pass": {"regex": regex} if regex else {},
        "device_column": "{model}",
        "append_response": False,
        "retries": retries,
        "on_fail": on_fail,
    }


def _sequence(power_on=None, hw_init=None, identify=None, power_off=None):
    return {
        "power_on": power_on,
        "hw_init": hw_init,
        "identify": identify,
        "power_off": power_off,
    }


class MigrateOldSchemaTests(unittest.TestCase):
    def test_old_commands_format_is_rejected(self):
        migrated, error = migrate_device(
            {
                "manufacturer": "Old",
                "model": "Box",
                "vendor_ids": ["4292"],
                "serial_parameters": {"baudrate": 115200, "parity": "N", "stopbits": 1, "bytesize": 8},
                "commands": {
                    "initialize": {"message": "A", "pause": 1},
                    "identify": {"message": "B", "pause": 2},
                },
                "response": {"regex": "X", "device_column": "{model}"},
            }
        )
        self.assertIsNone(migrated)
        self.assertIn("sequence", error)
        self.assertIn("old format", error)

    def test_single_baudrate_becomes_a_list(self):
        migrated, error = migrate_device(
            {"serial_parameters": {"baudrate": 9600, "parity": "Even", "bytesize": 7, "stopbits": 2}}
        )
        self.assertIsNone(error)
        self.assertEqual(migrated["serial_parameters"]["baud_rates"], [9600])
        self.assertEqual(migrated["serial_parameters"]["parity"], "E")
        self.assertEqual(migrated["serial_parameters"]["bytesize"], 7)
        self.assertEqual(migrated["serial_parameters"]["stopbits"], 2)

    def test_decimal_vendor_ids_become_hex_controllers(self):
        migrated, error = migrate_device({"vendor_ids": ["4292", 1027]})
        self.assertIsNone(error)
        self.assertEqual(
            migrated["controllers"],
            [{"vid": "0x10C4"}, {"vid": "0x0403"}],
        )

    def test_type_is_free_text_not_an_enum(self):
        for value in ("RS232", "USB-Serial", "GPIB", "Ethernet", "something Eric typed"):
            migrated, error = migrate_device({"type": value, "model": "X"})
            self.assertIsNone(error, msg=value)
            self.assertEqual(migrated["type"], value)

    def test_missing_type_becomes_empty_string(self):
        migrated, error = migrate_device({"model": "X"})
        self.assertIsNone(error)
        self.assertEqual(migrated["type"], "")

    def test_invalid_regex_is_skipped(self):
        migrated, error = migrate_device(
            {
                "model": "Bad",
                "sequence": _sequence(
                    identify=_step("I\r", "("),
                ),
            }
        )
        self.assertIsNone(migrated)
        self.assertIn("regex", error)

    def test_migrate_is_idempotent(self):
        first, error = migrate_device(_raw_file()["devices"][1])
        self.assertIsNone(error)
        again, error = migrate_device(first)
        self.assertIsNone(error)
        self.assertEqual(first, again)

    def test_append_response_defaults_false_and_keeps_true(self):
        missing, error = migrate_device({"model": "X"})
        self.assertIsNone(error)
        self.assertIsNone(missing["sequence"]["identify"])
        self.assertFalse(response_append_enabled(missing))
        flagged, error = migrate_device(
            {
                "model": "Y",
                "sequence": _sequence(
                    identify={
                        "steps": [{"send": "I\r"}],
                        "pass": {"regex": "X"},
                        "append_response": True,
                        "device_column": "{model}",
                        "retries": 0,
                        "on_fail": "stop",
                    }
                ),
            }
        )
        self.assertIsNone(error)
        self.assertTrue(flagged["sequence"]["identify"]["append_response"])
        self.assertTrue(response_append_enabled(flagged))
        off, error = migrate_device(
            {
                "sequence": _sequence(
                    identify={
                        "steps": [],
                        "pass": {},
                        "append_response": "false",
                        "retries": 0,
                        "on_fail": "stop",
                    }
                )
            }
        )
        self.assertIsNone(error)
        self.assertFalse(off["sequence"]["identify"]["append_response"])


class LoadFileTests(unittest.TestCase):
    def test_repo_file_loads(self):
        payload, error = _loaded()
        self.assertIsNone(error)
        self.assertEqual(len(payload["devices"]), 4)
        models = [d["model"] for d in payload["devices"]]
        self.assertEqual(models, ["SIM7080", "MB607", "HMP4040", "S-Woom32"])
        self.assertEqual(models.count("MB607"), 1)

    def test_missing_file_is_empty_with_message(self):
        payload, error = load_device_file(str(ROOT / "no_such_devices.json"))
        self.assertEqual(payload, {"devices": []})
        self.assertIn("missing", error)
        self.assertIn("no known devices", error)

    def test_invalid_json_is_empty_with_message(self):
        handle, path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        try:
            with open(path, "w", encoding="utf-8") as out:
                out.write("{not json")
            payload, error = load_device_file(path)
            self.assertEqual(payload, {"devices": []})
            self.assertIn("not valid JSON", error)
        finally:
            os.unlink(path)

    def test_missing_devices_key_is_empty_with_message(self):
        payload, error = migrate_payload({})
        self.assertEqual(payload, {"devices": []})
        self.assertIn("no device list", error)
        payload, error = migrate_payload([])
        self.assertEqual(payload["devices"], [])
        self.assertIsNotNone(error)

    def test_bad_row_is_skipped_others_load(self):
        payload, error = migrate_payload(
            {
                "devices": [
                    {"model": "Good", "sequence": _sequence(identify=_step("A", "A"))},
                    {"model": "Bad", "sequence": _sequence(identify=_step("B", "("))},
                    {"model": "Also", "sequence": _sequence(identify=_step("C", "B"))},
                ]
            }
        )
        self.assertIsNone(error)
        self.assertEqual([d["model"] for d in payload["devices"]], ["Good", "Also"])

    def test_all_old_rows_are_a_file_error(self):
        payload, error = migrate_payload(
            {
                "devices": [
                    {"model": "Old", "commands": {"identify": {"message": "A"}}},
                ]
            }
        )
        self.assertEqual(payload["devices"], [])
        self.assertIn("sequence", error)
        handle, path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        try:
            with open(path, "w", encoding="utf-8") as out:
                json.dump(
                    {"devices": [{"model": "Old", "commands": {"identify": {"message": "I"}}}]},
                    out,
                )
            loaded, load_error = load_device_file(path)
            self.assertEqual(loaded["devices"], [])
            self.assertIn("sequence", load_error)
            self.assertIn("no known devices", load_error)
            self.assertIn("invalid", load_error)
        finally:
            os.unlink(path)


class OnDiskSchemaTests(unittest.TestCase):
    def test_file_uses_new_field_names(self):
        data = _raw_file()
        self.assertEqual(len(data["devices"]), 4)
        for device in data["devices"]:
            self.assertIn("controllers", device)
            self.assertNotIn("vendor_ids", device)
            self.assertNotIn("commands", device)
            self.assertNotIn("response", device)
            self.assertIn("baud_rates", device["serial_parameters"])
            self.assertNotIn("baudrate", device["serial_parameters"])
            sequence = device["sequence"]
            self.assertEqual(tuple(sequence.keys()), SEQUENCE_KEYS)
            for key in SEQUENCE_KEYS:
                step = sequence[key]
                if step is None:
                    continue
                self.assertIsInstance(step["steps"], list)
                self.assertIsInstance(step["pass"], dict)
                self.assertIsInstance(step["retries"], int)
                self.assertGreaterEqual(step["retries"], 0)
                self.assertIn(step["on_fail"], ("stop", "continue"))
            self.assertIsInstance(device.get("type"), str)
            for controller in device["controllers"]:
                self.assertTrue(str(controller["vid"]).startswith("0x"))
                if "pid" in controller:
                    self.assertTrue(str(controller["pid"]).startswith("0x"))

    def test_mb607_is_one_row_with_both_bauds_and_hex_ids(self):
        mb607 = next(d for d in _raw_file()["devices"] if d["model"] == "MB607")
        self.assertEqual(mb607["serial_parameters"]["baud_rates"], [460800, 115200])
        self.assertEqual(
            mb607["controllers"],
            [
                {"vid": "0x10C4", "pid": "0xEA60"},
                {"vid": "0x067B", "pid": "0x2303"},
            ],
        )
        self.assertEqual(len(mb607["controllers"]), 2)
        self.assertEqual(mb607["type"], "Body Control Module")


class BaudAndMatchTests(unittest.TestCase):
    def test_device_baud_list_else_standard(self):
        payload, _error = _loaded()
        mb607 = next(d for d in payload["devices"] if d["model"] == "MB607")
        self.assertEqual(baud_rates_for_device(mb607), [460800, 115200])
        self.assertEqual(default_baud(mb607), 460800)
        self.assertEqual(baud_rates_for_device(None), list(STANDARD_BAUD_RATES))
        self.assertNotIn(600, STANDARD_BAUD_RATES)
        self.assertEqual(
            baud_rates_for_device({"serial_parameters": {}}),
            list(STANDARD_BAUD_RATES),
        )

    def test_unknown_port_uses_the_standard_baud_list(self):
        self.assertEqual(
            baud_rates_for_picker(device=None, uart_ic=None),
            list(STANDARD_BAUD_RATES),
        )
        self.assertNotIn(600, baud_rates_for_picker(None))
        device = {"serial_parameters": {"baud_rates": [460800, 115200]}}
        self.assertEqual(
            baud_rates_for_picker(device=device, uart_ic=None),
            list(STANDARD_BAUD_RATES),
        )
        unknown = unknown_uart_ic_entry()
        self.assertEqual(unknown["manufacturer"], "Unknown")
        self.assertEqual(unknown["model"], "Port")
        self.assertEqual(
            baud_rates_for_picker(device=None, uart_ic=unknown),
            list(STANDARD_BAUD_RATES),
        )
        self.assertEqual(
            unknown["serial_parameters"]["data_bits"],
            [8, 7, 6, 5],
        )
        self.assertEqual(unknown["serial_parameters"]["stop_bits"], [1, 2])
        self.assertEqual(
            unknown["serial_parameters"]["parity"],
            ["None", "Odd", "Even", "Mark", "Space"],
        )
        self.assertEqual(
            unknown["serial_parameters"]["flow_control"],
            ["None", "XON/XOFF", "RTS/CTS", "DTR/DSR", "Full"],
        )
        self.assertEqual(unknown["hardware"], default_db9_hardware())

    def test_known_chip_uses_serial_ports_baud_rates(self):
        chip = {"serial_parameters": {"baud_rates": [9600, 19200]}}
        self.assertEqual(
            baud_rates_for_picker(device=None, uart_ic=chip),
            [9600, 19200],
        )
        device = {"serial_parameters": {"baud_rates": [460800, 115200]}}
        self.assertEqual(
            baud_rates_for_picker(device=device, uart_ic=chip),
            [9600, 19200],
        )

    def test_missing_chip_baud_rates_filters_standard_to_min_max(self):
        chip = {"serial_parameters": {"min_baud": 9600, "max_baud": 115200}}
        self.assertEqual(
            baud_rates_for_picker(device=None, uart_ic=chip),
            [rate for rate in STANDARD_BAUD_RATES if 9600 <= rate <= 115200],
        )

    def test_vid_pid_match_hex_and_old_decimal(self):
        payload, _error = _loaded()
        mb607 = next(d for d in payload["devices"] if d["model"] == "MB607")
        self.assertTrue(device_matches_ids(mb607, 4292))
        self.assertTrue(device_matches_ids(mb607, "0x10C4"))
        self.assertTrue(device_matches_ids(mb607, "0x10C4:0xEA60"))
        self.assertTrue(device_matches_ids(mb607, 0x10C4, 0xEA60))
        self.assertTrue(device_matches_ids(mb607, "0x067B", "0x2303"))
        self.assertTrue(device_matches_ids(mb607, 0x067B, 0x2303))
        self.assertFalse(device_matches_ids(mb607, 0x10C4, 0x0001))
        self.assertFalse(device_matches_ids(mb607, 0x067B, 0x0001))
        self.assertFalse(device_matches_ids(mb607, 1027))
        sim = next(d for d in payload["devices"] if d["model"] == "SIM7080")
        self.assertTrue(device_matches_ids(sim, "0x0403", 0x6001))
        self.assertTrue(device_matches_ids(sim, 1027))

    def test_multiple_controllers_any_listed_pair_may_match(self):
        device = {
            "controllers": [
                {"vid": "0x0403", "pid": "0x6001"},
                {"vid": "0x10C4"},
            ]
        }
        self.assertTrue(device_matches_ids(device, "0x0403", "0x6001"))
        self.assertFalse(device_matches_ids(device, "0x0403", "0x0001"))
        self.assertTrue(device_matches_ids(device, "0x10C4", "0xEA60"))
        self.assertTrue(device_matches_ids(device, 0x10C4))
        self.assertFalse(device_matches_ids(device, "0x067B", "0x2303"))

    def test_pid_is_optional_on_a_controller(self):
        vid_only = {"controllers": [{"vid": "0x0403"}]}
        self.assertTrue(device_matches_ids(vid_only, "0x0403", "0x6001"))
        self.assertTrue(device_matches_ids(vid_only, "0x0403", "0x0001"))
        self.assertTrue(device_matches_ids(vid_only, "0x0403"))
        self.assertFalse(device_matches_ids(vid_only, "0x10C4", "0xEA60"))
        with_pid = {"controllers": [{"vid": "0x0403", "pid": "0x6001"}]}
        self.assertTrue(device_matches_ids(with_pid, "0x0403", "0x6001"))
        self.assertFalse(device_matches_ids(with_pid, "0x0403", "0x0001"))
        self.assertTrue(device_matches_ids(with_pid, "0x0403"))

    def test_empty_controllers_match_every_port(self):
        for device in (
            {"controllers": []},
            {"controllers": None},
            {},
            {"controllers": [{}, {"pid": "0x0001"}, "skip"]},
        ):
            self.assertTrue(device_matches_ids(device, "0x0403", "0x6001"), msg=device)
            self.assertTrue(device_matches_ids(device, "9999"), msg=device)
            self.assertTrue(device_matches_ids(device, None), msg=device)
            self.assertTrue(device_matches_ids(device, "Unknown"), msg=device)

    def test_scan_controller_ids_prefers_the_port_match(self):
        payload, _error = _loaded()
        mb607 = next(d for d in payload["devices"] if d["model"] == "MB607")
        sim = next(d for d in payload["devices"] if d["model"] == "SIM7080")
        self.assertEqual(scan_controller_ids(mb607, 0x10C4, 0xEA60), (0x10C4, 0xEA60))
        self.assertEqual(scan_controller_ids(mb607, 0x067B, 0x2303), (0x067B, 0x2303))
        self.assertEqual(scan_controller_ids(mb607, 0x0403, 0x6001), (0x10C4, 0xEA60))
        self.assertEqual(scan_controller_ids(sim, 0x10C4, 0xEA60), (0x0403, None))
        self.assertIsNone(scan_controller_ids({"controllers": []}, 0x10C4, 0xEA60))
        self.assertEqual(
            parse_vid_pid("0x10C4/0xEA60"),
            (0x10C4, 0xEA60),
        )

    def test_explicit_empty_controllers_are_kept_and_not_dropped(self):
        migrated, error = migrate_device(
            {"controllers": [], "vendor_ids": ["4292"], "model": "NoIds"}
        )
        self.assertIsNone(error)
        self.assertEqual(migrated["model"], "NoIds")
        self.assertEqual(migrated["controllers"], [])
        migrated, error = migrate_device({"controllers": None, "model": "NullIds"})
        self.assertIsNone(error)
        self.assertEqual(migrated["controllers"], [])
        payload, error = migrate_payload(
            {"devices": [{"controllers": [], "model": "Kept"}]}
        )
        self.assertIsNone(error)
        self.assertEqual(len(payload["devices"]), 1)
        self.assertEqual(payload["devices"][0]["controllers"], [])


class DeviceColumnTests(unittest.TestCase):
    def test_template_uses_regex_groups_and_device_fields(self):
        payload, _error = _loaded()
        mb607 = next(d for d in payload["devices"] if d["model"] == "MB607")
        self.assertEqual(
            format_device_column(mb607, {"revision": "1.01"}),
            "Revision 1.01",
        )
        self.assertEqual(
            connected_device_label(mb607),
            "MUX Wiring MB607 - BCM with 7-Inputs 6-Outputs & CAN bus",
        )
        sim = next(d for d in payload["devices"] if d["model"] == "SIM7080")
        self.assertEqual(
            format_device_column(sim, {"model": "SIM7080"}),
            "SIMCom SIM7080",
        )
        hmp = next(d for d in payload["devices"] if d["model"] == "HMP4040")
        self.assertEqual(
            hmp["controllers"],
            [
                {"vid": "0x0403", "pid": "0xED72"},
                {"vid": "0x067B", "pid": "0x2303"},
            ],
        )
        self.assertTrue(device_matches_ids(hmp, "0x0403", "0xED72"))
        self.assertTrue(device_matches_ids(hmp, "0x0403:0xED72"))
        self.assertTrue(device_matches_ids(hmp, "0x067B", "0x2303"))
        self.assertTrue(device_matches_ids(hmp, "0x067B:0x2303"))
        self.assertFalse(device_matches_ids(hmp, "0x0403", "0x6001"))
        self.assertFalse(device_matches_ids(hmp, "0x10C4", "0xEA60"))
        self.assertFalse(device_matches_ids(hmp, "9999"))
        self.assertFalse(device_matches_ids(hmp, None))
        self.assertFalse(device_matches_ids(hmp, "Unknown"))
        # A port that reports the VID and no PID still matches (existing rule).
        self.assertTrue(device_matches_ids(hmp, "0x0403"))
        self.assertTrue(device_matches_ids(hmp, "0x067B"))
        self.assertEqual(
            hmp["serial_parameters"]["baud_rates"],
            [115200, 38400, 19200, 9600],
        )
        self.assertEqual(hmp["serial_parameters"]["flow_control"], "RTS/CTS")
        self.assertEqual(hmp["manufacturer"], "R&S")
        self.assertEqual(hmp["short_description"], "4-CHN Power Supply")
        self.assertEqual(
            hmp["sequence"]["identify"]["device_column"],
            "{manufacturer} {model}",
        )
        self.assertFalse(hmp["sequence"]["identify"]["append_response"])
        self.assertEqual(format_device_column(hmp), "R&S HMP4040")
        info, info_error = load_devices_info_file(str(DEVICES_INFO_JSON))
        self.assertIsNone(info_error)
        hmp_info = match_device_info(info["devices"], "R&S", "HMP4040")
        self.assertEqual(
            identified_connected_label(
                hmp_info,
                hmp,
                "HAMEG,HMP4040,023226339,HW50020001/SW2.51",
            ),
            "R&S HMP4040 4-CHN Power Supply",
        )

    def test_empty_template_falls_back_to_name(self):
        device = {"manufacturer": "ESO", "model": "S-Woom32", "response": {"device_column": ""}}
        self.assertEqual(format_device_column(device), "ESO S-Woom32")

    def test_shipped_sequences_keep_the_bytes_that_used_to_be_sent(self):
        payload, _error = _loaded()
        by_model = {d["model"]: d for d in payload["devices"]}
        sim = by_model["SIM7080"]
        self.assertIsNone(sim["sequence"]["power_on"])
        self.assertIsNone(sim["sequence"]["power_off"])
        self.assertEqual(
            sim["sequence"]["hw_init"]["steps"],
            [{"send": "AT\r", "pause_ms": 250}],
        )
        self.assertEqual(sim["sequence"]["hw_init"]["retries"], 0)
        self.assertEqual(
            sim["sequence"]["identify"]["steps"],
            [{"send": "AT+GMM\r", "pause_ms": 250}],
        )
        self.assertEqual(
            sim["sequence"]["identify"]["pass"]["regex"],
            "SIMCOM_(?P<model>SIM7080)",
        )
        hmp = by_model["HMP4040"]
        self.assertEqual(hmp["sequence"]["hw_init"]["steps"], [{"pause_ms": 250}])
        self.assertEqual(
            hmp["sequence"]["identify"]["steps"],
            [{"send": "*IDN?\n", "pause_ms": 250}],
        )
        swoom = by_model["S-Woom32"]
        self.assertEqual(
            swoom["sequence"]["hw_init"]["steps"],
            [{"send": "", "pause_ms": 250}],
        )
        self.assertEqual(
            swoom["sequence"]["identify"]["steps"],
            [{"send": "", "pause_ms": 250}],
        )
        self.assertEqual(swoom["sequence"]["identify"]["pass"]["regex"], "")
        mb607 = by_model["MB607"]
        pulse = mb607["sequence"]["hw_init"]["steps"][0]
        self.assertEqual(pulse["pulse"], "DTR")
        self.assertEqual(pulse["run_state"], "High")
        self.assertEqual(pulse["reset_state"], "Low")
        self.assertEqual(pulse["pulse_ms"], 100)
        self.assertEqual(pulse["expect"], "Press CR key for command Debug Mode")
        self.assertEqual(pulse["timeout_ms"], 1000)
        self.assertEqual(mb607["sequence"]["hw_init"]["pass"]["expect"], "Enter Command")
        self.assertEqual(mb607["sequence"]["hw_init"]["pass"]["timeout_ms"], 1000)
        self.assertEqual(mb607["sequence"]["hw_init"]["retries"], 0)
        self.assertEqual(mb607["sequence"]["identify"]["retries"], 0)
        self.assertEqual(
            mb607["sequence"]["identify"]["steps"],
            [{"send": "I\r", "pause_ms": 500}],
        )

    def test_ttl_level_to_pyserial_high_low(self):
        self.assertFalse(ttl_level_to_pyserial("High"))
        self.assertTrue(ttl_level_to_pyserial("Low"))


class SerialPortsFileTests(unittest.TestCase):
    def test_shipped_file_parses_and_has_erics_chips(self):
        with open(SERIAL_PORTS_JSON, encoding="utf-8") as handle:
            raw = json.load(handle)
        payload, error = load_serial_ports_file(str(SERIAL_PORTS_JSON))
        self.assertIsNone(error)
        self.assertEqual(len(raw["serial_ports"]), len(payload["serial_ports"]))
        models = [ic["model"] for ic in payload["serial_ports"]]
        self.assertEqual(payload["serial_ports"][0]["model"], "Port")
        self.assertEqual(payload["serial_ports"][0]["vid"], "0x0000")
        self.assertEqual(payload["serial_ports"][0]["pid"], "0x0000")
        self.assertTrue(is_unknown_uart_ic(payload["serial_ports"][0]))
        self.assertIn("FT232R/RL/RQ", models)
        self.assertIn("HO720 USB Serial Port", models)
        self.assertIn("PL2303HX/TA/SA/RA", models)
        self.assertIn("CP210x (CP2102/2104/2105/2108)", models)
        unknown_flow = payload["serial_ports"][0]["serial_parameters"]["flow_control"]
        self.assertEqual(
            unknown_flow,
            ["None", "XON/XOFF", "RTS/CTS", "DTR/DSR", "Full"],
        )
        for ic in payload["serial_ports"][1:]:
            listed = ic["serial_parameters"]["flow_control"]
            self.assertNotIn("DTR/DSR", listed)
            self.assertNotIn("Full", listed)
            self.assertEqual(listed, ["None", "XON/XOFF", "RTS/CTS"])
        for ic in payload["serial_ports"]:
            self.assertTrue(str(ic["vid"]).startswith("0x"))
            self.assertIn("vid", ic)
            self.assertIn("manufacturer", ic)
            self.assertIn("model", ic)
            params = ic["serial_parameters"]
            self.assertIn("min_baud", params)
            self.assertIn("max_baud", params)
            expected = [
                rate
                for rate in STANDARD_BAUD_RATES
                if params["min_baud"] <= rate <= params["max_baud"]
            ]
            self.assertEqual(params["baud_rates"], expected)
            self.assertEqual(params["baud_rates"], sorted(params["baud_rates"]))
            self.assertEqual(
                baud_rates_for_picker(device=None, uart_ic=ic),
                expected,
            )

    def test_missing_and_invalid_files(self):
        payload, error = load_serial_ports_file(str(ROOT / "no_such_serial_ports.json"))
        self.assertEqual(payload, {"serial_ports": []})
        self.assertIn("missing", error)
        self.assertIn("no known UART ICs", error)
        created = Path(tempfile.mkdtemp()) / "serial_ports.json"
        payload, error = load_serial_ports_file(str(created), create_if_missing=True)
        self.assertIsNone(error)
        self.assertTrue(created.is_file())
        self.assertEqual(len(payload["serial_ports"]), 1)
        self.assertTrue(is_unknown_uart_ic(payload["serial_ports"][0]))
        self.assertEqual(uart_ic_label(payload["serial_ports"][0]), "Unknown Port")
        reread, reread_error = load_serial_ports_file(str(created))
        self.assertIsNone(reread_error)
        self.assertTrue(is_unknown_uart_ic(reread["serial_ports"][0]))
        self.assertEqual(
            reread["serial_ports"][0]["serial_parameters"]["flow_control"],
            ["None", "XON/XOFF", "RTS/CTS", "DTR/DSR", "Full"],
        )
        self.assertEqual(reread["serial_ports"][0]["hardware"], default_db9_hardware())
        self.assertNotIn("signal_lines", reread["serial_ports"][0])
        self.assertEqual(format_usb_id(0), "0x0000")
        os.unlink(created)
        os.rmdir(created.parent)
        handle, path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        try:
            with open(path, "w", encoding="utf-8") as out:
                out.write("{not json")
            payload, error = load_serial_ports_file(path)
            self.assertEqual(payload, {"serial_ports": []})
            self.assertIn("not valid JSON", error)
        finally:
            os.unlink(path)

    def test_old_uart_ics_root_key_still_loads(self):
        handle, path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        try:
            with open(path, "w", encoding="utf-8") as out:
                json.dump(
                    {
                        "uart_ics": [
                            {
                                "manufacturer": "FTDI",
                                "model": "Legacy",
                                "vid": "0x0403",
                                "pid": "0x6001",
                            }
                        ]
                    },
                    out,
                )
            payload, error = load_serial_ports_file(path)
            self.assertIsNone(error)
            self.assertEqual(payload["serial_ports"][0]["model"], "Legacy")
            self.assertNotIn("uart_ics", payload)
        finally:
            os.unlink(path)

    def test_vid_pid_lookup_prefers_exact_and_allows_vid_only(self):
        payload, _error = load_serial_ports_file(str(SERIAL_PORTS_JSON))
        ics = payload["serial_ports"]
        ftdi = match_uart_ic(ics, "0x0403", "0x6001")
        self.assertEqual(ftdi["manufacturer"], "FTDI")
        self.assertEqual(uart_ic_label(ftdi), "FTDI FT232R/RL/RQ")
        ho720 = match_uart_ic(ics, "0x0403", "0xED72")
        self.assertEqual(ho720["manufacturer"], "HAMEG")
        self.assertEqual(uart_ic_label(ho720), "HAMEG HO720 USB Serial Port")
        self.assertEqual(match_uart_ic(ics, "0x0403:0xED72")["model"], "HO720 USB Serial Port")
        unknown = match_uart_ic(ics, "0x0403", "0x9999")
        self.assertEqual(unknown["model"], "Port")
        self.assertTrue(is_unknown_uart_ic(unknown))
        self.assertEqual(uart_ic_label(unknown), "Unknown Port")
        self.assertEqual(match_uart_ic(ics, None)["model"], "Port")
        self.assertEqual(match_uart_ic(ics, "Unknown")["model"], "Port")
        self.assertIsNot(match_uart_ic(ics, "0x0000", "0x0000"), ftdi)
        self.assertTrue(is_unknown_uart_ic(match_uart_ic(ics, "0x0000", "0x0000")))
        prolific = match_uart_ic(ics, "0x067B:0x2303")
        self.assertEqual(prolific["model"], "PL2303HX/TA/SA/RA")
        cp210x = match_uart_ic(ics, 0x10C4, 0xEA60)
        self.assertIn("CP210x", cp210x["model"])
        vid_only = [
            {"manufacturer": "Any", "model": "Chip", "vid": "0x1234"},
            {"manufacturer": "Exact", "model": "Hit", "vid": "0x1234", "pid": "0x0001"},
        ]
        self.assertEqual(match_uart_ic(vid_only, "0x1234", "0x0001")["model"], "Hit")
        self.assertEqual(match_uart_ic(vid_only, "0x1234", "0x9999")["model"], "Chip")
        self.assertEqual(match_uart_ic(vid_only, "0x1234")["model"], "Chip")
        self.assertIsNone(match_uart_ic(vid_only, "0xFFFF", "0x0001"))
        self.assertEqual(unknown_uart_ic_entry()["manufacturer"], "Unknown")
        self.assertEqual(unknown_uart_ic([unknown_uart_ic_entry()])["model"], "Port")

    def test_every_entry_has_the_default_db9_block_and_no_signal_lines(self):
        with open(SERIAL_PORTS_JSON, encoding="utf-8") as handle:
            raw = json.load(handle)
        expected = default_db9_hardware()
        self.assertEqual(len(raw["serial_ports"]), 5)
        for entry in raw["serial_ports"]:
            self.assertEqual(entry["hardware"], expected, msg=entry["model"])
            self.assertNotIn("signal_lines", entry)
            self.assertNotIn("voltages", entry.get("hardware", {}))
            self.assertEqual(entry["hardware"]["total_pins"], 9)
            self.assertEqual(entry["hardware"]["interfaces"], ["DB9-Male"])
            self.assertEqual(
                [pin["signal"] for pin in entry["hardware"]["pins"]],
                ["DCD", "RXD", "TXD", "DTR", "GND", "DSR", "RTS", "CTS", "RI"],
            )


class DevicesInfoFileTests(unittest.TestCase):
    def test_shipped_file_covers_every_devices_json_model(self):
        devices, error = load_device_file(str(DEVICES_JSON))
        info, info_error = load_devices_info_file(str(DEVICES_INFO_JSON))
        self.assertIsNone(error)
        self.assertIsNone(info_error)
        identify_models = [(d["manufacturer"], d["model"]) for d in devices["devices"]]
        info_models = [(d["manufacturer"], d["model"]) for d in info["devices"]]
        self.assertEqual(identify_models, info_models)
        mb607 = match_device_info(info["devices"], "MUX Wiring", "MB607")
        self.assertEqual(mb607["type"], "Body Control Module")
        self.assertEqual(mb607["hardware"]["interfaces"], ["SIP-Male"])
        self.assertEqual(mb607["hardware"]["total_pins"], 8)
        self.assertEqual(
            [(pin["signal"], pin["pin"], pin["voltage"], pin["current"]) for pin in mb607["hardware"]["pins"]],
            [
                ("TX", 1, "3.3", "20m"),
                ("RX", 2, "3.3", "20m"),
                ("GND", 3, "0.0", "100m"),
                ("PWR", 4, "5.0", "100m"),
                ("nRST", 5, "3.3", "1m"),
                ("NA", 6, "NA", "NA"),
                ("NA", 7, "NA", "NA"),
                ("CH08", 8, "12.6", "50m"),
            ],
        )
        self.assertNotIn("voltages", mb607["hardware"])
        hmp = next(item for item in info["devices"] if item["model"] == "HMP4040")
        self.assertEqual(hmp["hardware"]["interfaces"], ["DB9-Female"])
        self.assertEqual(hmp["hardware"]["total_pins"], 9)
        self.assertEqual(
            [
                (pin["signal"], pin["pin"], pin["voltage"], pin["current"])
                for pin in hmp["hardware"]["pins"]
            ],
            [
                ("NA", 1, "NA", "NA"),
                ("TX", 2, "±12", "NA"),
                ("RX", 3, "±12", "NA"),
                ("NA", 4, "NA", "NA"),
                ("GND", 5, "0.0", "NA"),
                ("NA", 6, "NA", "NA"),
                ("CTS", 7, "±12", "NA"),
                ("RTS", 8, "±12", "NA"),
                ("PWR", 9, "5.0", "400m"),
            ],
        )
        for model in ("SIM7080", "S-Woom32"):
            entry = next(item for item in info["devices"] if item["model"] == model)
            self.assertIn("hardware", entry)
            self.assertIsNone(entry["hardware"])
        self.assertIsNone(match_device_info(info["devices"], "MUX Wiring", "nope"))

    def test_missing_and_invalid_files(self):
        payload, error = load_devices_info_file(str(ROOT / "no_such_devices_info.json"))
        self.assertEqual(payload, {"devices": []})
        self.assertIn("missing", error)
        self.assertIn("no known device attributes", error)
        handle, path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        try:
            with open(path, "w", encoding="utf-8") as out:
                out.write("{not json")
            payload, error = load_devices_info_file(path)
            self.assertEqual(payload, {"devices": []})
            self.assertIn("not valid JSON", error)
        finally:
            os.unlink(path)

    def test_identity_fields_prefer_info_then_devices_json(self):
        info = {
            "manufacturer": "MUX Wiring",
            "model": "MB607",
            "type": "Body Control Module",
            "short_description": "Body Control Module",
            "long_description": "BCM with 7-Inputs 6-Outputs & CAN bus",
        }
        device = {
            "manufacturer": "MUX Wiring",
            "model": "MB607",
            "type": "Body Control Module",
            "short_description": "Body Control Module",
            "long_description": "from devices.json",
        }
        fields = device_identity_fields(info, device, "Revision 1.0 01/01/26")
        self.assertEqual(
            fields,
            {
                "manufacturer": "MUX Wiring",
                "model": "MB607",
                "short_description": "Body Control Module",
            },
        )
        self.assertIsNone(device_identity_fields(None, None))
        self.assertEqual(
            identified_connected_label(info, device, "Revision 1.0 01/01/26"),
            "MUX Wiring MB607 Body Control Module",
        )
        self.assertIsNone(
            identified_connected_label(None, None, "Revision 1.0 01/01/26"),
        )
        appended = dict(device)
        appended["response"] = {"append_response": True, "device_column": "Revision {revision}"}
        self.assertEqual(
            identified_connected_label(info, appended, "Revision 1.01"),
            "MUX Wiring MB607 Body Control Module - Revision 1.01",
        )
        self.assertEqual(
            identified_connected_label(info, appended, ""),
            "MUX Wiring MB607 Body Control Module",
        )

    def test_catalog_identified_labels_cover_shipped_files(self):
        devices, error = load_device_file(str(DEVICES_JSON))
        info, info_error = load_devices_info_file(str(DEVICES_INFO_JSON))
        self.assertIsNone(error)
        self.assertIsNone(info_error)
        labels = catalog_identified_labels(devices, info)
        self.assertIn(
            "MUX Wiring MB607 Body Control Module - Revision 1.01", labels
        )
        self.assertNotIn("MUX Wiring MB607 Body Control Module", labels)
        self.assertIn("SIMCom SIM7080", labels)
        self.assertNotIn("Revision 1.01", labels)
        self.assertTrue(labels)
        self.assertEqual(len(labels), len(set(labels)))
        self.assertGreaterEqual(
            max(len(text) for text in labels),
            len("MUX Wiring MB607 Body Control Module - Revision 1.01"),
        )
        mb607 = next(d for d in devices["devices"] if d["model"] == "MB607")
        self.assertTrue(mb607["sequence"]["identify"]["append_response"])
        self.assertEqual(sample_device_column(mb607), "Revision 1.01")
        for device in devices["devices"]:
            if device["model"] == "MB607":
                continue
            identify = device["sequence"]["identify"] or {}
            self.assertFalse(
                identify.get("append_response", False),
                msg=device["model"],
            )


class BaudSettingsPairingTests(unittest.TestCase):
    def test_two_bauds_share_one_settings_set(self):
        migrated, error = migrate_device(
            {
                "manufacturer": "MUX Wiring",
                "model": "MB607",
                "serial_parameters": {
                    "baud_rates": [460800, 115200],
                    "data_bits": 8,
                    "parity": "None",
                    "stop_bits": 1,
                    "flow_control": "None",
                },
            }
        )
        self.assertIsNone(error)
        profiles = serial_profiles(migrated)
        self.assertEqual([item["baud"] for item in profiles], [460800, 115200])
        self.assertEqual(profiles[0]["bytesize"], profiles[1]["bytesize"])
        self.assertEqual(profiles[0]["parity"], "N")
        self.assertEqual(profiles[1]["stopbits"], 1)
        self.assertEqual(
            ui_settings_from_device(migrated, baud=115200),
            ui_settings_from_device(migrated, baud=460800),
        )

    def test_one_item_list_is_shared_and_two_lists_are_not_a_product(self):
        shared, error = migrate_device(
            {
                "model": "Shared",
                "serial_parameters": {
                    "baud_rates": [460800, 115200],
                    "data_bits": [8],
                    "parity": ["None"],
                    "stop_bits": [1],
                    "flow_control": ["None"],
                },
            }
        )
        self.assertIsNone(error)
        profiles = serial_profiles(shared)
        self.assertEqual(len(profiles), 2)
        self.assertEqual(profiles[0]["bytesize"], 8)
        self.assertEqual(profiles[1]["bytesize"], 8)
        paired, error = migrate_device(
            {
                "manufacturer": "MUX Wiring",
                "model": "MB607",
                "serial_parameters": {
                    "baud_rates": [460800, 115200],
                    "data_bits": [8, 7],
                    "parity": ["None", "Even"],
                    "stop_bits": [1, 2],
                    "flow_control": ["None", "RTS/CTS"],
                },
            }
        )
        self.assertIsNone(error)
        profiles = serial_profiles(paired)
        self.assertEqual(len(profiles), 2)
        self.assertEqual(
            (profiles[0]["bytesize"], profiles[0]["parity"], profiles[0]["stopbits"]),
            (8, "N", 1),
        )
        self.assertEqual(
            (profiles[1]["bytesize"], profiles[1]["parity"], profiles[1]["stopbits"], profiles[1]["flow_control"]),
            (7, "E", 2, "RTS/CTS"),
        )
        again, again_error = migrate_device(paired)
        self.assertIsNone(again_error)
        self.assertEqual(paired["serial_parameters"], again["serial_parameters"])

    def test_wrong_list_length_names_the_device_and_skips_it(self):
        migrated, error = migrate_device(
            {
                "manufacturer": "MUX Wiring",
                "model": "MB607",
                "serial_parameters": {
                    "baud_rates": [460800, 115200],
                    "data_bits": [8, 7, 6],
                },
            }
        )
        self.assertIsNone(migrated)
        self.assertIn("MUX Wiring MB607", error)
        self.assertIn("data_bits", error)
        payload, file_error = migrate_payload(
            {
                "devices": [
                    {"model": "Good", "serial_parameters": {"baud_rates": [9600], "data_bits": 8}},
                    {
                        "manufacturer": "MUX Wiring",
                        "model": "MB607",
                        "serial_parameters": {
                            "baud_rates": [460800, 115200],
                            "stop_bits": [1, 2, 1],
                        },
                    },
                ]
            }
        )
        self.assertIsNone(file_error)
        self.assertEqual([item["model"] for item in payload["devices"]], ["Good"])
        only, only_error = migrate_payload(
            {
                "devices": [
                    {
                        "manufacturer": "MUX Wiring",
                        "model": "MB607",
                        "serial_parameters": {
                            "baud_rates": [460800, 115200],
                            "data_bits": [8, 7, 6],
                        },
                    }
                ]
            }
        )
        self.assertEqual(only["devices"], [])
        self.assertIn("MUX Wiring MB607", only_error)

    def test_devices_info_lists_are_not_paired(self):
        payload, error = migrate_devices_info_payload(
            {
                "devices": [
                    {
                        "manufacturer": "MUX Wiring",
                        "model": "MB607",
                        "serial_parameters": {
                            "baud_rates": [460800, 115200],
                            "data_bits": [8, 7, 6],
                            "flow_control": ["None", "XON/XOFF", "RTS/CTS", "DTR/DSR", "Full"],
                        },
                    }
                ]
            }
        )
        self.assertIsNone(error)
        self.assertEqual(len(payload["devices"]), 1)
        self.assertEqual(
            payload["devices"][0]["serial_parameters"]["data_bits"],
            [8, 7, 6],
        )


if __name__ == "__main__":
    unittest.main()
