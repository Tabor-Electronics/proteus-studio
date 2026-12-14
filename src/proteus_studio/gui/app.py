"""Minimal PySide6 shell. Panels are discovered automatically from gui/panels/.

To add a feature: drop a new file in gui/panels/ that defines
    TITLE = "My feature"
    class Panel(QWidget): def __init__(self, get_inst): ...
`get_inst()` returns the connected Proteus (or None). That's it.

Panels with VIEW = "direct" (TX: AFG, RX: Scope) or VIEW = "iq" (TX: VSG, RX: VSA) are shown
as a pair, TX beside RX; every other panel goes under Tools.

Run:  python -m proteus_studio.gui.app            (all tabs)
      proteus-studio --only scope                 (just the tabs whose file name matches)
"""
from __future__ import annotations

import argparse
import importlib
import logging
import pkgutil
import sys

from proteus_driver import Proteus, rf
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from proteus_studio import tx_state

from . import panels, theme
from .ai_bar import AIBar
from .fmt import eng

log = logging.getLogger(__name__)


VIEWS = (("direct", "Direct · AFG + Scope", "Direct"),
         ("iq", "IQ · VSG + VSA", "IQ"),
         ("tools", "Tools", "Tools"))
LAYOUTS = ("Side by side", "TX above RX", "One at a time")
LONG = {k: label for k, label, _ in VIEWS}
SHORT = {k: short for k, _, short in VIEWS}


class _Echo(QObject):
    """rf events (from the AI's worker thread) into the GUI thread."""
    event = Signal(str)


