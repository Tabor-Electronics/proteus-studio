"""Minimal PySide6 shell. Panels are discovered automatically from gui/panels/.

To add a feature: drop a new file in gui/panels/ that defines
    TITLE = "My feature"
    class Panel(QWidget): def __init__(self, get_inst): ...
`get_inst()` returns the connected Proteus (or None). That's it.

Run:  python -m proteus_studio.gui.app            (all tabs)
      proteus-studio --only scope                 (just the tabs whose file name matches)
"""
from __future__ import annotations

import argparse
import importlib
import logging
import pkgutil
import sys

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import Proteus
from . import panels, theme

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(self, only: list[str] | None = None):
        super().__init__()
        self.setWindowTitle("Proteus Studio")
        self.inst: Proteus | None = None

        # ---- branded header: logo, title, connection ----------------------------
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
        bar.addStretch()
        self.kind = QComboBox()
        self.kind.addItems(["sim", "dll", "lan"])
        self.addr = QLineEdit()
        self.addr.setPlaceholderText("slot id (dll) or IP (lan)")
        self.btn = QPushButton("Connect")
        self.btn.clicked.connect(self.toggle)
        self.addr.setMinimumWidth(150)
        self.status = QLabel("Disconnected", objectName="connStatus")
        for w in (QLabel("Transport:"), self.kind, self.addr, self.btn):
            bar.addWidget(w)

        self.tabs = QTabWidget()
        for mod in discover_panels(only):
            i = self.tabs.addTab(mod.Panel(lambda: self.inst), mod.TITLE)
            kind = mod.TITLE.split(":")[0]           # TX tabs blue, RX tabs green
            colour = {"TX": theme.BLUE, "RX": "#6E9A10"}.get(kind, theme.NAVY)
            self.tabs.tabBar().setTabTextColor(i, QColor(colour))

        root = QWidget(objectName="root")
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(header)
        body = QVBoxLayout()
        body.setContentsMargins(10, 10, 10, 6)
        body.addWidget(self.tabs)
        lay.addLayout(body)
        self.setCentralWidget(root)
        self.statusBar().addWidget(self.status)     # connected instrument's *IDN? appears here
        self.resize(1200, 760)

    def toggle(self):
        if self.inst:
            self._stop_panels()
            self.inst.close()
            self.inst = None
            self.btn.setText("Connect")
            self.status.setText("Disconnected")
            return
        kind, a = self.kind.currentText(), self.addr.text().strip()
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

    def _stop_panels(self):
        """Let panels with background work (e.g. the scope) stop before disconnecting."""
        for i in range(self.tabs.count()):
            stop = getattr(self.tabs.widget(i), "stop", None)
            if callable(stop):
                stop()

    def closeEvent(self, e):
        self._stop_panels()
        if self.inst:
            self.inst.close()
        super().closeEvent(e)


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


def main():
    ap = argparse.ArgumentParser(prog="proteus-studio")
    ap.add_argument("--only", nargs="+", metavar="TAB",
                    help="show only these tabs (panel file names, e.g. scope quickstart)")
    args, qt_args = ap.parse_known_args()
    logging.basicConfig(level=logging.INFO)
    app = QApplication([sys.argv[0], *qt_args])
    theme.apply(app)
    w = MainWindow(args.only)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
