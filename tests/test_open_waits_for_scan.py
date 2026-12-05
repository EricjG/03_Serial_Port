"""Open unchecks scans, waits for an in-flight probe, then opens. FR-41."""

import threading
import unittest
from unittest.mock import MagicMock, patch

from serial_port_app import (
    OPEN_WAIT_POLL_MS,
    OPEN_WAIT_STATUS,
    PORT_STATUS_KIND_FAILED,
    SerialPortApp,
)


class _Flag:
    def __init__(self, value=False):
        self.value = bool(value)

    def get(self):
        return self.value

    def set(self, value):
        self.value = bool(value)


class _Text:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def _open_app(port="COM3", *, scan_ports=True, scan_devices=True, in_use=True, held=None):
    app = SerialPortApp.__new__(SerialPortApp)
    app.settings_port_var = _Text(port)
    app.port_data = [("Available", port, "0x0403:0x6001", None, "FTDI", None)]
    app._held_port = held
    app._open_serial = None
    app._ports_opened = set()
    app._identified_device_by_port = {}
    app._port_bottom_status_by_port = {}
    app._port_scan_running = False
    app._device_scan_running = False
    app._device_scan_after_port = False
    app._startup_device_scan_pending = False
    app._device_scan_enabled = bool(scan_devices)
    app._device_scan_stop_after_current = False
    app._open_wait_pending = False
    app._open_wait_port = None
    app._open_wait_after_id = None
    app._auto_port_after_id = "port-after"
    app._auto_device_after_id = "device-after"
    app._suppress_auto_toggle = False
    app._automated_scanning = False
    app.auto_port_scan_var = _Flag(scan_ports)
    app.device_scan_var = _Flag(scan_devices)
    app.show_in_use_var = _Flag(in_use)
    app._log = MagicMock()
    app._log_lock = threading.Lock()
    app.root = MagicMock()
    app.root.after.return_value = "wait-id"
    app.update_ports_from_data = MagicMock()
    app._refresh_baud_for_selected_port = MagicMock()
    # The suite may stub tkinter before this app is imported. A MagicMock
    # button then makes isinstance(..., tk.Entry) raise. Record the call.
    app._set_button_enabled = MagicMock()
    app.open_port_button = MagicMock(name="open_port_button")
    app.port_status_var = MagicMock()
    app.device_status_var = MagicMock()
    app.port_message_var = app.port_status_var
    app.device_message_var = app.device_status_var
    app._devices_load_error = None
    app._device_entries = []
    app._serial_settings_from_ui = MagicMock(
        return_value={"baudrate": 115200, "bytesize": 8, "parity": "N", "stopbits": 1}
    )
    app._format_settings_summary = MagicMock(return_value="8 - N - 1 - N")

    def reopen(name):
        app._held_port = name
        return True

    app._reopen_held = MagicMock(side_effect=reopen)
    return app


def _after_delays(app):
    delays = []
    for call in app.root.after.call_args_list:
        if call.args:
            delays.append(call.args[0])
    return delays


def _worker_app(names):
    app = SerialPortApp.__new__(SerialPortApp)
    app._log = MagicMock()
    app._log_cont = MagicMock()
    app.root = MagicMock()
    rows = []
    ports = []
    for name in names:
        rows.append(("Available", name, "0x0403:0x6001", None, "FTDI", None))
        ports.append(
            MagicMock(device=name, vid=0x0403, pid=0x6001, description="FTDI")
        )
    app.port_data = rows
    app.known_ports = set(names)
    app.device_definitions = {"devices": []}
    app._held_port = None
    app._pending_priority_ports = []
    app._device_scan_enabled = True
    app._device_scan_stop_after_current = False
    app._device_scan_running = True
    app.device_scan_var = _Flag(True)
    by_device = {port.device: port for port in ports}
    app._comports_by_device = MagicMock(return_value=(list(ports), by_device))
    app._ping_if_already_identified = MagicMock(return_value=None)
    app._identify_device_with_defs = MagicMock(return_value=(None, None, None))
    return app


