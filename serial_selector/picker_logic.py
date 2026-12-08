"""Pure picker helpers (no Tkinter, no serial). Used by serial_port_app and tests."""

import re
from itertools import product

from serial_selector.device_data import serial_profiles

DEFAULT_PARITY = "None"
STATUS_AVAILABLE = "Available"
STATUS_IN_USE = "In Use"
STATUS_OPEN = "Open"
STATUS_IDENTIFIED = "Identified"
STATUS_NONE = "None Available"

DATA_BITS_CHOICES = ("8", "7", "6", "5")
STOP_BITS_CHOICES = ("1", "2")
PARITY_CHOICES = ("None", "Odd", "Even", "Mark", "Space")
FLOW_XOFF_XON = "xOff/xOn"
FLOW_DTR_DSR = "DTR/DSR"
FLOW_FULL = "Full"
# Stored choice order. xON/xOFF stays the existing token xOff/xOn; the
# combobox and settings words show FLOW_DISPLAY_XON_XOFF instead.
# JSON files keep the older spelling XON/XOFF; FLOW_ALIASES maps it here.
FLOW_CHOICES = ("None", FLOW_XOFF_XON, "RTS/CTS", FLOW_DTR_DSR, FLOW_FULL)
FLOW_DISPLAY_XON_XOFF = "xON/xOFF"
FLOW_ALIASES = {
    "XON/XOFF": FLOW_XOFF_XON,
    "XOFF/XON": FLOW_XOFF_XON,
    "XOff/xOn": FLOW_XOFF_XON,
    "xon/xoff": FLOW_XOFF_XON,
    "xoff/xon": FLOW_XOFF_XON,
    FLOW_DISPLAY_XON_XOFF: FLOW_XOFF_XON,
}
PARITY_LABELS = {
    "N": "None",
    "NONE": "None",
    "O": "Odd",
    "ODD": "Odd",
    "E": "Even",
    "EVEN": "Even",
    "M": "Mark",
    "MARK": "Mark",
    "S": "Space",
    "SPACE": "Space",
}
STANDARD_SETTINGS_CHOICES = {
    "data_bits": DATA_BITS_CHOICES,
    "stop_bits": STOP_BITS_CHOICES,
    "parity": PARITY_CHOICES,
    "flow_control": FLOW_CHOICES,
}
# Settings dialog 2×2 reading order: Data, Parity, Stop, Flow.
SETTINGS_DIALOG_FIELDS = (
    ("Data Bits", "data_bits"),
    ("Parity", "parity"),
    ("Stop Bits", "stop_bits"),
    ("Flow", "flow_control"),
)
FLOW_SUMMARY_NONE = "No Flow"
FLOW_SUMMARY_XON_XOFF = "XON/XOFF"
FLOW_SUMMARY_DTR_DSR = "DTR/DSR"
FLOW_SUMMARY_FULL = "Full"
_FLOW_SUMMARY_LABELS = {
    "None": FLOW_SUMMARY_NONE,
    "NO FLOW": FLOW_SUMMARY_NONE,
    FLOW_SUMMARY_NONE: FLOW_SUMMARY_NONE,
    "RTS/CTS": "RTS/CTS",
    FLOW_DTR_DSR: FLOW_SUMMARY_DTR_DSR,
    "DTR/DSR": FLOW_SUMMARY_DTR_DSR,
    FLOW_FULL: FLOW_SUMMARY_FULL,
    "FULL": FLOW_SUMMARY_FULL,
    FLOW_XOFF_XON: FLOW_SUMMARY_XON_XOFF,
    "XON/XOFF": FLOW_SUMMARY_XON_XOFF,
    "XOFF/XON": FLOW_SUMMARY_XON_XOFF,
}
# Single-letter flow for Port Status: N none, R RTS/CTS, D DTR/DSR, X XON/XOFF, F Full.
FLOW_LETTER_NONE = "N"
FLOW_LETTER_RTS_CTS = "R"
FLOW_LETTER_DTR_DSR = "D"
FLOW_LETTER_XON_XOFF = "X"
FLOW_LETTER_FULL = "F"
_FLOW_LETTER = {
    "None": FLOW_LETTER_NONE,
    "NONE": FLOW_LETTER_NONE,
    "N": FLOW_LETTER_NONE,
    "NO FLOW": FLOW_LETTER_NONE,
    FLOW_SUMMARY_NONE: FLOW_LETTER_NONE,
    "RTS/CTS": FLOW_LETTER_RTS_CTS,
    "R": FLOW_LETTER_RTS_CTS,
    FLOW_DTR_DSR: FLOW_LETTER_DTR_DSR,
    "DTR/DSR": FLOW_LETTER_DTR_DSR,
    "D": FLOW_LETTER_DTR_DSR,
    FLOW_XOFF_XON: FLOW_LETTER_XON_XOFF,
    "XON/XOFF": FLOW_LETTER_XON_XOFF,
    "XOFF/XON": FLOW_LETTER_XON_XOFF,
    "X": FLOW_LETTER_XON_XOFF,
    FLOW_FULL: FLOW_LETTER_FULL,
    "FULL": FLOW_LETTER_FULL,
    "F": FLOW_LETTER_FULL,
}

PORT_STATUS_CLOSED = "Closed"
PORT_STATUS_OPENED = "Opened"
PORT_STATUS_FAILED = "Failed"
PORT_STATUS_UNKNOWN = "Unknown"
# Bottom Port Status while the Automated table has no shown rows.
# Capitalization is Eric's: Ports capital, available lowercase.
PORT_STATUS_NO_PORTS = "No Ports available"

DEVICE_STATUS_UNIDENTIFIED = "Nothing Identified"
DEVICE_STATUS_IDENTIFIED = "Identified"

