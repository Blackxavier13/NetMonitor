# Network Usage Widget

A small, always-on-top **Windows desktop widget** that shows live network
throughput (download / upload), cumulative session totals, and a rolling
sparkline — with **customizable timings and configurable alerts**.

Built with Python + Tkinter. The only third-party dependency is
[`psutil`](https://pypi.org/project/psutil/) for reading network stats.

---

## Features

- **Live download / upload speeds** (auto-formatted B/s → KB/s → MB/s).
- **Cumulative session totals** since the widget launched.
- **Rolling sparkline graph** showing recent throughput (toggleable).
- **Customizable timings** — refresh interval and graph history length.
- **Configurable alerts** with three independent trigger conditions:
  - Download speed exceeds X Mbps
  - Upload speed exceeds X Mbps
  - Cumulative download exceeds X GB
- **Choose your delivery methods** per alert: flash the widget, play a sound,
  and/or show a Windows toast notification.
- **Per-NIC selection** — monitor a specific adapter or auto-aggregate all.
- **Drag anywhere to move** the widget; position is remembered on close.
- **Themes** (dark / light), adjustable opacity, always-on-top toggle.
- **Persisted settings** in `%APPDATA%\network-widget\config.json`.
- Settings changes apply **live** — no restart required.

---

## Requirements

- Windows 10 / 11
- Python 3.10+ (developed on 3.14)
- `psutil` (installed automatically by `run.bat`, or via `requirements.txt`)

---

## Quick start

```bat
:: Easiest: installs psutil if missing and launches detached
network-widget\run.bat
```

or manually:

```bat
cd network-widget
pip install -r requirements.txt
python -m netwidget        :: console-attached (errors show inline)
:: or
pythonw -m netwidget       :: detached (no console window)
```

---

## Using the widget

| Action            | How                                              |
| ----------------- | ------------------------------------------------ |
| Move              | Left-click + drag anywhere on the widget         |
| Open menu         | Right-click the widget                           |
| Open settings     | Right-click → **Settings...**                    |
| Pause / resume    | Right-click → **Pause** / **Resume**             |
| Reset counters    | Right-click → **Reset counters**                 |
| Show / hide graph | Right-click → **Toggle graph**                   |
| Quit              | Right-click → **Quit**                           |

### Setting an alert (example)

1. Right-click → **Settings...**
2. Tick **Enable alerts**.
3. Set, e.g., **DL speed alert (Mbps)** to `50`.
4. Under **Delivery**, tick the channels you want (Flash / Sound / Toast).
5. Click **Save**. The threshold takes effect immediately.

To **test** that alerts work, set a deliberately low speed threshold (e.g.
`0.5 Mbps`) — any normal browsing will trip it.

---

## Project layout

```
network-widget/
├── README.md
├── requirements.txt          # psutil
├── run.bat                   # one-click launcher
└── netwidget/
    ├── __init__.py
    ├── main.py               # entry point: python -m netwidget
    ├── settings.py           # Settings dataclass + JSON persistence
    ├── monitor.py            # psutil sampling + throughput/totals
    ├── alerts.py             # threshold engine + delivery (sound/toast/flash)
    ├── sparkline.py          # rolling Canvas graph
    ├── widget.py             # frameless topmost window, drag, menu, tick loop
    └── settings_dialog.py    # live-applied settings UI
```

---

## Configuration file

Settings are stored at `%APPDATA%\network-widget\config.json`. Deleting this
file resets everything to defaults. The schema is tolerant — unknown keys are
ignored, and missing keys fall back to defaults, so manual edits are safe.

---

## Troubleshooting

- **"psutil is required"** — run `pip install -r requirements.txt`, or just use
  `run.bat`, which installs it automatically.
- **Toast notifications don't appear** — ensure Windows **Notifications &
  actions** are enabled; the widget uses balloon tips via PowerShell, which
  some stripped-down systems disable. Sound and flash still work regardless.
- **Widget shows 0 B/s** — the first tick primes the baseline (shows 0); speeds
  appear from the second tick onward. If it stays at 0, try selecting your
  specific adapter in Settings instead of `auto`.