class OpenWaitsForScanTests(unittest.TestCase):
    def test_open_during_port_scan_waits_then_opens_that_port(self):
        app = _open_app()
        app._port_scan_running = True
        app._on_open_port()
        self.assertTrue(app._open_wait_pending)
        self.assertEqual(app._open_wait_port, "COM3")
        self.assertIsNone(app._held_port)
        app._reopen_held.assert_not_called()
        self.assertFalse(app.auto_port_scan_var.get())
        self.assertFalse(app.device_scan_var.get())
        self.assertFalse(app._device_scan_enabled)
        app._port_scan_running = False
        app._poll_open_wait()
        app._reopen_held.assert_called_once_with("COM3")
        self.assertEqual(app._held_port, "COM3")
        self.assertFalse(app._open_wait_pending)
        self.assertEqual(app.port_data[0][0], "Open")

    def test_open_during_device_scan_waits_then_opens(self):
        app = _open_app()
        app._device_scan_running = True
        app._on_open_port()
        self.assertTrue(app._open_wait_pending)
        app._reopen_held.assert_not_called()
        self.assertTrue(app._device_scan_stop_after_current)
        app._device_scan_running = False
        app._poll_open_wait()
        app._reopen_held.assert_called_once_with("COM3")
        self.assertFalse(app._device_scan_stop_after_current)

    def test_open_during_status_recheck_waits_without_joining(self):
        """The 5s Available/In Use recheck holds _port_scan_running."""
        app = _open_app()
        app._port_scan_full = False
        app._port_scan_running = True
        started = threading.Event()
        release = threading.Event()

        def probe(_port):
            started.set()
            release.wait(2)
            return True

        app.is_port_available = probe
        worker = threading.Thread(target=lambda: app.is_port_available("COM4"), daemon=True)
        worker.start()
        self.assertTrue(started.wait(1))
        joins = []
        real_join = threading.Thread.join

        def spy(thread, timeout=None):
            joins.append(thread)
            return real_join(thread, timeout)

        with patch("serial_port_app.threading.Thread.join", spy):
            app._on_open_port()
        self.assertEqual(joins, [])
        self.assertTrue(worker.is_alive())
        self.assertTrue(app._open_wait_pending)
        self.assertIsNone(app._held_port)
        release.set()
        worker.join(1)
        self.assertFalse(worker.is_alive())
        app._port_scan_running = False
        app._poll_open_wait()
        app._reopen_held.assert_called_once_with("COM3")

    def test_open_during_startup_one_shot_waits_then_opens(self):
        app = _open_app(scan_devices=False)
        app._device_scan_running = True
        app._startup_device_scan_pending = False
        app._on_open_port()
        self.assertTrue(app._open_wait_pending)
        self.assertTrue(app._device_scan_stop_after_current)
        self.assertFalse(app.device_scan_var.get())
        app._reopen_held.assert_not_called()
        app._device_scan_running = False
        app._poll_open_wait()
        app._reopen_held.assert_called_once_with("COM3")

    def test_open_during_manual_identify_waits_and_does_not_release_early(self):
        app = _open_app()
        app._device_scan_running = True
        app._device_scan_lock = threading.Lock()
        self.assertTrue(app._device_scan_lock.acquire(blocking=False))
        app._release_serial = MagicMock()
        app._on_open_port()
        app._release_serial.assert_not_called()
        app._reopen_held.assert_not_called()
        self.assertTrue(app._open_wait_pending)
        app._device_scan_running = False
        app._poll_open_wait()
        app._release_serial.assert_called_once()
        app._reopen_held.assert_called_once_with("COM3")

    def test_open_with_boxes_on_and_no_scan_opens_immediately(self):
        app = _open_app()
        app._on_open_port()
        app._reopen_held.assert_called_once_with("COM3")
        self.assertEqual(app._held_port, "COM3")
        self.assertFalse(app._open_wait_pending)
        self.assertFalse(app.auto_port_scan_var.get())
        self.assertFalse(app.device_scan_var.get())
        self.assertTrue(app.show_in_use_var.get())
        self.assertFalse(app._device_scan_enabled)
        self.assertFalse(app._device_scan_stop_after_current)
        self.assertIsNone(app._auto_port_after_id)
        self.assertIsNone(app._auto_device_after_id)
        app.root.after_cancel.assert_any_call("port-after")
        app.root.after_cancel.assert_any_call("device-after")
        self.assertNotIn(OPEN_WAIT_POLL_MS, _after_delays(app))
        self.assertEqual(app.port_data[0][0], "Open")

    def test_pending_startup_one_shot_is_not_started_after_open(self):
        app = _open_app()
        app._startup_device_scan_pending = True
        app._device_scan_after_port = True
        app._port_scan_running = True
        app._set_automated_scanning = MagicMock()
        app._port_scan_lock = MagicMock()
        app._port_scan_lock.locked.return_value = True
        app.scan_available_ports = MagicMock()
        app._on_open_port()
        self.assertFalse(app._startup_device_scan_pending)
        self.assertFalse(app._device_scan_after_port)
        self.assertFalse(app.device_scan_var.get())
        SerialPortApp._finish_port_scan(app)
        app.scan_available_ports.assert_not_called()
        self.assertFalse(app._port_scan_running)
        self.assertTrue(app._open_wait_pending)
        app._poll_open_wait()
        app._reopen_held.assert_called_once_with("COM3")
        app.scan_available_ports.assert_not_called()

    def test_idle_open_clears_a_pending_one_shot_before_finish(self):
        app = _open_app()
        app._startup_device_scan_pending = True
        app._set_automated_scanning = MagicMock()
        app._port_scan_lock = MagicMock()
        app._port_scan_lock.locked.return_value = False
        app.scan_available_ports = MagicMock()
        app._on_open_port()
        self.assertFalse(app._startup_device_scan_pending)
        app._reopen_held.assert_called_once_with("COM3")
        SerialPortApp._finish_port_scan(app)
        app.scan_available_ports.assert_not_called()

    def test_open_does_not_block_or_join_the_ui_thread(self):
        app = _open_app()
        app._port_scan_running = True
        started = threading.Event()
        release = threading.Event()

        def blocked():
            started.set()
            release.wait(2)

        worker = threading.Thread(target=blocked, daemon=True)
        worker.start()
        self.assertTrue(started.wait(1))
        joins = []
        real_join = threading.Thread.join

        def spy(thread, timeout=None):
            joins.append(thread)
            return real_join(thread, timeout)

        with patch("serial_port_app.threading.Thread.join", spy):
            app._on_open_port()
        self.assertEqual(joins, [])
        self.assertTrue(worker.is_alive())
        self.assertTrue(app._port_scan_running)
        self.assertIn(OPEN_WAIT_POLL_MS, _after_delays(app))
        release.set()
        worker.join(1)

    def test_open_button_disabled_and_wait_status_while_scanning(self):
        app = _open_app()
        app._device_scan_running = True
        app._on_open_port()
        app._set_button_enabled.assert_any_call(
            app.open_port_button, False, text="Open"
        )
        texts = [
            call.kwargs.get("text")
            for call in app._set_button_enabled.call_args_list
            if call.args and call.args[0] is app.open_port_button
        ]
        self.assertIn("Open", texts)
        self.assertNotIn("Close", texts)
        app.port_status_var.set.assert_called_with(OPEN_WAIT_STATUS)
        self.assertEqual(OPEN_WAIT_STATUS, "Waiting for scan to finish...")

    def test_sync_during_the_wait_keeps_open_disabled(self):
        app = _open_app()
        app._port_scan_running = True
        app._on_open_port()
        app._set_button_enabled.reset_mock()
        app.port_status_var.set.reset_mock()
        app._sync_port_selection_ui()
        app._set_button_enabled.assert_any_call(
            app.open_port_button, False, text="Open"
        )
        app.port_status_var.set.assert_called_with(OPEN_WAIT_STATUS)

    def test_open_keeps_the_port_captured_at_click(self):
        app = _open_app("COM3")
        app.port_data.append(("Available", "COM4", "0x0403:0x6001", None, "FTDI", None))
        app._port_scan_running = True
        app._on_open_port()
        app.settings_port_var.set("COM4")
        app._on_open_port()
        app._port_scan_running = False
        app._poll_open_wait()
        app._reopen_held.assert_called_once_with("COM3")
        self.assertEqual(app._held_port, "COM3")

    def test_missing_port_after_the_wait_fails_to_open(self):
        app = _open_app()
        app._port_scan_running = True
        app._on_open_port()
        app._reopen_held = MagicMock(return_value=False)
        app._port_scan_running = False
        # Captured port is gone. Another row keeps the table from the empty state.
        app.port_data = [("Available", "COM4", "0x0403:0x6001", None, "FTDI", None)]
        app._poll_open_wait()
        self.assertIsNone(app._held_port)
        self.assertEqual(
            app._port_bottom_status_by_port["COM3"]["kind"], PORT_STATUS_KIND_FAILED
        )
        app.port_status_var.set.assert_called_with("COM 3 - Failed to open")

    def test_shutdown_drops_a_pending_open(self):
        app = _open_app()
        app._port_scan_running = True
        app._on_open_port()
        self.assertEqual(app._open_wait_after_id, "wait-id")
        app._save_window_placement = MagicMock(side_effect=RuntimeError("no window"))
        app._shutdown()
        self.assertFalse(app._open_wait_pending)
        self.assertIsNone(app._open_wait_port)
        app.root.after_cancel.assert_any_call("wait-id")
        app.root.destroy.assert_called_once()
        app._port_scan_running = False
        app._poll_open_wait()
        app._reopen_held.assert_not_called()

    def test_boxes_stay_off_after_close(self):
        app = _open_app()
        app._on_open_port()
        self.assertFalse(app.auto_port_scan_var.get())
        self.assertFalse(app.device_scan_var.get())
        self.assertEqual(app._held_port, "COM3")
        app._on_open_port()
        self.assertIsNone(app._held_port)
        self.assertFalse(app.auto_port_scan_var.get())
        self.assertFalse(app.device_scan_var.get())
        self.assertFalse(app._device_scan_enabled)
        self.assertEqual(app.port_data[0][0], "Available")

    def test_close_of_a_held_port_does_not_change_scan_boxes(self):
        app = _open_app(held="COM3")
        with patch("serial_port_app.apply_header_button_click") as header:
            app._on_open_port()
            header.assert_not_called()
        self.assertIsNone(app._held_port)
        self.assertTrue(app.auto_port_scan_var.get())
        self.assertTrue(app.device_scan_var.get())
        self.assertTrue(app.show_in_use_var.get())
        self.assertTrue(app._device_scan_enabled)
        app._reopen_held.assert_not_called()
        self.assertFalse(app._open_wait_pending)
        self.assertNotIn(OPEN_WAIT_POLL_MS, _after_delays(app))

    def test_open_does_not_use_the_header_button_path(self):
        app = _open_app()
        with patch("serial_port_app.apply_header_button_click") as header:
            app._on_open_port()
            header.assert_not_called()
        self.assertTrue(app.show_in_use_var.get())
        self.assertFalse(app.auto_port_scan_var.get())
        self.assertFalse(app.device_scan_var.get())

    def test_poll_keeps_waiting_while_either_scan_is_running(self):
        app = _open_app()
        app._port_scan_running = True
        app._device_scan_running = True
        app._on_open_port()
        app._port_scan_running = False
        app._poll_open_wait()
        app._reopen_held.assert_not_called()
        self.assertTrue(app._open_wait_pending)
        app._device_scan_running = False
        app._poll_open_wait()
        app._reopen_held.assert_called_once_with("COM3")


