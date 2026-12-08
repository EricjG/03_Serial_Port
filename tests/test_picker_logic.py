"""Headless tests for picker rules (no window, no serial port)."""

import unittest

from serial_selector.device_data import STANDARD_BAUD_RATES
from serial_selector.picker_logic import (
    BAUD_SHORT,
    DATA_BITS_CHOICES,
    DEFAULT_PARITY,
    DEVICE_STATUS_IDENTIFIED,
    DEVICE_STATUS_UNIDENTIFIED,
    SCAN_SKIPPED_OPEN,
    FLOW_CHOICES,
    FLOW_XOFF_XON,
    PARITY_CHOICES,
    STOP_BITS_CHOICES,
    UNKNOWN_DEVICE_MESSAGE,
    MODE_AUTOMATIC,
    MODE_MANUAL,
    PORT_STATUS_NO_PORTS,
    apply_device_pick,
    apply_header_button_click,
    apply_known_port_availability,
    auto_port_scan_plan,
    auto_scan_should_publish,
    known_ports_to_probe,
    port_status_change_message,
    status_recheck_due,
    AUTOMATED_SCANNING_LABEL,
    AUTOMATED_SCANS_OFF_LABEL,
    AUTOMATED_TITLE,
    automated_identifying_label,
    automated_scanning_port_label,
    automated_table_is_empty,
    bottom_port_status_fields_from_device,
    bottom_port_status_fields_from_serial_settings,
    bottom_port_status_for_visible_rows,
    bottom_port_status_text,
    format_identify_error,
    format_identify_reply_preview,
    format_port_scan_header,
    format_scan_usb_id,
    FLOW_DTR_DSR,
    FLOW_FULL,
    flow_choice_from_serial_flags,
    flow_menu_values,
    format_flow_letter,
    format_flow_summary,
    serial_flow_kwargs,
    format_serial_frame,
    identify_attempt_message,
    identify_attempt_result,
    check_button_char_width,
    choose_displayed_baud,
    device_identity_key,
    device_message_text,
    device_status_size_samples,
    device_status_text,
    dropdown_ports,
    english_ordinal,
    exit_handoff_payload,
    count_in_use_ports,
    in_use_button_size_text,
    in_use_button_text,
    IN_USE_BUTTON_WIDTH_COUNT,
    grid_ceil_px,
    longest_device_status_text,
    longest_port_status_text,
    status_value_width_px,
    format_baud_label,
    geometry_on_any_screen,
    format_port_display,
    manual_port_driver_label,
    manual_port_dropdown_label,
    manual_port_dropdown_values,
    manual_port_entry_port,
    manual_port_label_map,
    MANUAL_PORT_DRIVER_GAP,
    popdown_list_char_width,
    POPDOWN_LIST_EXTRA_PX,
    format_settings_text,
    format_settings_words,
    format_flow_words,
    parse_baud,
    parse_window_geometry,
    canonical_port_name,
    FLOW_DISPLAY_XON_XOFF,
    SETTINGS_DIALOG_FIELDS,
    format_vid_pid,
    identified_device_message,
    item_baud_settings_match,
    identify_failure_label,
    longest_settings_text,
    natural_port_sort_key,
    normalize_flow_choice,
    open_button_text,
    picker_control_state,
    device_dropdown_label,
    picker_device_label,
    port_combo_display,
    port_combo_values,
    port_event_message,
    port_status_size_samples,
    port_status_text,
    record_identify_failure,
    restored_window_placement,
    record_identify_success,
    select_button_enabled,
    select_handoff_payload,
    settings_choices_for_picker,
    STANDARD_SETTINGS_CHOICES,
    widen_single_settings_choices,
    unique_device_labels,
    unique_labeled_items,
    visible_tree_rows,
)


class UniqueDeviceLabelTests(unittest.TestCase):
    def test_first_copy_stays_plain_later_copies_get_hash_suffix(self):
        self.assertEqual(
            unique_device_labels(
                [
                    "MB607 Module",
                    "MB607 Module",
                    "SIMCom SIM7080",
                    "MB607 Module",
                ]
            ),
            [
                "MB607 Module",
                "MB607 Module (2)",
                "SIMCom SIM7080",
                "MB607 Module (3)",
            ],
        )

    def test_unique_names_are_unchanged(self):
        self.assertEqual(
            unique_device_labels(["A", "B"]),
            ["A", "B"],
        )

    def test_labeled_items_keep_the_matching_payload(self):
        items = [
            {"name": "MB607 Module", "baud": 460800},
            {"name": "MB607 Module", "baud": 115200},
        ]
        labeled = unique_labeled_items(items, lambda item: item["name"])
        self.assertEqual(labeled[0][0], "MB607 Module")
        self.assertEqual(labeled[0][1]["baud"], 460800)
        self.assertEqual(labeled[1][0], "MB607 Module (2)")
        self.assertEqual(labeled[1][1]["baud"], 115200)


class HexVidPidTests(unittest.TestCase):
    def test_vid_pid_are_uppercase_hex_with_0x(self):
        self.assertEqual(format_vid_pid(0x10C4, 0xEA60), "0x10C4:0xEA60")
        self.assertEqual(format_vid_pid(4292, 60000), "0x10C4:0xEA60")
        self.assertEqual(format_vid_pid("4292", "60000"), "0x10C4:0xEA60")
        self.assertEqual(format_vid_pid("0x10C4", "0xEA60"), "0x10C4:0xEA60")

    def test_missing_ids_are_unknown_or_vid_only(self):
        self.assertEqual(format_vid_pid(None, None), "Unknown")
        self.assertEqual(format_vid_pid("Unknown", None), "Unknown")
        self.assertEqual(format_vid_pid(4292, None), "0x10C4")


class SettingsTextTests(unittest.TestCase):
    def test_each_value_joined_with_dashes_and_flow_letter(self):
        self.assertEqual(
            format_settings_text("8", "1", "None", "None"),
            "8 - N - 1 - N",
        )
        self.assertEqual(
            format_settings_text("7", "1", "Even", "RTS/CTS"),
            "7 - E - 1 - R",
        )
        self.assertEqual(
            format_settings_text("8", "2", "None", FLOW_XOFF_XON),
            "8 - N - 2 - X",
        )
        self.assertEqual(
            format_settings_text("8", "1", "Space", "RTS/CTS"),
            "8 - S - 1 - R",
        )
        self.assertEqual(
            format_settings_text("8", "1", "N", "None"),
            "8 - N - 1 - N",
        )

    def test_flow_summary_labels(self):
        self.assertEqual(format_flow_summary("None"), "No Flow")
        self.assertEqual(format_flow_summary(None), "No Flow")
        self.assertEqual(format_flow_summary("RTS/CTS"), "RTS/CTS")
        self.assertEqual(format_flow_summary(FLOW_XOFF_XON), "XON/XOFF")
        self.assertEqual(format_flow_summary("XON/XOFF"), "XON/XOFF")
        self.assertEqual(format_flow_summary("DTR/DSR"), "DTR/DSR")
        self.assertEqual(format_flow_summary(FLOW_DTR_DSR), "DTR/DSR")
        self.assertEqual(format_flow_summary("Full"), "Full")
        self.assertEqual(format_flow_summary("FULL"), "Full")

    def test_settings_field_uses_full_words_and_xon_xoff_display(self):
        self.assertEqual(
            format_settings_words("8", "1", "None", "None"),
            "8 - None - 1 - None",
        )
        self.assertEqual(
            format_settings_words("7", "1", "Even", "RTS/CTS"),
            "7 - Even - 1 - RTS/CTS",
        )
        self.assertEqual(
            format_settings_words("8", "2", "None", FLOW_XOFF_XON),
            "8 - None - 2 - xON/xOFF",
        )
        self.assertEqual(
            format_settings_words("8", "1", "Space", "XON/XOFF"),
            "8 - Space - 1 - xON/xOFF",
        )
        self.assertEqual(format_flow_words(FLOW_XOFF_XON), FLOW_DISPLAY_XON_XOFF)
        self.assertEqual(format_flow_words("XON/XOFF"), "xON/xOFF")
        self.assertEqual(format_flow_words("None"), "None")
        self.assertEqual(format_flow_words("DTR/DSR"), "DTR/DSR")
        self.assertEqual(format_flow_words("Full"), "Full")
        self.assertEqual(
            format_settings_words("8", "1", "None", "DTR/DSR"),
            "8 - None - 1 - DTR/DSR",
        )
        self.assertEqual(
            format_settings_words("8", "1", "None", "Full"),
            "8 - None - 1 - Full",
        )
        self.assertEqual(FLOW_DISPLAY_XON_XOFF, "xON/xOFF")

    def test_flow_letters_are_n_r_x(self):
        self.assertEqual(format_flow_letter("None"), "N")
        self.assertEqual(format_flow_letter(None), "N")
        self.assertEqual(format_flow_letter("RTS/CTS"), "R")
        self.assertEqual(format_flow_letter(FLOW_XOFF_XON), "X")
        self.assertEqual(format_flow_letter("XON/XOFF"), "X")
        self.assertEqual(format_flow_letter("N"), "N")
        self.assertEqual(format_flow_letter("R"), "R")
        self.assertEqual(format_flow_letter("X"), "X")
        self.assertEqual(format_flow_letter("DTR/DSR"), "D")
        self.assertEqual(format_flow_letter("dtr/dsr"), "D")
        self.assertEqual(format_flow_letter("D"), "D")
        self.assertEqual(format_flow_letter("Full"), "F")
        self.assertEqual(format_flow_letter("FULL"), "F")
        self.assertEqual(format_flow_letter("F"), "F")
        self.assertEqual(
            format_settings_text("8", "1", "None", "DTR/DSR"),
            "8 - N - 1 - D",
        )
        self.assertEqual(
            format_settings_text("8", "1", "None", "Full"),
            "8 - N - 1 - F",
        )

    def test_default_parity_is_none(self):
        self.assertEqual(DEFAULT_PARITY, "None")
        self.assertEqual(
            format_settings_text("8", "1", DEFAULT_PARITY, "None"),
            "8 - N - 1 - N",
        )

    def test_dialog_fields_are_data_parity_stop_flow(self):
        self.assertEqual(
            [label for label, _key in SETTINGS_DIALOG_FIELDS],
            ["Data Bits", "Parity", "Stop Bits", "Flow"],
        )


