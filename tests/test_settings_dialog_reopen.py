"""Settings dialog dropdowns stay filled when the popup is opened again."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_PROBE = textwrap.dedent(
    r"""
    import sys
    import tkinter as tk
    from serial_port_app import SerialPortApp

    SerialPortApp.start_initial_scan = lambda self: None

    root = tk.Tk()
    root.withdraw()
    app = SerialPortApp(root)
    root.update_idletasks()
    failures = []

    # Manual mode: a known chip, nothing identified. That path uses the
    # slide lists (the ones that used to be the module-level tuples).
    app.port_data = [("Available", "COM3", "0x0403:0x6001", None, "FTDI", None)]
    app.update_ports_from_data()
    app._refresh_settings_port_list()
    app._identified_device_by_port = {}
    root.update_idletasks()

    MANUAL = {
        "data": ["8", "7", "6", "5"],
        "parity": ["None", "Odd", "Even", "Mark", "Space"],
        "stop": ["1", "2"],
        "flow": ["None", "xON/xOFF", "RTS/CTS", "DTR/DSR", "Full"],
    }

    def combo_values(widget):
        raw = widget.cget("values")
        if raw is None:
            return []
        if isinstance(raw, str):
            return [str(item) for item in widget.tk.splitlist(raw)] if raw else []
        return [str(item) for item in raw]

    def dialog_combos(win):
        found = []

        def walk(widget):
            if widget.winfo_class() == "TCombobox":
                found.append(widget)
            for child in widget.winfo_children():
                walk(child)

        walk(win)
        return found

    def kind_of(values):
        items = set(values)
        if "xON/xOFF" in items or "RTS/CTS" in items or "DTR/DSR" in items:
            return "flow"
        if "Even" in items or "Odd" in items or "Mark" in items or "Space" in items:
            return "parity"
        if "8" in items or "7" in items or "6" in items or "5" in items:
            return "data"
        if "1" in items or "2" in items:
            return "stop"
        return None

    def buttons(widget):
        found = []
        if isinstance(widget, tk.Button):
            found.append(widget)
        for child in widget.winfo_children():
            found.extend(buttons(child))
        return found

    def named(win, text):
        for button in buttons(win):
            if str(button.cget("text")) == text:
                return button
        return None

    def open_dialog():
        app._open_port_settings_dialog()
        root.update()
        win = app._settings_dialog
        if win is not None and win.winfo_exists():
            win.update()
        return win

    def close_dialog(win):
        button = named(win, "Exit")
        if button is None:
            failures.append("Exit button missing")
            win.destroy()
        else:
            button.invoke()
        root.update()

    def check_lists(tag, expected):
        win = open_dialog()
        if win is None or not win.winfo_exists():
            failures.append(f"{tag}: Settings did not open")
            return None
        grouped = {}
        for combo in dialog_combos(win):
            values = combo_values(combo)
            if not values:
                failures.append(f"{tag}: combobox {combo} has no options")
                continue
            kind = kind_of(values)
            if kind is None:
                failures.append(f"{tag}: unrecognized options {values!r}")
                continue
            grouped[kind] = (combo, values)
        for kind, want in expected.items():
            got = grouped.get(kind)
            if got is None:
                failures.append(f"{tag}: missing {kind} dropdown")
                continue
            if got[1] != want:
                failures.append(f"{tag}: {kind} options {got[1]!r} != {want!r}")
        if set(grouped) != set(expected):
            failures.append(f"{tag}: dropdowns {sorted(grouped)} != {sorted(expected)}")
        return win, grouped

    before = (
        app.settings_data_var.get(),
        app.settings_parity_var.get(),
        app.settings_stop_var.get(),
        app.settings_flow_var.get(),
    )
    opened = check_lists("manual first open", MANUAL)
    if opened is not None:
        _win, grouped = opened
        shown = (
            grouped["data"][0].get(),
            grouped["parity"][0].get(),
            grouped["stop"][0].get(),
            grouped["flow"][0].get(),
        )
        if shown != before:
            failures.append(f"manual first selection {shown!r} != {before!r}")
        grouped["parity"][0].set("Even")
        select = named(_win, "Select")
        if select is None:
            failures.append("Select button missing")
            close_dialog(_win)
        else:
            select.invoke()
            root.update()
    if app.settings_parity_var.get() != "Even":
        failures.append(
            f"Select did not keep parity {app.settings_parity_var.get()!r}"
        )
    if (
        app.settings_data_var.get(),
        app.settings_stop_var.get(),
        app.settings_flow_var.get(),
    ) != (before[0], before[2], before[3]):
        failures.append("Select changed a field other than parity")

    def fake_open(port):
        app._open_serial = object()
        app._held_port = port
        return True

    app._reopen_held = fake_open
    app._release_serial = lambda: None
    app._open_port_now("COM3")
    root.update()
    app._close_held_port("COM3")
    root.update()
    if app._port_row("COM3")[0] != "Available":
        failures.append(
            f"manual close status {app._port_row('COM3')[0]!r} != 'Available'"
        )

    opened = check_lists("manual second open", MANUAL)
    if opened is not None:
        _win, grouped = opened
        if grouped["parity"][0].get() != "Even":
            failures.append(
                f"manual second open parity {grouped['parity'][0].get()!r} != 'Even'"
            )
        if grouped["data"][0].get() != before[0]:
            failures.append(
                f"manual second open data {grouped['data'][0].get()!r} != {before[0]!r}"
            )
        close_dialog(_win)

    # Other mode: an identified device supplies its own lists.
    app._identified_device_by_port = {
        "COM3": {
            "manufacturer": "Odd",
            "model": "Box",
            "serial_parameters": {
                "data_bits": [8, 7],
                "stop_bits": [1],
                "parity": ["None", "Even"],
                "flow_control": ["None", "RTS/CTS"],
            },
        }
    }
    DEVICE = {
        "data": ["8", "7"],
        "parity": ["None", "Even"],
        # One stored stop bit is not the whole menu.
        "stop": ["1", "2"],
        "flow": ["None", "RTS/CTS"],
    }
    for tag in ("device first open", "device second open"):
        opened = check_lists(tag, DEVICE)
        if opened is None:
            continue
        _win, grouped = opened
        if grouped["parity"][0].get() != "Even":
            failures.append(f"{tag} dropped parity {grouped['parity'][0].get()!r}")
        close_dialog(_win)

    # The shipped device records store one operating point. That must not
    # turn every Settings dropdown into a single None after the next open.
    app._identified_device_by_port = {
        "COM3": {
            "manufacturer": "MUX Wiring",
            "model": "MB607",
            "serial_parameters": {
                "data_bits": [8],
                "stop_bits": [1],
                "parity": ["None"],
                "flow_control": ["None"],
            },
        }
    }
    opened = check_lists("single stored value still has full menus", MANUAL)
    if opened is not None:
        close_dialog(opened[0])

    from serial_selector.picker_logic import (
        DATA_BITS_CHOICES,
        FLOW_CHOICES,
        PARITY_CHOICES,
        STOP_BITS_CHOICES,
    )

    if DATA_BITS_CHOICES != ("8", "7", "6", "5"):
        failures.append(f"DATA_BITS_CHOICES cleared: {DATA_BITS_CHOICES!r}")
    if STOP_BITS_CHOICES != ("1", "2"):
        failures.append(f"STOP_BITS_CHOICES cleared: {STOP_BITS_CHOICES!r}")
    if PARITY_CHOICES != ("None", "Odd", "Even", "Mark", "Space"):
        failures.append(f"PARITY_CHOICES cleared: {PARITY_CHOICES!r}")
    if FLOW_CHOICES != ("None", "xOff/xOn", "RTS/CTS", "DTR/DSR", "Full"):
        failures.append(f"FLOW_CHOICES cleared: {FLOW_CHOICES!r}")

    root.destroy()
    if failures:
        sys.stderr.write("\n".join(failures) + "\n")
        raise SystemExit(1)
    """
)


def _tk_available():
    probe = "import tkinter as tk; r = tk.Tk(); r.destroy()"
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )
    return result.returncode == 0


class SettingsDialogReopenTests(unittest.TestCase):
    @unittest.skipUnless(_tk_available(), "Tk display required (use xvfb-run on Linux)")
    def test_manual_mode_dropdowns_stay_filled_on_second_open(self):
        result = subprocess.run(
            [sys.executable, "-c", _PROBE],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            env=os.environ.copy(),
        )
        self.assertEqual(
            result.returncode,
            0,
            msg=result.stderr or result.stdout or "settings reopen probe failed",
        )


if __name__ == "__main__":
    unittest.main()
