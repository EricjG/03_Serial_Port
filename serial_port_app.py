
#! Run from the repo folder: python serial_port_app.py
#! PowerShell venv: .\.venv\Scripts\Activate.ps1   then   python .\serial_port_app.py

import tkinter as tk
import tkinter.ttk as ttk
import tkinter.font as tkfont
from serial.tools import list_ports  # requires pyserial package: pip install pyserial
import serial  # requires pyserial package: pip install pyserial
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from serial_selector.app_icon import (
    ICON_PNG_SIZES,
    app_dir,
    app_icon_ico_path,
    app_icon_png_paths,
    apply_window_icon,
    set_windows_app_user_model_id,
)
from serial_selector.device_data import (
    baud_rates_for_device,
    baud_rates_for_picker,
    catalog_identified_labels,
    connected_device_label,
    default_baud,
    dropdown_baud_rates,
    device_identity_fields,
    device_matches_ids,
    devices_info_list,
    format_device_column,
    identified_connected_label,
    is_unknown_uart_ic,
    load_device_file,
    load_devices_info_file,
    load_serial_ports_file,
    match_device_info,
    match_uart_ic,
    migrate_device,
    parse_usb_id,
    probe_write_timeout,
    run_device_sequence,
    run_sequence_step,
    scan_controller_ids,
    serial_profiles,
    uart_ic_label,
    uart_ic_list,
)
from serial_selector.port_ownership import (
    enable_tty_exclusive,
    other_process_holds_device,
    port_held_by_lock_file,
    probe_flock_busy,
    serial_fileno,
)
from serial_selector.picker_logic import (
    DEFAULT_PARITY,
    flow_menu_values,
    format_flow_words,
    normalize_flow_choice,
    serial_flow_kwargs,
    MODE_MANUAL,
    PORT_STATUS_KIND_FAILED,
    PORT_STATUS_KIND_IDENTIFIED,
    PORT_STATUS_KIND_OPENED,
    PORT_STATUS_KIND_SELECTED,
    PORT_STATUS_NO_PORTS,
    DEVICE_STATUS_UNIDENTIFIED,
    AUTOMATED_SCANNING_LABEL,
    AUTOMATED_SCANS_OFF_LABEL,
    apply_device_pick,
    apply_header_button_click,
    apply_known_port_availability,
    auto_port_scan_plan,
    auto_scan_should_publish,
    known_ports_to_probe,
    port_status_change_message,
    automated_identifying_label,
    automated_scanning_port_label,
    automated_table_is_empty,
    choose_displayed_baud,
    bottom_port_status_fields_from_device,
    bottom_port_status_fields_from_serial_settings,
    bottom_port_status_for_visible_rows,
    bottom_port_status_text,
    check_button_char_width,
    count_in_use_ports,
    device_identity_key,
    dropdown_ports,
    in_use_button_size_text,
    in_use_button_text,
    exit_handoff_payload,
    format_baud_label,
    format_port_display,
    manual_port_driver_label,
    manual_port_dropdown_label,
    manual_port_dropdown_values,
    manual_port_entry_port,
    manual_port_label_map,
    MANUAL_PORT_DRIVER_GAP,
    popdown_list_char_width,
    POPDOWN_LIST_EXTRA_PX,
    format_serial_frame,
    format_settings_words,
    parse_baud,
    canonical_port_name,
    SETTINGS_DIALOG_FIELDS,
    format_vid_pid,
    format_port_scan_header,
    format_scan_usb_id,
    identified_device_message,
    identify_attempt_message,
    item_baud_settings_match,
    DEVICE_SCANNING,
    DEVICE_SCAN_DONE,
    SCAN_ANY_ID,
    SCAN_SKIPPED_OPEN,
    device_status_size_samples,
    grid_ceil_px,
    longest_settings_text,
    port_status_size_samples,
    picker_control_state,
    device_dropdown_label,
    parse_window_geometry,
    port_combo_display,
    port_combo_values,
    restored_window_placement,
    record_identify_failure,
    record_identify_success,
    select_handoff_payload,
    settings_choices_for_picker,
    widen_single_settings_choices,
    ui_settings_from_device,
    unique_device_labels,
    visible_tree_rows,
)
from serial_selector.tooltips import (
    POPUP_FIELD_TOOLTIPS,
    TOOLTIPS,
    bind_tooltip,
    clamp_tooltip_origin,
    screen_rect_for_point,
)

SELECTOR_SETTINGS_JSON = "selector_settings.json"

APP_VERSION = "3.0"
AUTO_PORT_SCAN_MS = 1000  # wait before each auto port-scan sequence
AUTO_STATUS_RECHECK_MS = 5000  # recheck Available/In Use; each probe opens the port
NO_PORTS_LABEL = "No Ports Available"
AUTO_DEVICE_SCAN_MS = 1000  # repeat once a second when the header box is checked
# Open polls these flags on the Tk thread. Do not join a scan worker.
OPEN_WAIT_POLL_MS = 50
OPEN_WAIT_STATUS = "Waiting for scan to finish..."
PORT_OPEN_TIMEOUT = 0.15  # seconds; faster availability probe
# Read timeout for a close-time power_off open. The step does not wait for
# a reply; this only caps a read so one stuck port cannot hold the close.
# open_for_io applies the same budget as write_timeout (see probe_write_timeout)
# so a CTS wait cannot hold the close either.
POWER_OFF_TIMEOUT_S = 0.25

# pyserial: ser.dtr = True asserts DTR (this adapter's TTL pin goes LOW);
# ser.dtr = False deasserts DTR (TTL HIGH). MB607 reset is active-low on DTR,
# so idle is HIGH. Some drivers/OSes still pulse DTR on open; the line is
# undriven while no port is open.
DTR_IDLE = False

# Recheck of a port that is already Identified. Exact scan-log lines.
PING_OK_LOG = "Ping: OK"
PING_FAIL_LOG = "Ping: failed, running full sequence"


def open_serial_idle_dtr(port, **kwargs):
    """Create and open a Serial with DTR held HIGH (ser.dtr = False).

    Instantiating with a port opens immediately and can glitch DTR low.
    Build closed, set dtr=False, open(), then set dtr=False again. RTS is
    not touched here (existing rtscts / default RTS behavior stays as-is).

    Flow DTR/DSR and Full pass dsrdtr=True. pyserial then owns DTR:
    POSIX open() already skips its DTR update, and Windows sets
    DTR_CONTROL_HANDSHAKE. The public dtr setter does not check dsrdtr, so
    assigning ser.dtr after open forces the pin (TIOCM on POSIX,
    EscapeCommFunction CLRDTR on Windows) and fights that handshake.
    Those opens do not assign ser.dtr at all. A later DTR pulse in
    sequence is skipped the same way (see run_device_sequence).

    On POSIX, a holding open (the default) passes pyserial exclusive=True
    so open flocks the device, then TIOCEXCL. Close sends TIOCNXCL first.
    In Use probes pass lock=False so they do not leave either lock behind.
    Windows is unchanged: exclusive is never passed and no ioctl is used.
    """
    kwargs = dict(kwargs)
    kwargs.pop("port", None)
    lock = kwargs.pop("lock", None)
    if lock is None:
        lock = os.name == "posix"
    if lock and os.name == "posix":
        kwargs["exclusive"] = True
    handshake_dtr = bool(kwargs.get("dsrdtr"))
    ser = serial.Serial(None, **kwargs)
    ser.port = port
    if not handshake_dtr:
        ser.dtr = DTR_IDLE
    ser.open()
    if not handshake_dtr:
        ser.dtr = DTR_IDLE
    if lock and os.name == "posix":
        try:
            enable_tty_exclusive(ser)
        except OSError as exc:
            try:
                ser.close()
            except Exception:
                pass
            raise serial.SerialException(
                f"could not exclusively lock port {port}: {exc}"
            ) from exc
    return ser


def open_for_io(port, read_timeout, **kwargs):
    """Open a port that may write. write_timeout is always set.

    Scan, identify, ping, power_off, and the terminal use this. Without
    write_timeout, rtscts makes ser.write wait forever while CTS is low.
    The cap is the read timeout when that is shorter than the floor
    (power_off), otherwise a small constant. Availability probes do not
    write and do not come through here.
    """
    kwargs = dict(kwargs)
    kwargs.pop("timeout", None)
    kwargs.pop("write_timeout", None)
    kwargs["timeout"] = read_timeout
    kwargs["write_timeout"] = probe_write_timeout(read_timeout)
    return open_serial_idle_dtr(port, **kwargs)


def _linux_flock_busy(fd):
    """True when a non-blocking exclusive flock fails. Lock is not kept."""
    import fcntl

    return probe_flock_busy(
        fd,
        flock=fcntl.flock,
        lock_ex_nb=fcntl.LOCK_EX | fcntl.LOCK_NB,
        lock_un=fcntl.LOCK_UN,
    )

# Page-3 look (cleaned Serial Port Application UI)
UI_BG = "#FFFFFF"  # window / content white
UI_PANEL = "#FFFFFF"
UI_BOTTOM = "#FFFFFF"
UI_HEADER = "#D6E8F8"  # light blue section bars/boxes
UI_BTN_GRAY = "#C0C0C0"
UI_ORANGE = "#FF8C00"
UI_FG = "#1a1a1a"
UI_GREEN = "#90EE90"
UI_DISABLED = "#808080"
UI_ROW_SELECTED = "#FFFF00"
UI_CURRENT_SETTINGS = "#FFF2CC"

PARITY_TO_UI = {"N": "None", "E": "Even", "O": "Odd", "M": "Mark", "S": "Space"}
UI_TO_PARITY = {label: code for code, label in PARITY_TO_UI.items()}
UI_PAD = 8
UI_GAP = 8
UI_GROUP_GAP = 16
UI_CONTROL_H = 24
UI_BTN_W = 96
UI_TITLE_H = 28
UI_ORANGE_BORDER = 3
UI_OUTLINE = "#A0A0A0"
UI_TREE_ROWS = 6
UI_TREE_MIN_ROWS = 2
UI_TREE_CELL_PAD = 2
UI_TREE_PORT_SAMPLE = "COM 99"
# Port # sized for displayed `COM 99` plus the 2px cell padding. Saved
# width goes to Serial Driver / Connected Device (stretch). The Port
# dropdown still uses LONGEST_PORT_SAMPLE (with the display space).
UI_TREE_COL_WIDTHS = {
    "Status": 80,
    "Port #": 72,
    "ID/Baud": 110,
}
APP_DIR = app_dir()
DATA_DIR = Path(APP_DIR) / "data"
DEVICES_JSON = str(DATA_DIR / "devices.json")
SERIAL_PORTS_JSON = str(DATA_DIR / "serial_ports.json")
DEVICES_INFO_JSON = str(DATA_DIR / "devices_info.json")
LONGEST_PORT_SAMPLE = "/tmp/serialdemo/ttyUSB0"
BAUD_COMBO_SAMPLE = "1,000,000"
BAUD_COMBO_CHARS = 9
BAUD_COMBO_WIDTH_SCALE = 1.5
# Arrow glyph size for 24px controls (1px wrap outline leaves ~22px inside).
PICKER_COMBOBOX_ARROWSIZE = UI_CONTROL_H // 2
# White arrow chrome so clam/default 3-D edges do not draw an inner box.
# The wrap Frame is the only 1px #A0A0A0 outline (same as Settings / status).
PICKER_COMBOBOX_STYLE = {
    "relief": "flat",
    "borderwidth": 0,
    "lightcolor": "#FFFFFF",
    "darkcolor": "#FFFFFF",
    "bordercolor": "#FFFFFF",
    "focuscolor": "#FFFFFF",
    "background": "#FFFFFF",
    "arrowsize": PICKER_COMBOBOX_ARROWSIZE,
}
# Theme-neutral parts (cloned from clam/default). Do not use the current
# theme's Combobox.downarrow / Combobox.field — on Windows vista those are
# a boxed drop button and a bordered field, which double the wrap outline.
PICKER_COMBOBOX_LAYOUT = [
    (
        "Picker.Combobox.field",
        {
            "sticky": "nswe",
            "children": [
                (
                    "Picker.Combobox.downarrow",
                    {"side": "right", "sticky": "ns"},
                ),
                (
                    "Picker.Combobox.padding",
                    {
                        "sticky": "nswe",
                        "children": [
                            ("Picker.Combobox.textarea", {"sticky": "nswe"}),
                        ],
                    },
                ),
            ],
        },
    )
]
_PICKER_COMBOBOX_CLONE_THEMES = ("clam", "default")
_PICKER_COMBOBOX_ELEMENTS = (
    ("Picker.Combobox.downarrow", "Combobox.downarrow"),
    ("Picker.Combobox.field", "Combobox.field"),
    ("Picker.Combobox.padding", "Combobox.padding"),
    ("Picker.Combobox.textarea", "Combobox.textarea"),
)


def picker_combobox_layout_element_names(layout=None):
    """Flatten a ttk style.layout() tree to element names (exact, not substrings)."""
    if layout is None:
        layout = PICKER_COMBOBOX_LAYOUT
    names = []
    for spec in layout:
        name = spec[0]
        opts = spec[1] if len(spec) > 1 else {}
        names.append(name)
        children = (opts or {}).get("children") or ()
        names.extend(picker_combobox_layout_element_names(children))
    return names


def _clone_ttk_element(style, dest_name, source_name, themes=_PICKER_COMBOBOX_CLONE_THEMES):
    """Copy a clam/default element into the current theme under dest_name."""
    for theme in themes:
        try:
            style.element_create(dest_name, "from", theme, source_name)
            return True
        except tk.TclError as err:
            if "duplicate" in str(err).lower():
                return True
    return False


def configure_borderless_popup(win, master):
    """Remove the OS title bar without flashing a decorated frame.

    Withdraw first, then configure, then the caller deiconifies. On Windows,
    overrideredirect after the window is already mapped paints the title bar
    for a frame. Transient makes the popup owned by the main window so it
    does not get its own taskbar button.

    X11 ignores ``-topmost`` once a window is override-redirect, so topmost
    is applied before overrideredirect there. Windows applies HWND_TOPMOST
    after the popup is shown (see ``_present_borderless_popup``).
    """
    win.withdraw()
    try:
        win.transient(master)
    except tk.TclError:
        pass
    if sys.platform != "win32":
        try:
            win.attributes("-topmost", True)
        except tk.TclError:
            pass
    win.overrideredirect(True)
    _windows_popup_owner(win, master)


