# Serial Port Application UI

Version: 3.23 — Dec 2, 2026: Settings keyboard, scan label, window memory, unplug, Select rules, baud list, start focus. Dec 4, 2026: Linux `/dev/` names display as `ttyUSB 0` / `ttyACM 1`; Flow order is None, xON/xOFF, RTS/CTS, DTR/DSR, Full.

## Colors
- Window / panels: `#FFFFFF` (white)
- Section blue: `#D6E8F8`, black 1px outline
- White inner boxes: white fill, flat 1px `#A0A0A0` outline
- Buttons: gray `#C0C0C0`, same 1px `#A0A0A0` outline
- **One** outer border: orange `#FF8C00`, 3px (padding is white inside it, not extra orange)
- Control outline (entries, combos, read-only fields): **one** flat 1px `#A0A0A0` line (no sunken / raised, no stacked ttk + wrap borders). Port / Baud / Device use a cloned flat arrow (clam/default), not the Windows boxed combobox button, so the wrap is the only outline.
- Disabled text: `#808080` (no hover)
- Selected list row: yellow `#FFFF00`, dark text
- Settings preview / Select (dialog new line): green `#90EE90`
- Current settings (dialog): cream `#FFF2CC`

## Fonts and spacing
- Segoe UI (Windows). If that face is missing, fall back to Noto Sans / DejaVu Sans / Arial.
- One control font: Segoe UI 9. Labels and buttons are 9 bold. Panel titles are 9 bold.
- 8px grid: 8px padding inside the orange border, 8px padding inside each blue panel and white box, 8px gaps between panels and between controls
- 16px gap between control groups in a row
- Every entry, combobox, read-only field, and button is 24px high
- Action buttons (Open, Identify, Select, Exit, dialog Select/Exit) are 96px wide, centered text, flat

## Tooltips
- Hover text for the main window and the Port Settings popup is the `TOOLTIPS` dictionary in `tooltips.py`. Widget code does not contain the tip sentences.
- A tip opens after about 500 ms, just below and to the right of the pointer, on a pale-yellow `#FFFFE1` window. It closes when the pointer leaves, a mouse button is pressed, or the control is destroyed.
- Disabled controls do not show a tip. The Open/Close/In Use button still does: its tip explains the grayed In Use state.
- In Use, Scan Ports, and Scan Devices are a checkbox on a button. The checkbox and the button each have their own sentence.

## Title strip
- Light-blue bar, black outline; 8px gap from the orange border
- Single ~28px line: **Port & Device Identification**