class NaturalPortSortTests(unittest.TestCase):
    def test_com2_before_com10(self):
        ports = ["COM10", "COM2", "COM1", "COM20"]
        self.assertEqual(
            sorted(ports, key=natural_port_sort_key),
            ["COM1", "COM2", "COM10", "COM20"],
        )

    def test_linux_tty_names_sort_naturally(self):
        ports = ["/dev/ttyUSB10", "/dev/ttyUSB2"]
        self.assertEqual(
            sorted(ports, key=natural_port_sort_key),
            ["/dev/ttyUSB2", "/dev/ttyUSB10"],
        )

    def test_display_names_insert_space_before_digits(self):
        self.assertEqual(format_port_display("COM4"), "COM 4")
        self.assertEqual(format_port_display("COM10"), "COM 10")
        self.assertEqual(format_port_display("COM 4"), "COM 4")
        self.assertEqual(format_port_display("no-digits"), "no-digits")
        self.assertEqual(format_port_display(""), "")
        self.assertEqual(format_port_display(None), "")
        self.assertEqual(canonical_port_name("COM 4"), "COM4")
        self.assertEqual(canonical_port_name("COM4"), "COM4")
        self.assertEqual(canonical_port_name("COM10"), "COM10")
        self.assertEqual(canonical_port_name(format_port_display("COM10")), "COM10")
        self.assertEqual(canonical_port_name("no-digits"), "no-digits")
        self.assertEqual(canonical_port_name(""), "")
        self.assertEqual(canonical_port_name(None), "")
        # Non-COM Windows names only lose the display space. No /dev/ prefix.
        self.assertEqual(format_port_display("CNCA0"), "CNCA 0")
        self.assertEqual(canonical_port_name("CNCA 0"), "CNCA0")
        self.assertEqual(canonical_port_name(format_port_display("CNCA0")), "CNCA0")

    def test_linux_display_drops_dev_prefix_and_round_trips(self):
        self.assertEqual(format_port_display("/dev/ttyUSB0"), "ttyUSB 0")
        self.assertEqual(format_port_display("/dev/ttyACM1"), "ttyACM 1")
        self.assertEqual(format_port_display("/dev/ttyUSB10"), "ttyUSB 10")
        self.assertEqual(format_port_display("/dev/ttyS0"), "ttyS 0")
        self.assertEqual(canonical_port_name("ttyUSB 0"), "/dev/ttyUSB0")
        self.assertEqual(canonical_port_name("ttyACM 1"), "/dev/ttyACM1")
        self.assertEqual(canonical_port_name("ttyUSB 10"), "/dev/ttyUSB10")
        # Already a real path, including the old spaced form, stays under /dev/.
        self.assertEqual(canonical_port_name("/dev/ttyUSB0"), "/dev/ttyUSB0")
        self.assertEqual(canonical_port_name("/dev/ttyUSB 0"), "/dev/ttyUSB0")
        self.assertEqual(canonical_port_name("/dev/ttyACM 1"), "/dev/ttyACM1")
        for real in (
            "/dev/ttyUSB0",
            "/dev/ttyACM1",
            "/dev/ttyUSB10",
            "/dev/ttyS0",
            "/dev/rfcomm0",
        ):
            self.assertEqual(canonical_port_name(format_port_display(real)), real)
        # No trailing number: drop /dev/ only, and map that display name back.
        self.assertEqual(format_port_display("/dev/tty"), "tty")
        self.assertEqual(format_port_display("/dev/ttyUSB"), "ttyUSB")
        self.assertEqual(format_port_display("/dev/ttyACM"), "ttyACM")
        self.assertEqual(canonical_port_name("tty"), "/dev/tty")
        self.assertEqual(canonical_port_name("ttyUSB"), "/dev/ttyUSB")
        self.assertEqual(canonical_port_name("ttyACM"), "/dev/ttyACM")
        self.assertEqual(
            canonical_port_name(format_port_display("/dev/tty")), "/dev/tty"
        )
        self.assertEqual(
            canonical_port_name(format_port_display("/dev/ttyUSB")), "/dev/ttyUSB"
        )
        # A /dev/ subdirectory keeps the rest of the path.
        self.assertEqual(format_port_display("/dev/pts/3"), "pts/3")
        self.assertEqual(canonical_port_name("pts/3"), "/dev/pts/3")
        self.assertEqual(
            canonical_port_name(format_port_display("/dev/pts/3")), "/dev/pts/3"
        )
        # Paths that are not under /dev/ keep the directory. Space only.
        sample = "/tmp/serialdemo/ttyUSB0"
        self.assertEqual(format_port_display(sample), "/tmp/serialdemo/ttyUSB 0")
        self.assertEqual(
            canonical_port_name(format_port_display(sample)), sample
        )


class BottomPortStatusTextTests(unittest.TestCase):
    def test_click_shows_just_the_port(self):
        self.assertEqual(bottom_port_status_text("COM8"), "COM 8")
        self.assertEqual(bottom_port_status_text("COM8", "selected"), "COM 8")
        self.assertEqual(bottom_port_status_text("COM256", "closed"), "COM 256")
        self.assertEqual(bottom_port_status_text(None), "")
        self.assertEqual(bottom_port_status_text("No Ports Available"), "")

    def test_identified_and_opened_use_three_spaces_and_letter_settings(self):
        self.assertEqual(
            bottom_port_status_text(
                "COM8", "identified", baud=115200, data_bits=8, parity="N", stop_bits=1
            ),
            "COM 8   115,200   8 - N - 1 - N",
        )
        self.assertEqual(
            bottom_port_status_text(
                "COM8", "opened", baud=460800, data_bits=8, parity="N", stop_bits=1
            ),
            "COM 8   460,800   8 - N - 1 - N",
        )
        self.assertEqual(
            bottom_port_status_text(
                "COM8", "opened", baud=300, data_bits=8, parity="E", stop_bits=1
            ),
            "COM 8   300   8 - E - 1 - N",
        )
        self.assertEqual(
            bottom_port_status_text(
                "COM8", "identified", baud=1200, data_bits=8, parity="None", stop_bits=1
            ),
            "COM 8   1,200   8 - N - 1 - N",
        )
        self.assertEqual(
            bottom_port_status_text(
                "COM8", "opened", baud=9600, data_bits=8, parity="N", stop_bits=1
            ),
            "COM 8   9,600   8 - N - 1 - N",
        )
        self.assertEqual(
            bottom_port_status_text(
                "COM8", "opened", baud=19200, data_bits=8, parity="N", stop_bits=1
            ),
            "COM 8   19,200   8 - N - 1 - N",
        )
        self.assertEqual(
            bottom_port_status_text(
                "COM8", "opened", baud=921600, data_bits=8, parity="N", stop_bits=1
            ),
            "COM 8   921,600   8 - N - 1 - N",
        )
        self.assertEqual(
            bottom_port_status_text(
                "COM8",
                "opened",
                baud=1000000,
                data_bits=8,
                parity="N",
                stop_bits=1,
                flow_control="RTS/CTS",
            ),
            "COM 8   1,000,000   8 - N - 1 - R",
        )
        self.assertEqual(
            bottom_port_status_text(
                "COM8",
                "opened",
                baud=115200,
                data_bits=8,
                parity="N",
                stop_bits=1,
                flow_control=FLOW_XOFF_XON,
            ),
            "COM 8   115,200   8 - N - 1 - X",
        )

    def test_open_failure_label(self):
        self.assertEqual(
            bottom_port_status_text("COM8", "failed"),
            "COM 8 - Failed to open",
        )
        self.assertEqual(
            bottom_port_status_text("COM256", "Failed"),
            "COM 256 - Failed to open",
        )

    def test_fields_helpers_feed_the_same_formatter(self):
        opened = bottom_port_status_fields_from_serial_settings(
            {"baudrate": 115200, "bytesize": 8, "parity": "N", "stopbits": 1}
        )
        self.assertEqual(
            bottom_port_status_text("COM8", "opened", **opened),
            "COM 8   115,200   8 - N - 1 - N",
        )
        device = {
            "serial_parameters": {
                "data_bits": 8,
                "parity": "None",
                "stop_bits": 1,
            }
        }
        identified = bottom_port_status_fields_from_device(device, baud=460800)
        self.assertEqual(
            bottom_port_status_text("COM8", "identified", **identified),
            "COM 8   460,800   8 - N - 1 - N",
        )


class StatusAndMessageTests(unittest.TestCase):
    def test_none_available_when_list_is_empty(self):
        self.assertEqual(port_status_text(False), "None Available")
        self.assertEqual(port_status_text(True, "Available"), "Available")
        self.assertEqual(port_status_text(True, "In Use"), "In Use")
        self.assertEqual(port_status_text(True, "Open"), "Open")
        self.assertEqual(port_status_text(True, "Identified"), "Identified")

    def test_port_and_device_message_lines(self):
        self.assertEqual(port_event_message("COM4", "Closed"), "Port: COM4 is Closed")
        self.assertEqual(port_event_message("COM4", "Open"), "Port: COM4 is Open")
        self.assertEqual(port_event_message(None, "Closed"), "Port: None Available")
        self.assertEqual(
            device_message_text(
                {
                    "manufacturer": "MUX Wiring",
                    "model": "MB607",
                    "short_description": "Body Control Module",
                }
            ),
            "Device: MUX Wiring MB607 Body Control Module",
        )
        self.assertEqual(
            device_message_text({"manufacturer": "SIMCom", "model": "SIM7080"}),
            "Device: SIMCom SIM7080",
        )
        self.assertEqual(device_message_text(None), "Device:")