# Typical baud values (same set as device_data.STANDARD_BAUD_RATES).
# Display labels are comma-grouped integers from format_baud_label, not "115.2K".
BAUD_SHORT_VALUES = (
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
SETTINGS_JOIN = " - "
PORT_STATUS_GROUP_SEP = "   "  # three spaces between port, baud, settings
BAUD_DISPLAY_SAMPLE = "1,000,000"

STATUS_RANK = {
    STATUS_OPEN: 0,
    STATUS_IDENTIFIED: 1,
    STATUS_AVAILABLE: 2,
    STATUS_IN_USE: 3,
}


def format_vid_pid(vid, pid=None):
    """USB IDs as hex, e.g. 0x10C4:0xEA60. Missing IDs become Unknown."""
    vid_int = _as_int(vid)
    if vid_int is None:
        return "Unknown"
    pid_int = _as_int(pid)
    if pid_int is None:
        return f"0x{vid_int:04X}"
    return f"0x{vid_int:04X}:0x{pid_int:04X}"


def _as_int(value):
    if value is None or value == "":
        return None
    if isinstance(value, str) and value.strip().lower() == "unknown":
        return None
    try:
        if isinstance(value, str):
            return int(value, 0)
        return int(value)
    except (TypeError, ValueError):
        return None


def unique_device_labels(labels):
    """Keep the first name as-is; later copies get ' (2)', ' (3)', ..."""
    seen = {}
    unique = []
    for label in labels:
        text = label if label else "device"
        seen[text] = seen.get(text, 0) + 1
        count = seen[text]
        unique.append(text if count == 1 else f"{text} ({count})")
    return unique


def unique_labeled_items(items, label_of):
    labels = unique_device_labels([label_of(item) for item in items])
    return list(zip(labels, items))


def format_flow_summary(flow):
    """Long flow names: No Flow, RTS/CTS, DTR/DSR, XON/XOFF, Full."""
    text = "" if flow is None else str(flow).strip()
    if not text:
        return FLOW_SUMMARY_NONE
    mapped = _FLOW_SUMMARY_LABELS.get(text) or _FLOW_SUMMARY_LABELS.get(text.upper())
    if mapped:
        return mapped
    alias = FLOW_ALIASES.get(text) or FLOW_ALIASES.get(text.upper())
    if alias:
        return _FLOW_SUMMARY_LABELS.get(alias, FLOW_SUMMARY_XON_XOFF)
    return FLOW_SUMMARY_NONE


def format_flow_letter(flow):
    """Single-letter flow: N none, R RTS/CTS, D DTR/DSR, X XON/XOFF, F Full."""
    text = "" if flow is None else str(flow).strip()
    if not text:
        return FLOW_LETTER_NONE
    mapped = _FLOW_LETTER.get(text) or _FLOW_LETTER.get(text.upper())
    if mapped:
        return mapped
    alias = FLOW_ALIASES.get(text) or FLOW_ALIASES.get(text.upper())
    if alias:
        return _FLOW_LETTER.get(alias, FLOW_LETTER_XON_XOFF)
    return FLOW_LETTER_NONE


def format_flow_words(flow):
    """Settings-field / combobox flow: None, xON/xOFF, RTS/CTS, DTR/DSR, Full."""
    letter = format_flow_letter(flow)
    if letter == FLOW_LETTER_RTS_CTS:
        return "RTS/CTS"
    if letter == FLOW_LETTER_DTR_DSR:
        return FLOW_DTR_DSR
    if letter == FLOW_LETTER_XON_XOFF:
        return FLOW_DISPLAY_XON_XOFF
    if letter == FLOW_LETTER_FULL:
        return FLOW_FULL
    return "None"


def flow_menu_values(choices=None):
    """Flow combobox labels, same order as the stored choices.

    xOff/xOn is shown as xON/xOFF. The stored token stays xOff/xOn.
    """
    source = FLOW_CHOICES if choices is None else choices
    return tuple(format_flow_words(item) for item in source)


def join_setting_parts(*parts):
    """Join port-setting tokens with ' - ', skipping blanks."""
    texts = []
    for part in parts:
        if part is None:
            continue
        text = str(part).strip()
        if text:
            texts.append(text)
    return SETTINGS_JOIN.join(texts)


def serial_frame_parts(data_bits=8, parity="N", stop_bits=1):
    """Data bits, parity letter, stop bits as separate tokens."""
    try:
        size_text = str(int(float(data_bits)))
    except (TypeError, ValueError):
        size_text = "8"
    parity_text = "" if parity is None else str(parity).strip()
    letter = _PARITY_FRAME_LETTER.get(parity_text) or _PARITY_FRAME_LETTER.get(
        parity_text.upper()
    )
    if letter is None:
        label = _parity_choice_label(parity_text)
        letter = _PARITY_FRAME_LETTER.get(label or "", "N")
    stop_text = _stop_bits_choice_label(stop_bits) or "1"
    return size_text, letter, stop_text


def format_settings_text(data, stop, parity, flow):
    """Port Status settings: `8 - N - 1 - N` (data - parity - stop - flow)."""
    size_text, letter, stop_text = serial_frame_parts(data, parity, stop)
    return join_setting_parts(size_text, letter, stop_text, format_flow_letter(flow))


def format_settings_words(data, stop, parity, flow):
    """Settings field / dialog: `8 - None - 1 - None` (data - parity - stop - flow)."""
    size_text, _letter, stop_text = serial_frame_parts(data, parity, stop)
    parity_word = _parity_choice_label(parity) or "None"
    return join_setting_parts(
        size_text, parity_word, stop_text, format_flow_words(flow)
    )


MODE_MANUAL = "manual"
MODE_AUTOMATIC = "automatic"
IDENTIFY_REPLY_PREVIEW = 30
IDENTIFY_ERROR_PREVIEW = 40
IDENTIFY_MATCHED = "Matched"
IDENTIFY_NO_RESPONSE = "No response"
IDENTIFY_SKIPPED_VID_PID = "Skipped, port ID doesn't match"
SCAN_SKIPPED_OPEN = "Skipped, port is Open"
SCAN_NO_USB_ID = "no USB ID"
SCAN_ANY_ID = "any"
DEVICE_SCANNING = "Device Scanning..."
DEVICE_SCAN_DONE = "Device scan Done"

_PARITY_FRAME_LETTER = {
    "None": "N",
    "Odd": "O",
    "Even": "E",
    "Mark": "M",
    "Space": "S",
    "N": "N",
    "O": "O",
    "E": "E",
    "M": "M",
    "S": "S",
}


def format_serial_frame(data_bits=8, parity="N", stop_bits=1):
    """Classic 8N1 shorthand (scan logs). Settings UI uses format_settings_text."""
    size_text, letter, stop_text = serial_frame_parts(data_bits, parity, stop_bits)
    return f"{size_text}{letter}{stop_text}"


def identify_device_name(device):
    """Manufacturer model, e.g. MUX Wiring MB607."""
    if not device:
        return "device"
    name = " ".join(
        part
        for part in (
            (device.get("manufacturer") or "").strip(),
            (device.get("model") or "").strip(),
        )
        if part
    )
    return name or "device"


def format_scan_usb_id(vid, pid=None, *, empty=SCAN_NO_USB_ID):
    """Scan-log USB IDs as 0x10C4/0xEA60. empty is 'no USB ID' or 'any'."""
    if pid is None and isinstance(vid, str):
        text = vid.strip()
        for sep in ("/", ":"):
            if sep in text:
                left, right = text.split(sep, 1)
                vid, pid = left, right
                break
    vid_int = _as_int(vid)
    if vid_int is None:
        return empty
    pid_int = _as_int(pid)
    if pid_int is None:
        return f"0x{vid_int:04X}"
    return f"0x{vid_int:04X}/0x{pid_int:04X}"


def format_port_scan_header(port, vid=None, pid=None):
    """One Port: header, e.g. Port: COM8 (0x10C4/0xEA60)."""
    port_text = port or "?"
    return f"Port: {port_text} ({format_scan_usb_id(vid, pid)})"


def format_identify_reply_preview(reply, limit=IDENTIFY_REPLY_PREVIEW):
    """First ~30 chars of a probe reply, Python-repr escaped."""
    text = "" if reply is None else str(reply)
    try:
        width = int(limit)
    except (TypeError, ValueError):
        width = IDENTIFY_REPLY_PREVIEW
    if width < 0:
        width = IDENTIFY_REPLY_PREVIEW
    return repr(text[:width])


def format_identify_error(exc, limit=IDENTIFY_ERROR_PREVIEW):
    """Short one-line Error: text from an exception or string."""
    if exc is None:
        text = "error"
    else:
        raw = str(exc).strip()
        text = raw.splitlines()[0].strip() if raw else "error"
    try:
        width = int(limit)
    except (TypeError, ValueError):
        width = IDENTIFY_ERROR_PREVIEW
    if width < 1:
        width = IDENTIFY_ERROR_PREVIEW
    if len(text) > width:
        text = text[:width].rstrip()
    return text


def identify_attempt_result(
    *, matched=False, skipped_vid_pid=False, reply=None, error=None
):
    """Result after one Identify/Scan try: Matched, skip, empty, mismatch, or Error."""
    if skipped_vid_pid:
        return IDENTIFY_SKIPPED_VID_PID
    if matched:
        return IDENTIFY_MATCHED
    if error is not None:
        return f"Error: {format_identify_error(error)}"
    if reply is None or reply == "":
        return IDENTIFY_NO_RESPONSE
    return f"No match: {format_identify_reply_preview(reply)}"


def identify_attempt_message(
    device,
    baud,
    frame,
    controller_id=None,
    *,
    matched=False,
    skipped_vid_pid=False,
    reply=None,
    error=None,
):
    """One Device: line, e.g. Device: MUX Wiring MB607 115200 8N1 (0x10C4/0xEA60): Matched."""
    baud_text = "?" if baud is None or baud == "" else str(baud)
    frame_text = frame or "8N1"
    id_text = controller_id or SCAN_ANY_ID
    result = identify_attempt_result(
        matched=matched,
        skipped_vid_pid=skipped_vid_pid,
        reply=reply,
        error=error,
    )
    return (
        f"Device: {identify_device_name(device)} {baud_text} {frame_text} "
        f"({id_text}): {result}"
    )


def _profile_for_baud(device, baud=None):
    """Profile for this baud, or the first profile when baud is omitted."""
    profiles = serial_profiles(device) if device else []
    if baud is not None and baud != "":
        try:
            baud_int = int(float(baud))
        except (TypeError, ValueError):
            baud_int = None
        if baud_int is not None:
            for item in profiles:
                if item.get("baud") == baud_int:
                    return item
    return profiles[0] if profiles else {}


def ui_settings_from_device(device, baud=None):
    """Port Settings values for a device baud.

    A scalar or one-item settings list is shared. A list paired with
    baud_rates uses the value at that baud's index. Omitted baud uses the
    first profile.
    """
    profile = _profile_for_baud(device, baud)
    data = _data_bits_choice_label(profile.get("bytesize")) or "8"
    stop = _stop_bits_choice_label(profile.get("stopbits")) or "1"
    parity = _parity_choice_label(profile.get("parity")) or DEFAULT_PARITY
    flow = normalize_flow_choice(profile.get("flow_control"))
    return {
        "data_bits": data,
        "stop_bits": stop,
        "parity": parity,
        "flow_control": flow,
    }


def _match_flow_choice(text):
    """Stored flow choice for text, or None when it is not a known choice."""
    if text in FLOW_CHOICES:
        return text
    folded = text.casefold()
    for choice in FLOW_CHOICES:
        if str(choice).casefold() == folded:
            return choice
    return FLOW_ALIASES.get(text) or FLOW_ALIASES.get(text.upper())


def normalize_flow_choice(flow):
    """Map old/alias spellings onto the Flow list. Unknown → None."""
    text = "" if flow is None else str(flow).strip()
    if not text:
        return "None"
    return _match_flow_choice(text) or "None"


def _data_bits_choice_label(value):
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return str(number)


def _stop_bits_choice_label(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number == int(number):
        return str(int(number))
    return str(number)


def _parity_choice_label(value):
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    if text in PARITY_CHOICES:
        return text
    return PARITY_LABELS.get(text.upper())


def _flow_choice_label(value):
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    return _match_flow_choice(text)


def _choice_labels(value, label_of):
    if value is None or value == "":
        return None
    raw = list(value) if isinstance(value, (list, tuple)) else [value]
    labels = []
    seen = set()
    for item in raw:
        label = label_of(item)
        if not label or label in seen:
            continue
        seen.add(label)
        labels.append(label)
    return labels or None


def _uart_ic_is_unknown_port(ic):
    """True for the serial_ports.json 0x0000:0x0000 Unknown Port entry."""
    if not isinstance(ic, dict):
        return False
    vid = _as_int(ic.get("vid"))
    if vid != 0:
        return False
    pid_raw = ic.get("pid")
    if pid_raw in (None, ""):
        return True
    return _as_int(pid_raw) == 0


def _settings_choices_from_params(params):
    params = params or {}
    data = _choice_labels(
        params.get("data_bits", params.get("bytesize")),
        _data_bits_choice_label,
    )
    stop = _choice_labels(
        params.get("stop_bits", params.get("stopbits")),
        _stop_bits_choice_label,
    )
    parity = _choice_labels(params.get("parity"), _parity_choice_label)
    flow = _choice_labels(
        params.get("flow_control", params.get("flow")),
        _flow_choice_label,
    )
    if data or stop or parity or flow:
        return {
            "data_bits": tuple(data) if data else DATA_BITS_CHOICES,
            "stop_bits": tuple(stop) if stop else STOP_BITS_CHOICES,
            "parity": tuple(parity) if parity else PARITY_CHOICES,
            "flow_control": tuple(flow) if flow else FLOW_CHOICES,
        }
    return None


def settings_choices_for_picker(device=None, uart_ic=None):
    """Settings dialog Data/Stop/Parity/Flow lists.

    An identified device's serial_parameters win. An unknown port (no
    VID:PID match) uses the Unknown Port catalog entry. Matched chips do
    not replace the slide lists when no device is identified.
    """
    if device:
        choices = _settings_choices_from_params(device.get("serial_parameters") or {})
        if choices:
            return choices
    if _uart_ic_is_unknown_port(uart_ic):
        choices = _settings_choices_from_params((uart_ic or {}).get("serial_parameters"))
        if choices:
            return choices
    return dict(STANDARD_SETTINGS_CHOICES)


def widen_single_settings_choices(choices, baseline):
    """Keep a real allowed set. A single stored value is not the whole menu.

    Device files record the setting in use (``8``, ``None``, ``1``, ``None``)
    as a scalar or a one-item list. Treating that as the dropdown makes the
    next Port Settings open list only that one entry — parity and flow show
    only None. Two or more entries are an allowed set and stay.
    """
    widened = {}
    for key, values in (choices or {}).items():
        current = tuple(values)
        base = tuple((baseline or {}).get(key, current))
        if len(current) < 2 and len(base) > len(current):
            widened[key] = base
        else:
            widened[key] = current
    return widened


def longest_settings_text(
    data_choices=DATA_BITS_CHOICES,
    stop_choices=STOP_BITS_CHOICES,
    parity_choices=PARITY_CHOICES,
    flow_choices=FLOW_CHOICES,
):
    """Longest `8 - Space - 2 - xON/xOFF` string from the legal lists."""
    longest = ""
    for data, stop, parity, flow in product(
        data_choices, stop_choices, parity_choices, flow_choices
    ):
        text = format_settings_words(data, stop, parity, flow)
        if len(text) > len(longest):
            longest = text
    return longest


def parse_baud(text):
    """Displayed or typed baud → int. Strips commas; still accepts 115.2K."""
    if text is None:
        raise ValueError("empty baud")
    if isinstance(text, bool):
        raise ValueError("invalid baud")
    if isinstance(text, int):
        return int(text)
    if isinstance(text, float):
        return int(text)
    raw = str(text).strip().upper().replace(" ", "").replace(",", "")
    if not raw:
        raise ValueError("empty baud")
    if raw.endswith("K"):
        return int(round(float(raw[:-1]) * 1000))
    return int(float(raw))


def format_baud_label(baud):
    """Full integer with comma thousands separators, e.g. 115200 -> 115,200."""
    if baud is None or baud == "":
        return None
    try:
        value = parse_baud(baud)
    except (TypeError, ValueError):
        return str(baud)
    return f"{value:,}"


BAUD_SHORT = [(value, format_baud_label(value)) for value in BAUD_SHORT_VALUES]
BAUD_SHORT_BY_VALUE = {value: label for value, label in BAUD_SHORT}


def picker_device_label(device, baud_text):
    """Dropdown text: Manufacturer  model  115,200 Baud."""
    if not device:
        return None
    manufacturer = (device.get("manufacturer") or "").strip()
    model = (device.get("model") or "").strip()
    baud = "" if baud_text is None else str(baud_text).strip()
    head = "  ".join(part for part in (manufacturer, model) if part)
    if baud:
        baud_part = f"{baud} Baud"
        return f"{head}  {baud_part}" if head else baud_part
    return head or None


def device_dropdown_label(device, baud_text, settings=None):
    """One Device-dropdown row: baud plus the paired Settings words.

    ``MUX Wiring  MB607  460,800 Baud  (8 - None - 1 - None)``
    The parenthesis is format_settings_words (data - parity - stop - flow),
    the same long form as the Settings field.
    """
    base = picker_device_label(device, baud_text) or "device"
    settings = settings if isinstance(settings, dict) else {}
    text = format_settings_words(
        settings.get("data_bits", 8),
        settings.get("stop_bits", 1),
        settings.get("parity", "None"),
        settings.get("flow_control", "None"),
    )
    return f"{base}  ({text})"


def natural_port_sort_key(name):
    """COM2 before COM10; also works for ttyUSB2 vs ttyUSB10."""
    text = "" if name is None else str(name)
    parts = re.split(r"(\d+)", text)
    key = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            key.append((1, int(part)))
        else:
            key.append((0, part.lower()))
    return tuple(key)


_PORT_LETTER_DIGIT = re.compile(r"([A-Za-z])(\d)")
_PORT_LETTER_SPACE_DIGIT = re.compile(r"([A-Za-z]) +(\d)")
_DEV_PREFIX = "/dev/"
# Windows COM, after the display space is removed: COM4, COM10. Case preserved.
_WINDOWS_COM = re.compile(r"^COM\d+$", re.IGNORECASE)
# Linux serial nodes whose display form drops /dev/. Optional trailing digits.
# tty / ttyUSB / ttyACM / ttyS, plus rfcomm, pts, and serial (with or without a number).
_LINUX_DEV_BASENAME = re.compile(r"^(?:tty[A-Za-z]*|rfcomm|pts|serial)\d*$")
# First directory under /dev/ for nodes that are not a single basename (pts/3).
_LINUX_DEV_DIR = frozenset({"tty", "pts", "serial", "rfcomm", "bus"})


def _space_before_glued_digits(text):
    """COM4 → COM 4, ttyUSB0 → ttyUSB 0. A name with no digits is unchanged."""
    return _PORT_LETTER_DIGIT.sub(r"\1 \2", text)


def _collapse_digit_space(text):
    """COM 4 → COM4, ttyUSB 0 → ttyUSB0. Other text is unchanged."""
    return _PORT_LETTER_SPACE_DIGIT.sub(r"\1\2", text)


def format_port_display(name):
    """Show OS names with a space before the trailing number.

    Windows stays COM4 → COM 4. Linux drops the /dev/ prefix and keeps that
    space: /dev/ttyUSB0 → ttyUSB 0, /dev/ttyACM1 → ttyACM 1. A /dev/ name
    with no trailing number drops the prefix only (/dev/tty → tty).
    Paths outside /dev/ keep their directory and only gain the space.
    """
    text = "" if name is None else str(name).strip()
    if not text:
        return ""
    if text.startswith(_DEV_PREFIX):
        text = text[len(_DEV_PREFIX):]
    return _space_before_glued_digits(text)


def _linux_dev_path(display, collapsed):
    """Map a Linux display name back to /dev/..., or None when it is not one.

    'ttyUSB 0' → /dev/ttyUSB0, 'tty' → /dev/tty, 'pts/3' → /dev/pts/3.
    Windows COM names and ordinary words are not Linux device nodes.
    """
    if display.startswith("/") or display.startswith("\\"):
        return None
    if "/" in collapsed or "\\" in collapsed:
        head = collapsed.replace("\\", "/").split("/", 1)[0]
        if head in _LINUX_DEV_DIR:
            return _DEV_PREFIX + collapsed
        return None
    if _LINUX_DEV_BASENAME.fullmatch(collapsed):
        return _DEV_PREFIX + collapsed
    return None


def canonical_port_name(name):
    """Undo format_port_display so open/save/JSON keep the real OS path.

    'COM 4' → COM4. 'ttyUSB 0' → /dev/ttyUSB0. 'ttyACM 1' → /dev/ttyACM1.
    'tty' (no number) → /dev/tty. An already-real path stays a path
    (/dev/ttyUSB0, and /dev/ttyUSB 0 collapses to /dev/ttyUSB0).
    Windows names that are not COM (CNCA0) only lose the display space.
    """
    text = "" if name is None else str(name).strip()
    if not text:
        return ""
    collapsed = _collapse_digit_space(text)
    if text.startswith("/") or text.startswith("\\"):
        return collapsed
    if _WINDOWS_COM.fullmatch(collapsed):
        return collapsed
    linux = _linux_dev_path(text, collapsed)
    if linux:
        return linux
    return collapsed


# Three spaces between the port and its Serial Driver label, same gap Port
# Status uses between groups. A port with no driver label gets no gap.
MANUAL_PORT_DRIVER_GAP = PORT_STATUS_GROUP_SEP
# Pixels past the longest popdown string (scrollbar + a little padding).
POPDOWN_LIST_EXTRA_PX = 24


def _stripped(value):
    if value is None:
        return ""
    return str(value).strip()


def manual_port_driver_label(uart_label=None, description=None, identified_label=None):
    """Serial Driver text for one Manually Port dropdown entry.

    This is the Automated list's pre-identification chip name: UART
    manufacturer + model (``uart_ic_label(match_uart_ic(...))``), otherwise
    the port description, otherwise empty. ``identified_label`` is the
    Connected Device text and is ignored, so the entry keeps the driver
    label after a device is identified.
    """
    _ = identified_label
    chip = _stripped(uart_label)
    if chip:
        return chip
    return _stripped(description)


def manual_port_dropdown_label(port, driver_label=None):
    """``COM 5   FTDI FT232R``, or just the port when there is no driver label.

    The port half is ``format_port_display``. No driver label means no
    trailing spaces.
    """
    display = format_port_display(port)
    driver = _stripped(driver_label)
    if not display:
        return driver
    if not driver:
        return display
    return f"{display}{MANUAL_PORT_DRIVER_GAP}{driver}"


def manual_port_dropdown_values(ports, driver_by_port=None):
    """Full labels in ``ports`` order. Does not add or drop ports."""
    driver_by_port = driver_by_port or {}
    labels = []
    for port in ports or ():
        if not port:
            continue
        labels.append(
            manual_port_dropdown_label(port, driver_by_port.get(port))
        )
    return tuple(labels)


def manual_port_label_map(entries):
    """Map dropdown text and bare names onto the OS port.

    ``entries`` is ``(port, driver_label)`` pairs. Each port is stored under
    its full label, its spaced display name, and the OS name. The first
    port wins when two keys collide.
    """
    mapping = {}
    for item in entries or ():
        if not item:
            continue
        port = item[0]
        if not port:
            continue
        port = str(port)
        driver = item[1] if len(item) > 1 else None
        for key in (
            manual_port_dropdown_label(port, driver),
            format_port_display(port),
            port,
        ):
            if key and key not in mapping:
                mapping[key] = port
    return mapping


def manual_port_entry_port(text, label_map=None):
    """Text to feed ``canonical_port_name``.

    An exact dropdown label or bare name in ``label_map`` returns that OS
    port. A full label (port, three spaces, driver text) that is not in the
    map still splits on the gap, so a typed or selected label resolves.
    Other text is returned unchanged.
    """
    raw = _stripped(text)
    if not raw:
        return ""
    if label_map:
        hit = label_map.get(raw)
        if hit:
            return hit
    if MANUAL_PORT_DRIVER_GAP in raw:
        head = raw.split(MANUAL_PORT_DRIVER_GAP, 1)[0].strip()
        if head:
            return head
    return raw


def popdown_list_char_width(
    text_px, avg_char_px, closed_width, extra_px=POPDOWN_LIST_EXTRA_PX
):
    """Character width for a combobox popdown so the longest entry fits.

    Never narrower than ``closed_width`` (the closed field's character
    width). Growing the list does not resize the field.
    """
    avg = max(int(avg_char_px) or 1, 1)
    try:
        pixels = int(text_px)
    except (TypeError, ValueError):
        pixels = 0
    try:
        extra = int(extra_px)
    except (TypeError, ValueError):
        extra = 0
    need = max(0, pixels) + max(0, extra)
    chars = max(1, (need + avg - 1) // avg)
    try:
        closed = int(closed_width)
    except (TypeError, ValueError):
        closed = 0
    if closed < 0:
        closed = 0
    return max(chars, closed)


def open_button_text(port, kind):
    """kind is empty | available | held | in_use. Label does not include the port."""
    if kind == "held" and port:
        return "Close"
    if kind == "in_use" and port:
        return "In Use"
    return "Open"


def port_status_text(has_ports, row_status=None):
    if not has_ports:
        return STATUS_NONE
    return row_status or "Unknown"


def port_event_message(port, event):
    if not port:
        return f"Port: {STATUS_NONE}"
    return f"Port: {port} is {event}"


UNKNOWN_DEVICE_MESSAGE = DEVICE_STATUS_UNIDENTIFIED


def device_identity_key(device):
    """Manufacturer + model; None if both are empty."""
    if not device:
        return None
    manufacturer = (device.get("manufacturer") or "").strip()
    model = (device.get("model") or "").strip()
    if not manufacturer and not model:
        return None
    return (manufacturer, model)


def device_message_text(device):
    if not device:
        return "Device:"
    parts = [
        (device.get("manufacturer") or "").strip(),
        (device.get("model") or "").strip(),
        (device.get("short_description") or "").strip(),
    ]
    name = " ".join(part for part in parts if part)
    return f"Device: {name}" if name else "Device:"


def english_ordinal(n):
    """1 -> 1st, 2 -> 2nd, 3 -> 3rd, 11 -> 11th, 21 -> 21st, ..."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    abs_n = abs(n)
    if 10 <= (abs_n % 100) <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(abs_n % 10, "th")
    return f"{n}{suffix}"


def identify_failure_label(fail_count):
    """Identify-button Device Status: Failed, then 2nd Failure, 3rd Failure, ..."""
    try:
        count = int(fail_count)
    except (TypeError, ValueError):
        count = 0
    if count <= 0:
        return DEVICE_STATUS_UNIDENTIFIED
    if count == 1:
        return "Failed"
    return f"{english_ordinal(count)} Failure"


PORT_STATUS_VALUES = (
    PORT_STATUS_CLOSED,
    PORT_STATUS_OPENED,
    PORT_STATUS_FAILED,
    PORT_STATUS_UNKNOWN,
)

PORT_STATUS_KIND_SELECTED = "selected"
PORT_STATUS_KIND_OPENED = "opened"
PORT_STATUS_KIND_IDENTIFIED = "identified"
PORT_STATUS_KIND_FAILED = "failed"
PORT_STATUS_SAMPLE_PORT = "COM256"

_BOTTOM_PORT_STATUS_KIND_ALIASES = {
    "selected": PORT_STATUS_KIND_SELECTED,
    "closed": PORT_STATUS_KIND_SELECTED,
    "unknown": PORT_STATUS_KIND_SELECTED,
    "opened": PORT_STATUS_KIND_OPENED,
    "open": PORT_STATUS_KIND_OPENED,
    "identified": PORT_STATUS_KIND_IDENTIFIED,
    "failed": PORT_STATUS_KIND_FAILED,
    "fail": PORT_STATUS_KIND_FAILED,
}


def normalize_bottom_port_status_kind(kind):
    """Map UI/event names onto selected / opened / identified / failed."""
    if kind is None:
        return PORT_STATUS_KIND_SELECTED
    text = str(kind).strip()
    if not text:
        return PORT_STATUS_KIND_SELECTED
    return _BOTTOM_PORT_STATUS_KIND_ALIASES.get(text.lower(), PORT_STATUS_KIND_SELECTED)


def serial_flow_kwargs(flow):
    """UI flow choice → pyserial rtscts / dsrdtr / xonxoff.

    None clears all three. RTS/CTS sets rtscts. DTR/DSR sets dsrdtr.
    xON/xOFF (stored xOff/xOn, plus the old aliases) sets xonxoff.
    Full sets rtscts and dsrdtr together and leaves xonxoff off.
    """
    choice = normalize_flow_choice(flow)
    return {
        "rtscts": choice in ("RTS/CTS", FLOW_FULL),
        "dsrdtr": choice in (FLOW_DTR_DSR, FLOW_FULL),
        "xonxoff": choice == FLOW_XOFF_XON,
    }


def flow_choice_from_serial_flags(settings=None):
    """pyserial rtscts/dsrdtr/xonxoff flags → stored UI flow choice.

    rtscts and dsrdtr together are Full. A single hardware flag wins over
    xonxoff, matching the old rtscts-before-xonxoff order.
    """
    settings = settings or {}
    rtscts = bool(settings.get("rtscts"))
    dsrdtr = bool(settings.get("dsrdtr"))
    xonxoff = bool(settings.get("xonxoff"))
    if rtscts and dsrdtr:
        return FLOW_FULL
    if rtscts:
        return "RTS/CTS"
    if dsrdtr:
        return FLOW_DTR_DSR
    if xonxoff:
        return FLOW_XOFF_XON
    return "None"


def bottom_port_status_fields_from_serial_settings(settings=None):
    """Open/Identify serial.Serial kwargs → Port Status fields."""
    settings = settings or {}
    return {
        "baud": settings.get("baudrate"),
        "data_bits": settings.get("bytesize", 8),
        "parity": settings.get("parity", "N"),
        "stop_bits": settings.get("stopbits", 1),
        "flow_control": flow_choice_from_serial_flags(settings),
    }


def bottom_port_status_fields_from_device(device, baud=None):
    """Scan/Identify device serial_parameters → Port Status fields.

    Uses the settings paired with baud. A scalar settings set is shared.
    """
    profile = _profile_for_baud(device, baud)
    return {
        "baud": baud,
        "data_bits": profile.get("bytesize", 8),
        "parity": profile.get("parity", "N"),
        "stop_bits": profile.get("stopbits", 1),
        "flow_control": profile.get("flow_control", "None"),
    }


def bottom_port_status_text(
    port,
    kind=PORT_STATUS_KIND_SELECTED,
    baud=None,
    data_bits=8,
    parity="N",
    stop_bits=1,
    flow_control=None,
    **_ignored,
):
    """Bottom Port Status. One helper for click / identify / open / fail.

    Click or select: `COM 8`. Identified or opened: `COM 8   115,200   8 - N - 1 - N`.
    Open failed: `COM 8 - Failed to open`. Port Status still uses letter settings.
    """
    name = "" if port is None else str(port).strip()
    if not name or name in ("No Ports Available", PORT_STATUS_NO_PORTS):
        return ""
    name = format_port_display(name)
    kind = normalize_bottom_port_status_kind(kind)
    if kind == PORT_STATUS_KIND_FAILED:
        return join_setting_parts(name, "Failed to open")
    if kind in (PORT_STATUS_KIND_OPENED, PORT_STATUS_KIND_IDENTIFIED) and baud is not None:
        baud_text = format_baud_label(baud)
        if not baud_text:
            baud_text = str(baud)
        settings_text = format_settings_text(data_bits, stop_bits, parity, flow_control)
        return (
            f"{name}{PORT_STATUS_GROUP_SEP}{baud_text}"
            f"{PORT_STATUS_GROUP_SEP}{settings_text}"
        )
    return name

# Values the Device Status box must fully show. Nothing Identified is the
# longest of these status words; catalog Identified labels (with optional
# appended response text) are passed in as extra samples and are longer.
DEVICE_STATUS_VALUE_SAMPLES = (
    DEVICE_STATUS_UNIDENTIFIED,
    DEVICE_STATUS_IDENTIFIED,
    "Failed",
    "2nd Failure",
    "3rd Failure",
    "10th Failure",
    "11th Failure",
    "12th Failure",
    "13th Failure",
    "21st Failure",
    "22nd Failure",
    "23rd Failure",
)


def _unique_texts(*groups):
    seen = []
    for group in groups:
        for text in group:
            if text not in seen:
                seen.append(text)
    return tuple(seen)


def port_status_size_samples(*extra):
    """Every Port Status string the field must fully show."""
    port = PORT_STATUS_SAMPLE_PORT
    built = (
        bottom_port_status_text(port, PORT_STATUS_KIND_SELECTED),
        bottom_port_status_text(port, PORT_STATUS_KIND_FAILED),
        bottom_port_status_text(
            port,
            PORT_STATUS_KIND_OPENED,
            baud=921600,
            data_bits=8,
            parity="N",
            stop_bits=1,
        ),
        bottom_port_status_text(
            port,
            PORT_STATUS_KIND_IDENTIFIED,
            baud=115200,
            data_bits=8,
            parity="N",
            stop_bits=1,
        ),
        bottom_port_status_text(
            port,
            PORT_STATUS_KIND_OPENED,
            baud=1000000,
            data_bits=8,
            parity="Space",
            stop_bits=2,
            flow_control="XON/XOFF",
        ),
        "COM 8",
        "COM 8 - Failed to open",
        "COM 8   115,200   8 - N - 1 - N",
        "COM 8   460,800   8 - N - 1 - N",
        "COM 8   9,600   8 - N - 1 - N",
        "COM 8   300   8 - N - 1 - N",
        "COM 8   1,200   8 - N - 1 - N",
        "COM 8   19,200   8 - N - 1 - N",
        "COM 8   921,600   8 - N - 1 - N",
        "COM 256   1,000,000   8 - S - 2 - X",
    )
    catalog = []
    for item in extra:
        if item is None:
            continue
        if isinstance(item, (list, tuple)):
            catalog.extend(str(text) for text in item if text)
        else:
            catalog.append(str(item))
    return _unique_texts(built, (PORT_STATUS_NO_PORTS,), catalog)


def device_status_size_samples(*extra):
    """Every Device Status string the field must fully show.

    extra is catalog Identified labels (devices.json + devices_info.json).
    """
    failures = [
        identify_failure_label(count)
        for count in (1, 2, 3, 4, 10, 11, 12, 13, 21, 22, 23, 24)
    ]
    catalog = []
    for item in extra:
        if item is None:
            continue
        if isinstance(item, (list, tuple)):
            catalog.extend(str(text) for text in item if text)
        else:
            catalog.append(str(item))
    return _unique_texts(
        DEVICE_STATUS_VALUE_SAMPLES, failures, ("Unknown Device",), catalog
    )


def longest_port_status_text(*extra):
    return max(port_status_size_samples(*extra), key=len)


def longest_device_status_text(*extra):
    return max(device_status_size_samples(*extra), key=len)


def grid_ceil_px(px, grid=8):
    """Round pixel widths up onto the 8px grid."""
    try:
        px = int(px)
    except (TypeError, ValueError):
        px = 0
    step = max(int(grid) or 8, 1)
    if px <= 0:
        return step
    return ((px + step - 1) // step) * step


def status_value_width_px(
    text_px, padx=0, border=0, highlight=0, grid=8, slack=8
):
    """Pixel wrap width for a status value. Never uses character counts.

    text_px comes from Font.measure() on the widget's actual font. slack
    keeps the last glyph from clipping (Linux fallback fonts ran 1–2px over).
    """
    try:
        text_px = max(0, int(text_px))
    except (TypeError, ValueError):
        text_px = 0
    chrome = (
        2 * max(0, int(padx or 0))
        + 2 * max(0, int(border or 0))
        + 2 * max(0, int(highlight or 0))
        + max(0, int(slack or 0))
    )
    return grid_ceil_px(text_px + chrome, grid)


def device_status_text(
    identified_device,
    selected_device,
    fail_count=0,
    fail_key=None,
    identified_label=None,
):
    """Bottom Device Status. Nothing Identified until Identify or Scan confirms.

    When confirmed, identified_label is the same Connected Device column text
    (identified_connected_label). Other states stay Nothing Identified /
    failure ordinals.
    """
    identified_key = device_identity_key(identified_device)
    selected_key = device_identity_key(selected_device)
    if identified_key and identified_key == selected_key:
        label = (identified_label or "").strip()
        return label or DEVICE_STATUS_IDENTIFIED
    if fail_count and fail_key and fail_key == selected_key:
        return identify_failure_label(fail_count)
    return DEVICE_STATUS_UNIDENTIFIED


def identified_device_message(
    identified_device,
    selected_device,
    fail_count=0,
    fail_key=None,
    identified_label=None,
):
    """Bottom Device Status value. Nothing Identified until this port matches the dropdown device."""
    return device_status_text(
        identified_device,
        selected_device,
        fail_count,
        fail_key,
        identified_label=identified_label,
    )


def apply_device_pick(
    previous_key,
    selected_device,
    *,
    baud,
    settings,
    port_status,
    identified_device=None,
    fail_count=0,
    fail_key=None,
    mode=MODE_MANUAL,
):
    """State after picking a Device.

    Manual mode (Device dropdown) leaves baud, Settings, and Port Status
    unchanged. Automatic mode may apply the device's Port Settings.
    The Baud list is refreshed but not replaced.
    """
    new_key = device_identity_key(selected_device)
    if new_key != previous_key:
        fail_count = 0
        fail_key = new_key
    automatic = str(mode or MODE_MANUAL).strip().lower() == MODE_AUTOMATIC
    return {
        "baud": baud,
        "settings": settings,
        "port_status": port_status,
        "device_status": device_status_text(
            identified_device, selected_device, fail_count, fail_key
        ),
        "fail_count": fail_count,
        "fail_key": fail_key,
        "refresh_baud_list": True,
        "apply_baud": automatic,
        "apply_settings": automatic,
        "mark_port_unknown": False,
    }


def record_identify_success(device):
    """Identify/Scan confirmation: Identified, failure count cleared."""
    return {
        "fail_count": 0,
        "fail_key": device_identity_key(device),
        "device_status": DEVICE_STATUS_IDENTIFIED,
    }


def record_identify_failure(device, fail_count=0, fail_key=None):
    """Identify miss for the dropdown device. Scan Devices misses do not use this."""
    key = device_identity_key(device)
    try:
        count = int(fail_count)
    except (TypeError, ValueError):
        count = 0
    if key != fail_key:
        count = 1
    else:
        count = count + 1
    return {
        "fail_count": count,
        "fail_key": key,
        "device_status": identify_failure_label(count),
        "port_status_unchanged": True,
    }


_HANDOFF_PORT_KEYS = (
    "port",
    "baud",
    "data_bits",
    "stop_bits",
    "parity",
    "flow_control",
)
_HANDOFF_DEVICE_KEYS = ("manufacturer", "model", "short_description")


def _handoff_nulls(keys):
    return {key: None for key in keys}


def exit_handoff_payload():
    """Window X / Exit: both groups present, every key JSON null."""
    return {
        "port_settings": _handoff_nulls(_HANDOFF_PORT_KEYS),
        "device_identified": _handoff_nulls(_HANDOFF_DEVICE_KEYS),
    }


def select_handoff_payload(
    *,
    port=None,
    baud=None,
    data_bits=None,
    stop_bits=None,
    parity=None,
    flow_control=None,
    device=None,
):
    """Select: port_settings as given; device_identified filled, or every key null."""
    if device:
        identified = {
            key: (device.get(key) or "") if isinstance(device, dict) else ""
            for key in _HANDOFF_DEVICE_KEYS
        }
    else:
        identified = _handoff_nulls(_HANDOFF_DEVICE_KEYS)
    return {
        "port_settings": {
            "port": port,
            "baud": baud,
            "data_bits": data_bits,
            "stop_bits": stop_bits,
            "parity": parity,
            "flow_control": flow_control,
        },
        "device_identified": identified,
    }


def apply_header_button_click(in_use, scan_ports, scan_devices, button):
    """Header click: stop Scan Ports / Scan Devices auto-repeat.

    In Use is a view filter, not auto-repeat. The In Use button checks it;
    Scan Ports / Scan Devices leave it as-is.
    """
    if button == "in_use":
        return True, False, False
    return bool(in_use), False, False


IN_USE_BUTTON_BASE = "In Use"
IN_USE_BUTTON_WIDTH_COUNT = 99  # size the header button for two-digit counts


def count_in_use_ports(rows):
    """In Use rows in the full port list, ignoring the view filter."""
    count = 0
    for row in rows or ():
        if not row:
            continue
        if row[0] == STATUS_IN_USE:
            count += 1
    return count


def in_use_button_text(count):
    """Header In Use button: `In Use x0`, `In Use x3` (no space after x)."""
    try:
        n = int(count)
    except (TypeError, ValueError):
        n = 0
    if n < 0:
        n = 0
    return f"{IN_USE_BUTTON_BASE} x{n}"


def in_use_button_size_text():
    """Longest header In Use label used to keep the button width fixed."""
    return in_use_button_text(IN_USE_BUTTON_WIDTH_COUNT)


CHECK_BUTTON_PAD_PX = 4  # extra pixels past the measured checkbox


def check_button_char_width(
    text_px, checkbox_px, gap_px, avg_char, extra_pad_px=CHECK_BUTTON_PAD_PX
):
    """Tk Button width= chars so label sits fully right of checkbox + gap."""
    avg = max(int(avg_char) or 1, 1)
    need = (
        max(0, int(checkbox_px))
        + max(0, int(gap_px))
        + max(0, int(text_px))
        + max(0, int(extra_pad_px))
    )
    return max(4, (need + avg - 1) // avg)


def dropdown_ports(rows, include_in_use, extra=()):
    """Available / Open / Identified always; In Use only if include_in_use or extra."""
    extra = {port for port in extra if port}
    ports = []
    seen = set()
    for status, port in rows:
        if status == STATUS_IN_USE and not include_in_use and port not in extra:
            continue
        if port in seen:
            continue
        seen.add(port)
        ports.append(port)
    for port in extra:
        if port not in seen:
            seen.add(port)
            ports.append(port)
    ports.sort(key=natural_port_sort_key)
    return ports


def visible_tree_rows(rows, include_in_use, extra=()):
    extra = {port for port in extra if port}
    visible = []
    for row in rows:
        status, port = row[0], row[1]
        if status == STATUS_IN_USE and not include_in_use and port not in extra:
            continue
        visible.append(row)
    visible.sort(key=lambda row: (STATUS_RANK.get(row[0], 9), natural_port_sort_key(row[1])))
    return visible


def status_recheck_due(now_ms, last_recheck_ms, interval_ms):
    """True when known-port Available / In Use should be probed again.

    `last_recheck_ms` is None until the first probe. Elapsed time is
    compared in milliseconds; equal to `interval_ms` is due.
    """
    if last_recheck_ms is None:
        return True
    return (now_ms - last_recheck_ms) >= interval_ms


def auto_port_scan_plan(
    *,
    fast,
    ports_unchanged,
    now_ms,
    last_recheck_ms,
    interval_ms,
):
    """What this port-scan pass should do.

    A fast auto pass compares the OS port set every time (that check does
    not open a port). It probes known Available / In Use rows only when
    `interval_ms` has elapsed. A changed port set does not by itself
    recheck ports already listed. Full and manual scans (`fast` false)
    always recheck and never take the early exit.

    Returns `(recheck_known_status, finish_early)`.
    `finish_early` is the cheap path: fast, same ports, recheck not due.
    """
    if not fast:
        return True, False
    due = status_recheck_due(now_ms, last_recheck_ms, interval_ms)
    if ports_unchanged and not due:
        return False, True
    return bool(due), False


def auto_scan_should_publish(fast, ports_unchanged, status_changes):
    """False when a fast pass has nothing new for the list.

    Added or removed ports publish. A real Available / In Use change
    publishes. An unchanged status recheck does not rebuild the list.
    """
    if not fast or not ports_unchanged:
        return True
    return bool(status_changes)


def known_ports_to_probe(rows, skip_ports=()):
    """Ports whose Available / In Use status an auto scan may open.

    Open and Identified rows are left alone. `skip_ports` is a port this
    app is holding Open even if its row is not marked Open yet.
    """
    skip = {port for port in skip_ports or () if port}
    names = []
    seen = set()
    for row in rows or ():
        if not row or len(row) < 2:
            continue
        status, port = row[0], row[1]
        if not port or port in skip or port in seen:
            continue
        if status not in (STATUS_AVAILABLE, STATUS_IN_USE):
            continue
        seen.add(port)
        names.append(port)
    return names


def apply_known_port_availability(rows, availability, skip_ports=()):
    """Return `(rows, changes)` after a known-port availability probe.

    `availability` maps port -> True when the port opened (Available).
    Only Available / In Use rows whose status actually changes are
    replaced. Open, Identified, skipped, and unprobed rows are copied
    through. Baud is cleared on a change (it is kept only for Identified).

    `changes` is `(port, old_status, new_status)` in row order.
    """
    skip = {port for port in skip_ports or () if port}
    availability = availability or {}
    updated = []
    changes = []
    for row in rows or ():
        if not row or len(row) < 2:
            updated.append(row)
            continue
        status, port = row[0], row[1]
        if port not in availability or not port or port in skip:
            updated.append(row)
            continue
        if status not in (STATUS_AVAILABLE, STATUS_IN_USE):
            updated.append(row)
            continue
        new_status = STATUS_AVAILABLE if availability[port] else STATUS_IN_USE
        if new_status == status:
            updated.append(row)
            continue
        fields = list(row)
        fields[0] = new_status
        if len(fields) > 5:
            fields[5] = None
        updated.append(tuple(fields))
        changes.append((port, status, new_status))
    return updated, changes


def port_status_change_message(port, old_status, new_status):
    """One console line when Available and In Use swap."""
    return f"{port}: {old_status} -> {new_status}"


def automated_table_is_empty(visible_rows):
    """True when the Automated table has no shown rows (including filter-hidden)."""
    return not bool(visible_rows)


def port_combo_values(visible_rows, ports=()):
    """OS port names for the Manually Port dropdown.

    Empty Automated table → no entries and no placeholder label. Otherwise the
    usual dropdown_ports list. Driver labels are applied on top of this list;
    which ports appear does not change.
    """
    if automated_table_is_empty(visible_rows):
        return ()
    return tuple(port for port in (ports or ()) if port)


def port_combo_display(values, current=None):
    """Displayed Port combo text. Blank when there are no entries."""
    values = tuple(port for port in (values or ()) if port)
    if not values:
        return ""
    text = "" if current is None else str(current).strip()
    if text and text in values:
        return text
    return values[0]


def bottom_port_status_for_visible_rows(
    visible_rows,
    port=None,
    kind=PORT_STATUS_KIND_SELECTED,
    baud=None,
    data_bits=8,
    parity="N",
    stop_bits=1,
    flow_control=None,
    **fields,
):
    """Bottom Port Status. Empty Automated table → 'No Ports available'."""
    if automated_table_is_empty(visible_rows):
        return PORT_STATUS_NO_PORTS
    return bottom_port_status_text(
        port,
        kind,
        baud=baud,
        data_bits=data_bits,
        parity=parity,
        stop_bits=stop_bits,
        flow_control=flow_control,
        **fields,
    )


def picker_control_state(has_ports, selected_port=None, port_status=None, held=False):
    """Enabled flags and Open-button label for the connection controls."""
    if not has_ports or not selected_port:
        return {
            "port": False,
            "baud": False,
            "settings": False,
            "open": False,
            "open_label": open_button_text(None, "empty"),
            "device": False,
            "identify": False,
            "select": False,
            "status": STATUS_NONE,
        }
    if held:
        return {
            "port": False,
            "baud": False,
            "settings": False,
            "open": True,
            "open_label": open_button_text(selected_port, "held"),
            "device": True,
            "identify": True,
            "select": True,
            "status": port_status or STATUS_OPEN,
        }
    if port_status == STATUS_IN_USE:
        return {
            "port": True,
            "baud": True,
            "settings": True,
            "open": False,
            "open_label": open_button_text(selected_port, "in_use"),
            "device": True,
            "identify": False,
            "select": True,
            "status": STATUS_IN_USE,
        }
    return {
        "port": True,
        "baud": True,
        "settings": True,
        "open": True,
        "open_label": open_button_text(selected_port, "available"),
        "device": True,
        "identify": False,
        "select": True,
        "status": port_status or STATUS_AVAILABLE,
    }


AUTOMATED_TITLE = "Automated"
# Three spaces after Automated (deck row 29, while a port scan is running).
AUTOMATED_SCANNING_LABEL = "Automated   Scanning system Ports"
# Two spaces after Automated when Scan Ports and Scan Devices are both off.
AUTOMATED_SCANS_OFF_LABEL = "Automated  All Scans are off"
# Two spaces after Automated (deck row 29, while a device is actually probed).
WINDOW_FLOOR_WIDTH = 913
WINDOW_FLOOR_HEIGHT = 402

_WINDOW_GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)([+-]\d+)([+-]\d+)$")


def automated_scanning_port_label(port):
    """'Automated   Scanning Port COM5' while that port's status is checked."""
    name = "" if port is None else str(port).strip()
    return f"Automated   Scanning Port {name}"


def automated_identifying_label(device, port, baud):
    """'Automated  Identifying Device {Make & model} on {Port #} at {Baud rate}'."""
    name = identify_device_name(device)
    port_text = format_port_display(port)
    baud_text = format_baud_label(baud)
    if not baud_text:
        baud_text = "?" if baud is None or baud == "" else str(baud)
    return f"Automated  Identifying Device {name} on {port_text} at {baud_text}"


def choose_displayed_baud(current, rates, item_baud=None, device_baud=None):
    """Baud to show when a port is selected.

    Keep current when it is in the new list. Otherwise the list item's baud,
    otherwise the device's baud, otherwise the closest rate in the list.
    """
    cleaned = []
    seen = set()
    for item in rates or ():
        try:
            baud = parse_baud(item)
        except (TypeError, ValueError):
            continue
        if baud <= 0 or baud in seen:
            continue
        seen.add(baud)
        cleaned.append(baud)

    def as_baud(value):
        if value is None or value == "":
            return None
        try:
            return parse_baud(value)
        except (TypeError, ValueError):
            return None

    if not cleaned:
        fallback = as_baud(current)
        return current if fallback is None else fallback
    current_baud = as_baud(current)
    if current_baud in seen:
        return current_baud
    for preferred in (item_baud, device_baud):
        baud = as_baud(preferred)
        if baud in seen:
            return baud
    target = current_baud
    if target is None:
        target = as_baud(item_baud)
    if target is None:
        target = as_baud(device_baud)
    if target is None:
        return cleaned[0]
    return min(cleaned, key=lambda baud: (abs(baud - target), baud))


def settings_fields_match(ui_settings, item_settings):
    """True when UI Settings match the list item. No item settings → match."""
    if not item_settings:
        return True
    ui_settings = ui_settings or {}

    def same(key, normalizer):
        left = ui_settings.get(key)
        right = item_settings.get(key)
        left_norm = normalizer(left)
        right_norm = normalizer(right)
        if left_norm is None and right_norm is None:
            return ("" if left is None else str(left).strip()) == (
                "" if right is None else str(right).strip()
            )
        return left_norm == right_norm

    return (
        same("data_bits", _data_bits_choice_label)
        and same("stop_bits", _stop_bits_choice_label)
        and same("parity", _parity_choice_label)
        and same("flow_control", _flow_choice_label)
    )


def item_baud_settings_match(ui_baud, ui_settings, item_baud, item_settings):
    """True when Baud and Settings match the selected list item.

    A list item with no baud, or no settings, does not fail that half.
    """
    if item_baud not in (None, ""):
        try:
            if parse_baud(ui_baud) != parse_baud(item_baud):
                return False
        except (TypeError, ValueError):
            return False
    return settings_fields_match(ui_settings, item_settings)


def select_button_enabled(*, selected, matches=True, opened=False):
    """Select (widget 13). Nothing selected → off. Opened port stays on.

    Otherwise on only when Baud and Settings match the selected list item.
    """
    if not selected:
        return False
    if opened:
        return True
    return bool(matches)


def parse_window_geometry(spec):
    """Tk 'WxH+X+Y' → dict, or None when the string is not a full geometry."""
    if spec is None:
        return None
    match = _WINDOW_GEOMETRY_RE.match(str(spec).replace(" ", ""))
    if not match:
        return None
    width, height, x, y = (int(part) for part in match.groups())
    return {"width": width, "height": height, "x": x, "y": y}


def geometry_on_any_screen(x, y, width, height, screens):
    """True when the window rectangle intersects at least one screen."""
    try:
        width = int(width)
        height = int(height)
        x = int(x)
        y = int(y)
    except (TypeError, ValueError):
        return False
    if width <= 0 or height <= 0:
        return False
    for screen in screens or ():
        try:
            sx, sy, sw, sh = screen
            sx, sy, sw, sh = int(sx), int(sy), int(sw), int(sh)
        except (TypeError, ValueError):
            continue
        if sw <= 0 or sh <= 0:
            continue
        if x < sx + sw and x + width > sx and y < sy + sh and y + height > sy:
            return True
    return False


def restored_window_placement(
    saved,
    min_width,
    min_height,
    screens,
    floor_width=WINDOW_FLOOR_WIDTH,
    floor_height=WINDOW_FLOOR_HEIGHT,
):
    """Saved size/position, or None when the file cannot be used.

    Width and height are never below the current minimum (or the 913×402
    floor). x and y are None when the saved position misses every screen;
    the caller then keeps the default placement.
    """
    if not isinstance(saved, dict):
        return None
    try:
        width = int(saved["width"])
        height = int(saved["height"])
    except (KeyError, TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    try:
        floor_w = max(int(min_width or 0), int(floor_width))
        floor_h = max(int(min_height or 0), int(floor_height))
    except (TypeError, ValueError):
        floor_w = int(floor_width)
        floor_h = int(floor_height)
    width = max(width, floor_w)
    height = max(height, floor_h)
    x = y = None
    try:
        x = int(saved["x"])
        y = int(saved["y"])
    except (KeyError, TypeError, ValueError):
        x = y = None
    if x is None or y is None or not geometry_on_any_screen(x, y, width, height, screens):
        x = y = None
    return {"width": width, "height": height, "x": x, "y": y}