## Automated (list box)
- Titled light-blue box under the title strip, 8px gap
- Left: **Automated**, vertically centered with the check-buttons. While **Scan Ports** or **Scan Devices** is checked, the title stays `Automated   Scanning system Ports` (three spaces), including between the 1 second passes. A device-only repeat does not re-list OS ports; it probes the ports already shown, and the title still uses that scanning sentence. While a device is actually being probed the title is `Automated  Identifying Device {Make & model} on {Port #} at {Baud rate}` (two spaces), for example `Automated  Identifying Device MUX Wiring MB607 on COM 4 at 115,200`, then it returns to the scanning sentence. Port and baud use the same display formatting as the rest of the app (`COM 4`, `115,200`). The identifying text is shown only for a probe that runs: the port VID/PID matches a device controller, or the device has no controller id (null/empty) so it is tried. Skipped ports do not change the title. A one-shot button scan shows the scanning sentence for that pass. When both boxes are off and no pass is running, the title is `Automated  All Scans are off` (two spaces). Plain `Automated` is not used. The title is updated from the worker with `after(0)` so the UI thread is not blocked.
- Right: In Use / Scan Ports / Scan Devices, right-aligned on the title row, 16px apart, 24px high
- Checkbox sits on the button (`place(in_=btn)` then `cb.lift(btn)`); the button is sized from the real checkbox width plus the label so the text is never covered
- A checked **Scan Ports** or **Scan Devices** box means auto-repeat that action once a second. The **Scan Ports** pass only compares the OS port list on that 1 second tick. It rechecks Available / In Use for ports already shown at most every 5 seconds, because each check opens and closes the port and can toggle DTR. That recheck does not probe a port this app has Open and leaves Identified rows alone. The list, the `In Use xN` count, and the In Use filter update when a status changes. **In Use** is a view filter only: it shows or hides In Use ports already found and does not start or keep the auto port-scan loop. On start, after the first Scan Ports pass, one Scan Devices pass runs even if that box is off. It does not check the box or start the 1 second repeat, and later port scans do not run it again while the box stays off. If the box is already on, that scheduled pass is the only scan (the one-shot does not run a second time). While the box is on, a new port that is not In Use or Open is identified as soon as it is seen, before ports still waiting, and each port's Identified or miss result is shown when that port's probe finishes. A new port is not Identified yet, so it gets the full sequence, not ping. The app's Open port is not probed, including during a manual Identify
- The **In Use** header button label is `In Use xN` (`In Use x0`, `In Use x3`; no space after `x`). N is the number of In Use ports in the **full** port list, not the visible/filtered rows, so the count still shows when the checkbox is off. It updates on port-list refresh/rescan and when a port’s In Use state changes. The button is sized for two-digit counts (`In Use x99`) so the width does not jump or clip. Filter semantics are unchanged
- Clicking a header button runs that action once and clears the Scan Ports and Scan Devices auto-repeat checkboxes. Scan Ports / Scan Devices leave the In Use checkbox as-is. The In Use button checks In Use and unchecks Scan Ports. Ports this app has Open are never opened or identified by those scans.
- **Scan Devices** (header) is unchanged; the Manually-panel button is **Identify**. Scan Ports, Scan Devices, auto-scan, and retest never probe a port this app has **Open**. Each of those paths prints that port’s `Port:` header then `Skipped, port is Open`, and leaves the Open row’s Status and Connected Device text alone.
- Column titles and cells are left-anchored
- Fixed column widths: Status 80, Port # 72 (fits displayed `COM 99` plus 2px cell padding), ID/Baud 110; Serial Driver / Connected Device fills the rest. The Port *dropdown* stays sized from `/tmp/serialdemo/ttyUSB0` (with a space before trailing digits when that pattern exists)
- Flat 1px `#A0A0A0` border around the list (same as the white boxes), one line
- Vertical scrollbar is always shown, including with 0, 1, or 2 ports. Entries are not capped; more than the visible rows scroll
- Column titles stay in the blue strip above the list and scroll sideways with the columns, so a scrolled view still shows the title of the columns that are on screen.
- A horizontal scrollbar sits along the bottom of the list only when a column’s text is wider than the list (it is removed when the text fits). The list host always reserves that bar (15px on this Tk), so the minimum window is **913×417** and the default is **913×513**. Two full rows stay visible while the bar is on screen, and six rows still fit at the default height. Column widths stay the fixed sizes when the text fits (Status 80, Port # 72, ID/Baud 110). The driver column still stretches when the window is wider. A cell wider than its column widens that column and the horizontal bar appears; it does not widen the window’s minimum.
- Default opening size still shows **6** rows, 2px cell padding, 24px row height. Minimum window height shows exactly **2** rows. Extra window height goes only to this list (more visible rows; a partial bottom row is fine). No maximum
- Port names **display** with a space before the trailing number (`COM 4`, `COM 10`). Opening the port, In Use checks, matching, and Select/Exit JSON keep the real OS name (`COM4`). Linux `/dev/` names drop that prefix and keep the same space: `/dev/ttyUSB0` shows as `ttyUSB 0`, `/dev/ttyACM1` as `ttyACM 1`. A `/dev/` name with no trailing number drops the prefix only (`/dev/tty` shows as `tty`) and still maps back to `/dev/tty`. Paths outside `/dev/` (the dropdown size sample `/tmp/serialdemo/ttyUSB0`) keep their directory and only gain the space. Sorted naturally on the real names (`COM2` before `COM10`)
- IDs show as hex VID:PID, e.g. `0x10C4:0xEA60`
- Single-click a row to select that port (row turns yellow; Port box follows). On start, and after every refresh whose previous selection is gone, the first visible row is selected (yellow), including when more than one device is listed. A selection that is still in the list is kept. If the port this app has **Open** disappears (unplugged), the handle is closed without a traceback, the Open button returns to `Open`, the list is refreshed, and the first remaining row is selected when the old one is gone.
- Identified rows are bold
- Double-click a row is the same as **Select**
- In Use rows appear in the list and Port dropdown only when the In Use checkbox is on
- List Status column values stay **Available** / **In Use** / **Open** / **Identified** (not the bottom Port Status words)
- Serial Driver / Connected Device: Available / In Use rows (and Open rows with no identified device) show the matched `serial_ports.json` chip (`manufacturer` + `model`). Ports with no VID:PID match show **Unknown Port** (the null catalog entry). Identified rows, and Open rows that already have an identified device, show manufacturer, model, and short description from `devices_info.json` when present (else `devices.json`). If that device’s `sequence.identify.append_response` is true, the formatted identify `device_column` is appended after the name (` - `). If it is false, the response text is never shown. Clicking **Open** only changes the Status cell (Available/Identified → Open) and Port Status; it does not replace or clear the Connected Device text.

## Manually (port / device box)
- Titled light-blue box under Automated
- Two white boxes inside, 8px padding, 8px gap between them
- Labels above their control, left-aligned with the control’s left edge
- Panels, white boxes, and the Open/Identify column share one right edge; labels and controls share one left edge

### White box 1
- One row: **Port** combo (sized from `/tmp/serialdemo/ttyUSB0`, then shortened by the Baud grow), **Baud** (1.5× the old 8-char width), **Settings**, **Open** at the right. Port shrinks by the same pixel amount Baud grows, so the row width and Open stay put.
- 16px between those groups
- **Port** / **Baud** / **Device**: editable (Port, Baud) or readonly (Device) combobox with the same single 1px outline as Settings. No `* All *` or `* Manual Entry *` item. When a port is selected (list click, keyboard, or the Port dropdown), Baud lists that port's `serial_ports.json` chip `baud_rates` (or `STANDARD_BAUD_RATES` clipped to that chip's `min_baud`..`max_baud` if `baud_rates` is missing) as full integers with comma thousands separators (`9,600`, `115,200`, `1,000,000`). The current baud is kept when it is in the new list; otherwise the list item's baud is used, otherwise the device's baud, otherwise the closest rate in the list. Typed values strip commas (old `115.2K` still parses). An unknown port (no VID/PID match, or no USB IDs) uses the first `serial_ports.json` **Unknown Port** entry (`vid`/`pid` `0x0000`, manufacturer `Unknown`, model `Port` — displays as `Unknown Port`) for the Baud list and the Port Settings lists. That 0000:0000 row is never treated as a real chip match. If `serial_ports.json` is missing, the app creates it with only that null entry and uses it. Selecting a device does not shrink this list. The user may still type a rate. Do not add a divider. The Baud box is sized so `1,000,000` fits. The Port dropdown shows the spaced display names (`COM 4`, `ttyUSB 0`).
- **Port** dropdown is empty (no entries, blank value) while the Automated table has no shown rows — including when the In Use check-button hides every row. Do not show `No Ports Available` in the dropdown. When rows appear again, it defaults to the first **Available** port
- Port dropdown lists Available / Open / Identified ports; In Use ports only when the In Use checkbox is on
- **Settings**: read-only field with the same 1px outline, default `8 - None - 1 - None` (data bits, parity word, stop bits, flow word, Data - Parity - Stop - Flow, each joined with ` - `). Parity words: **None**, **Odd**, **Even**, **Mark**, **Space**. Flow words: **None**, **xON/xOFF**, **RTS/CTS**, **DTR/DSR**, **Full** (`Full` is RTS/CTS and DTR/DSR together). **xON/xOFF** is display only; the stored choice stays `xOff/xOn`, and old files that say `XON/XOFF`, `XOFF/XON`, or `xON/xOFF` still load as that choice. **DTR/DSR** and **Full** are stored as those strings. Width is computed from the longest legal string (`8 - Space - 2 - xON/xOFF`). Click, or Space / Enter / numpad Enter while the field has focus, opens the dialog. Bottom **Port Status** still uses the letter form (`8 - N - 1 - N`, `8 - N - 1 - D`, `8 - N - 1 - F`).
- **Open** is one 96px button with three states (no port path in the label):
  - `Open` when the port is free
  - `Close` when this app has it open (click closes it)
  - Grayed `In Use` when another program holds the port
