"""The visible desktop widget.

:class:`NetWidget` builds the frameless, always-on-top Tk window, drives the
sampling loop with ``after()``, and wires the monitor + sparkline + alert
engine together. It also owns drag-to-move behaviour and the right-click menu.

Threading note: everything runs on the Tk main thread. psutil reads are cheap
(µs), so blocking the event loop briefly each tick is fine and keeps the code
simple - no locks needed.
"""

from __future__ import annotations

from tkinter import Frame, Label, Menu, Misc

from .alerts import AlertDispatcher, AlertEngine
from .monitor import NetMonitor, format_bytes, format_speed
from .settings import Settings
from .sparkline import Sparkline

# Per-theme palette. Keys: bg, fg, accent (dimmed text), dl, ul, alert.
THEMES = {
    "dark": dict(bg="#1e1e2e", fg="#e8e8f0", accent="#8888aa",
                 dl="#4caf50", ul="#2196f3", alert="#d32f2f",
                 graph_bg="#15151f"),
    "light": dict(bg="#f5f5f8", fg="#1a1a2e", accent="#666688",
                  dl="#2e7d32", ul="#1565c0", alert="#c62828",
                  graph_bg="#e8e8ee"),
}

WIDGET_WIDTH = 200


class NetWidget:
    """Controller for the whole widget UI and its update loop."""

    def __init__(self, root: Misc, settings: Settings) -> None:
        self.root = root
        self.settings = settings
        self.paused = False
        self._alert_active = False

        # Core services.
        self.monitor = NetMonitor(
            interface=settings.interface,
            daily_reset_time=settings.daily_reset_time,
        )
        self.alert_engine = AlertEngine(settings=settings)
        self.dispatcher = AlertDispatcher(settings=settings)
        # Sparkline is created in _build_ui; colours come from the theme.

        self._build_window()
        self._build_ui()
        # Register the visual callback now that labels exist.
        self.dispatcher.set_visual_cb(self._set_alert_visual)

        # Schedule the first tick.
        self._schedule_next()

    # ------------------------------------------------------------------ #
    # Window setup
    # ------------------------------------------------------------------ #

    def _build_window(self) -> None:
        self.root.overrideredirect(True)  # frameless: no title bar/borders
        self.root.attributes("-topmost", self.settings.always_on_top)
        self.root.attributes("-alpha", self.settings.opacity)

        # Position: restore saved coords, else default to top-right corner.
        x, y = self.settings.widget_x, self.settings.widget_y
        if x < 0 or y < 0:
            sw = self.root.winfo_screenwidth()
            # Leave a margin from the right/top edges.
            x = sw - WIDGET_WIDTH - 24
            y = 24
        self.root.geometry(f"{WIDGET_WIDTH}x168+{x}+{y}")

    def _palette(self) -> dict:
        return THEMES.get(self.settings.theme, THEMES["dark"])

    def _build_ui(self) -> None:
        pal = self._palette()
        bg = pal["bg"]
        self.frame = Frame(self.root, bg=bg)
        self.frame.pack(fill="both", expand=True)

        # Title / header.
        self.title_lbl = Label(
            self.frame, text="Network", bg=bg, fg=pal["accent"],
            font=("Segoe UI", 8, "bold"), anchor="w",
        )
        self.title_lbl.pack(fill="x", padx=10, pady=(6, 0))

        # Download row.
        self.dl_lbl = Label(
            self.frame, text="▼  --", bg=bg, fg=pal["dl"],
            font=("Consolas", 11, "bold"), anchor="w",
        )
        self.dl_lbl.pack(fill="x", padx=10)

        # Upload row.
        self.ul_lbl = Label(
            self.frame, text="▲  --", bg=bg, fg=pal["ul"],
            font=("Consolas", 11, "bold"), anchor="w",
        )
        self.ul_lbl.pack(fill="x", padx=10)

        # Totals row.
        self.tot_lbl = Label(
            self.frame, text="↓ 0   ↑ 0", bg=bg, fg=pal["accent"],
            font=("Segoe UI", 8), anchor="w",
        )
        self.tot_lbl.pack(fill="x", padx=10)

        # Daily-period usage row: "Today ↓ X / limit GB   ↑ Y".
        self.daily_lbl = Label(
            self.frame, text="Today --", bg=bg, fg=pal["accent"],
            font=("Segoe UI", 8), anchor="w",
        )
        self.daily_lbl.pack(fill="x", padx=10, pady=(1, 0))

        # Sparkline.
        self.sparkline = Sparkline(
            self.frame,
            width=WIDGET_WIDTH - 20,
            height=40,
            points=self.settings.graph_points,
            bg=pal["graph_bg"],
            dl_color=pal["dl"],
            ul_color=pal["ul"],
        )
        if self.settings.show_graph:
            self.sparkline.canvas.pack(fill="x", padx=10, pady=(4, 6))

        self._wire_drag()
        self._build_menu()
        self._apply_appearance()

    # ------------------------------------------------------------------ #
    # Interaction: drag + menu
    # ------------------------------------------------------------------ #

    def _wire_drag(self) -> None:
        """Make the whole widget draggable by left-clicking anywhere."""
        self._drag_data = {"x": 0, "y": 0}

        def on_press(event):
            self._drag_data["x"] = event.x
            self._drag_data["y"] = event.y

        def on_drag(event):
            x = self.root.winfo_x() - self._drag_data["x"] + event.x
            y = self.root.winfo_y() - self._drag_data["y"] + event.y
            self.root.geometry(f"+{x}+{y}")

        def on_release(_event):
            # Persist final position for next launch.
            self.settings.widget_x = self.root.winfo_x()
            self.settings.widget_y = self.root.winfo_y()
            self.settings.save()

        for w in (self.frame, self.title_lbl, self.dl_lbl, self.ul_lbl,
                  self.tot_lbl, self.daily_lbl):
            w.bind("<ButtonPress-1>", on_press)
            w.bind("<B1-Motion>", on_drag)
            w.bind("<ButtonRelease-1>", on_release)
        # Right-click opens the context menu.
        for w in (self.frame, self.title_lbl, self.dl_lbl, self.ul_lbl,
                  self.tot_lbl, self.daily_lbl):
            w.bind("<ButtonPress-3>", self._show_menu)

    def _build_menu(self) -> None:
        self.menu = Menu(self.root, tearoff=0)
        self.menu.add_command(label="Settings...", command=self.open_settings)
        self.menu.add_separator()
        self.menu.add_command(label="Pause", command=self.toggle_pause)
        # Remember the Pause/Resume entry by its stable index (2) so we can
        # relabel it without relying on the current label text.
        self._pause_index = 2
        self.menu.add_command(label="Reset counters", command=self.reset_counters)
        self.menu.add_command(label="Toggle graph", command=self.toggle_graph)
        self.menu.add_separator()
        self.menu.add_command(label="Quit", command=self.quit)

    def _show_menu(self, event) -> None:
        self.menu.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------------ #
    # Menu actions
    # ------------------------------------------------------------------ #

    def open_settings(self) -> None:
        # Imported lazily to avoid importing Tk dialog bits on every launch.
        from .settings_dialog import SettingsDialog
        SettingsDialog(self.root, self.settings, on_apply=self.apply_settings)

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        self.menu.entryconfigure(
            self._pause_index,
            label="Resume" if self.paused else "Pause",
        )

    def reset_counters(self) -> None:
        self.monitor.reset()
        self.sparkline.clear()

    def toggle_graph(self) -> None:
        self.settings.show_graph = not self.settings.show_graph
        if self.settings.show_graph:
            self.sparkline.canvas.pack(fill="x", padx=10, pady=(4, 6))
        else:
            self.sparkline.canvas.pack_forget()
        self.settings.save()

    def quit(self) -> None:
        self.root.destroy()

    # ------------------------------------------------------------------ #
    # Live settings application
    # ------------------------------------------------------------------ #

    def apply_settings(self, new_settings: Settings) -> None:
        """Apply settings changes without restarting the widget."""
        old_refresh = self.settings.refresh_ms
        self.settings = new_settings

        # Interface change must re-baseline the monitor.
        if self.monitor.interface != new_settings.interface:
            self.monitor.set_interface(new_settings.interface)

        # Daily reset clock change: recompute the period without zeroing totals.
        if self.monitor.daily_reset_time != new_settings.daily_reset_time:
            self.monitor.set_reset_time(new_settings.daily_reset_time)

        # Appearance + alert engines pick up the new settings object.
        self._apply_appearance()
        self.alert_engine.settings = new_settings
        self.dispatcher.update_settings(new_settings)

        # Resize the sparkline history window if it changed.
        if self.sparkline.max_points != new_settings.graph_points:
            self._rebuild_sparkline()

        # Re-schedule if the tick cadence changed.
        if new_settings.refresh_ms != old_refresh:
            self._schedule_next()

        new_settings.save()

    def _rebuild_sparkline(self) -> None:
        pal = self._palette()
        self.sparkline.canvas.destroy()
        self.sparkline = Sparkline(
            self.frame,
            width=WIDGET_WIDTH - 20,
            height=40,
            points=self.settings.graph_points,
            bg=pal["graph_bg"],
            dl_color=pal["dl"],
            ul_color=pal["ul"],
        )
        if self.settings.show_graph:
            self.sparkline.canvas.pack(fill="x", padx=10, pady=(4, 6))

    def _apply_appearance(self) -> None:
        pal = self._palette()
        bg, fg, accent = pal["bg"], pal["fg"], pal["accent"]
        self.frame.config(bg=bg)
        self.root.attributes("-alpha", self.settings.opacity)
        self.root.attributes("-topmost", self.settings.always_on_top)
        self.title_lbl.config(bg=bg, fg=accent)
        self.dl_lbl.config(bg=bg, fg=pal["dl"])
        self.ul_lbl.config(bg=bg, fg=pal["ul"])
        self.tot_lbl.config(bg=bg, fg=accent)
        self.daily_lbl.config(bg=bg, fg=accent)
        self.sparkline.set_colors(
            bg=pal["graph_bg"], dl_color=pal["dl"], ul_color=pal["ul"]
        )

    # ------------------------------------------------------------------ #
    # Visual alert feedback
    # ------------------------------------------------------------------ #

    def _set_alert_visual(self, active: bool) -> None:
        """Flash the widget background red while an alert is active."""
        self._alert_active = active
        pal = self._palette()
        bg = pal["alert"] if active else pal["bg"]
        self.frame.config(bg=bg)
        for lbl in (self.title_lbl, self.dl_lbl, self.ul_lbl, self.tot_lbl,
                    self.daily_lbl):
            lbl.config(bg=bg)

    # ------------------------------------------------------------------ #
    # Update loop
    # ------------------------------------------------------------------ #

    def _schedule_next(self) -> None:
        ms = max(int(self.settings.refresh_ms), 100)
        self.root.after(ms, self._tick)

    def _update_daily_label(self, sample) -> None:
        """Render the 'Today' row: usage since last reset vs. configured limits.

        Turns red when a daily cap is exceeded so the limit state is visible
        even between alerts.
        """
        s = self.settings
        parts = [f"Today ↓ {format_bytes(sample.dl_daily)}",
                 f"↑ {format_bytes(sample.ul_daily)}"]
        if s.daily_dl_limit_gb > 0 or s.daily_ul_limit_gb > 0:
            caps = []
            if s.daily_dl_limit_gb > 0:
                caps.append(f"{s.daily_dl_limit_gb:g}G↓")
            if s.daily_ul_limit_gb > 0:
                caps.append(f"{s.daily_ul_limit_gb:g}G↑")
            parts.append("limit " + "/".join(caps))
        self.daily_lbl.config(text="   ".join(parts))

        # Red text when over a daily cap.
        GB = 1_000_000_000
        over = (
            (s.daily_dl_limit_gb > 0 and sample.dl_daily / GB > s.daily_dl_limit_gb)
            or (s.daily_ul_limit_gb > 0 and sample.ul_daily / GB > s.daily_ul_limit_gb)
        )
        pal = self._palette()
        self.daily_lbl.config(fg=pal["alert"] if over else pal["accent"])

    def _tick(self) -> None:
        try:
            if not self.paused:
                sample = self.monitor.sample()

                self.dl_lbl.config(text=f"▼  {format_speed(sample.dl_bps)}")
                self.ul_lbl.config(text=f"▲  {format_speed(sample.ul_bps)}")
                self.tot_lbl.config(
                    text=f"↓ {format_bytes(sample.dl_total)}   "
                         f"↑ {format_bytes(sample.ul_total)}"
                )
                self._update_daily_label(sample)
                self.sparkline.push(sample.dl_bps, sample.ul_bps)
                self.sparkline.redraw()

                # Evaluate alerts and dispatch any that fire.
                events = self.alert_engine.evaluate(sample)
                self.dispatcher.dispatch(events)

            # Let any active visual alert expire on its own timer.
            self.dispatcher.tick()
        finally:
            # Always reschedule so a single bad tick never stops the widget.
            self._schedule_next()