class DeviceScanStopsForOpenTests(unittest.TestCase):
    def test_remaining_ports_are_not_probed_after_open_unchecks(self):
        app = _worker_app(["COM3", "COM4", "COM9"])
        order = []

        def identify(port, *_args, **_kwargs):
            order.append(port)
            if port == "COM3":
                app._device_scan_stop_after_current = True
                app._device_scan_enabled = False
            return None, None, None

        app._identify_device_with_defs = identify
        app._scan_devices_worker()
        self.assertEqual(order, ["COM3"])

    def test_startup_one_shot_stops_after_the_current_port_when_open_asks(self):
        app = _worker_app(["COM3", "COM4", "COM9"])
        app._device_scan_enabled = False
        app.device_scan_var = _Flag(False)
        order = []

        def identify(port, *_args, **_kwargs):
            order.append(port)
            if port == "COM3":
                app._device_scan_stop_after_current = True
            return None, None, None

        app._identify_device_with_defs = identify
        app._scan_devices_worker()
        self.assertEqual(order, ["COM3"])

    def test_startup_one_shot_still_probes_every_port_without_open(self):
        app = _worker_app(["COM3", "COM4", "COM9"])
        app._device_scan_enabled = False
        app.device_scan_var = _Flag(False)
        order = []
        app._identify_device_with_defs = (
            lambda port, *_a, **_k: order.append(port) or (None, None, None)
        )
        app._scan_devices_worker()
        self.assertEqual(order, ["COM3", "COM4", "COM9"])

    def test_open_before_the_loop_starts_no_ports(self):
        app = _worker_app(["COM3", "COM4"])
        app._device_scan_stop_after_current = True
        app._device_scan_enabled = False
        order = []
        app._identify_device_with_defs = (
            lambda port, *_a, **_k: order.append(port) or (None, None, None)
        )
        app._scan_devices_worker()
        self.assertEqual(order, [])


if __name__ == "__main__":
    unittest.main()
