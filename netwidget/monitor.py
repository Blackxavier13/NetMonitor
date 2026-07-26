"""Network sampling via psutil.

:class:`NetMonitor` reads per-NIC byte counters and converts the delta between
two samples into a throughput in bytes/second. It also tracks cumulative
session totals so the widget can show "downloaded X since launch" and so the
alert engine can fire on a data-volume cap.

psutil is the only third-party dependency of the whole package, so importing it
is kept local to this module: a missing install surfaces as a clear error from
:func:`require_psutil` rather than an import crash on startup.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from time import monotonic
from typing import List, Optional, Tuple

from .settings import parse_reset_time

try:
    import psutil  # type: ignore
    _HAS_PSUTIL = True
except ImportError:  # pragma: no cover - exercised by main.py's guard
    psutil = None  # type: ignore
    _HAS_PSUTIL = False


class PsutilMissingError(RuntimeError):
    """Raised when psutil is not installed."""


def require_psutil() -> None:
    """Raise a helpful error if psutil isn't importable."""
    if not _HAS_PSUTIL:
        raise PsutilMissingError(
            "psutil is required. Install it with:  pip install -r requirements.txt"
        )


@dataclass
class Sample:
    """One snapshot of throughput + cumulative totals."""

    dl_bps: float       # download bytes/sec for this interval
    ul_bps: float       # upload bytes/sec for this interval
    dl_total: int       # cumulative bytes downloaded this session
    ul_total: int       # cumulative bytes uploaded this session
    ts: float           # monotonic timestamp of the sample
    # Daily-period totals (since the last reset-clock rollover).
    dl_daily: int = 0
    ul_daily: int = 0
    # Wall-clock time the current daily window started (datetime, or None
    # if daily tracking is disabled).
    period_start: Optional[datetime] = None


def list_interfaces() -> List[str]:
    """Return NIC names psutil can see (for the settings dropdown)."""
    if not _HAS_PSUTIL:
        return []
    try:
        return sorted(psutil.net_io_counters(pernic=True).keys())
    except Exception:
        return []


def format_speed(bps: float) -> str:
    """Human-readable speed: B/s, KB/s, or MB/s."""
    if bps < 1024:
        return f"{bps:5.1f} B/s"
    if bps < 1024 * 1024:
        return f"{bps / 1024:5.1f} KB/s"
    return f"{bps / (1024 * 1024):5.2f} MB/s"


def format_bytes(n: int) -> str:
    """Human-readable volume: B, KB, MB, GB."""
    if n < 1024:
        return f"{n} B"
    if n < 1024 ** 2:
        return f"{n / 1024:.1f} KB"
    if n < 1024 ** 3:
        return f"{n / (1024 ** 2):.1f} MB"
    return f"{n / (1024 ** 3):.2f} GB"


