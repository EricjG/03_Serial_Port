"""Live Tk: extra window height goes to the Automated table; min is two rows."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_PROBE = textwrap.dedent(
    r"""
    import sys
    import tkinter as tk
    from serial_port_app import (
        SerialPortApp,
        UI_TREE_MIN_ROWS,
        UI_TREE_ROWS,
    )

    SerialPortApp.start_initial_scan = lambda self: None
    root = tk.Tk()
    app = SerialPortApp(root)
    root.deiconify()
    root.update()
    failures = []

    def h(widget):
        widget.update_idletasks()
        return int(widget.winfo_height())

    row_h = app._tree_row_height()
    hbar = app._tree_hbar_height()
    tree0 = h(app._tree_host)
    title0 = h(app._title_strip)
    man0 = h(app._settings_box)
    bot0 = h(app._bottom_bar)
    win0 = int(root.winfo_height())
    min_w, min_h = root.minsize()
    outline = app._tree_host_outline_px()
    # The list host reserves the horizontal scrollbar so two full rows survive it.
    expect_default = row_h * UI_TREE_ROWS + outline + hbar
    if min_h >= win0:
        failures.append(f"min height {min_h} should be below default {win0}")
    # Windows client height can run about one row past the formula. The
    # height option below is the strict "how many rows" check.
    if abs(tree0 - expect_default) > row_h:
        failures.append(
            f"default table {tree0}px != {UI_TREE_ROWS} rows ({expect_default}px)"
        )
    if int(app.tree.cget("height")) != UI_TREE_ROWS:
        failures.append(
            f"default tree height option {app.tree.cget('height')} != {UI_TREE_ROWS}"
        )
    gap = row_h * (UI_TREE_ROWS - UI_TREE_MIN_ROWS)
    if abs((win0 - min_h) - gap) > 4:
        failures.append(
            f"default window {win0} is not min {min_h} plus {gap}px for the extra rows"
        )

    extra = row_h * 4
    root.geometry(f"{root.winfo_width()}x{win0 + extra}")
    root.update()
    tree1 = h(app._tree_host)
    title1 = h(app._title_strip)
    man1 = h(app._settings_box)
    bot1 = h(app._bottom_bar)
    grown = tree1 - tree0
    if grown < extra - row_h:
        failures.append(
            f"table did not take extra height: tree {tree0}->{tree1} extra={extra}"
        )
    if abs(title1 - title0) > 2:
        failures.append(f"title strip height changed {title0}->{title1}")
    if abs(man1 - man0) > 2:
        failures.append(f"Manually box height changed {man0}->{man1}")
    if abs(bot1 - bot0) > 2:
        failures.append(f"bottom bar height changed {bot0}->{bot1}")

    root.geometry(f"{min_w}x{min_h}")
    root.update()
    tree_min = h(app._tree_host)
    max_rows = row_h * UI_TREE_MIN_ROWS + outline + hbar + row_h
    if tree_min > max_rows:
        failures.append(
            f"min window shows more than {UI_TREE_MIN_ROWS} rows: table={tree_min} row={row_h} hbar={hbar}"
        )
    if tree_min < row_h * UI_TREE_MIN_ROWS + hbar - 2:
        failures.append(
            f"min table shorter than {UI_TREE_MIN_ROWS} rows plus hbar: {tree_min} < {row_h * UI_TREE_MIN_ROWS + hbar}"
        )
    if int(app.tree.cget("height")) != UI_TREE_MIN_ROWS:
        failures.append(
            f"min tree height option {app.tree.cget('height')} != {UI_TREE_MIN_ROWS}"
        )
    if abs(h(app._title_strip) - title0) > 2:
        failures.append("title strip height changed at min size")
    if abs(h(app._settings_box) - man0) > 2:
        failures.append("Manually box height changed at min size")
    if abs(h(app._bottom_bar) - bot0) > 2:
        failures.append("bottom bar height changed at min size")

    root.destroy()
    if failures:
        sys.stderr.write("\n".join(failures) + "\n")
        raise SystemExit(1)
    """
)

_PORTS_PROBE = textwrap.dedent(
    r"""
    import sys
    import tkinter as tk
    from serial_port_app import SerialPortApp, UI_TREE_MIN_ROWS

    SerialPortApp.start_initial_scan = lambda self: None
    root = tk.Tk()
    app = SerialPortApp(root)
    root.deiconify()
    root.update()
    failures = []

    def rect(widget):
        widget.update_idletasks()
        x = int(widget.winfo_rootx())
        y = int(widget.winfo_rooty())
        return (x, y, x + int(widget.winfo_width()), y + int(widget.winfo_height()))

    def overlaps(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    def inside(outer, inner, slack=2):
        return (
            inner[0] >= outer[0] - slack
            and inner[1] >= outer[1] - slack
            and inner[2] <= outer[2] + slack
            and inner[3] <= outer[3] + slack
        )

    panels = (
        ("title", app._title_strip),
        ("automated", app._automated_box),
        ("manual", app._settings_box),
        ("bottom", app._bottom_bar),
    )
    row_h = app._tree_row_height()
    min_w, min_h = root.minsize()
    default_h = int(root.winfo_height())
    widths = int(root.winfo_width())

    def set_ports(n):
        app.port_data = [
            ("Available", f"COM{i}", "0x10C4:0xEA60", None, "CP2102", None)
            for i in range(1, n + 1)
        ]
        app.update_ports_from_data()
        app._refresh_settings_port_list()
        root.update()

    def check(tag):
        root.update()
        client = rect(root)
        boxes = [(name, rect(widget)) for name, widget in panels]
        for i, (name, box) in enumerate(boxes):
            if not inside(client, box):
                failures.append(f"{tag} {name} clipped by window {box} vs {client}")
            for other, obox in boxes[i + 1 :]:
                if overlaps(box, obox):
                    failures.append(f"{tag} {name} overlaps {other}")
        host = rect(app._tree_host)
        sb = app._tree_scrollbar
        sbox = rect(sb)
        if not sb.winfo_ismapped() or not int(sb.winfo_viewable()):
            failures.append(f"{tag} scrollbar hidden")
        if sbox[2] - sbox[0] < 8 or sbox[3] - sbox[1] < row_h:
            failures.append(f"{tag} scrollbar too small {sbox}")
        if not inside(host, sbox, slack=1):
            failures.append(f"{tag} scrollbar outside list {sbox} vs {host}")
        for name, widget in (
            ("port status", app.port_status_entry),
            ("device status", app.device_status_entry),
            ("select", app.select_button),
            ("exit", app.exit_button),
        ):
            if not inside(client, rect(widget)):
                failures.append(f"{tag} {name} clipped")
        kids = list(app.tree.get_children())
        return kids

    sizes = (("min", min_h), ("taller", default_h + row_h * 3))
    for count in (0, 1, 2, 5):
        set_ports(count)
        for label, height in sizes:
            root.geometry(f"{widths}x{height}")
            root.update()
            tag = f"{count} ports @{label}"
            kids = check(tag)
            if len(kids) != count:
                failures.append(f"{tag} kept {len(kids)} entries, want {count}")
            shown = int(app.tree.cget("height"))
            if label == "min":
                if shown != UI_TREE_MIN_ROWS:
                    failures.append(f"{tag} shows {shown} rows, want {UI_TREE_MIN_ROWS}")
                if abs(int(root.winfo_height()) - min_h) > 2:
                    failures.append(
                        f"{tag} window {root.winfo_height()} != min {min_h}"
                    )
            else:
                if shown <= UI_TREE_MIN_ROWS:
                    failures.append(f"{tag} taller window still shows only {shown} rows")
            if count >= 2 and label == "min":
                for iid in kids[:2]:
                    bbox = app.tree.bbox(iid)
                    if not bbox or bbox[3] < row_h - 2:
                        failures.append(f"{tag} row {iid} clipped {bbox}")
            if count == 0 and app.port_status_var.get() != "No Ports available":
                failures.append(
                    f"{tag} Port Status {app.port_status_var.get()!r}"
                )
            if count == 5 and label == "min":
                first, last = (float(v) for v in app.tree.yview())
                if last - first > 0.95:
                    failures.append(f"{tag} scrollbar has nothing to scroll {first},{last}")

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


class WindowResizeTests(unittest.TestCase):
    @unittest.skipUnless(_tk_available(), "Tk display required (use xvfb-run on Linux)")
    def test_extra_height_goes_to_automated_table(self):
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
            msg=result.stderr or result.stdout or "window resize probe failed",
        )

    @unittest.skipUnless(_tk_available(), "Tk display required (use xvfb-run on Linux)")
    def test_list_keeps_entries_and_scrollbar_at_min_and_taller(self):
        result = subprocess.run(
            [sys.executable, "-c", _PORTS_PROBE],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            env=os.environ.copy(),
        )
        self.assertEqual(
            result.returncode,
            0,
            msg=result.stderr or result.stdout or "port-list height probe failed",
        )