- Every app open (manual Open, scan/identify, availability probe) goes through `open_serial_idle_dtr`: construct closed, `dtr=False`, `open()`, `dtr=False` again so DTR idles HIGH. pyserial polarity: `ser.dtr = True` / `ser.rts = True` drives the adapter TTL pin LOW; False is HIGH. RTS is not changed on open. Some drivers/OSes still pulse DTR on open; the line is undriven while no port is open. **Exception:** Flow **DTR/DSR** or **Full** opens with `dsrdtr=True`. pyserial then treats DTR as the handshake line (Windows `DTR_CONTROL_HANDSHAKE`; POSIX open already skips its own DTR update). The `dtr` setter does not check `dsrdtr`, so forcing `ser.dtr` after open would drive the pin and fight the handshake. Those opens do not assign `ser.dtr` before or after `open()`. A device DTR reset pulse is skipped in that case (`DTR is the handshake line`) instead of toggling the line. RTS/CTS still does not touch RTS.
- **Identify** / Scan Devices runs `sequence` on the worker thread (same as today’s pause sleeps — the Tk main loop is not blocked extra): `power_on`, `hw_init`, `identify`, `power_off`. A null step is skipped. Each item sends, pauses, then waits up to `timeout_ms` for `expect`, or pulses DTR/RTS. Logs e.g. `COM8 - DTR reset pulse 100 ms`, `COM8 - Received: Press CR key for command Debug Mode`, `COM8 - Wait 10 ms`, `COM8 - Sent: CR`, `COM8 - Sent: debug CR`, `COM8 - Received: Enter Command`. A wait timeout is an identify failure for that baud. `retries` repeats the whole step that many extra times. `on_fail` `"stop"` skips later steps; `power_off` still runs when the device defines it. A DTR pulse is skipped (`DTR is the handshake line`) when Flow is DTR/DSR or Full. For an identify step judged by `pass.regex` with no `expect`, `pause_ms` is the longest wait: the step reads while it waits and stops when the regex matches. The log still says `Wait {pause_ms} ms` (that is the cap). `hw_init`, `power_on`, `power_off`, `ping`, and any item that uses `expect` still wait the full `pause_ms`. If `pass.timeout_ms` is also set, it is not added after that identify wait.
- The Device Editor (`device_editor.py`, window title Serial Port Device Editor) is not in this repo. It lives in GitHub repo `EricjG/Serial-Port-Device-Testing`.

