"""Port Settings popup: no title bar, modal, Esc/Exit cancel, Enter selects."""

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
    import time
    import tkinter as tk
    from serial_port_app import SerialPortApp, _windows_popup_owner

    SerialPortApp.start_initial_scan = lambda self: None

    if sys.platform != "win32":
        _windows_popup_owner(None, None)

    root = tk.Tk()
    root.geometry("900x640+40+40")
    root.update_idletasks()
    app = SerialPortApp(root)
    root.deiconify()
    root.update()
    app.port_data = [("Available", "COM4", None, None, "desc", None)]
    app.update_ports_from_data()
    app._refresh_settings_port_list()
    root.update()
    failures = []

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

    def parity_combo(win):
        found = []

        def walk(widget):
            if widget.winfo_class() == "TCombobox":
                values = [str(v) for v in widget.cget("values")]
                if "Even" in values and "Odd" in values:
                    found.append(widget)
            for child in widget.winfo_children():
                walk(child)

        walk(win)
        return found[0] if found else None

    def open_dialog():
        app.settings_summary.event_generate("<Button-1>")
        root.update()
        win = app._settings_dialog
        if win is not None and win.winfo_exists():
            win.update()
        return win

    before = (
        app.settings_data_var.get(),
        app.settings_parity_var.get(),
        app.settings_stop_var.get(),
        app.settings_flow_var.get(),
    )
    win = open_dialog()
    if win is None or not win.winfo_exists():
        failures.append(
            f"Settings click did not open the popup (state={app.settings_summary.cget('state')!r})"
        )
        root.destroy()
        sys.stderr.write("\n".join(failures) + "\n")
        raise SystemExit(1)
    for _ in range(25):
        if int(win.winfo_viewable() or 0) and win.winfo_width() > 1:
            break
        win.update()
        root.update()
        time.sleep(0.02)
    win.update_idletasks()
    root.update()
    if not bool(win.overrideredirect()):
        failures.append(f"overrideredirect {win.overrideredirect()!r} is not set")
    if str(win.wm_transient()) != str(root):
        failures.append(f"transient {win.wm_transient()!r} != {str(root)!r}")
    if not int(win.attributes("-topmost") or 0):
        failures.append("popup is not topmost")
    grabbed = root.grab_current()
    if grabbed is None or str(grabbed) != str(win):
        failures.append(f"grab {grabbed!r} is not the popup")
    edge = getattr(app, "_settings_dialog_edge", None)
    if edge is None or int(edge.cget("highlightthickness")) != 1:
        failures.append("popup is missing the 1px outline")
    elif str(edge.cget("highlightbackground")).lower() not in ("#000000", "black"):
        failures.append(
            f"outline color {edge.cget('highlightbackground')!r} is not black"
        )
    for sequence in ("<Return>", "<KP_Enter>", "<Escape>"):
        if not win.bind(sequence):
            failures.append(f"missing popup binding {sequence}")
    focused = root.focus_get()
    if focused is None or str(focused.winfo_toplevel()) != str(win):
        failures.append(f"focus {focused!r} is not inside the popup")
    rx = root.winfo_rootx() + root.winfo_width() / 2
    ry = root.winfo_rooty() + root.winfo_height() / 2
    dx = win.winfo_rootx() + win.winfo_width() / 2
    dy = win.winfo_rooty() + win.winfo_height() / 2
    if abs(rx - dx) > 4 or abs(ry - dy) > 4:
        failures.append(
            f"popup center {(dx, dy)} is not main center {(rx, ry)}"
        )
    if named(win, "Select") is None or named(win, "Exit") is None:
        failures.append("Select/Exit buttons missing")

    def flow_combo(win):
        found = []

        def walk(widget):
            if widget.winfo_class() == "TCombobox":
                values = [str(v) for v in widget.cget("values")]
                if "DTR/DSR" in values or "xON/xOFF" in values or "Full" in values:
                    found.append((widget, values))
            for child in widget.winfo_children():
                walk(child)

        walk(win)
        return found

    flows = flow_combo(win)
    if len(flows) != 1:
        failures.append(f"expected one Flow combobox, found {flows!r}")
    else:
        _flow_widget, flow_values = flows[0]
        if flow_values != ["None", "xON/xOFF", "RTS/CTS", "DTR/DSR", "Full"]:
            failures.append(f"Flow choices {flow_values!r}")
        if str(_flow_widget.get()) != "None":
            failures.append(f"Flow current { _flow_widget.get()!r} != 'None'")

    again = open_dialog()
    if str(again) != str(win) or not again.winfo_exists():
        failures.append("second open created another popup")

    combo = parity_combo(win)
    if combo is None:
        failures.append("parity combobox missing")
    else:
        combo.set("Even")
        win.update_idletasks()
        win.event_generate("<Escape>")
        win.update()
        if win.winfo_exists():
            failures.append("Escape left the popup open")
        after = (
            app.settings_data_var.get(),
            app.settings_parity_var.get(),
            app.settings_stop_var.get(),
            app.settings_flow_var.get(),
        )
        if after != before:
            failures.append(f"Escape applied settings {after!r} from {before!r}")

    win = open_dialog()
    combo = parity_combo(win)
    exit_btn = named(win, "Exit")
    if combo is None or exit_btn is None:
        failures.append("reopened popup is missing parity or Exit")
    else:
        combo.set("Odd")
        exit_btn.invoke()
        root.update()
        if app._settings_dialog is not None and app._settings_dialog.winfo_exists():
            failures.append("Exit left the popup open")
        if app.settings_parity_var.get() != before[1]:
            failures.append(
                f"Exit applied parity {app.settings_parity_var.get()!r}"
            )

    win = open_dialog()
    combo = parity_combo(win)
    if combo is None:
        failures.append("popup missing before Enter")
    else:
        combo.set("Mark")
        win.event_generate("<Return>")
        root.update()
        if app._settings_dialog is not None and app._settings_dialog.winfo_exists():
            failures.append("Enter left the popup open")
        if app.settings_parity_var.get() != "Mark":
            failures.append(
                f"Enter parity {app.settings_parity_var.get()!r} != 'Mark'"
            )
        if app.settings_summary_var.get() != "8 - Mark - 1 - None":
            failures.append(
                f"Enter summary {app.settings_summary_var.get()!r}"
            )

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


class PortSettingsPopupTests(unittest.TestCase):
    def test_popup_screen_origin_centers_over_master(self):
        from serial_port_app import popup_screen_origin

        self.assertEqual(popup_screen_origin(40, 40, 900, 640, 200, 120), (390, 300))
        self.assertEqual(popup_screen_origin(0, 0, 100, 100, 1, 1), (50, 50))
        self.assertEqual(popup_screen_origin(10, 20, 80, 60, 200, 200), (10, 20))

    def test_windows_owner_helper_is_noop_off_windows(self):
        from serial_port_app import _windows_popup_owner

        if sys.platform == "win32":
            self.skipTest("helper is exercised on a real Windows HWND")
        _windows_popup_owner(None, None)

    @unittest.skipUnless(_tk_available(), "Tk display required (use xvfb-run on Linux)")
    def test_borderless_popup_keys_focus_and_cancel(self):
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
            msg=result.stderr or result.stdout or "port settings popup probe failed",
        )


if __name__ == "__main__":
    unittest.main()
