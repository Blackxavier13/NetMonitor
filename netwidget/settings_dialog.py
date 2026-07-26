"""Settings dialog.

A modal :class:`~tkinter.Toplevel` that lets the user edit timings, thresholds,
and appearance. On **Save** it calls back into the widget so changes apply live
(no restart); **Cancel** discards. Edits are buffered in the dialog's own Tk
variables and only written back to :class:`Settings` on Save, so an in-flight
edit never disturbs the running widget mid-tick.

Layout: each section is its own packed frame. The section frame itself holds
the heading label AND the fields inside it, so nothing is orphaned/hidden.
"""

from __future__ import annotations

from tkinter import (
    Toplevel, StringVar, IntVar, DoubleVar, BooleanVar,
    Label, Entry, Button, Checkbutton, OptionMenu, Frame,
)
from typing import Callable, Optional

from .monitor import list_interfaces
from .settings import Settings

ApplyCallback = Callable[[Settings], None]


class SettingsDialog:
    """Builds and runs the settings window."""

    def __init__(
        self,
        parent,
        settings: Settings,
        on_apply: ApplyCallback,
    ) -> None:
        self.original = settings
        # Work on a throwaway copy so Cancel leaves the live settings untouched.
        self.work = Settings(**settings.to_dict())
        self.on_apply = on_apply

        self.win = Toplevel(parent)
        self.win.title("Network Widget Settings")
        self.win.transient(parent)
        self.win.grab_set()
        self.win.resizable(False, False)
        self.win.configure(padx=14, pady=12)

        self._vars: dict = {}

        # Build each section as a child frame of the window.
        self._build_timings(self._section("Timings"))
        self._build_interface(self._section("Interface"))
        self._build_appearance(self._section("Appearance"))
        self._build_alerts(self._section("Alerts"))
        self._build_daily(self._section("Daily limits"))
        self._build_buttons()

        # Position near the widget.
        self.win.update_idletasks()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        self.win.geometry(f"+{px - 60}+{py - 40}")

        # Close button (X) acts like Cancel.
        self.win.protocol("WM_DELETE_WINDOW", self._cancel)

    # ------------------------------------------------------------------ #
    # Section helpers
    # ------------------------------------------------------------------ #

    def _section(self, title: str) -> Frame:
        """Create a packed section frame with a bold heading.

        Returns the section frame so the caller can add fields directly into
        it (this is the fix: the returned frame is the one already packed).
        """
        section = Frame(self.win, bd=0)
        section.pack(fill="x", pady=(10, 0))
        Label(
            section, text=title,
            font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x")
        # Thin divider under the heading for readability.
        Label(section, height=1, bd=0).pack(fill="x")
        return section

    def _row(self, parent: Frame) -> Frame:
        """A label + widget row packed into the parent section."""
        row = Frame(parent)
        row.pack(fill="x", pady=1)
        return row

    def _field(self, parent: Frame, label: str, var, width: int = 12) -> Entry:
        """Label on the left, entry on the right."""
        row = self._row(parent)
        Label(row, text=label, width=28, anchor="w").pack(side="left")
        e = Entry(row, textvariable=var, width=width)
        e.pack(side="left")
        return e

    # ------------------------------------------------------------------ #
    # Section builders
    # ------------------------------------------------------------------ #

    def _build_timings(self, sec: Frame) -> None:
        v = IntVar(value=self.work.refresh_ms)
        self._vars["refresh_ms"] = v
        self._field(sec, "Refresh interval (ms):", v)
        g = IntVar(value=self.work.graph_points)
        self._vars["graph_points"] = g
        self._field(sec, "Graph history points:", g)

    def _build_interface(self, sec: Frame) -> None:
        row = self._row(sec)
        Label(row, text="Network adapter:", width=28, anchor="w").pack(side="left")
        nics = ["auto"] + list_interfaces()
        if self.work.interface not in nics:
            nics.append(self.work.interface)
        v = StringVar(value=self.work.interface)
        self._vars["interface"] = v
        OptionMenu(row, v, self.work.interface, *nics).pack(side="left")

    def _build_appearance(self, sec: Frame) -> None:
        row = self._row(sec)
        Label(row, text="Theme:", width=28, anchor="w").pack(side="left")
        v = StringVar(value=self.work.theme)
        self._vars["theme"] = v
        OptionMenu(row, v, self.work.theme, "dark", "light").pack(side="left")

        o = DoubleVar(value=self.work.opacity)
        self._vars["opacity"] = o
        self._field(sec, "Window opacity (0.3-1.0):", o)

        t = BooleanVar(value=self.work.always_on_top)
        self._vars["always_on_top"] = t
        Checkbutton(sec, text="Always on top", variable=t).pack(anchor="w", pady=1)

        sg = BooleanVar(value=self.work.show_graph)
        self._vars["show_graph"] = sg
        Checkbutton(sec, text="Show graph", variable=sg).pack(anchor="w")

    def _build_alerts(self, sec: Frame) -> None:
        en = BooleanVar(value=self.work.alert_enabled)
        self._vars["alert_enabled"] = en
        Checkbutton(sec, text="Enable alerts", variable=en).pack(anchor="w", pady=1)

        dl = DoubleVar(value=self.work.dl_speed_alert_mbps)
        self._vars["dl_speed_alert_mbps"] = dl
        self._field(sec, "DL speed limit (Mbps, 0=off):", dl)
        ul = DoubleVar(value=self.work.ul_speed_alert_mbps)
        self._vars["ul_speed_alert_mbps"] = ul
        self._field(sec, "UL speed limit (Mbps, 0=off):", ul)
        tot = DoubleVar(value=self.work.dl_total_alert_gb)
        self._vars["dl_total_alert_gb"] = tot
        self._field(sec, "DL total limit (GB, 0=off):", tot)
        cd = DoubleVar(value=self.work.alert_cooldown_s)
        self._vars["alert_cooldown_s"] = cd
        self._field(sec, "Repeat cooldown (seconds):", cd)

        Label(sec, text="Alert me by:", anchor="w").pack(fill="x", pady=(8, 0))
        vis = BooleanVar(value=self.work.alert_visual)
        self._vars["alert_visual"] = vis
        Checkbutton(sec, text="Flash the widget", variable=vis).pack(anchor="w")
        snd = BooleanVar(value=self.work.alert_sound)
        self._vars["alert_sound"] = snd
        Checkbutton(sec, text="Play a sound", variable=snd).pack(anchor="w")
        tst = BooleanVar(value=self.work.alert_toast)
        self._vars["alert_toast"] = tst
        Checkbutton(sec, text="Show a toast notification", variable=tst).pack(anchor="w")

    def _build_daily(self, sec: Frame) -> None:
        # Reset time as a text field "HH:MM:SS" (free-form but validated).
        rt = StringVar(value=self.work.daily_reset_time)
        self._vars["daily_reset_time"] = rt
        self._field(sec, "Reset counters at (HH:MM:SS):", rt, width=10)

        dl = DoubleVar(value=self.work.daily_dl_limit_gb)
        self._vars["daily_dl_limit_gb"] = dl
        self._field(sec, "Daily download limit (GB, 0=off):", dl)
        ul = DoubleVar(value=self.work.daily_ul_limit_gb)
        self._vars["daily_ul_limit_gb"] = ul
        self._field(sec, "Daily upload limit (GB, 0=off):", ul)

        en = BooleanVar(value=self.work.daily_alert_enabled)
        self._vars["daily_alert_enabled"] = en
        Checkbutton(sec, text="Alert when a daily limit is crossed",
                    variable=en).pack(anchor="w", pady=1)
        blk = BooleanVar(value=self.work.daily_block_on_limit)
        self._vars["daily_block_on_limit"] = blk
        Checkbutton(sec, text="Block / stop counting after limit hit",
                    variable=blk).pack(anchor="w")

    def _build_buttons(self) -> None:
        bar = Frame(self.win)
        bar.pack(fill="x", pady=(14, 0))
        Button(bar, text="Cancel", width=10, command=self._cancel).pack(side="right", padx=(4, 0))
        Button(bar, text="Save", width=10, command=self._save).pack(side="right")

    # ------------------------------------------------------------------ #
    # Actions
    # ------------------------------------------------------------------ #

    def _collect(self) -> Optional[Settings]:
        """Pull widget vars back into the working Settings.

        Returns None (and shows a message box) on validation failure so the
        dialog stays open for correction.
        """
        try:
            self.work.refresh_ms = max(int(self._vars["refresh_ms"].get()), 100)
            self.work.graph_points = max(int(self._vars["graph_points"].get()), 4)
            self.work.interface = self._vars["interface"].get() or "auto"
            self.work.theme = self._vars["theme"].get()
            self.work.opacity = max(0.3, min(1.0, float(self._vars["opacity"].get())))
            self.work.always_on_top = self._vars["always_on_top"].get()
            self.work.show_graph = self._vars["show_graph"].get()

            self.work.alert_enabled = self._vars["alert_enabled"].get()
            self.work.dl_speed_alert_mbps = max(0.0, float(self._vars["dl_speed_alert_mbps"].get()))
            self.work.ul_speed_alert_mbps = max(0.0, float(self._vars["ul_speed_alert_mbps"].get()))
            self.work.dl_total_alert_gb = max(0.0, float(self._vars["dl_total_alert_gb"].get()))
            self.work.alert_cooldown_s = max(1.0, float(self._vars["alert_cooldown_s"].get()))
            self.work.alert_visual = self._vars["alert_visual"].get()
            self.work.alert_sound = self._vars["alert_sound"].get()
            self.work.alert_toast = self._vars["alert_toast"].get()

            # Daily limits: normalise the reset time so it always round-trips
            # cleanly even if the user typed "2:30" instead of "02:30:00".
            from .settings import parse_reset_time
            h, m, s = parse_reset_time(self._vars["daily_reset_time"].get())
            self.work.daily_reset_time = f"{h:02d}:{m:02d}:{s:02d}"
            self.work.daily_dl_limit_gb = max(0.0, float(self._vars["daily_dl_limit_gb"].get()))
            self.work.daily_ul_limit_gb = max(0.0, float(self._vars["daily_ul_limit_gb"].get()))
            self.work.daily_alert_enabled = self._vars["daily_alert_enabled"].get()
            self.work.daily_block_on_limit = self._vars["daily_block_on_limit"].get()
            return self.work
        except (ValueError, TypeError):
            from tkinter import messagebox
            messagebox.showerror(
                "Invalid input",
                "Please enter valid numbers for all numeric fields.",
                parent=self.win,
            )
            return None

    def _save(self) -> None:
        collected = self._collect()
        if collected is None:
            return
        # Preserve the on-disk window position from the live settings.
        collected.widget_x = self.original.widget_x
        collected.widget_y = self.original.widget_y
        self.on_apply(collected)
        self.win.destroy()

    def _cancel(self) -> None:
        self.win.destroy()
