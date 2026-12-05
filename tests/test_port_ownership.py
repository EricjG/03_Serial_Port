"""Linux lock-file and /proc In Use checks. Windows open path stays the old probe."""

import errno
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_device_identity import (  # stubs tk/serial before serial_port_app
    FakeSerial,
    FakeSerialTests,
    SerialException,
    _bare_app,
)
from tests import test_device_identity as identity_tests
from serial_selector.port_ownership import (
    arm_release_on_close,
    enable_tty_exclusive,
    link_targets_device,
    lock_contents_are_held,
    lock_file_name,
    other_process_holds_device,
    parse_lock_pid,
    pid_is_alive,
    port_held_by_lock_file,
    probe_flock_busy,
)
from serial_port_app import (
    PORT_OPEN_TIMEOUT,
    SerialPortApp,
    open_serial_idle_dtr,
)


def _ascii_lock(pid):
    return ("%10d\n" % pid).encode("ascii")


class ParseLockPidTests(unittest.TestCase):
    def test_padded_ascii_and_short_ascii(self):
        self.assertEqual(parse_lock_pid(_ascii_lock(4321)), 4321)
        self.assertEqual(parse_lock_pid(b"100\n"), 100)
        self.assertEqual(parse_lock_pid("99\n"), 99)

    def test_binary_pid_is_native_endian(self):
        pid = 12345
        raw = pid.to_bytes(4, sys.byteorder)
        self.assertIn(0, raw)
        self.assertEqual(parse_lock_pid(raw), pid)

    def test_empty_and_garbage(self):
        self.assertIsNone(parse_lock_pid(b""))
        self.assertIsNone(parse_lock_pid(b"\n"))
        self.assertIsNone(parse_lock_pid(b"not-a-pid"))
        self.assertIsNone(parse_lock_pid(b"12 34\n"))

    def test_lock_name_uses_tty_basename(self):
        self.assertEqual(lock_file_name("/dev/ttyUSB0"), "LCK..ttyUSB0")
        self.assertEqual(lock_file_name("COM4"), "LCK..COM4")
        self.assertIsNone(lock_file_name(""))


class LockFileHeldTests(unittest.TestCase):
    def test_live_pid_in_var_lock_or_run_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            var_lock = root / "var" / "lock"
            run_lock = root / "run" / "lock"
            var_lock.mkdir(parents=True)
            run_lock.mkdir(parents=True)
            alive = lambda pid: pid == 4321
            self.assertFalse(
                port_held_by_lock_file(
                    "/dev/ttyUSB0",
                    lock_dirs=(var_lock, run_lock),
                    pid_alive=alive,
                )
            )
            (var_lock / "LCK..ttyUSB0").write_bytes(_ascii_lock(4321))
            self.assertTrue(
                port_held_by_lock_file(
                    "/dev/ttyUSB0",
                    lock_dirs=(var_lock, run_lock),
                    pid_alive=alive,
                )
            )
            (var_lock / "LCK..ttyUSB0").unlink()
            (run_lock / "LCK..ttyACM1").write_bytes(b"100\n")
            self.assertTrue(
                port_held_by_lock_file(
                    "/dev/ttyACM1",
                    lock_dirs=(var_lock, run_lock),
                    pid_alive=lambda pid: pid == 100,
                )
            )
            self.assertFalse(
                port_held_by_lock_file(
                    "/dev/ttyUSB0",
                    lock_dirs=(var_lock, run_lock),
                    pid_alive=alive,
                )
            )

    def test_dead_pid_is_stale_and_not_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_dir = Path(tmp)
            path = lock_dir / "LCK..ttyUSB0"
            path.write_bytes(_ascii_lock(99))
            self.assertFalse(
                port_held_by_lock_file(
                    "/dev/ttyUSB0",
                    lock_dirs=(lock_dir,),
                    pid_alive=lambda pid: False,
                )
            )
            self.assertTrue(path.is_file())
            self.assertEqual(path.read_bytes(), _ascii_lock(99))

    def test_stale_file_does_not_hide_a_live_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stale = root / "stale"
            live = root / "live"
            stale.mkdir()
            live.mkdir()
            (stale / "LCK..ttyUSB0").write_bytes(_ascii_lock(1))
            (live / "LCK..ttyUSB0").write_bytes(_ascii_lock(2))
            self.assertTrue(
                port_held_by_lock_file(
                    "/dev/ttyUSB0",
                    lock_dirs=(stale, live),
                    pid_alive=lambda pid: pid == 2,
                )
            )

    def test_empty_is_not_held_unparseable_is(self):
        self.assertFalse(lock_contents_are_held(b"", lambda pid: True))
        self.assertFalse(lock_contents_are_held(b"\n", lambda pid: True))
        self.assertFalse(lock_contents_are_held(b"\x00\x00\x00\x00", lambda pid: True))
        self.assertTrue(lock_contents_are_held(b"not-a-pid", lambda pid: False))

    def test_unreadable_lock_file_is_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("builtins.open", side_effect=PermissionError("denied")):
                self.assertTrue(
                    port_held_by_lock_file(
                        "/dev/ttyUSB0",
                        lock_dirs=(tmp,),
                        pid_alive=lambda pid: False,
                    )
                )

    def test_pid_is_alive_treats_permission_error_as_live(self):
        with patch(
            "serial_selector.port_ownership.os.kill",
            side_effect=PermissionError("nope"),
        ):
            self.assertTrue(pid_is_alive(50))
        with patch(
            "serial_selector.port_ownership.os.kill",
            side_effect=ProcessLookupError("gone"),
        ):
            self.assertFalse(pid_is_alive(50))
        self.assertFalse(pid_is_alive(0))
        self.assertFalse(pid_is_alive(-3))


