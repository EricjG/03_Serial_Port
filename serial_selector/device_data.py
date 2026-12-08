"""Load, migrate, and validate device data files (no Tkinter, no serial)."""

from __future__ import annotations

import json
import os
import re
import time

STANDARD_BAUD_RATES = (
    300,
    1200,
    2400,
    4800,
    9600,
    14400,
    19200,
    28800,
    38400,
    57600,
    115200,
    230400,
    460800,
    921600,
)

UNKNOWN_UART_VID = "0x0000"
UNKNOWN_UART_PID = "0x0000"
UNKNOWN_UART_MANUFACTURER = "Unknown"
UNKNOWN_UART_MODEL = "Port"

# Default DB9 / DE-9 RS-232 DTE block (deck slide 9). Every serial_ports.json
# entry uses this, including the Unknown Port row written when the file is missing.
DEFAULT_DB9_PINS = (
    ("DCD", 1, "±12"),
    ("RXD", 2, "±12"),
    ("TXD", 3, "±12"),
    ("DTR", 4, "±12"),
    ("GND", 5, "0.0"),
    ("DSR", 6, "±12"),
    ("RTS", 7, "±12"),
    ("CTS", 8, "±12"),
    ("RI", 9, "±12"),
)


def default_db9_hardware():
    """Standard DB9-Male hardware block shared by every serial_ports.json entry."""
    return {
        "total_pins": 9,
        "interfaces": ["DB9-Male"],
        "pins": [
            {"signal": signal, "pin": pin, "voltage": voltage, "current": "NA"}
            for signal, pin, voltage in DEFAULT_DB9_PINS
        ],
    }


def unknown_uart_ic_entry():
    """Fallback serial_ports.json row for ports with no VID:PID match."""
    return {
        "manufacturer": UNKNOWN_UART_MANUFACTURER,
        "model": UNKNOWN_UART_MODEL,
        "vid": UNKNOWN_UART_VID,
        "pid": UNKNOWN_UART_PID,
        "serial_parameters": {
            "min_baud": 300,
            "max_baud": 921600,
            "baud_rates": list(STANDARD_BAUD_RATES),
            "data_bits": [8, 7, 6, 5],
            "stop_bits": [1, 2],
            "parity": ["None", "Odd", "Even", "Mark", "Space"],
            "flow_control": ["None", "XON/XOFF", "RTS/CTS", "DTR/DSR", "Full"],
        },
        "hardware": default_db9_hardware(),
    }


def is_unknown_uart_ic(ic):
    """True for the 0x0000:0x0000 Unknown Port catalog entry."""
    if not isinstance(ic, dict):
        return False
    vid = parse_usb_id(ic.get("vid"))
    if vid != 0:
        return False
    pid_raw = ic.get("pid")
    if pid_raw in (None, ""):
        return True
    return parse_usb_id(pid_raw) == 0


def unknown_uart_ic(ics):
    """The Unknown Port catalog entry, or None if the file has no fallback row."""
    for ic in ics or []:
        if is_unknown_uart_ic(ic):
            return ic
    return None

PARITY_TO_CODE = {
    "N": "N",
    "NONE": "N",
    "E": "E",
    "EVEN": "E",
    "O": "O",
    "ODD": "O",
    "M": "M",
    "MARK": "M",
    "S": "S",
    "SPACE": "S",
}

_DEVICE_FORMAT_KEYS = (
    "manufacturer",
    "model",
    "type",
    "short_description",
    "long_description",
)

RESET_LINES = ("DTR", "RTS")
TTL_LEVELS = ("High", "Low")
WAIT_FOR_POLL_S = 0.05
# RTS/CTS makes ser.write wait until CTS is asserted. Probe commands are a
# few bytes; this is the cap when the step has no longer budget of its own.
# A missing write_timeout waits forever (device off, or a peer that never
# drives CTS).
WRITE_TIMEOUT_FLOOR_S = 0.25
CTS_NOT_ASSERTED = "CTS not asserted"
WRITE_TIMED_OUT = "Write timed out (CTS not asserted?)"
# Mocked sleep returns in microseconds. That must not abort a wait. Only a
# read that actually blocked (banner still arriving) trips the wall clock.
_WALL_BUDGET_GRACE_S = 0.05
_TIMEOUT_UNSET = object()


class _BlankMissing(dict):
    def __missing__(self, key):
        return ""


def parse_usb_id(value):
    """USB vendor/product ID as int, or None. Accepts hex, decimal, and '0x10C4:0xEA60'."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() == "unknown":
            return None
        if ":" in text:
            text = text.split(":", 1)[0].strip()
        try:
            return int(text, 0)
        except ValueError:
            if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
                return int(text, 10)
            return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_vid_pid(vid, pid=None):
    """Return (vid_int_or_None, pid_int_or_None). Splits '0x10C4:0xEA60' when pid is omitted."""
    if pid is None and isinstance(vid, str):
        text = vid.strip()
        for sep in (":", "/"):
            if sep in text:
                left, right = text.split(sep, 1)
                return parse_usb_id(left), parse_usb_id(right)
    return parse_usb_id(vid), parse_usb_id(pid)


def format_usb_id(value):
    """Canonical file form, e.g. '0x10C4'. None if the value is not an ID."""
    number = parse_usb_id(value)
    if number is None:
        return None
    return f"0x{number:04X}"


def connected_device_label(device):
    """Dropdown / fallback name: Manufacturer model [- long_description]."""
    if not device:
        return None
    name = " ".join(
        part
        for part in (device.get("manufacturer"), device.get("model"))
        if part
    ).strip()
    long_desc = (device.get("long_description") or "").strip()
    if name and long_desc:
        return f"{name} - {long_desc}"
    return name or long_desc or None


def format_device_column(device, match_groups=None):
    """Fill identify device_column from device fields and regex named groups."""
    response = _response_view(device)
    template = (response.get("device_column") or "").strip()
    values = {key: device.get(key) or "" for key in _DEVICE_FORMAT_KEYS}
    if match_groups:
        for key, value in match_groups.items():
            if value is not None:
                values[key] = value
    if template:
        try:
            text = re.sub(r"\s+", " ", template.format_map(_BlankMissing(values))).strip()
            if text:
                return text
        except (ValueError, IndexError):
            pass
    return connected_device_label(device)


def baud_rates_for_device(device):
    """Device baud list, or the standard list when it is missing/empty."""
    if not device:
        return list(STANDARD_BAUD_RATES)
    params = device.get("serial_parameters") or {}
    rates = params.get("baud_rates") or []
    return list(rates) if rates else list(STANDARD_BAUD_RATES)


def _standard_baud_rates_in_range(min_baud, max_baud):
    """STANDARD_BAUD_RATES inside min_baud..max_baud (inclusive). None bound = open."""
    rates = []
    for baud in STANDARD_BAUD_RATES:
        if min_baud is not None and baud < min_baud:
            continue
        if max_baud is not None and baud > max_baud:
            continue
        rates.append(baud)
    return rates


def _chip_baud_rates(uart_ic):
    """serial_ports.json chip Baud list, or STANDARD_BAUD_RATES in min_baud..max_baud."""
    params = (uart_ic or {}).get("serial_parameters") or {}
    rates = []
    seen = set()
    for item in params.get("baud_rates") or []:
        baud = _as_int(item)
        if baud is None or baud <= 0 or baud in seen:
            continue
        seen.add(baud)
        rates.append(baud)
    if rates:
        return rates
    return _standard_baud_rates_in_range(
        _as_int(params.get("min_baud")),
        _as_int(params.get("max_baud")),
    )


def baud_rates_for_picker(device=None, uart_ic=None):
    """Baud dropdown: serial_ports.json chip rates; else STANDARD_BAUD_RATES.

    If the selected port matches a serial_ports.json chip (VID/PID), use that
    chip's serial_parameters.baud_rates. If baud_rates is missing/empty, use
    STANDARD_BAUD_RATES filtered to the chip's min_baud..max_baud (inclusive).
    An unknown port (no VID/PID match) uses the Unknown Port catalog entry
    when match_uart_ic falls back to it; otherwise the UI-slide standard
    list (no 600). A selected device does not shrink this list; it only
    preselects its first baud when that rate is already in the list.
    """
    _ = device
    if uart_ic:
        rates = _chip_baud_rates(uart_ic)
        if rates:
            return rates
    return list(STANDARD_BAUD_RATES)


def default_baud(device):
    rates = baud_rates_for_device(device)
    return rates[0] if rates else None


def _device_load_name(device):
    """Manufacturer + model for a devices.json load error, or 'device'."""
    if not isinstance(device, dict):
        return "device"
    manufacturer = str(device.get("manufacturer") or "").strip()
    model = str(device.get("model") or "").strip()
    return " ".join(part for part in (manufacturer, model) if part) or "device"


def _normalize_data_bits(value):
    return _as_int(value, 8)


def _normalize_stop_bits(stop):
    stop_f = _as_float(stop, 1.0)
    if stop_f is None:
        stop_f = 1.0
    if float(stop_f) == int(stop_f):
        return int(stop_f)
    return stop_f


def _stored_flow(value):
    """Keep the file's flow spelling. The UI maps aliases when it displays them."""
    if value is None or value == "":
        return "None"
    return str(value)