class NetMonitor:
    """Polls psutil and produces :class:`Sample` values.

    The monitor holds only the previous raw reading; the *first* call to
    :meth:`sample` primes it and returns a zero-speed sample, so callers can
    treat every tick uniformly.
    """

    def __init__(self, interface: str = "auto", daily_reset_time: str = "00:00:00") -> None:
        require_psutil()
        self.set_interface(interface)
        self._reset_totals()
        # Daily-window bookkeeping.
        self.daily_reset_time = daily_reset_time
        self.dl_daily = 0
        self.ul_daily = 0
        self.period_start: Optional[datetime] = None
        self._start_period()

    def _reset_totals(self) -> None:
        self.dl_total = 0
        self.ul_total = 0
        self._last_bytes: Optional[Tuple[int, int]] = None
        self._last_ts: Optional[float] = None
        self._primed = False

    def reset(self) -> None:
        """Zero the cumulative session AND daily counters."""
        self._reset_totals()
        self.dl_daily = 0
        self.ul_daily = 0
        self._start_period()

    # --- daily window -------------------------------------------------------

    def _start_period(self) -> None:
        """Begin a new daily period at the most recent past reset time."""
        h, m, s = parse_reset_time(self.daily_reset_time)
        now = datetime.now()
        # The period boundary most recently passed at or before `now`.
        boundary = now.replace(hour=h, minute=m, second=s, microsecond=0)
        if boundary > now:
            boundary -= timedelta(days=1)
        self.period_start = boundary

    def set_reset_time(self, daily_reset_time: str) -> None:
        """Update the daily reset clock. Recomputes the current period start
        without zeroing today's accumulated totals."""
        self.daily_reset_time = daily_reset_time
        if self.period_start is None:
            self._start_period()

    def reset_daily(self) -> None:
        """Manually roll over the daily window (zeroes daily totals)."""
        self.dl_daily = 0
        self.ul_daily = 0
        self._start_period()

    def _check_rollover(self) -> bool:
        """If the reset clock has passed, start a new period. Returns True if
        a rollover happened during this call."""
        if self.period_start is None:
            return False
        h, m, s = parse_reset_time(self.daily_reset_time)
        now = datetime.now()
        # Next boundary after the current period start.
        next_boundary = self.period_start.replace(
            hour=h, minute=m, second=s, microsecond=0
        )
        if next_boundary <= self.period_start:
            next_boundary += timedelta(days=1)
        if now < next_boundary:
            return False
        # Catch up if multiple boundaries passed (e.g. machine was asleep or
        # the clock jumped): advance to the most recent past boundary.
        self.dl_daily = 0
        self.ul_daily = 0
        latest = next_boundary
        while latest + timedelta(days=1) <= now:
            latest += timedelta(days=1)
        self.period_start = latest
        return True

    def set_interface(self, interface: str) -> None:
        """Switch which NIC to watch; ``"auto"`` aggregates all non-loopback."""
        self.interface = interface or "auto"
        # A NIC change invalidates the running delta baseline.
        self._last_bytes = None
        self._last_ts = None
        self._primed = False

    # --- raw counters ------------------------------------------------------

    def _read_bytes(self) -> Tuple[int, int]:
        """Return (bytes_recv, bytes_sent) for the configured interface."""
        pernic = psutil.net_io_counters(pernic=True)  # type: ignore[union-attr]
        if self.interface == "auto":
            dl = ul = 0
            for name, stat in pernic.items():
                if self._is_loopback(name):
                    continue
                dl += stat.bytes_recv
                ul += stat.bytes_sent
            return dl, ul
        stat = pernic.get(self.interface)
        if stat is None:
            # NIC vanished (e.g. Wi-Fi disabled) - fall back to aggregate.
            agg = psutil.net_io_counters(pernic=False)  # type: ignore[union-attr]
            return agg.bytes_recv, agg.bytes_sent
        return stat.bytes_recv, stat.bytes_sent

    @staticmethod
    def _is_loopback(name: str) -> bool:
        low = name.lower()
        return low == "lo" or low.startswith("loopback")

    # --- sampling ----------------------------------------------------------

    def sample(self) -> Sample:
        """Take a reading and return throughput + cumulative totals."""
        now = monotonic()
        dl_raw, ul_raw = self._read_bytes()

        if not self._primed:
            # First tick establishes the baseline; no delta to report yet.
            self._last_bytes = (dl_raw, ul_raw)
            self._last_ts = now
            self._primed = True
            return Sample(
                0.0, 0.0, self.dl_total, self.ul_total, now,
                dl_daily=self.dl_daily, ul_daily=self.ul_daily,
                period_start=self.period_start,
            )

        prev_dl, prev_ul = self._last_bytes or (dl_raw, ul_raw)
        prev_ts = self._last_ts or now
        dt = max(now - prev_ts, 1e-6)  # guard against zero elapsed

        d_dl = max(dl_raw - prev_dl, 0)
        d_ul = max(ul_raw - prev_ul, 0)
        # Counters can wrap or reset on NIC change; clamp negatives to 0.

        self.dl_total += d_dl
        self.ul_total += d_ul
        # Roll over the daily window if the reset clock has passed, then
        # add this interval's traffic to the current daily totals.
        self._check_rollover()
        self.dl_daily += d_dl
        self.ul_daily += d_ul
        self._last_bytes = (dl_raw, ul_raw)
        self._last_ts = now

        return Sample(
            d_dl / dt, d_ul / dt,
            self.dl_total, self.ul_total, now,
            dl_daily=self.dl_daily, ul_daily=self.ul_daily,
            period_start=self.period_start,
        )
