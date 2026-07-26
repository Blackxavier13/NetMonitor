"""Entry point for the Network Usage Widget.

Run with::

    python -m netwidget        # console-attached (shows errors inline)
    pythonw -m netwidget       # detached (no console window) - what run.bat uses

The module loads persisted settings, builds the Tk root + widget, saves the
window position back to settings on close, and presents a friendly message box
if psutil isn't installed yet.
"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import messagebox


def main() -> int:
    # Import settings first - it has no third-party deps and lets us show a
    # clean error before touching psutil.
    from .settings import load
    from .monitor import PsutilMissingError, require_psutil

    try:
        require_psutil()
    except PsutilMissingError:
        # Show a GUI prompt if we can; otherwise print to stderr.
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "Network Widget - missing dependency",
                "psutil is required to read network stats.\n\n"
                "Install it with:\n    pip install -r requirements.txt\n"
                "or just run run.bat, which installs it automatically.",
            )
            root.destroy()
        except Exception:
            print(
                "Network Widget: psutil is required. "
                "Install with: pip install -r requirements.txt",
                file=sys.stderr,
            )
        return 1

    settings = load()

    root = tk.Tk()
    root.title("Network Widget")
    # Hide from the taskbar: frameless widgets shouldn't clutter it.
    try:
        root.attributes("-toolwindow", True)
    except tk.TclError:
        pass  # not supported on this platform/build

    # Imported after psutil check so the heavy widget module isn't parsed
    # unnecessarily when the dependency is missing.
    from .widget import NetWidget
    widget = NetWidget(root, settings)

    def on_close():
        # Persist final position + any live-applied settings.
        settings.widget_x = root.winfo_x()
        settings.widget_y = root.winfo_y()
        settings.save()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)

    try:
        root.mainloop()
    except KeyboardInterrupt:
        on_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