class IdentifiedDeviceDisplayTests(unittest.TestCase):
    mb607 = {
        "manufacturer": "MUX Wiring",
        "model": "MB607",
        "short_description": "Body Control Module",
    }
    sim = {"manufacturer": "SIMCom", "model": "SIM7080"}

    def test_unknown_until_identify_confirms_the_dropdown_device(self):
        self.assertEqual(
            identified_device_message(None, self.mb607),
            UNKNOWN_DEVICE_MESSAGE,
        )
        self.assertEqual(
            identified_device_message(None, None),
            UNKNOWN_DEVICE_MESSAGE,
        )
        self.assertEqual(
            identified_device_message(self.mb607, self.mb607),
            DEVICE_STATUS_IDENTIFIED,
        )

    def test_other_dropdown_or_other_port_resets_until_that_result_matches(self):
        self.assertEqual(
            identified_device_message(self.mb607, self.sim),
            UNKNOWN_DEVICE_MESSAGE,
        )
        self.assertEqual(
            identified_device_message(self.sim, self.mb607),
            UNKNOWN_DEVICE_MESSAGE,
        )
        self.assertEqual(
            identified_device_message(self.sim, self.sim),
            DEVICE_STATUS_IDENTIFIED,
        )
        self.assertEqual(
            identified_device_message(
                self.mb607,
                self.mb607,
                identified_label="MUX Wiring MB607 Body Control Module",
            ),
            "MUX Wiring MB607 Body Control Module",
        )

    def test_device_status_is_unidentified_until_confirmed(self):
        self.assertEqual(UNKNOWN_DEVICE_MESSAGE, DEVICE_STATUS_UNIDENTIFIED)
        self.assertEqual(
            device_status_text(None, self.mb607),
            DEVICE_STATUS_UNIDENTIFIED,
        )
        self.assertEqual(
            device_status_text(self.mb607, self.mb607),
            DEVICE_STATUS_IDENTIFIED,
        )
        self.assertEqual(
            device_status_text(
                self.mb607,
                self.mb607,
                identified_label="MUX Wiring MB607 Body Control Module",
            ),
            "MUX Wiring MB607 Body Control Module",
        )
        self.assertEqual(
            device_status_text(
                self.mb607,
                self.sim,
                identified_label="MUX Wiring MB607 Body Control Module",
            ),
            DEVICE_STATUS_UNIDENTIFIED,
        )

    def test_identity_key_is_manufacturer_and_model(self):
        self.assertEqual(device_identity_key(self.mb607), ("MUX Wiring", "MB607"))
        self.assertEqual(
            device_identity_key({"manufacturer": "MUX Wiring", "model": "MB607"}),
            device_identity_key(self.mb607),
        )
        self.assertIsNone(device_identity_key({}))
        self.assertIsNone(device_identity_key(None))


class OpenButtonAndControlStateTests(unittest.TestCase):
    def test_open_button_labels(self):
        self.assertEqual(open_button_text("COM4", "available"), "Open")
        self.assertEqual(open_button_text("COM4", "held"), "Close")
        self.assertEqual(open_button_text("COM5", "in_use"), "In Use")
        self.assertEqual(open_button_text(None, "empty"), "Open")

    def test_open_button_text_never_includes_the_port(self):
        for kind in ("available", "held", "in_use", "empty"):
            text = open_button_text("/tmp/serialdemo/ttyUSB0", kind)
            self.assertNotIn("/", text)
            self.assertNotIn("ttyUSB0", text)
            self.assertIn(text, ("Open", "Close", "In Use"))

    def test_empty_list_disables_connection_controls(self):
        state = picker_control_state(has_ports=False)
        self.assertFalse(state["port"])
        self.assertFalse(state["baud"])
        self.assertFalse(state["settings"])
        self.assertFalse(state["open"])
        self.assertFalse(state["device"])
        self.assertFalse(state["identify"])
        self.assertFalse(state["select"])
        self.assertEqual(state["open_label"], "Open")
        self.assertEqual(state["status"], "None Available")
        empty_rows = visible_tree_rows([], include_in_use=False)
        empty_state = picker_control_state(
            has_ports=not automated_table_is_empty(empty_rows)
        )
        self.assertFalse(empty_state["open"])
        self.assertFalse(empty_state["select"])

    def test_open_port_locks_settings_and_enables_identify(self):
        state = picker_control_state(
            has_ports=True,
            selected_port="COM4",
            port_status="Open",
            held=True,
        )
        self.assertFalse(state["port"])
        self.assertFalse(state["baud"])
        self.assertFalse(state["settings"])
        self.assertTrue(state["open"])
        self.assertEqual(state["open_label"], "Close")
        self.assertTrue(state["device"])
        self.assertTrue(state["identify"])
        self.assertTrue(state["select"])

    def test_in_use_port_grays_open_and_blocks_identify(self):
        state = picker_control_state(
            has_ports=True,
            selected_port="COM5",
            port_status="In Use",
            held=False,
        )
        self.assertTrue(state["port"])
        self.assertFalse(state["open"])
        self.assertEqual(state["open_label"], "In Use")
        self.assertFalse(state["identify"])
        self.assertTrue(state["select"])

    def test_available_port_can_open_but_not_identify(self):
        state = picker_control_state(
            has_ports=True,
            selected_port="COM4",
            port_status="Available",
            held=False,
        )
        self.assertTrue(state["port"])
        self.assertTrue(state["baud"])
        self.assertTrue(state["settings"])
        self.assertTrue(state["open"])
        self.assertEqual(state["open_label"], "Open")
        self.assertTrue(state["device"])
        self.assertFalse(state["identify"])
        self.assertTrue(state["select"])


class AutoRepeatAndPortListTests(unittest.TestCase):
    def test_in_use_button_checks_in_use_and_clears_auto_scans(self):
        self.assertEqual(
            apply_header_button_click(False, True, True, "in_use"),
            (True, False, False),
        )
        self.assertEqual(
            apply_header_button_click(True, True, False, "in_use"),
            (True, False, False),
        )

    def test_scan_ports_button_leaves_in_use_and_clears_auto_scans(self):
        self.assertEqual(
            apply_header_button_click(True, True, True, "scan_ports"),
            (True, False, False),
        )
        self.assertEqual(
            apply_header_button_click(False, True, True, "scan_ports"),
            (False, False, False),
        )

    def test_scan_devices_button_leaves_in_use_and_clears_auto_scans(self):
        self.assertEqual(
            apply_header_button_click(True, False, True, "scan_devices"),
            (True, False, False),
        )
        self.assertEqual(
            apply_header_button_click(False, True, True, "scan_devices"),
            (False, False, False),
        )

    def test_dropdown_hides_in_use_unless_requested(self):
        rows = [
            ("Available", "COM10"),
            ("In Use", "COM5"),
            ("Identified", "COM2"),
            ("Open", "COM4"),
        ]
        self.assertEqual(
            dropdown_ports(rows, include_in_use=False),
            ["COM2", "COM4", "COM10"],
        )
        self.assertEqual(
            dropdown_ports(rows, include_in_use=True),
            ["COM2", "COM4", "COM5", "COM10"],
        )
        self.assertEqual(
            dropdown_ports(rows, include_in_use=False, extra=("COM5",)),
            ["COM2", "COM4", "COM5", "COM10"],
        )

    def test_tree_rows_sort_by_status_then_natural_port(self):
        rows = [
            ("Available", "COM10", "id"),
            ("Available", "COM2", "id"),
            ("In Use", "COM5", "id"),
            ("Identified", "COM4", "id"),
        ]
        visible = visible_tree_rows(rows, include_in_use=False)
        self.assertEqual([row[1] for row in visible], ["COM4", "COM2", "COM10"])
        visible_all = visible_tree_rows(rows, include_in_use=True)
        self.assertEqual([row[1] for row in visible_all], ["COM4", "COM2", "COM10", "COM5"])


class InUseButtonCountTests(unittest.TestCase):
    rows = (
        ("Available", "COM10", "id"),
        ("In Use", "COM5", "id"),
        ("In Use", "COM7", "id"),
        ("In Use", "COM8", "id"),
        ("Identified", "COM2", "id"),
        ("Open", "COM4", "id"),
    )

    def test_label_is_in_use_x_then_digits_no_space(self):
        self.assertEqual(in_use_button_text(0), "In Use x0")
        self.assertEqual(in_use_button_text(3), "In Use x3")
        self.assertEqual(in_use_button_text(12), "In Use x12")
        self.assertEqual(in_use_button_text(99), "In Use x99")
        self.assertNotIn("x ", in_use_button_text(3))
        self.assertNotIn("x ", in_use_button_text(12))

    def test_invalid_or_negative_count_is_x0(self):
        self.assertEqual(in_use_button_text(None), "In Use x0")
        self.assertEqual(in_use_button_text(""), "In Use x0")
        self.assertEqual(in_use_button_text("nope"), "In Use x0")
        self.assertEqual(in_use_button_text(-1), "In Use x0")

    def test_count_uses_full_list_not_visible_rows(self):
        self.assertEqual(count_in_use_ports(self.rows), 3)
        self.assertEqual(count_in_use_ports([]), 0)
        self.assertEqual(count_in_use_ports(None), 0)
        hidden = visible_tree_rows(self.rows, include_in_use=False)
        self.assertEqual([row[0] for row in hidden].count("In Use"), 0)
        self.assertEqual(
            count_in_use_ports(self.rows),
            count_in_use_ports(visible_tree_rows(self.rows, include_in_use=True)),
        )
        self.assertNotEqual(count_in_use_ports(self.rows), count_in_use_ports(hidden))

    def test_count_ignores_open_available_identified(self):
        rows = (
            ("Available", "COM1"),
            ("Open", "COM2"),
            ("Identified", "COM3"),
        )
        self.assertEqual(count_in_use_ports(rows), 0)
        self.assertEqual(in_use_button_text(count_in_use_ports(rows)), "In Use x0")

    def test_size_text_covers_two_digit_counts(self):
        self.assertEqual(IN_USE_BUTTON_WIDTH_COUNT, 99)
        self.assertEqual(in_use_button_size_text(), "In Use x99")
        self.assertGreaterEqual(
            len(in_use_button_size_text()), len(in_use_button_text(0))
        )
        self.assertGreaterEqual(
            len(in_use_button_size_text()), len(in_use_button_text(12))
        )
        avg = 7
        sized = check_button_char_width(
            len(in_use_button_size_text()) * avg, 26, 4, avg
        )
        for count in (0, 3, 12, 99):
            need = check_button_char_width(
                len(in_use_button_text(count)) * avg, 26, 4, avg
            )
            self.assertGreaterEqual(sized, need)


class CheckButtonWidthTests(unittest.TestCase):
    def test_linux_checkbox_needs_more_chars_than_windows(self):
        text_px, gap_px, avg = 70, 4, 7
        linux = check_button_char_width(text_px, 26, gap_px, avg, extra_pad_px=4)
        windows = check_button_char_width(text_px, 13, gap_px, avg, extra_pad_px=4)
        self.assertGreater(linux, windows)
        self.assertEqual(linux, 15)  # 26 + 4 + 70 + 4 = 104; ceil(104/7) = 15
        self.assertEqual(windows, 13)  # 13 + 4 + 70 + 4 = 91; ceil(91/7) = 13

    def test_width_covers_checkbox_gap_and_label(self):
        avg = 7
        chars = check_button_char_width(80, 26, 4, avg, extra_pad_px=4)
        self.assertGreaterEqual(chars * avg, 26 + 4 + 80)

    def test_zero_checkbox_still_fits_the_label(self):
        self.assertEqual(check_button_char_width(21, 0, 0, 7, extra_pad_px=0), 4)
        self.assertEqual(check_button_char_width(7, 0, 0, 7, extra_pad_px=0), 4)


