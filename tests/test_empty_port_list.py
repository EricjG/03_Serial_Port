"""Live Tk: empty Automated list blanks Port dropdown, grays Open/Select, status text."""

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

    def combo_values():
        raw = app.settings_port_combo.cget("values")
        if raw is None:
            return []
        if isinstance(raw, str):
            return list(root.tk.splitlist(raw)) if raw else []
        return [str(item) for item in raw if str(item)]

    def is_disabled(button):
        return str(button.cget("state")) == str(tk.DISABLED)

    def row(status, port):
        return (status, port, None, None, "desc", None)

    def set_ports(*rows):
        app.port_data = list(rows)
        app.update_ports_from_data()
        app._refresh_settings_port_list()
        root.update_idletasks()

    if combo_values():
        failures.append(f"startup dropdown not empty: {combo_values()!r}")
    if app.settings_port_var.get() != "":
        failures.append(f"startup Port value {app.settings_port_var.get()!r} != ''")
    if "No Ports Available" in combo_values() or app.settings_port_var.get() == "No Ports Available":
        failures.append("startup still shows No Ports Available in the dropdown")
    if not is_disabled(app.open_port_button):
        failures.append("startup Open was not disabled")
    if not is_disabled(app.select_button):
        failures.append("startup Select was not disabled")
    if app.port_status_var.get() != "No Ports available":
        failures.append(
            f"startup Port Status {app.port_status_var.get()!r} != 'No Ports available'"
        )

    set_ports(row("Available", "COM4"), row("In Use", "COM5"))
    if combo_values() != ["COM 4   Unknown Port"]:
        failures.append(
            f"available dropdown {combo_values()!r} != ['COM 4   Unknown Port']"
        )
    if app.settings_port_var.get() != "COM 4":
        failures.append(f"Port value {app.settings_port_var.get()!r} != 'COM 4'")
    full = combo_values()[0]
    closed_chars = int(str(app.settings_port_combo.cget("width")).split()[0])
    wrap_before = int(app._port_combo_wrap.cget("width") or 0)
    app.settings_port_var.set(full)
    root.update_idletasks()
    if app.settings_port_var.get() != "COM 4":
        failures.append(
            f"closed field after pick {app.settings_port_var.get()!r} != 'COM 4'"
        )
    if app._selected_port() != "COM4":
        failures.append(f"picked label resolved to {app._selected_port()!r}")
    if app.port_status_var.get() != "COM 4":
        failures.append(
            f"Port Status after pick {app.port_status_var.get()!r} != 'COM 4'"
        )
    tip = getattr(app.settings_port_combo, "_tooltip", None)
    if tip is None:
        failures.append("port dropdown has no tooltip")
    else:
        tip.show()
        root.update_idletasks()
        shown = None if tip.label is None else str(tip.label.cget("text"))
        if shown != full:
            failures.append(f"port hover {shown!r} != {full!r}")
        tip.hide()
    app._widen_port_popdown()
    if int(str(app.settings_port_combo.cget("width")).split()[0]) != closed_chars:
        failures.append("popdown changed the closed combobox width")
    if int(app._port_combo_wrap.cget("width") or 0) != wrap_before:
        failures.append("popdown changed the port field width")
    if is_disabled(app.open_port_button):
        failures.append("Open stayed disabled after ports appeared")
    if is_disabled(app.select_button):
        failures.append("Select stayed disabled after ports appeared")
    if app.port_status_var.get() != "COM 4":
        failures.append(f"Port Status {app.port_status_var.get()!r} != 'COM 4'")
    if not app.tree.exists("COM4"):
        failures.append("tree iid lost the real OS name COM4")
    else:
        port_cell = str(app.tree.item("COM4")["values"][1])
        if port_cell != "COM 4":
            failures.append(f"tree Port # {port_cell!r} != 'COM 4'")
    if app._selected_port() != "COM4":
        failures.append(f"_selected_port {app._selected_port()!r} != 'COM4'")

    app._held_port = "COM4"
    set_ports()
    if combo_values():
        failures.append(f"empty list dropdown not blank: {combo_values()!r}")
    if app.settings_port_var.get() != "":
        failures.append(f"empty list Port value {app.settings_port_var.get()!r} != ''")
    if not is_disabled(app.open_port_button):
        failures.append("Open not disabled when list became empty while held")
    if not is_disabled(app.select_button):
        failures.append("Select not disabled when list became empty while held")
    if app.port_status_var.get() != "No Ports available":
        failures.append(
            f"empty list Port Status {app.port_status_var.get()!r} != 'No Ports available'"
        )

    app._held_port = None
    app.show_in_use_var.set(False)
    set_ports(row("In Use", "COM5"), row("In Use", "COM7"))
    if app.tree.get_children():
        failures.append(f"filter-off still shows rows: {app.tree.get_children()}")
    if combo_values():
        failures.append(f"filter-off dropdown not empty: {combo_values()!r}")
    if not is_disabled(app.open_port_button) or not is_disabled(app.select_button):
        failures.append("filter-off did not disable Open/Select")
    if app.port_status_var.get() != "No Ports available":
        failures.append(
            f"filter-off Port Status {app.port_status_var.get()!r} != 'No Ports available'"
        )

    app.show_in_use_var.set(True)
    set_ports(row("In Use", "COM5"), row("In Use", "COM7"))
    if combo_values() != ["COM 5   Unknown Port", "COM 7   Unknown Port"]:
        failures.append(
            f"filter-on dropdown {combo_values()!r} "
            "!= ['COM 5   Unknown Port', 'COM 7   Unknown Port']"
        )
    if is_disabled(app.select_button):
        failures.append("Select stayed disabled after In Use rows reappeared")
    if str(app.open_port_button.cget("text")) != "In Use":
        failures.append(f"Open label {app.open_port_button.cget('text')!r} != 'In Use'")
    if not is_disabled(app.open_port_button):
        failures.append("In Use Open should stay grayed")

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


class EmptyAutomatedListUiTests(unittest.TestCase):
    @unittest.skipUnless(_tk_available(), "Tk display required (use xvfb-run on Linux)")
    def test_empty_list_blanks_dropdown_disables_buttons_and_sets_status(self):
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
            msg=result.stderr or result.stdout or "empty port list probe failed",
        )


if __name__ == "__main__":
    unittest.main()
