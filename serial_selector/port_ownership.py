"""Linux port-busy checks that do not need a live serial device.

Lock-file parsing and the /proc fd scan take their inputs as arguments so
tests can point them at a temp directory. Windows does not call this module.
"""

import errno
import os
import re
import sys

# Traditional UUCP/HDB lock directories. /var/lock is often a symlink to
# /run/lock; callers still pass both and identical paths are read once.
DEFAULT_LOCK_DIRS = ("/var/lock", "/run/lock")
LOCK_PREFIX = "LCK.."
_PROC_DELETED = " (deleted)"
_ASCII_LOCK_BYTES = set(b"0123456789 \t\r\n")
_PID_PREFIX = re.compile(br"[ \t\r\n]*([0-9]+)")


def lock_file_name(port):
    """`LCK..<ttyname>` for `/dev/ttyUSB0` -> `LCK..ttyUSB0`."""
    text = str(port).strip().replace("\\", "/")
    base = os.path.basename(text)
    if not base or base in (".", ".."):
        return None
    return LOCK_PREFIX + base


def parse_lock_pid(data):
    """PID from a UUCP lock file, or None when the bytes are not a PID.

    ASCII form is a decimal PID with optional space padding and a trailing
    newline (`%10d\\n` or `%d\\n`). A 4-byte file that is not ASCII is a
    native-endian binary PID. Linux PIDs below pid_max always include a
    NUL in that 4-byte form, so they are not read as ASCII.
    """
    if data is None:
        return None
    if isinstance(data, str):
        raw = data.encode("ascii", "ignore")
    else:
        raw = bytes(data)
    if raw and all(byte in _ASCII_LOCK_BYTES for byte in raw):
        match = _PID_PREFIX.match(raw)
        if match is None:
            return None
        rest = raw[match.end() :]
        if any(byte not in b" \t\r\n" for byte in rest):
            return None
        try:
            return int(match.group(1))
        except ValueError:
            return None
    if len(raw) == 4:
        return int.from_bytes(raw, sys.byteorder)
    return None