def _is_setting_list(value):
    return isinstance(value, (list, tuple)) and not isinstance(value, (str, bytes))


def _first_setting(params, keys):
    """(json key, raw value) for the first key present, else (canonical, None)."""
    if isinstance(params, dict):
        for key in keys:
            if key in params:
                return key, params.get(key)
    return keys[0], None


def _indexed_setting(value, index, normalize, default):
    """Scalar and a one-item list apply to every baud. Longer lists pair by index."""
    if _is_setting_list(value):
        if len(value) == 1:
            raw = value[0]
        elif 0 <= index < len(value):
            raw = value[index]
        elif value:
            raw = value[0]
        else:
            raw = None
    else:
        raw = value
    if raw is None or raw == "":
        return default
    return normalize(raw)


def serial_profiles(device):
    """One open-profile per baud this device is probed at.

    Explicit baud_rates pair by index with data/parity/stop/flow. A scalar or
    a one-item list is shared by every baud. An empty baud list falls back to
    the standard rates, still sharing one settings set (scan's old behavior).
    Flow is included for the UI, Port Status, and the identify/ping/power_off
    open (RTS/CTS sets rtscts).
    """
    params = {}
    if isinstance(device, dict) and isinstance(device.get("serial_parameters"), dict):
        params = device["serial_parameters"]
    explicit = params.get("baud_rates") if isinstance(params, dict) else None
    if _is_setting_list(explicit) and explicit:
        rates = []
        indexes = []
        for index, item in enumerate(explicit):
            baud = _as_int(item)
            if baud is None or baud <= 0:
                continue
            rates.append(baud)
            indexes.append(index)
        if not rates:
            rates = list(baud_rates_for_device(device))
            indexes = [0] * len(rates)
    else:
        rates = list(baud_rates_for_device(device))
        indexes = [0] * len(rates)
    _data_key, data_raw = _first_setting(params, ("data_bits", "bytesize"))
    _parity_key, parity_raw = _first_setting(params, ("parity",))
    _stop_key, stop_raw = _first_setting(params, ("stop_bits", "stopbits"))
    _flow_key, flow_raw = _first_setting(params, ("flow_control", "flow"))
    profiles = []
    for baud, index in zip(rates, indexes):
        profiles.append(
            {
                "baud": baud,
                "bytesize": _indexed_setting(data_raw, index, _normalize_data_bits, 8),
                "parity": _indexed_setting(parity_raw, index, _parity_code, "N"),
                "stopbits": _indexed_setting(stop_raw, index, _normalize_stop_bits, 1),
                "flow_control": _indexed_setting(flow_raw, index, _stored_flow, "None"),
            }
        )
    return profiles


def dropdown_baud_rates(device):
    """Bauds shown for one device in the Device dropdown.

    One entry per baud_rates item. A missing list stays a single row at the
    default baud (scan may still walk the standard list).
    """
    params = {}
    if isinstance(device, dict) and isinstance(device.get("serial_parameters"), dict):
        params = device["serial_parameters"]
    raw = params.get("baud_rates") if isinstance(params, dict) else None
    rates = []
    if _is_setting_list(raw):
        for item in raw:
            baud = _as_int(item)
            if baud is None or baud <= 0 or baud in rates:
                continue
            rates.append(baud)
    elif raw is not None:
        baud = _as_int(raw)
        if baud is not None and baud > 0:
            rates.append(baud)
    if rates:
        return rates
    fallback = default_baud(device)
    return [fallback] if fallback else []


def _usable_controllers(device):
    """(vid_int, pid_int_or_None) for each controllers entry that has a vid."""
    usable = []
    for controller in (device or {}).get("controllers") or []:
        if not isinstance(controller, dict):
            continue
        cvid = parse_usb_id(controller.get("vid"))
        if cvid is None:
            continue
        cpid = parse_usb_id(controller.get("pid"))
        usable.append((cvid, cpid))
    return usable


def device_matches_ids(device, vid, pid=None):
    """True if this device should be tried on a port with this VID/PID.

    A device with no usable controllers (missing, empty, null, or every
    entry lacks vid) matches every port. Otherwise any listed controller
    may match: VID required, PID optional on the controller.
    """
    controllers = _usable_controllers(device)
    if not controllers:
        return True
    port_vid, port_pid = parse_vid_pid(vid, pid)
    if port_vid is None:
        return False
    for cvid, cpid in controllers:
        if cvid != port_vid:
            continue
        if cpid is None or port_pid is None or cpid == port_pid:
            return True
    return False


def scan_controller_ids(device, vid=None, pid=None):
    """Controller (vid, pid) printed on a scan Device line, or None for (any).

    Prefers the controller that matches this port; otherwise the first listed.
    """
    controllers = _usable_controllers(device)
    if not controllers:
        return None
    port_vid, port_pid = parse_vid_pid(vid, pid)
    if port_vid is not None:
        for cvid, cpid in controllers:
            if cvid != port_vid:
                continue
            if cpid is None or port_pid is None or cpid == port_pid:
                return (cvid, cpid)
    return controllers[0]


