"""Hover tips for the Serial Port Selector.

All tip copy lives in ``TOOLTIPS``. ``Tooltip`` draws one pale-yellow window
after a short hover delay. Widget code passes a key, not a sentence.
A disabled control still gets that tip; its first line is ``** Inactive **``.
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

# First line when the control is disabled at the moment the tip opens.
INACTIVE_TOOLTIP_LINE = "** Inactive **"

# Outline frames. A disabled control on Windows often gets no pointer events;
# the frame around it still does. A tip on that frame uses the inner control.
_FRAME_CLASSES = frozenset({"Frame", "Labelframe", "TFrame", "TLabelframe"})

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


def format_tooltip_text(text, inactive):
    """Plain tip, or ``** Inactive **`` and then the tip.

    ``inactive`` is the control's state when the tip is shown, not when the
    tip was bound. Active returns the sentence alone. Inactive puts
    ``** Inactive **`` on the first line and the sentence under it.
    """
    body = resolve_tooltip_text(text)
    if not inactive:
        return body
    return INACTIVE_TOOLTIP_LINE + "\n" + body


def _frame_class(widget):
    try:
        return str(widget.winfo_class()) in _FRAME_CLASSES
    except tk.TclError:
        return False


def _sole_child(widget):
    """The only control inside an outline frame, or None."""
    if not _frame_class(widget):
        return None
    try:
        children = widget.winfo_children()
    except tk.TclError:
        return None
    if len(children) != 1:
        return None
    return children[0]


def _outline_wrapper(widget):
    """Frame that exists only to draw the outline around this control."""
    try:
        parent = widget.master
    except tk.TclError:
        return None
    if parent is None:
        return None
    child = _sole_child(parent)
    if child is None or not _same_widget(child, widget):
        return None
    return parent


def _state_is_disabled(widget):
    """Tk ``state == disabled`` or ttk ``instate(['disabled'])``.

    Readonly is not disabled. A ttk control can be both; the disabled flag
    is what counts. ttk's ``cget("state")`` is a write-mostly option and can
    stay at the last configured value after ``state()`` changes the flags, so
    a widget with ``instate`` is judged only by that. A widget with no state
    option (a frame, a label) is not disabled by itself.
    """
    instate = getattr(widget, "instate", None)
    if callable(instate):
        try:
            return bool(instate(["disabled"]))
        except tk.TclError:
            return True
    try:
        state = widget.cget("state")
    except tk.TclError:
        return False
    if isinstance(state, (tuple, list)):
        return "disabled" in {str(item) for item in state}
    return str(state) == str(tk.DISABLED)


def widget_is_disabled(widget):
    """True when the control is disabled right now (readonly is not disabled).

    Called when the tip opens, so a control that toggles enabled and disabled
    is judged then. A tip bound to an outline frame checks the control inside
    that frame.
    """
    try:
        if not widget.winfo_exists():
            return True
    except tk.TclError:
        return True
    if _state_is_disabled(widget):
        return True
    child = _sole_child(widget)
    if child is not None:
        return widget_is_disabled(child)
    return False


def clamp_tooltip_origin(
    x, y, width, height, screen_w, screen_h, origin_x=0, origin_y=0
):
    """Keep the tip inside one screen rectangle.

    The rectangle's top-left is ``(origin_x, origin_y)`` and its size is
    ``screen_w`` by ``screen_h``. Origins may be negative: a monitor to the
    left of or above the primary is a real place, not off-screen. The
    five-argument form is the primary monitor at (0, 0).
    """
    width = max(int(width), 1)
    height = max(int(height), 1)
    screen_w = max(int(screen_w), 1)
    screen_h = max(int(screen_h), 1)
    left = int(origin_x)
    top = int(origin_y)
    right = left + screen_w
    bottom = top + screen_h
    x = int(x)
    y = int(y)
    if x + width > right:
        x = right - width
    if y + height > bottom:
        y = bottom - height
    if x < left:
        x = left
    if y < top:
        y = top
    return x, y


def monitor_containing_point(x, y, monitors):
    """``(left, top, width, height)`` of the monitor that contains the point.

    ``monitors`` uses the same tuple shape. The first match wins. A point on
    a shared edge belongs to the earlier monitor. Returns None when the
    point misses every monitor.
    """
    try:
        px, py = int(x), int(y)
    except (TypeError, ValueError):
        return None
    for monitor in monitors or ():
        try:
            left, top, width, height = (int(part) for part in monitor)
        except (TypeError, ValueError):
            continue
        if width <= 0 or height <= 0:
            continue
        if left <= px < left + width and top <= py < top + height:
            return (left, top, width, height)
    return None


def windows_monitor_rect(x, y):
    """Work area of the Windows monitor under ``(x, y)``, or None.

    Uses MonitorFromPoint and GetMonitorInfo. Coordinates may be negative.
    Not used off Windows, and None when ctypes or the call fails.
    """
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return None
    try:
        user32 = ctypes.windll.user32
        MONITOR_DEFAULTTONEAREST = 2

        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG),
            ]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", RECT),
                ("rcWork", RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = ctypes.c_void_p
        user32.GetMonitorInfoW.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(MONITORINFO),
        ]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        monitor = user32.MonitorFromPoint(
            wintypes.POINT(int(x), int(y)), MONITOR_DEFAULTTONEAREST
        )
        if not monitor:
            return None
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        rect = info.rcMonitor
        width = int(rect.right) - int(rect.left)
        height = int(rect.bottom) - int(rect.top)
        if width <= 0 or height <= 0:
            return None
        return (int(rect.left), int(rect.top), width, height)
    except (AttributeError, OSError, TypeError, ValueError):
        return None


def virtual_screen_rect(widget):
    """Virtual desktop ``(left, top, width, height)``, primary as a last resort.

    Tk's vroot covers every monitor, including ones with a negative origin.
    On Windows, GetSystemMetrics SM_XVIRTUALSCREEN and its siblings are the
    fallback when vroot is missing. The primary ``winfo_screenwidth`` rectangle
    is only used when nothing else is available.
    """
    if widget is not None:
        try:
            left = int(widget.winfo_vrootx())
            top = int(widget.winfo_vrooty())
            width = int(widget.winfo_vrootwidth())
            height = int(widget.winfo_vrootheight())
            if width > 0 and height > 0:
                return (left, top, width, height)
        except (tk.TclError, TypeError, ValueError, AttributeError):
            pass
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            left = int(user32.GetSystemMetrics(76))  # SM_XVIRTUALSCREEN
            top = int(user32.GetSystemMetrics(77))  # SM_YVIRTUALSCREEN
            width = int(user32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
            height = int(user32.GetSystemMetrics(79))  # SM_CYVIRTUALSCREEN
            if width > 0 and height > 0:
                return (left, top, width, height)
        except (AttributeError, OSError, TypeError, ValueError):
            pass
    if widget is not None:
        try:
            return (
                0,
                0,
                max(int(widget.winfo_screenwidth()), 1),
                max(int(widget.winfo_screenheight()), 1),
            )
        except (tk.TclError, TypeError, ValueError, AttributeError):
            pass
    return (0, 0, 1, 1)


def screen_rect_for_point(widget, x, y, monitors=None):
    """Screen rectangle that should contain a tip or popup at this point.

    Prefers the Windows monitor under the point, then a caller-supplied
    monitor list, then the virtual desktop.
    """
    found = windows_monitor_rect(x, y)
    if found is not None:
        return found
    found = monitor_containing_point(x, y, monitors)
    if found is not None:
        return found
    return virtual_screen_rect(widget)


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
        scheduler=None,
        pointer=None,
    ):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self._scheduler = scheduler
        self._pointer = pointer
        self._after_id = None
        self._hover_xy = None
        self.tip = None
        self.label = None
        self.key = None
        widget._tooltip = self
        self._bind_pointer(widget)
        widget.bind("<Destroy>", self._on_destroy, add="+")
        # Disabled tk widgets on Windows do not receive pointer events. The
        # outline frame does, and entering the control does not Leave that frame.
        wrapper = _outline_wrapper(widget)
        self._wrapper = wrapper
        if wrapper is not None:
            wrapper.bind("<Enter>", self._on_enter, add="+")
            wrapper.bind("<ButtonPress>", self._on_press, add="+")
            self._bind_wrapper_leave(wrapper)

    def _bind_pointer(self, widget):
        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")
        widget.bind("<ButtonPress>", self._on_press, add="+")

    def _bind_wrapper_leave(self, wrapper):
        """Hide on Leave unless the pointer only moved onto the inner control.

        Tk's Event object has no detail field. NotifyInferior means the
        pointer entered a child of the outline and is still over the control.
        """
        callback = wrapper.register(self._on_wrapper_leave)
        wrapper.tk.call("bind", wrapper._w, "<Leave>", f"+{callback} %d")

    def _on_wrapper_leave(self, detail):
        if str(detail) == "NotifyInferior":
            return
        self.hide()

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
            # Negative is a monitor left of or above the primary, not a miss.
            return (
                int(self.widget.winfo_pointerx()),
                int(self.widget.winfo_pointery()),
            )
        except (tk.TclError, TypeError, ValueError):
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
        # State at show time: the same control is enabled and disabled later.
        inactive = widget_is_disabled(widget)
        text = format_tooltip_text(self.text, inactive)
        if inactive:
            _marker, sep, body = text.partition("\n")
            if sep == "" or body == "":
                return
        elif text == "":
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
            left, top, screen_w, screen_h = screen_rect_for_point(
                tip, origin_x, origin_y
            )
            x, y = clamp_tooltip_origin(
                origin_x + TOOLTIP_OFFSET_X,
                origin_y + TOOLTIP_OFFSET_Y,
                tip.winfo_reqwidth(),
                tip.winfo_reqheight(),
                screen_w,
                screen_h,
                origin_x=left,
                origin_y=top,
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
        scheduler=scheduler,
        pointer=pointer,
    )
    tip.key = key
    return tip