class ProcFdScanTests(unittest.TestCase):
    def _tree(self, root, pid, fd, target):
        fd_dir = Path(root) / str(pid) / "fd"
        fd_dir.mkdir(parents=True, exist_ok=True)
        path = fd_dir / str(fd)
        path.write_text(str(target))
        return str(path)

    def test_other_pid_holding_device_is_in_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            holder = self._tree(tmp, 10, 3, "/dev/ttyUSB0")
            ours = self._tree(tmp, 7, 4, "/dev/ttyUSB0")
            other = self._tree(tmp, 11, 3, "/dev/ttyACM0")
            # Pid 7 is "us" only for the skip check below; its fd is a
            # different device so it does not count as a ttyUSB0 holder.
            links = {
                holder: "/dev/ttyUSB0",
                ours: "/dev/ttyS1",
                other: "/dev/ttyACM0",
            }
            with patch(
                "serial_selector.port_ownership.os.readlink",
                side_effect=lambda path: links[str(path)],
            ):
                self.assertTrue(
                    other_process_holds_device(
                        "/dev/ttyUSB0", proc_root=tmp, own_pid=7
                    )
                )
                self.assertFalse(
                    other_process_holds_device(
                        "/dev/ttyUSB0", proc_root=tmp, own_pid=10
                    )
                )
                self.assertFalse(
                    other_process_holds_device(
                        "/dev/ttyS0", proc_root=tmp, own_pid=1
                    )
                )

    def test_deleted_suffix_and_realpath_alias(self):
        self.assertTrue(link_targets_device("/dev/ttyUSB0 (deleted)", "/dev/ttyUSB0"))
        self.assertFalse(link_targets_device("socket:[5]", "/dev/ttyUSB0"))
        with patch(
            "serial_selector.port_ownership.os.path.realpath",
            side_effect=lambda path: {
                "/dev/serial/by-id/usb": "/dev/ttyUSB0",
                "/dev/ttyUSB0": "/dev/ttyUSB0",
            }.get(path, path),
        ):
            self.assertTrue(
                link_targets_device("/dev/serial/by-id/usb", "/dev/ttyUSB0")
            )

    def test_permission_error_on_another_user_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            hidden = self._tree(tmp, 50, 3, "/dev/ttyUSB0")
            holder = self._tree(tmp, 60, 4, "/dev/ttyUSB0")
            real_scandir = os.scandir

            def scandir(path):
                text = os.fspath(path)
                if text.replace("\\", "/").endswith("/50/fd"):
                    raise PermissionError(13, "Permission denied", text)
                return real_scandir(path)

            links = {holder: "/dev/ttyUSB0", hidden: "/dev/ttyUSB0"}
            with patch(
                "serial_selector.port_ownership.os.scandir", side_effect=scandir
            ), patch(
                "serial_selector.port_ownership.os.readlink",
                side_effect=lambda path: links[str(path)],
            ):
                self.assertTrue(
                    other_process_holds_device(
                        "/dev/ttyUSB0", proc_root=tmp, own_pid=1
                    )
                )

            (Path(tmp) / "60").rename(Path(tmp) / "gone-not-a-pid")
            with patch(
                "serial_selector.port_ownership.os.scandir", side_effect=scandir
            ):
                self.assertFalse(
                    other_process_holds_device(
                        "/dev/ttyUSB0", proc_root=tmp, own_pid=1
                    )
                )

    def test_missing_proc_root_is_not_held(self):
        missing = os.path.join(tempfile.gettempdir(), "no-such-proc-root-fr44")
        self.assertFalse(
            other_process_holds_device("/dev/ttyUSB0", proc_root=missing, own_pid=1)
        )

    def test_non_pid_directory_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp, "self", 3, "/dev/ttyUSB0")
            # "self" is not all digits; rewrite the folder name.
            numbered = Path(tmp) / "self"
            junk = Path(tmp) / "self"
            if numbered.exists():
                junk = Path(tmp) / "not-a-pid"
                numbered.rename(junk)
            link = junk / "fd" / "3"
            with patch(
                "serial_selector.port_ownership.os.readlink",
                return_value="/dev/ttyUSB0",
            ):
                self.assertFalse(
                    other_process_holds_device(
                        "/dev/ttyUSB0", proc_root=tmp, own_pid=1
                    )
                )
            self.assertTrue(link.is_file())