class MainWindow(QMainWindow):
    def __init__(self, only: list[str] | None = None):
        super().__init__()
        self.setWindowTitle("Proteus Studio")
        self.inst: Proteus | None = None

        # ---- branded header: logo, title, view switch, connection -------------------
        header = QWidget(objectName="header")
        bar = QHBoxLayout(header)
        bar.setContentsMargins(12, 8, 12, 8)
        logo = QLabel()
        logo.setPixmap(theme.logo(34))
        title = QVBoxLayout()
        title.setSpacing(0)
        title.addWidget(QLabel("Proteus Studio", objectName="appTitle"))
        title.addWidget(QLabel("Arbitrary Waveform Transceiver control  ·  TX generation  |  RX analysis",
                               objectName="appSubtitle"))
        bar.addWidget(logo)
        bar.addSpacing(10)
        bar.addLayout(title)
        bar.addSpacing(18)
        self.view_buttons: dict[str, QPushButton] = {}
        self._view_group = QButtonGroup(self)
        self._view_group.setExclusive(True)
        switch = QHBoxLayout()
        switch.setSpacing(0)
        for key, label, _ in VIEWS:
            b = QPushButton(label, objectName="modeBtn", checkable=True)
            b.setProperty("pos", {"direct": "first", "tools": "last"}.get(key, "mid"))
            b.clicked.connect(lambda _=False, k=key: self.show_view(k))
            self._view_group.addButton(b)
            self.view_buttons[key] = b
            switch.addWidget(b)
        bar.addLayout(switch)
        bar.addStretch()
        self.kind = QComboBox()
        for label, kind in (("Simulation", "sim"), ("DLL", "dll"), ("LAN", "lan")):
            self.kind.addItem(label, kind)
        self.addr = QLineEdit()
        self.addr.setPlaceholderText("slot id (DLL) or IP (LAN)")
        self.btn = QPushButton("Connect")
        self.btn.clicked.connect(self.toggle)
        self.addr.setMinimumWidth(150)
        self.find_btn = QPushButton("Find on LAN…")
        self.find_btn.setToolTip("Scan the network for Proteus units, like WDS does")
        self.find_btn.clicked.connect(self.find_lan)
        # extra subnet for Find on LAN (e.g. a lab network behind a router), shown when ticked
        self.subnet_chk = QCheckBox("Select Subnet")
        self.subnet_chk.setToolTip("Find on LAN scans this PC's network. Tick to also scan "
                                   "another subnet")
        self.subnet = QLineEdit()
        self.subnet.setPlaceholderText("e.g. 192.168.55")
        self.subnet.setToolTip("Subnet to scan as well: 192.168.55, 192.168.55.* or "
                               "192.168.55.0/24")
        self.subnet.setMinimumWidth(120)
        self.subnet.setVisible(False)
        self.subnet_chk.toggled.connect(self.subnet.setVisible)
        self.status = QLabel("Disconnected", objectName="connStatus")
        for w in (QLabel("Transport:"), self.kind, self.addr, self.subnet_chk, self.subnet,
                  self.find_btn, self.btn):
            bar.addWidget(w)

        # ---- "Instrument now" strip ----------------------------------------------------
        strip = QWidget(objectName="statusStrip")
        sl = QHBoxLayout(strip)
        sl.setContentsMargins(12, 5, 12, 5)
        head = QLabel("Instrument now", objectName="stripTitle")
        head.setToolTip("What Proteus Studio has set up. Commands typed in the SCPI console aren't tracked.")
        sl.addWidget(head)
        self._chips = QHBoxLayout()
        self._chips.setSpacing(6)
        sl.addLayout(self._chips)
        sl.addStretch()
        self.layout_lbl = QLabel("Layout")
        self.layout_box = QComboBox()
        self.layout_box.addItems(LAYOUTS)
        self.layout_box.setToolTip("How each pair is shown: TX beside RX, TX above RX, or one at a time")
        self.layout_box.currentTextChanged.connect(self.set_layout)
        sl.addWidget(self.layout_lbl)
        sl.addWidget(self.layout_box)
        self._chip_text: list[tuple[str, str]] = []

        # ---- panels, grouped into the paired views and Tools ---------------------------
        self.assistant = None
        self.panels: list[QWidget] = []
        pairs: dict[str, list[tuple[str, QWidget]]] = {"direct": [], "iq": []}
        self.tools = QTabWidget()
        for mod in discover_panels(only):
            panel = mod.Panel(lambda: self.inst)
            self.panels.append(panel)
            if mod.__name__.endswith(".assistant"):
                self.assistant = panel
            view = getattr(mod, "VIEW", None)
            if view in pairs:
                pairs[view].append((mod.TITLE, panel))
            else:
                self.tools.addTab(panel, mod.TITLE)

        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        for key, _, _ in VIEWS[:2]:
            if not pairs[key]:
                self.view_buttons[key].hide()
                continue
            page = _PairPage(sorted(pairs[key], key=lambda tp: not tp[0].startswith("TX")),
                             compact_side=key == "iq")      # IQ's four displays need the width
            self.pages[key] = page
            self.stack.addWidget(page)
        if self.tools.count():
            self.pages["tools"] = self.tools
            self.stack.addWidget(self.tools)
        else:
            self.view_buttons["tools"].hide()

        root = QWidget(objectName="root")
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(header)
        lay.addWidget(strip)
        body = QVBoxLayout()
        body.setContentsMargins(10, 10, 10, 6)
        body.addWidget(self.stack, 1)
        if self.assistant is None:                 # tab hidden by --only: still answer from the bar
            from .panels import assistant as _assistant
            self.assistant = _assistant.Panel(lambda: self.inst)
        self.ai_bar = AIBar(self._current_view, self._ask_ai)
        body.addWidget(self.ai_bar)
        lay.addLayout(body)
        self.setCentralWidget(root)
        self.statusBar().addWidget(self.status)     # connected instrument's *IDN? appears here
        self.resize(1360, 840)

        # ---- follow the AI: switch to the pair it used, say which channel changed mode --
        self._echo = _Echo()
        self._echo.event.connect(self._ai_event)
        tx_state.TX_LISTENERS.append(self._echo.event.emit)
        self._ai_target: str | None = None
        self._ai_note = ""
        self._modes_before: dict[int, str] = {}
        self._strip_timer = QTimer(self, interval=500)
        self._strip_timer.timeout.connect(self.refresh_strip)
        self._strip_timer.start()
        self.show_view(next(iter(self.pages), "tools"))
        self.refresh_strip()
        screen = QApplication.primaryScreen()
        wide = screen is not None and screen.availableGeometry().width() >= 1600
        self.layout_box.setCurrentText(LAYOUTS[0] if wide else LAYOUTS[2])
        self.set_layout(self.layout_box.currentText())

    # ---- views ------------------------------------------------------------------------
    def current_view(self) -> str:
        w = self.stack.currentWidget()
        return next((k for k, p in self.pages.items() if p is w), "tools")

    def show_view(self, key: str):
        if key not in self.pages:
            return
        self.stack.setCurrentWidget(self.pages[key])
        self.view_buttons[key].setChecked(True)
        self.layout_lbl.setVisible(key != "tools")
        self.layout_box.setVisible(key != "tools")
        self.ai_bar.set_chip(SHORT[key])

    def set_layout(self, name: str):
        for key, page in self.pages.items():
            if key != "tools":
                page.set_layout(name)

    def _current_view(self):
        key = self.current_view()
        if key == "tools":
            return self.tools.tabText(self.tools.currentIndex()), self.tools.currentWidget()
        return LONG[key] + " view", self.pages[key]

    def _ask_ai(self, text, context, on_reply):
        title, panel = self._current_view()
        if panel is self.assistant:
            context = ""                           # asking the AI tab about itself: no form to send

        def reply(r):
            on_reply(r + self._ai_note)
            self._ai_note = ""
        self.assistant.ask(text, context, reply, origin=title)

    def _ai_event(self, kind: str):
        if kind == "ai_start":
            self._ai_target, self._ai_note = None, ""
            self._modes_before = dict(rf.CHANNEL_MODE)
        elif kind in ("afg", "vsg"):
            self._ai_target = "direct" if kind == "afg" else "iq"
        elif kind == "ai_done":
            names = {"DIR": "Direct", "DUC": "IQ"}
            changed = [f"CH{ch} switched {names.get(old, old)} → {names.get(rf.CHANNEL_MODE.get(ch), '?')}"
                       for ch, old in self._modes_before.items() if rf.CHANNEL_MODE.get(ch) != old]
            notes = []
            if self._ai_target and self._ai_target != self.current_view() and self._ai_target in self.pages:
                self.show_view(self._ai_target)
                notes.append(f"Showing the {SHORT[self._ai_target]} view")
            page = self.pages.get(self._ai_target or "")
            if isinstance(page, _PairPage):          # one-at-a-time: show the RX side that's now running
                rx = next((p for p in page.panels if getattr(p, "follows", "")), None)
                if rx is not None:
                    page.show_panel(rx)
            notes += changed
            self._ai_note = ("\n" + " · ".join(notes)) if notes else ""
            self.refresh_strip()

    # ---- "Instrument now" ------------------------------------------------------------------
    def refresh_strip(self):
        chips = _instrument_chips(self.inst, self.panels)
        if chips == self._chip_text:
            return
        self._chip_text = chips
        while self._chips.count():
            w = self._chips.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for text, kind in chips:
            self._chips.addWidget(QLabel(text, objectName=f"chip_{kind}"))

    # ---- connection -----------------------------------------------------------------
    def toggle(self):
        if self.inst:
            self._stop_panels()
            self.inst.close()
            self.inst = None
            self.btn.setText("Connect")
            self.status.setText("Disconnected")
            return
        kind, a = self.kind.currentData(), self.addr.text().strip()
        kw = {}
        if kind == "dll" and a:
            kw["slot_id"] = int(a)
        if kind == "lan":
            kw["host"] = a
        try:
            self.inst = Proteus.connect(kind, **kw)
            self.status.setText(self.inst.idn)
            self.btn.setText("Disconnect")
        except Exception as e:  # noqa: BLE001 - show, don't crash
            self.status.setText(f"Error: {e}")

    def find_lan(self):
        from .discover_dialog import DiscoverDialog, subnet_hosts

        extra: list[str] = []
        if self.subnet_chk.isChecked():
            try:
                extra = subnet_hosts(self.subnet.text())
                if not extra:
                    raise ValueError("Type a subnet to scan, e.g. 192.168.55")
            except ValueError as e:
                self.status.setText(f"Error: {e}")
                return
        hint = self.addr.text().strip() if self.kind.currentData() == "lan" else ""
        if not self.inst:                          # searching the LAN means we want LAN
            self.kind.setCurrentText("LAN")
        dlg = DiscoverDialog(self, hint=hint, subnet=extra)
        if dlg.exec() and dlg.host:
            if self.inst:
                self.toggle()                      # disconnect the current instrument first
            self.kind.setCurrentText("LAN")
            self.addr.setText(dlg.host)
            self.toggle()

    def _stop_panels(self):
        """Let panels with background work (e.g. the scope) stop before disconnecting."""
        for p in self.panels:
            stop = getattr(p, "stop", None)
            if callable(stop):
                stop()

    def closeEvent(self, e):
        from .discover_dialog import wait_for_scans

        self._stop_panels()
        wait_for_scans()
        if self.inst:
            self.inst.close()
        super().closeEvent(e)