def _windows_popup_owner(win, master):
    """Owned tool window so a borderless popup has no taskbar button.

    ``transient()`` is the portable owner hint. Override-redirect on Windows
    can still leave ``WS_EX_APPWINDOW``, which creates a taskbar button.
    Clearing that bit and setting ``WS_EX_TOOLWINDOW`` while the popup is
    withdrawn avoids it. No-op off Windows.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
    except ImportError:
        return
    try:
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        GWLP_HWNDPARENT = -8
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_APPWINDOW = 0x00040000
        hwnd = user32.GetParent(int(win.winfo_id())) or int(win.winfo_id())
        owner = user32.GetParent(int(master.winfo_id())) or int(master.winfo_id())
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            get_long = user32.GetWindowLongPtrW
            set_long = user32.SetWindowLongPtrW
        else:
            get_long = user32.GetWindowLongW
            set_long = user32.SetWindowLongW
        get_long.restype = ctypes.c_void_p
        get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
        set_long.restype = ctypes.c_void_p
        set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        if owner:
            set_long(hwnd, GWLP_HWNDPARENT, owner)
        style = int(get_long(hwnd, GWL_EXSTYLE) or 0)
        style = (style & ~WS_EX_APPWINDOW) | WS_EX_TOOLWINDOW
        set_long(hwnd, GWL_EXSTYLE, style)
    except (AttributeError, OSError, tk.TclError, TypeError, ValueError):
        return


def popup_screen_origin(master_x, master_y, master_w, master_h, win_w, win_h):
    """Top-left screen origin that centers win over master."""
    width = win_w if win_w > 1 else 0
    height = win_h if win_h > 1 else 0
    return (
        int(master_x) + max(0, (int(master_w) - int(width)) // 2),
        int(master_y) + max(0, (int(master_h) - int(height)) // 2),
    )


def _center_over_master(win, master):
    """Place a popup over master. Prefer mapped size; fall back to reqwidth."""
    if win is None or master is None:
        return
    try:
        if not win.winfo_exists() or not master.winfo_exists():
            return
        win.update_idletasks()
        width = win.winfo_width()
        height = win.winfo_height()
        if width <= 1:
            width = win.winfo_reqwidth()
        if height <= 1:
            height = win.winfo_reqheight()
        px, py = popup_screen_origin(
            master.winfo_rootx(),
            master.winfo_rooty(),
            master.winfo_width(),
            master.winfo_height(),
            width,
            height,
        )
        left, top, sw, sh = screen_rect_for_point(
            master,
            master.winfo_rootx() + max(master.winfo_width(), 1) // 2,
            master.winfo_rooty() + max(master.winfo_height(), 1) // 2,
        )
        px, py = clamp_tooltip_origin(
            px, py, width, height, sw, sh, origin_x=left, origin_y=top
        )
        win.geometry(f"+{px}+{py}")
    except tk.TclError:
        return


def _present_borderless_popup(win, master=None):
    """Map a withdrawn borderless popup, keep it above, and give it focus.

    Overrideredirect windows on Windows often ignore geometry and the first
    focus call until they are mapped, so position and focus are applied again
    after ``<Map>``.
    """
    win.deiconify()
    win.lift()
    try:
        win.attributes("-topmost", True)
    except tk.TclError:
        pass
    if master is not None:
        _center_over_master(win, master)

    def _after_map():
        if not win.winfo_exists():
            return
        try:
            if not int(win.winfo_viewable() or 0):
                win.after(20, _after_map)
                return
            if master is not None:
                _center_over_master(win, master)
            win.lift()
            try:
                win.grab_set()
            except tk.TclError:
                pass
            win.focus_force()
            win.focus_set()
        except tk.TclError:
            return

    try:
        win.grab_set()
    except tk.TclError:
        pass
    _after_map()
    win.after_idle(_after_map)
    win.bind("<Map>", lambda _event: win.after_idle(_after_map), add="+")


def _bind_popup_keys(win, on_return, on_escape):
    """Enter runs on_return, Esc runs on_escape, including when a child is focused.

    The custom bindtag is first so a class binding cannot swallow the key.
    The same scripts are also bound on the toplevel (``win.bind``) so the
    sequences are visible on the popup itself.
    """
    tag = f"PopupKeys{id(win)}"

    def _return(_event=None):
        on_return()
        return "break"

    def _escape(_event=None):
        on_escape()
        return "break"

    win.bind_class(tag, "<Return>", _return)
    win.bind_class(tag, "<KP_Enter>", _return)
    win.bind_class(tag, "<Escape>", _escape)

    def _tag(widget):
        try:
            tags = widget.bindtags()
        except tk.TclError:
            return
        if tag not in tags:
            widget.bindtags((tag,) + tags)
        for child in widget.winfo_children():
            _tag(child)

    _tag(win)
    win.bind("<Return>", _return)
    win.bind("<KP_Enter>", _return)
    win.bind("<Escape>", _escape)
    return tag


def configure_picker_combobox_style(style, font=None):
    """Picker.TCombobox: cloned flat arrow + borderless field; wrap is the outline."""
    for dest_name, source_name in _PICKER_COMBOBOX_ELEMENTS:
        _clone_ttk_element(style, dest_name, source_name)
    kwargs = {
        "font": font,
        "fieldbackground": "#FFFFFF",
        "foreground": UI_FG,
        "padding": 1,
        **PICKER_COMBOBOX_STYLE,
    }
    if font is None:
        kwargs.pop("font", None)
    try:
        style.configure("Picker.TCombobox", **kwargs)
    except tk.TclError:
        try:
            style.configure("Picker.TCombobox", **PICKER_COMBOBOX_STYLE)
        except tk.TclError:
            pass
    try:
        style.layout("Picker.TCombobox", PICKER_COMBOBOX_LAYOUT)
    except tk.TclError:
        pass
    style.map(
        "Picker.TCombobox",
        foreground=[("disabled", UI_DISABLED)],
        fieldbackground=[("disabled", "#F0F0F0"), ("readonly", "#FFFFFF")],
        arrowcolor=[("disabled", UI_DISABLED)],
    )
    try:
        style.map(
            "Picker.TCombobox",
            lightcolor=[("focus", "#FFFFFF"), ("!focus", "#FFFFFF")],
            darkcolor=[("focus", "#FFFFFF"), ("!focus", "#FFFFFF")],
            bordercolor=[("focus", "#FFFFFF"), ("!focus", "#FFFFFF")],
            background=[
                ("disabled", "#F0F0F0"),
                ("readonly", "#FFFFFF"),
                ("!disabled", "#FFFFFF"),
            ],
        )
    except tk.TclError:
        pass


UI_FONT_CANDIDATES = ("Segoe UI", "Noto Sans", "DejaVu Sans", "Arial")
UI_FONT_SIZE = 9


class SerialPortApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"Serial Port Application v{APP_VERSION}")
        self.root.configure(bg=UI_BG)
        self.root.protocol("WM_DELETE_WINDOW", self._on_exit)

        # --- state ---
        self.known_ports = set()
        self.port_data = []  # (status, port, vendor_id, device_name, description, baud)
        self._port_scan_lock = threading.Lock()
        self._port_scan_running = False
        self._device_scan_lock = threading.Lock()
        self._device_scan_running = False
        self._device_scan_after_port = False
        self._startup_device_scan_pending = False
        self._pending_priority_ports = []
        self._device_scan_enabled = False
        self._device_scan_stop_after_current = False
        self._open_wait_pending = False
        self._open_wait_port = None
        self._open_wait_after_id = None
        self._port_scan_full = False
        self._last_status_recheck_ms = None
        self._auto_port_after_id = None
        self._auto_device_after_id = None
        self._settings_dialog = None
        self._device_align_after = None
        self._syncing_device_combo = False
        self._log_lock = threading.Lock()
        self._open_serial = None
        self._held_port = None
        self._suppress_device_apply = False
        self._suppress_auto_toggle = False
        self._device_entries = []
        self._identified_device_by_port = {}
        self._port_bottom_status_by_port = {}
        self._suppress_port_status_event = False
        self._devices_load_error = None
        self._serial_ports_error = None
        self._devices_info_error = None
        self._identify_fail_count = 0
        self._identify_fail_key = None
        self._selected_device_key = None
        self._matched_port_hardware = None
        self._matched_device_attributes = None
        self._matched_device_column = ""
        self._ports_opened = set()
        self._automated_scanning = False
        self._automated_identifying = None
        self._automated_scanning_port = None
        self._start_focus_done = False
        self._manual_port_by_label = {}
        self._manual_port_hover = ""
        self._collapsing_port_field = False

        self._load_data_files()
        self._rebuild_device_entries()
        self._selected_device_key = device_identity_key(
            self._device_entries[0][1] if self._device_entries else None
        )

        set_windows_app_user_model_id()
        self._icon_photos = []
        self._apply_window_icon(self.root, default=True)
        self._init_fonts()
        style = ttk.Style()
        style.configure(
            "Treeview",
            font=self._font_control,
            rowheight=UI_CONTROL_H,
            borderwidth=0,
            relief=tk.FLAT,
            padding=UI_TREE_CELL_PAD,
            background="#FFFFFF",
            fieldbackground="#FFFFFF",
            foreground=UI_FG,
        )
        style.configure(
            "Treeview.Heading", font=self._font_label, foreground="#000000"
        )
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        configure_picker_combobox_style(style, font=self._font_control)
        style.map(
            "Treeview",
            background=[("selected", UI_ROW_SELECTED)],
            foreground=[("selected", "#000000")],
        )

        self.show_in_use_var = tk.BooleanVar(value=False)
        self.auto_port_scan_var = tk.BooleanVar(value=True)
        self.device_scan_var = tk.BooleanVar(value=False)
        self._tooltip_widgets = {}

        self._build_ui()
        self.root.update_idletasks()
        self._size_settings_summary()
        self._size_status_fields()
        self.root.update_idletasks()
        self._apply_window_size_policy()
        self._schedule_start_focus()
        self.root.after(100, self.start_initial_scan)

    # ------------------------------------------------------------------ UI
    def _apply_window_icon(self, win, default=False):
        """Replace the Tk feather with the DE-9 serial-port icon."""
        photos = getattr(self, "_icon_photos", None) or None
        loaded = apply_window_icon(win, photos=photos, default=default)
        self._icon_photos = loaded

    def _init_fonts(self):
        """Segoe UI on Windows; a close sans-serif if that face is missing."""
        try:
            available = set(tkfont.families())
        except tk.TclError:
            available = set()
        family = next(
            (name for name in UI_FONT_CANDIDATES if name in available),
            "TkDefaultFont",
        )
        self._font_family = family
        self._font_control = (family, UI_FONT_SIZE)
        self._font_label = (family, UI_FONT_SIZE, "bold")
        self._font_title = (family, UI_FONT_SIZE, "bold")
        self._font_button = (family, UI_FONT_SIZE, "bold")
        self._font_body = self._font_control
        self._control_font = tkfont.Font(family=family, size=UI_FONT_SIZE)
        self._label_font = tkfont.Font(family=family, size=UI_FONT_SIZE, weight="bold")

    def _outline_box(self, parent, bg="#FFFFFF", height=None, width=None):
        box = tk.Frame(
            parent,
            bg=bg,
            highlightbackground=UI_OUTLINE,
            highlightthickness=1,
            highlightcolor=UI_OUTLINE,
            bd=0,
            relief=tk.FLAT,
        )
        if height is not None:
            box.configure(height=height)
        if width is not None:
            box.configure(width=width)
        return box

    def _blue_box(self, parent, padx=UI_PAD, pady=UI_PAD):
        return tk.Frame(
            parent,
            bg=UI_HEADER,
            padx=padx,
            pady=pady,
            highlightbackground="#000000",
            highlightthickness=1,
            highlightcolor="#000000",
        )

    def _white_box(self, parent):
        return tk.Frame(
            parent,
            bg="#FFFFFF",
            padx=UI_PAD,
            pady=UI_PAD,
            highlightbackground=UI_OUTLINE,
            highlightthickness=1,
            highlightcolor=UI_OUTLINE,
            bd=0,
            relief=tk.FLAT,
        )

    def _field_label(self, parent, text, bg):
        return tk.Label(
            parent,
            text=text,
            bg=bg,
            fg=UI_FG,
            font=self._font_label,
            anchor="w",
            justify="left",
        )

    def _chars_for_text(self, text, extra_px=0):
        avg = max(self._control_font.measure("0"), 1)
        need = self._control_font.measure(str(text)) + extra_px
        return max(4, (need + avg - 1) // avg)

    def _lock_control_size(self, wrap, inner, extra_w=4):
        """Freeze 24px height from the inner widget's character width, then pack."""
        try:
            inner.update_idletasks()
            width = max(int(inner.winfo_reqwidth()) + extra_w, 48)
        except tk.TclError:
            width = 48
        wrap.configure(width=width, height=UI_CONTROL_H)
        wrap.pack_propagate(False)
        return width

    @staticmethod
    def scaled_baud_width_px(base_width, scale=BAUD_COMBO_WIDTH_SCALE):
        try:
            base_width = int(base_width)
        except (TypeError, ValueError):
            base_width = 0
        return max(base_width, int(round(base_width * float(scale))))

    def _resize_outlined_combo(self, wrap, inner, pixel_width):
        """Force wrap to pixel_width and shrink inner char width so text is not clipped."""
        width = max(int(pixel_width), 48)
        wrap.configure(width=width, height=UI_CONTROL_H)
        wrap.pack_propagate(False)
        avg = max(self._widget_font(inner).measure("0"), 1)
        highlight = self._tk_px(wrap.cget("highlightthickness"))
        inner_px = max(avg * 4, width - 2 * highlight - 4)
        inner.configure(width=max(4, inner_px // avg))

    def _trade_port_for_baud_width(self, port_wrap, port_combo, baud_wrap):
        """Widen Baud 1.5x; steal the same pixels from Port so Open stays put."""
        try:
            port_wrap.update_idletasks()
            baud_wrap.update_idletasks()
            old_baud = int(baud_wrap.winfo_reqwidth() or baud_wrap.cget("width") or 0)
            old_port = int(port_wrap.winfo_reqwidth() or port_wrap.cget("width") or 0)
        except tk.TclError:
            return
        if old_baud <= 0 or old_port <= 0:
            return
        new_baud = self.scaled_baud_width_px(old_baud)
        delta = new_baud - old_baud
        new_port = max(48, old_port - delta)
        self._baud_wrap_base_w = old_baud
        self._port_wrap_base_w = old_port
        baud_wrap.configure(width=new_baud, height=UI_CONTROL_H)
        baud_wrap.pack_propagate(False)
        self._resize_outlined_combo(port_wrap, port_combo, new_port)

    def _outlined_combo(self, parent, var, values, width, editable=False, bg="#FFFFFF"):
        wrap = self._outline_box(parent, bg=bg)
        state = "normal" if editable else "readonly"
        combo = ttk.Combobox(
            wrap,
            textvariable=var,
            values=values,
            width=width,
            state=state,
            font=self._font_control,
            style="Picker.TCombobox",
        )
        self._lock_control_size(wrap, combo)
        combo.pack(fill=tk.BOTH, expand=True, padx=2, pady=0)
        return wrap, combo

    def _outlined_entry(self, parent, var, width, readonly=True, bg="#FFFFFF"):
        wrap = self._outline_box(parent, bg=bg)
        entry = tk.Entry(
            wrap,
            textvariable=var,
            width=width,
            font=self._font_control,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            fg=UI_FG,
            disabledforeground=UI_DISABLED,
            readonlybackground=bg,
            background=bg,
        )
        if readonly:
            entry.configure(state="readonly")
        self._lock_control_size(wrap, entry)
        entry.pack(fill=tk.BOTH, expand=True, padx=4, pady=0)
        return wrap, entry

    def _outlined_status_value(self, parent, var, bg="#FFFFFF"):
        """Read-only status box. Width is set in pixels, never in characters."""
        wrap = self._outline_box(parent, bg=bg)
        wrap.configure(height=UI_CONTROL_H)
        wrap.pack_propagate(False)
        label = tk.Label(
            wrap,
            textvariable=var,
            font=self._font_control,
            bg=bg,
            fg=UI_FG,
            anchor="w",
            justify="left",
            padx=4,
            pady=0,
            bd=0,
            highlightthickness=0,
        )
        label.pack(fill=tk.BOTH, expand=True)
        return wrap, label

    def _flat_button(self, parent, text, command=None, width_px=UI_BTN_W):
        wrap = self._outline_box(parent, bg=UI_BTN_GRAY, height=UI_CONTROL_H, width=width_px)
        wrap.pack_propagate(False)
        button = tk.Button(
            wrap,
            text=text,
            command=command,
            bg=UI_BTN_GRAY,
            activebackground="#A8A8A8",
            disabledforeground=UI_DISABLED,
            fg=UI_FG,
            font=self._font_button,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            anchor="center",
            justify="center",
            padx=0,
            pady=0,
        )
        button.pack(fill=tk.BOTH, expand=True)
        return wrap, button

    def _button_column(self, parent, bg, text, command=None, width_px=UI_BTN_W):
        """Label spacer + button so the button lines up with fields below labels."""
        col = tk.Frame(parent, bg=bg)
        self._field_label(col, " ", bg).pack(anchor="w")
        wrap, button = self._flat_button(col, text, command=command, width_px=width_px)
        wrap.pack(anchor="e")
        return col, wrap, button

    def _build_ui(self):
        # 3px orange frame; 8px white padding lives on the inner frame, not the shell.
        shell = tk.Frame(
            self.root, bg=UI_ORANGE, padx=UI_ORANGE_BORDER, pady=UI_ORANGE_BORDER
        )
        shell.pack(fill=tk.BOTH, expand=True)

        main = tk.Frame(shell, bg=UI_BG, padx=UI_PAD, pady=UI_PAD)
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(0, weight=0)
        main.rowconfigure(1, weight=1)
        main.rowconfigure(2, weight=0)
        main.rowconfigure(3, weight=0)
        self._main = main

        title_strip = self._blue_box(main, padx=UI_PAD, pady=0)
        title_strip.configure(height=UI_TITLE_H)
        title_strip.pack_propagate(False)
        title_strip.grid(row=0, column=0, sticky="ew", pady=(0, UI_GAP))
        self._title_strip = title_strip
        tk.Label(
            title_strip,
            text="Port & Device Identification",
            bg=UI_HEADER,
            fg="#000000",
            font=self._font_title,
            anchor="w",
        ).pack(side=tk.LEFT, fill=tk.Y)

        status_box = self._blue_box(main)
        status_box.grid(row=1, column=0, sticky="nsew", pady=(0, UI_GAP))
        self._automated_box = status_box
        self._build_status_tree(status_box)

        settings_box = self._blue_box(main)
        settings_box.grid(row=2, column=0, sticky="ew", pady=(0, UI_GAP))
        self._settings_box = settings_box
        self._build_port_settings_scaffold(settings_box)

        # Match Open/Identify inset: blue pad + white outline + white pad.
        bottom_inset = 1 + UI_PAD + 1 + UI_PAD
        bottom = tk.Frame(main, bg=UI_BOTTOM)
        bottom.grid(row=3, column=0, sticky="ew", padx=bottom_inset)
        self._build_bottom_bar(bottom)
        self._sync_port_selection_ui()
        self._refresh_device_ui(apply_baud=True)
        self._refresh_identified_device_message()
        if self._devices_load_error:
            self._set_message_lines(device_text=self._devices_load_error)
        self._bind_main_tooltips()

    # Attribute on SerialPortApp for each TOOLTIPS key on the main window.
    _MAIN_TOOLTIP_WIDGETS = (
        ("in_use_checkbox", "_in_use_checkbox"),
        ("in_use_button", "_in_use_header_btn"),
        ("scan_ports_checkbox", "_scan_ports_checkbox"),
        ("scan_ports_button", "_scan_ports_button"),
        ("scan_devices_checkbox", "_scan_devices_checkbox"),
        ("scan_devices_button", "_scan_devices_button"),
        ("port_list", "tree"),
        ("port_dropdown", "settings_port_combo"),
        ("baud_dropdown", "settings_baud_combo"),
        ("settings_field", "settings_summary"),
        ("open_button", "open_port_button"),
        ("device_dropdown", "settings_device_combo"),
        ("identify_button", "identify_button"),
        ("port_status", "port_status_entry"),
        ("device_status", "device_status_entry"),
        ("select_button", "select_button"),
        ("exit_button", "exit_button"),
    )
    # Same sentence as the value field, so the "Port:" / "Device:" caption also tips.
    _CAPTION_TOOLTIP_WIDGETS = (
        ("port_status", "_port_status_caption"),
        ("device_status", "_device_status_caption"),
    )

    def _bind_tip(self, key, widget, primary=True):
        if widget is None:
            return None
        tip = bind_tooltip(widget, key)
        if primary:
            self._tooltip_widgets[key] = widget
        return tip

    def _bind_main_tooltips(self):
        for key, attr in self._MAIN_TOOLTIP_WIDGETS:
            self._bind_tip(key, getattr(self, attr))
        for key, attr in self._CAPTION_TOOLTIP_WIDGETS:
            self._bind_tip(key, getattr(self, attr, None), primary=False)
        combo = getattr(self, "settings_port_combo", None)
        tip = getattr(combo, "_tooltip", None) if combo is not None else None
        if tip is not None:
            # Closed field shows the port; hover shows the full driver label.
            tip.text = self._port_combo_tooltip_text

    def _build_status_tree(self, parent):
        """Automated box: title + check-buttons, then column titles and the port list."""
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=0)
        parent.rowconfigure(1, weight=0)
        parent.rowconfigure(2, weight=1, minsize=UI_CONTROL_H * UI_TREE_MIN_ROWS)

        header = tk.Frame(parent, bg=UI_HEADER)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, UI_GAP))
        self._build_status_header(header)

        cols = (
            ("Status", "w", UI_TREE_COL_WIDTHS["Status"]),
            ("Port #", "w", UI_TREE_COL_WIDTHS["Port #"]),
            ("ID/Baud", "w", UI_TREE_COL_WIDTHS["ID/Baud"]),
            ("Serial Driver / Connected Device", "w", 280),
        )
        self._tree_cols = [c[0] for c in cols]

        # Clip so a wide title row scrolls with the list and does not widen the window.
        self._tree_header_clip = tk.Frame(parent, bg=UI_HEADER, height=UI_CONTROL_H)
        self._tree_header_clip.grid(
            row=1,
            column=0,
            columnspan=2,
            sticky="ew",
            pady=(0, UI_TREE_CELL_PAD),
            padx=(1, 0),
        )
        self._tree_header_clip.grid_propagate(False)
        self._tree_header = tk.Frame(self._tree_header_clip, bg=UI_HEADER)
        self._tree_header.place(x=0, y=0, anchor="nw")
        self._tree_header_labels = []
        for i, (name, anchor, _width) in enumerate(cols):
            lbl = tk.Label(
                self._tree_header,
                text=name,
                bg=UI_HEADER,
                fg="#000000",
                font=self._font_label,
                anchor=anchor,
                justify="left",
            )
            lbl.grid(
                row=0,
                column=i,
                sticky="nsew",
                padx=(UI_TREE_CELL_PAD, 0),
            )
            self._tree_header_labels.append(lbl)
        self._tree_header_scroll_pad = tk.Frame(
            self._tree_header_clip, bg=UI_HEADER, width=18
        )
        self._tree_header_scroll_pad.place(relx=1.0, rely=0, anchor="ne", relheight=1)
        self._apply_header_clip_height()
        self._fit_tree_host()

        tree_host = self._outline_box(parent, bg="#FFFFFF")
        tree_host.configure(height=UI_CONTROL_H * UI_TREE_MIN_ROWS)
        # Host spans the old scrollbar column. Keep the scrollbar inside this
        # propagate-false box so Windows' ~50px scrollbar reqheight cannot
        # force another table row at the window minimum. The bar stays packed
        # for 0, 1, and 2 ports; do not hide it when every entry fits.
        tree_host.grid(row=2, column=0, columnspan=2, sticky="nsew")
        tree_host.pack_propagate(False)
        tree_host.grid_propagate(False)
        tree_host.grid_rowconfigure(0, weight=1)
        tree_host.grid_columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            tree_host,
            columns=self._tree_cols,
            show="",  # titles are in blue area above
            height=UI_TREE_MIN_ROWS,
        )
        for name, anchor, width in cols:
            stretch = name not in UI_TREE_COL_WIDTHS
            self.tree.column(
                name,
                width=width,
                minwidth=width if name in UI_TREE_COL_WIDTHS else 40,
                anchor=anchor,
                stretch=stretch,
            )
        scroll = ttk.Scrollbar(tree_host, orient=tk.VERTICAL, command=self.tree.yview)
        self._tree_scrollbar = scroll
        xscroll = ttk.Scrollbar(
            tree_host, orient=tk.HORIZONTAL, command=self.tree.xview
        )
        self._tree_xscrollbar = xscroll
        self._tree_xscroll_needed = False
        self.tree.configure(
            yscrollcommand=self._tree_yscroll,
            xscrollcommand=self._tree_xscroll,
        )
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        # Horizontal bar is gridded only while a column is wider than the list.
        self._tree_host = tree_host

        self._tree_body_font = self._control_font
        self._tree_header_font = self._label_font
        self._tree_identified_font = self._label_font
        self.tree.tag_configure("identified", font=self._tree_identified_font)
        self._fixed_tree_cols = ("Status", "Port #", "ID/Baud")

        self.tree.bind("<Configure>", self._sync_tree_header_widths)
        parent.bind("<Configure>", self._sync_tree_header_widths)
        tree_host.bind("<Configure>", self._sync_tree_visible_rows)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.root.after(50, self._apply_tree_column_widths)
        self.root.after(60, self._sync_tree_header_widths)

    def _text_px(self, text, bold=False):
        font = self._tree_header_font if bold else self._tree_body_font
        return font.measure(str(text))

    def _column_text_width(self, index, name):
        """Pixels for the header plus the widest cell, including the cell pad."""
        widest = self._text_px(name, bold=True)
        tree = getattr(self, "tree", None)
        if tree is None:
            return widest + UI_TREE_CELL_PAD * 2
        try:
            for iid in tree.get_children():
                values = tree.item(iid, "values") or ()
                text = values[index] if index < len(values) else ""
                tags = tree.item(iid, "tags") or ()
                widest = max(widest, self._text_px(text, bold="identified" in tags))
        except tk.TclError:
            pass
        return widest + UI_TREE_CELL_PAD * 2

    def _apply_tree_column_widths(self):
        """Fixed Iris widths, grown when a cell is wider so the list can scroll."""
        if not getattr(self, "tree", None):
            return
        try:
            names = list(self._tree_cols)
            for index, name in enumerate(names):
                fixed = UI_TREE_COL_WIDTHS.get(name)
                text_w = self._column_text_width(index, name)
                if fixed is None:
                    width = max(280, text_w)
                    self.tree.column(
                        name, width=width, minwidth=width, stretch=True
                    )
                else:
                    width = max(int(fixed), text_w)
                    self.tree.column(
                        name, width=width, minwidth=width, stretch=False
                    )
            self._sync_tree_header_widths()
            self._fit_tree_host()
            self._tree_xscroll(*self.tree.xview())
        except tk.TclError:
            pass

    def _tree_row_height(self):
        """One Automated table row, from a live bbox when possible."""
        tree = getattr(self, "tree", None)
        if tree is not None:
            try:
                tree.update_idletasks()
                for iid in tree.get_children():
                    bbox = tree.bbox(iid)
                    if bbox and bbox[3]:
                        return max(1, int(bbox[3]))
            except tk.TclError:
                pass
            try:
                style_h = int(
                    float(str(ttk.Style().lookup("Treeview", "rowheight") or 0))
                )
                if style_h:
                    return style_h
            except (tk.TclError, TypeError, ValueError):
                pass
        return UI_CONTROL_H

    def _tree_yscroll(self, first, last):
        """Drive the list scrollbar and keep it on screen for every port count."""
        scroll = getattr(self, "_tree_scrollbar", None)
        if scroll is None:
            return
        try:
            scroll.set(first, last)
            if not scroll.winfo_ismapped():
                scroll.grid(row=0, column=1, sticky="ns")
        except tk.TclError:
            return

    def _tree_hbar_height(self):
        """Horizontal scrollbar height reserved so two rows stay fully visible."""
        bar = getattr(self, "_tree_xscrollbar", None)
        if bar is not None:
            try:
                bar.update_idletasks()
                height = int(bar.winfo_reqheight() or 0)
                if height > 1:
                    return height
            except tk.TclError:
                pass
        return 16

    def _tree_xscroll(self, first, last):
        """Show the horizontal bar only when a column is wider than the list."""
        if getattr(self, "_in_tree_xscroll", False):
            return
        bar = getattr(self, "_tree_xscrollbar", None)
        if bar is None:
            return
        self._in_tree_xscroll = True
        try:
            bar.set(first, last)
            try:
                start = float(first)
                end = float(last)
            except (TypeError, ValueError):
                return
            needed = start > 0.004 or end < 0.996
            self._tree_xscroll_needed = needed
            mapped = bool(bar.winfo_ismapped())
            if needed and not mapped:
                bar.grid(row=1, column=0, sticky="ew")
            elif mapped and not needed:
                bar.grid_remove()
            self._scroll_tree_header(start)
            if needed != mapped:
                self._sync_tree_visible_rows()
        except tk.TclError:
            return
        finally:
            self._in_tree_xscroll = False

    def _header_row_px(self):
        """Header strip height. Font metrics, not a label that has not been mapped yet."""
        try:
            return max(int(self._label_font.metrics("linespace")) + 6, 18)
        except (tk.TclError, TypeError, ValueError):
            return UI_CONTROL_H

    def _apply_header_clip_height(self):
        clip = getattr(self, "_tree_header_clip", None)
        if clip is None:
            return
        height = self._header_row_px()
        try:
            if int(clip.cget("height") or 0) != height:
                clip.configure(height=height)
        except tk.TclError:
            return

    def _scroll_tree_header(self, first=0.0):
        header = getattr(self, "_tree_header", None)
        tree = getattr(self, "tree", None)
        if header is None or tree is None:
            return
        try:
            total = 0
            for col in self._tree_cols:
                total += int(tree.column(col, "width"))
            offset = int(round(float(first) * max(total, 1)))
            height = self._header_row_px()
            self._apply_header_clip_height()
            header.place(
                x=-offset,
                y=0,
                anchor="nw",
                height=height,
                width=max(total, 1),
            )
            header.lift()
        except (tk.TclError, TypeError, ValueError):
            return

    def _fit_tree_host(self):
        """Keep the list viewport at least UI_TREE_MIN_ROWS. Extra height fills here."""
        host = getattr(self, "_tree_host", None)
        if host is None:
            return
        try:
            min_h = self._one_row_table_height()
            current = int(host.cget("height") or 0)
            if current < min_h:
                host.configure(height=min_h)
            box = getattr(self, "_automated_box", None)
            if box is not None:
                box.rowconfigure(2, minsize=min_h, weight=1)
            self._sync_tree_visible_rows()
            self._tree_yscroll(*self.tree.yview())
        except tk.TclError:
            pass

    def _sync_tree_visible_rows(self, event=None):
        """Treeview row count follows the host height so extra pixels become rows."""
        host = getattr(self, "_tree_host", None)
        tree = getattr(self, "tree", None)
        if host is None or tree is None:
            return
        if event is not None and event.widget is not host:
            return
        try:
            row_h = self._tree_row_height()
            # The host height always reserves the horizontal bar, mapped or not.
            # Counting those pixels as a row made Windows show 3 rows at the minimum.
            inner = max(
                row_h,
                int(host.winfo_height())
                - self._tree_host_outline_px()
                - self._tree_hbar_height(),
            )
            rows = max(UI_TREE_MIN_ROWS, inner // row_h)
            if int(str(tree.cget("height") or 0)) != rows:
                tree.configure(height=rows)
        except (tk.TclError, TypeError, ValueError):
            pass

    def _tree_host_outline_px(self):
        host = getattr(self, "_tree_host", None)
        if host is None:
            return 2
        try:
            return 2 * self._tk_px(host.cget("highlightthickness"))
        except (tk.TclError, TypeError, ValueError, AttributeError):
            return 2

    def _one_row_table_height(self):
        """Two Automated rows, the outline, and the horizontal scrollbar slot."""
        return (
            self._tree_row_height() * UI_TREE_MIN_ROWS
            + self._tree_host_outline_px()
            + self._tree_hbar_height()
        )

    def _window_min_height(self):
        """Full window height when the Automated table shows UI_TREE_MIN_ROWS."""
        root = getattr(self, "root", None)
        host = getattr(self, "_tree_host", None)
        if root is None:
            return UI_CONTROL_H
        try:
            root.update_idletasks()
            one = self._one_row_table_height()
            if host is None:
                return max(one, int(root.winfo_reqheight()))
            win_h = int(root.winfo_height() or 0)
            host_h = int(host.winfo_height() or 0)
            if win_h > 1 and host_h > 0:
                return max(one, win_h - host_h + one)
            req_h = int(root.winfo_reqheight())
            host_req = int(host.winfo_reqheight() or host.cget("height") or 0)
            extra = max(0, host_req - one)
            return max(one, req_h - extra)
        except (tk.TclError, TypeError, ValueError):
            return UI_CONTROL_H

    def _window_default_height(self):
        row_h = self._tree_row_height()
        extra_rows = max(0, UI_TREE_ROWS - UI_TREE_MIN_ROWS)
        return self._window_min_height() + extra_rows * row_h

    def _apply_window_size_policy(self):
        """Default 6 table rows; minimum 2; no max; extra height goes to the table."""
        root = getattr(self, "root", None)
        if root is None:
            return
        try:
            root.update_idletasks()
            req_w = int(root.winfo_reqwidth())
            min_w, _min_h = root.minsize()
            width = max(int(min_w or 0), req_w)
            min_h = self._window_min_height()
            default_h = self._window_default_height()
            root.minsize(width, min_h)
            root.resizable(True, True)
            root.geometry(f"{width}x{default_h}")
            self._restore_window_placement()
        except (tk.TclError, TypeError, ValueError, AttributeError):
            return

    def _fit_fixed_tree_columns(self):
        self._apply_tree_column_widths()

    def _sync_tree_header_widths(self, event=None):
        """Keep blue-area titles pixel-aligned with Treeview columns + scrollbar."""
        if not getattr(self, "_tree_header_labels", None):
            return
        if getattr(self, "_syncing_header", False):
            return
        self._syncing_header = True
        try:
            total = 0
            for i, col in enumerate(self._tree_cols):
                w = int(self.tree.column(col, "width"))
                total += w
                self._tree_header.columnconfigure(i, minsize=w, weight=0)
            sw = self._tree_scrollbar.winfo_width()
            if sw < 2:
                sw = 18
            self._tree_header_scroll_pad.configure(width=sw)
            self._tree_header_scroll_pad.lift()
            first, _last = self.tree.xview()
            self._scroll_tree_header(first)
        except tk.TclError:
            pass
        finally:
            self._syncing_header = False

    def _build_check_button(
        self,
        parent,
        label,
        var,
        on_toggle,
        on_button,
        bg=None,
        padx=(0, 0),
        size_label=None,
    ):
        """Checkbox on the button's left edge; label fully to the right of it."""
        cell_bg = bg if bg is not None else UI_PANEL
        cell = tk.Frame(parent, bg=cell_bg)
        cell.pack(side=tk.LEFT, padx=padx)
        btn_font = self._label_font
        avg_char = max(btn_font.measure("0"), 1)
        gap_px = btn_font.measure(" ")
        wrap = self._outline_box(cell, bg=UI_BTN_GRAY)
        cb = tk.Checkbutton(
            wrap,
            variable=var,
            command=on_toggle,
            bg=UI_BTN_GRAY,
            activebackground=UI_BTN_GRAY,
            selectcolor=UI_BOTTOM,
            highlightthickness=0,
            bd=0,
            padx=0,
            pady=0,
        )
        try:
            cb.update_idletasks()
            checkbox_px = max(int(cb.winfo_reqwidth()), 1)
        except tk.TclError:
            checkbox_px = 16
        measure_text = size_label if size_label is not None else label
        width_chars = check_button_char_width(
            btn_font.measure(measure_text),
            checkbox_px,
            gap_px,
            avg_char,
        )
        # A few pixels less slack than before, so the header buttons sit
        # slightly narrower without clipping the label.
        inner_w = max(
            width_chars * avg_char + 2,
            checkbox_px + btn_font.measure(measure_text) + 10,
        )
        btn = tk.Button(
            wrap,
            text=label,
            command=on_button,
            font=self._font_button,
            bg=UI_BTN_GRAY,
            activebackground="#A8A8A8",
            disabledforeground=UI_DISABLED,
            fg=UI_FG,
            anchor="e",
            justify="right",
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            padx=4,
            pady=0,
        )
        wrap.configure(width=inner_w, height=UI_CONTROL_H)
        wrap.pack_propagate(False)
        wrap.pack()
        btn.pack(fill=tk.BOTH, expand=True)
        if not hasattr(self, "_header_check_wraps"):
            self._header_check_wraps = []
        self._header_check_wraps.append(wrap)

        def _place_checkbox():
            try:
                wrap.update_idletasks()
                btn.update_idletasks()
                # The indicator sits about 2px below the button text when the
                # widget is centered. Shift it up so the box lines up.
                y = (int(btn.winfo_height()) - int(cb.winfo_reqheight())) // 2 - 2
            except tk.TclError:
                y = 0
            cb.place(in_=btn, x=4, y=y, anchor="nw")
            # Created before the Button, so lift it or Tk draws it underneath.
            cb.lift(btn)

        _place_checkbox()
        self.root.after(1, _place_checkbox)
        return btn, cb

    def _build_status_header(self, parent):
        """Automated title left; checkbox-on-button controls right-aligned, 16px apart."""
        self._automated_title = tk.Label(
            parent,
            text=self._automated_label_text(),
            bg=UI_HEADER,
            fg="#000000",
            font=self._font_title,
            anchor="w",
        )
        self._automated_title.pack(side=tk.LEFT, fill=tk.Y)

        trio = tk.Frame(parent, bg=UI_HEADER)
        # Align with Open/Identify: white-box outline + inner pad.
        trio.pack(side=tk.RIGHT, padx=(0, 1 + UI_PAD))
        self._in_use_header_btn, self._in_use_checkbox = self._build_check_button(
            trio,
            in_use_button_text(0),
            self.show_in_use_var,
            self.toggle_ports_in_use,
            self.on_in_use_button,
            bg=UI_HEADER,
            padx=(0, UI_GROUP_GAP),
            size_label=in_use_button_size_text(),
        )
        self._in_use_header_wrap = self._in_use_header_btn.master
        self._scan_ports_button, self._scan_ports_checkbox = self._build_check_button(
            trio,
            "Scan Ports",
            self.auto_port_scan_var,
            self.toggle_auto_port_scan,
            self.on_scan_ports_button,
            bg=UI_HEADER,
            padx=(0, UI_GROUP_GAP),
        )
        self._scan_devices_button, self._scan_devices_checkbox = self._build_check_button(
            trio,
            "Scan Devices",
            self.device_scan_var,
            self.toggle_device_scan,
            self.on_scan_devices_button,
            bg=UI_HEADER,
            padx=(0, 0),
        )
        try:
            self._scan_devices_checkbox.configure(takefocus=1)
        except tk.TclError:
            pass

    def _build_port_settings_scaffold(self, parent):
        """Manually box: white Port row, white Device row. No Status field."""
        tk.Label(
            parent,
            text="Manually",
            bg=UI_HEADER,
            fg="#000000",
            font=self._font_title,
            anchor="w",
        ).pack(anchor="w", pady=(0, UI_GAP))

        self.settings_port_var = tk.StringVar(value="")
        self.settings_baud_var = tk.StringVar(value=format_baud_label(115200))
        self.settings_device_var = tk.StringVar(value="")
        self.settings_summary_var = tk.StringVar(value="")
        self.settings_parity_var = tk.StringVar(value=DEFAULT_PARITY)
        self.settings_data_var = tk.StringVar(value="8")
        self.settings_stop_var = tk.StringVar(value="1")
        self.settings_flow_var = tk.StringVar(value="None")
        self.settings_summary_var.set(self._format_settings_summary())

        white = "#FFFFFF"
        box1 = self._white_box(parent)
        box1.pack(fill=tk.X)
        box1.columnconfigure(0, weight=1)

        port_col = tk.Frame(box1, bg=white)
        port_col.grid(row=0, column=0, sticky="nsew")
        self._field_label(port_col, "Port", white).pack(anchor="w")
        port_width = self._chars_for_text(
            format_port_display(LONGEST_PORT_SAMPLE), extra_px=18
        )
        port_wrap, self.settings_port_combo = self._outlined_combo(
            port_col,
            self.settings_port_var,
            [],
            port_width,
            editable=True,
        )
        port_wrap.pack(fill=tk.X)
        self._port_combo_wrap = port_wrap
        try:
            self.settings_port_combo.configure(postcommand=self._widen_port_popdown)
        except tk.TclError:
            pass
        self.settings_port_combo.bind(
            "<<ComboboxSelected>>", lambda _e: self._on_settings_port_var_write()
        )
        self.settings_port_var.trace_add(
            "write", lambda *_a: self._on_settings_port_var_write()
        )

        baud_col = tk.Frame(box1, bg=white)
        baud_col.grid(row=0, column=1, sticky="nw", padx=(UI_GROUP_GAP, 0))
        self._field_label(baud_col, "Baud", white).pack(anchor="w")
        baud_width = max(
            BAUD_COMBO_CHARS,
            self._chars_for_text(BAUD_COMBO_SAMPLE, extra_px=18),
        )
        baud_wrap, self.settings_baud_combo = self._outlined_combo(
            baud_col,
            self.settings_baud_var,
            self._baud_labels_for_device(None),
            baud_width,
            editable=True,
        )
        baud_wrap.pack(anchor="w")
        self._baud_combo_wrap = baud_wrap
        self._trade_port_for_baud_width(port_wrap, self.settings_port_combo, baud_wrap)
        self.settings_baud_combo.bind(
            "<<ComboboxSelected>>", lambda _e: self._on_baud_selected()
        )

        settings_col = tk.Frame(box1, bg=white)
        settings_col.grid(row=0, column=2, sticky="nw", padx=(UI_GROUP_GAP, 0))
        self._field_label(settings_col, "Settings", white).pack(anchor="w")
        settings_width = self._settings_field_chars()
        settings_wrap, self.settings_summary = self._outlined_entry(
            settings_col, self.settings_summary_var, settings_width
        )
        settings_wrap.pack(anchor="w")
        self.settings_summary.bind("<Button-1>", self._on_settings_field_click)
        # KeyPress covers Enter, numpad Enter, and Space, including Windows
        # where a synthetic <KP_Enter> is not the same sequence as KeyPress.
        self.settings_summary.bind("<KeyPress>", self._on_settings_field_key)
        for sequence in ("<Return>", "<KP_Enter>", "<space>"):
            self.settings_summary.bind(sequence, self._on_settings_field_key)
        self._trace_select_inputs()

        open_col, self._open_wrap, self.open_port_button = self._button_column(
            box1, white, "Open", command=self._on_open_port
        )
        open_col.grid(row=0, column=3, sticky="ne", padx=(UI_GROUP_GAP, 0))
        self.open_port_button.configure(state=tk.DISABLED)

        box2 = self._white_box(parent)
        box2.pack(fill=tk.X, pady=(UI_GAP, 0))
        box2.columnconfigure(0, weight=1)

        device_col = tk.Frame(box2, bg=white)
        device_col.grid(row=0, column=0, sticky="nsew")
        self._field_label(device_col, "Device", white).pack(anchor="w")
        device_names = [entry[0] for entry in self._device_entries]
        if not device_names:
            device_names = ["(no devices)"]
        self.settings_device_var.set(device_names[0])
        device_wrap, self.settings_device_combo = self._outlined_combo(
            device_col,
            self.settings_device_var,
            device_names,
            1,
            editable=False,
        )
        device_wrap.pack(fill=tk.X)
        self.settings_device_combo.bind(
            "<<ComboboxSelected>>",
            lambda _e: self._apply_selected_device_preferences(mode=MODE_MANUAL),
        )
        self._device_combo_host = device_wrap

        identify_col, self._identify_wrap, self.identify_button = self._button_column(
            box2, white, "Identify", command=self._on_connection_scan_device
        )
        identify_col.grid(row=0, column=1, sticky="ne", padx=(UI_GROUP_GAP, 0))
        self.identify_button.configure(state=tk.DISABLED)
        self.scan_device_button = self.identify_button

    @staticmethod
    def _format_settings_text(data, stop, parity, flow):
        return format_settings_words(data, stop, parity, flow)

    def _format_settings_summary(self):
        return self._format_settings_text(
            self.settings_data_var.get(),
            self.settings_stop_var.get(),
            self.settings_parity_var.get(),
            self.settings_flow_var.get(),
        )

    def _on_baud_selected(self):
        self._mark_port_status_unknown()

    def _char_width_for_text(self, text, font, extra_px=None):
        """Tk width= chars so `text` plus padding still fits."""
        if extra_px is None:
            extra_px = 2 * UI_PAD
        avg = max(font.measure("0"), 1)
        need = font.measure(str(text)) + extra_px
        return max(4, (need + avg - 1) // avg)

    def _settings_field_chars(self):
        """Char width for `8 - Space - 1 - xON/xOFF`. Spaces measure thin, so also use len()."""
        longest = longest_settings_text()
        return max(len(longest), self._chars_for_text(longest, extra_px=8))

    def _size_settings_summary(self):
        field = getattr(self, "settings_summary", None)
        if field is None:
            return
        field.configure(width=self._settings_field_chars())
        self._lock_control_size(field.master, field)

    def _widget_font(self, widget):
        """Font the widget is actually drawing (Segoe UI or the Linux fallback)."""
        spec = None
        try:
            spec = widget.cget("font")
        except (tk.TclError, TypeError, AttributeError):
            spec = None
        if spec:
            try:
                return tkfont.nametofont(spec)
            except (tk.TclError, TypeError, ValueError):
                pass
            try:
                return tkfont.Font(font=spec)
            except (tk.TclError, TypeError, ValueError):
                pass
        return self._control_font

    def _tk_px(self, value):
        if value is None or value == "":
            return 0
        if isinstance(value, (tuple, list)):
            value = value[0] if value else 0
        text = str(value).split()[0]
        try:
            return int(float(text))
        except (TypeError, ValueError):
            return 0

    def _status_label_reqwidth(self, widget, samples):
        """Natural width of a temp Label using the widget's resolved font."""
        font = self._widget_font(widget)
        padx = 4
        pady = 0
        bd = 0
        highlight = 0
        try:
            padx = self._tk_px(widget.cget("padx"))
            pady = self._tk_px(widget.cget("pady"))
            bd = self._tk_px(widget.cget("bd"))
            highlight = self._tk_px(widget.cget("highlightthickness"))
        except (tk.TclError, TypeError, AttributeError):
            pass
        probe = tk.Label(
            self.root,
            font=font,
            padx=padx,
            pady=pady,
            bd=bd,
            highlightthickness=highlight,
            anchor="w",
            justify="left",
        )
        widest = 0
        try:
            for sample in samples:
                probe.configure(text=str(sample))
                probe.update_idletasks()
                widest = max(widest, int(probe.winfo_reqwidth()))
        finally:
            probe.destroy()
        return widest

    def _size_outlined_status_value(self, widget, samples):
        """Fit status samples from a temp Label's winfo_reqwidth, plus outline.

        The configured width is the minimum. Stretching Device Status may grow
        the wrap with leftover space; it must never shrink below this.
        """
        if widget is None:
            return 0
        wrap = getattr(widget, "master", None)
        if wrap is None:
            return 0
        if isinstance(samples, str):
            samples = (samples,)
        highlight = 1
        try:
            highlight = self._tk_px(wrap.cget("highlightthickness"))
        except (tk.TclError, TypeError, AttributeError):
            pass
        try:
            text_w = self._status_label_reqwidth(widget, samples)
            wrap_w = grid_ceil_px(text_w + 2 * highlight, UI_PAD)
        except (tk.TclError, TypeError, ValueError, AttributeError):
            wrap_w = 0
        if wrap_w <= 0:
            return 0
        wrap.configure(width=wrap_w, height=UI_CONTROL_H)
        wrap.pack_propagate(False)
        return wrap_w

    def _pack_padx_total(self, child):
        try:
            info = child.pack_info()
        except tk.TclError:
            return 0
        return self._padx_total(info.get("padx", 0))

    def _grid_padx_total(self, child):
        try:
            info = child.grid_info()
        except tk.TclError:
            return 0
        return self._padx_total(info.get("padx", 0))

    def _padx_total(self, padx):
        if isinstance(padx, (tuple, list)):
            if len(padx) >= 2:
                return self._tk_px(padx[0]) + self._tk_px(padx[-1])
            return 2 * self._tk_px(padx[0] if padx else 0)
        parts = str(padx).split()
        if len(parts) >= 2:
            return self._tk_px(parts[0]) + self._tk_px(parts[-1])
        return 2 * self._tk_px(parts[0] if padx else 0)

    def _grid_row_min_width(self, master, row=0):
        """Sum of each cell's reqwidth plus its padx (grid minsize must include padx)."""
        total = 0
        try:
            slaves = master.grid_slaves(row=row)
        except tk.TclError:
            return 0
        for child in slaves:
            try:
                total += int(child.winfo_reqwidth()) + self._grid_padx_total(child)
            except (tk.TclError, TypeError, ValueError):
                continue
        return total

    def _grow_bottom_bar_to_status_fields(self):
        """Keep Port/Device Status columns from shrinking below their font-sized min."""
        bar = getattr(self, "_bottom_bar", None)
        if bar is None:
            return 0
        try:
            bar.update_idletasks()
            port_wrap = getattr(self, "_port_status_wrap", None)
            device_wrap = getattr(self, "_device_status_wrap", None)
            if port_wrap is not None:
                bar.columnconfigure(
                    1,
                    minsize=int(port_wrap.winfo_reqwidth())
                    + self._grid_padx_total(port_wrap),
                    weight=0,
                )
            if device_wrap is not None:
                bar.columnconfigure(
                    3,
                    minsize=int(device_wrap.winfo_reqwidth())
                    + self._grid_padx_total(device_wrap),
                    weight=1,
                )
            needed = self._grid_row_min_width(bar, 0)
            if needed:
                bar.configure(width=needed)
            bar.update_idletasks()
            return int(bar.winfo_reqwidth())
        except (tk.TclError, TypeError, ValueError, AttributeError):
            return 0

    def _catalog_identified_labels(self):
        return catalog_identified_labels(
            getattr(self, "device_definitions", None),
            getattr(self, "devices_info", None),
        )

    def _device_status_size_samples(self):
        return device_status_size_samples(*self._catalog_identified_labels())

    def _raise_window_min_for_status_fields(self):
        """If Device Status would clip, grow the window minimum instead."""
        root = getattr(self, "root", None)
        if root is None:
            return
        try:
            root.update_idletasks()
            bar = getattr(self, "_bottom_bar", None)
            bar_w = self._grid_row_min_width(bar, 0) if bar is not None else 0
            # Orange frame + main pad + bottom inset (aligns with Open/Identify).
            bottom_inset = 1 + UI_PAD + 1 + UI_PAD
            chrome = 2 * UI_ORANGE_BORDER + 2 * UI_PAD + 2 * bottom_inset
            needed = bar_w + chrome if bar_w else 0
            req_w = int(root.winfo_reqwidth())
            min_w, _old_min_h = root.minsize()
            width = max(int(min_w or 0), req_w, needed)
            min_h = self._window_min_height()
            root.minsize(width, min_h)
            if int(root.winfo_width() or 0) < width:
                height = max(
                    int(root.winfo_height() or 0),
                    self._window_default_height(),
                    min_h,
                )
                root.geometry(f"{width}x{height}")
        except (tk.TclError, TypeError, ValueError, AttributeError):
            return

    def _size_status_fields(self):
        self._size_outlined_status_value(
            getattr(self, "port_status_entry", None),
            port_status_size_samples(OPEN_WAIT_STATUS),
        )
        self._size_outlined_status_value(
            getattr(self, "device_status_entry", None),
            self._device_status_size_samples(),
        )
        self._grow_bottom_bar_to_status_fields()
        self._raise_window_min_for_status_fields()

    def _settings_field_is_disabled(self):
        field = getattr(self, "settings_summary", None)
        if field is None:
            return True
        try:
            return str(field.cget("state")) == str(tk.DISABLED)
        except tk.TclError:
            return True

    def _on_settings_field_click(self, _event=None):
        if self._settings_field_is_disabled():
            return
        self._open_port_settings_dialog()

    def _on_settings_field_key(self, event=None):
        """Space, Enter, and numpad Enter open Port Settings when 7 has focus."""
        if self._settings_field_is_disabled():
            return "break"
        key = "" if event is None else str(getattr(event, "keysym", "") or "")
        if key not in ("Return", "KP_Enter", "space", "Space"):
            return None
        self._open_port_settings_dialog()
        return "break"

    def _trace_select_inputs(self):
        """Recompute Select when Baud or Settings change, including typed baud."""

        def _on_write(*_args):
            if getattr(self, "_suppress_select_refresh", False):
                return
            self._refresh_select_button()

        for var_name in (
            "settings_baud_var",
            "settings_data_var",
            "settings_stop_var",
            "settings_parity_var",
            "settings_flow_var",
        ):
            var = getattr(self, var_name, None)
            if var is None:
                continue
            try:
                var.trace_add("write", _on_write)
            except (AttributeError, tk.TclError):
                pass

    def _ui_settings_dict(self):
        def read(name, default):
            var = getattr(self, name, None)
            if var is None:
                return default
            try:
                return var.get()
            except (AttributeError, tk.TclError):
                return default

        return {
            "data_bits": read("settings_data_var", "8"),
            "stop_bits": read("settings_stop_var", "1"),
            "parity": read("settings_parity_var", DEFAULT_PARITY),
            "flow_control": read("settings_flow_var", "None"),
        }

    def _ui_baud_text(self):
        var = getattr(self, "settings_baud_var", None)
        if var is None:
            return None
        try:
            return var.get()
        except (AttributeError, tk.TclError):
            return None

    def _item_match_for_port(self, port):
        """(item baud or None, item settings or None) for the selected list row."""
        row = self._port_row(port) if port else None
        item_baud = row[5] if row and len(row) > 5 else None
        device = (getattr(self, "_identified_device_by_port", None) or {}).get(port)
        item_settings = (
            ui_settings_from_device(device, baud=item_baud) if device else None
        )
        return item_baud, item_settings

    def _baud_and_settings_match_item(self, port):
        item_baud, item_settings = self._item_match_for_port(port)
        return item_baud_settings_match(
            self._ui_baud_text(),
            self._ui_settings_dict(),
            item_baud,
            item_settings,
        )

    def _port_was_opened(self, port):
        if not port:
            return False
        if port == getattr(self, "_held_port", None):
            return True
        return port in getattr(self, "_ports_opened", ())

    def _remember_port_opened(self, port):
        if not port:
            return
        opened = getattr(self, "_ports_opened", None)
        if opened is None:
            self._ports_opened = opened = set()
        opened.add(port)

    def _refresh_select_button(self):
        button = getattr(self, "select_button", None)
        if button is None:
            return
        port = None
        try:
            port = self._selected_port()
        except (AttributeError, tk.TclError, TypeError):
            port = None
        has_ports = False
        if hasattr(self, "port_data"):
            try:
                has_ports = not self._automated_table_is_empty()
            except (AttributeError, tk.TclError, TypeError):
                has_ports = bool(self.port_data)
        selected = bool(has_ports and port)
        self._set_button_enabled(
            button,
            selected
            and (
                self._port_was_opened(port)
                or self._baud_and_settings_match_item(port)
            ),
        )

    def _selected_device_for_baud(self):
        var = getattr(self, "settings_device_var", None)
        if var is None:
            return None
        try:
            return self._device_for_label(var.get())
        except (AttributeError, tk.TclError, TypeError):
            return None

    def _snap_baud_to_rates(self, rates, device=None):
        var = getattr(self, "settings_baud_var", None)
        if var is None:
            return
        if device is None:
            device = self._selected_device_for_baud()
        port = None
        try:
            port = self._selected_port()
        except (AttributeError, tk.TclError, TypeError):
            port = None
        item_baud, _settings = self._item_match_for_port(port)
        device_baud = default_baud(device) if device else None
        chosen = choose_displayed_baud(
            self._ui_baud_text(),
            rates,
            item_baud=item_baud,
            device_baud=device_baud,
        )
        shown = self.format_baud(chosen) if chosen is not None else None
        if not shown:
            return
        try:
            if var.get() != shown:
                var.set(shown)
        except (AttributeError, tk.TclError):
            pass

    def _refresh_baud_for_selected_port(self):
        """Fill Baud from the selected port. Snap only when that port changes."""
        port = None
        try:
            port = self._selected_port()
        except (AttributeError, tk.TclError, TypeError):
            port = None
        resolved = port if port and self._port_row(port) else None
        if not hasattr(self, "_baud_source_port"):
            self._baud_source_port = resolved
            snap = False
        else:
            snap = resolved != self._baud_source_port
            self._baud_source_port = resolved
        self._refresh_baud_dropdown(
            self._selected_device_for_baud(),
            apply_default=False,
            snap=snap,
        )

    def _schedule_start_focus(self):
        """Focus widget 3 after the window maps (Windows drops an early focus_set)."""
        self._start_focus_done = False

        def attempt(event=None):
            if getattr(self, "_start_focus_done", False):
                return
            if event is not None and getattr(event, "widget", None) is not getattr(
                self, "root", None
            ):
                return
            checkbox = getattr(self, "_scan_devices_checkbox", None)
            root = getattr(self, "root", None)
            if checkbox is None or root is None:
                return
            try:
                if not root.winfo_exists():
                    return
                dialog = getattr(self, "_settings_dialog", None)
                if dialog is not None and dialog.winfo_exists():
                    # A popup is up. Do not pull focus back to the checkbox.
                    self._start_focus_done = True
                    return
                focused = root.focus_get()
                if focused is not None and focused.winfo_toplevel() is not root:
                    self._start_focus_done = True
                    return
                checkbox.focus_set()
                mapped = str(root.state()) != "withdrawn" and bool(root.winfo_ismapped())
                if mapped and root.focus_get() is checkbox:
                    self._start_focus_done = True
            except tk.TclError:
                return

        root = getattr(self, "root", None)
        if root is None:
            return
        try:
            root.bind("<Map>", attempt, add="+")
        except tk.TclError:
            pass
        for delay in (0, 50, 150, 400):
            try:
                root.after(delay, attempt)
            except tk.TclError:
                return

    def selector_settings_path(self):
        override = os.environ.get("SELECTOR_SETTINGS_FILE", "").strip()
        if override:
            return Path(override)
        return Path(APP_DIR) / SELECTOR_SETTINGS_JSON

    def _load_window_settings(self):
        path = self.selector_settings_path()
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return None
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict):
            return None
        return data

    def _screen_rects(self):
        root = getattr(self, "root", None)
        if root is None:
            return []
        rects = []
        try:
            width = int(root.winfo_screenwidth())
            height = int(root.winfo_screenheight())
            if width > 0 and height > 0:
                rects.append((0, 0, width, height))
        except (tk.TclError, TypeError, ValueError):
            pass
        try:
            vx = int(root.winfo_vrootx())
            vy = int(root.winfo_vrooty())
            vw = int(root.winfo_vrootwidth())
            vh = int(root.winfo_vrootheight())
            if vw > 0 and vh > 0:
                rects.append((vx, vy, vw, vh))
        except (tk.TclError, TypeError, ValueError):
            pass
        return rects

    def _save_window_placement(self):
        root = getattr(self, "root", None)
        if root is None:
            return
        try:
            if str(root.state()) == "withdrawn":
                return
            parsed = parse_window_geometry(root.geometry())
        except tk.TclError:
            return
        if not parsed:
            return
        try:
            min_w, min_h = root.minsize()
            min_w = int(min_w or 0)
            min_h = int(min_h or 0)
        except (tk.TclError, TypeError, ValueError):
            min_w = min_h = 0
        # Withdrawn tests and a not-yet-mapped window report a tiny size. Skip those.
        if parsed["width"] < max(50, min_w) or parsed["height"] < max(50, min_h):
            return
        payload = {
            "width": parsed["width"],
            "height": parsed["height"],
            "x": parsed["x"],
            "y": parsed["y"],
        }
        try:
            self.selector_settings_path().write_text(
                json.dumps(payload, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    def _restore_window_placement(self):
        root = getattr(self, "root", None)
        if root is None:
            return
        saved = self._load_window_settings()
        if not saved:
            return
        try:
            min_w, min_h = root.minsize()
        except tk.TclError:
            return
        placement = restored_window_placement(
            saved, min_w, min_h, self._screen_rects()
        )
        if not placement:
            return
        width = placement["width"]
        height = placement["height"]
        x = placement["x"]
        y = placement["y"]
        try:
            if x is None or y is None:
                root.geometry(f"{width}x{height}")
            else:
                root.geometry(f"{width}x{height}{x:+d}{y:+d}")
        except tk.TclError:
            return

    def _checkbox_is_on(self, var):
        if var is None:
            return False
        try:
            return bool(var.get())
        except (AttributeError, tk.TclError, TypeError, ValueError):
            return False

    def _automated_label_text(self):
        """Steady scan title while either scan box is on. No plain 'Automated'.

        A device-only repeat does not re-list OS ports; it probes the ports
        already shown. The title still stays on the scanning sentence while
        that box is checked, then returns to it after an identify probe.
        While a port's status is actually being checked, the title names that
        port, then returns to the scanning sentence. An identify probe keeps
        the identifying sentence if both apply.
        A one-shot scan uses the same sentence for the pass, then 'All Scans
        are off' when both boxes are unchecked.
        """
        identifying = getattr(self, "_automated_identifying", None)
        if identifying:
            return identifying
        scanning_port = getattr(self, "_automated_scanning_port", None)
        if scanning_port:
            return scanning_port
        ports_on = self._checkbox_is_on(getattr(self, "auto_port_scan_var", None))
        devices_on = self._checkbox_is_on(getattr(self, "device_scan_var", None))
        if (
            ports_on
            or devices_on
            or getattr(self, "_automated_scanning", False)
        ):
            return AUTOMATED_SCANNING_LABEL
        return AUTOMATED_SCANS_OFF_LABEL

    def _publish_automated_label(self):
        text = self._automated_label_text()
        label = getattr(self, "_automated_title", None)
        root = getattr(self, "root", None)
        if label is None or root is None:
            return

        def apply(text=text, label=label):
            try:
                label.configure(text=text)
            except tk.TclError:
                pass

        try:
            root.after(0, apply)
        except tk.TclError:
            pass

    def _set_automated_scanning(self, active):
        self._automated_scanning = bool(active)
        self._publish_automated_label()

    def _show_identifying_device(self, device, port, baud):
        self._automated_identifying = automated_identifying_label(device, port, baud)
        self._publish_automated_label()

    def _hide_identifying_device(self):
        if not getattr(self, "_automated_identifying", None):
            return
        self._automated_identifying = None
        self._publish_automated_label()

    def _show_scanning_port(self, port):
        self._automated_scanning_port = automated_scanning_port_label(port)
        self._publish_automated_label()

    def _hide_scanning_port(self):
        if not getattr(self, "_automated_scanning_port", None):
            return
        self._automated_scanning_port = None
        self._publish_automated_label()

    def _port_available_for_scan(self, port):
        """Availability check. The title names this port only while it runs."""
        self._show_scanning_port(port)
        try:
            return self.is_port_available(port)
        finally:
            self._hide_scanning_port()

    def _close_if_open_port_missing(self, present_ports):
        """Open port unplugged: close the handle, drop Close, keep going."""
        held = getattr(self, "_held_port", None)
        if not held:
            return
        present = set(present_ports or ())
        if held in present:
            return
        try:
            self._release_serial()
        except Exception:
            self._open_serial = None
        self._held_port = None
        opened = getattr(self, "_ports_opened", None)
        if opened is not None:
            opened.discard(held)
        try:
            self._log(f"Closed {held} (unplugged)")
        except Exception:
            pass

    def _rebuild_device_entries(self):
        """One dropdown row per baud_rates item. A scalar settings set is shared.

        Rows are (label, device, baud, settings). settings is the UI dict for
        that baud (data bits, parity, stop bits, flow). Not a cross product.
        """
        devices = self.device_definitions.get("devices", [])
        bases = []
        rows = []
        for item in devices:
            for baud in dropdown_baud_rates(item):
                shown = self.format_baud(baud)
                settings = ui_settings_from_device(item, baud=baud)
                bases.append(device_dropdown_label(item, shown, settings))
                rows.append((item, baud, settings))
        labels = unique_device_labels(bases)
        self._device_entries = [
            (label, item, baud, settings)
            for label, (item, baud, settings) in zip(labels, rows)
        ]

    def _entry_parts(self, entry):
        """(label, device, baud or None, settings or None). 2-tuples still work."""
        if not entry:
            return "", None, None, None
        label = entry[0]
        device = entry[1] if len(entry) > 1 else None
        baud = entry[2] if len(entry) > 2 else None
        settings = entry[3] if len(entry) > 3 else None
        return label, device, baud, settings

    def _device_entry_rows(self):
        return [
            self._entry_parts(entry)
            for entry in (getattr(self, "_device_entries", None) or ())
        ]

    def _port_ids_for_match(self, port):
        """VID:PID string from the port list row, or None."""
        row = self._port_row(port) if port and hasattr(self, "port_data") else None
        return row[2] if row else None

    def _device_allowed_on_port(self, device, port):
        """Identify/Scan: try this device on this port (empty IDs match every port)."""
        return device_matches_ids(device, self._port_ids_for_match(port))

    def _uart_ic_for_selected_port(self):
        """serial_ports.json chip for the Port dropdown VID/PID, or None."""
        if getattr(self, "settings_port_var", None) is None:
            return None
        port = self._selected_port()
        if not port:
            return None
        row = self._port_row(port) if hasattr(self, "port_data") else None
        vendor_id = row[2] if row else None
        return match_uart_ic(self._uart_ic_list(), vendor_id)

    def _baud_labels_for_device(self, device, uart_ic=None):
        labels = []
        for baud in baud_rates_for_picker(device, uart_ic=uart_ic):
            shown = self.format_baud(baud)
            labels.append(shown if shown else str(baud))
        return labels

    def _settings_choices_for_current_port(self):
        """Data/Stop/Parity/Flow lists: slide defaults unless a device is identified."""
        port = None
        if getattr(self, "settings_port_var", None) is not None:
            port = self._selected_port()
        identified = None
        if port:
            identified = (getattr(self, "_identified_device_by_port", None) or {}).get(
                port
            )
        info = self._device_attributes_for(identified) if identified else None
        uart_ic = None
        if port:
            row = self._port_row(port) if hasattr(self, "port_data") else None
            vendor_id = row[2] if row else None
            uart_ic = match_uart_ic(self._uart_ic_list(), vendor_id)
        choices = settings_choices_for_picker(
            device=info or identified, uart_ic=uart_ic
        )
        # One stored value (parity None, data 8, …) is the setting in use,
        # not the menu. The full slide or Unknown Port list stays available.
        baseline = settings_choices_for_picker(
            device=None,
            uart_ic=uart_ic if is_unknown_uart_ic(uart_ic) else None,
        )
        return widen_single_settings_choices(choices, baseline)

    def _refresh_baud_dropdown(self, device=None, *, apply_default=False, snap=False):
        combo = getattr(self, "settings_baud_combo", None)
        if combo is None:
            return
        uart_ic = self._uart_ic_for_selected_port()
        rates = baud_rates_for_picker(device, uart_ic=uart_ic)
        labels = self._baud_labels_for_device(device, uart_ic=uart_ic)
        combo["values"] = labels
        if snap:
            self._snap_baud_to_rates(rates, device)
            return
        if not apply_default:
            return
        if device is None and getattr(self, "settings_device_var", None) is not None:
            device = self._device_for_label(self.settings_device_var.get())
        if not device:
            return
        first = default_baud(device)
        if first is not None and first in rates:
            shown = self.format_baud(first)
            self.settings_baud_var.set(shown or str(first))
            return
        if first is not None:
            name = connected_device_label(device) or "device"
            self._log(
                f"Note: {name} first baud {first} is not in the Baud list "
                "from serial_ports.json; leaving Baud unchanged."
            )

    def _refresh_device_ui(self, *, apply_baud=False):
        self._rebuild_device_entries()
        names = [entry[0] for entry in self._device_entries] or ["(no devices)"]
        combo = getattr(self, "settings_device_combo", None)
        if combo is not None:
            current = self.settings_device_var.get()
            combo["values"] = names
            if current not in names:
                self.settings_device_var.set(names[0])
        device = self._device_for_label(self.settings_device_var.get())
        self._refresh_baud_dropdown(
            device, apply_default=apply_baud and not self._held_port
        )

    def _entry_for_label(self, label):
        for row in self._device_entry_rows():
            if row[0] == label:
                return row
        return "", None, None, None

    def _device_for_unique_label(self, label):
        return self._entry_for_label(label)[1]

    def _bauds_equal(self, left, right):
        if left is None or right is None:
            return False
        try:
            return int(left) == int(right)
        except (TypeError, ValueError):
            return str(left) == str(right)

    def _entry_settings_match(self, entry_settings, probe):
        """True when probe doesn't disagree with this row's data/parity/stop."""
        if not isinstance(entry_settings, dict) or not isinstance(probe, dict):
            return True
        if not any(key in probe for key in ("bytesize", "parity", "stopbits", "baudrate")):
            for key in ("data_bits", "stop_bits", "parity", "flow_control"):
                if key in probe and str(probe.get(key)) != str(entry_settings.get(key)):
                    return False
            return True
        try:
            data = int(float(entry_settings.get("data_bits")))
            if "bytesize" in probe and int(probe.get("bytesize")) != data:
                return False
        except (TypeError, ValueError):
            return False
        if "parity" in probe:
            probe_parity = "" if probe.get("parity") is None else str(probe.get("parity")).strip()
            entry_parity = "" if entry_settings.get("parity") is None else str(
                entry_settings.get("parity")
            ).strip()
            words = {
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
            if words.get(probe_parity.upper(), probe_parity) != entry_parity:
                return False
        if "stopbits" in probe:
            try:
                stop = float(probe.get("stopbits"))
                if stop == int(stop):
                    stop = int(stop)
            except (TypeError, ValueError):
                return False
            if str(stop) != str(entry_settings.get("stop_bits")):
                return False
        return True

    def _unique_label_for_device(self, device, found_label=None, baud=None, settings=None):
        """Dropdown row for this device at the baud (and settings) that worked."""
        entries = self._device_entry_rows()

        def same_device(item):
            if item is None or device is None:
                return False
            if item is device:
                return True
            key = device_identity_key(item)
            return key is not None and key == device_identity_key(device)

        def baud_matches(entry_baud, item):
            if baud is None:
                return True
            if entry_baud is not None:
                return self._bauds_equal(entry_baud, baud)
            rates = ((item or {}).get("serial_parameters") or {}).get("baud_rates") or []
            try:
                return int(baud) in [int(rate) for rate in rates]
            except (TypeError, ValueError):
                return baud in rates

        if device is not None:
            pool = [
                row
                for row in entries
                if same_device(row[1]) and baud_matches(row[2], row[1])
            ]
            if baud is not None:
                exact = [
                    row
                    for row in pool
                    if row[2] is not None and self._bauds_equal(row[2], baud)
                ]
                if exact:
                    tuned = [
                        row
                        for row in exact
                        if self._entry_settings_match(row[3], settings)
                    ]
                    return (tuned or exact)[0][0]
            if pool:
                return pool[0][0]
        if found_label:
            for label, item, entry_baud, entry_settings in entries:
                if self._connected_device_label(item) != found_label:
                    continue
                if not baud_matches(entry_baud, item):
                    continue
                if settings and not self._entry_settings_match(entry_settings, settings):
                    continue
                return label
            return found_label
        return ""

    def _select_device_entry(self, device, baud=None, settings=None, found_label=None):
        """Point the Device dropdown at the working baud. Does not apply settings."""
        var = getattr(self, "settings_device_var", None)
        if var is None:
            return
        unique = self._unique_label_for_device(
            device,
            found_label=found_label
            if found_label is not None
            else connected_device_label(device),
            baud=baud,
            settings=settings,
        )
        if not unique:
            return
        self._suppress_device_apply = True
        try:
            var.set(unique)
        finally:
            self._suppress_device_apply = False

    def _select_worked_entry(self, port, device, baud=None, settings=None):
        """After Scan/Identify, select that baud's row on the port being viewed."""
        selected = None
        if getattr(self, "settings_port_var", None) is not None:
            try:
                selected = self._selected_port()
            except (AttributeError, TypeError, tk.TclError):
                selected = None
        if selected and port and selected != port:
            return
        self._select_device_entry(device, baud=baud, settings=settings)

    def _refresh_settings_summary(self):
        text = self._format_settings_summary()
        if getattr(self, "settings_summary_var", None) is not None:
            self.settings_summary_var.set(text)
        field = getattr(self, "settings_summary", None)
        if field is not None and isinstance(field, tk.Button):
            field.configure(text=text)

    def _selected_port(self):
        bare = manual_port_entry_port(
            self.settings_port_var.get(),
            getattr(self, "_manual_port_by_label", None),
        )
        port = canonical_port_name(bare)
        if port in ("", "* All *", NO_PORTS_LABEL):
            return None
        return port

    def _manual_driver_for(self, port):
        """UART chip label, else the port description. Not the identified device."""
        row = None
        if port and hasattr(self, "port_data"):
            row = self._port_row(port)
        vendor_id = row[2] if row and len(row) > 2 else None
        identified = row[3] if row and len(row) > 3 else None
        description = row[4] if row and len(row) > 4 else None
        # The 0x0000:0x0000 Unknown Port row is the no-match fallback, not a chip.
        matched = match_uart_ic(self._uart_ic_list(), vendor_id)
        chip = (
            None
            if (not matched or is_unknown_uart_ic(matched))
            else uart_ic_label(matched)
        )
        return manual_port_driver_label(
            chip, description, identified_label=identified
        )

    def _on_settings_port_var_write(self, *_args):
        if getattr(self, "_collapsing_port_field", False):
            return
        self._collapse_manual_port_field()
        self._sync_port_selection_ui()

    def _collapse_manual_port_field(self):
        """Closed field shows the port name. The list keeps the driver label."""
        var = getattr(self, "settings_port_var", None)
        if var is None:
            return
        try:
            text = var.get()
        except (AttributeError, tk.TclError):
            return
        text = "" if text is None else str(text)
        if not text or MANUAL_PORT_DRIVER_GAP not in text:
            return
        mapping = getattr(self, "_manual_port_by_label", None) or {}
        port = mapping.get(text)
        if not port:
            head = manual_port_entry_port(text, None)
            candidate = canonical_port_name(head)
            if candidate and candidate in set(mapping.values()):
                port = candidate
        if not port:
            return
        closed = format_port_display(port)
        if not closed or text == closed or text == port:
            return
        self._collapsing_port_field = True
        try:
            var.set(closed)
        finally:
            self._collapsing_port_field = False

    def _update_manual_port_hover(self, port):
        hover = ""
        if port and hasattr(self, "port_data") and self._port_row(port) is not None:
            full = manual_port_dropdown_label(port, self._manual_driver_for(port))
            if full and full != format_port_display(port):
                hover = full
        self._manual_port_hover = hover

    def _port_combo_tooltip_text(self):
        hover = getattr(self, "_manual_port_hover", "") or ""
        if hover:
            return hover
        return TOOLTIPS["port_dropdown"]

    def _widen_port_popdown(self):
        """Widen the open list to the longest entry. Leave the closed field alone."""
        combo = getattr(self, "settings_port_combo", None)
        if combo is None:
            return
        try:
            raw = combo.cget("values")
        except tk.TclError:
            return
        if isinstance(raw, str):
            try:
                raw = combo.tk.splitlist(raw) if raw else ()
            except tk.TclError:
                raw = ()
        texts = [str(item) for item in raw or () if str(item)]
        if not texts:
            return
        font = self._widget_font(combo)
        longest = max(font.measure(text) for text in texts)
        avg = max(font.measure("0"), 1)
        try:
            closed = int(str(combo.cget("width")).split()[0])
        except (TypeError, ValueError, tk.TclError):
            closed = 0
        chars = popdown_list_char_width(
            longest, avg, closed, extra_px=POPDOWN_LIST_EXTRA_PX
        )
        try:
            popdown = combo.tk.call("ttk::combobox::PopdownWindow", str(combo))
            combo.tk.call(f"{popdown}.f.l", "configure", "-width", int(chars))
        except tk.TclError:
            return

    def _port_row(self, port):
        for entry in self.port_data:
            if entry[1] == port:
                return entry
        return None

    def _include_in_use_ports(self):
        var = getattr(self, "show_in_use_var", None)
        if var is None:
            return False
        try:
            return bool(var.get())
        except (AttributeError, TypeError, tk.TclError):
            return False

    def _visible_automated_rows(self):
        """Rows actually shown in the Automated table (filter + extra)."""
        if not hasattr(self, "port_data"):
            return None
        port = None
        if getattr(self, "settings_port_var", None) is not None:
            try:
                port = self._selected_port()
            except (AttributeError, TypeError, tk.TclError):
                port = None
        return visible_tree_rows(
            self.port_data or (),
            self._include_in_use_ports(),
            extra=(port, getattr(self, "_held_port", None)),
        )

    def _automated_table_is_empty(self):
        rows = self._visible_automated_rows()
        if rows is None:
            return False
        return automated_table_is_empty(rows)

    def _refresh_in_use_button_label(self):
        """Header In Use count comes from the full port list, not visible rows."""
        btn = getattr(self, "_in_use_header_btn", None)
        if btn is None:
            return
        text = in_use_button_text(count_in_use_ports(self.port_data))
        try:
            if str(btn.cget("text")) != text:
                btn.configure(text=text)
        except tk.TclError:
            pass

    def _set_combo_enabled(self, combo, enabled, editable=False):
        if combo is None:
            return
        if not enabled:
            combo.configure(state="disabled")
        else:
            combo.configure(state="normal" if editable else "readonly")

    def _set_button_enabled(self, button, enabled, **kwargs):
        if button is None:
            return
        if isinstance(button, tk.Entry):
            extra = {key: value for key, value in kwargs.items() if key != "text"}
            button.configure(
                state="readonly" if enabled else tk.DISABLED,
                **extra,
            )
            return
        button.configure(state=tk.NORMAL if enabled else tk.DISABLED, **kwargs)

    def _highlight_tree_port(self, port):
        tree = getattr(self, "tree", None)
        if tree is None or not port:
            return
        try:
            if tree.exists(port):
                current = tree.selection()
                if current != (port,):
                    tree.selection_set(port)
                tree.see(port)
        except tk.TclError:
            pass

    def _on_tree_select(self, _event=None):
        tree = getattr(self, "tree", None)
        if tree is None:
            return
        selection = tree.selection()
        if not selection:
            return
        port = selection[0]
        display = format_port_display(port)
        if self.settings_port_var.get() != display:
            self.settings_port_var.set(display)
        else:
            self._show_bottom_port_status(port)
        self._align_device_to_selected_port()

    def _on_tree_double_click(self, _event=None):
        select_btn = getattr(self, "select_button", None)
        if select_btn is None:
            return
        if str(select_btn.cget("state")) == str(tk.DISABLED):
            return
        self._on_select_port()

    def _set_message_lines(self, port_text=None, device_text=None):
        port_var = getattr(self, "port_status_var", None) or getattr(
            self, "port_message_var", None
        )
        device_var = getattr(self, "device_status_var", None) or getattr(
            self, "device_message_var", None
        )
        if port_text is not None and port_var is not None:
            port_var.set(port_text)
        if device_text is not None and device_var is not None:
            if self._devices_load_error and not self._device_entries:
                device_var.set(self._devices_load_error)
            else:
                device_var.set(device_text)

    def _store_bottom_port_status(self, port, kind=PORT_STATUS_KIND_SELECTED, **fields):
        record = {"kind": kind}
        for key in ("baud", "data_bits", "parity", "stop_bits", "flow_control"):
            if key in fields:
                record[key] = fields[key]
        if port:
            self._port_bottom_status_by_port[port] = record
        self._show_bottom_port_status(port)

    def _show_bottom_port_status(self, port=None):
        if getattr(self, "_open_wait_pending", False):
            self._set_message_lines(port_text=OPEN_WAIT_STATUS)
            return
        if self._automated_table_is_empty():
            self._set_message_lines(
                port_text=bottom_port_status_for_visible_rows((), port)
            )
            return
        if port is None:
            port = self._selected_port()
        if not port:
            self._set_message_lines(port_text="")
            return
        record = (getattr(self, "_port_bottom_status_by_port", None) or {}).get(port)
        if isinstance(record, dict):
            text = bottom_port_status_text(port, **record)
        elif record:
            text = bottom_port_status_text(port, record)
        else:
            text = bottom_port_status_text(port, PORT_STATUS_KIND_SELECTED)
        self._set_message_lines(port_text=text)

    def _mark_port_status_unknown(self):
        """Baud/Settings edits no longer overwrite Identified/Opened Port Status."""
        if self._suppress_port_status_event:
            return
        port = self._selected_port()
        if not port:
            return
        record = (getattr(self, "_port_bottom_status_by_port", None) or {}).get(port)
        if isinstance(record, dict) and record.get("kind") in (
            PORT_STATUS_KIND_OPENED,
            PORT_STATUS_KIND_IDENTIFIED,
            PORT_STATUS_KIND_FAILED,
        ):
            self._show_bottom_port_status(port)
            return
        self._store_bottom_port_status(port, PORT_STATUS_KIND_SELECTED)

    def _set_identified_device(self, port, device):
        if not port:
            return
        if not hasattr(self, "_identified_device_by_port"):
            self._identified_device_by_port = {}
        if device:
            self._identified_device_by_port[port] = device
        else:
            self._identified_device_by_port.pop(port, None)

    def _align_device_to_selected_port(self):
        """Bottom Device follows the selected port. Baud and Settings stay put.

        An Identified row selects that baud's Device dropdown entry (no
        settings apply) and shows the same Connected Device text. A port
        with no identified device shows Nothing Identified.
        """
        port = None
        try:
            port = self._selected_port()
        except (AttributeError, tk.TclError, TypeError):
            port = None
        identified = None
        if port:
            identified = (getattr(self, "_identified_device_by_port", None) or {}).get(
                port
            )
        if not identified:
            self._set_message_lines(device_text=DEVICE_STATUS_UNIDENTIFIED)
            return
        row = self._port_row(port) if hasattr(self, "port_data") else None
        baud = row[5] if row and len(row) > 5 else None
        self._select_device_entry(identified, baud=baud)
        device_name = row[3] if row else None
        label = self._identified_connected_text(identified, device_name)
        self._set_message_lines(
            device_text=label or DEVICE_STATUS_UNIDENTIFIED
        )

    def _refresh_identified_device_message(self):
        if getattr(self, "_devices_load_error", None) and not getattr(
            self, "_device_entries", None
        ):
            self._set_message_lines(device_text=self._devices_load_error)
            return
        port = self._selected_port()
        identified_map = getattr(self, "_identified_device_by_port", None) or {}
        identified = identified_map.get(port) if port else None
        selected = None
        if getattr(self, "settings_device_var", None) is not None:
            selected = self._device_for_label(self.settings_device_var.get())
        row = None
        if port and getattr(self, "port_data", None) is not None:
            row = self._port_row(port)
        device_name = row[3] if row else getattr(self, "_matched_device_column", None)
        identified_label = self._identified_connected_text(identified, device_name)
        self._set_message_lines(
            device_text=identified_device_message(
                identified,
                selected,
                fail_count=getattr(self, "_identify_fail_count", 0),
                fail_key=getattr(self, "_identify_fail_key", None),
                identified_label=identified_label,
            )
        )

    def _sync_port_selection_ui(self):
        port = self._selected_port()
        self._update_manual_port_hover(port)
        row = self._port_row(port) if port else None
        has_ports = not self._automated_table_is_empty()
        state = picker_control_state(
            has_ports=has_ports,
            selected_port=port if has_ports else None,
            port_status=row[0] if row else None,
            held=bool(has_ports and port and getattr(self, "_held_port", None) == port),
        )
        self._show_bottom_port_status(port)
        self._set_combo_enabled(
            getattr(self, "settings_port_combo", None), state["port"], editable=True
        )
        self._set_combo_enabled(
            getattr(self, "settings_baud_combo", None), state["baud"], editable=True
        )
        self._set_button_enabled(getattr(self, "settings_summary", None), state["settings"])
        waiting = bool(getattr(self, "_open_wait_pending", False))
        self._set_button_enabled(
            getattr(self, "open_port_button", None),
            False if waiting else state["open"],
            text="Open" if waiting else state["open_label"],
        )
        self._set_combo_enabled(
            getattr(self, "settings_device_combo", None), state["device"]
        )
        self._set_button_enabled(getattr(self, "identify_button", None), state["identify"])
        self._highlight_tree_port(port)
        self._align_device_to_selected_port()
        self._refresh_baud_for_selected_port()
        self._refresh_select_button()

    def _parse_baud(self, text):
        return parse_baud(text)

    def _serial_settings_from_ui(self):
        flow = self.settings_flow_var.get()
        stop_text = (self.settings_stop_var.get() or "1").strip()
        stop_map = {
            "1": serial.STOPBITS_ONE,
            "1.5": serial.STOPBITS_ONE_POINT_FIVE,
            "2": serial.STOPBITS_TWO,
        }
        settings = {
            "baudrate": self._parse_baud(self.settings_baud_var.get()),
            "parity": UI_TO_PARITY.get(self.settings_parity_var.get(), "N"),
            "bytesize": int(float(self.settings_data_var.get() or 8)),
            "stopbits": stop_map.get(stop_text, serial.STOPBITS_ONE),
        }
        settings.update(serial_flow_kwargs(flow))
        return settings

    def _device_for_label(self, label):
        device = self._device_for_unique_label(label)
        if device is not None:
            return device
        return next(
            (
                item
                for item in self.device_definitions.get("devices", [])
                if connected_device_label(item) == label
            ),
            None,
        )

    def _apply_selected_device_preferences(self, mode=MODE_MANUAL):
        """Picking a Device changes Device Status. Baud list stays chip-driven.

        Manual mode (Device dropdown) does not change baud or Port Settings.
        Automatic mode may apply the device's baud and Settings.
        """
        if self._suppress_device_apply:
            return
        device = self._device_for_label(self.settings_device_var.get())
        port = None
        if getattr(self, "settings_port_var", None) is not None:
            port = self._selected_port()
        identified_map = getattr(self, "_identified_device_by_port", None) or {}
        identified = identified_map.get(port) if port else None
        result = apply_device_pick(
            getattr(self, "_selected_device_key", None),
            device,
            baud=None,
            settings=None,
            port_status=None,
            identified_device=identified,
            fail_count=getattr(self, "_identify_fail_count", 0),
            fail_key=getattr(self, "_identify_fail_key", None),
            mode=mode,
        )
        self._selected_device_key = device_identity_key(device)
        self._identify_fail_count = result["fail_count"]
        self._identify_fail_key = result["fail_key"]
        self._refresh_baud_dropdown(device, apply_default=result["apply_baud"])
        if result["apply_settings"]:
            self._apply_device_serial_settings(device)
        self._refresh_identified_device_message()

    def _apply_device_serial_settings(self, device):
        """Copy a device's serial_parameters into the Port Settings fields."""
        if not device:
            return
        values = ui_settings_from_device(device)
        if getattr(self, "settings_data_var", None) is not None:
            self.settings_data_var.set(values["data_bits"])
        if getattr(self, "settings_stop_var", None) is not None:
            self.settings_stop_var.set(values["stop_bits"])
        if getattr(self, "settings_parity_var", None) is not None:
            self.settings_parity_var.set(values["parity"])
        if getattr(self, "settings_flow_var", None) is not None:
            self.settings_flow_var.set(values["flow_control"])
        self._refresh_settings_summary()

    def _release_serial(self):
        ser = self._open_serial
        self._open_serial = None
        if ser is None:
            return
        try:
            ser.close()
        except Exception:
            pass

    def _set_port_row(self, port, *, status=None, device_name=None, baud=None, keep_device=False):
        new_data = []
        for row_status, row_port, vendor_id, name, description, row_baud in self.port_data:
            if row_port != port:
                new_data.append(
                    (row_status, row_port, vendor_id, name, description, row_baud)
                )
                continue
            new_data.append(
                (
                    status if status is not None else row_status,
                    row_port,
                    vendor_id,
                    name if keep_device else device_name,
                    description,
                    row_baud if keep_device else baud,
                )
            )
        self.port_data = new_data
        self.update_ports_from_data()
        self._sync_port_selection_ui()

    def _reopen_held(self, port):
        try:
            settings = self._serial_settings_from_ui()
            self._open_serial = open_for_io(port, 1, **settings)
            self._held_port = port
            return True
        except (serial.SerialException, OSError, ValueError) as exc:
            self._held_port = None
            self._log(f"Open {port} failed: {exc}")
            return False

    def _on_open_port(self):
        port = self._selected_port()
        if not port:
            return
        # Close of the port this app already holds. Scan boxes stay as they are.
        if getattr(self, "_held_port", None) == port:
            self._close_held_port(port)
            return
        if getattr(self, "_open_wait_pending", False):
            return
        self._stop_scans_for_open()
        if self._scan_work_in_flight():
            self._open_wait_pending = True
            self._open_wait_port = port
            self._show_open_wait()
            self._schedule_open_wait_poll()
            return
        self._open_port_now(port)

    def _close_held_port(self, port):
        self._release_serial()
        self._held_port = None
        self._log(f"Closed {port}")
        # Bold / Identified follows a device that was actually found.
        # The row's name field is not that flag: a driver label or a name
        # left behind after a miss would mark the line Identified on Close.
        identified = (getattr(self, "_identified_device_by_port", None) or {}).get(
            port
        )
        status = "Identified" if identified else "Available"
        self._set_port_row(port, status=status, keep_device=True)
        self._store_bottom_port_status(port, PORT_STATUS_KIND_SELECTED)

    def _open_port_now(self, port):
        """Open `port` with the shown Baud and Settings. FR-23 after FR-41."""
        self._device_scan_stop_after_current = False
        self._release_serial()
        self._held_port = None
        if not self._reopen_held(port):
            self._store_bottom_port_status(port, PORT_STATUS_KIND_FAILED)
            return
        self._remember_port_opened(port)
        settings = self._serial_settings_from_ui()
        baud_text = format_baud_label(settings["baudrate"]) or str(settings["baudrate"])
        self._log(f"Opened {port} @ {baud_text} {self._format_settings_summary()}")
        # Status only. Keep any Identified device name / Device Status as-is.
        self._set_port_row(port, status="Open", keep_device=True)
        self._store_bottom_port_status(
            port,
            PORT_STATUS_KIND_OPENED,
            **bottom_port_status_fields_from_serial_settings(settings),
        )

    def _stop_scans_for_open(self):
        """Uncheck Scan Ports and Scan Devices. Leave In Use alone.

        Header buttons go through apply_header_button_click, which checks
        In Use when that button is pressed. Open must not.
        """
        self._suppress_auto_toggle = True
        try:
            port_var = getattr(self, "auto_port_scan_var", None)
            device_var = getattr(self, "device_scan_var", None)
            if port_var is not None:
                port_var.set(False)
            if device_var is not None:
                device_var.set(False)
        finally:
            self._suppress_auto_toggle = False
        self._cancel_auto_port_scan()
        self._cancel_auto_device_scan()
        # Worker reads this instead of the Tk var. False stops new probes.
        self._device_scan_enabled = False
        # Do not let _finish_port_scan start a one-shot or a queued device scan.
        self._startup_device_scan_pending = False
        self._device_scan_after_port = False
        self._device_scan_stop_after_current = True
        publish = getattr(self, "_publish_automated_label", None)
        if callable(publish):
            publish()

    def _scan_work_in_flight(self):
        """Port scan (including the 5s recheck), device scan, or Identify.

        Manual Identify, the startup one-shot, a new-port identify, and ping
        all hold _device_scan_running until the worker's UI callback.
        """
        return bool(getattr(self, "_port_scan_running", False)) or bool(
            getattr(self, "_device_scan_running", False)
        )

    def _show_open_wait(self):
        """Button stays Open and is disabled. Port Status says why."""
        self._set_button_enabled(
            getattr(self, "open_port_button", None), False, text="Open"
        )
        self._set_message_lines(port_text=OPEN_WAIT_STATUS)

    def _schedule_open_wait_poll(self):
        """Poll on the Tk thread. Never join() a worker here."""
        root = getattr(self, "root", None)
        after = getattr(root, "after", None)
        if not callable(after):
            return
        try:
            self._open_wait_after_id = after(OPEN_WAIT_POLL_MS, self._poll_open_wait)
        except tk.TclError:
            self._open_wait_after_id = None

    def _poll_open_wait(self):
        self._open_wait_after_id = None
        if not getattr(self, "_open_wait_pending", False):
            return
        if self._scan_work_in_flight():
            self._show_open_wait()
            self._schedule_open_wait_poll()
            return
        port = getattr(self, "_open_wait_port", None)
        self._open_wait_pending = False
        self._open_wait_port = None
        if port:
            self._open_port_now(port)

    def _drop_pending_open(self):
        """Exit / shutdown: do not open after the window is going away."""
        self._open_wait_pending = False
        self._open_wait_port = None
        after_id = getattr(self, "_open_wait_after_id", None)
        self._open_wait_after_id = None
        if after_id is None:
            return
        root = getattr(self, "root", None)
        cancel = getattr(root, "after_cancel", None)
        if not callable(cancel):
            return
        try:
            cancel(after_id)
        except tk.TclError:
            pass

    def _device_scan_halted(self):
        """Open asked the device-scan worker to stop after the current probe."""
        return bool(getattr(self, "_device_scan_stop_after_current", False))

    def _apply_connection_scan(self, port, found, settings, was_open, device=None):
        if found:
            unique = self._unique_label_for_device(
                device,
                found_label=connected_device_label(device),
                baud=(settings or {}).get("baudrate"),
                settings=settings,
            )
            self._suppress_device_apply = True
            self.settings_device_var.set(unique)
            self._suppress_device_apply = False
            self._refresh_baud_dropdown(device, apply_default=False)
            device = device or self._device_for_label(unique) or self._device_for_label(found)
            self._set_identified_device(port, device)
            success = record_identify_success(device)
            self._identify_fail_count = success["fail_count"]
            self._identify_fail_key = success["fail_key"]
            self._hold_select_matches(port, device, found)
            self._set_port_row(
                port,
                status="Identified",
                device_name=found,
                baud=settings.get("baudrate"),
            )
            self._store_bottom_port_status(
                port,
                PORT_STATUS_KIND_IDENTIFIED,
                **bottom_port_status_fields_from_serial_settings(settings),
            )
            self._refresh_identified_device_message()
        else:
            failure = record_identify_failure(
                device,
                getattr(self, "_identify_fail_count", 0),
                getattr(self, "_identify_fail_key", None),
            )
            self._identify_fail_count = failure["fail_count"]
            self._identify_fail_key = failure["fail_key"]
            self._set_identified_device(port, None)
            self._refresh_identified_device_message()
        self._finish_device_scan()
        if was_open and self._reopen_held(port) and not found:
            self._set_port_row(port, status="Open", keep_device=True)
        elif was_open and found:
            self._sync_port_selection_ui()

    def _print_handoff_json(self, payload):
        print(json.dumps(payload, indent=2), flush=True)

    def _on_select_port(self):
        payload = self._select_handoff_payload()
        port = (payload.get("port_settings") or {}).get("port")
        if port:
            try:
                self._log(f"Selected port: {port}")
            except Exception:
                pass
        # No port: print the null handoff and stay open. Do not power down.
        if not port:
            self._print_handoff_json(payload)
            return
        # Release and power down before the JSON, so the caller can open
        # the port as soon as the handoff is printed.
        try:
            self._power_off_and_release_ports()
        except Exception as exc:
            self._log_power_off_error(port, exc)
        self._print_handoff_json(payload)
        self._shutdown()

    def _select_handoff_payload(self):
        port = self._selected_port() if hasattr(self, "_selected_port") else None
        baud = None
        data_bits = None
        stop_bits = None
        parity = None
        flow_control = None
        try:
            if getattr(self, "settings_baud_var", None) is not None:
                baud = self._parse_baud(self.settings_baud_var.get())
        except (TypeError, ValueError):
            baud = None
        try:
            if getattr(self, "settings_data_var", None) is not None:
                data_bits = int(float(self.settings_data_var.get() or 8))
        except (TypeError, ValueError):
            data_bits = None
        try:
            if getattr(self, "settings_stop_var", None) is not None:
                stop_text = (self.settings_stop_var.get() or "1").strip()
                stop_bits = float(stop_text)
                if stop_bits == int(stop_bits):
                    stop_bits = int(stop_bits)
        except (TypeError, ValueError):
            stop_bits = None
        if getattr(self, "settings_parity_var", None) is not None:
            parity = self.settings_parity_var.get() or None
        if getattr(self, "settings_flow_var", None) is not None:
            raw_flow = self.settings_flow_var.get()
            flow_control = normalize_flow_choice(raw_flow) if raw_flow else None
        identified = None
        if port:
            identified = (getattr(self, "_identified_device_by_port", None) or {}).get(
                port
            )
        info = self._device_attributes_for(identified) if identified else None
        identity = device_identity_fields(info, identified) if identified else None
        return select_handoff_payload(
            port=port,
            baud=baud,
            data_bits=data_bits,
            stop_bits=stop_bits,
            parity=parity,
            flow_control=flow_control,
            device=identity,
        )

    def _on_connection_scan_device(self):
        port = self._selected_port()
        if not port:
            return
        device = self._device_for_label(self.settings_device_var.get())
        if device is None:
            self._log("Select a device before Identify.")
            return
        try:
            settings = self._serial_settings_from_ui()
        except (ValueError, KeyError) as exc:
            self._log(f"Identify settings invalid: {exc}")
            return
        if not self._device_scan_lock.acquire(blocking=False):
            self._log("Device scan already in progress, skipping.")
            return
        self._device_scan_running = True
        was_open = self._held_port == port
        self._release_serial()
        threading.Thread(
            target=self._connection_scan_worker,
            args=(port, settings, device, was_open),
            daemon=True,
        ).start()

    def _step_log(self, msg):
        """Identify-step line in the output pane. Safe on a bare (test) app."""
        if "_log" in self.__dict__:
            log = self.__dict__["_log"]
            if callable(log):
                log(msg)
            return
        if getattr(self, "_log_lock", None) is None:
            return
        self._log(msg)

    def _probe_match(self, ser, device):
        """Return (regex match or None, reply text, error or None).

        Runs sequence power_on, hw_init, identify, power_off (null skips).
        sequence.ping is not part of this run. Timeouts are an identify
        failure for this baud, not a Tk-blocking wait: this method is only
        called from worker threads. A bad or old-format device is not a
        match and does not raise.
        """
        migrated, error = migrate_device(device)
        if error or migrated is None:
            return None, "", None
        port = getattr(ser, "port", None) or "?"
        try:
            return run_device_sequence(
                ser, migrated, port=port, log=self._step_log, sleep=time.sleep
            )
        except (AttributeError, TypeError, ValueError, re.error):
            return None, "", "invalid device sequence"

    def _probe_open_port(self, ser, device):
        match, _reply, error = self._probe_match(ser, device)
        return match is not None and not error

    def _open_profile(self, device, baud=None):
        """Paired data/parity/stop/flow for this baud. Scalar settings are shared."""
        profiles = serial_profiles(device)
        if baud is not None:
            try:
                baud_int = int(baud)
            except (TypeError, ValueError):
                baud_int = None
            if baud_int is not None:
                for profile in profiles:
                    if profile.get("baud") == baud_int:
                        return profile
        return profiles[0] if profiles else {}

    def _frame_from_profile(self, profile):
        profile = profile or {}
        return format_serial_frame(
            profile.get("bytesize", 8),
            profile.get("parity", "N"),
            profile.get("stopbits", 1),
        )

    def _serial_frame_from_params(self, params=None):
        params = params or {}
        return format_serial_frame(
            params.get("bytesize", params.get("data_bits", 8)),
            params.get("parity", "N"),
            params.get("stopbits", params.get("stop_bits", 1)),
        )

    def _serial_frame_from_settings(self, settings=None):
        settings = settings or {}
        return format_serial_frame(
            settings.get("bytesize", 8),
            settings.get("parity", "N"),
            settings.get("stopbits", 1),
        )

    def _scan_print(self, msg):
        if "_log_cont" in self.__dict__:
            log = self.__dict__["_log_cont"]
            if callable(log):
                log(msg)
            return
        if getattr(self, "_log_lock", None) is None:
            return
        self._log_cont(msg)

    def _scan_controller_id_text(self, device, vendor_id, product_id=None):
        ids = scan_controller_ids(device, vendor_id, product_id)
        if ids is None:
            return SCAN_ANY_ID
        return format_scan_usb_id(ids[0], ids[1], empty=SCAN_ANY_ID)

    def _log_port_header(self, port, vendor_id=None, product_id=None):
        self._scan_print(format_port_scan_header(port, vendor_id, product_id))

    def _is_held_open_port(self, port, status=None):
        """True when this app has the port Open (held handle or Open row)."""
        if port and port == getattr(self, "_held_port", None):
            return True
        return status == "Open"

    def _log_skipped_open(self, port, vendor_id=None, product_id=None):
        self._log_port_header(port, vendor_id, product_id)
        self._log_cont(f"  {SCAN_SKIPPED_OPEN}")

    def _log_identify_attempt(
        self,
        device,
        baud,
        frame,
        controller_id,
        *,
        matched=False,
        skipped_vid_pid=False,
        reply=None,
        error=None,
    ):
        self._scan_print(
            identify_attempt_message(
                device,
                baud,
                frame,
                controller_id,
                matched=matched,
                skipped_vid_pid=skipped_vid_pid,
                reply=reply,
                error=error,
            )
        )

    def _connection_scan_worker(self, port, settings, device, was_open):
        found = None
        try:
            self._log(DEVICE_SCANNING)
            vendor_id = self._port_ids_for_match(port)
            self._log_port_header(port, vendor_id)
            frame = self._serial_frame_from_settings(settings)
            baud = (settings or {}).get("baudrate")
            controller_id = self._scan_controller_id_text(device, vendor_id)
            if not self._device_allowed_on_port(device, port):
                self._log_identify_attempt(
                    device, baud, frame, controller_id, skipped_vid_pid=True
                )
            else:
                self._show_identifying_device(device, port, baud)
                try:
                    try:
                        with open_for_io(port, 2, **settings) as ser:
                            match, reply, probe_error = self._probe_match(ser, device)
                            if probe_error:
                                self._log_identify_attempt(
                                    device,
                                    baud,
                                    frame,
                                    controller_id,
                                    error=probe_error,
                                )
                            elif match:
                                found = format_device_column(device, match.groupdict())
                                self._log_identify_attempt(
                                    device, baud, frame, controller_id, matched=True
                                )
                            else:
                                self._log_identify_attempt(
                                    device, baud, frame, controller_id, reply=reply
                                )
                    except (serial.SerialException, OSError, ValueError) as exc:
                        self._log_identify_attempt(
                            device, baud, frame, controller_id, error=exc
                        )
                        raise
                finally:
                    self._hide_identifying_device()
            self._log_cont(DEVICE_SCAN_DONE)
        except (serial.SerialException, OSError, ValueError) as exc:
            self._log_cont(f"Device scan failed: {exc}")
        self.root.after(
            0,
            lambda: self._apply_connection_scan(
                port, found, settings, was_open, device
            ),
        )

    def _schedule_device_combo_align(self, event=None):
        return

    def _sync_device_combo_width(self):
        return

    def _open_port_settings_dialog(self):
        if self._settings_dialog is not None and self._settings_dialog.winfo_exists():
            win = self._settings_dialog
            try:
                win.lift()
                win.attributes("-topmost", True)
                win.grab_set()
                win.focus_force()
            except tk.TclError:
                pass
            return

        win = tk.Toplevel(self.root)
        self._settings_dialog = win
        # Withdraw, drop the title bar, then show later. No taskbar button.
        configure_borderless_popup(win, self.root)
        win.title("Port Settings")
        win.configure(bg=UI_BG)
        win.resizable(False, False)
        self._apply_window_icon(win)

        parity_var = tk.StringVar(value=self.settings_parity_var.get())
        data_var = tk.StringVar(value=self.settings_data_var.get())
        stop_var = tk.StringVar(value=self.settings_stop_var.get())
        flow_var = tk.StringVar(
            value=format_flow_words(self.settings_flow_var.get())
        )
        preview_var = tk.StringVar(
            value=self._format_settings_text(
                data_var.get(), stop_var.get(), parity_var.get(), flow_var.get()
            )
        )
        self._settings_preview_var = preview_var
        applied_var = tk.StringVar(value=self._format_settings_summary())

        def sync_preview(*_args):
            preview_var.set(
                self._format_settings_text(
                    data_var.get(), stop_var.get(), parity_var.get(), flow_var.get()
                )
            )

        for var in (parity_var, data_var, stop_var, flow_var):
            var.trace_add("write", sync_preview)

        keep_above_id = {"id": None}

        def _detach_keep_above():
            funcid = keep_above_id["id"]
            keep_above_id["id"] = None
            if funcid is None:
                return
            try:
                self.root.unbind("<FocusIn>", funcid)
            except tk.TclError:
                pass

        def close_dialog():
            if not win.winfo_exists():
                _detach_keep_above()
                if self._settings_dialog is win:
                    self._settings_dialog = None
                return
            if self._settings_dialog is win:
                self._settings_dialog = None
            win.destroy()

        def on_select():
            if not win.winfo_exists():
                return
            self.settings_parity_var.set(parity_var.get())
            self.settings_data_var.set(data_var.get())
            self.settings_stop_var.set(stop_var.get())
            self.settings_flow_var.set(normalize_flow_choice(flow_var.get()))
            self._refresh_settings_summary()
            self._mark_port_status_unknown()
            close_dialog()

        def _on_destroy(event):
            # Child teardown also reports Destroy through the toplevel bindtag.
            if str(getattr(event, "widget", "")) != str(win):
                return
            _detach_keep_above()
            if self._settings_dialog is win:
                self._settings_dialog = None

        keeping_above = {"on": False}

        def _keep_above(_event=None):
            # Clicking the main window must not bury the borderless popup.
            if keeping_above["on"] or not win.winfo_exists():
                if not win.winfo_exists():
                    _detach_keep_above()
                return
            keeping_above["on"] = True
            try:
                try:
                    focused = win.focus_get()
                except tk.TclError:
                    focused = None
                if focused is not None and "popdown" in str(focused).lower():
                    try:
                        win.lift()
                    except tk.TclError:
                        pass
                    return
                try:
                    win.lift()
                    win.attributes("-topmost", True)
                    win.focus_force()
                except tk.TclError:
                    pass
            finally:
                keeping_above["on"] = False

        win.protocol("WM_DELETE_WINDOW", close_dialog)
        win.bind("<Destroy>", _on_destroy, add="+")

        # 1px black edge so the popup reads without an OS frame, then the
        # same 3px orange frame as the main window.
        shell = tk.Frame(
            win,
            bg=UI_ORANGE,
            padx=UI_ORANGE_BORDER,
            pady=UI_ORANGE_BORDER,
            highlightthickness=1,
            highlightbackground="#000000",
            highlightcolor="#000000",
            bd=0,
            takefocus=1,
        )
        shell.pack(fill=tk.BOTH, expand=True)
        self._settings_dialog_edge = shell
        inner = tk.Frame(shell, bg=UI_BG, padx=UI_PAD, pady=UI_PAD)
        inner.pack(fill=tk.BOTH, expand=True)

        blue = self._blue_box(inner)
        blue.pack(fill=tk.BOTH, expand=True)

        popup_title = tk.Label(
            blue,
            text="Port Settings",
            bg=UI_HEADER,
            fg="#000000",
            font=self._font_title,
            anchor="w",
        )
        popup_title.pack(anchor="w", pady=(0, UI_GAP))
        self._bind_tip("popup_title", popup_title)

        white = self._white_box(blue)
        white.pack(fill=tk.X)
        white.columnconfigure(0, weight=1)
        white.columnconfigure(1, weight=1)

        def combo_width(values):
            return max(5, max(len(str(value)) for value in values) + 1)

        def labeled_combo(parent, label, var, values):
            cell = tk.Frame(parent, bg="#FFFFFF")
            self._field_label(cell, label, "#FFFFFF").pack(anchor="w")
            wrap, combo = self._outlined_combo(
                cell, var, values, combo_width(values), editable=False
            )
            wrap.pack(anchor="w")
            return cell, combo

        choices = self._settings_choices_for_current_port()
        vars_by_key = {
            "data_bits": data_var,
            "parity": parity_var,
            "stop_bits": stop_var,
            "flow_control": flow_var,
        }
        field_cells = []
        for index, (label, key) in enumerate(SETTINGS_DIALOG_FIELDS):
            row, col = divmod(index, 2)
            padx = (0, UI_GROUP_GAP) if col == 0 else (0, 0)
            shown = [str(item) for item in choices[key]]
            if key == "flow_control":
                shown = [str(item) for item in flow_menu_values(shown)]
            cell, combo = labeled_combo(white, label, vars_by_key[key], shown)
            cell.grid(
                row=row, column=col, sticky="nw", padx=padx, pady=(0, UI_GAP)
            )
            field_cells.append((label, cell))
            self._bind_tip(POPUP_FIELD_TOOLTIPS[key], combo)
        self._settings_dialog_fields = field_cells

        preview_width = self._settings_field_chars()

        select_row = tk.Frame(white, bg="#FFFFFF")
        select_row.grid(row=2, column=0, columnspan=2, sticky="ew")
        _, select_btn = self._flat_button(select_row, "Select", command=on_select)
        select_btn.master.pack(side=tk.RIGHT)
        preview_wrap, preview = self._outlined_entry(
            select_row, preview_var, preview_width, bg=UI_GREEN
        )
        preview_wrap.pack(side=tk.LEFT)
        self._bind_tip("popup_select", select_btn)
        self._bind_tip("popup_new_settings", preview)

        bottom = tk.Frame(blue, bg=UI_HEADER)
        bottom.pack(fill=tk.X, pady=(UI_GAP, 0))
        _, exit_btn = self._flat_button(bottom, "Exit", command=close_dialog)
        exit_btn.master.pack(side=tk.RIGHT)
        applied_wrap, applied = self._outlined_entry(
            bottom, applied_var, preview_width, bg=UI_CURRENT_SETTINGS
        )
        applied_wrap.pack(side=tk.LEFT)
        self._bind_tip("popup_exit", exit_btn)
        self._bind_tip("popup_current_settings", applied)

        _bind_popup_keys(win, on_select, close_dialog)

        win.update_idletasks()
        _center_over_master(win, self.root)
        _present_borderless_popup(win, self.root)
        try:
            keep_above_id["id"] = self.root.bind("<FocusIn>", _keep_above, add="+")
        except tk.TclError:
            keep_above_id["id"] = None

    def _build_bottom_bar(self, parent):
        """Port Status / Device Status inline left; Select then Exit on the right."""
        self._bottom_bar = parent
        parent.configure(height=UI_CONTROL_H, bg=UI_BOTTOM)
        parent.rowconfigure(0, minsize=UI_CONTROL_H, weight=0)
        # labels, port wrap, device wrap (stretch), Select, Exit
        parent.columnconfigure(0, weight=0)
        parent.columnconfigure(1, weight=0)
        parent.columnconfigure(2, weight=0)
        parent.columnconfigure(3, weight=1)
        parent.columnconfigure(4, weight=0)
        parent.columnconfigure(5, weight=0)

        self.port_status_var = tk.StringVar(value=PORT_STATUS_NO_PORTS)
        self.device_status_var = tk.StringVar(value=DEVICE_STATUS_UNIDENTIFIED)
        self.port_message_var = self.port_status_var
        self.device_message_var = self.device_status_var
        self._status_wraps = []

        def status_label(column, text, padx):
            widget = tk.Label(
                parent,
                text=text,
                bg=UI_BOTTOM,
                fg=UI_FG,
                font=self._font_label,
                anchor="w",
            )
            widget.grid(row=0, column=column, sticky="nsw", padx=padx)
            return widget

        self._port_status_caption = status_label(0, "Port:", (0, UI_GAP))
        port_wrap, self.port_status_entry = self._outlined_status_value(
            parent, self.port_status_var
        )
        port_wrap.grid(row=0, column=1, sticky="nsw", padx=(0, UI_GROUP_GAP))
        self._port_status_wrap = port_wrap
        self._status_wraps.append(port_wrap)
        self._size_outlined_status_value(
            self.port_status_entry, port_status_size_samples(OPEN_WAIT_STATUS)
        )

        self._device_status_caption = status_label(2, "Device:", (0, UI_GAP))
        device_wrap, self.device_status_entry = self._outlined_status_value(
            parent, self.device_status_var
        )
        device_wrap.grid(row=0, column=3, sticky="nsew", padx=(0, UI_GROUP_GAP))
        self._device_status_wrap = device_wrap
        self._device_status_group = device_wrap
        self._status_wraps.append(device_wrap)
        self._size_outlined_status_value(
            self.device_status_entry, self._device_status_size_samples()
        )

        select_wrap, self.select_button = self._flat_button(
            parent, "Select", command=self._on_select_port
        )
        self.select_button.configure(state=tk.DISABLED)
        select_wrap.grid(row=0, column=4, sticky="e", padx=(0, UI_GAP))
        exit_wrap, self.exit_button = self._flat_button(
            parent, "Exit", command=self._on_exit
        )
        exit_wrap.grid(row=0, column=5, sticky="e")
        self._select_wrap = select_wrap
        self._exit_wrap = exit_wrap

    def _on_exit(self):
        """Exit button and WM_DELETE_WINDOW. Power down, then the null JSON."""
        try:
            self._power_off_and_release_ports()
        except Exception as exc:
            self._log_power_off_error(None, exc)
        self._print_handoff_json(exit_handoff_payload())
        self._shutdown()

    def _shutdown(self):
        self._drop_pending_open()
        try:
            self._save_window_placement()
        except Exception:
            pass
        self._clear_auto_scans()
        try:
            self._power_off_and_release_ports()
        except Exception:
            pass
        self._release_serial()
        self.root.destroy()

    def _log_power_off_error(self, port, exc):
        where = f"{port} - " if port else ""
        try:
            self._step_log(f"{where}power off failed: {exc}")
        except Exception:
            pass

    def _power_off_and_release_ports(self):
        """Send sequence.power_off for identified ports this app can open.

        Skips a null power_off and any row still marked In Use. Uses the
        baud and frame the port was identified with. One port's error is
        logged and the rest still run. The held port is closed first and
        again at the end, so nothing stays open. A second call only
        releases: Select runs this before its JSON, and shutdown runs it
        again without sending twice.
        """
        if getattr(self, "_power_off_done", False):
            try:
                self._release_serial()
            except Exception:
                pass
            self._held_port = None
            return
        self._power_off_done = True
        try:
            self._release_serial()
        except Exception as exc:
            self._log_power_off_error(getattr(self, "_held_port", None), exc)
        self._held_port = None
        try:
            identified = dict(getattr(self, "_identified_device_by_port", None) or {})
            rows = {}
            for row in getattr(self, "port_data", None) or []:
                if row and len(row) > 1 and row[1]:
                    rows[row[1]] = row
            for port, device in identified.items():
                try:
                    self._send_one_power_off(port, device, rows.get(port))
                except Exception as exc:
                    self._log_power_off_error(port, exc)
        except Exception as exc:
            self._log_power_off_error(None, exc)
        try:
            self._release_serial()
        except Exception:
            pass
        self._held_port = None

    def _power_off_serial_kwargs(self, port, device, row):
        """Baud and frame from the identify result, else the device profile."""
        record = (getattr(self, "_port_bottom_status_by_port", None) or {}).get(port)
        row_baud = row[5] if row and len(row) > 5 else None
        use_record = (
            isinstance(record, dict)
            and record.get("kind") == PORT_STATUS_KIND_IDENTIFIED
            and record.get("baud") not in (None, "")
        )
        if use_record:
            baud = record.get("baud")
            data_bits = record.get("data_bits", 8)
            parity = record.get("parity", "N")
            stop_bits = record.get("stop_bits", 1)
            flow = record.get("flow_control", "None")
        else:
            profile = {}
            opener = getattr(self, "_open_profile", None)
            if callable(opener):
                profile = opener(device, row_baud) or {}
            baud = profile.get("baud") or row_baud
            data_bits = profile.get("bytesize", 8)
            parity = profile.get("parity", "N")
            stop_bits = profile.get("stopbits", 1)
            flow = profile.get("flow_control", "None")
        try:
            baudrate = int(baud)
        except (TypeError, ValueError):
            return None
        if baudrate <= 0:
            return None
        try:
            bytesize = int(data_bits)
        except (TypeError, ValueError):
            bytesize = 8
        if stop_bits in (None, ""):
            stop_bits = 1
        kwargs = {
            "baudrate": baudrate,
            "parity": parity or "N",
            "bytesize": bytesize,
            "stopbits": stop_bits,
            "timeout": POWER_OFF_TIMEOUT_S,
        }
        try:
            kwargs.update(serial_flow_kwargs(flow))
        except Exception:
            pass
        return kwargs

    def _send_one_power_off(self, port, device, row):
        if not port or not isinstance(device, dict):
            return
        if row and row[0] == "In Use":
            return
        sequence = device.get("sequence")
        power_off = sequence.get("power_off") if isinstance(sequence, dict) else None
        if not isinstance(power_off, dict):
            return
        kwargs = self._power_off_serial_kwargs(port, device, row)
        if not kwargs:
            self._log_power_off_error(port, "no identified serial settings")
            return
        try:
            read_timeout = kwargs.pop("timeout", POWER_OFF_TIMEOUT_S)
            with open_for_io(port, read_timeout, **kwargs) as ser:
                _ok, _buf, error, _match = run_sequence_step(
                    ser,
                    power_off,
                    port=port,
                    log=self._step_log,
                    sleep=time.sleep,
                )
            if error:
                self._log_power_off_error(port, error)
        except Exception as exc:
            self._log_power_off_error(port, exc)

    # ------------------------------------------------------------- helpers
    @staticmethod
    def format_baud(baud):
        return format_baud_label(baud)

    def _id_baud_column(self, status, vendor_id, baud):
        """Port ID when no device; baud used to connect when Identified / Open."""
        if baud is not None and status in ("Identified", "Open"):
            return self.format_baud(baud)
        return vendor_id if vendor_id else "Unknown"

    def _identified_connected_text(self, identified_device, device_name=None):
        """Same Identified string for the Connected Device column and Device Status."""
        info = self._device_attributes_for(identified_device)
        return identified_connected_label(info, identified_device, device_name)

    def _driver_or_device_column(
        self, status, device_name, description, vendor_id=None, identified_device=None
    ):
        """Connected Device text. Identified device info survives Open."""
        if identified_device or status == "Identified":
            label = self._identified_connected_text(identified_device, device_name)
            if label:
                return label
        chip = uart_ic_label(match_uart_ic(self._uart_ic_list(), vendor_id))
        if chip:
            return chip
        return description or "Unknown"

    def _uart_ic_list(self):
        return uart_ic_list(getattr(self, "serial_ports", None))

    def _devices_info_list(self):
        return devices_info_list(getattr(self, "devices_info", None))

    def _device_attributes_for(self, device):
        if not device:
            return None
        return match_device_info(
            self._devices_info_list(),
            device.get("manufacturer"),
            device.get("model"),
        )

    def _port_hardware_for(self, port):
        if not port:
            return None
        row = self._port_row(port) if hasattr(self, "_port_row") else None
        vendor_id = row[2] if row else None
        matched = match_uart_ic(self._uart_ic_list(), vendor_id)
        if matched is not None:
            return matched
        return getattr(self, "_matched_port_hardware", None)

    def _hold_select_matches(self, port, device, device_column=""):
        self._matched_device_column = device_column or ""
        self._matched_device_attributes = self._device_attributes_for(device)
        self._matched_port_hardware = self._port_hardware_for(port)

    def _note_scan_identified(self, found_def, name, port):
        """Scan Devices confirmation of the dropdown device clears Identify failures."""
        selected = None
        if getattr(self, "settings_device_var", None) is not None:
            selected = self._device_for_label(self.settings_device_var.get())
        if device_identity_key(found_def) != device_identity_key(selected):
            return
        success = record_identify_success(found_def)
        self._identify_fail_count = success["fail_count"]
        self._identify_fail_key = success["fail_key"]
        self._hold_select_matches(port, found_def, name)

    def _load_data_files(self, *, log_errors=True):
        self.device_definitions, self._devices_load_error = load_device_file(
            DEVICES_JSON
        )
        self.serial_ports, self._serial_ports_error = load_serial_ports_file(
            SERIAL_PORTS_JSON, create_if_missing=True
        )
        self.devices_info, self._devices_info_error = load_devices_info_file(
            DEVICES_INFO_JSON
        )
        if log_errors:
            if self._serial_ports_error:
                self._log(self._serial_ports_error)
            if self._devices_info_error:
                self._log(self._devices_info_error)

    @staticmethod
    def _connected_device_label(device):
        """Identity name: Manufacturer model [- long_description]."""
        return connected_device_label(device)

    @staticmethod
    def _vendor_id_in_list(vendor_id, vendor_ids):
        vid = parse_usb_id(vendor_id)
        if vid is None:
            return False
        return any(parse_usb_id(item) == vid for item in vendor_ids)

    def _cancel_after_id(self, attr):
        after_id = getattr(self, attr, None)
        setattr(self, attr, None)
        if after_id is None:
            return
        root = getattr(self, "root", None)
        cancel = getattr(root, "after_cancel", None)
        if not callable(cancel):
            return
        try:
            cancel(after_id)
        except tk.TclError:
            pass

    def _cancel_auto_port_scan(self):
        self._cancel_after_id("_auto_port_after_id")

    def _cancel_auto_device_scan(self):
        self._cancel_after_id("_auto_device_after_id")

    def _clear_auto_scans(self):
        """Exit/shutdown: uncheck auto-repeat and cancel scheduled loops."""
        self._stop_all_auto_repeat("scan_ports")

    def _stop_all_auto_repeat(self, button):
        in_use, scan_ports, scan_devices = apply_header_button_click(
            self.show_in_use_var.get(),
            self.auto_port_scan_var.get(),
            self.device_scan_var.get(),
            button,
        )
        self._suppress_auto_toggle = True
        try:
            self.show_in_use_var.set(in_use)
            self.auto_port_scan_var.set(scan_ports)
            self.device_scan_var.set(scan_devices)
        finally:
            self._suppress_auto_toggle = False
        self._cancel_auto_port_scan()
        self._cancel_auto_device_scan()
        self._device_scan_after_port = False
        self._device_scan_enabled = bool(scan_devices)

    def _refresh_settings_port_list(self):
        current = self._selected_port()
        known = {entry[1] for entry in (self.port_data or ())}
        held = getattr(self, "_held_port", None)
        if current and current not in known and current != held:
            current = None
        visible_rows = visible_tree_rows(
            self.port_data,
            self._include_in_use_ports(),
            extra=(current, self._held_port),
        )
        ports = dropdown_ports(
            [(entry[0], entry[1]) for entry in self.port_data],
            self._include_in_use_ports(),
            extra=(current, self._held_port),
        )
        values = port_combo_values(visible_rows, ports)
        drivers = {port: self._manual_driver_for(port) for port in values}
        display_values = list(manual_port_dropdown_values(values, drivers))
        self._manual_port_by_label = manual_port_label_map(
            ((port, drivers.get(port)) for port in values)
        )
        combo = getattr(self, "settings_port_combo", None)
        if combo is not None:
            combo["values"] = display_values
        if not values:
            display = format_port_display(port_combo_display(values, current))
            if self.settings_port_var.get() != display:
                self.settings_port_var.set(display)
            else:
                self._sync_port_selection_ui()
            self._show_bottom_port_status(None)
            self._refresh_identified_device_message()
            return
        if current in values:
            display = format_port_display(current)
            if self.settings_port_var.get() != display:
                self.settings_port_var.set(display)
            else:
                self._sync_port_selection_ui()
            return
        first = visible_rows[0][1] if visible_rows else None
        if first not in values:
            first = None
        self.settings_port_var.set(
            format_port_display(port_combo_display(values, first))
        )

    def _log(self, msg, *, end="\n"):
        """Blank line, then the message."""
        with self._log_lock:
            print()
            print(msg, end=end, flush=True)

    def _log_cont(self, msg, *, end="\n"):
        """Continue the current message (no extra blank line)."""
        with self._log_lock:
            print(msg, end=end, flush=True)

    # ----------------------------------------------------- scan / refresh
    def start_initial_scan(self):
        self._log("Starting initial scan...")
        # One device scan after this first port scan, even if the box is off.
        self._startup_device_scan_pending = True
        self.scan_ports(full=True)
        if self.auto_port_scan_var.get():
            self.start_auto_port_scan()

    def scan_ports(self, *, full=False):
        """Start a port scan on a background thread."""
        if self._device_scan_running:
            self._log("Port scan paused (device scan running).")
            return
        if not self._port_scan_lock.acquire(blocking=False):
            self._log("Port scan already in progress, skipping.")
            return
        self._port_scan_running = True
        self._port_scan_full = full
        self._set_automated_scanning(True)
        threading.Thread(target=self._scan_ports_worker, daemon=True).start()

    def _comports_by_device(self):
        comports = list(list_ports.comports())
        return comports, {p.device: p for p in comports}

    def _scan_ports_worker(self):
        full = self._port_scan_full
        fast = self.auto_port_scan_var.get() and not full
        self._log("Scanning ports..." + (" (fast)" if fast else ""), end="")
        header_open = True

        def close_header():
            nonlocal header_open
            if header_open:
                print(" Done", flush=True)
                header_open = False

        try:
            comports, by_device = self._comports_by_device()
            current_ports = set(by_device)
            known_ports = set(self.known_ports)
            port_data = list(self.port_data)
            now_ms = int(time.monotonic() * 1000)
            ports_unchanged = current_ports == known_ports
            recheck_known, finish_early = auto_port_scan_plan(
                fast=fast,
                ports_unchanged=ports_unchanged,
                now_ms=now_ms,
                last_recheck_ms=getattr(self, "_last_status_recheck_ms", None),
                interval_ms=AUTO_STATUS_RECHECK_MS,
            )
            if finish_early:
                # Same OS ports, and the 5s Available/In Use probe is not due.
                self.root.after(0, self._finish_port_scan)
                return

            new_ports = current_ports - known_ports
            known_ports = current_ports
            port_data = [entry for entry in port_data if entry[1] in current_ports]

            status_changes = []
            if not fast:
                self._last_status_recheck_ms = now_ms
                for index, entry in enumerate(port_data):
                    status, port, vendor_id, device_name, description, baud = entry
                    if self._is_held_open_port(port, status):
                        close_header()
                        self._log_skipped_open(port, vendor_id)
                        continue
                    if status == "Identified":
                        # Keep Identified until device scan demotes
                        continue
                    is_accessible = self._port_available_for_scan(port)
                    updated_status = "Available" if is_accessible else "In Use"
                    port_data[index] = (
                        updated_status,
                        port,
                        vendor_id,
                        device_name,
                        description,
                        baud if updated_status == "Identified" else None,
                    )
            elif recheck_known:
                # At most every AUTO_STATUS_RECHECK_MS. Do not probe Open
                # (full/manual scans still log "Skipped, port is Open") or
                # Identified rows. Log only a status that actually changes.
                self._last_status_recheck_ms = now_ms
                port_data, status_changes = self._recheck_known_port_status(port_data)
                for port, old_status, new_status in status_changes:
                    close_header()
                    self._log(port_status_change_message(port, old_status, new_status))

            priority_ports = []
            for port_info in comports:
                if port_info.device not in new_ports:
                    continue
                close_header()
                self._log(f"Testing new port: {port_info.device}")
                status = (
                    "In Use"
                    if not self._port_available_for_scan(port_info.device)
                    else "Available"
                )
                vendor_id = format_vid_pid(port_info.vid, port_info.pid)
                description = port_info.description or "Unknown"
                self._log(
                    f"Adding new port: {port_info.device}, Status: {status}, "
                    f"ID: {vendor_id}, Description: {description}"
                )
                port_data.append(
                    (status, port_info.device, vendor_id, None, description, None)
                )
                if (
                    status == "Available"
                    and not self._is_held_open_port(port_info.device, status)
                    and self._device_scan_box_on()
                ):
                    priority_ports.append(port_info.device)

            self._pending_priority_ports = priority_ports

            if not auto_scan_should_publish(fast, ports_unchanged, status_changes):
                self.root.after(0, self._finish_port_scan)
                return

            self.root.after(
                0,
                lambda: self._apply_port_scan_result(known_ports, port_data),
            )
        except Exception as e:
            close_header()
            self._log(f"Port scan failed: {e}")
            self.root.after(0, self._finish_port_scan)
        finally:
            self._hide_scanning_port()
            if header_open:
                print(" Done", flush=True)

    def _apply_port_scan_result(self, known_ports, port_data):
        self._close_if_open_port_missing(known_ports)
        self.known_ports = known_ports
        self.port_data = port_data
        self._identified_device_by_port = {
            port: device
            for port, device in self._identified_device_by_port.items()
            if port in known_ports
        }
        self._port_bottom_status_by_port = {
            port: status
            for port, status in self._port_bottom_status_by_port.items()
            if port in known_ports
        }
        self.update_ports_from_data()
        self._refresh_settings_port_list()
        self._finish_port_scan()

    def _device_scan_box_on(self):
        """Scan Devices checkbox, safe to read from the device-scan thread.

        The worker must not call Tk. The main thread copies the checkbox
        into _device_scan_enabled. A bare test app that only sets the var
        still works.
        """
        if hasattr(self, "_device_scan_enabled"):
            return bool(self._device_scan_enabled)
        return self._checkbox_is_on(getattr(self, "device_scan_var", None))

    def _finish_port_scan(self):
        self._set_automated_scanning(False)
        self._port_scan_running = False
        if self._port_scan_lock.locked():
            self._port_scan_lock.release()
        started = False
        if self._device_scan_after_port:
            self._device_scan_after_port = False
            if (
                self._checkbox_is_on(getattr(self, "device_scan_var", None))
                and not self._device_scan_running
            ):
                self.scan_available_ports()
                started = True
        if getattr(self, "_startup_device_scan_pending", False):
            box_on = self._checkbox_is_on(getattr(self, "device_scan_var", None))
            # The auto loop already has this pass, or a scan it started is
            # still running. Do not probe the same ports twice back-to-back.
            if started or (self._device_scan_running and box_on):
                self._startup_device_scan_pending = False
            elif not self._device_scan_running:
                self._startup_device_scan_pending = False
                # One pass. Do not check the box or arm the 1 s repeat.
                self.scan_available_ports()

    def _recheck_known_port_status(self, port_data):
        """Probe known Available / In Use rows. Never opens an Open port."""
        held = getattr(self, "_held_port", None)
        skip = (held,) if held else ()
        targets = known_ports_to_probe(port_data, skip)
        availability = {}
        for port in targets:
            availability[port] = bool(self._port_available_for_scan(port))
        return apply_known_port_availability(port_data, availability, skip)

    def _port_available_windows(self, port_name):
        try:
            ser = open_serial_idle_dtr(port_name, timeout=PORT_OPEN_TIMEOUT)
            ser.close()
            return True
        except (serial.SerialException, OSError):
            return False

    def _port_available_posix(self, port_name):
        """Short probe, then Linux-only busy checks. The probe keeps no lock."""
        try:
            ser = open_serial_idle_dtr(
                port_name, timeout=PORT_OPEN_TIMEOUT, lock=False
            )
        except (serial.SerialException, OSError):
            return False
        flock_busy = False
        try:
            if sys.platform.startswith("linux"):
                fd = serial_fileno(ser)
                if fd is not None:
                    try:
                        flock_busy = _linux_flock_busy(fd)
                    except OSError:
                        flock_busy = False
        finally:
            ser.close()
        if flock_busy:
            return False
        if not sys.platform.startswith("linux"):
            return True
        if port_held_by_lock_file(port_name):
            return False
        if other_process_holds_device(port_name):
            return False
        return True

    def is_port_available(self, port_name):
        """True when the port is free. Windows stays an open-and-close probe.

        Linux is In Use when that probe fails, a non-blocking flock fails,
        a live LCK.. file exists, or another process has the device open.
        The probe passes lock=False and does not leave flock or TIOCEXCL set.
        A port this app already holds is not probed (see _is_held_open_port).
        """
        if os.name != "posix":
            return self._port_available_windows(port_name)
        return self._port_available_posix(port_name)

    def update_ports_from_data(self):
        self._refresh_in_use_button_label()
        selected = self._selected_port()
        extra = (selected, self._held_port)
        self.tree.delete(*self.tree.get_children())
        rows = visible_tree_rows(self.port_data, self._include_in_use_ports(), extra=extra)
        identified_map = getattr(self, "_identified_device_by_port", None) or {}
        for status, port, vendor_id, device_name, description, baud in rows:
            id_baud = self._id_baud_column(status, vendor_id, baud)
            connected = self._driver_or_device_column(
                status,
                device_name,
                description,
                vendor_id,
                identified_map.get(port),
            )
            # Same rule as Close: bold only when this port has an identified
            # device. A stale Identified status with no device stays regular.
            tags = (
                ("identified",)
                if status == "Identified" and identified_map.get(port)
                else ()
            )
            self.tree.insert(
                "",
                tk.END,
                iid=port,
                values=(status, format_port_display(port), id_baud, connected),
                tags=tags,
            )
        self._fit_fixed_tree_columns()
        self._fit_tree_host()
        target = selected if selected and self.tree.exists(selected) else None
        if target is None:
            children = self.tree.get_children()
            target = children[0] if children else None
        if target:
            self._highlight_tree_port(target)

    # ---------------------------------------------------- device identify
    def _catalog_device_same_as(self, stored, definitions):
        """Current catalog entry with the same manufacturer and model."""
        if not isinstance(stored, dict):
            return None
        manufacturer = stored.get("manufacturer") or ""
        model = stored.get("model") or ""
        if not manufacturer and not model:
            return None
        for device in self._canonical_devices(definitions):
            if (device.get("manufacturer") or "") == manufacturer and (
                device.get("model") or ""
            ) == model:
                return device
        return None

    def _device_already_on_port(self, port, vendor_id, product_id, definitions):
        """Identified device for this port when it still matches the port IDs.

        Prefers the current catalog row (so a reloaded ping block is used).
        """
        stored = (getattr(self, "_identified_device_by_port", None) or {}).get(port)
        if not isinstance(stored, dict):
            return None
        device = self._catalog_device_same_as(stored, definitions)
        if device is None:
            device, error = migrate_device(stored)
            if error or device is None:
                return None
        if not device_matches_ids(device, vendor_id, product_id):
            return None
        return device

    def _ping_baud(self, device, baud):
        """Baud the device was identified at, else the first listed baud."""
        try:
            if baud not in (None, ""):
                value = int(baud)
                if value > 0:
                    return value
        except (TypeError, ValueError):
            pass
        rates = baud_rates_for_device(device)
        return rates[0] if rates else None

    def _run_ping(self, port, device, baud):
        """Open with the device's serial parameters and run sequence.ping only.

        Same open as identify (open_serial_idle_dtr): the device's flow
        control is applied (RTS/CTS sets rtscts), and DTR is driven to idle
        HIGH before and after open unless DTR is the handshake line. DTR is
        not pulsed low. Returns True when the ping block passes.
        """
        sequence = device.get("sequence") if isinstance(device, dict) else None
        ping = sequence.get("ping") if isinstance(sequence, dict) else None
        if not isinstance(ping, dict):
            return False
        baudrate = self._ping_baud(device, baud)
        if not baudrate:
            return False
        profile = self._open_profile(device, baudrate)
        try:
            with open_for_io(
                port,
                2,
                baudrate=baudrate,
                parity=profile.get("parity", "N"),
                stopbits=profile.get("stopbits", 1),
                bytesize=profile.get("bytesize", 8),
                **serial_flow_kwargs(profile.get("flow_control", "None")),
            ) as ser:
                ok, _buf, _error, _match = run_sequence_step(
                    ser, ping, port=port, log=self._step_log, sleep=time.sleep
                )
            return bool(ok)
        except (serial.SerialException, OSError, KeyError, ValueError):
            return False

    def _ping_if_already_identified(
        self, port, vendor_id, product_id, definitions, row_status, baud
    ):
        """Ping an already-Identified port. Return the device when ping passes.

        None means the caller should run the full sequence: the row is not
        Identified as this device, the device has no ping, or ping failed.
        A failed ping logs PING_FAIL_LOG. A pass logs PING_OK_LOG. No ping
        block logs nothing.
        """
        if row_status != "Identified":
            return None
        device = self._device_already_on_port(
            port, vendor_id, product_id, definitions
        )
        if device is None:
            return None
        sequence = device.get("sequence")
        if not isinstance(sequence, dict):
            return None
        ping = sequence.get("ping")
        if not isinstance(ping, dict):
            return None
        ok = self._run_ping(port, device, baud)
        self._scan_print(PING_OK_LOG if ok else PING_FAIL_LOG)
        return device if ok else None

    def identify_device(self, port, vendor_id, product_id=None):
        label, baud, _device = self._identify_device_with_defs(
            port, vendor_id, self.device_definitions, product_id
        )
        return label, baud

    def _canonical_devices(self, device_definitions):
        raw = []
        if isinstance(device_definitions, dict):
            raw = device_definitions.get("devices") or []
        devices = []
        for item in raw:
            migrated, error = migrate_device(item)
            if migrated is not None and not error:
                devices.append(migrated)
        return devices

    def _identify_device_with_defs(
        self, port, vendor_id, device_definitions, product_id=None
    ):
        """Return (device_column_text_or_None, baud_or_None, device_or_None).

        Ports are the caller's outer loop. Here every device (devices.json
        order) is finished, including every baud, before returning. A match
        stops further bauds for that device only; the first match is kept.
        """
        found_label = None
        found_baud = None
        found_device = None
        for device in self._canonical_devices(device_definitions):
            profiles = serial_profiles(device)
            controller_id = self._scan_controller_id_text(
                device, vendor_id, product_id
            )
            if not device_matches_ids(device, vendor_id, product_id):
                profile = profiles[0] if profiles else {}
                self._log_identify_attempt(
                    device,
                    profile.get("baud"),
                    self._frame_from_profile(profile),
                    controller_id,
                    skipped_vid_pid=True,
                )
                continue
            for profile in profiles:
                baud = profile.get("baud")
                frame = self._frame_from_profile(profile)
                self._show_identifying_device(device, port, baud)
                try:
                    try:
                        # Scan probes use the paired data/parity/stop/flow.
                        with open_for_io(
                            port,
                            2,
                            baudrate=baud,
                            parity=profile.get("parity", "N"),
                            stopbits=profile.get("stopbits", 1),
                            bytesize=profile.get("bytesize", 8),
                            **serial_flow_kwargs(profile.get("flow_control", "None")),
                        ) as ser:
                            match, reply, probe_error = self._probe_match(ser, device)
                            if probe_error:
                                self._log_identify_attempt(
                                    device,
                                    baud,
                                    frame,
                                    controller_id,
                                    error=probe_error,
                                )
                                continue
                            if match:
                                self._log_identify_attempt(
                                    device, baud, frame, controller_id, matched=True
                                )
                                if found_device is None:
                                    found_label = format_device_column(
                                        device, match.groupdict()
                                    )
                                    found_baud = baud
                                    found_device = device
                                break
                            self._log_identify_attempt(
                                device, baud, frame, controller_id, reply=reply
                            )
                    except (serial.SerialException, OSError, KeyError, ValueError) as exc:
                        self._log_identify_attempt(
                            device, baud, frame, controller_id, error=exc
                        )
                        continue
                finally:
                    self._hide_identifying_device()
        return found_label, found_baud, found_device

    def scan_available_ports(self):
        if not self._device_scan_lock.acquire(blocking=False):
            self._log("Device scan already in progress, skipping.")
            return
        self._device_scan_running = True
        threading.Thread(target=self._scan_devices_worker, daemon=True).start()

    def _scan_devices_worker(self):
        self._log(DEVICE_SCANNING)
        try:
            device_definitions = self.device_definitions
            _listed, by_device = self._comports_by_device()
            if not isinstance(by_device, dict):
                by_device = {}
            queue = self._device_scan_queue()
            seen = {entry[1] for entry, _priority in queue}
            index = 0
            while index < len(queue):
                # Open unchecked the boxes: do not start another port.
                # A startup one-shot that began with the box already off
                # keeps going unless Open set this flag.
                if self._device_scan_halted():
                    break
                entry, priority = queue[index]
                index += 1
                outcome = self._probe_listed_port(entry, by_device, device_definitions)
                self._publish_device_probe(entry, outcome)
                # Finish the probe already in progress, then stop. This
                # covers ports that are not a priority new-port; the old
                # priority-only break left those running and delayed Open.
                if self._device_scan_halted():
                    break
                # A new port was just identified (or missed). Keep going only
                # while Scan Devices is still on.
                if priority and not self._device_scan_box_on():
                    break
                newcomers = self._discover_new_ports(seen, by_device)
                if newcomers:
                    queue = (
                        queue[:index]
                        + [(row, True) for row in newcomers]
                        + queue[index:]
                    )
            self._log_cont(DEVICE_SCAN_DONE)
            self.root.after(0, self._complete_device_scan_ui)
        except Exception as e:
            self._log_cont(f"Device scan failed: {e}")
            self.root.after(0, self._finish_device_scan)

    def _device_scan_queue(self):
        """Ports to probe. New ports found while the box is on go first."""
        port_data = list(self.port_data or [])
        if not self._device_scan_box_on():
            self._pending_priority_ports = []
            return [(entry, False) for entry in port_data]
        names = []
        for name in list(getattr(self, "_pending_priority_ports", None) or []):
            if name not in names:
                names.append(name)
        self._pending_priority_ports = []
        by_name = {}
        for entry in port_data:
            by_name.setdefault(entry[1], entry)
        queued = []
        seen = set()
        for name in names:
            entry = by_name.get(name)
            if entry is None:
                continue
            status = entry[0]
            if status in ("In Use", "Open") or self._is_held_open_port(entry[1], status):
                continue
            queued.append((entry, True))
            seen.add(name)
        for entry in port_data:
            if entry[1] in seen:
                continue
            queued.append((entry, False))
        return queued

    def _probe_listed_port(self, entry, by_device, device_definitions):
        """Probe one row. Return an outcome for the main thread, or None."""
        status, port, vendor_id, _device_name, _description, baud = entry
        p = by_device.get(port) if isinstance(by_device, dict) else None
        vid = p.vid if p and p.vid is not None else vendor_id
        pid = p.pid if p and p.pid is not None else None
        if status == "In Use":
            self._log_port_header(port, vid, pid)
            self._log_cont("  skipped (In Use)")
            return None
        if self._is_held_open_port(port, status):
            self._log_skipped_open(port, vid, pid)
            return None
        if status not in ("Available", "Identified"):
            return None
        self._log_port_header(port, vid, pid)
        if (
            self._ping_if_already_identified(
                port, vid, pid, device_definitions, status, baud
            )
            is not None
        ):
            return None
        identified_device, found_baud, found_def = self._identify_device_with_defs(
            port, vid, device_definitions, pid
        )
        if identified_device:
            return {
                "kind": "identified",
                "result": (identified_device, found_baud, found_def),
            }
        if status == "Identified":
            return {"kind": "demote"}
        return {"kind": "miss"}

    def _discover_new_ports(self, seen, by_device):
        """Ports that showed up since this scan started.

        Only while Scan Devices is on. In Use is logged and shown, not
        identified. The app's Open port is not opened. Available ports are
        returned so the caller probes them before the rest of the queue.
        A new port is not Identified yet, so the probe is the full sequence.
        """
        if not self._device_scan_box_on():
            return []
        try:
            comports, fresh = self._comports_by_device()
        except Exception:
            return []
        if isinstance(fresh, dict) and isinstance(by_device, dict):
            by_device.update(fresh)
        found = []
        for port_info in comports or []:
            name = getattr(port_info, "device", None)
            if not name or name in seen:
                continue
            vid = getattr(port_info, "vid", None)
            pid = getattr(port_info, "pid", None)
            if self._is_held_open_port(name, None):
                self._log_skipped_open(name, vid, pid)
                seen.add(name)
                continue
            try:
                available = bool(self.is_port_available(name))
            except Exception:
                available = False
            status = "Available" if available else "In Use"
            vendor_id = format_vid_pid(vid, pid)
            description = getattr(port_info, "description", None) or "Unknown"
            entry = (status, name, vendor_id, None, description, None)
            seen.add(name)
            if status == "In Use":
                self._log_port_header(name, vid, pid)
                self._log_cont("  skipped (In Use)")
                self._publish_device_probe(entry, {"kind": "add"})
                continue
            found.append(entry)
        return found

    def _publish_device_probe(self, entry, outcome):
        """Queue one row update on the Tk thread. Skip a no-op miss."""
        if not outcome:
            return
        if outcome.get("kind") == "miss":
            # Existing Available row already shows the miss. A port that was
            # not in the list still needs a row.
            known = {row[1] for row in (self.port_data or [])}
            if entry[1] in known:
                return
        self.root.after(
            0,
            lambda e=entry, o=dict(outcome): self._apply_one_device_scan_result(e, o),
        )

    def _remember_known_port(self, port):
        known = set(getattr(self, "known_ports", None) or ())
        if port:
            known.add(port)
        self.known_ports = known

    def _apply_one_device_scan_result(self, entry, outcome):
        """Main thread: show this port's Identified or miss result now."""
        kind = (outcome or {}).get("kind")
        if kind not in ("add", "identified", "demote", "miss"):
            return
        status, port, vendor_id, device_name, description, baud = entry
        rows = list(self.port_data or [])
        idx = next((i for i, row in enumerate(rows) if row[1] == port), None)
        if kind == "add":
            if idx is None:
                rows.append(entry)
                self._remember_known_port(port)
                self.port_data = rows
                self.update_ports_from_data()
            return
        if kind == "miss":
            if idx is None:
                rows.append(("Available", port, vendor_id, None, description, None))
                self._remember_known_port(port)
                self.port_data = rows
                self.update_ports_from_data()
            return
        if idx is None:
            base_port, base_vid, base_desc = port, vendor_id, description
        else:
            _status, base_port, base_vid, _name, base_desc, _baud = rows[idx]
        if kind == "demote":
            self._set_identified_device(port, None)
            self._store_bottom_port_status(port, PORT_STATUS_KIND_SELECTED)
            new_row = ("Available", base_port, base_vid, None, base_desc, None)
        else:
            name, found_baud, found_def = outcome["result"]
            self._set_identified_device(port, found_def)
            self._select_worked_entry(port, found_def, found_baud)
            self._note_scan_identified(found_def, name, port)
            self._store_bottom_port_status(
                port,
                PORT_STATUS_KIND_IDENTIFIED,
                **bottom_port_status_fields_from_device(found_def, found_baud),
            )
            new_row = ("Identified", base_port, base_vid, name, base_desc, found_baud)
        if idx is None:
            rows.append(new_row)
            self._remember_known_port(port)
        else:
            rows[idx] = new_row
        self.port_data = rows
        self.update_ports_from_data()
        self._refresh_identified_device_message()

    def _complete_device_scan_ui(self):
        self.update_ports_from_data()
        self._refresh_identified_device_message()
        self._finish_device_scan()

    def _finish_device_scan(self):
        self._device_scan_running = False
        if self._device_scan_lock.locked():
            self._device_scan_lock.release()
        # Port scan finished while manual Identify held the worker. Run the
        # startup pass now. The box being on means the auto loop owns it.
        if not getattr(self, "_startup_device_scan_pending", False):
            return
        self._startup_device_scan_pending = False
        if not self._checkbox_is_on(getattr(self, "device_scan_var", None)):
            self.scan_available_ports()

    def retest_available_ports(self):
        """One-shot: refresh port availability + identify devices."""
        if self._device_scan_running:
            self._log("Device scan already in progress, skipping retest.")
            return
        if not self._port_scan_lock.acquire(blocking=False):
            self._log("Port scan already in progress, skipping retest.")
            return
        self._port_scan_running = True
        self._device_scan_running = True
        self._device_scan_after_port = False
        self._set_automated_scanning(True)
        threading.Thread(target=self._retest_ports_worker, daemon=True).start()

    def _retest_ports_worker(self):
        self._log(DEVICE_SCANNING)
        try:
            device_definitions, load_error = load_device_file(DEVICES_JSON)
            serial_ports, uart_error = load_serial_ports_file(
                SERIAL_PORTS_JSON, create_if_missing=True
            )
            devices_info, info_error = load_devices_info_file(DEVICES_INFO_JSON)

            comports, by_device = self._comports_by_device()
            known_ports = set(by_device)
            port_data = []
            identified_map = {}
            held = self._held_port
            held_entry = next(
                (entry for entry in self.port_data if entry[1] == held),
                None,
            )

            for port_info in comports:
                existing = next(
                    (entry for entry in self.port_data if entry[1] == port_info.device),
                    None,
                )
                row_status = existing[0] if existing else None
                if self._is_held_open_port(port_info.device, row_status):
                    keep = existing if existing is not None else held_entry
                    if keep is not None:
                        port_data.append(keep)
                        if port_info.device in self._identified_device_by_port:
                            identified_map[port_info.device] = (
                                self._identified_device_by_port[port_info.device]
                            )
                    self._log_skipped_open(
                        port_info.device, port_info.vid, port_info.pid
                    )
                    continue
                status = (
                    "In Use"
                    if not self.is_port_available(port_info.device)
                    else "Available"
                )
                vendor_id = format_vid_pid(port_info.vid, port_info.pid)
                match_vid = port_info.vid if port_info.vid is not None else vendor_id
                match_pid = port_info.pid
                description = port_info.description or "Unknown"
                device_name = None
                baud = None
                found_def = None
                self._log_port_header(port_info.device, match_vid, match_pid)
                if status == "In Use":
                    self._log_cont("  skipped (In Use)")
                else:
                    pinged = self._ping_if_already_identified(
                        port_info.device,
                        match_vid,
                        match_pid,
                        device_definitions,
                        row_status,
                        existing[5] if existing else None,
                    )
                    if pinged is not None:
                        status = "Identified"
                        device_name = existing[3] if existing else None
                        baud = existing[5] if existing else None
                        found_def = pinged
                    else:
                        identified, found_baud, found_def = self._identify_device_with_defs(
                            port_info.device, match_vid, device_definitions, match_pid
                        )
                        if identified:
                            status = "Identified"
                            device_name = identified
                            baud = found_baud
                        else:
                            found_def = None
                port_data.append(
                    (
                        status,
                        port_info.device,
                        vendor_id,
                        device_name,
                        description,
                        baud,
                    )
                )
                if found_def is not None:
                    identified_map[port_info.device] = found_def

            self._log_cont(DEVICE_SCAN_DONE)
            self.root.after(
                0,
                lambda: self._apply_retest_result(
                    device_definitions,
                    known_ports,
                    port_data,
                    load_error,
                    identified_map,
                    serial_ports,
                    uart_error,
                    devices_info,
                    info_error,
                ),
            )
        except Exception as e:
            self._log_cont(f"Device scan failed: {e}")
            self.root.after(0, self._finish_retest_scan)

    def _apply_retest_result(
        self,
        device_definitions,
        known_ports,
        port_data,
        load_error=None,
        identified_map=None,
        serial_ports=None,
        uart_error=None,
        devices_info=None,
        info_error=None,
    ):
        self.device_definitions = device_definitions
        self._devices_load_error = load_error
        if serial_ports is not None:
            self.serial_ports = serial_ports
            self._serial_ports_error = uart_error
            if uart_error:
                self._log(uart_error)
        if devices_info is not None:
            self.devices_info = devices_info
            self._devices_info_error = info_error
            if info_error:
                self._log(info_error)
        self._close_if_open_port_missing(known_ports)
        self._identified_device_by_port = dict(identified_map or {})
        for port, found_def in self._identified_device_by_port.items():
            name = ""
            found_baud = None
            for entry in port_data:
                if entry[1] == port:
                    name = entry[3] or ""
                    found_baud = entry[5]
                    break
            self._note_scan_identified(found_def, name, port)
            self._store_bottom_port_status(
                port,
                PORT_STATUS_KIND_IDENTIFIED,
                **bottom_port_status_fields_from_device(found_def, found_baud),
            )
        self._refresh_device_ui(apply_baud=not self._held_port)
        selected_port = None
        if getattr(self, "settings_port_var", None) is not None:
            try:
                selected_port = self._selected_port()
            except (AttributeError, TypeError, tk.TclError):
                selected_port = None
        if selected_port and selected_port in (self._identified_device_by_port or {}):
            found_baud = None
            for entry in port_data:
                if entry[1] == selected_port:
                    found_baud = entry[5]
                    break
            self._select_device_entry(
                self._identified_device_by_port[selected_port],
                baud=found_baud,
            )
        elif not selected_port and self._identified_device_by_port:
            last_port = next(reversed(list(self._identified_device_by_port)))
            found_baud = None
            for entry in port_data:
                if entry[1] == last_port:
                    found_baud = entry[5]
                    break
            self._select_device_entry(
                self._identified_device_by_port[last_port],
                baud=found_baud,
            )
        self.known_ports = known_ports
        self.port_data = port_data
        self.update_ports_from_data()
        self._refresh_settings_port_list()
        if load_error:
            self._set_message_lines(device_text=load_error)
        else:
            self._refresh_identified_device_message()
        self._finish_retest_scan()

    def _finish_retest_scan(self):
        self._device_scan_after_port = False
        # Retest already identified devices. Do not run the startup pass too.
        self._startup_device_scan_pending = False
        self._finish_port_scan()
        self._finish_device_scan()

    # ------------------------------------------------------ control handlers
    def toggle_ports_in_use(self):
        if self._suppress_auto_toggle:
            return
        self._log(f"'In Use' checkbox toggled: {self.show_in_use_var.get()}")
        self.update_ports_from_data()
        self._refresh_settings_port_list()

    def toggle_auto_port_scan(self):
        if self._suppress_auto_toggle:
            return
        self._log(f"'Scan Ports' checkbox toggled: {self.auto_port_scan_var.get()}")
        if self.auto_port_scan_var.get():
            self.start_auto_port_scan()
        else:
            self._cancel_auto_port_scan()
        self._publish_automated_label()

    def toggle_device_scan(self):
        if self._suppress_auto_toggle:
            return
        self._device_scan_enabled = self._checkbox_is_on(self.device_scan_var)
        self._log(f"'Scan Devices' checkbox toggled: {self.device_scan_var.get()}")
        if self.device_scan_var.get():
            self.start_device_scan()
        else:
            self._device_scan_after_port = False
            self._cancel_auto_device_scan()
            # Leave Identified rows as-is; just stop auto
        self._publish_automated_label()

    def start_auto_port_scan(self):
        if not self.auto_port_scan_var.get():
            self._auto_port_after_id = None
            return
        if self._device_scan_running:
            self._auto_port_after_id = self.root.after(
                AUTO_PORT_SCAN_MS, self.start_auto_port_scan
            )
            return
        if not self._port_scan_running:
            self.scan_ports(full=False)
        self._auto_port_after_id = self.root.after(
            AUTO_PORT_SCAN_MS, self.start_auto_port_scan
        )

    def start_device_scan(self):
        if not self.device_scan_var.get():
            self._auto_device_after_id = None
            return
        if not self._device_scan_running and not self._device_scan_after_port:
            if self.auto_port_scan_var.get():
                self._device_scan_after_port = True
                if not self._port_scan_running:
                    self.scan_ports(full=False)
            else:
                self.scan_available_ports()
        self._auto_device_after_id = self.root.after(
            AUTO_DEVICE_SCAN_MS, self.start_device_scan
        )

    def on_in_use_button(self):
        """Check In Use, stop Scan Ports auto-repeat, then one-shot refresh."""
        self._log("In Use button clicked")
        self._stop_all_auto_repeat("in_use")
        self.update_ports_from_data()
        self._refresh_settings_port_list()
        self.scan_ports(full=True)

    def on_scan_ports_button(self):
        self._log("Scan Ports button clicked")
        self._stop_all_auto_repeat("scan_ports")
        self.scan_ports(full=True)

    def on_scan_devices_button(self):
        self._log("Scan Devices button clicked")
        self._stop_all_auto_repeat("scan_devices")
        self.retest_available_ports()


if __name__ == "__main__":
    set_windows_app_user_model_id()
    root = tk.Tk()
    app = SerialPortApp(root)
    root.mainloop()
