"""Hover tips for the Serial Port Selector.

All tip copy lives in ``TOOLTIPS``. ``Tooltip`` draws one pale-yellow window
after a short hover delay. Widget code passes a key, not a sentence.
"""

from __future__ import annotations

import sys
import tkinter as tk

TOOLTIP_DELAY_MS = 500
TOOLTIP_BG = "#FFFFE1"
TOOLTIP_BORDER = "#000000"
TOOLTIP_FONT = ("Segoe UI", 9)
TOOLTIP_WRAPLENGTH = 360
TOOLTIP_OFFSET_X = 14
TOOLTIP_OFFSET_Y = 18

# Display strips these if a tip (or a callable that picks checkbox vs button
# mode) still carries the deck's column label.
_TIP_PREFIXES = ("Checkbox: ", "Button: ")

# Grayed Open/Close/In Use still shows its tip; the sentence explains the gray.
SHOW_WHEN_DISABLED = frozenset({"open_button"})

# Port Settings dialog field key -> TOOLTIPS key.
POPUP_FIELD_TOOLTIPS = {
    "data_bits": "popup_data_bits",
    "parity": "popup_parity",
    "stop_bits": "popup_stop_bits",
    "flow_control": "popup_flow",
}

TOOLTIPS = {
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


def resolve_tooltip_text(text):
    """Text to draw. Callables run now. A leading Checkbox/Button label is dropped."""
    for _ in range(5):
        if not callable(text):
            break
        text = text()
    if text is None:
        return ""
    text = str(text)
    for prefix in _TIP_PREFIXES:
        if text.startswith(prefix):
            return text[len(prefix) :]
    return text


def widget_is_disabled(widget):
    """True when the control is disabled right now (readonly is not disabled)."""
    try:
        if not widget.winfo_exists():
            return True
    except tk.TclError:
        return True
    try:
        instate = getattr(widget, "instate", None)
        if callable(instate) and instate(["disabled"]):
            return True
    except tk.TclError:
        return True
    try:
        state = widget.cget("state")
    except tk.TclError:
        return False
    if isinstance(state, (tuple, list)):
        return "disabled" in {str(item) for item in state}
    return str(state) == str(tk.DISABLED)


def clamp_tooltip_origin(x, y, width, height, screen_w, screen_h):
    """Keep the tip rectangle on screen. ``x, y`` are the preferred top-left."""
    width = max(int(width), 1)
    height = max(int(height), 1)
    screen_w = max(int(screen_w), 1)
    screen_h = max(int(screen_h), 1)
    x = int(x)
    y = int(y)
    if x + width > screen_w:
        x = screen_w - width
    if y + height > screen_h:
        y = screen_h - height
    if x < 0:
        x = 0
    if y < 0:
        y = 0
    return x, y


def _same_widget(left, right):
    if left is None or right is None:
        return False
    try:
        return str(left) == str(right)
    except tk.TclError:
        return False


def _is_under(widget, ancestor):
    current = widget
    while current is not None:
        if _same_widget(current, ancestor):
            return True
        try:
            current = current.master
        except tk.TclError:
            return False
    return False


def _current_grab(widget):
    try:
        return widget.grab_current()
    except tk.TclError:
        return None


def _current_focus(widget):
    try:
        return widget.focus_get()
    except tk.TclError:
        return None


def _restore_grab(grab):
    if grab is None:
        return
    try:
        if not grab.winfo_exists():
            return
        if _same_widget(grab.grab_current(), grab):
            return
        grab.grab_set()
    except tk.TclError:
        return


def _restore_focus(previous, tip):
    """Put focus back only if the tip window took it."""
    if previous is None or tip is None:
        return
    try:
        if not previous.winfo_exists() or not tip.winfo_exists():
            return
        current = previous.focus_get()
    except tk.TclError:
        return
    if current is None or not _is_under(current, tip):
        return
    try:
        previous.focus_set()
    except tk.TclError:
        return


def _no_activate(win):
    """Windows: map the tip without activating it, so a modal grab stays put."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
    except ImportError:
        return
    try:
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_NOACTIVATE = 0x08000000
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_APPWINDOW = 0x00040000
        hwnd = user32.GetParent(int(win.winfo_id())) or int(win.winfo_id())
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
        style = int(get_long(hwnd, GWL_EXSTYLE) or 0)
        style = (style & ~WS_EX_APPWINDOW) | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        set_long(hwnd, GWL_EXSTYLE, style)
    except (AttributeError, OSError, tk.TclError, TypeError, ValueError):
        return


class Tooltip:
    """One hover tip for one widget.

    ``text`` is a string or a callable resolved when the tip is shown, so a
    control that switches between checkbox and button behavior can pick the
    matching sentence. ``scheduler`` replaces ``after`` in tests.
    """

    def __init__(
        self,
        widget,
        text,
        delay_ms=TOOLTIP_DELAY_MS,
        show_when_disabled=False,
        scheduler=None,
        pointer=None,
    ):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.show_when_disabled = show_when_disabled
        self._scheduler = scheduler
        self._pointer = pointer
        self._after_id = None
        self._hover_xy = None
        self.tip = None
        self.label = None
        self.key = None
        widget._tooltip = self
        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")
        widget.bind("<ButtonPress>", self._on_press, add="+")
        widget.bind("<Destroy>", self._on_destroy, add="+")

    def _on_enter(self, event=None):
        if event is not None:
            try:
                self._hover_xy = (int(event.x_root), int(event.y_root))
            except (TypeError, ValueError, tk.TclError):
                self._hover_xy = None
        self._schedule()

    def _on_leave(self, _event=None):
        self.hide()

    def _on_press(self, _event=None):
        self.hide()

    def _on_destroy(self, event):
        if not _same_widget(getattr(event, "widget", None), self.widget):
            return
        self.hide()

    def _schedule(self):
        self._cancel()
        self._after_id = self._after(self.delay_ms, self.show)

    def _cancel(self):
        token = self._after_id
        self._after_id = None
        if token is None:
            return
        self._after_cancel(token)

    def _after(self, ms, callback):
        if self._scheduler is not None:
            return self._scheduler.after(ms, callback)
        try:
            return self.widget.after(ms, callback)
        except tk.TclError:
            return None

    def _after_cancel(self, token):
        if self._scheduler is not None:
            self._scheduler.after_cancel(token)
            return
        try:
            self.widget.after_cancel(token)
        except tk.TclError:
            return

    def _pointer_xy(self):
        if self._pointer is not None:
            return self._pointer()
        try:
            x = int(self.widget.winfo_pointerx())
            y = int(self.widget.winfo_pointery())
        except (tk.TclError, TypeError, ValueError):
            x = y = -1
        if x >= 0 and y >= 0:
            return x, y
        if self._hover_xy is not None:
            return self._hover_xy
        return 0, 0

    def _raise_tip(self, tip):
        """Keep the tip above its window, including the borderless settings popup."""
        try:
            if tip is None or not tip.winfo_exists():
                return
            above = None
            try:
                above = self.widget.winfo_toplevel()
            except tk.TclError:
                above = None
            if above is not None and str(above) != str(tip):
                tip.lift(above)
            else:
                tip.lift()
            try:
                tip.attributes("-topmost", True)
            except tk.TclError:
                pass
            if above is not None and str(above) != str(tip):
                tip.lift(above)
            else:
                tip.lift()
        except tk.TclError:
            return

    def hide(self):
        self._cancel()
        tip = self.tip
        self.tip = None
        self.label = None
        if tip is None:
            return
        try:
            if tip.winfo_exists():
                tip.destroy()
        except tk.TclError:
            return

    def show(self):
        self._after_id = None
        widget = self.widget
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return
        if self.tip is not None:
            try:
                if self.tip.winfo_exists():
                    return
            except tk.TclError:
                self.tip = None
        if not self.show_when_disabled and widget_is_disabled(widget):
            return
        text = resolve_tooltip_text(self.text)
        if text == "":
            return

        grab = _current_grab(widget)
        previous_focus = _current_focus(widget)
        tip = tk.Toplevel(widget)
        self.tip = tip
        tip.withdraw()
        try:
            tip.configure(bg=TOOLTIP_BORDER, bd=0, highlightthickness=0)
        except tk.TclError:
            pass
        # X11 ignores -topmost once the window is override-redirect.
        if sys.platform != "win32":
            try:
                tip.attributes("-topmost", True)
            except tk.TclError:
                pass
        tip.overrideredirect(True)
        try:
            tip.attributes("-type", "tooltip")
        except tk.TclError:
            pass

        border = tk.Frame(
            tip,
            bg=TOOLTIP_BG,
            highlightthickness=1,
            highlightbackground=TOOLTIP_BORDER,
            highlightcolor=TOOLTIP_BORDER,
            bd=0,
        )
        border.pack()
        label = tk.Label(
            border,
            text=text,
            justify=tk.LEFT,
            bg=TOOLTIP_BG,
            fg="#000000",
            font=TOOLTIP_FONT,
            wraplength=TOOLTIP_WRAPLENGTH,
            anchor="w",
        )
        label.pack(padx=4, pady=2)
        self.label = label
        try:
            for child in (tip, border, label):
                child.configure(takefocus=0)
        except tk.TclError:
            pass

        try:
            tip.update_idletasks()
            _no_activate(tip)
            origin_x, origin_y = self._pointer_xy()
            x, y = clamp_tooltip_origin(
                origin_x + TOOLTIP_OFFSET_X,
                origin_y + TOOLTIP_OFFSET_Y,
                tip.winfo_reqwidth(),
                tip.winfo_reqheight(),
                tip.winfo_screenwidth(),
                tip.winfo_screenheight(),
            )
            tip.geometry(f"+{x}+{y}")
            tip.deiconify()
            self._raise_tip(tip)
        except tk.TclError:
            self.hide()
            return

        _restore_grab(grab)
        _restore_focus(previous_focus, tip)

        def _settle(grab=grab, previous=previous_focus, tip=tip):
            self._raise_tip(tip)
            _restore_grab(grab)
            _restore_focus(previous, tip)

        try:
            widget.after_idle(_settle)
        except tk.TclError:
            pass


def bind_tooltip(widget, key, scheduler=None, pointer=None):
    """Bind ``TOOLTIPS[key]``, read again when the tip is shown."""
    if key not in TOOLTIPS:
        raise KeyError(key)

    def current(key=key):
        return TOOLTIPS[key]

    tip = Tooltip(
        widget,
        current,
        show_when_disabled=key in SHOW_WHEN_DISABLED,
        scheduler=scheduler,
        pointer=pointer,
    )
    tip.key = key
    return tip