def _normalize_ttl(value):
    """JSON High/Low (and a few spellings) → 'High' / 'Low', else None."""
    if value is None or value == "":
        return None
    text = str(value).strip().lower()
    if text in ("high", "h", "1", "true"):
        return "High"
    if text in ("low", "l", "0", "false"):
        return "Low"
    return None


def ttl_level_to_pyserial(level):
    """Map TTL High/Low to pyserial dtr/rts.

    pyserial True drives the adapter pin LOW; False drives it HIGH.
    """
    return _normalize_ttl(level) == "Low"


def set_control_line(ser, line, ttl_level):
    """Drive DTR or RTS to a TTL High/Low level (pyserial polarity).

    When the port was opened with dsrdtr (Flow DTR/DSR or Full), pyserial
    owns DTR as the handshake line. A manual DTR write would clear that
    handshake, so this leaves DTR alone in that case. RTS is unchanged.
    """
    value = ttl_level_to_pyserial(ttl_level)
    name = str(line or "").strip().upper()
    if name == "RTS":
        ser.rts = value
        return
    if getattr(ser, "dsrdtr", False):
        return
    ser.dtr = value


def format_sent_message(message):
    """Log form of a serial payload: ``\\r\\r`` → ``CR CR``, ``debug\\r`` → ``debug CR``."""
    text = "" if message is None else str(message)
    parts = []
    buf = ""
    for ch in text:
        if ch == "\r":
            if buf:
                parts.append(buf)
                buf = ""
            parts.append("CR")
        elif ch == "\n":
            if buf:
                parts.append(buf)
                buf = ""
            parts.append("LF")
        else:
            buf += ch
    if buf:
        parts.append(buf)
    return " ".join(parts)


def matched_text(buffer, needle):
    """Slice of buffer that matched needle (case-insensitive), else a short preview."""
    text = "" if buffer is None else str(buffer)
    want = "" if needle is None else str(needle)
    if not want:
        return text
    idx = text.lower().find(want.lower())
    if idx < 0:
        return text
    return text[idx : idx + len(want)]


def probe_write_timeout(read_timeout=None):
    """Seconds a write may wait for CTS. Never infinite.

    The floor is the small constant. A shorter read timeout (power_off)
    wins, so closing cannot wait longer to write than it would to read.
    """
    floor = WRITE_TIMEOUT_FLOOR_S
    try:
        read = float(read_timeout)
    except (TypeError, ValueError):
        return floor
    if read <= 0:
        return floor
    if read < floor:
        return read
    return floor


def write_timeout_for_item(item):
    """Write cap for one steps[] item: that item's budget, or the floor.

    A pause or timeout shorter than the floor stays at the floor, so a 10 ms
    pause cannot expire the write before the driver accepts a few bytes.
    A longer item budget is the cap. The read loop has its own deadline.
    """
    ms = 0
    if isinstance(item, dict):
        for key in ("timeout_ms", "pause_ms"):
            value = _as_int(item.get(key), 0) or 0
            if value > ms:
                ms = value
    if ms <= 0:
        return WRITE_TIMEOUT_FLOOR_S
    return max(WRITE_TIMEOUT_FLOOR_S, ms / 1000.0)


def _port_rtscts(ser):
    """True when this open is using hardware RTS/CTS (or Full)."""
    try:
        return bool(ser.rtscts)
    except Exception:
        kwargs = getattr(ser, "kwargs", None)
        if isinstance(kwargs, dict):
            return bool(kwargs.get("rtscts"))
        return False


def _cts_asserted(ser):
    """False only when the port reports CTS deasserted.

    A double with no cts pin is treated as asserted. write_timeout still
    bounds the write if the pin cannot be read.
    """
    try:
        return bool(ser.cts)
    except Exception:
        return True


def rtscts_blocked(ser):
    """True when hardware flow is on and CTS is not asserted."""
    return _port_rtscts(ser) and not _cts_asserted(ser)


def _set_write_timeout(ser, seconds):
    try:
        ser.write_timeout = seconds
    except Exception:
        return


def _write_or_timeout(ser, payload):
    """None on success, WRITE_TIMED_OUT when the CTS wait expires."""
    try:
        ser.write(payload)
    except Exception as exc:
        if exc.__class__.__name__ != "SerialTimeoutException":
            raise
        return WRITE_TIMED_OUT
    return None


def _push_nonblocking(ser):
    """Force a non-blocking read. Return the previous timeout to restore.

    A positive port timeout makes pyserial ask for the whole count. On
    Windows that ReadFile keeps going while a boot banner trickles in, so
    one read runs long past timeout_ms. timeout 0 returns only the bytes
    already buffered.
    """
    try:
        current = ser.timeout
    except Exception:
        return _TIMEOUT_UNSET
    if current == 0:
        return _TIMEOUT_UNSET
    try:
        ser.timeout = 0
    except Exception:
        return _TIMEOUT_UNSET
    return current


def _pop_timeout(ser, saved):
    if saved is _TIMEOUT_UNSET:
        return
    try:
        ser.timeout = saved
    except Exception:
        return


class _nonblocking_reads:
    """One non-blocking window for a whole wait, not one per poll.

    Restoring the port timeout reconfigures the driver. Doing that on every
    50 ms poll would glitch the handshake lines. Push once, then each
    read_available sees timeout 0 and leaves it alone.
    """

    def __init__(self, ser):
        self.ser = ser
        self.saved = _TIMEOUT_UNSET

    def __enter__(self):
        self.saved = _push_nonblocking(self.ser)
        return self

    def __exit__(self, exc_type, exc, tb):
        _pop_timeout(self.ser, self.saved)
        return False


def _wall_budget_spent(start, timeout_s):
    """True when a blocking read has already used the step budget.

    Elapsed time normally comes from sleep(), so mocked sleep stays fast.
    Time spent inside ser.read is not in that sum. A banner that keeps
    arriving must not start another wait after the budget is gone.
    """
    try:
        limit = float(timeout_s)
    except (TypeError, ValueError):
        return False
    if limit <= 0:
        return False
    return (time.monotonic() - start) >= (limit + _WALL_BUDGET_GRACE_S)


def read_available(ser):
    """Decode whatever is already in the serial input buffer.

    Does not wait for more. See _push_nonblocking.
    """
    try:
        waiting = int(getattr(ser, "in_waiting", 0) or 0)
    except (TypeError, ValueError, AttributeError):
        waiting = 0
    if waiting <= 0:
        return ""
    saved = _push_nonblocking(ser)
    try:
        chunk = ser.read(waiting)
    finally:
        _pop_timeout(ser, saved)
    if not chunk:
        return ""
    if isinstance(chunk, bytes):
        return chunk.decode(errors="ignore")
    return str(chunk)


def prompt_found(buffer, wait_for="", wait_for_regex=""):
    """True when every configured matcher hits the accumulated buffer."""
    text = "" if buffer is None else str(buffer)
    if wait_for and wait_for.lower() not in text.lower():
        return False
    if wait_for_regex:
        try:
            if not re.search(wait_for_regex, text, flags=re.IGNORECASE | re.DOTALL):
                return False
        except re.error:
            return False
    if not wait_for and not wait_for_regex:
        return True
    return True