class FlockProbeTests(unittest.TestCase):
    def test_acquired_lock_is_released(self):
        calls = []

        def flock(fd, op):
            calls.append((fd, op))

        self.assertFalse(
            probe_flock_busy(4, flock=flock, lock_ex_nb=99, lock_un=1)
        )
        self.assertEqual(calls, [(4, 99), (4, 1)])

    def test_blocking_io_and_eacces_are_busy(self):
        def blocked(fd, op):
            raise BlockingIOError(errno.EAGAIN, "busy")

        self.assertTrue(
            probe_flock_busy(4, flock=blocked, lock_ex_nb=99, lock_un=1)
        )

        def denied(fd, op):
            raise OSError(errno.EACCES, "denied")

        self.assertTrue(
            probe_flock_busy(4, flock=denied, lock_ex_nb=99, lock_un=1)
        )

    def test_unexpected_oserror_propagates(self):
        def bad(fd, op):
            raise OSError(errno.EBADF, "bad fd")

        with self.assertRaises(OSError):
            probe_flock_busy(4, flock=bad, lock_ex_nb=99, lock_un=1)


class ExclusiveCloseTests(unittest.TestCase):
    def test_release_runs_before_close_and_only_once(self):
        order = []

        class Port:
            def close(self):
                order.append("close")

        port = Port()

        def release(ser):
            order.append("release")
            raise OSError("ioctl failed")

        arm_release_on_close(port, release)
        arm_release_on_close(port, lambda ser: order.append("second"))
        port.close()
        self.assertEqual(order, ["release", "close"])

    @unittest.skipUnless(os.name == "posix", "TIOCEXCL is a POSIX ioctl")
    def test_enable_ioctls_excl_then_nxcl_before_close(self):
        import fcntl
        import termios

        calls = []

        class Port:
            fd = 6

            def close(self):
                calls.append("close")

        port = Port()

        def ioctl(fd, request):
            calls.append((fd, request))

        with patch.object(fcntl, "ioctl", ioctl):
            self.assertTrue(enable_tty_exclusive(port))
            port.close()
        self.assertEqual(
            calls,
            [(6, termios.TIOCEXCL), (6, termios.TIOCNXCL), "close"],
        )


