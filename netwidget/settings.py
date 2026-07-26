"""Persisted widget configuration.

Settings live as JSON under ``%APPDATA%\\network-widget\\config.json`` on
Windows (falls back to a portable ``config.json`` next to the module otherwise).
The :class:`Settings` dataclass holds the canonical schema; :func:`load` and
:meth:`Settings.save` round-trip it to disk with atomic writes and tolerant
merging so old/missing keys never crash the widget.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


def parse_reset_time(raw: str) -> Tuple[int, int, int]:
    """Parse an "HH:MM:SS" (or "HH:MM") string into (h, m, s).

    Falls back to (0, 0, 0) on any malformed input so a bad config never
    crashes the widget.
    """
    try:
        parts = [int(p) for p in str(raw).strip().split(":")]
    except (ValueError, AttributeError):
        return (0, 0, 0)
    if len(parts) == 3:
        h, m, s = parts
    elif len(parts) == 2:
        h, m, s = parts[0], parts[1], 0
    else:
        return (0, 0, 0)
    h = max(0, min(23, h))
    m = max(0, min(59, m))
    s = max(0, min(59, s))
    return (h, m, s)

CONFIG_DIR_ENV = "APPDATA"
CONFIG_SUBDIR = "network-widget"
CONFIG_FILENAME = "config.json"


def config_path() -> Path:
    """Return the resolved path to the config file (creating the parent dir)."""
    base = os.environ.get(CONFIG_DIR_ENV)
    if base:
        root = Path(base) / CONFIG_SUBDIR
    else:
        # Portable fallback: config next to this module's package.
        root = Path(__file__).resolve().parent.parent
    root.mkdir(parents=True, exist_ok=True)
    return root / CONFIG_FILENAME


@dataclass
class Settings:
    """All user-tunable options. Add new fields with a default to stay
    backward/forward compatible with existing config files."""

    # --- Timings -----------------------------------------------------------
    refresh_ms: int = 1000          # sampling cadence for the widget's tick
    graph_points: int = 60          # rolling-history length of the sparkline

    # --- Interface ---------------------------------------------------------
    interface: str = "auto"         # "auto" (aggregate) or a NIC name
    show_graph: bool = True         # sparkline visibility toggle

    # --- Appearance --------------------------------------------------------
    theme: str = "dark"             # "dark" | "light"
    opacity: float = 0.92           # window alpha in [0.0, 1.0]
    always_on_top: bool = True
    widget_x: int = -1              # screen coords; -1 = default (top-right)
    widget_y: int = -1

    # --- Alerts ------------------------------------------------------------
    # A threshold value of 0 disables that particular condition.
    alert_enabled: bool = False
    dl_speed_alert_mbps: float = 0.0
    ul_speed_alert_mbps: float = 0.0
    dl_total_alert_gb: float = 0.0
    # Delivery methods (independent toggles).
    alert_visual: bool = True
    alert_sound: bool = True
    alert_toast: bool = False
    alert_cooldown_s: float = 30.0  # min seconds between repeats of same alert

    # --- Daily reset / period limits --------------------------------------
    # Counters reset every day at this wall-clock time (24h "HH:MM:SS").
    # The widget tracks download/upload totals since the last reset and can
    # alert when a period's usage exceeds these caps (0 = no limit).
    daily_reset_time: str = "00:00:00"   # when the daily window rolls over
    daily_dl_limit_gb: float = 0.0       # 0 disables the download cap
    daily_ul_limit_gb: float = 0.0       # 0 disables the upload cap
    daily_alert_enabled: bool = True     # fire alerts when a cap is crossed
    # Block (throttle/halt monitoring) once a cap is hit until next reset.
    # True = "hard limit": widget shows a LIMIT banner and stops counting.
    daily_block_on_limit: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Settings":
        """Build Settings, keeping defaults for unknown/missing keys."""
        if not data:
            return cls()
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid}
        return cls(**filtered)

    def save(self, path: Path | None = None) -> None:
        """Atomically write the config to disk (temp file + replace)."""
        target = path or config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(self.to_dict(), indent=2)
        # Write to a temp file in the same dir, then os.replace for atomicity.
        fd, tmp = tempfile.mkstemp(
            prefix=".cfg_", suffix=".json", dir=str(target.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(data)
            os.replace(tmp, target)
        except Exception:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise


def load() -> Settings:
    """Load settings from disk, returning defaults on any error."""
    path = config_path()
    try:
        if path.exists():
            with path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            return Settings.from_dict(data)
    except (OSError, ValueError):
        # Corrupt or unreadable config - fall back to defaults silently.
        pass
    return Settings()