def wait_for_prompt(
    ser,
    timeout_ms,
    sleep=time.sleep,
    wait_for="",
    wait_for_regex="",
    initial="",
):
    """Read until wait_for / wait_for_regex match the accumulated buffer, or timeout.

    Chunks are concatenated so a match may span reads. Elapsed time is counted
    from sleep() so mocked sleep stays fast in tests.
    """
    buf = "" if initial is None else str(initial)
    if not wait_for and not wait_for_regex:
        return True, buf
    if prompt_found(buf, wait_for, wait_for_regex):
        return True, buf
    try:
        timeout_s = max(0.0, float(timeout_ms or 0) / 1000.0)
    except (TypeError, ValueError):
        timeout_s = 0.0
    with _nonblocking_reads(ser):
        elapsed = 0.0
        start = time.monotonic()
        while True:
            buf += read_available(ser)
            if prompt_found(buf, wait_for, wait_for_regex):
                return True, buf
            if elapsed >= timeout_s or _wall_budget_spent(start, timeout_s):
                return False, buf
            step = WAIT_FOR_POLL_S if timeout_s - elapsed > WAIT_FOR_POLL_S else (
                timeout_s - elapsed
            )
            if step <= 0:
                return False, buf
            sleep(step)
            elapsed += step


def wait_for_text(ser, needle, timeout_ms, sleep=time.sleep, initial=""):
    """Read until needle is a case-insensitive substring, or timeout."""
    return wait_for_prompt(
        ser,
        timeout_ms,
        sleep=sleep,
        wait_for="" if needle is None else str(needle),
        initial=initial,
    )


# Stored order. ping is optional (missing or null → no ping) and is not part
# of a normal Identify run. See SEQUENCE_RUN_KEYS.
SEQUENCE_KEYS = ("power_on", "hw_init", "identify", "ping", "power_off")
SEQUENCE_RUN_KEYS = ("power_on", "hw_init", "identify", "power_off")

# ASSUMPTION (still open with Eric, 2026-12-02):
# power_off ALWAYS runs when the device defines it, even after an earlier
# step failed with on_fail "stop". Do not change this without Eric's answer.
POWER_OFF_ALWAYS_RUNS = True


def _response_view(device):
    """device_column / append_response / regex from sequence.identify.

    A device dict that still carries the old response object (tests and
    callers that only format a label) is used when identify is absent.
    """
    if not isinstance(device, dict):
        return {}
    sequence = device.get("sequence")
    if isinstance(sequence, dict) and isinstance(sequence.get("identify"), dict):
        block = sequence["identify"]
        pass_spec = block.get("pass") if isinstance(block.get("pass"), dict) else {}
        regex = pass_spec.get("regex")
        return {
            "regex": "" if regex is None else str(regex),
            "device_column": block.get("device_column") or "",
            "append_response": _as_bool(block.get("append_response"), False),
        }
    response = device.get("response")
    if isinstance(response, dict):
        return response
    return {}


def _normalize_step_item(item):
    """One steps[] item: pulse, or send / pause_ms / expect."""
    if not isinstance(item, dict) or not item:
        return None, "sequence step item is empty"
    if "pulse" in item:
        line = str(item.get("pulse") or "").strip().upper()
        if line not in RESET_LINES:
            return None, f"pulse {line!r} is not DTR or RTS"
        run_state = _normalize_ttl(item.get("run_state"))
        reset_state = _normalize_ttl(item.get("reset_state"))
        if run_state is None or reset_state is None:
            return None, "pulse run_state and reset_state must be High or Low"
        pulse = {
            "pulse": line,
            "run_state": run_state,
            "reset_state": reset_state,
            "pulse_ms": max(0, _as_int(item.get("pulse_ms"), 0) or 0),
        }
        if item.get("expect") not in (None, ""):
            pulse["expect"] = str(item.get("expect"))
        if "timeout_ms" in item and item.get("timeout_ms") is not None:
            pulse["timeout_ms"] = max(0, _as_int(item.get("timeout_ms"), 0) or 0)
        return pulse, None
    step = {}
    if "send" in item:
        send = item.get("send")
        step["send"] = "" if send is None else str(send)
    if "pause_ms" in item:
        step["pause_ms"] = max(0, _as_int(item.get("pause_ms"), 0) or 0)
    if item.get("expect") not in (None, ""):
        step["expect"] = str(item.get("expect"))
    if "timeout_ms" in item and item.get("timeout_ms") is not None:
        step["timeout_ms"] = max(0, _as_int(item.get("timeout_ms"), 0) or 0)
    if "send" not in step and "pause_ms" not in step:
        return None, "sequence step item needs send, pause_ms, or pulse"
    return step, None


def _normalize_pass(pass_spec):
    if pass_spec is None:
        pass_spec = {}
    if not isinstance(pass_spec, dict):
        return None, "pass must be an object"
    out = {}
    if pass_spec.get("expect") not in (None, ""):
        out["expect"] = str(pass_spec.get("expect"))
    if "timeout_ms" in pass_spec and pass_spec.get("timeout_ms") is not None:
        out["timeout_ms"] = max(0, _as_int(pass_spec.get("timeout_ms"), 0) or 0)
    if "regex" in pass_spec and pass_spec.get("regex") is not None:
        regex = str(pass_spec.get("regex"))
        if regex:
            try:
                re.compile(regex)
            except re.error as exc:
                return None, f"invalid pass.regex: {exc}"
        out["regex"] = regex
    return out, None


def _normalize_step(step, *, identify=False):
    if not isinstance(step, dict):
        return None, "step must be an object or null"
    if not isinstance(step.get("steps"), list):
        return None, "step needs steps[]"
    items = []
    for item in step["steps"]:
        normalized, error = _normalize_step_item(item)
        if error:
            return None, error
        items.append(normalized)
    pass_spec, error = _normalize_pass(step.get("pass", {}))
    if error:
        return None, error
    if "retries" not in step or isinstance(step.get("retries"), bool):
        return None, "step needs retries (extra tries of the whole step)"
    retries = _as_int(step.get("retries"))
    if retries is None or retries < 0:
        return None, "retries must be an integer >= 0"
    on_fail = step.get("on_fail")
    if on_fail not in ("stop", "continue"):
        return None, 'on_fail must be "stop" or "continue"'
    out = {
        "steps": items,
        "pass": pass_spec,
        "retries": retries,
        "on_fail": on_fail,
    }
    if identify or "device_column" in step or "append_response" in step:
        out["device_column"] = "" if step.get("device_column") is None else str(
            step.get("device_column")
        )
        out["append_response"] = _as_bool(step.get("append_response"), False)
    return out, None


def _normalize_sequence(sequence):
    """power_on, hw_init, identify, power_off required; ping optional.

    Each key is null or {steps, pass, retries, on_fail}. Missing ping and
    null ping both mean there is no ping. Output order is SEQUENCE_KEYS.
    """
    if not isinstance(sequence, dict):
        return None, "sequence must be an object"
    missing = [key for key in SEQUENCE_RUN_KEYS if key not in sequence]
    if missing:
        return None, "sequence missing " + ", ".join(missing)
    out = {}
    for key in SEQUENCE_KEYS:
        value = sequence.get(key)
        if value is None:
            out[key] = None
            continue
        normalized, error = _normalize_step(value, identify=(key == "identify"))
        if error:
            return None, f"{key}: {error}"
        out[key] = normalized
    return out, None