class PlatformOpenTests(FakeSerialTests):
    def test_windows_open_does_not_pass_exclusive_or_ioctl(self):
        with patch("serial_port_app.os.name", "nt"), patch(
            "serial_port_app.serial.Serial", FakeSerial
        ), patch("serial_port_app.enable_tty_exclusive") as exclusive:
            ser = open_serial_idle_dtr("COM3", timeout=1, baudrate=115200)
        exclusive.assert_not_called()
        self.assertNotIn("exclusive", ser.kwargs)
        self.assertEqual(ser.kwargs.get("baudrate"), 115200)
        self.assertFalse(getattr(ser, "_exclusive_close_armed", False))

    def test_windows_availability_probe_is_the_original_open_and_close(self):
        app = _bare_app()
        seen = []

        def spy(port, **kwargs):
            seen.append((port, kwargs))
            raise SerialException("busy")

        with patch("serial_port_app.os.name", "nt"), patch(
            "serial_port_app.sys.platform", "win32"
        ), patch("serial_port_app.open_serial_idle_dtr", spy), patch(
            "serial_port_app.port_held_by_lock_file"
        ) as lock_file, patch(
            "serial_port_app.other_process_holds_device"
        ) as proc, patch(
            "serial_port_app._linux_flock_busy"
        ) as flock:
            self.assertFalse(SerialPortApp.is_port_available(app, "COM4"))
        self.assertEqual(seen, [("COM4", {"timeout": PORT_OPEN_TIMEOUT})])
        lock_file.assert_not_called()
        proc.assert_not_called()
        flock.assert_not_called()

    def test_windows_probe_success_does_not_use_linux_checks(self):
        app = _bare_app()
        with patch("serial_port_app.os.name", "nt"), patch(
            "serial_port_app.sys.platform", "win32"
        ), patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.port_held_by_lock_file",
            side_effect=AssertionError("lock file"),
        ), patch(
            "serial_port_app.other_process_holds_device",
            side_effect=AssertionError("proc"),
        ), patch(
            "serial_port_app._linux_flock_busy",
            side_effect=AssertionError("flock"),
        ):
            self.assertTrue(SerialPortApp.is_port_available(app, "COM4"))
        ser = FakeSerial.instances[0]
        self.assertNotIn("exclusive", ser.kwargs)
        self.assertGreaterEqual(ser.close_calls, 1)
        self.assertFalse(ser.is_open)

    def test_posix_hold_open_sets_exclusive_and_tiocexcl(self):
        with patch("serial_port_app.os.name", "posix"), patch(
            "serial_port_app.serial.Serial", FakeSerial
        ), patch("serial_port_app.enable_tty_exclusive") as exclusive:
            ser = open_serial_idle_dtr("/dev/ttyUSB0", timeout=1, baudrate=9600)
        self.assertEqual(ser.kwargs.get("exclusive"), True)
        exclusive.assert_called_once_with(ser)

    def test_tiocexcl_failure_closes_and_raises(self):
        with patch("serial_port_app.os.name", "posix"), patch(
            "serial_port_app.serial.Serial", FakeSerial
        ), patch(
            "serial_port_app.enable_tty_exclusive",
            side_effect=OSError("TIOCEXCL"),
        ):
            with self.assertRaises(SerialException):
                open_serial_idle_dtr("/dev/ttyUSB0", timeout=1)
        ser = FakeSerial.instances[0]
        self.assertEqual(ser.kwargs.get("exclusive"), True)
        self.assertGreaterEqual(ser.close_calls, 1)
        self.assertFalse(ser.is_open)

    def test_linux_probe_does_not_keep_exclusive(self):
        app = _bare_app()
        with patch("serial_port_app.os.name", "posix"), patch(
            "serial_port_app.sys.platform", "linux"
        ), patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app.port_held_by_lock_file", return_value=False
        ) as lock_file, patch(
            "serial_port_app.other_process_holds_device", return_value=False
        ) as proc, patch(
            "serial_port_app.enable_tty_exclusive"
        ) as exclusive:
            self.assertTrue(SerialPortApp.is_port_available(app, "/dev/ttyUSB0"))
        ser = FakeSerial.instances[0]
        self.assertNotIn("exclusive", ser.kwargs)
        self.assertNotIn("lock", ser.kwargs)
        exclusive.assert_not_called()
        self.assertGreaterEqual(ser.close_calls, 1)
        self.assertFalse(ser.is_open)
        lock_file.assert_called_once_with("/dev/ttyUSB0")
        proc.assert_called_once_with("/dev/ttyUSB0")

    def test_linux_in_use_when_open_flock_lock_file_or_proc_fails(self):
        app = _bare_app()

        class WithFd(FakeSerial):
            def __init__(self, port=None, **kwargs):
                super().__init__(port, **kwargs)
                self.fd = 3

        def available(**locks):
            flock = locks.get("flock", False)
            lock_file = locks.get("lock_file", False)
            proc = locks.get("proc", False)
            with patch("serial_port_app.os.name", "posix"), patch(
                "serial_port_app.sys.platform", "linux"
            ), patch("serial_port_app.serial.Serial", WithFd), patch(
                "serial_port_app._linux_flock_busy", return_value=flock
            ) as flock_mock, patch(
                "serial_port_app.port_held_by_lock_file", return_value=lock_file
            ), patch(
                "serial_port_app.other_process_holds_device", return_value=proc
            ):
                result = SerialPortApp.is_port_available(app, "/dev/ttyUSB0")
            ser = WithFd.instances[-1]
            self.assertGreaterEqual(ser.close_calls, 1)
            self.assertFalse(ser.is_open)
            self.assertNotIn("exclusive", ser.kwargs)
            return result, flock_mock

        self.assertFalse(available(flock=True)[0])
        self.assertFalse(available(lock_file=True)[0])
        self.assertFalse(available(proc=True)[0])
        ok, flock_mock = available()
        self.assertTrue(ok)
        flock_mock.assert_called_once()

        FakeSerial.fail_open = True
        with patch("serial_port_app.os.name", "posix"), patch(
            "serial_port_app.sys.platform", "linux"
        ), patch("serial_port_app.serial.Serial", FakeSerial), patch(
            "serial_port_app._linux_flock_busy",
            side_effect=AssertionError("flock after failed open"),
        ):
            self.assertFalse(SerialPortApp.is_port_available(app, "/dev/ttyUSB0"))

    def test_held_port_stays_open_and_is_not_probed(self):
        app = identity_tests.OpenPortScanSkipTests()._open_app()
        app._port_scan_full = True
        before = list(app.port_data)
        with patch(
            "serial_port_app.port_held_by_lock_file", return_value=True
        ), patch(
            "serial_port_app.other_process_holds_device", return_value=True
        ), patch("serial_port_app._linux_flock_busy", return_value=True):
            app._scan_ports_worker()
        app.is_port_available.assert_not_called()
        self.assertEqual(app.port_data, before)
        self.assertEqual(app.port_data[0][0], "Open")
        logs = [call.args[0] for call in app._log_cont.call_args_list if call.args]
        self.assertIn("Skipped, port is Open", logs[1])


class RealProcSymlinkTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "proc fd entries are symlinks")
    def test_temp_proc_symlink_matches_realpath(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            device = root / "dev" / "ttyUSB0"
            device.parent.mkdir()
            device.write_text("")
            alias = root / "by-id" / "usb"
            alias.parent.mkdir()
            alias.symlink_to(device)
            fd_dir = root / "proc" / "40" / "fd"
            fd_dir.mkdir(parents=True)
            (fd_dir / "3").symlink_to(alias)
            self.assertTrue(
                other_process_holds_device(
                    str(device), proc_root=root / "proc", own_pid=1
                )
            )
            self.assertFalse(
                other_process_holds_device(
                    str(device), proc_root=root / "proc", own_pid=40
                )
            )