### White box 2
- One row: **Device** combo stretching across, **Identify** at the right
- Identify is 96px, same width as Open, right edges aligned
- **Device** dropdown: one row per `devices.json` `baud_rates` item (a scalar or one-item settings list is shared; two bauds and two settings are two rows, not four). Format: `Manufacturer  model  115,200 Baud  (8 - None - 1 - None)` (two spaces between fields; baud is always shown, full integer with comma thousands separators; the parenthesis is data - parity - stop - flow in the same words as the Settings field, including `xON/xOFF`). Every row includes that parenthesis, including one-rate devices. Labels stay unique: a second copy of the same full label gets ` (2)`. The Connected Device column and Device Status do not get a baud suffix.
- Picking a Device in **Manual** mode changes **Device Status** (back to **Nothing Identified**) and resets the Identify failure count. It does **not** change Baud, Settings (data bits, stop bits, parity, flow control), or Port Status, including while the port is Open. The Baud *list* stays the chip/standard list (it does not shrink to the device's rates). Only **automatic** mode may apply that device's Port Settings. Scan Devices opens each baud with the paired data bits, parity, and stop bits, and with no flow control. **Identify** still uses the current Port Settings. After Scan Devices or Identify succeeds, the dropdown row for the baud (and settings) that worked is selected.
- **Identify** probes only the device shown in the Device dropdown, using the current settings. Enabled only when this app has the port open. Identify failure does not change Port Status
- **Select** is enabled as soon as a list row is selected, including the automatic first-row selection. It is disabled when nothing is selected. It is also disabled when that row has its own baud and/or identified-device settings and the Baud and Settings fields do not match them, if that port has never been opened successfully. A row with no stored baud and no identified device (a plain Available or In Use port) matches. After a successful Open, Select stays enabled for that port even if Baud or Settings are changed later. Select prints JSON (indented) of the open-port specs (`port`, `baud`, `data_bits`, `stop_bits`, `parity`, `flow_control`) plus `device` (`manufacturer`, `model`, `short_description` after Identify/Scan, otherwise `null`), closes the open port, then quits. If no port is chosen, it prints JSON with `"port": null` and stays open
- **Exit** and the window X print `{"result": null}`, close the open port, then quit
- No Status field in this box

### Enabled / disabled

| Control | List is empty | Port opened by this app |
|---|---|---|
| Port, Baud, Settings | Disabled | Disabled |
| Open | Disabled | Shows `Close` |
| Device, Identify | Disabled | Enabled |
| Select | Disabled | Enabled when a row is selected and Baud/Settings match that row, or after a successful Open |

When the list is empty, Open and Select are grayed out with the same `_set_button_enabled` path as other disable rules, and only the header buttons and Exit stay enabled. When rows appear again (Refresh / rescan / unhiding In Use ports), Open and Select follow the usual enable/disable rules above.

## Bottom row
- Still inside the orange frame, not in a blue box
- Left: **Port:** [value] and **Device:** [value] inline (exception to labels-above)
- Right: **Select** then **Exit**, each 96px, 8px apart; Exit’s right edge is the common right edge
- Status fields are 24px high with the same 1px outline, vertically centered with Select / Exit. They are Labels (not character-width entries). After `update_idletasks()`, wrap width is `winfo_reqwidth()` of a temp Label using the widget’s resolved font (`Font(font=widget.cget("font"))` / `nametofont`) for every value the field can show (**Nothing Identified**, **Identified**, **3rd Failure**, **Unknown Device**, plus every Identified device label from `devices.json` + `devices_info.json`, including appended `device_column` text when `sequence.identify.append_response` is true, for Device Status; **COM 256**, **COM 256   1,000,000   8 - S - 2 - X**, **COM 256 - Failed to open**, … for Port Status), plus the 1px outline, then rounded up to the 8px grid. Device Status stretches into the free space between Port Status and Select/Exit. If that leftover is still too narrow for the longest label, the window minimum width grows so the text is never clipped.
- Port Status: clicking a list row (or picking the port) shows just the port, e.g. `COM 8`. After Identify/Scan confirms a device on that port, it shows `COM 8   115,200   8 - N - 1 - N` — three spaces between groups: displayed port name, comma baud (`300`, `1,200`, `9,600`, `19,200`, `115,200`, `460,800`, `921,600`, `1,000,000`, …), then the letter Settings string (data - parity - stop - flow). Flow letters: **N** none, **R** RTS/CTS, **D** DTR/DSR, **X** xON/xOFF, **F** Full (RTS/CTS and DTR/DSR). After Open succeeds, the same format uses the settings the port was opened with. If Open fails: `COM 8 - Failed to open`. Picking a Device does **not** change Port Status. Changing Baud / Port Settings does **not** overwrite an Identified or Opened line. While the Automated table has no shown rows (no ports, or the In Use filter hides every row), Port Status shows `No Ports available` instead of those click/identify/open/fail strings. When rows appear again, Port Status goes back to the usual text.
- Device Status words: clicking a list row (or picking that port) sets **Device:** to that row’s identified device — the same text as the row’s **Serial Driver / Connected Device** cell (manufacturer, model, and short description; plus the formatted `device_column` when `sequence.identify.append_response` is true). The Device dropdown moves to the matching baud row and Baud / Settings are left as they are. A row with no identified device shows **Nothing Identified**. Picking a *different* device in the dropdown returns Device Status to **Nothing Identified** and clears the Identify failure count. Opening an already-identified port does not change Device Status. A missing, invalid, or old-format `devices.json` (no `sequence`) shows that error here and does not crash.
- Identify button failures (same device, try-again): **Failed**, then **2nd Failure**, **3rd Failure**, **4th Failure**, … (normal English ordinals: 11th, 21st, 22nd, 23rd). A successful Scan Devices confirmation of the selected device sets **Identified** and clears the count. A Scan Devices miss does not increment this count
- If `devices.json` is missing or invalid, Device Status shows that error. Errors from `serial_ports.json` / `devices_info.json` are logged; they do not overwrite a devices.json error

## Port Settings dialog
- Open by **click** on the main **Settings** value, or by Space, Enter, or numpad Enter when that field has focus
- No OS title bar and no window X (borderless popup). A 1px black outline is the outer edge, then the orange 3px frame, so the edge is clear without the OS frame
- Centered over the main window, modal, and kept above it. No separate taskbar button. Clicking the main window does not bury it
- Orange 3px outer border; 8px padding; light-blue box with black 1px outline
- Title **Port Settings** upper-left in the blue box
- Defaults: Data Bits 8, Parity None, Stop Bits 1, Flow None
- Lists — used when the port has no identified device. Unknown ports (no VID:PID match) take Data/Parity/Stop/Flow and Baud from the **Unknown Port** `serial_ports.json` row (same values as the old slide-3 lists). A **matched chip** still drives the Baud list (see White box 1) but does not replace Data/Parity/Stop/Flow unless a device is identified; an identified device’s own `serial_parameters` lists win when present. Those are allowed choices (`devices_info.json`, or `serial_ports.json` for an unknown port). Pairing a baud with one settings set is only in `devices.json` and does not change these lists:
  - Data: 8, 7, 6, 5
  - Parity: None, Odd, Even, Mark, Space
  - Stop: 1, 2
  - Flow: None, xON/xOFF, RTS/CTS, DTR/DSR, Full. The menu shows those words. The stored xON/xOFF choice remains `xOff/xOn` (aliases `XON/XOFF`, `XOFF/XON`, `xON/xOFF`, and the older spellings still load). **DTR/DSR** and **Full** are stored as `DTR/DSR` and `Full`. **Full** opens with `rtscts=True` and `dsrdtr=True`. The Unknown Port row in `serial_ports.json` lists `None`, `XON/XOFF`, `RTS/CTS`, `DTR/DSR`, `Full` (JSON keeps the spelling `XON/XOFF`). FTDI, Prolific, and CP210x rows stay `None`, `XON/XOFF`, `RTS/CTS`.
- White inner box, labels above controls, 2×2 reading order:
  - **Data Bits** / **Parity** on the first row, **Stop Bits** / **Flow** on the second
  - Green readonly box = live draft (`8 - None - 1 - None`, same helper as the main Settings field); **Select** (96px) to the right
- Below white box, still in blue: cream readonly current applied settings + **Exit** (96px)
- Preview lines are sized from the longest legal settings string (`8 - Space - 2 - xON/xOFF`)
- **Select** applies values, updates main Settings, sets Port Status to **Unknown**, closes
- **Exit** and **Esc** close without applying (same as the old window X). There is no title-bar X
- **Enter** = Select

## Window
- On start, keyboard focus is the **Scan Devices** checkbox (widget 3). Space toggles it. Focus is applied again when the window maps so Windows does not drop the first `focus_set`.
- Closing the window (Exit, Select, or the title-bar X) saves the current size and screen position to `selector_settings.json` next to the app (gitignored). The next start restores them. The restored size is never smaller than the current minimum (**913×417**; the horizontal list bar added 15px to the old 402px height). If the saved position misses every visible screen, the size is still restored and the window uses the usual default placement. A missing or unreadable file leaves the default size and placement unchanged.
- Default size fits the content at 6 Automated rows: 3px orange frame, then 8px padding on every edge (including the bottom). No extra empty band below Port Status / Select / Exit. Raising the list minimum does not shrink this opening height
- Minimum *width* is still **913** (Device Status labels, Port dropdown, Open/Identify). Minimum *height* is **417**: the same layout with the Automated table showing exactly **two** rows, the vertical scrollbar, and the reserved horizontal scrollbar (15px). Default height is **513** (six rows). No maximum height. Title strip, Manually boxes, and the bottom bar keep their height; only the table row has grid weight, so every extra pixel of a taller window goes to the list
- Title-bar icon is a drawn DE-9 (DB9) connector face (Iris orange, 5+4 pins), not the default Tk feather. Files in `assets/` (`serial_icon_16/24/32/48/256.png`, `serial_icon.png`, multi-size `serial_icon.ico` with BMP 16/24/32/48 plus PNG 256). Path is relative to the script, or `sys._MEIPASS` when frozen. Linux uses `iconphoto`. Windows uses `root.iconbitmap(default=…)` plus `SetCurrentProcessExplicitAppUserModelID` so the title bar and taskbar show the DE-9. The device editor gets the same icon. The Port Settings popup has no title bar, so that icon is not shown in a caption. A failed load is logged and PNG `iconphoto` is the fallback.
