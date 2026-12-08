"""Hover tips: TOOLTIPS copy, bindings, delay, and disabled controls."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Deck text, including curly quotes and the newline the tip keeps as two lines.
EXPECTED_TOOLTIPS = {
    "in_use_checkbox": "Include ‘In Use’ ports in Port / Device list below.",
    "in_use_button": "Perform a single port scan and includes ports that are ‘In Use’",
    "scan_ports_checkbox": "Scan for ports every second and keep the list below up to date",
    "scan_ports_button": "Scan for ports once and update the list below",
    "scan_devices_checkbox": "Look for known Devices on ‘Available’ ports every second",
    "scan_devices_button": "Look for known Devices once on ‘Available’ ports",
    "port_list": (
        "Ports found on this computer, with any Device identified on them\n"
        "Click a row to pick it. Double-click to return it and close"
    ),
    "port_dropdown": (
        "Select a Port to open manually, or type its name\n"
        "The list fills after a port scan"
    ),
    "baud_dropdown": (
        "Select the Baud (speed) the device talks at\n"
        "Pick from the list or type any rate"
    ),
    "settings_field": (
        "Shows the port settings: Data - Parity - Stop - Flow\n"
        "Click, or press Space or Enter, to open a window and change them"
    ),
    "open_button": (
        "Opens the Port with the Baud and Settings shown; click again to close it\n"
        "Grayed when another app is using the port"
    ),
    "device_dropdown": (
        "Pick the Device you expect on the open port\n"
        "Then press Identify to check for it"
    ),
    "identify_button": (
        "Checks if the Device picked on the left answers on the open port\n"
        "Open the port first"
    ),
    "port_status": (
        "The port that will be returned, with its Baud and settings\n"
        "Shows an error if the port fails to open"
    ),
    "device_status": (
        "The Device found on the port, or ‘Nothing Identified’\n"
        "It is returned with the port"
    ),
    "select_button": (
        "Returns the Port and Device shown on this row and closes the window\n"
        "Pick a port first"
    ),
    "exit_button": (
        "Closes the window without returning a port\n"
        "An open port is closed first"
    ),
    "popup_title": "Choose how data is sent on the port, then press Select to use it",
    "popup_data_bits": "Select the number of data bits in each character (most devices use 8)",
    "popup_parity": "Select which Error-checking to use for each frame (most devices use None)",
    "popup_stop_bits": "Select how many Stop bits to use for each data packet (most devices use 1)",
    "popup_flow": (
        "Select how to prevent buffer overflows (most devices use None)\n"
        "RTS/CTS, DTR/DSR and Full need extra wires connected"
    ),
    "popup_new_settings": "The new settings you picked; press Select to use them",
    "popup_select": "Closes this window and uses your new port settings",
    "popup_current_settings": "The settings in use now; they stay if you press Exit",
    "popup_exit": (
        "Closes this window and does not update the port settings. ‘ESC’ Key also exits window"
    ),
}

_TWO_LINES = {
    "port_list",
    "port_dropdown",
    "baud_dropdown",
    "settings_field",
    "open_button",
    "device_dropdown",
    "identify_button",
    "port_status",
    "device_status",
    "select_button",
    "exit_button",
    "popup_flow",
}

_TIMER_PROBE = textwrap.dedent(
    r"""
    import sys
    import tkinter as tk
    from types import SimpleNamespace

    from serial_selector.tooltips import TOOLTIP_BG, TOOLTIP_DELAY_MS, TOOLTIP_FONT, Tooltip, resolve_tooltip_text

    root = tk.Tk()
    root.geometry("320x240+20+20")
    root.deiconify()
    root.update()
    failures = []

    class FakeScheduler:
        def __init__(self):
            self.pending = {}
            self._n = 0

        def after(self, ms, callback):
            self._n += 1
            self.pending[self._n] = (ms, callback)
            return self._n

        def after_cancel(self, token):
            self.pending.pop(token, None)

        def fire(self):
            items = list(self.pending.items())
            self.pending.clear()
            for _token, (_ms, callback) in items:
                callback()

    def shown_text(tip):
        if tip.tip is None or tip.label is None:
            return None
        return str(tip.label.cget("text"))

    btn = tk.Button(root, text="Go")
    btn.pack()
    root.update()
    sched = FakeScheduler()
    tip = Tooltip(btn, "Line one\nLine two", scheduler=sched)
    btn.event_generate("<Enter>")
    if not sched.pending:
        failures.append("enter did not schedule a tip")
    else:
        ms = next(iter(sched.pending.values()))[0]
        if ms != TOOLTIP_DELAY_MS or ms != 500:
            failures.append(f"delay {ms} != 500")
    if tip.tip is not None:
        failures.append("tip showed before the timer fired")
    btn.event_generate("<Leave>")
    if sched.pending:
        failures.append("leave did not cancel the pending tip")
    sched.fire()
    if tip.tip is not None:
        failures.append("cancelled timer still showed a tip")

    btn.event_generate("<Enter>")
    sched.fire()
    if shown_text(tip) != "Line one\nLine two":
        failures.append(f"newline text {shown_text(tip)!r}")
    if tip.tip is None or not int(tip.tip.overrideredirect() or 0):
        failures.append("tip window is not overrideredirect")
    else:
        border = tip.tip.winfo_children()[0]
        if int(border.cget("highlightthickness")) != 1:
            failures.append(f"border thickness {border.cget('highlightthickness')!r}")
        edge = str(border.cget("highlightbackground")).lower()
        if edge not in ("#000000", "black", "000000"):
            failures.append(f"border color {edge!r}")
        bg = str(tip.label.cget("bg")).lower()
        if bg not in (TOOLTIP_BG.lower(), "ffffe1"):
            failures.append(f"tip bg {bg!r}")
        font = str(tip.label.cget("font"))
        if "Segoe UI" not in font or "9" not in font:
            failures.append(f"tip font {font!r} != {TOOLTIP_FONT!r}")
        if int(tip.label.cget("wraplength")) != 360:
            failures.append(f"wraplength {tip.label.cget('wraplength')!r}")
    btn.event_generate("<ButtonPress-1>")
    if tip.tip is not None:
        failures.append("button press did not hide the tip")

    btn.configure(state=tk.DISABLED)
    btn.event_generate("<Enter>")
    sched.fire()
    if tip.tip is not None:
        failures.append("disabled widget showed a tip")

    allowed = Tooltip(
        btn,
        "Button: Grayed when another app is using the port",
        show_when_disabled=True,
        scheduler=sched,
    )
    btn.event_generate("<Enter>")
    sched.fire()
    if shown_text(allowed) != "Grayed when another app is using the port":
        failures.append(f"disabled exemption text {shown_text(allowed)!r}")
    allowed.hide()

    mode = {"name": "button"}

    def choose():
        if mode["name"] == "button":
            return "Button: Scan for ports once and update the list below"
        return "Checkbox: Scan for ports every second and keep the list below up to date"

    live = tk.Button(root, text="Mode")
    live.pack()
    root.update()
    mode_sched = FakeScheduler()
    mode_tip = Tooltip(live, choose, scheduler=mode_sched)
    live.event_generate("<Enter>")
    mode_sched.fire()
    if shown_text(mode_tip) != "Scan for ports once and update the list below":
        failures.append(f"button mode text {shown_text(mode_tip)!r}")
    mode_tip.hide()
    mode["name"] = "checkbox"
    live.event_generate("<Enter>")
    mode_sched.fire()
    if shown_text(mode_tip) != "Scan for ports every second and keep the list below up to date":
        failures.append(f"checkbox mode text {shown_text(mode_tip)!r}")
    mode_tip.hide()

    parent = tk.Frame(root, width=40, height=20)
    parent.pack()
    child = tk.Frame(parent, width=10, height=10)
    child.pack()
    root.update()
    parent_sched = FakeScheduler()
    parent_tip = Tooltip(parent, "parent", scheduler=parent_sched)
    parent.event_generate("<Enter>")
    parent_sched.fire()
    if parent_tip.tip is None:
        failures.append("parent tip did not show")
    parent_tip._on_destroy(SimpleNamespace(widget=child))
    if parent_tip.tip is None:
        failures.append("child destroy hid the parent tip")
    parent_tip._on_destroy(SimpleNamespace(widget=parent))
    if parent_tip.tip is not None:
        failures.append("widget destroy did not hide the tip")
    if parent_sched.pending:
        failures.append("destroy left a pending timer")

    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    edge_btn = tk.Button(root, text="Edge")
    edge_btn.pack()
    root.update()
    edge = Tooltip(edge_btn, "Edge", pointer=lambda: (screen_w + 40, screen_h + 40))
    edge.show()
    root.update_idletasks()
    if edge.tip is None:
        failures.append("edge tip did not show")
    else:
        edge.tip.update_idletasks()
        rx = int(edge.tip.winfo_rootx())
        ry = int(edge.tip.winfo_rooty())
        tw = max(int(edge.tip.winfo_width()), int(edge.tip.winfo_reqwidth()))
        th = max(int(edge.tip.winfo_height()), int(edge.tip.winfo_reqheight()))
        if rx < 0 or ry < 0 or rx + tw > screen_w + 1 or ry + th > screen_h + 1:
            failures.append(
                f"tip {(rx, ry, tw, th)} is off screen {screen_w}x{screen_h}"
            )
        edge.hide()

    if resolve_tooltip_text("Checkbox: kept") != "kept":
        failures.append("prefix strip failed inside the probe")

    root.destroy()
    if failures:
        sys.stderr.write("\n".join(failures) + "\n")
        raise SystemExit(1)
    """
)

_APP_PROBE = textwrap.dedent(
    r"""
    import sys
    import tkinter as tk

    from serial_port_app import SerialPortApp
    from serial_selector.tooltips import TOOLTIPS, resolve_tooltip_text, widget_is_disabled

    SerialPortApp.start_initial_scan = lambda self: None

    root = tk.Tk()
    root.geometry("980x700+40+40")
    root.withdraw()
    app = SerialPortApp(root)
    root.update_idletasks()
    failures = []
    sequences = ("<Enter>", "<Leave>", "<ButtonPress>", "<Destroy>")

    def shown(widget):
        tip = getattr(widget, "_tooltip", None)
        if tip is None or tip.tip is None or tip.label is None:
            return None
        return str(tip.label.cget("text"))

    main_keys = [key for key in TOOLTIPS if not key.startswith("popup_")]
    popup_keys = [key for key in TOOLTIPS if key.startswith("popup_")]
    for key in main_keys:
        widget = app._tooltip_widgets.get(key)
        if widget is None:
            failures.append(f"missing main widget for {key}")
            continue
        tip = getattr(widget, "_tooltip", None)
        if tip is None or tip.key != key:
            failures.append(f"{key} has no tooltip bound")
            continue
        for sequence in sequences:
            if not widget.bind(sequence):
                failures.append(f"{key} missing {sequence}")
        if widget_is_disabled(widget) and not tip.show_when_disabled:
            tip.show()
            if tip.tip is not None:
                failures.append(f"disabled {key} showed a tip")
                tip.hide()
        else:
            tip.show()
            text = shown(widget)
            want = resolve_tooltip_text(TOOLTIPS[key])
            if text != want:
                failures.append(f"{key} showed {text!r} != {want!r}")
            tip.hide()

    if app._in_use_checkbox is app._in_use_header_btn:
        failures.append("In Use checkbox and button are the same widget")
    if app._scan_ports_checkbox is app._scan_ports_button:
        failures.append("Scan Ports checkbox and button are the same widget")
    if app._scan_devices_checkbox is app._scan_devices_button:
        failures.append("Scan Devices checkbox and button are the same widget")
    checkbox_text = resolve_tooltip_text(TOOLTIPS["scan_ports_checkbox"])
    button_text = resolve_tooltip_text(TOOLTIPS["scan_ports_button"])
    if checkbox_text == button_text:
        failures.append("Scan Ports checkbox and button share one sentence")
    if checkbox_text.startswith("Checkbox:") or button_text.startswith("Button:"):
        failures.append("prefix was not stripped from Scan Ports tips")

    for caption, key in (
        (app._port_status_caption, "port_status"),
        (app._device_status_caption, "device_status"),
    ):
        tip = getattr(caption, "_tooltip", None)
        if tip is None or tip.key != key or not caption.bind("<Enter>"):
            failures.append(f"{key} caption is not bound")

    if str(app.open_port_button.cget("state")) != str(tk.DISABLED):
        failures.append("startup Open was not disabled")
    if not app.open_port_button._tooltip.show_when_disabled:
        failures.append("Open tip is not exempt from the disabled rule")
    app.open_port_button._tooltip.show()
    open_text = shown(app.open_port_button)
    if open_text != resolve_tooltip_text(TOOLTIPS["open_button"]) or "\n" not in (open_text or ""):
        failures.append(f"grayed Open tip {open_text!r}")
    app.open_port_button._tooltip.hide()

    app.port_data = [("In Use", "COM5", None, None, "desc", None)]
    app.show_in_use_var.set(True)
    app.update_ports_from_data()
    app._refresh_settings_port_list()
    root.update_idletasks()
    if str(app.open_port_button.cget("text")) != "In Use":
        failures.append(f"Open label {app.open_port_button.cget('text')!r} != 'In Use'")
    if str(app.open_port_button.cget("state")) != str(tk.DISABLED):
        failures.append("In Use Open was not grayed")
    app.open_port_button._tooltip.show()
    if shown(app.open_port_button) != resolve_tooltip_text(TOOLTIPS["open_button"]):
        failures.append("In Use Open hid its tip")
    app.open_port_button._tooltip.hide()
    if not widget_is_disabled(app.identify_button):
        failures.append("Identify was enabled on an In Use port")
    app.identify_button._tooltip.show()
    if app.identify_button._tooltip.tip is not None:
        failures.append("disabled Identify showed a tip")

    app.port_data = [("Available", "COM4", None, None, "desc", None)]
    app.update_ports_from_data()
    app._refresh_settings_port_list()
    root.deiconify()
    root.update()
    before = (
        app.settings_data_var.get(),
        app.settings_parity_var.get(),
        app.settings_stop_var.get(),
        app.settings_flow_var.get(),
    )
    app.settings_summary.event_generate("<Button-1>")
    root.update()
    win = app._settings_dialog
    if win is None or not win.winfo_exists():
        failures.append(
            "Settings click did not open the popup "
            f"(state={app.settings_summary.cget('state')!r}, "
            f"port={app.settings_port_var.get()!r}, "
            f"bind={app.settings_summary.bind('<Button-1>')!r})"
        )
    else:
        for key in popup_keys:
            widget = app._tooltip_widgets.get(key)
            if widget is None or getattr(widget, "_tooltip", None) is None:
                failures.append(f"popup widget {key} has no tooltip")
                continue
            if widget._tooltip.key != key:
                failures.append(f"popup {key} bound as {widget._tooltip.key}")
            for sequence in sequences:
                if not widget.bind(sequence):
                    failures.append(f"popup {key} missing {sequence}")
        flow = app._tooltip_widgets.get("popup_flow")
        if flow is not None:
            grabbed = root.grab_current()
            flow._tooltip.show()
            root.update()
            if shown(flow) != resolve_tooltip_text(TOOLTIPS["popup_flow"]):
                failures.append(f"flow tip {shown(flow)!r}")
            tip_win = flow._tooltip.tip
            if tip_win is None or not int(tip_win.winfo_viewable() or 0):
                failures.append("popup tip is not viewable above the dialog")
            else:
                try:
                    tip_win.attributes("-topmost", True)
                    tip_win.lift()
                except tk.TclError as exc:
                    failures.append(f"popup tip topmost failed: {exc}")
            current = root.grab_current()
            if current is None or str(current) != str(win):
                failures.append(f"popup grab became {current!r}")
            focused = root.focus_get()
            if focused is not None and tip_win is not None and str(focused.winfo_toplevel()) == str(tip_win):
                failures.append("tooltip stole focus from the popup")
            if focused is None or str(focused.winfo_toplevel()) != str(win):
                failures.append(f"focus {focused!r} left the popup")
            flow._tooltip.hide()
            root.update()
        win.event_generate("<Escape>")
        root.update()
        if app._settings_dialog is not None:
            failures.append("Escape did not close the popup after a tip was shown")
        after = (
            app.settings_data_var.get(),
            app.settings_parity_var.get(),
            app.settings_stop_var.get(),
            app.settings_flow_var.get(),
        )
        if after != before:
            failures.append(f"settings changed {before!r} -> {after!r}")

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