class _PairPage(QStackedWidget):
    """One paired view (TX + RX). Shown side by side, TX above RX, or as two tabs.

    The TX side can be folded to a one-line summary with a Play button (◂ Hide TX), giving the
    RX measurement displays the whole width. With `compact_side`, side by side also narrows the
    settings columns (labels above their fields)."""

    def __init__(self, items: list[tuple[str, QWidget]], compact_side: bool = False):
        super().__init__()
        self.panels = [p for _, p in items]            # the AI bar reads both panels' settings
        self.tx = next((p for t, p in items if t.startswith("TX")), None)
        self.boxes = [(t, _titled(t, p, self.collapse if p is self.tx else None)) for t, p in items]
        self.compact_side = compact_side
        self.collapsed = False

        # collapsed TX: one line with what is set up, Play, and the way back
        self.bar = QWidget(objectName="txSummary")
        bl = QHBoxLayout(self.bar)
        bl.setContentsMargins(10, 4, 6, 4)
        tag = QLabel("TX", objectName="txTag")
        self.bar_text = QLabel()
        play = QPushButton("Play")
        play.setProperty("role", "run")
        play.setToolTip("Download and play the TX settings shown")
        play.clicked.connect(self._play)
        show = QPushButton("Show TX ▸")
        show.setProperty("role", "secondary")
        show.clicked.connect(self.expand)
        for w in (tag, self.bar_text):
            bl.addWidget(w)
        bl.addStretch()
        bl.addWidget(play)
        bl.addWidget(show)
        self.bar.hide()
        self._bar_timer = QTimer(self, interval=500)    # keep the summary current (AI changes etc.)
        self._bar_timer.timeout.connect(self._refresh_bar)

        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        host = QWidget()
        hv = QVBoxLayout(host)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(6)
        hv.addWidget(self.bar)
        hv.addWidget(self.split, 1)
        self.host = host
        self.tabs = QTabWidget()
        self.addWidget(host)
        self.addWidget(self.tabs)
        self.mode = ""
        self.set_layout(LAYOUTS[0])

    def set_layout(self, name: str):
        if name == self.mode:
            return
        self.mode = name
        if name == LAYOUTS[2]:
            cur = self.tabs.currentIndex() if self.tabs.count() else 0
            for t, box in self.boxes:
                box.layout().itemAt(0).widget().hide()     # the tab already names it
                self.tabs.addTab(box, t)
                box.show()
            self.tabs.setCurrentIndex(max(cur, 0))
            self.setCurrentWidget(self.tabs)
        else:
            self.split.setOrientation(Qt.Horizontal if name == LAYOUTS[0] else Qt.Vertical)
            for _, box in self.boxes:
                box.layout().itemAt(0).widget().show()
                self.split.addWidget(box)
                box.show()                                  # a tab page comes back hidden
            self.setCurrentWidget(self.host)
        self._apply_collapse()
        if self.compact_side:
            for p in self.panels:
                theme.compact(p, name == LAYOUTS[0])

    # ---- fold TX away ---------------------------------------------------------------
    def collapse(self):
        self.collapsed = True
        self._apply_collapse()

    def expand(self):
        self.collapsed = False
        self._apply_collapse()

    def _apply_collapse(self):
        folded = self.collapsed and self.mode != LAYOUTS[2] and self.tx is not None
        for _, box in self.boxes:
            if self.mode != LAYOUTS[2] and self.tx is not None and self.tx in box.findChildren(QWidget):
                box.setVisible(not folded)
        self.bar.setVisible(folded)
        if folded:
            self._refresh_bar()
            self._bar_timer.start()
        else:
            self._bar_timer.stop()

    def _refresh_bar(self):
        summary = getattr(self.tx, "summary", None)
        text = summary() if callable(summary) else ""
        status = getattr(self.tx, "status", None)
        last = status.text() if isinstance(status, QLabel) else ""
        self.bar_text.setText(text + (f"    —  {last}" if last else ""))

    def _play(self):
        play = getattr(self.tx, "play_now", None)
        if callable(play):
            play()
        self._refresh_bar()

    def show_panel(self, panel: QWidget):
        """In 'One at a time', bring this panel's tab forward."""
        for i, (_, box) in enumerate(self.boxes):
            if panel in box.findChildren(QWidget) and self.mode == LAYOUTS[2]:
                self.tabs.setCurrentIndex(i)