def _blank_sequence():
    return {key: None for key in SEQUENCE_KEYS}


def _log_line(log, msg):
    if callable(log):
        log(msg)


def _wait_for_regex(ser, pattern, timeout_ms, sleep=time.sleep, initial=""):
    """Case-sensitive regex on the accumulated buffer, within timeout_ms.

    timeout_ms 0 reads whatever is already waiting and does not poll.
    Returns (found, buffer, match_or_None).
    """
    buf = "" if initial is None else str(initial)
    try:
        compiled = re.compile(pattern)
    except re.error:
        return False, buf, None
    match = compiled.search(buf)
    if match:
        return True, buf, match
    try:
        timeout_s = max(0.0, float(timeout_ms or 0) / 1000.0)
    except (TypeError, ValueError):
        timeout_s = 0.0
    with _nonblocking_reads(ser):
        if timeout_s <= 0:
            buf += read_available(ser)
            match = compiled.search(buf)
            return match is not None, buf, match
        elapsed = 0.0
        start = time.monotonic()
        while True:
            buf += read_available(ser)
            match = compiled.search(buf)
            if match:
                return True, buf, match
            if elapsed >= timeout_s or _wall_budget_spent(start, timeout_s):
                return False, buf, None
            step = WAIT_FOR_POLL_S if timeout_s - elapsed > WAIT_FOR_POLL_S else (
                timeout_s - elapsed
            )
            if step <= 0:
                return False, buf, None
            sleep(step)
            elapsed += step


def _read_fresh(ser, seen_stuck):
    """One read of whatever is waiting.

    A port that does not consume (in_waiting stays up and the same bytes
    come back) is kept once. A later poll must not paste that snapshot onto
    the buffer again, or a regex miss logs a repeated reply.
    """
    try:
        waiting = int(getattr(ser, "in_waiting", 0) or 0)
    except (TypeError, ValueError, AttributeError):
        waiting = 0
    chunk = read_available(ser)
    if not chunk:
        return ""
    try:
        after = int(getattr(ser, "in_waiting", 0) or 0)
    except (TypeError, ValueError, AttributeError):
        after = 0
    stuck = bool(waiting) and after >= waiting
    if stuck and chunk in seen_stuck:
        return ""
    if stuck:
        seen_stuck.add(chunk)
    return chunk


def _poll_until_regex(ser, pattern, timeout_ms, sleep=time.sleep, initial=""):
    """Poll until pattern matches, or timeout_ms elapses.

    Same cadence as _wait_for_regex (WAIT_FOR_POLL_S). timeout_ms 0 reads
    once and does not poll. Returns (found, buffer, match_or_None).
    """
    buf = "" if initial is None else str(initial)
    try:
        compiled = re.compile(pattern)
    except re.error:
        return False, buf, None
    match = compiled.search(buf)
    if match:
        return True, buf, match
    try:
        timeout_s = max(0.0, float(timeout_ms or 0) / 1000.0)
    except (TypeError, ValueError):
        timeout_s = 0.0
    seen_stuck = set()
    with _nonblocking_reads(ser):
        if timeout_s <= 0:
            buf += _read_fresh(ser, seen_stuck)
            match = compiled.search(buf)
            return match is not None, buf, match
        elapsed = 0.0
        start = time.monotonic()
        while True:
            buf += _read_fresh(ser, seen_stuck)
            match = compiled.search(buf)
            if match:
                return True, buf, match
            if elapsed >= timeout_s or _wall_budget_spent(start, timeout_s):
                return False, buf, None
            remaining = timeout_s - elapsed
            step = WAIT_FOR_POLL_S if remaining > WAIT_FOR_POLL_S else remaining
            if step <= 0:
                return False, buf, None
            sleep(step)
            elapsed += step


def _identify_early_regex(step):
    """pass.regex with no pass.expect: pause_ms is a max wait, not a sleep.

    Empty regex is not a judge. An expect on pass keeps the fixed pause.
    """
    if not isinstance(step, dict):
        return None
    spec = step.get("pass") if isinstance(step.get("pass"), dict) else {}
    if spec.get("expect"):
        return None
    regex = spec.get("regex") or ""
    if not regex:
        return None
    try:
        re.compile(str(regex))
    except re.error:
        return None
    return str(regex)


def _run_pulse_item(ser, item, port, log, sleep):
    """DTR/RTS pulse, then optional expect. (ok, received, error).

    DTR is not driven when DTR is the handshake line (dsrdtr). The skip
    message matches the previous reset helper.
    """
    line = item.get("pulse") or "DTR"
    if str(line).upper() == "DTR" and getattr(ser, "dsrdtr", False):
        _log_line(log, f"{port} - DTR reset skipped; DTR is the handshake line")
        return False, "", "DTR is the handshake line"
    pulse_ms = max(0, _as_int(item.get("pulse_ms"), 0) or 0)
    set_control_line(ser, line, item.get("reset_state"))
    if pulse_ms:
        sleep(pulse_ms / 1000.0)
    set_control_line(ser, line, item.get("run_state"))
    _log_line(log, f"{port} - {line} reset pulse {pulse_ms} ms")
    expect = item.get("expect") or ""
    if not expect:
        return True, "", None
    timeout_ms = max(0, _as_int(item.get("timeout_ms"), 0) or 0)
    found, received = wait_for_prompt(
        ser, timeout_ms, sleep=sleep, wait_for=expect
    )
    if found:
        _log_line(log, f"{port} - Received: {matched_text(received, expect)}")
        return True, received, None
    error = f"{line} reset timeout waiting for {expect!r}"
    _log_line(log, f"{port} - {error[0].upper() + error[1:]}")
    return False, received, error


def _run_send_item(ser, item, port, log, sleep, buf, early_regex=None):
    """send (skipped when empty), then pause_ms, then one read, then expect.

    early_regex is set for an identify step judged by pass.regex with no
    expect. pause_ms is then the longest wait: poll and stop when it matches.
    Items that use expect still sleep the full pause_ms. The log line is the
    cap either way ("Wait {pause_ms} ms").
    """
    if "send" in item:
        message = "" if item.get("send") is None else str(item.get("send"))
        if message:
            _set_write_timeout(ser, write_timeout_for_item(item))
            error = _write_or_timeout(ser, message.encode())
            if error:
                _log_line(log, f"{port} - {error}")
                return False, buf, error
            _log_line(log, f"{port} - Sent: {format_sent_message(message)}")
    expect = item.get("expect") or ""
    if early_regex and "pause_ms" in item and not expect:
        pause_ms = max(0, _as_int(item.get("pause_ms"), 0) or 0)
        _log_line(log, f"{port} - Wait {pause_ms} ms")
        _found, buf, _match = _poll_until_regex(
            ser, early_regex, pause_ms, sleep=sleep, initial=buf
        )
        return True, buf, None
    if "pause_ms" in item:
        pause_ms = max(0, _as_int(item.get("pause_ms"), 0) or 0)
        _log_line(log, f"{port} - Wait {pause_ms} ms")
        if pause_ms:
            sleep(pause_ms / 1000.0)
    buf += read_available(ser)
    expect = item.get("expect") or ""
    if not expect:
        return True, buf, None
    if not prompt_found(buf, expect, ""):
        timeout_ms = max(0, _as_int(item.get("timeout_ms"), 0) or 0)
        found, buf = wait_for_prompt(
            ser, timeout_ms, sleep=sleep, wait_for=expect, initial=buf
        )
        if not found:
            _log_line(log, f"{port} - Timeout waiting for {expect!r}")
            return False, buf, f"timeout waiting for {expect!r}"
    _log_line(log, f"{port} - Received: {matched_text(buf, expect)}")
    return True, buf, None