def _run_probe(source):
    return subprocess.run(
        [sys.executable, "-c", source],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )


class TooltipCopyTests(unittest.TestCase):
    def test_dictionary_has_every_deck_key_and_exact_text(self):
        from serial_selector.tooltips import TOOLTIPS

        self.assertEqual(list(TOOLTIPS), list(EXPECTED_TOOLTIPS))
        for key, text in EXPECTED_TOOLTIPS.items():
            self.assertEqual(TOOLTIPS[key], text, msg=key)
            self.assertNotIn("Checkbox: ", text, msg=key)
            self.assertNotIn("Button: ", text, msg=key)
            if key in _TWO_LINES:
                self.assertEqual(text.count("\n"), 1, msg=key)
            else:
                self.assertNotIn("\n", text, msg=key)
        self.assertTrue(TOOLTIPS["in_use_checkbox"].endswith("."))
        self.assertFalse(TOOLTIPS["in_use_button"].endswith("."))
        self.assertIn("\u2018In Use\u2019", TOOLTIPS["in_use_checkbox"])
        self.assertIn("\u2018In Use\u2019", TOOLTIPS["in_use_button"])
        self.assertIn("\u2018Available\u2019", TOOLTIPS["scan_devices_checkbox"])
        self.assertIn("\u2018Nothing Identified\u2019", TOOLTIPS["device_status"])
        self.assertIn("\u2018ESC\u2019", TOOLTIPS["popup_exit"])

    def test_prefix_is_stripped_and_callables_resolve_at_show_time(self):
        from serial_selector.tooltips import resolve_tooltip_text

        self.assertEqual(
            resolve_tooltip_text(
                "Checkbox: Include ‘In Use’ ports in Port / Device list below."
            ),
            EXPECTED_TOOLTIPS["in_use_checkbox"],
        )
        self.assertEqual(
            resolve_tooltip_text("Button: Scan for ports once and update the list below"),
            EXPECTED_TOOLTIPS["scan_ports_button"],
        )
        self.assertEqual(
            resolve_tooltip_text(lambda: "Checkbox: line one\nline two"),
            "line one\nline two",
        )
        mode = {"name": "button"}

        def choose():
            if mode["name"] == "button":
                return "Button: once"
            return "Checkbox: repeating"

        self.assertEqual(resolve_tooltip_text(choose), "once")
        mode["name"] = "checkbox"
        self.assertEqual(resolve_tooltip_text(choose), "repeating")

    def test_clamp_keeps_the_tip_on_screen(self):
        from serial_selector.tooltips import clamp_tooltip_origin

        self.assertEqual(clamp_tooltip_origin(10, 12, 40, 20, 800, 600), (10, 12))
        self.assertEqual(clamp_tooltip_origin(790, 10, 40, 20, 800, 600), (760, 10))
        self.assertEqual(clamp_tooltip_origin(10, 590, 40, 20, 800, 600), (10, 580))
        self.assertEqual(clamp_tooltip_origin(-5, -8, 40, 20, 800, 600), (0, 0))
        self.assertEqual(clamp_tooltip_origin(900, 900, 40, 20, 800, 600), (760, 580))

    def test_clamp_stays_on_the_monitor_that_holds_the_pointer(self):
        from serial_selector.tooltips import (
            clamp_tooltip_origin,
            monitor_containing_point,
        )

        # Laptop primary plus a monitor to its right, and one to its left.
        monitors = (
            (0, 0, 1920, 1080),
            (1920, 0, 1920, 1080),
            (-1920, 0, 1920, 1080),
        )
        self.assertEqual(monitor_containing_point(100, 100, monitors), monitors[0])
        self.assertEqual(monitor_containing_point(2000, 400, monitors), monitors[1])
        self.assertEqual(monitor_containing_point(-100, 80, monitors), monitors[2])
        self.assertIsNone(monitor_containing_point(5000, 5000, monitors))

        # Pointer on the right monitor must not snap to the laptop's right edge.
        right = monitors[1]
        self.assertEqual(
            clamp_tooltip_origin(
                2100, 400, 200, 40, right[2], right[3], origin_x=right[0], origin_y=right[1]
            ),
            (2100, 400),
        )
        self.assertEqual(
            clamp_tooltip_origin(
                3700, 400, 200, 40, right[2], right[3], origin_x=right[0], origin_y=right[1]
            ),
            (1920 + 1920 - 200, 400),
        )
        # Pointer on the left monitor keeps a negative x. The old clamp
        # forced that to 0, which is the laptop's left edge.
        left = monitors[2]
        self.assertEqual(
            clamp_tooltip_origin(
                -100, 80, 40, 20, left[2], left[3], origin_x=left[0], origin_y=left[1]
            ),
            (-100, 80),
        )
        self.assertEqual(
            clamp_tooltip_origin(
                -2000, -10, 40, 30, left[2], left[3], origin_x=left[0], origin_y=left[1]
            ),
            (-1920, 0),
        )

    def test_only_the_open_button_shows_while_disabled(self):
        from serial_selector.tooltips import SHOW_WHEN_DISABLED

        self.assertEqual(SHOW_WHEN_DISABLED, frozenset({"open_button"}))

    def test_tip_sentences_are_not_inline_in_the_app(self):
        from serial_selector.tooltips import TOOLTIPS, resolve_tooltip_text

        source = (ROOT / "serial_port_app.py").read_text(encoding="utf-8")
        for key, raw in TOOLTIPS.items():
            self.assertNotIn(resolve_tooltip_text(raw), source, msg=key)
        self.assertIn("bind_tooltip", source)
        self.assertNotIn("Include ‘In Use’", source)


class TooltipBehaviorTests(unittest.TestCase):
    @unittest.skipUnless(_tk_available(), "Tk display required (use xvfb-run on Linux)")
    def test_delay_show_hide_and_disabled(self):
        result = _run_probe(_TIMER_PROBE)
        self.assertEqual(
            result.returncode,
            0,
            msg=result.stderr or result.stdout or "tooltip timer probe failed",
        )

    @unittest.skipUnless(_tk_available(), "Tk display required (use xvfb-run on Linux)")
    def test_every_named_widget_is_bound(self):
        result = _run_probe(_APP_PROBE)
        self.assertEqual(
            result.returncode,
            0,
            msg=result.stderr or result.stdout or "tooltip app probe failed",
        )


if __name__ == "__main__":
    unittest.main()
