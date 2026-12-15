Serial Port local Python Application

This is split into 2 different types of apps

1st one is designed as an app add on that help to locate a device on a serial port and then pass that info back to the application that requested it

2nd App allows user to test the port and/or to identfy a port.
In addition is has a develop and test to find a Device connected to a serial port.

Equipment manuals live on Eric's Google Drive, not in this repo.

## Project layout

```
serial_port_app.py
requirements.txt
README.md
.gitignore
pyrightconfig.json
.vscode/
.github/
serial_selector/
data/
assets/
tools/
tests/
docs/
  PRD/
  GUI/
  datasheets/
  progress/
archive/
```

- `serial_port_app.py` — picker app. Run `python serial_port_app.py` from this folder.
- `serial_selector/` — package (`picker_logic.py`, `device_data.py`, `tooltips.py`, `app_icon.py`).
- `data/` — `devices.json`, `serial_ports.json`, `devices_info.json`.
- `assets/` — window icons (`serial_icon.*`).
- `tools/` — `make_serial_icon.py` (writes the icons into `assets/`).
- `tests/` — all `test_*.py` modules.
- `docs/PRD/` — product requirements.
- `docs/GUI/` — screen notes ([UI.md](docs/GUI/UI.md)).
- `docs/datasheets/` — USB-serial vendor-id datasheet.
- `docs/progress/` — project status now lives in the PRD (https://docs.google.com/document/d/1wHbxJfr4oEYsZT2ePP7ur1zsJ0dZvZvCFqXSVzO8APk/edit).
- `archive/` — early ChatGPT copies and stray files that are not part of the app.
- `.github/` — GitHub Actions (tests on Ubuntu and Windows).
- `.vscode/` — launch and task configs for `serial_port_app.py`.

## Setup

From this folder, create a local virtual environment and install the Python packages (Windows):

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

After cloning, from this folder run `python -m venv .venv` and `.venv\Scripts\pip install -r requirements.txt` (the activate step above does the same install).
Cursor then picks up `.venv` automatically from `.vscode/settings.json`.

Run `python serial_port_app.py` from that `.venv`, or Run in Cursor using `.vscode/launch.json`.

## How to run

- Serial port / device picker: `python serial_port_app.py`
- Device editor: moved out of this repo. It now lives in GitHub repo `EricjG/Serial-Port-Device-Testing`.

**Scan Ports** is on by default. That pass runs once a second and only compares the OS port list. It rechecks Available / In Use for ports already shown at most every 5 seconds (each check opens and closes the port and can toggle DTR). A port this app has Open is not probed, Identified rows are left alone, and the list updates only when a status changes.

On Linux, a held port is locked with flock and TIOCEXCL so other non-root programs see it as busy (root can still open a locked port), and In Use also follows a failed flock, a live `LCK..` file, or another process that has the device open.

## Tests

The tests do not need a serial cable or a window. From this folder:

```
python -m unittest discover -s tests -t .
```

You can also run one file: `python -m unittest tests.test_device_identity`

GitHub Actions runs the same command on every push and pull request (Ubuntu and Windows, Python 3.12).

## Device data files

Three JSON files sit in `data/`:

| File | Role | Lookup |
|---|---|---|
| `devices.json` | How to identify a device on a port (`sequence`, regex) | unchanged |
| `serial_ports.json` | USB-serial **chip** catalog (port hardware) | Port VID/PID. If `pid` is omitted, any PID from that VID matches |
| `devices_info.json` | What the **device** is and supports (no detection commands) | `manufacturer` + `model` (same strings as `devices.json`) |

`serial_ports.json` currently lists the FTDI FT232R on Eric's COM3 (`0x0403:0x6001`), the HAMEG HO720 USB serial port (`0x0403:0xED72`), the Prolific PL2303 on COM8 (`0x067B:0x2303`), and the Silicon Labs CP210x (`0x10C4:0xEA60`) used by the MB607. Matching is by VID/PID only; COM names in `documents.note_short` are notes for people, not keys. The HMP4040 lists both the HO720 and that Prolific cable (the RS-232 lead shared with the MB607); it is not probed on every port.

A missing or invalid file shows a message and does not crash. If `devices.json` already has an error on Device Status, later file errors are logged and the app stays usable with a null match.

The picker uses `serial_ports.json` for Available / In Use "Serial Driver / Connected Device" text (`FTDI FT232R/RL/RQ`). The **Baud** dropdown is also driven by that file: a port whose VID/PID matches a chip lists that chip's `serial_parameters.baud_rates` (or `STANDARD_BAUD_RATES` clipped to `min_baud`..`max_baud` if `baud_rates` is missing). An unknown port uses the standard baud list (no 600). The **Device** dropdown lists one row per `devices.json` baud, with that baud's settings in parentheses. Picking a row in Manual mode does not shrink the Baud list and does not change Baud or Port Settings; only automatic matching may apply the device's settings. After Scan Devices or Identify succeeds on the port you are viewing, the row for the baud that worked is selected. Clicking a port row sets the bottom **Device:** line to that row's identified device (and selects its baud entry) without changing Baud or Settings. A row with no identified device shows **Nothing Identified**.

Scan Devices and Identify print a short log in the terminal. Ports are the outer loop: each port gets one `Port:` header (VID/PID, or `(no USB ID)`), then one `Device:` line per try (devices.json order, then that device's baud list). A VID/PID miss is a single `Skipped` line for that device, not one line per baud. A match stops further bauds for that device. Example:

```
Device Scanning...
Port: COM8 (0x10C4/0xEA60)
Device: SIMCom SIM7080 115200 8N1 (0x0403): Skipped, port ID doesn't match
Device: MUX Wiring MB607 460800 8N1 (0x10C4/0xEA60): No response
Device: MUX Wiring MB607 115200 8N1 (0x10C4/0xEA60): Matched
```

Results: `Matched`, `No response`, `No match: '<first ~30 chars, repr-escaped>'`, `Skipped, port ID doesn't match`, or `Error: <short msg>`. In Use ports still get a one-line skip under their `Port:` header. Ports this app has **Open** are never probed by Scan Ports, Scan Devices, auto-scan, or retest: one `Port:` header then `Skipped, port is Open`, and the Open row (status and device info) stays as-is. Identify on the open port still probes that one device.

On start, after the first Scan Ports pass, one Scan Devices pass runs even if the Scan Devices box is off. That pass does not check the box or start the one-second repeat. Later port scans do not run it again while the box stays off. If the box is already on, that scheduled pass is the one scan (it is not run twice). While the box is on, a new port that is not In Use or Open is identified before the ports still waiting, and each port's Identified or miss result is shown when that port's probe finishes. A new port is not Identified yet, so it gets the full sequence, not ping.

**Open** unchecks **Scan Ports** and **Scan Devices** and leaves **In Use** as it is. It cancels their one-second repeat and does not start a startup device scan that has not begun. If a port scan (including the 5 second Available / In Use recheck), device scan, startup one-shot, new-port identify, ping, or manual Identify is already running, Open waits for the probe already in progress. The window stays up: the button still says Open, is disabled, and Port Status shows `Waiting for scan to finish...`. That device scan then stops, so the rest of the port list is not probed. The port selected at the click is the one opened. After **Close**, the scan boxes stay off until the user turns them back on. **Close** of a port this app already holds does not change the boxes.

Identified rows (and Open rows that still have that identified device) show manufacturer, model, and short description from `devices_info.json` when present (falling back field-by-field to `devices.json`). If `sequence.identify.append_response` is true, the formatted `device_column` is appended after that name, separated by ` - ` (for example `MUX Wiring MB607 Body Control Module - Revision 1.01`). If it is false, the response text is never shown. The bottom Device Status field uses the same string.

**Select** sends each identified port's `power_off` sequence, closes and releases the port, then prints JSON in two groups and quits. `port_settings` is `port`, `baud`, `data_bits`, `stop_bits`, `parity`, and `flow_control`. `device_identified` is `manufacturer`, `model`, and `short_description` after Identify/Scan confirms a device; otherwise every one of those keys is JSON `null` (not the string `"Null"`). Both groups and every key are always present. The port is already closed when that JSON is printed. If no port is chosen, `port_settings.port` is `null`, power_off is not sent, and the window stays open. **Exit** (and the window X) sends those same `power_off` sequences, then prints both groups with every key `null`. A null `power_off` is skipped. An In Use port, or a port this app cannot open, is skipped. One port's error is logged and does not stop the others or the close. Run `python serial_port_app.py` from a terminal so you can see that JSON.

Example after identifying a SIM7080 on COM3:

```json
{
  "port_settings": {
    "port": "COM3",
    "baud": 115200,
    "data_bits": 8,
    "stop_bits": 1,
    "parity": "None",
    "flow_control": "None"
  },
  "device_identified": {
    "manufacturer": "SIMCom",
    "model": "SIM7080",
    "short_description": ""
  }
}
```

## devices.json fields

Each item under `"devices"` describes how to find one piece of equipment. A single `baudrate` still becomes a one-item list, and decimal VID/PID values are still accepted. The old `commands` / `response` shape is not loaded: Device Status shows that `devices.json` is invalid and the app does not crash. Do not strip `type` / `short_description` / `long_description` from this file; identify templates still use them. The Select JSON `device_identified` block uses only `manufacturer`, `model`, and `short_description` (prefer a `devices_info.json` match, then these fields). When nothing is identified, those three keys are JSON `null`.

- `manufacturer`, `model` — name. `type` is optional free text (not a fixed list).
- `short_description`, `long_description` — notes. The Device dropdown shows one row per baud, always with the baud and the paired settings words: `MUX Wiring  MB607  460,800 Baud  (8 - None - 1 - None)` (data - parity - stop - flow, same words as the Settings field, including `xON/xOFF`). `long_description` is not in that dropdown. A second copy of the same full label gets ` (2)`.
- `controllers` — USB-serial chips this device may sit behind (one or more `{vid, pid?}` pairs). `vid` / `pid` are hex strings (`"0x10C4"`). Scan Devices and Identify only try that device on ports whose VID matches, and whose PID matches when the controller lists one. If `pid` is omitted on a controller, any product ID from that vendor matches. If `controllers` is missing, empty, null, or has no usable `vid` values, the device is tried on **every** available port. The Device dropdown lists the full catalog (it is not filtered by the open port).
- `serial_parameters.baud_rates` — baud values tried in order (bps) when identifying the device. The Device dropdown has one row per baud (not a cross product). The picker's Baud **dropdown** is **not** this list; it comes from `serial_ports.json` as described above. `data_bits`, `parity` (`None` / `Even` / …), `stop_bits`, and `flow_control` are each a single value or a list. A list must be length 1 (shared by every baud) or the same length as `baud_rates`; any other length skips that device and, when nothing else loads, Device Status names it. Pair by index: settings[i] goes with baud_rates[i]. A scalar or a one-item list is used for every baud. A single `baudrate` number is still a one-item list. Scan probes open each baud with that pair's data bits, parity, stop bits, and flow control (`None` clears it; `RTS/CTS` sets pyserial `rtscts`). A ping of an already Identified port opens the same way. Close-time `power_off` opens with the identified record's flow, or that same device profile when the record has none. This pairing is only in `devices.json`. `devices_info.json` and `serial_ports.json` lists stay allowed choices for the Port Settings popup.
- `sequence` — keys in order: `power_on`, `hw_init`, `identify`, `ping`, `power_off`. `null` skips that step. `ping` is optional (missing or `null` means no ping) and uses the same `{steps, pass, retries, on_fail}` block as `hw_init`. Identify, and the first look at a port, run `power_on`, `hw_init`, `identify`, `power_off` only. When a scan or recheck hits a port already Identified as that device, and `ping` is set, only `ping` runs: the port is opened with that device's serial parameters, and `power_on` / `hw_init` are not run. `Ping: OK` leaves the row Identified and keeps its device text. `Ping: failed, running full sequence`, or no ping block, falls back to the full sequence; the row is demoted only if that also fails. Manual Identify always runs the full sequence. A port this app has Open is still not probed. A used step is `{steps, pass, retries, on_fail}`. Each item in `steps` is `send`, then `pause_ms`, then wait up to `timeout_ms` for `expect`, or a `pulse` (`DTR` or `RTS` held at `reset_state` for `pulse_ms`, then returned to `run_state`). An empty `send` is not written. `pass` is expect text or a Python regex, read after the last item within `timeout_ms`. For an identify step judged by `pass.regex` with no `expect`, `pause_ms` is the longest wait: the app reads while it waits and stops when the regex matches. `hw_init`, `power_on`, `power_off`, `ping`, and any item that uses `expect` still wait the full `pause_ms`. `pass.timeout_ms` is not added after that identify wait. `retries` is extra tries of the whole step (`retries` 2 means up to 3 attempts). The default is 0; the auto scan loops, so a failed step is tried again on the next pass. `on_fail` is `"stop"` or `"continue"`. `identify.pass.regex` may use named groups. `identify.device_column` is the list text. `identify.append_response` adds that text after the device name. All times are milliseconds. **Assumption (still open with Eric):** `power_off` always runs when the device defines it, even after an earlier step failed with `on_fail` `"stop"`. Exit, the window X, and Select (when a port is chosen) also send `power_off` on each port this app has identified and can still open, using that port's identified serial settings. The MUX command prompt (`ping` sends CR and expects `Enter Command`, the MB607 family) sends `x` then CR+LF and does not wait for a reply. The HMP4040 sends `SYST:LOC` plus LF so the supply leaves Remote and the front panel works again, also with no reply required. A DTR pulse is skipped, with the existing handshake message, when DTR is the flow-control line.
- `identify.append_response` — `true` or `false`. When true, Connected Device / Device Status is `manufacturer model short_description - <device_column>`. When false, the response text is never shown.

Example:

```json
{
  "devices": [
    {
      "manufacturer": "MUX Wiring",
      "model": "MB607",
      "type": "Body Control Module",
      "controllers": [
        {"vid": "0x10C4", "pid": "0xEA60"},
        {"vid": "0x067B", "pid": "0x2303"}
      ],
      "serial_parameters": {
        "baud_rates": [460800, 115200],
        "data_bits": 8,
        "parity": "None",
        "stop_bits": 1,
        "flow_control": "None"
      },
      "sequence": {
        "power_on": null,
        "hw_init": {
          "steps": [
            {"pulse": "DTR", "run_state": "High", "reset_state": "Low", "pulse_ms": 100,
             "expect": "Press CR key for command Debug Mode", "timeout_ms": 1000},
            {"pause_ms": 10},
            {"send": "\r", "pause_ms": 10},
            {"send": "debug\r", "pause_ms": 10},
            {"send": "\r", "pause_ms": 100}
          ],
          "pass": {"expect": "Enter Command", "timeout_ms": 1000},
          "retries": 0,
          "on_fail": "stop"
        },
        "identify": {
          "steps": [{"send": "I\r", "pause_ms": 500}],
          "pass": {"regex": "RevP(?P<revision>\\d+\\.\\d+)\\s+(?P<date>\\d+/\\d+/\\d+)"},
          "device_column": "Revision {revision}",
          "append_response": true,
          "retries": 0,
          "on_fail": "stop"
        },
        "ping": {
          "steps": [{"send": "\r", "pause_ms": 100}],
          "pass": {"expect": "Enter Command", "timeout_ms": 200},
          "retries": 0,
          "on_fail": "stop"
        },
        "power_off": {
          "steps": [{"send": "x\r\n", "pause_ms": 0}],
          "pass": {},
          "retries": 0,
          "on_fail": "stop"
        }
      }
    }
  ]
}
```

## serial_ports.json hardware

Every catalog entry, including the Unknown Port `0x0000:0x0000` row (and the row written when the file is missing), has the same default DB9 block: `total_pins` 9, `interfaces` `["DB9-Male"]`, pins 1–9 `DCD`, `RXD`, `TXD`, `DTR`, `GND`, `DSR`, `RTS`, `CTS`, `RI`. Voltage is `"±12"` except GND `"0.0"`. Current is `"NA"`. There is no `signal_lines` field.

## devices_info.json hardware

Every device has a `hardware` key. MB607 is the 8-pin SIP-Male list (`TX`, `RX`, `GND`, `PWR`, `nRST`, `NA`, `NA`, `CH08`) with the voltages and currents in the file. HMP4040 is the 9-pin DB9-Female RS-232 list from the HMP manual (pin 2 `TX` out of the supply, pin 3 `RX` into the supply, pin 5 `GND`, pin 7 `CTS`, pin 8 `RTS`, pin 9 `PWR` +5 V, others `NA`). SIM7080 and S-Woom32 are `"hardware": null` until pins are known. Errors in this file are still only logged.