def _check_pass(ser, pass_spec, buf, port, log, sleep, cap_regex_wait=False):
    """pass expect (substring) and/or regex, read after the last item.

    A failed expect is a timeout error. A regex miss is a failed step with
    error None so the caller logs the reply instead of Error.

    cap_regex_wait: identify already used pause_ms as the max wait. Do not
    add pass.timeout_ms after that.
    """
    spec = pass_spec if isinstance(pass_spec, dict) else {}
    expect = spec.get("expect") or ""
    regex = spec.get("regex") or ""
    timeout_ms = max(0, _as_int(spec.get("timeout_ms"), 0) or 0) if "timeout_ms" in spec else 0
    if expect:
        if not prompt_found(buf, expect, ""):
            found, buf = wait_for_prompt(
                ser, timeout_ms, sleep=sleep, wait_for=expect, initial=buf
            )
            if not found:
                _log_line(log, f"{port} - Timeout waiting for {expect!r}")
                return False, buf, f"timeout waiting for {expect!r}", None
        _log_line(log, f"{port} - Received: {matched_text(buf, expect)}")
    match = None
    if regex:
        # timeout 0 uses the read taken after the last item. A second read
        # would duplicate a non-consuming test double and change the logged reply.
        # Identify early-stop already waited up to pause_ms; timeout_ms is not
        # a second wait on top of that cap.
        if cap_regex_wait or timeout_ms <= 0:
            try:
                match = re.search(regex, buf)
            except re.error:
                return False, buf, None, None
            if match is None and not buf:
                buf += read_available(ser)
                match = re.search(regex, buf)
            if match is None:
                return False, buf, None, None
        else:
            found, buf, match = _wait_for_regex(
                ser, regex, timeout_ms, sleep=sleep, initial=buf
            )
            if not found:
                return False, buf, None, None
    return True, buf, None, match


def _pause_caps_regex_wait(step, early_regex):
    """True when an identify pause_ms already bounded the regex wait.

    pass.timeout_ms is not a second wait after that pause. A step with no
    pause_ms still uses timeout_ms.
    """
    if not early_regex or not isinstance(step, dict):
        return False
    for item in step.get("steps") or []:
        if not isinstance(item, dict) or "pulse" in item:
            continue
        if "pause_ms" in item and not (item.get("expect") or ""):
            return True
    return False


def _run_step_once(ser, step, port, log, sleep, early_regex=None):
    buf = ""
    for item in step.get("steps") or []:
        if not isinstance(item, dict):
            continue
        if "pulse" in item:
            ok, received, error = _run_pulse_item(ser, item, port, log, sleep)
            buf += received or ""
            if not ok:
                return False, buf, error, None
            continue
        ok, buf, error = _run_send_item(
            ser, item, port, log, sleep, buf, early_regex=early_regex
        )
        if not ok:
            return False, buf, error, None
    return _check_pass(
        ser,
        step.get("pass") or {},
        buf,
        port,
        log,
        sleep,
        cap_regex_wait=_pause_caps_regex_wait(step, early_regex),
    )


def run_sequence_step(ser, step, port="?", log=None, sleep=time.sleep, early_regex=None):
    """Run one sequence step, then up to `retries` extra tries of the whole step.

    retries is EXTRA tries, so retries 2 means up to 3 attempts.
    Returns (ok, received, error, match).
    """
    if not isinstance(step, dict):
        return True, "", None, None
    if rtscts_blocked(ser):
        # Fail before any pause or write. A deasserted CTS would otherwise
        # block ser.write until the port is closed from somewhere else.
        _log_line(log, f"{port} - {CTS_NOT_ASSERTED}")
        return False, "", CTS_NOT_ASSERTED, None
    extra = step.get("retries", 0)
    if isinstance(extra, bool):
        extra = 0
    try:
        extra = max(0, int(extra))
    except (TypeError, ValueError):
        extra = 0
    last = (False, "", "step failed", None)
    for _attempt in range(extra + 1):
        last = _run_step_once(
            ser, step, port, log, sleep, early_regex=early_regex
        )
        if last[0]:
            return last
    return last


def run_device_sequence(ser, device, port="?", log=None, sleep=time.sleep):
    """Run power_on, hw_init, identify, power_off. null steps are skipped.

    sequence.ping is not run here. A recheck of an already-Identified port
    runs that block by itself. The identify step, when judged by pass.regex
    with no expect, treats pause_ms as a maximum wait and stops when the
    regex matches. power_on, hw_init, ping, and power_off do not.

    Returns (regex_match_or_None, received, error_or_None). The match is the
    identify step's pass.regex. A regex miss has error None. See
    POWER_OFF_ALWAYS_RUNS for the power_off-after-stop assumption.
    """
    sequence = (device or {}).get("sequence") if isinstance(device, dict) else None
    if not isinstance(sequence, dict):
        return None, "", "device has no sequence"
    stopped = False
    first_error = None
    received = ""
    match = None
    for key in SEQUENCE_RUN_KEYS:
        step = sequence.get(key)
        if step is None:
            continue
        if stopped and not (key == "power_off" and POWER_OFF_ALWAYS_RUNS):
            continue
        early = _identify_early_regex(step) if key == "identify" else None
        ok, buf, error, step_match = run_sequence_step(
            ser, step, port=port, log=log, sleep=sleep, early_regex=early
        )
        if buf:
            received = buf
        if key == "identify" and step_match is not None:
            match = step_match
        if not ok:
            if first_error is None:
                first_error = error
            if (step.get("on_fail") or "stop") == "stop":
                stopped = True
    if match is not None:
        return match, received, None
    return None, received, first_error


def _parity_code(value):
    if value is None or value == "":
        return "N"
    return PARITY_TO_CODE.get(str(value).strip().upper(), "N")


def _as_int(value, default=None):
    if value is None or value == "":
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_bool(value, default=False):
    """JSON true/false, plus a few string/number spellings. Missing → default."""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no", ""):
        return False
    return default


def _as_float(value, default=None):
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _migrate_controllers(device):
    """Keep an explicit controllers list, including []. Old files use vendor_ids."""
    controllers = device.get("controllers")
    if isinstance(controllers, list):
        migrated = []
        for item in controllers:
            if not isinstance(item, dict):
                continue
            vid = format_usb_id(item.get("vid"))
            if vid is None:
                continue
            entry = {"vid": vid}
            pid = format_usb_id(item.get("pid"))
            if pid is not None:
                entry["pid"] = pid
            migrated.append(entry)
        return migrated
    migrated = []
    vendor_ids = device.get("vendor_ids") or []
    product_ids = device.get("product_ids") or []
    pids = [format_usb_id(pid) for pid in product_ids]
    pids = [pid for pid in pids if pid]
    for vendor in vendor_ids:
        vid = format_usb_id(vendor)
        if vid is None:
            continue
        if pids:
            migrated.extend({"vid": vid, "pid": pid} for pid in pids)
        else:
            migrated.append({"vid": vid})
    return migrated


