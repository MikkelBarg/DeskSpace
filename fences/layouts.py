"""Layout profiles: where the fences were for each monitor setup (laptop alone, laptop with a TV, ...).

Every save also notes the fences' positions under the setup that's connected now. When a screen is
plugged in, removed, switched off or changes mode, we wait for the change to settle, and if that setup
was seen before its fences go back where they were; otherwise any fence left off-screen is brought back.

After any screen change nothing is noted until the user moves, resizes or adds a fence themselves:
Windows shuffles windows around when a monitor drops out (and again as it wakes up through odd interim
modes), and noting those positions would overwrite the good layout for that setup.
"""
import re
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QGuiApplication

SETTLE_MS = 3000


def signature(screens=None):
    """A key for the connected monitors: each one's name, size and position."""
    screens = QGuiApplication.screens() if screens is None else screens
    parts = []
    for s in screens:
        g = s.geometry()
        name = re.sub(r" \(\d+\)$", "", s.name())  # Windows calls a monitor "Name (2)" while it reconnects
        parts.append(f"{name} {g.width()}x{g.height()}+{g.x()}+{g.y()}")
    return " | ".join(sorted(parts))


def describe(sig):
    """'2 screens: 1920×1080 + 3840×2160' for a signature."""
    sizes = [part.split(" ")[-1].split("+")[0].replace("x", "×") for part in sig.split(" | ") if part]
    return f"{len(sizes)} screen{'s' if len(sizes) != 1 else ''}: " + " + ".join(sizes)


class LayoutProfiles(QObject):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.changing = False  # screens are being added or removed; don't note positions until settled
        self.held = False  # screens changed since the user last arranged anything; don't note positions
        self.current = app.layout_last or signature()
        self.timer = QTimer(self, singleShot=True, interval=SETTLE_MS, timeout=self.settle)
        qapp = QGuiApplication.instance()
        qapp.screenAdded.connect(lambda screen: (self.watch(screen), self.screens_changing()))
        qapp.screenRemoved.connect(self.screens_changing)
        for screen in qapp.screens():
            self.watch(screen)

    def watch(self, screen):
        screen.geometryChanged.connect(self.screens_changing)

    def screens_changing(self, *_):
        self.changing = True
        self.held = True
        self.timer.start()

    def user_arranged(self):
        """The user moved, resized, rolled or added a fence: positions are theirs again, note them."""
        self.held = False

    def settle(self):
        """The screens have stopped changing: put the fences where they were for this setup.
        Done even when the setup is the same as before (a monitor switched off and on again):
        Windows will still have moved the fences off it in the meantime."""
        self.changing = False
        self.current = signature()
        profile = self.app.layouts.get(self.current) if self.app.layout_profiles else None
        if profile:
            self.apply(profile)
        self.app.rescue_offscreen()
        self.app.save()

    def record(self):
        """Note where the fences are for the current setup (called with every save)."""
        if self.changing or self.held or not self.app.layout_profiles:
            return
        panels = {}
        for panel in self.app.fences:
            g = panel.geometry()
            panels[panel.id] = [g.x(), g.y(), g.width(), panel.full_h]
        self.app.layouts[self.current] = {"seen": int(time.time()), "panels": panels}
        self.app.layout_last = self.current

    def apply(self, profile):
        saved = profile.get("panels", {})
        for panel in self.app.fences:
            if panel.id not in saved:
                continue
            x, y, w, h = saved[panel.id]
            panel.full_h = h
            panel.setGeometry(x, y, w, panel.title_h if panel.rolled else h)

    def forget(self, sig):
        self.app.layouts.pop(sig, None)
        if sig == self.current:
            self.held = True  # or the next save would note the setup straight back
        self.app.schedule_save()

    def forget_all(self):
        """Clear every saved setup. The current one is noted again the next time the user arranges a fence."""
        self.app.layouts.clear()
        self.held = True
        self.app.schedule_save()
