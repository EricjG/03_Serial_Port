"""Live Tk checks for the Dec 2 selector fixes. Headless under Xvfb."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent

_PROBE = textwrap.dedent(
    r"""
    import json
    import os
    import sys
    import tempfile
    import time
    import tkinter as tk
    from pathlib import Path

    from device_data import baud_rates_for_picker, load_device_file, match_uart_ic, uart_ic_list
    from serial_port_app import SerialPortApp

    SerialPortApp.start_initial_scan = lambda self: None

    failures = []
    settings_path = Path(tempfile.mkdtemp()) / "selector_settings.json"
    os.environ["SELECTOR_SETTINGS_FILE"] = str(settings_path)

    def note(msg):
        failures.append(msg)

    def geom_size(widget):
        spec = str(widget.geometry()).split("+", 1)[0].split("-", 1)[0]
        width, height = spec.split("x", 1)
        return int(width), int(height)

    def pump(root, seconds=0.3):
        end = time.time() + seconds
        while time.time() < end:
            root.update()
            time.sleep(0.02)

    def is_disabled(widget):
        return str(widget.cget("state")) == str(tk.DISABLED)

    def combo_values(root, combo):
        raw = combo.cget("values")
        if raw is None:
            return []
        if isinstance(raw, str):
            return list(root.tk.splitlist(raw)) if raw else []
        return [str(item) for item in raw]

    def close_popup(app, root):
        win = getattr(app, "_settings_dialog", None)
        if win is not None:
            try:
                if win.winfo_exists():
                    win.destroy()
            except tk.TclError:
                pass
            app._settings_dialog = None
        root.update()

    # --- window file: missing / bad / off-screen / saved ---
    root = tk.Tk()
    root.withdraw()
    app = SerialPortApp(root)
    # A withdrawn window on Windows reports a minsize from before layout.
    root.deiconify()
    root.update()
    default_size = geom_size(root)
    min_w, min_h = root.minsize()
    root.destroy()

    settings_path.write_text("{", encoding="utf-8")
    root = tk.Tk()
    root.withdraw()
    app = SerialPortApp(root)
    root.update_idletasks()
    if geom_size(root) != default_size:
        note(f"bad settings file changed size {geom_size(root)} != {default_size}")
    root.destroy()

    settings_path.write_text(
        json.dumps({"width": 100, "height": 100, "x": -8000, "y": -8000}),
        encoding="utf-8",
    )
    root = tk.Tk()
    root.withdraw()
    app = SerialPortApp(root)
    root.update_idletasks()
    width, height = geom_size(root)
    if width < int(min_w) or height < int(min_h):
        note(f"off-screen restore {width}x{height} is below minimum {min_w}x{min_h}")
    if "-8000" in str(root.geometry()):
        note(f"off-screen position was restored: {root.geometry()}")
    root.destroy()

    saved_w = int(min_w) + 80
    saved_h = int(min_h) + 60
    settings_path.write_text(
        json.dumps({"width": saved_w, "height": saved_h, "x": 36, "y": 28}),
        encoding="utf-8",
    )
    root = tk.Tk()
    root.withdraw()
    app = SerialPortApp(root)
    root.deiconify()
    root.update_idletasks()
    pump(root, 0.2)
    width, height = geom_size(root)
    # The first window can be measured before Windows finishes layout, so the
    # saved height may sit under the real minimum. Restore must not go under
    # that minimum, and must keep a saved size that is already large enough.
    live_w, live_h = (int(v) for v in root.minsize())
    expect_w = max(saved_w, live_w)
    expect_h = max(saved_h, live_h)
    if width != expect_w or height != expect_h:
        note(
            f"saved size {width}x{height} != {expect_w}x{expect_h} "
            f"(file {saved_w}x{saved_h}, min {live_w}x{live_h})"
        )
    spec = str(root.geometry())
    if "+36+28" not in spec and "+36+" not in spec:
        # Some window managers nudge by a pixel. Accept a near position.
        parsed_x = None
        if "+" in spec:
            parts = spec.replace("-", "+-").split("+")
            try:
                parsed_x = int(parts[-2])
            except (IndexError, ValueError):
                parsed_x = None
        if parsed_x is None or abs(parsed_x - 36) > 8:
            note(f"saved position not restored: {spec}")
    root.withdraw()
    settings_path.unlink()
    app._save_window_placement()
    if settings_path.exists():
        note("withdrawn window wrote selector_settings.json")
    root.deiconify()
    root.geometry(f"{saved_w}x{saved_h}+36+28")
    root.update_idletasks()
    app._save_window_placement()
    if not settings_path.is_file():
        note("visible window did not write selector_settings.json")
    else:
        saved = json.loads(settings_path.read_text(encoding="utf-8"))
        if saved.get("width") != saved_w or saved.get("height") != saved_h:
            note(f"saved payload {saved} != {saved_w}x{saved_h}")
    root.destroy()

    # --- main window behaviors ---
    root = tk.Tk()
    root.geometry(f"{max(int(min_w), 1000)}x{max(int(min_h), 640)}+20+20")
    root.withdraw()
    app = SerialPortApp(root)
    root.deiconify()
    root.update()
    pump(root, 0.6)
    focused = root.focus_get()
    if focused is not app._scan_devices_checkbox:
        note(f"start focus {focused!r} is not the Scan Devices checkbox")
    else:
        app._scan_devices_checkbox.configure(command=lambda: None)
        app._scan_devices_checkbox.event_generate("<space>")
        root.update()
        if not bool(app.device_scan_var.get()):
            app._scan_devices_checkbox.event_generate("<KeyPress-space>")
            root.update()
        if not bool(app.device_scan_var.get()):
            note("Space did not toggle Scan Devices")
        else:
            app.device_scan_var.set(False)

    def popup_open():
        win = app._settings_dialog
        return win is not None and win.winfo_exists()

    def expect_popup(sequence):
        close_popup(app, root)
        field = app.settings_summary
        field.configure(state="readonly")
        # focus_force: destroying the grabbed popup drops focus, and a
        # generated key is delivered only to the focused widget.
        field.focus_force()
        root.update()
        try:
            field.event_generate(sequence)
            root.update()
        except tk.TclError:
            pass
        if not popup_open():
            # Windows Tk has no keycode for the KP_Enter keysym, so a bare
            # generate raises. Supply the numpad-Enter code, then call the
            # same handler a real key would hit.
            keysym = sequence.strip("<>").split("-")[-1]
            keycodes = {"KP_Enter": 104, "Return": 13, "space": 32}
            try:
                field.event_generate(
                    "<KeyPress>",
                    keysym=keysym,
                    keycode=keycodes.get(keysym, 0),
                )
                root.update()
            except tk.TclError:
                pass
        if not popup_open() and sequence == "<KP_Enter>":
            if not field.bind("<KP_Enter>") and not field.bind("<KeyPress>"):
                note("Settings field has no Enter binding")
            else:
                app._on_settings_field_key(type("E", (), {"keysym": "KP_Enter"})())
                root.update()
        if not popup_open():
            note(f"{sequence} did not open Port Settings")

    expect_popup("<Return>")
    expect_popup("<KP_Enter>")
    expect_popup("<space>")
    close_popup(app, root)
    app.settings_summary.focus_set()
    app.settings_summary.event_generate("<Key-a>")
    root.update()
    if app._settings_dialog is not None and app._settings_dialog.winfo_exists():
        note("letter key opened Port Settings")
        close_popup(app, root)
    app.settings_summary.configure(state="disabled")
    app.settings_summary.event_generate("<Return>")
    root.update()
    if app._settings_dialog is not None and app._settings_dialog.winfo_exists():
        note("disabled Settings field opened Port Settings")
        close_popup(app, root)
    app.settings_summary.configure(state="readonly")

    scanning = "Automated   Scanning system Ports"
    if str(app._automated_title.cget("text")) != scanning:
        note(
            f"Scan Ports checked should keep the scanning title, "
            f"got {app._automated_title.cget('text')!r}"
        )
    app._set_automated_scanning(False)
    root.update()
    if str(app._automated_title.cget("text")) != scanning:
        note(
            f"title flickered off between passes: {app._automated_title.cget('text')!r}"
        )
    app._set_automated_scanning(True)
    root.update()
    if str(app._automated_title.cget("text")) != scanning:
        note(f"scanning label {app._automated_title.cget('text')!r}")
    devices, _err = load_device_file("devices.json")
    mb607 = next(item for item in devices["devices"] if item.get("model") == "MB607")
    app._show_identifying_device(mb607, "COM4", 115200)
    root.update()
    identifying = str(app._automated_title.cget("text"))
    if identifying != "Automated  Identifying Device MUX Wiring MB607 on COM 4 at 115,200":
        note(f"identifying label {identifying!r}")
    app._hide_identifying_device()
    root.update()
    if str(app._automated_title.cget("text")) != "Automated   Scanning system Ports":
        note("probe end did not return to the scanning label")
    app._set_automated_scanning(False)
    root.update()
    if str(app._automated_title.cget("text")) != scanning:
        note("probe end did not return to the steady scanning title")
    app.auto_port_scan_var.set(False)
    app.device_scan_var.set(True)
    app._publish_automated_label()
    root.update()
    if str(app._automated_title.cget("text")) != scanning:
        note(
            f"Scan Devices alone should keep the scanning title, "
            f"got {app._automated_title.cget('text')!r}"
        )
    app.device_scan_var.set(False)
    app._publish_automated_label()
    root.update()
    if str(app._automated_title.cget("text")) != "Automated  All Scans are off":
        note(f"both boxes off: {app._automated_title.cget('text')!r}")
    if "Automated" == str(app._automated_title.cget("text")):
        note("plain Automated is still shown")

    class Boom:
        def close(self):
            raise RuntimeError("unplugged")

    app.port_data = [
        ("Open", "COM4", "0x10C4:0xEA60", None, "CP210x", 115200),
        ("Available", "COM8", None, None, "other", None),
    ]
    app._open_serial = Boom()
    app._held_port = "COM4"
    app._ports_opened = {"COM4"}
    app.known_ports = {"COM4", "COM8"}
    app.update_ports_from_data()
    app._refresh_settings_port_list()
    root.update()
    app._apply_port_scan_result(
        {"COM8"},
        [("Available", "COM8", None, None, "other", None)],
    )
    root.update()
    if app._held_port is not None or app._open_serial is not None:
        note("unplugged port was not closed")
    if str(app.open_port_button.cget("text")) != "Open":
        note(f"Open button {app.open_port_button.cget('text')!r} after unplug")
    if is_disabled(app.open_port_button):
        note("Open stayed disabled after the unplugged port was dropped")
    if app.tree.selection() != ("COM8",):
        note(f"after unplug selection {app.tree.selection()!r} != COM8")

    app.port_data = [
        ("Available", "COM10", None, None, "a", None),
        ("Identified", "COM4", "0x10C4:0xEA60", "MUX Wiring MB607", "d", 460800),
    ]
    app._identified_device_by_port = {"COM4": mb607}
    app._held_port = None
    app._ports_opened = set()
    app.settings_baud_var.set("115,200")
    app.settings_parity_var.set("None")
    app.settings_data_var.set("8")
    app.settings_stop_var.set("1")
    app.settings_flow_var.set("None")
    app.update_ports_from_data()
    root.update()
    if app.tree.selection() != ("COM4",):
        note(f"first item selection {app.tree.selection()!r} != COM4")
    if not is_disabled(app.select_button):
        note("Select stayed enabled when Baud did not match the identified row")
    app.settings_baud_var.set("460,800")
    root.update()
    if is_disabled(app.select_button):
        note("Select stayed disabled when Baud and Settings matched the row")
    app.settings_flow_var.set("RTS/CTS")
    root.update()
    if not is_disabled(app.select_button):
        note("Select stayed enabled after Settings stopped matching")
    app._remember_port_opened("COM4")
    app._refresh_select_button()
    if is_disabled(app.select_button):
        note("Select stayed disabled after a successful Open")
    app.settings_port_var.set("")
    root.update()
    if not is_disabled(app.select_button):
        note("Select stayed enabled with nothing selected")

    app.settings_flow_var.set("None")
    app.settings_baud_var.set("115,200")
    app.port_data = [("Available", "COM4", "0x10C4:0xEA60", None, "CP210x", None)]
    app._identified_device_by_port = {}
    app._baud_source_port = None
    app.update_ports_from_data()
    root.update()
    chip = match_uart_ic(uart_ic_list(app.serial_ports), "0x10C4:0xEA60")
    expect = [f"{baud:,}" for baud in baud_rates_for_picker(None, uart_ic=chip)]
    if combo_values(root, app.settings_baud_combo) != expect:
        note(
            "CP210x baud list "
            f"{combo_values(root, app.settings_baud_combo)!r} != {expect!r}"
        )
    if str(app.settings_baud_combo.cget("state")) != "normal":
        note(f"Baud dropdown state {app.settings_baud_combo.cget('state')!r} is not editable")
    if str(app.settings_baud_var.get()) != "115,200":
        note(f"in-list baud was not kept: {app.settings_baud_var.get()!r}")

    app.serial_ports = {
        "serial_ports": [
            {
                "manufacturer": "Custom",
                "model": "Narrow",
                "vid": "0x1111",
                "pid": "0x2222",
                "serial_parameters": {"min_baud": 9600, "max_baud": 115200},
            }
        ]
    }
    app._device_entries = []
    app.port_data = [("Available", "COM7", "0x1111:0x2222", None, "narrow", None)]
    app.settings_baud_var.set("50")
    app._baud_source_port = "COM4"
    app.update_ports_from_data()
    root.update()
    narrow = combo_values(root, app.settings_baud_combo)
    if "300" in narrow or "9,600" not in narrow or "115,200" not in narrow:
        note(f"clipped baud list {narrow!r}")
    if str(app.settings_baud_var.get()) != "9,600":
        note(f"closest baud {app.settings_baud_var.get()!r} != '9,600'")

    app.port_data = [("Available", "COM9", None, None, "unknown", None)]
    app.settings_baud_var.set("115,200")
    app._baud_source_port = "COM7"
    app.serial_ports, _uart_err = __import__(
        "device_data", fromlist=["load_serial_ports_file"]
    ).load_serial_ports_file("serial_ports.json")
    app.update_ports_from_data()
    root.update()
    unknown = match_uart_ic(uart_ic_list(app.serial_ports), None)
    unknown_expect = [f"{baud:,}" for baud in baud_rates_for_picker(None, uart_ic=unknown)]
    if combo_values(root, app.settings_baud_combo) != unknown_expect:
        note(
            "unknown port baud list "
            f"{combo_values(root, app.settings_baud_combo)!r} != {unknown_expect!r}"
        )

    app.auto_port_scan_var.set(False)
    app.device_scan_var.set(False)
    app._set_automated_scanning(False)
    root.update()
    scans_off = str(app._automated_title.cget("text"))
    if scans_off != "Automated  All Scans are off":
        note(f"scans-off label {scans_off!r}")
    if not scans_off.startswith("Automated  All") or scans_off.startswith("Automated   "):
        note(f"scans-off spacing {scans_off!r}")
    app._set_automated_scanning(True)
    root.update()
    if str(app._automated_title.cget("text")) != "Automated   Scanning system Ports":
        note("scanning label lost while both scan checkboxes are off")
    app._set_automated_scanning(False)
    root.update()

    long = "WIDE-" + ("Device description " * 40)
    # No chip catalog: the list shows the description, which is wider than the box.
    app.serial_ports = {"serial_ports": []}
    app.port_data = [
        ("Available", "COM4", None, None, long, None),
        ("Available", "COM5", None, None, long, None),
    ]
    app._identified_device_by_port = {}
    app.update_ports_from_data()
    root.update()
    min_w, min_h = root.minsize()
    root.geometry(f"{int(min_w)}x{int(min_h)}")
    root.update()
    if not app._tree_xscrollbar.winfo_ismapped():
        note("horizontal scrollbar hidden when list text is wider than the box")
    x0, x1 = (float(v) for v in app.tree.xview())
    if x1 - x0 > 0.98:
        note(f"horizontal scrollbar has nothing to scroll {x0},{x1}")
    row_h = app._tree_row_height()
    kids = list(app.tree.get_children())
    if len(kids) < 2:
        note(f"expected 2 rows for the scrollbar test, got {kids}")
    for iid in kids[:2]:
        bbox = app.tree.bbox(iid)
        if not bbox or bbox[3] < row_h - 2:
            note(f"row {iid} clipped with horizontal bar present {bbox}")
    if int(app.tree.cget("height")) != 2:
        note(f"min window shows {app.tree.cget('height')} rows with the horizontal bar")
    if app._tree_scrollbar.winfo_ismapped() is False:
        note("vertical scrollbar hidden")
    # Narrow text hides the bar again.
    app.port_data = [("Available", "COM4", None, None, "CP210x", None)]
    app.update_ports_from_data()
    root.update()
    if app._tree_xscrollbar.winfo_ismapped():
        x0, x1 = (float(v) for v in app.tree.xview())
        if x1 - x0 > 0.98 and app._tree_xscrollbar.winfo_ismapped():
            note("horizontal scrollbar stayed up when the text fits")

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


class Dec2SelectorUiTests(unittest.TestCase):
    @unittest.skipUnless(_tk_available(), "Tk display required (use xvfb-run on Linux)")
    def test_dec2_keyboard_label_window_unplug_select_and_baud(self):
        env = os.environ.copy()
        result = subprocess.run(
            [sys.executable, "-c", _PROBE],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(
            result.returncode,
            0,
            msg=result.stderr or result.stdout or "Dec 2 selector probe failed",
        )


if __name__ == "__main__":
    unittest.main()