def _migrate_baud_rates(params):
    if not isinstance(params, dict):
        return []
    raw = params.get("baud_rates")
    if raw is None:
        raw = params.get("baudrates")
    if raw is None and params.get("baudrate") is not None:
        raw = [params.get("baudrate")]
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raw = [raw]
    rates = []
    seen = set()
    for item in raw:
        baud = _as_int(item)
        if baud is None or baud <= 0 or baud in seen:
            continue
        seen.add(baud)
        rates.append(baud)
    return rates


def _migrate_serial_parameters(params, device_name="device"):
    """Normalize serial_parameters. Returns (params, error).

    data_bits, parity, stop_bits, and flow_control may each be a scalar or a
    list. A list must have length 1 (shared by every baud) or len(baud_rates).
    Anything else skips this device. A scalar stays a scalar so older files
    load as they do today. A one-item list stays a list.
    """
    params = params if isinstance(params, dict) else {}
    rates = _migrate_baud_rates(params)
    n = len(rates)
    specs = (
        ("data_bits", ("data_bits", "bytesize"), _normalize_data_bits, "bytesize"),
        ("parity", ("parity",), _parity_code, "parity"),
        ("stop_bits", ("stop_bits", "stopbits"), _normalize_stop_bits, "stopbits"),
        ("flow_control", ("flow_control", "flow"), _stored_flow, "flow_control"),
    )
    out = {"baud_rates": rates}
    for public_name, keys, normalize, out_key in specs:
        present, raw = _first_setting(params, keys)
        label = present if present in params else public_name
        if _is_setting_list(raw):
            if len(raw) != 1 and len(raw) != n:
                return None, (
                    f"{device_name}: serial_parameters.{label} has {len(raw)} values; "
                    f"expected 1 or {n} (baud_rates)"
                )
            out[out_key] = [normalize(item) for item in raw]
        else:
            out[out_key] = normalize(raw)
    return out, None


def migrate_device(device):
    """Normalize one device dict. Returns (device, error) — error means skip it.

    sequence is required when the entry still has commands or response.
    A partial dict with neither gets every sequence key as null, including ping.
    """
    if not isinstance(device, dict):
        return None, "device entry is not an object"
    device_type = device.get("type", "")
    if device_type is None:
        device_type = ""
    else:
        device_type = str(device_type)
    if "sequence" not in device:
        if "commands" in device or "response" in device:
            return None, "old format (commands/response); sequence is required"
        sequence = _blank_sequence()
    else:
        sequence, error = _normalize_sequence(device.get("sequence"))
        if error:
            return None, error
    serial_parameters, serial_error = _migrate_serial_parameters(
        device.get("serial_parameters"),
        _device_load_name(device),
    )
    if serial_error:
        return None, serial_error
    migrated = {
        "manufacturer": device.get("manufacturer") or "",
        "model": device.get("model") or "",
        "type": device_type,
        "short_description": device.get("short_description") or "",
        "long_description": device.get("long_description") or "",
        "controllers": _migrate_controllers(device),
        "serial_parameters": serial_parameters,
        "sequence": sequence,
    }
    return migrated, None


def migrate_payload(data):
    """Return (payload, error). payload always has a devices list.

    One bad row is skipped when other rows load. A file whose rows all fail
    (old commands/response format, or every sequence is invalid) returns the
    first error so Device Status can show it.
    """
    if not isinstance(data, dict) or not isinstance(data.get("devices"), list):
        return {"devices": []}, "devices.json has no device list"
    devices = []
    errors = []
    for item in data["devices"]:
        migrated, error = migrate_device(item)
        if error or migrated is None:
            errors.append(error or "invalid device")
            continue
        devices.append(migrated)
    if not devices and errors:
        return {"devices": []}, errors[0]
    return {"devices": devices}, None


def load_device_file(path):
    """Read path, migrate, validate. Never raises. Returns (payload, error_or_None)."""
    empty = {"devices": []}
    name = os.path.basename(path) if path else "devices.json"
    if not path or not os.path.exists(path):
        return empty, f"{name} is missing — no known devices."
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError:
        return empty, f"{name} is not valid JSON — no known devices."
    except OSError:
        return empty, f"{name} could not be read — no known devices."
    payload, error = migrate_payload(data)
    if error:
        detail = error if "no known devices" in error else f"{error} — no known devices"
        return payload, f"{name} is invalid — {detail}."
    return payload, None


def migrate_uart_ic(entry):
    """Normalize one serial_ports.json chip entry. Returns (entry, error) — error means skip it."""
    if not isinstance(entry, dict):
        return None, "uart ic entry is not an object"
    vid = format_usb_id(entry.get("vid"))
    if vid is None:
        return None, "uart ic is missing vid"
    manufacturer = entry.get("manufacturer") or ""
    model = entry.get("model") or ""
    if not manufacturer or not model:
        return None, "uart ic is missing manufacturer or model"
    migrated = dict(entry)
    migrated["manufacturer"] = manufacturer
    migrated["model"] = model
    migrated["vid"] = vid
    pid = format_usb_id(entry.get("pid")) if entry.get("pid") not in (None, "") else None
    if pid is not None:
        migrated["pid"] = pid
    elif "pid" in migrated:
        del migrated["pid"]
    return migrated, None


def _serial_ports_rows(data):
    """Chip list from serial_ports.json. Accepts the old uart_ics root key."""
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("serial_ports"), list):
        return data["serial_ports"]
    if isinstance(data.get("uart_ics"), list):
        return data["uart_ics"]
    return None


def migrate_serial_ports_payload(data):
    """Return (payload, error). payload always has a serial_ports list."""
    rows = _serial_ports_rows(data)
    if rows is None:
        return {"serial_ports": []}, "serial_ports.json has no serial_ports list"
    ics = []
    for item in rows:
        migrated, error = migrate_uart_ic(item)
        if migrated is not None:
            ics.append(migrated)
    return {"serial_ports": ics}, None


def load_serial_ports_file(path, create_if_missing=False):
    """Read serial_ports.json. Never raises. Returns (payload, error_or_None).

    If create_if_missing and the file is absent, write a file that contains
    only the Unknown Port (0x0000:0x0000) entry and use it.
    """
    empty = {"serial_ports": []}
    name = os.path.basename(path) if path else "serial_ports.json"
    if not path or not os.path.exists(path):
        if create_if_missing and path:
            payload = {"serial_ports": [unknown_uart_ic_entry()]}
            try:
                parent = os.path.dirname(path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle, indent=2)
                    handle.write("\n")
                return payload, None
            except OSError:
                return payload, (
                    f"{name} is missing — using Unknown Port defaults."
                )
        return empty, f"{name} is missing — no known UART ICs."
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError:
        return empty, f"{name} is not valid JSON — no known UART ICs."
    except OSError:
        return empty, f"{name} could not be read — no known UART ICs."
    payload, error = migrate_serial_ports_payload(data)
    if error:
        return payload, f"{name} is invalid — no known UART ICs."
    return payload, None