class SlideOptionListTests(unittest.TestCase):
    def test_data_stop_parity_flow_match_slide_3(self):
        self.assertEqual(DATA_BITS_CHOICES, ("8", "7", "6", "5"))
        self.assertEqual(STOP_BITS_CHOICES, ("1", "2"))
        self.assertEqual(PARITY_CHOICES, ("None", "Odd", "Even", "Mark", "Space"))
        self.assertEqual(
            FLOW_CHOICES,
            ("None", "xOff/xOn", "RTS/CTS", "DTR/DSR", "Full"),
        )
        self.assertEqual(
            flow_menu_values(),
            ("None", "xON/xOFF", "RTS/CTS", "DTR/DSR", "Full"),
        )
        # JSON still stores XON/XOFF. The menu shows xON/xOFF. The token stays xOff/xOn.
        chip_flow = settings_choices_for_picker(
            device={
                "serial_parameters": {
                    "flow_control": ["None", "XON/XOFF", "RTS/CTS"],
                }
            }
        )["flow_control"]
        self.assertEqual(chip_flow, ("None", "xOff/xOn", "RTS/CTS"))
        self.assertEqual(
            flow_menu_values(chip_flow),
            ("None", "xON/xOFF", "RTS/CTS"),
        )
        self.assertEqual(FLOW_DTR_DSR, "DTR/DSR")
        self.assertEqual(FLOW_FULL, "Full")
        self.assertNotIn("1.5", STOP_BITS_CHOICES)
        self.assertNotIn("DSR/DTR", FLOW_CHOICES)
        self.assertNotIn("XON/XOFF", FLOW_CHOICES)
        self.assertNotIn("xON/xOFF", FLOW_CHOICES)

    def test_unknown_port_without_identified_device_uses_slide_settings_lists(self):
        expected = {
            "data_bits": DATA_BITS_CHOICES,
            "stop_bits": STOP_BITS_CHOICES,
            "parity": PARITY_CHOICES,
            "flow_control": FLOW_CHOICES,
        }
        self.assertEqual(STANDARD_SETTINGS_CHOICES, expected)
        self.assertEqual(
            settings_choices_for_picker(device=None, uart_ic=None),
            expected,
        )
        chip = {
            "serial_parameters": {
                "data_bits": [7, 8],
                "stop_bits": [1],
                "parity": ["None", "Even"],
                "flow_control": ["None", "XON/XOFF"],
            }
        }
        self.assertEqual(
            settings_choices_for_picker(device=None, uart_ic=chip),
            expected,
        )
        unknown = {
            "manufacturer": "Unknown",
            "model": "Port",
            "vid": "0x0000",
            "pid": "0x0000",
            "serial_parameters": {
                "data_bits": [8, 7, 6, 5],
                "stop_bits": [1, 2],
                "parity": ["None", "Odd", "Even", "Mark", "Space"],
                "flow_control": ["None", "XON/XOFF", "RTS/CTS", "DTR/DSR", "Full"],
            },
        }
        self.assertEqual(
            settings_choices_for_picker(device=None, uart_ic=unknown),
            expected,
        )
        custom_unknown = {
            "vid": "0x0000",
            "pid": "0x0000",
            "serial_parameters": {
                "data_bits": [8],
                "stop_bits": [1],
                "parity": ["None"],
                "flow_control": ["None", "XON/XOFF"],
            },
        }
        self.assertEqual(
            settings_choices_for_picker(device=None, uart_ic=custom_unknown),
            {
                "data_bits": ("8",),
                "stop_bits": ("1",),
                "parity": ("None",),
                "flow_control": ("None", "xOff/xOn"),
            },
        )

    def test_one_stored_value_does_not_replace_the_menu(self):
        # What an identified MB607 record produces: one operating point.
        collapsed = {
            "data_bits": ("8",),
            "stop_bits": ("1",),
            "parity": ("None",),
            "flow_control": ("None",),
        }
        widened = widen_single_settings_choices(
            collapsed, STANDARD_SETTINGS_CHOICES
        )
        self.assertEqual(widened["data_bits"], DATA_BITS_CHOICES)
        self.assertEqual(widened["stop_bits"], STOP_BITS_CHOICES)
        self.assertEqual(widened["parity"], PARITY_CHOICES)
        self.assertEqual(widened["flow_control"], FLOW_CHOICES)
        self.assertNotEqual(widened["parity"], ("None",))
        # Two or more entries are a real allowed set.
        kept = widen_single_settings_choices(
            {
                "data_bits": ("8",),
                "parity": ("None", "Odd"),
                "stop_bits": ("1", "2"),
                "flow_control": ("None", "xOff/xOn"),
            },
            STANDARD_SETTINGS_CHOICES,
        )
        self.assertEqual(kept["data_bits"], DATA_BITS_CHOICES)
        self.assertEqual(kept["parity"], ("None", "Odd"))
        self.assertEqual(kept["flow_control"], ("None", "xOff/xOn"))

    def test_identified_device_settings_lists_win_on_unknown_port(self):
        device = {
            "serial_parameters": {
                "data_bits": [8],
                "stop_bits": [1, 2],
                "parity": ["None", "Odd"],
                "flow_control": ["None", "XON/XOFF"],
            }
        }
        self.assertEqual(
            settings_choices_for_picker(device=device, uart_ic=None),
            {
                "data_bits": ("8",),
                "stop_bits": ("1", "2"),
                "parity": ("None", "Odd"),
                "flow_control": ("None", "xOff/xOn"),
            },
        )

    def test_typical_speeds_drop_600(self):
        values = [value for value, _label in BAUD_SHORT]
        self.assertNotIn(600, values)
        self.assertEqual(values[0], 300)
        self.assertEqual(values[1], 1200)
        self.assertEqual(format_baud_label(115200), "115,200")
        self.assertEqual(format_baud_label(460800), "460,800")
        self.assertEqual(format_baud_label(600), "600")
        self.assertEqual(format_baud_label(1000000), "1,000,000")
        self.assertEqual(format_baud_label("9,600"), "9,600")
        self.assertNotIn("K", format_baud_label(115200))
        self.assertEqual(tuple(value for value, _label in BAUD_SHORT), STANDARD_BAUD_RATES)

    def test_parse_baud_strips_commas_and_accepts_k_shorthand(self):
        self.assertEqual(parse_baud("115,200"), 115200)
        self.assertEqual(parse_baud("9,600"), 9600)
        self.assertEqual(parse_baud("1,000,000"), 1000000)
        self.assertEqual(parse_baud("300"), 300)
        self.assertEqual(parse_baud(115200), 115200)
        self.assertEqual(parse_baud("115.2K"), 115200)
        self.assertEqual(parse_baud("9.6K"), 9600)
        self.assertEqual(parse_baud("  19,200  "), 19200)

    def test_serial_flow_kwargs_for_each_choice(self):
        expected = {
            "None": {"rtscts": False, "dsrdtr": False, "xonxoff": False},
            "RTS/CTS": {"rtscts": True, "dsrdtr": False, "xonxoff": False},
            "DTR/DSR": {"rtscts": False, "dsrdtr": True, "xonxoff": False},
            "xOff/xOn": {"rtscts": False, "dsrdtr": False, "xonxoff": True},
            "xON/xOFF": {"rtscts": False, "dsrdtr": False, "xonxoff": True},
            "XON/XOFF": {"rtscts": False, "dsrdtr": False, "xonxoff": True},
            "Full": {"rtscts": True, "dsrdtr": True, "xonxoff": False},
        }
        for flow, flags in expected.items():
            self.assertEqual(serial_flow_kwargs(flow), flags, flow)
        self.assertEqual(serial_flow_kwargs(None), expected["None"])

    def test_serial_flags_reverse_to_flow_choice(self):
        self.assertEqual(flow_choice_from_serial_flags({}), "None")
        self.assertEqual(
            flow_choice_from_serial_flags(
                {"rtscts": False, "dsrdtr": False, "xonxoff": False}
            ),
            "None",
        )
        self.assertEqual(
            flow_choice_from_serial_flags({"rtscts": True}),
            "RTS/CTS",
        )
        self.assertEqual(
            flow_choice_from_serial_flags({"dsrdtr": True}),
            "DTR/DSR",
        )
        self.assertEqual(
            flow_choice_from_serial_flags({"xonxoff": True}),
            "xOff/xOn",
        )
        self.assertEqual(
            flow_choice_from_serial_flags({"rtscts": True, "dsrdtr": True}),
            "Full",
        )
        self.assertEqual(
            flow_choice_from_serial_flags(
                {"rtscts": True, "dsrdtr": True, "xonxoff": True}
            ),
            "Full",
        )
        opened = bottom_port_status_fields_from_serial_settings(
            {
                "baudrate": 9600,
                "bytesize": 8,
                "parity": "N",
                "stopbits": 1,
                "rtscts": True,
                "dsrdtr": True,
                "xonxoff": False,
            }
        )
        self.assertEqual(opened["flow_control"], "Full")
        self.assertEqual(
            bottom_port_status_text("COM8", "opened", **opened),
            "COM 8   9,600   8 - N - 1 - F",
        )

    def test_flow_aliases_map_to_xoff_xon(self):
        self.assertEqual(normalize_flow_choice("xOff/xOn"), "xOff/xOn")
        self.assertEqual(normalize_flow_choice("XON/XOFF"), "xOff/xOn")
        self.assertEqual(normalize_flow_choice("xON/xOFF"), "xOff/xOn")
        self.assertEqual(normalize_flow_choice("DSR/DTR"), "None")
        self.assertEqual(normalize_flow_choice("DTR/DSR"), "DTR/DSR")
        self.assertEqual(normalize_flow_choice("dtr/dsr"), "DTR/DSR")
        self.assertEqual(normalize_flow_choice("Full"), "Full")
        self.assertEqual(normalize_flow_choice("full"), "Full")
        self.assertEqual(normalize_flow_choice(None), "None")

    def test_longest_settings_fits_xon_xoff(self):
        longest = longest_settings_text()
        self.assertEqual(longest, "8 - Space - 1 - xON/xOFF")
        self.assertEqual(len(longest), len("8 - Space - 2 - xON/xOFF"))
        self.assertGreater(len(longest), len("8 - None - 1 - None"))
        self.assertIn("xON/xOFF", longest)

    def test_device_dropdown_uses_slide_format(self):
        mb607 = {
            "manufacturer": "MUX Wiring",
            "model": "MB607",
            "long_description": "BCM with 7-Inputs 6-Outputs & CAN bus",
        }
        self.assertEqual(
            picker_device_label(mb607, "115,200"),
            "MUX Wiring  MB607  115,200 Baud",
        )
        self.assertEqual(
            picker_device_label(
                {"manufacturer": "SIMCom", "model": "SIM7080"},
                "115,200",
            ),
            "SIMCom  SIM7080  115,200 Baud",
        )
        shared = {
            "data_bits": "8",
            "stop_bits": "1",
            "parity": "None",
            "flow_control": "None",
        }
        self.assertEqual(
            device_dropdown_label(mb607, "460,800", shared),
            "MUX Wiring  MB607  460,800 Baud  (8 - None - 1 - None)",
        )
        self.assertEqual(
            device_dropdown_label(
                mb607,
                "115,200",
                {
                    "data_bits": "7",
                    "stop_bits": "2",
                    "parity": "Even",
                    "flow_control": "RTS/CTS",
                },
            ),
            "MUX Wiring  MB607  115,200 Baud  (7 - Even - 2 - RTS/CTS)",
        )
        self.assertEqual(
            device_dropdown_label(
                mb607,
                "9,600",
                {
                    "data_bits": "8",
                    "stop_bits": "1",
                    "parity": "None",
                    "flow_control": "xOff/xOn",
                },
            ),
            "MUX Wiring  MB607  9,600 Baud  (8 - None - 1 - xON/xOFF)",
        )