def _titled(title: str, panel: QWidget, on_hide=None) -> QWidget:
    """A panel with a small 'TX · AFG' / 'RX · Scope' heading, for the paired views.

    `on_hide`: give the heading a '◂ Hide TX' button that calls it."""
    kind, _, name = title.partition(":")
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(0)
    head = QWidget(objectName=f"pane_{kind.strip().lower()}")
    hl = QHBoxLayout(head)
    hl.setContentsMargins(10, 3, 4, 3)
    hl.addWidget(QLabel(f"{kind.strip()}  ·  {name.strip()}", objectName="paneTitle"))
    hl.addStretch()
    if on_hide is not None:
        hide = QPushButton("◂ Hide TX", objectName="paneBtn")
        hide.setToolTip("Fold TX to one line so the measurement displays get the room")
        hide.clicked.connect(on_hide)
        hl.addWidget(hide)
    v.addWidget(head)
    v.addWidget(panel, 1)
    return box


def _instrument_chips(inst, panels) -> list[tuple[str, str]]:
    """(text, kind) for the strip: one per TX channel Proteus Studio set up, then the RX side."""
    if inst is None:
        return [("Not connected", "rx")]
    out = []
    afg, tx = tx_state.LAST_QUICKSTART, tx_state.LAST_TX
    for ch in sorted(rf.CHANNEL_MODE):
        if rf.CHANNEL_MODE[ch] == "DIR":
            if afg.get("channel") == ch:
                what = afg["shape"] if afg["shape"] == "noise" else f"{afg['shape']} {eng(afg['freq'], 'Hz')}"
                out.append((f"CH{ch} Direct · {what} · {afg['fs'] / 1e9:g} GS/s · {afg['dac_bits']}-bit", "direct"))
            else:
                out.append((f"CH{ch} Direct", "direct"))
        else:
            if tx.get("channel") == ch:
                sig = tx.get("modulation") if tx.get("signal") == "Digital modulation" else tx.get("signal")
                interp = f" · X{tx['interpolation']}" if tx.get("interpolation") else ""
                out.append((f"CH{ch} IQ · {sig} · {eng(tx['cf'], 'Hz')}{interp}", "iq"))
            else:
                out.append((f"CH{ch} IQ", "iq"))
    if not out:
        out.append(("No TX set up yet", "rx"))
    rx = "RX idle"
    for p in panels:
        run = getattr(p, "_running", None)
        if callable(run) and run():
            follows = getattr(p, "follows", "")
            rx = ("RX Real · Scope running" if follows == "afg" else "RX DDC · VSA running")
    out.append((rx, "rx"))
    return out


