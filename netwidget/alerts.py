"""Threshold alerts for the network widget.

The :class:`AlertEngine` evaluates the latest :class:`~netwidget.monitor.Sample`
against the user's configured thresholds. Each condition that fires is reported
as an :class:`AlertEvent`; the widget decides what to *do* with it (flash, beep,
toast). This keeps the engine pure-ish and easy to unit-test, while the
side-effecting delivery lives in :class:`AlertDispatcher`.

Cooldown/debounce is keyed per-condition so a sustained high-speed link beeps
once, not once per tick.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from enum import Enum
from time import monotonic
from typing import Callable, List, Optional

from .monitor import Sample
from .settings import Settings

# 1 byte/s = 8 bits/s; thresholds are in Mbps (megabits).
BITS_PER_BYTE = 8
MBPS = 1_000_000
GB = 1_000_000_000


class AlertKind(str, Enum):
    DL_SPEED = "dl_speed"
    UL_SPEED = "ul_speed"
    DL_TOTAL = "dl_total"
    DAILY_DL = "daily_dl"
    DAILY_UL = "daily_ul"


@dataclass
class AlertEvent:
    kind: AlertKind
    message: str
    value: float           # the measured value that crossed the threshold
    threshold: float       # the configured limit


@dataclass
class AlertEngine:
    """Stateless-with-cooldown evaluator. ``evaluate`` returns new events only."""

    settings: Settings
    _last_fired: dict = field(default_factory=dict)  # kind -> monotonic ts

    def _cooldown_ok(self, kind: AlertKind, now: float) -> bool:
        last = self._last_fired.get(kind)
        if last is None:
            return True
        return (now - last) >= self.settings.alert_cooldown_s

    def _mark(self, kind: AlertKind, now: float) -> None:
        self._last_fired[kind] = now

    def evaluate(self, sample: Sample) -> List[AlertEvent]:
        """Return alerts whose conditions are freshly met (respecting cooldown).

        Returns an empty list when alerts are globally disabled or nothing
        exceeds a configured threshold.
        """
        s = self.settings
        if not s.alert_enabled:
            return []

        now = monotonic()
        events: List[AlertEvent] = []

        # Download speed threshold (Mbps).
        if s.dl_speed_alert_mbps > 0:
            dl_mbps = sample.dl_bps * BITS_PER_BYTE / MBPS
            if dl_mbps > s.dl_speed_alert_mbps and self._cooldown_ok(
                AlertKind.DL_SPEED, now
            ):
                events.append(
                    AlertEvent(
                        kind=AlertKind.DL_SPEED,
                        message=f"Download {dl_mbps:.1f} Mbps exceeds "
                                f"{s.dl_speed_alert_mbps:.1f} Mbps",
                        value=dl_mbps,
                        threshold=s.dl_speed_alert_mbps,
                    )
                )
                self._mark(AlertKind.DL_SPEED, now)

        # Upload speed threshold (Mbps).
        if s.ul_speed_alert_mbps > 0:
            ul_mbps = sample.ul_bps * BITS_PER_BYTE / MBPS
            if ul_mbps > s.ul_speed_alert_mbps and self._cooldown_ok(
                AlertKind.UL_SPEED, now
            ):
                events.append(
                    AlertEvent(
                        kind=AlertKind.UL_SPEED,
                        message=f"Upload {ul_mbps:.1f} Mbps exceeds "
                                f"{s.ul_speed_alert_mbps:.1f} Mbps",
                        value=ul_mbps,
                        threshold=s.ul_speed_alert_mbps,
                    )
                )
                self._mark(AlertKind.UL_SPEED, now)

        # Cumulative download volume threshold (GB).
        if s.dl_total_alert_gb > 0:
            dl_gb = sample.dl_total / GB
            if dl_gb > s.dl_total_alert_gb and self._cooldown_ok(
                AlertKind.DL_TOTAL, now
            ):
                events.append(
                    AlertEvent(
                        kind=AlertKind.DL_TOTAL,
                        message=f"Downloaded {dl_gb:.2f} GB exceeds "
                                f"{s.dl_total_alert_gb:.2f} GB",
                        value=dl_gb,
                        threshold=s.dl_total_alert_gb,
                    )
                )
                self._mark(AlertKind.DL_TOTAL, now)

        # Daily-period limits. These only fire when daily alerts are enabled
        # (separate master switch from the speed alerts above).
        if s.daily_alert_enabled:
            if s.daily_dl_limit_gb > 0:
                dl_daily_gb = sample.dl_daily / GB
                if dl_daily_gb > s.daily_dl_limit_gb and self._cooldown_ok(
                    AlertKind.DAILY_DL, now
                ):
                    events.append(
                        AlertEvent(
                            kind=AlertKind.DAILY_DL,
                            message=f"Daily download {dl_daily_gb:.2f} GB exceeds "
                                    f"limit {s.daily_dl_limit_gb:.2f} GB",
                            value=dl_daily_gb,
                            threshold=s.daily_dl_limit_gb,
                        )
                    )
                    self._mark(AlertKind.DAILY_DL, now)

            if s.daily_ul_limit_gb > 0:
                ul_daily_gb = sample.ul_daily / GB
                if ul_daily_gb > s.daily_ul_limit_gb and self._cooldown_ok(
                    AlertKind.DAILY_UL, now
                ):
                    events.append(
                        AlertEvent(
                            kind=AlertKind.DAILY_UL,
                            message=f"Daily upload {ul_daily_gb:.2f} GB exceeds "
                                    f"limit {s.daily_ul_limit_gb:.2f} GB",
                            value=ul_daily_gb,
                            threshold=s.daily_ul_limit_gb,
                        )
                    )
                    self._mark(AlertKind.DAILY_UL, now)

        return events


# --------------------------------------------------------------------------- #
# Delivery (side effects)
# --------------------------------------------------------------------------- #


# Visual callback signature: (active: bool) -> None. The dispatcher pulses the
# widget red while True and restores it when False.
VisualCallback = Callable[[bool], None]


class AlertDispatcher:
    """Routes :class:`AlertEvent`s to the configured delivery channels.

    Kept separate from the engine so the GUI can register callbacks without
    the engine knowing about Tk. The toast path shells out to PowerShell so we
    don't pull in an extra dependency just for notifications.
    """

    # Duration (s) the visual alert stays "on" after any event fires.
    VISUAL_HOLD_S = 2.0

    def __init__(self, settings: Settings, visual_cb: Optional[VisualCallback] = None) -> None:
        self.settings = settings
        self._visual_cb = visual_cb
        self._visual_until = 0.0

    def update_settings(self, settings: Settings) -> None:
        self.settings = settings

    def set_visual_cb(self, cb: VisualCallback) -> None:
        self._visual_cb = cb

    def dispatch(self, events: List[AlertEvent]) -> None:
        if not events:
            return
        s = self.settings
        title = "Network Widget Alert"
        messages = [e.message for e in events]
        body = "; ".join(messages)

        if s.alert_visual and self._visual_cb:
            self._visual_until = monotonic() + self.VISUAL_HOLD_S
            self._visual_cb(True)

        if s.alert_sound:
            self._beep()

        if s.alert_toast:
            # Best-effort; failures (e.g. no Action Center) are silently ignored.
            for msg in messages:
                self._toast(title, msg)

    def tick(self) -> None:
        """Called each widget tick to let the visual alert auto-expire."""
        if self._visual_until and monotonic() > self._visual_until:
            self._visual_until = 0.0
            if self._visual_cb:
                self._visual_cb(False)

    # --- delivery primitives ------------------------------------------------

    @staticmethod
    def _beep() -> None:
        try:
            import winsound  # Windows-only; no-op elsewhere.
            winsound.Beep(2000, 250)
        except Exception:
            pass

    @staticmethod
    def _toast(title: str, body: str) -> None:
        """Fire a Windows toast via PowerShell (no extra dependency)."""
        if sys.platform != "win32":
            return
        # Escape single quotes for the PowerShell string literal.
        t = title.replace("'", "''")
        b = body.replace("'", "''")
        script = (
            "[reflection.assembly]::loadwithpartialname('System.Windows.Forms') "
            "> $null; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; "
            "$n.Visible = $true; "
            f"$n.ShowBalloonTip(5000, '{t}', '{b}', "
            "'Info'); Start-Sleep -Seconds 6; $n.Dispose()"
        )
        try:
            subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
            )
        except Exception:
            pass