class LayoutTokenTests(unittest.TestCase):
    def test_iris_grid_and_control_sizes(self):
        import sys
        from unittest.mock import MagicMock

        sys.modules.setdefault("tkinter", MagicMock())
        sys.modules.setdefault("tkinter.ttk", MagicMock())
        sys.modules.setdefault("tkinter.font", MagicMock())
        sys.modules.setdefault("serial", MagicMock())
        sys.modules.setdefault("serial.tools", MagicMock())
        sys.modules.setdefault("serial.tools.list_ports", MagicMock())
        from serial_port_app import (
            BAUD_COMBO_CHARS,
            BAUD_COMBO_WIDTH_SCALE,
            ICON_PNG_SIZES,
            LONGEST_PORT_SAMPLE,
            PICKER_COMBOBOX_ARROWSIZE,
            PICKER_COMBOBOX_STYLE,
            UI_BTN_W,
            UI_CONTROL_H,
            UI_GAP,
            UI_GROUP_GAP,
            UI_ORANGE_BORDER,
            UI_OUTLINE,
            UI_PAD,
            UI_TITLE_H,
            UI_TREE_CELL_PAD,
            UI_TREE_COL_WIDTHS,
            UI_TREE_PORT_SAMPLE,
            UI_TREE_MIN_ROWS,
            UI_TREE_ROWS,
            picker_combobox_layout_element_names,
        )

        self.assertEqual(UI_PAD, 8)
        self.assertEqual(UI_GAP, 8)
        self.assertEqual(UI_GROUP_GAP, 16)
        self.assertEqual(UI_CONTROL_H, 24)
        self.assertEqual(UI_BTN_W, 96)
        self.assertEqual(UI_TITLE_H, 28)
        self.assertEqual(UI_ORANGE_BORDER, 3)
        self.assertEqual(UI_OUTLINE, "#A0A0A0")
        self.assertEqual(UI_TREE_ROWS, 6)
        self.assertEqual(UI_TREE_MIN_ROWS, 2)
        self.assertEqual(UI_TREE_CELL_PAD, 2)
        self.assertEqual(
            UI_TREE_COL_WIDTHS,
            {"Status": 80, "Port #": 72, "ID/Baud": 110},
        )
        self.assertLess(UI_TREE_COL_WIDTHS["Port #"], 170)
        self.assertEqual(LONGEST_PORT_SAMPLE, "/tmp/serialdemo/ttyUSB0")
        self.assertEqual(BAUD_COMBO_CHARS, 9)
        self.assertEqual(BAUD_COMBO_WIDTH_SCALE, 1.5)
        self.assertEqual(ICON_PNG_SIZES, (16, 24, 32, 48, 256))
        self.assertEqual(int(round(80 * BAUD_COMBO_WIDTH_SCALE)), 120)
        self.assertEqual(UI_TREE_PORT_SAMPLE, "COM 99")
        self.assertEqual(PICKER_COMBOBOX_STYLE["borderwidth"], 0)
        self.assertEqual(PICKER_COMBOBOX_STYLE["relief"], "flat")
        self.assertEqual(PICKER_COMBOBOX_STYLE["background"], "#FFFFFF")
        self.assertEqual(PICKER_COMBOBOX_STYLE["bordercolor"], "#FFFFFF")
        self.assertEqual(PICKER_COMBOBOX_STYLE["lightcolor"], "#FFFFFF")
        self.assertEqual(PICKER_COMBOBOX_STYLE["darkcolor"], "#FFFFFF")
        self.assertEqual(PICKER_COMBOBOX_ARROWSIZE, UI_CONTROL_H // 2)
        self.assertEqual(PICKER_COMBOBOX_STYLE["arrowsize"], PICKER_COMBOBOX_ARROWSIZE)
        names = picker_combobox_layout_element_names()
        self.assertNotIn("Combobox.downarrow", names)
        self.assertNotIn("Combobox.field", names)
        self.assertNotIn("Combobox.rightdownarrow", names)
        self.assertIn("Picker.Combobox.downarrow", names)
        self.assertIn("Picker.Combobox.field", names)
        self.assertIn("Picker.Combobox.textarea", names)
        self.assertEqual(grid_ceil_px(1, 8), 8)
        self.assertEqual(grid_ceil_px(64, 8), 64)
        self.assertEqual(grid_ceil_px(65, 8), 72)
        # Nothing Identified at 80px + padx 4*2 + outline 1*2 + 8px slack = 98 → 104
        self.assertEqual(
            status_value_width_px(80, padx=4, border=0, highlight=1, grid=8, slack=8),
            104,
        )
        self.assertGreater(
            status_value_width_px(80, padx=4, highlight=1, slack=8),
            80,
        )
        self.assertEqual(
            status_value_width_px(80, padx=4, highlight=1, slack=8) % 8,
            0,
        )


class IdentifyFailureOrdinalTests(unittest.TestCase):
    def test_failed_then_english_ordinals(self):
        self.assertEqual(identify_failure_label(1), "Failed")
        self.assertEqual(identify_failure_label(2), "2nd Failure")
        self.assertEqual(identify_failure_label(3), "3rd Failure")
        self.assertEqual(identify_failure_label(4), "4th Failure")
        self.assertEqual(identify_failure_label(11), "11th Failure")
        self.assertEqual(identify_failure_label(21), "21st Failure")
        self.assertEqual(identify_failure_label(22), "22nd Failure")
        self.assertEqual(identify_failure_label(23), "23rd Failure")

    def test_status_fields_size_to_longest_visible_value(self):
        samples = device_status_size_samples()
        self.assertEqual(longest_device_status_text(), max(samples, key=len))
        self.assertGreaterEqual(len(longest_device_status_text()), len("Identified"))
        self.assertGreaterEqual(len(longest_device_status_text()), len("Nothing Identified"))
        self.assertGreaterEqual(len(longest_device_status_text()), len("10th Failure"))
        self.assertGreaterEqual(len(longest_device_status_text()), len("11th Failure"))
        self.assertEqual(
            longest_port_status_text(),
            max(port_status_size_samples(), key=len),
        )
        self.assertIn("COM 256 - Failed to open", port_status_size_samples())
        self.assertIn("COM 8   115,200   8 - N - 1 - N", port_status_size_samples())
        self.assertIn("No Ports available", port_status_size_samples())
        self.assertGreaterEqual(
            len(longest_port_status_text()),
            len("COM 256 - Failed to open"),
        )
        for word in (
            "Nothing Identified",
            "Identified",
            "3rd Failure",
            "Unknown Device",
        ):
            self.assertIn(word, samples)

    def test_size_samples_include_device_labels(self):
        label = "MUX Wiring MB607 Body Control Module"
        samples = device_status_size_samples(label)
        self.assertIn(label, samples)
        self.assertIn("Nothing Identified", samples)
        self.assertIn("Identified", samples)
        self.assertEqual(longest_device_status_text(label), label)

    def test_ordinal_helper_teen_and_twenty_cases(self):
        self.assertEqual(english_ordinal(1), "1st")
        self.assertEqual(english_ordinal(2), "2nd")
        self.assertEqual(english_ordinal(3), "3rd")
        self.assertEqual(english_ordinal(4), "4th")
        self.assertEqual(english_ordinal(11), "11th")
        self.assertEqual(english_ordinal(12), "12th")
        self.assertEqual(english_ordinal(13), "13th")
        self.assertEqual(english_ordinal(21), "21st")
        self.assertEqual(english_ordinal(22), "22nd")
        self.assertEqual(english_ordinal(23), "23rd")
        self.assertEqual(english_ordinal(24), "24th")

    def test_identify_success_clears_the_count(self):
        mb607 = {"manufacturer": "MUX Wiring", "model": "MB607"}
        result = record_identify_success(mb607)
        self.assertEqual(result["device_status"], DEVICE_STATUS_IDENTIFIED)
        self.assertEqual(result["fail_count"], 0)
        self.assertEqual(result["fail_key"], ("MUX Wiring", "MB607"))

    def test_identify_failures_accumulate_for_the_same_device(self):
        mb607 = {"manufacturer": "MUX Wiring", "model": "MB607"}
        first = record_identify_failure(mb607, 0, None)
        self.assertEqual(first["device_status"], "Failed")
        self.assertEqual(first["fail_count"], 1)
        second = record_identify_failure(mb607, first["fail_count"], first["fail_key"])
        self.assertEqual(second["device_status"], "2nd Failure")
        third = record_identify_failure(mb607, second["fail_count"], second["fail_key"])
        self.assertEqual(third["device_status"], "3rd Failure")
        self.assertTrue(third["port_status_unchanged"])

    def test_device_status_shows_failure_until_identified(self):
        mb607 = {"manufacturer": "MUX Wiring", "model": "MB607"}
        self.assertEqual(
            device_status_text(None, mb607, fail_count=2, fail_key=("MUX Wiring", "MB607")),
            "2nd Failure",
        )
        self.assertEqual(
            device_status_text(mb607, mb607, fail_count=2, fail_key=("MUX Wiring", "MB607")),
            DEVICE_STATUS_IDENTIFIED,
        )


class DevicePickSideEffectTests(unittest.TestCase):
    mb607 = {
        "manufacturer": "MUX Wiring",
        "model": "MB607",
        "serial_parameters": {"baud_rates": [460800, 115200]},
    }
    sim = {"manufacturer": "SIMCom", "model": "SIM7080"}

    def test_pick_does_not_change_baud_settings_or_port_status(self):
        result = apply_device_pick(
            ("SIMCom", "SIM7080"),
            self.mb607,
            baud="115,200",
            settings="8 - N - 1 - N",
            port_status="Opened",
            identified_device=None,
            fail_count=3,
            fail_key=("SIMCom", "SIM7080"),
        )
        self.assertEqual(result["baud"], "115,200")
        self.assertEqual(result["settings"], "8 - N - 1 - N")
        self.assertEqual(result["port_status"], "Opened")
        self.assertEqual(result["device_status"], DEVICE_STATUS_UNIDENTIFIED)
        self.assertEqual(result["fail_count"], 0)
        self.assertEqual(result["fail_key"], ("MUX Wiring", "MB607"))
        self.assertTrue(result["refresh_baud_list"])
        self.assertFalse(result["apply_baud"])
        self.assertFalse(result["apply_settings"])
        self.assertFalse(result["mark_port_unknown"])

    def test_manual_mode_does_not_apply_port_settings(self):
        result = apply_device_pick(
            ("SIMCom", "SIM7080"),
            self.mb607,
            baud="115,200",
            settings="8 - N - 1 - N",
            port_status="Opened",
            mode=MODE_MANUAL,
        )
        self.assertFalse(result["apply_baud"])
        self.assertFalse(result["apply_settings"])
        self.assertEqual(result["baud"], "115,200")
        self.assertEqual(result["settings"], "8 - N - 1 - N")

    def test_automatic_mode_may_apply_device_settings(self):
        result = apply_device_pick(
            ("SIMCom", "SIM7080"),
            self.mb607,
            baud="115,200",
            settings="8 - N - 1 - N",
            port_status="Opened",
            mode=MODE_AUTOMATIC,
        )
        self.assertTrue(result["apply_baud"])
        self.assertTrue(result["apply_settings"])
        self.assertEqual(result["baud"], "115,200")
        self.assertEqual(result["port_status"], "Opened")
        self.assertFalse(result["mark_port_unknown"])

    def test_same_device_pick_keeps_failure_count(self):
        result = apply_device_pick(
            ("MUX Wiring", "MB607"),
            self.mb607,
            baud="9600",
            settings="8 - N - 1 - N",
            port_status="Opened",
            fail_count=2,
            fail_key=("MUX Wiring", "MB607"),
        )
        self.assertEqual(result["fail_count"], 2)
        self.assertEqual(result["device_status"], "2nd Failure")
        self.assertEqual(result["port_status"], "Opened")


class IdentifyAttemptMessageTests(unittest.TestCase):
    mb607 = {"manufacturer": "MUX Wiring", "model": "MB607"}
    sim = {"manufacturer": "SIMCom", "model": "SIM7080"}

    def test_frame_is_classic_8n1(self):
        self.assertEqual(format_serial_frame(8, "N", 1), "8N1")
        self.assertEqual(format_serial_frame(8, "None", 1), "8N1")
        self.assertEqual(format_serial_frame(7, "Even", 2), "7E2")

    def test_scan_usb_id_uses_slash_and_missing_labels(self):
        self.assertEqual(format_scan_usb_id(0x10C4, 0xEA60), "0x10C4/0xEA60")
        self.assertEqual(format_scan_usb_id("0x10C4:0xEA60"), "0x10C4/0xEA60")
        self.assertEqual(format_scan_usb_id("0x0403"), "0x0403")
        self.assertEqual(format_scan_usb_id(None), "no USB ID")
        self.assertEqual(format_scan_usb_id(None, empty="any"), "any")

    def test_port_header_shows_vid_pid_or_no_usb_id(self):
        self.assertEqual(
            format_port_scan_header("COM8", 0x10C4, 0xEA60),
            "Port: COM8 (0x10C4/0xEA60)",
        )
        self.assertEqual(
            format_port_scan_header("COM3"),
            "Port: COM3 (no USB ID)",
        )

    def test_device_line_matches_eric_layout(self):
        self.assertEqual(
            identify_attempt_message(
                self.sim, 115200, "8N1", "0x0403", skipped_vid_pid=True
            ),
            "Device: SIMCom SIM7080 115200 8N1 (0x0403): "
            "Skipped, port ID doesn't match",
        )
        self.assertEqual(
            identify_attempt_message(
                self.mb607, 460800, "8N1", "0x10C4/0xEA60", reply=""
            ),
            "Device: MUX Wiring MB607 460800 8N1 (0x10C4/0xEA60): No response",
        )
        self.assertEqual(
            identify_attempt_message(
                self.mb607, 115200, "8N1", "0x10C4/0xEA60", matched=True
            ),
            "Device: MUX Wiring MB607 115200 8N1 (0x10C4/0xEA60): Matched",
        )

    def test_results_cover_skip_empty_mismatch_and_error(self):
        self.assertEqual(
            identify_attempt_result(skipped_vid_pid=True),
            "Skipped, port ID doesn't match",
        )
        self.assertEqual(SCAN_SKIPPED_OPEN, "Skipped, port is Open")
        self.assertEqual(identify_attempt_result(matched=True), "Matched")
        self.assertEqual(identify_attempt_result(reply=""), "No response")
        self.assertEqual(identify_attempt_result(reply=None), "No response")
        self.assertEqual(
            identify_attempt_result(reply="RevPK nope"),
            "No match: 'RevPK nope'",
        )
        self.assertEqual(
            identify_attempt_result(error="port busy"),
            "Error: port busy",
        )
        self.assertEqual(format_identify_error(RuntimeError("boom\nmore")), "boom")

    def test_mismatch_preview_is_repr_escaped_and_truncated(self):
        self.assertEqual(
            format_identify_reply_preview("ok\r\n"),
            "'ok\\r\\n'",
        )
        long_reply = "RevPK" + ("x" * 80)
        preview = format_identify_reply_preview(long_reply)
        self.assertEqual(preview, repr(long_reply[:30]))
        self.assertEqual(len(long_reply[:30]), 30)
        self.assertEqual(
            identify_attempt_message(
                self.mb607, 460800, "8N1", "0x10C4/0xEA60", reply=long_reply
            ),
            "Device: MUX Wiring MB607 460800 8N1 (0x10C4/0xEA60): "
            f"No match: {repr(long_reply[:30])}",
        )
        self.assertEqual(
            identify_attempt_message(
                {"manufacturer": "Any", "model": "Box"}, 9600, "8N1", None, matched=True
            ),
            "Device: Any Box 9600 8N1 (any): Matched",
        )


class HandoffPayloadTests(unittest.TestCase):
    _NULL_PORT = {
        "port": None,
        "baud": None,
        "data_bits": None,
        "stop_bits": None,
        "parity": None,
        "flow_control": None,
    }
    _NULL_DEVICE = {
        "manufacturer": None,
        "model": None,
        "short_description": None,
    }

    def test_exit_groups_are_all_null(self):
        payload = exit_handoff_payload()
        self.assertEqual(
            payload,
            {
                "port_settings": self._NULL_PORT,
                "device_identified": self._NULL_DEVICE,
            },
        )
        text = __import__("json").dumps(payload, indent=2)
        self.assertEqual(
            text,
            __import__("json").dumps(
                {
                    "port_settings": self._NULL_PORT,
                    "device_identified": self._NULL_DEVICE,
                },
                indent=2,
            ),
        )
        self.assertNotIn('"result"', text)
        self.assertNotIn("Null", text)
        self.assertIn("null", text)

    def test_select_shape_is_two_groups_with_every_key(self):
        payload = select_handoff_payload()
        self.assertEqual(list(payload), ["port_settings", "device_identified"])
        self.assertEqual(
            list(payload["port_settings"]),
            [
                "port",
                "baud",
                "data_bits",
                "stop_bits",
                "parity",
                "flow_control",
            ],
        )
        self.assertEqual(
            list(payload["device_identified"]),
            ["manufacturer", "model", "short_description"],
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
        self.assertEqual(payload["port_settings"], self._NULL_PORT)
        self.assertEqual(payload["device_identified"], self._NULL_DEVICE)
        self.assertIsNone(payload["device_identified"]["manufacturer"])

    def test_select_identified_device_keeps_only_name_fields(self):
        payload = select_handoff_payload(
            port="COM3",
            baud=115200,
            data_bits=8,
            stop_bits=1,
            parity="None",
            flow_control="None",
            device={
                "manufacturer": "SIMCom",
                "model": "SIM7080",
                "type": "Cellular Module",
                "short_description": "",
                "long_description": "ignored",
                "device_column": "ignored",
            },
        )
        self.assertEqual(
            payload,
            {
                "port_settings": {
                    "port": "COM3",
                    "baud": 115200,
                    "data_bits": 8,
                    "stop_bits": 1,
                    "parity": "None",
                    "flow_control": "None",
                },
                "device_identified": {
                    "manufacturer": "SIMCom",
                    "model": "SIM7080",
                    "short_description": "",
                },
            },
        )
        self.assertEqual(
            select_handoff_payload(port=canonical_port_name("COM 3"))["port_settings"][
                "port"
            ],
            "COM3",
        )
        self.assertEqual(
            list(payload["device_identified"]),
            ["manufacturer", "model", "short_description"],
        )

    def test_select_returns_dtr_dsr_and_full(self):
        for flow in ("DTR/DSR", "Full", "xOff/xOn"):
            payload = select_handoff_payload(
                port="COM8",
                baud=115200,
                data_bits=8,
                stop_bits=1,
                parity="None",
                flow_control=flow,
            )
            self.assertEqual(payload["port_settings"]["flow_control"], flow)
            self.assertEqual(
                payload["device_identified"],
                self._NULL_DEVICE,
            )


class ManualPortLabelTests(unittest.TestCase):
    def test_label_is_port_three_spaces_and_driver(self):
        self.assertEqual(MANUAL_PORT_DRIVER_GAP, "   ")
        self.assertEqual(len(MANUAL_PORT_DRIVER_GAP), 3)
        self.assertEqual(
            manual_port_driver_label("FTDI FT232R", "USB Serial Port"),
            "FTDI FT232R",
        )
        self.assertEqual(
            manual_port_dropdown_label("COM5", "FTDI FT232R"),
            "COM 5   FTDI FT232R",
        )
        self.assertEqual(
            manual_port_dropdown_label("/dev/ttyUSB0", "FTDI FT232R"),
            "ttyUSB 0   FTDI FT232R",
        )
        self.assertEqual(
            manual_port_driver_label(None, "USB-SERIAL CH340"),
            "USB-SERIAL CH340",
        )
        self.assertEqual(
            manual_port_dropdown_label("COM9", "  USB-SERIAL CH340  "),
            "COM 9   USB-SERIAL CH340",
        )

    def test_no_driver_label_is_just_the_port(self):
        self.assertEqual(manual_port_driver_label(None, None), "")
        self.assertEqual(manual_port_driver_label("", "   "), "")
        self.assertEqual(manual_port_driver_label(None, ""), "")
        for port in ("COM5", "/dev/ttyUSB0", "COM10"):
            label = manual_port_dropdown_label(
                port, manual_port_driver_label(None, None)
            )
            self.assertEqual(label, format_port_display(port))
            self.assertFalse(label.endswith(" "))
            self.assertNotIn(MANUAL_PORT_DRIVER_GAP, label)
        self.assertEqual(manual_port_dropdown_label("COM5", "   "), "COM 5")

    def test_identified_port_keeps_the_driver_label(self):
        device = "MUX Wiring MB607"
        driver = manual_port_driver_label(
            "FTDI FT232R",
            "USB Serial Port",
            identified_label=device,
        )
        self.assertEqual(driver, "FTDI FT232R")
        entry = manual_port_dropdown_label("COM5", driver)
        self.assertEqual(entry, "COM 5   FTDI FT232R")
        self.assertNotIn(device, entry)
        self.assertEqual(
            manual_port_driver_label(None, "CH340", identified_label=device),
            "CH340",
        )
        self.assertEqual(
            manual_port_driver_label(None, None, identified_label=device),
            "",
        )
        self.assertEqual(
            manual_port_dropdown_label("COM5", ""),
            "COM 5",
        )

    def test_full_label_maps_back_to_the_os_port(self):
        entries = (
            ("COM5", "FTDI FT232R"),
            ("/dev/ttyUSB0", "Silicon Labs CP210x"),
            ("COM3", ""),
        )
        mapping = manual_port_label_map(entries)
        cases = {
            "COM 5   FTDI FT232R": "COM5",
            "COM 5": "COM5",
            "COM5": "COM5",
            "ttyUSB 0   Silicon Labs CP210x": "/dev/ttyUSB0",
            "ttyUSB 0": "/dev/ttyUSB0",
            "/dev/ttyUSB0": "/dev/ttyUSB0",
            "COM 3": "COM3",
            "COM3": "COM3",
        }
        for text, port in cases.items():
            resolved = canonical_port_name(manual_port_entry_port(text, mapping))
            self.assertEqual(resolved, port, msg=text)
        self.assertEqual(
            canonical_port_name(
                manual_port_entry_port("COM 5   FTDI FT232R", None)
            ),
            "COM5",
        )
        self.assertEqual(
            canonical_port_name(
                manual_port_entry_port("ttyUSB 0   FTDI FT232R", None)
            ),
            "/dev/ttyUSB0",
        )
        self.assertEqual(
            canonical_port_name(manual_port_entry_port("COM 10", mapping)),
            "COM10",
        )
        self.assertNotIn("COM 3   ", mapping)
        self.assertTrue(all(not key.endswith(" ") for key in mapping))
        self.assertEqual(mapping["COM 3"], "COM3")

    def test_labels_do_not_change_which_ports_are_listed(self):
        rows = (
            ("Available", "COM4"),
            ("In Use", "COM5"),
            ("Identified", "COM10"),
        )
        visible = visible_tree_rows(rows, include_in_use=False)
        ports = dropdown_ports(
            [(row[0], row[1]) for row in rows], include_in_use=False
        )
        values = port_combo_values(visible, ports)
        self.assertEqual(values, ("COM4", "COM10"))
        labels = manual_port_dropdown_values(
            values,
            {"COM4": "", "COM10": "FTDI FT232R", "COM5": "should not appear"},
        )
        self.assertEqual(labels, ("COM 4", "COM 10   FTDI FT232R"))
        self.assertEqual(
            format_port_display(port_combo_display(values, "COM10")),
            "COM 10",
        )
        shown = visible_tree_rows(rows, include_in_use=True)
        with_in_use = port_combo_values(
            shown,
            dropdown_ports(
                [(row[0], row[1]) for row in rows], include_in_use=True
            ),
        )
        self.assertEqual(with_in_use, ("COM4", "COM5", "COM10"))

    def test_popdown_width_fits_the_label_without_shrinking_the_field(self):
        closed = 12
        short = popdown_list_char_width(40, 7, closed, extra_px=POPDOWN_LIST_EXTRA_PX)
        self.assertGreaterEqual(short, closed)
        long = popdown_list_char_width(400, 7, closed, extra_px=24)
        self.assertGreater(long, closed)
        self.assertGreaterEqual(long * 7, 400 + 24)
        self.assertEqual(popdown_list_char_width(0, 0, 8, extra_px=0), 8)
        self.assertGreaterEqual(popdown_list_char_width(10, 7, 20), 20)
        self.assertEqual(POPDOWN_LIST_EXTRA_PX, 24)


class EmptyAutomatedListTests(unittest.TestCase):
    in_use_only = (
        ("In Use", "COM5", "id"),
        ("In Use", "COM7", "id"),
    )
    mixed = (
        ("Available", "COM10", "id"),
        ("In Use", "COM5", "id"),
        ("Open", "COM4", "id"),
    )

    def test_empty_means_shown_rows_including_in_use_filter(self):
        self.assertTrue(automated_table_is_empty([]))
        self.assertTrue(automated_table_is_empty(()))
        self.assertTrue(automated_table_is_empty(None))
        hidden = visible_tree_rows(self.in_use_only, include_in_use=False)
        self.assertEqual(hidden, [])
        self.assertTrue(automated_table_is_empty(hidden))
        shown = visible_tree_rows(self.in_use_only, include_in_use=True)
        self.assertFalse(automated_table_is_empty(shown))
        mixed_shown = visible_tree_rows(self.mixed, include_in_use=False)
        self.assertFalse(automated_table_is_empty(mixed_shown))
        self.assertNotIn("COM5", [row[1] for row in mixed_shown])

    def test_empty_dropdown_has_no_entries_and_blank_display(self):
        hidden = visible_tree_rows(self.in_use_only, include_in_use=False)
        leftover = dropdown_ports(
            [(row[0], row[1]) for row in self.in_use_only],
            include_in_use=False,
            extra=("COM5",),
        )
        self.assertEqual(leftover, ["COM5"])
        values = port_combo_values(hidden, leftover)
        self.assertEqual(values, ())
        self.assertEqual(port_combo_display(values, "COM5"), "")
        self.assertEqual(port_combo_display(values, "No Ports Available"), "")
        self.assertNotIn("No Ports Available", values)

    def test_non_empty_dropdown_keeps_existing_port_list(self):
        rows = visible_tree_rows(self.mixed, include_in_use=False)
        ports = dropdown_ports(
            [(row[0], row[1]) for row in self.mixed], include_in_use=False
        )
        values = port_combo_values(rows, ports)
        self.assertEqual(values, tuple(ports))
        self.assertEqual(values, ("COM4", "COM10"))
        self.assertEqual(port_combo_display(values, "COM10"), "COM10")
        self.assertEqual(port_combo_display(values, None), "COM4")
        self.assertEqual(port_combo_display(values, "COM99"), "COM4")

    def test_empty_disables_open_and_select(self):
        state = picker_control_state(
            has_ports=not automated_table_is_empty([]),
            selected_port="COM4",
            held=True,
        )
        self.assertFalse(state["open"])
        self.assertFalse(state["select"])
        self.assertEqual(state["open_label"], "Open")

    def test_non_empty_keeps_existing_enable_rules(self):
        rows = visible_tree_rows(self.mixed, include_in_use=False)
        has_ports = not automated_table_is_empty(rows)
        available = picker_control_state(
            has_ports=has_ports,
            selected_port="COM10",
            port_status="Available",
        )
        self.assertTrue(available["open"])
        self.assertTrue(available["select"])
        self.assertEqual(available["open_label"], "Open")
        held = picker_control_state(
            has_ports=has_ports,
            selected_port="COM4",
            port_status="Open",
            held=True,
        )
        self.assertTrue(held["open"])
        self.assertEqual(held["open_label"], "Close")
        self.assertTrue(held["select"])
        in_use = picker_control_state(
            has_ports=True,
            selected_port="COM5",
            port_status="In Use",
        )
        self.assertFalse(in_use["open"])
        self.assertEqual(in_use["open_label"], "In Use")
        self.assertTrue(in_use["select"])

    def test_empty_port_status_is_no_ports_available(self):
        self.assertEqual(PORT_STATUS_NO_PORTS, "No Ports available")
        self.assertEqual(
            bottom_port_status_for_visible_rows([], "COM8", "opened", baud=115200),
            "No Ports available",
        )
        self.assertEqual(
            bottom_port_status_for_visible_rows((), None),
            "No Ports available",
        )
        self.assertNotEqual(PORT_STATUS_NO_PORTS, "No Ports Available")
        self.assertNotEqual(PORT_STATUS_NO_PORTS, "None Available")

    def test_non_empty_port_status_unchanged(self):
        rows = visible_tree_rows(self.mixed, include_in_use=True)
        self.assertEqual(
            bottom_port_status_for_visible_rows(rows, "COM8"),
            bottom_port_status_text("COM8"),
        )
        self.assertEqual(
            bottom_port_status_for_visible_rows(
                rows,
                "COM8",
                "opened",
                baud=115200,
                data_bits=8,
                parity="N",
                stop_bits=1,
            ),
            "COM 8   115,200   8 - N - 1 - N",
        )
        self.assertEqual(
            bottom_port_status_for_visible_rows(rows, "COM8", "failed"),
            "COM 8 - Failed to open",
        )
        self.assertEqual(bottom_port_status_text(None), "")
        self.assertEqual(bottom_port_status_text("No Ports Available"), "")


class Dec2SelectorRuleTests(unittest.TestCase):
    def test_automated_labels_use_the_deck_spacing(self):
        self.assertEqual(AUTOMATED_TITLE, "Automated")
        self.assertEqual(AUTOMATED_SCANNING_LABEL, "Automated   Scanning system Ports")
        self.assertEqual(AUTOMATED_SCANS_OFF_LABEL, "Automated  All Scans are off")
        self.assertTrue(AUTOMATED_SCANS_OFF_LABEL.startswith("Automated  All"))
        self.assertFalse(AUTOMATED_SCANS_OFF_LABEL.startswith("Automated   All"))
        self.assertTrue(AUTOMATED_SCANNING_LABEL.startswith("Automated   "))
        self.assertFalse(AUTOMATED_SCANNING_LABEL.startswith("Automated    "))
        label = automated_identifying_label(
            {"manufacturer": "MUX Wiring", "model": "MB607"},
            "COM4",
            115200,
        )
        self.assertEqual(
            label,
            "Automated  Identifying Device MUX Wiring MB607 on COM 4 at 115,200",
        )
        self.assertTrue(label.startswith("Automated  Identifying"))
        self.assertFalse(label.startswith("Automated   Identifying"))
        self.assertEqual(
            automated_identifying_label(
                {"manufacturer": "MUX Wiring", "model": "MB607"},
                "/dev/ttyUSB0",
                "460,800",
            ),
            "Automated  Identifying Device MUX Wiring MB607 on ttyUSB 0 at 460,800",
        )

    def test_automated_scanning_port_label_names_the_os_port(self):
        label = automated_scanning_port_label("COM5")
        self.assertEqual(label, "Automated   Scanning Port COM5")
        self.assertTrue(label.startswith("Automated   Scanning Port "))
        self.assertFalse(label.startswith("Automated    "))
        self.assertFalse(label.startswith("Automated  Scanning"))
        self.assertEqual(
            label.split("Automated", 1)[1][:3],
            AUTOMATED_SCANNING_LABEL.split("Automated", 1)[1][:3],
        )
        self.assertEqual(
            automated_scanning_port_label("  COM5  "),
            "Automated   Scanning Port COM5",
        )
        self.assertEqual(
            automated_scanning_port_label("/dev/ttyUSB0"),
            "Automated   Scanning Port /dev/ttyUSB0",
        )

    def test_choose_displayed_baud_keeps_then_item_then_device_then_closest(self):
        rates = [300, 9600, 115200, 460800]
        self.assertEqual(
            choose_displayed_baud("115,200", rates, item_baud=460800, device_baud=9600),
            115200,
        )
        self.assertEqual(
            choose_displayed_baud(50, rates, item_baud=460800, device_baud=9600),
            460800,
        )
        self.assertEqual(
            choose_displayed_baud(50, rates, item_baud=123456, device_baud=9600),
            9600,
        )
        self.assertEqual(choose_displayed_baud(1000, rates), 300)
        self.assertEqual(choose_displayed_baud(400000, rates), 460800)
        self.assertEqual(choose_displayed_baud("nope", rates), 300)
        self.assertEqual(choose_displayed_baud(12345, []), 12345)

    def test_select_matches_item_baud_and_settings_unless_opened(self):
        settings = {
            "data_bits": "8",
            "stop_bits": "1",
            "parity": "None",
            "flow_control": "None",
        }
        other = dict(settings, parity="Even")
        self.assertTrue(item_baud_settings_match("115,200", settings, None, None))
        self.assertTrue(item_baud_settings_match("9,600", other, None, None))
        self.assertTrue(item_baud_settings_match("460,800", settings, 460800, settings))
        self.assertFalse(item_baud_settings_match("115,200", settings, 460800, settings))
        self.assertFalse(item_baud_settings_match("460,800", other, 460800, settings))
        self.assertFalse(select_button_enabled(selected=False, matches=True, opened=True))
        self.assertTrue(select_button_enabled(selected=True, matches=True, opened=False))
        self.assertFalse(select_button_enabled(selected=True, matches=False, opened=False))
        self.assertTrue(select_button_enabled(selected=True, matches=False, opened=True))

    def test_window_restore_clamps_size_and_drops_offscreen_position(self):
        screens = [(0, 0, 1920, 1080)]
        self.assertIsNone(parse_window_geometry("bad"))
        self.assertEqual(
            parse_window_geometry("1200x800+40+50"),
            {"width": 1200, "height": 800, "x": 40, "y": 50},
        )
        placed = restored_window_placement(
            {"width": 1200, "height": 800, "x": 40, "y": 50},
            913,
            402,
            screens,
        )
        self.assertEqual(placed, {"width": 1200, "height": 800, "x": 40, "y": 50})
        clamped = restored_window_placement(
            {"width": 100, "height": 100, "x": 10, "y": 10},
            913,
            402,
            screens,
        )
        self.assertEqual(clamped["width"], 913)
        self.assertEqual(clamped["height"], 402)
        self.assertEqual(clamped["x"], 10)
        off = restored_window_placement(
            {"width": 1200, "height": 800, "x": -5000, "y": -5000},
            1000,
            500,
            screens,
        )
        self.assertEqual(off["width"], 1200)
        self.assertEqual(off["height"], 800)
        self.assertIsNone(off["x"])
        self.assertIsNone(off["y"])
        self.assertIsNone(restored_window_placement("nope", 913, 402, screens))
        self.assertIsNone(restored_window_placement({"width": 0, "height": 10}, 913, 402, screens))
        self.assertTrue(geometry_on_any_screen(-10, 10, 100, 100, screens))
        self.assertFalse(geometry_on_any_screen(-5000, -5000, 100, 100, screens))


def _port_row(status, port, device=None, baud=None):
    return (status, port, "0x10C4:0xEA60", device, "CP210x", baud)


class AutoPortStatusRecheckTests(unittest.TestCase):
    """Auto scan probes Available/In Use on a timer, not every port-set pass."""

    def test_recheck_is_due_at_the_interval_and_when_never_probed(self):
        self.assertTrue(status_recheck_due(10_000, None, 5000))
        self.assertFalse(status_recheck_due(14_999, 10_000, 5000))
        self.assertTrue(status_recheck_due(15_000, 10_000, 5000))
        self.assertTrue(status_recheck_due(20_000, 10_000, 5000))
        self.assertFalse(status_recheck_due(9_000, 10_000, 5000))

    def test_plan_keeps_the_one_second_pass_cheap(self):
        same = dict(
            fast=True,
            ports_unchanged=True,
            now_ms=10_000,
            last_recheck_ms=8_000,
            interval_ms=5000,
        )
        self.assertEqual(auto_port_scan_plan(**same), (False, True))
        due = dict(same, now_ms=13_000)
        self.assertEqual(auto_port_scan_plan(**due), (True, False))
        changed = dict(same, ports_unchanged=False)
        self.assertEqual(auto_port_scan_plan(**changed), (False, False))
        changed_due = dict(changed, now_ms=13_000)
        self.assertEqual(auto_port_scan_plan(**changed_due), (True, False))
        self.assertEqual(
            auto_port_scan_plan(
                fast=False,
                ports_unchanged=True,
                now_ms=10_000,
                last_recheck_ms=10_000,
                interval_ms=5000,
            ),
            (True, False),
        )
        self.assertEqual(
            auto_port_scan_plan(**dict(same, last_recheck_ms=None)),
            (True, False),
        )

    def test_publish_only_when_the_list_or_a_status_changes(self):
        self.assertFalse(auto_scan_should_publish(True, True, []))
        self.assertTrue(auto_scan_should_publish(True, True, [("COM3", "Available", "In Use")]))
        self.assertTrue(auto_scan_should_publish(True, False, []))
        self.assertTrue(auto_scan_should_publish(False, True, []))

    def test_probe_targets_skip_open_and_identified(self):
        rows = [
            _port_row("Available", "COM3"),
            _port_row("In Use", "COM4"),
            _port_row("Identified", "COM5", device="MB607", baud=115200),
            _port_row("Open", "COM8", device="Revision 1.01", baud=115200),
            _port_row("Available", "COM9"),
        ]
        self.assertEqual(known_ports_to_probe(rows), ["COM3", "COM4", "COM9"])
        self.assertEqual(
            known_ports_to_probe(rows, skip_ports=("COM3",)),
            ["COM4", "COM9"],
        )
        self.assertEqual(known_ports_to_probe([]), [])

    def test_apply_updates_only_real_status_changes(self):
        available = _port_row("Available", "COM3")
        busy = _port_row("In Use", "COM4")
        identified = _port_row("Identified", "COM5", device="MB607", baud=115200)
        opened = _port_row("Open", "COM8", device="Revision 1.01", baud=115200)
        rows = [available, busy, identified, opened]
        updated, changes = apply_known_port_availability(
            rows,
            {"COM3": False, "COM4": False, "COM5": False, "COM8": True},
        )
        self.assertEqual(
            changes,
            [("COM3", "Available", "In Use")],
        )
        self.assertEqual(updated[0][0], "In Use")
        self.assertEqual(updated[0][3], None)
        self.assertIsNone(updated[0][5])
        self.assertIs(updated[1], busy)
        self.assertIs(updated[2], identified)
        self.assertEqual(updated[2][5], 115200)
        self.assertIs(updated[3], opened)
        self.assertEqual(
            port_status_change_message("COM3", "Available", "In Use"),
            "COM3: Available -> In Use",
        )
        flipped, changes = apply_known_port_availability(
            [busy],
            {"COM4": True},
        )
        self.assertEqual(changes, [("COM4", "In Use", "Available")])
        self.assertEqual(flipped[0][0], "Available")
        same, changes = apply_known_port_availability([available], {"COM3": True})
        self.assertEqual(changes, [])
        self.assertIs(same[0], available)
        held, changes = apply_known_port_availability(
            [available],
            {"COM3": False},
            skip_ports=("COM3",),
        )
        self.assertEqual(changes, [])
        self.assertIs(held[0], available)

    def test_status_change_updates_in_use_count_and_filter(self):
        rows = [
            _port_row("Available", "COM3"),
            _port_row("Available", "COM4"),
            _port_row("Identified", "COM5", device="MB607", baud=115200),
        ]
        self.assertEqual(count_in_use_ports(rows), 0)
        shown = [row[1] for row in visible_tree_rows(rows, False)]
        self.assertEqual(shown, ["COM5", "COM3", "COM4"])
        updated, changes = apply_known_port_availability(
            rows,
            {"COM3": False, "COM4": True, "COM5": False},
        )
        self.assertEqual(changes, [("COM3", "Available", "In Use")])
        self.assertEqual(count_in_use_ports(updated), 1)
        hidden = [row[1] for row in visible_tree_rows(updated, False)]
        self.assertEqual(hidden, ["COM5", "COM4"])
        visible = [row[1] for row in visible_tree_rows(updated, True)]
        self.assertEqual(visible, ["COM5", "COM4", "COM3"])
        self.assertEqual(visible_tree_rows(updated, True)[-1][0], "In Use")


if __name__ == "__main__":
    unittest.main()
