"""A tiny rolling-history line graph drawn on a Tk Canvas.

The widget shows recent download/upload throughput as two overlaid sparklines.
Values are kept as a fixed-length deque and redrawn each tick by normalising
against the current peak so the graph auto-scales without manual range config.
"""

from __future__ import annotations

from collections import deque
from tkinter import Canvas


class Sparkline:
    """Owns a Canvas and renders up/down throughput history.

    Designed to be driven externally: the widget calls :meth:`push` each tick
    and :meth:`redraw` afterwards. Colour/theme updates are applied via
    :meth:`set_colors`.
    """

    def __init__(
        self,
        parent,
        width: int = 180,
        height: int = 44,
        points: int = 60,
        bg: str = "#1e1e2e",
        dl_color: str = "#4caf50",
        ul_color: str = "#2196f3",
        axis_color: str = "#33334d",
    ) -> None:
        self.width = width
        self.height = height
        self.max_points = max(points, 4)
        self.bg = bg
        self.dl_color = dl_color
        self.ul_color = ul_color
        self.axis_color = axis_color
        self._dl: deque = deque(maxlen=self.max_points)
        self._ul: deque = deque(maxlen=self.max_points)
        self.canvas = Canvas(
            parent,
            width=width,
            height=height,
            bg=bg,
            highlightthickness=0,
            bd=0,
        )

    # --- data ---------------------------------------------------------------

    def push(self, dl_bps: float, ul_bps: float) -> None:
        self._dl.append(dl_bps)
        self._ul.append(ul_bps)

    def clear(self) -> None:
        self._dl.clear()
        self._ul.clear()
        self.redraw()

    def set_colors(
        self,
        bg: str | None = None,
        dl_color: str | None = None,
        ul_color: str | None = None,
        axis_color: str | None = None,
    ) -> None:
        if bg is not None:
            self.bg = bg
            self.canvas.config(bg=bg)
        if dl_color is not None:
            self.dl_color = dl_color
        if ul_color is not None:
            self.ul_color = ul_color
        if axis_color is not None:
            self.axis_color = axis_color

    # --- rendering ----------------------------------------------------------

    def _scale(self, values) -> list:
        """Map values into [0, 1] of the plot height, auto-scaled to peak."""
        if not values:
            return []
        peak = max(values)
        if peak <= 0:
            # Flat zero line sits near the baseline, not the middle.
            return [0.0] * len(values)
        # Keep a little headroom so peaks don't touch the top edge.
        scale = peak * 1.15
        return [min(v / scale, 1.0) for v in values]

    def redraw(self) -> None:
        self.canvas.delete("line")
        dl = list(self._dl)
        ul = list(self._ul)
        n = self.max_points
        w = self.width
        h = self.height
        if not dl and not ul:
            return

        def draw_series(values, color):
            scaled = self._scale(values)
            if not scaled:
                return
            # Pad the left so short history aligns to the right edge.
            pad = n - len(scaled)
            coords = []
            for i, v in enumerate(scaled):
                x = (pad + i) * (w / max(n - 1, 1))
                # Invert: higher value -> smaller y (toward top).
                y = h - v * (h - 4) - 2
                coords.extend((x, y))
            if len(coords) >= 4:
                self.canvas.create_line(
                    *coords, fill=color, width=1.5, smooth=True, tags="line"
                )
            elif len(coords) == 2:
                # Single sample: draw a dot.
                self.canvas.create_oval(
                    coords[0] - 1, coords[1] - 1,
                    coords[0] + 1, coords[1] + 1,
                    fill=color, outline=color, tags="line",
                )

        draw_series(dl, self.dl_color)
        draw_series(ul, self.ul_color)