def discover_panels(only: list[str] | None = None):
    """Panels sorted by ORDER: TX (generation) first, then RX (analysis), then tools."""
    mods = []
    for info in pkgutil.iter_modules(panels.__path__):
        if only and info.name not in only:
            continue
        m = importlib.import_module(f"{panels.__name__}.{info.name}")
        if hasattr(m, "Panel") and hasattr(m, "TITLE"):
            mods.append(m)
    return sorted(mods, key=lambda m: getattr(m, "ORDER", 100))


def _quiet_qt_timer_warnings():
    """Windows can only give Qt a few precise timers; its fallback is fine, so drop the noise."""
    from PySide6.QtCore import qInstallMessageHandler

    def handler(_mode, _ctx, msg):
        if "Failed to create a precise timer" not in msg:
            sys.stderr.write(msg + "\n")
    qInstallMessageHandler(handler)


def main():
    ap = argparse.ArgumentParser(prog="proteus-studio")
    ap.add_argument("--only", nargs="+", metavar="TAB",
                    help="show only these tabs (panel file names, e.g. scope quickstart)")
    args, qt_args = ap.parse_known_args()
    logging.basicConfig(level=logging.INFO)
    _quiet_qt_timer_warnings()
    app = QApplication([sys.argv[0], *qt_args])
    theme.apply(app)
    w = MainWindow(args.only)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
