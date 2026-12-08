"""Open/Close must not bold a port row unless a device was identified."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ClosePortBoldTests(unittest.TestCase):
    def _app(self, *, device_name, identified):
        from serial_port_app import SerialPortApp

        app = SerialPortApp.__new__(SerialPortApp)
        app.port_data = [
            ("Open", "COM3", "0x0403:0x6001", device_name, "FTDI", None)
        ]
        app._identified_device_by_port = {}
        if identified:
            app._identified_device_by_port["COM3"] = {
                "manufacturer": "MUX Wiring",
                "model": "MB607",
            }
        app._held_port = "COM3"
        app.saved = None
        app._release_serial = lambda: None
        app._log = lambda *_args, **_kwargs: None
        app._port_row = lambda port: SerialPortApp._port_row(app, port)

        def _set_port_row(port, **kwargs):
            app.saved = kwargs

        app._set_port_row = _set_port_row
        app._store_bottom_port_status = lambda *_args, **_kwargs: None
        return app

    def test_close_without_an_identified_device_stays_available(self):
        from serial_port_app import SerialPortApp

        # Name field filled (driver text or a leftover) but nothing was identified.
        app = self._app(device_name="FTDI FT232R/RL/RQ", identified=False)
        SerialPortApp._close_held_port(app, "COM3")
        self.assertEqual(app.saved["status"], "Available")
        self.assertIsNone(app._held_port)

        app = self._app(device_name=None, identified=False)
        SerialPortApp._close_held_port(app, "COM3")
        self.assertEqual(app.saved["status"], "Available")

    def test_close_of_an_identified_port_restores_identified(self):
        from serial_port_app import SerialPortApp

        app = self._app(device_name="MUX Wiring MB607", identified=True)
        SerialPortApp._close_held_port(app, "COM3")
        self.assertEqual(app.saved["status"], "Identified")
        self.assertTrue(app.saved["keep_device"])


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

    def fake_open(port):
        app._open_serial = object()
        app._held_port = port
        return True

    app._reopen_held = fake_open
    app._release_serial = lambda: None

    def tags(port):
        return tuple(app.tree.item(port, "tags") or ())

    def row_status(port):
        row = app._port_row(port)
        return None if row is None else row[0]

    # Manual open/close, no device identified. A name in the row must not
    # be treated as "found a device".
    app.port_data = [
        ("Available", "COM3", "0x0403:0x6001", "FTDI FT232R/RL/RQ", "FTDI", None)
    ]
    app._identified_device_by_port = {}
    app.update_ports_from_data()
    app._refresh_settings_port_list()
    root.update_idletasks()
    app._open_port_now("COM3")
    root.update_idletasks()
    if "identified" in tags("COM3"):
        failures.append(f"open tagged an unidentified port {tags('COM3')!r}")
    app._close_held_port("COM3")
    root.update_idletasks()
    if row_status("COM3") != "Available":
        failures.append(f"close status {row_status('COM3')!r} != 'Available'")
    if "identified" in tags("COM3"):
        failures.append(f"close left the row bold {tags('COM3')!r}")

    # A real identify still comes back bold after Close.
    device = {"manufacturer": "MUX Wiring", "model": "MB607"}
    app.port_data = [
        ("Identified", "COM4", "0x0403:0x6001", "MUX Wiring MB607", "FTDI", 115200)
    ]
    app._identified_device_by_port = {"COM4": device}
    app.update_ports_from_data()
    root.update_idletasks()
    if "identified" not in tags("COM4"):
        failures.append("identified row was not bold before open")
    app._open_port_now("COM4")
    root.update_idletasks()
    app._close_held_port("COM4")
    root.update_idletasks()
    if row_status("COM4") != "Identified":
        failures.append(f"identified close status {row_status('COM4')!r}")
    if "identified" not in tags("COM4"):
        failures.append(f"identified row lost bold {tags('COM4')!r}")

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


class PortRowBoldUiTests(unittest.TestCase):
    @unittest.skipUnless(_tk_available(), "Tk display required (use xvfb-run on Linux)")
    def test_unidentified_port_is_not_bold_after_open_and_close(self):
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
            msg=result.stderr or result.stdout or "port row bold probe failed",
        )


if __name__ == "__main__":
    unittest.main()