def pid_is_alive(pid):
    """True when `pid` is a live process. Signal 0 does not kill it."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def lock_contents_are_held(data, pid_alive):
    """True when a lock file's contents name a live owner.

    Empty files are not a lock. A parsed PID that is dead is stale and is
    ignored. Non-empty bytes that are not a PID stay held: the owner cannot
    be shown to be dead.
    """
    if data is None:
        return False
    if isinstance(data, str):
        raw = data.encode("ascii", "ignore")
    else:
        raw = bytes(data)
    if not raw.strip(b"\x00 \t\r\n"):
        return False
    pid = parse_lock_pid(raw)
    if pid is None:
        return True
    if pid <= 0:
        return False
    try:
        return bool(pid_alive(pid))
    except Exception:
        return True


def port_held_by_lock_file(port, lock_dirs=DEFAULT_LOCK_DIRS, pid_alive=None):
    """True when `/var/lock` or `/run/lock` has a live `LCK..<ttyname>`."""
    if pid_alive is None:
        pid_alive = pid_is_alive
    filename = lock_file_name(port)
    if not filename:
        return False
    seen = set()
    for directory in lock_dirs:
        if not directory:
            continue
        path = os.path.join(os.fspath(directory), filename)
        try:
            key = os.path.realpath(path)
        except OSError:
            key = os.path.abspath(path)
        if key in seen:
            continue
        seen.add(key)
        try:
            with open(path, "rb") as handle:
                data = handle.read(64)
        except FileNotFoundError:
            continue
        except OSError:
            return True
        if lock_contents_are_held(data, pid_alive):
            return True
    return False


def link_targets_device(target, device):
    """True when a `/proc/<pid>/fd` symlink text is this device node."""
    if target is None or device is None:
        return False
    text = str(target).strip()
    if text.endswith(_PROC_DELETED):
        text = text[: -len(_PROC_DELETED)].rstrip()
    device_text = str(device).strip()
    if not text or not device_text:
        return False
    if text == device_text:
        return True
    if not text.startswith("/") or not device_text.startswith("/"):
        return False
    try:
        return os.path.realpath(text) == os.path.realpath(device_text)
    except OSError:
        return False


def other_process_holds_device(device, proc_root="/proc", own_pid=None):
    """True when a process other than `own_pid` has `device` open.

    Scans `<proc_root>/<pid>/fd` symlink text. `PermissionError` (another
    user's process) is skipped. `proc_root` is injectable for tests.
    """
    if own_pid is None:
        own_pid = os.getpid()
    try:
        own_pid = int(own_pid)
    except (TypeError, ValueError):
        own_pid = os.getpid()
    root = os.fspath(proc_root)
    try:
        entries = list(os.scandir(root))
    except (FileNotFoundError, NotADirectoryError, PermissionError, OSError):
        return False
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            pid = int(entry.name)
        except ValueError:
            continue
        if pid == own_pid:
            continue
        fd_dir = os.path.join(entry.path, "fd")
        try:
            fds = list(os.scandir(fd_dir))
        except PermissionError:
            continue
        except (FileNotFoundError, NotADirectoryError, OSError):
            continue
        for fd in fds:
            try:
                target = os.readlink(fd.path)
            except PermissionError:
                continue
            except (FileNotFoundError, OSError):
                continue
            if link_targets_device(target, device):
                return True
    return False


def serial_fileno(ser):
    """Integer fd for a POSIX serial object, or None."""
    try:
        fd = getattr(ser, "fd", None)
    except Exception:
        return None
    if isinstance(fd, int) and fd >= 0:
        return fd
    return None


def nonblocking_exclusive_flock(fd, flock, lock_ex_nb):
    """True when `LOCK_EX|LOCK_NB` is acquired. False when the port is busy.

    Other `OSError`s propagate. The caller unlocks an acquired lock.
    """
    try:
        flock(fd, lock_ex_nb)
    except BlockingIOError:
        return False
    except OSError as exc:
        if exc.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
            return False
        raise
    return True


def unlock_flock(fd, flock, lock_un):
    try:
        flock(fd, lock_un)
    except OSError:
        pass


def probe_flock_busy(fd, *, flock, lock_ex_nb, lock_un):
    """True when a non-blocking exclusive flock cannot be taken.

    A lock this call acquires is released before returning so a probe does
    not leave the port locked.
    """
    if not nonblocking_exclusive_flock(fd, flock, lock_ex_nb):
        return True
    unlock_flock(fd, flock, lock_un)
    return False


def arm_release_on_close(ser, release):
    """Run `release(ser)` immediately before the port's existing close."""
    if getattr(ser, "_exclusive_close_armed", False):
        return
    original = ser.close

    def close(*args, **kwargs):
        try:
            release(ser)
        except Exception:
            pass
        return original(*args, **kwargs)

    ser.close = close
    try:
        ser._exclusive_close_armed = True
    except Exception:
        pass


def enable_tty_exclusive(ser):
    """`TIOCEXCL` on an open POSIX port. Close runs `TIOCNXCL` first.

    Returns False when the object has no fd (unit-test fakes). Raises
    `OSError` when the ioctl fails so the caller can drop the port.
    """
    fd = serial_fileno(ser)
    if fd is None:
        return False
    import fcntl
    import termios

    exclusive = getattr(termios, "TIOCEXCL", None)
    release_code = getattr(termios, "TIOCNXCL", None)
    if exclusive is None or release_code is None:
        return False
    fcntl.ioctl(fd, exclusive)

    def release(port):
        current = serial_fileno(port)
        if current is None:
            return
        try:
            fcntl.ioctl(current, release_code)
        except OSError:
            pass

    arm_release_on_close(ser, release)
    return True