def migrate_device_info(entry):
    """Normalize one devices_info.json entry. Returns (entry, error)."""
    if not isinstance(entry, dict):
        return None, "device attributes entry is not an object"
    migrated = dict(entry)
    migrated["manufacturer"] = entry.get("manufacturer") or ""
    migrated["model"] = entry.get("model") or ""
    migrated["type"] = entry.get("type") or ""
    migrated["short_description"] = entry.get("short_description") or ""
    migrated["long_description"] = entry.get("long_description") or ""
    return migrated, None


def migrate_devices_info_payload(data):
    """Return (payload, error). payload always has a devices list."""
    if not isinstance(data, dict) or not isinstance(data.get("devices"), list):
        return {"devices": []}, "devices_info.json has no device list"
    devices = []
    for item in data["devices"]:
        migrated, error = migrate_device_info(item)
        if migrated is not None:
            devices.append(migrated)
    return {"devices": devices}, None


def load_devices_info_file(path):
    """Read devices_info.json. Never raises. Returns (payload, error_or_None)."""
    empty = {"devices": []}
    name = os.path.basename(path) if path else "devices_info.json"
    if not path or not os.path.exists(path):
        return empty, f"{name} is missing — no known device attributes."
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError:
        return empty, f"{name} is not valid JSON — no known device attributes."
    except OSError:
        return empty, f"{name} could not be read — no known device attributes."
    payload, error = migrate_devices_info_payload(data)
    if error:
        return payload, f"{name} is invalid — no known device attributes."
    return payload, None


def uart_ic_list(payload):
    if isinstance(payload, dict):
        return payload.get("serial_ports") or payload.get("uart_ics") or []
    if isinstance(payload, list):
        return payload
    return []


def devices_info_list(payload):
    if isinstance(payload, dict):
        return payload.get("devices") or []
    if isinstance(payload, list):
        return payload
    return []


def match_uart_ic(ics, vid, pid=None):
    """Matched serial_ports.json chip, or the Unknown Port fallback.

    The 0x0000:0x0000 Unknown Port row is never an exact/vid-only hit for a
    real adapter; it is only the fallback when there is no VID:PID match or
    no USB IDs. An entry with no pid matches any product ID from that vendor.
    Prefer an exact VID+PID hit over a vid-only entry.
    """
    port_vid, port_pid = parse_vid_pid(vid, pid)
    exact = None
    vid_only = None
    if port_vid is not None:
        for ic in ics or []:
            if not isinstance(ic, dict) or is_unknown_uart_ic(ic):
                continue
            cvid = parse_usb_id(ic.get("vid"))
            if cvid is None or cvid != port_vid:
                continue
            cpid = (
                parse_usb_id(ic.get("pid"))
                if ic.get("pid") not in (None, "")
                else None
            )
            if cpid is not None:
                if port_pid is not None and cpid == port_pid:
                    exact = ic
                    break
                continue
            if vid_only is None:
                vid_only = ic
        if exact or vid_only:
            return exact or vid_only
    return unknown_uart_ic(ics)


def match_device_info(devices, manufacturer, model):
    """devices_info.json entry linked by manufacturer + model, or None."""
    manufacturer = (manufacturer or "").strip()
    model = (model or "").strip()
    if not manufacturer and not model:
        return None
    for item in devices or []:
        if not isinstance(item, dict):
            continue
        if (item.get("manufacturer") or "").strip() != manufacturer:
            continue
        if (item.get("model") or "").strip() != model:
            continue
        return item
    return None


def prefer_info_field(info, device, key, default=""):
    """Prefer devices_info.json, then the identify template, then default."""
    for source in (info, device):
        if not source:
            continue
        value = source.get(key)
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return default


def uart_ic_label(ic):
    """Port-list chip name: Manufacturer model."""
    if not ic:
        return None
    name = " ".join(
        part
        for part in (ic.get("manufacturer"), ic.get("model"))
        if part
    ).strip()
    return name or None


def response_append_enabled(device):
    """True when identify.append_response is set. Missing / invalid → False."""
    if not isinstance(device, dict):
        return False
    return _as_bool(_response_view(device).get("append_response"), False)


_SAMPLE_RESPONSE_GROUPS = {
    "revision": "1.01",
    "firmware": "1.01",
    "date": "01/01/26",
    "serial": "12345",
}


def sample_response_groups(device):
    """Named regex groups filled with sample values for Device Status sizing."""
    pattern = (_response_view(device) or {}).get("regex") or ""
    if not pattern:
        return None
    try:
        compiled = re.compile(pattern)
    except re.error:
        return None
    if not compiled.groupindex:
        return None
    return {
        name: _SAMPLE_RESPONSE_GROUPS.get(name, "1.01")
        for name in compiled.groupindex
    }


def sample_device_column(device):
    """device_column filled from sample regex groups (field-width probe)."""
    return format_device_column(device, sample_response_groups(device))


def identified_connected_label(info, device, device_column=None):
    """Identified-row Connected Device / Device Status text.

    One helper so the table column and the bottom Device Status field cannot
    drift. Always manufacturer + model + short_description from
    devices_info.json (falling back field-by-field to devices.json). When
    response.append_response is true, append the formatted device_column
    after that name, separated by ' - '. When false, never show the
    response text.
    """
    manufacturer = (prefer_info_field(info, device, "manufacturer") or "").strip()
    model = (prefer_info_field(info, device, "model") or "").strip()
    short = (prefer_info_field(info, device, "short_description") or "").strip()
    label = " ".join(part for part in (manufacturer, model, short) if part)
    column = (device_column or "").strip()
    if response_append_enabled(device) and column:
        if label:
            return f"{label} - {column}"
        return column
    return label or None


def catalog_device_list(payload):
    if isinstance(payload, dict):
        return payload.get("devices") or []
    if isinstance(payload, list):
        return payload
    return []


def catalog_identified_labels(devices_payload, info_payload):
    """Identified labels the current devices.json + devices_info.json can show."""
    devices = catalog_device_list(devices_payload)
    infos = devices_info_list(info_payload)
    labels = []
    seen = set()
    for device in devices:
        if not isinstance(device, dict):
            continue
        info = match_device_info(
            infos, device.get("manufacturer"), device.get("model")
        )
        column = (
            sample_device_column(device) if response_append_enabled(device) else ""
        )
        label = identified_connected_label(info, device, column)
        if not label or label in seen:
            continue
        seen.add(label)
        labels.append(label)
    return tuple(labels)


def device_identity_fields(info, device, device_column=""):
    """device_identified fields: manufacturer, model, short_description.

    Prefer devices_info.json, then devices.json. Returns None when no device
    was identified. device_column is ignored (kept so older callers still run).
    """
    if not device:
        return None
    return {
        "manufacturer": prefer_info_field(info, device, "manufacturer", "") or "",
        "model": prefer_info_field(info, device, "model", "") or "",
        "short_description": prefer_info_field(info, device, "short_description", "") or "",
    }
