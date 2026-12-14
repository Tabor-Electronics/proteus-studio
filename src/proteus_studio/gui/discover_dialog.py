"""'Find on LAN' dialog: scans for Proteus units and lists them as they answer."""
from __future__ import annotations

import threading

from proteus_driver.transport import discovery
from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

# Scan threads still winding down after their dialog closed. Keeping a reference here
# stops Qt destroying a running thread (which aborts the whole app).
_RUNNING: set[QThread] = set()


class _Scanner(QObject):
    found = Signal(object)
    progress = Signal(int, int)
    finished = Signal(int)

    def __init__(self, extra: list[str]):
        super().__init__()
        self.stop = threading.Event()
        self.extra = extra

    def run(self):
        res = discovery.scan(progress=self.progress.emit, stop=self.stop,
                             extra=self.extra, on_found=self.found.emit)
        self.finished.emit(len(res))


class DiscoverDialog(QDialog):
    """Returns the chosen host in `self.host` when accepted."""

    def __init__(self, parent=None, hint: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Find Proteus on LAN")
        self.resize(460, 320)
        self.host = ""
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self.accept())
        self.status = QLabel("Looking for instruments…")
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setEnabled(False)
        self.connect_btn.clicked.connect(self.accept)
        self.again_btn = QPushButton("Stop")
        self.again_btn.clicked.connect(self._stop_or_rescan)
        cancel = QPushButton("Close")
        cancel.clicked.connect(self.reject)
        self.list.currentItemChanged.connect(lambda cur, _: self.connect_btn.setEnabled(cur is not None))

        lay = QVBoxLayout(self)
        lay.addWidget(self.list)
        lay.addWidget(self.status)
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        row.addWidget(self.again_btn)
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(self.connect_btn)
        lay.addLayout(row)
        self._extra = [hint] if hint else []
        # Track the scan with our own flag and stop event: the QThread and _Scanner delete
        # themselves when the scan ends, so asking them afterwards raises RuntimeError.
        self._running = False
        self._stop = threading.Event()
        self._start()

    # -------------------------------------------------------------- scanning
    def _start(self):
        self.list.clear()
        self.bar.setRange(0, 0)
        self.status.setText("Looking for instruments…")
        self.again_btn.setText("Stop")
        thread = QThread()                       # no parent: may outlive the dialog
        scan = _Scanner(self._extra)
        self._stop = scan.stop
        scan.moveToThread(thread)
        thread.started.connect(scan.run)
        scan.found.connect(self._add)
        scan.progress.connect(self._progress)
        scan.finished.connect(self._done)
        scan.finished.connect(thread.quit)
        _RUNNING.add(thread)
        thread.finished.connect(lambda: (_RUNNING.discard(thread), scan.deleteLater(), thread.deleteLater()))
        self._running = True
        thread.start()

    def _add(self, f: discovery.Found):
        if getattr(self, "_closed", False):
            return
        item = QListWidgetItem(f.label())
        item.setData(Qt.UserRole, f.host)
        item.setToolTip(f.idn)
        self.list.addItem(item)
        if self.list.count() == 1:
            self.list.setCurrentRow(0)

    def _progress(self, done: int, total: int):
        if getattr(self, "_closed", False):
            return
        self.bar.setRange(0, total)
        self.bar.setValue(done)
        self.status.setText(f"Checked {done:,} of {total:,} addresses · found {self.list.count()}")

    def _done(self, n: int):
        self._running = False
        if getattr(self, "_closed", False):
            return
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        stopped = self._stop.is_set()
        if n == 0 and not stopped:
            self.status.setText("No Proteus found. Check the cable and that the PC and "
                                "instrument are on the same subnet, or type the IP.")
        else:
            self.status.setText(f"{'Stopped' if stopped else 'Done'} · found {self.list.count()}")
        self.again_btn.setText("Scan again")

    def _stop_or_rescan(self):
        if self._running:
            self._stop.set()
        else:
            self._start()

    # ---------------------------------------------------------------- result
    def accept(self):
        item = self.list.currentItem()
        if item is None:
            return
        self.host = item.data(Qt.UserRole)
        self._halt()
        super().accept()

    def reject(self):
        self._halt()
        super().reject()

    def _halt(self):
        """Ask the scan to stop and let it finish in the background (never block the GUI)."""
        self._stop.set()                         # harmless if the scan already ended
        self._closed = True                      # late results from the old scan are ignored


def wait_for_scans(ms: int = 3000) -> None:
    """At app exit: let any scan still winding down finish, so Qt doesn't abort."""
    for t in list(_RUNNING):
        t.wait(ms)
