"""A one-line 'Ask AI' bar shown under every tab.

The question goes to the same AI as the AI assistant tab, prefixed with which tab
is open and that tab's current settings (read from its form), so "why is my EVM
high?" or "make this 50 MHz" make sense without re-explaining. The short answer
appears in the bar; the full exchange is also added to the AI assistant tab.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

MAX_REPLY_CHARS = 400


def _value(w) -> str | None:
    if not w.isVisible():
        return None
    if isinstance(w, QComboBox):
        return w.currentText()
    if isinstance(w, QAbstractSpinBox):
        return w.text()
    if isinstance(w, QCheckBox):
        return f"{w.text()}: {'on' if w.isChecked() else 'off'}"
    if isinstance(w, QLineEdit):
        return w.text() or None
    if isinstance(w, QLabel) and w.objectName() == "sectionTitle":
        return None
    if isinstance(w, QLabel) and w.text():
        return w.text().replace("\n", "; ")
    return None


def screen_settings(panel: QWidget, limit: int = 60) -> list[str]:
    """'Label: value' for every visible row of every form on the panel."""
    out: list[str] = []
    for form in panel.findChildren(QFormLayout):
        for r in range(form.rowCount()):
            li = form.itemAt(r, QFormLayout.LabelRole)
            fi = form.itemAt(r, QFormLayout.FieldRole)
            w = fi.widget() if fi else None
            if w is None:
                continue
            v = _value(w)
            if v is None:
                continue
            lw = li.widget() if li else None
            label = lw.text() if isinstance(lw, QLabel) else ""
            out.append(f"{label}: {v}" if label else v)
            if len(out) >= limit:
                return out
    return out


def context_prefix(tab_title: str, panel: QWidget) -> str:
    rows = screen_settings(panel)
    for lab in panel.findChildren(QLabel, "readout"):         # e.g. cursor or frequency readouts
        if lab.isVisible() and lab.text():
            rows.append("Readout: " + "; ".join(" ".join(x.split()) for x in lab.text().splitlines()))
    for p in getattr(panel, "panels", None) or [panel]:        # TX folded away: its form is hidden
        if not p.isVisibleTo(p.window()) and callable(getattr(p, "summary", None)):
            rows.append(f"TX settings (panel folded): {p.summary()}")
    for p in getattr(panel, "panels", None) or [panel]:        # a paired view: both panels' status lines
        status = getattr(p, "status", None)
        if isinstance(status, QLabel) and status.text():
            rows.append(f"Status line: {status.text()}")
    settings = "\n".join(f"  - {r}" for r in rows) if rows else "  (no settings)"
    return (f"[Asked from the '{tab_title}' tab of Proteus Studio. Its current settings:\n{settings}\n"
            f"Answer briefly (a few sentences); act on the instrument only if asked.]\n\n")


class AIBar(QWidget):
    """`ask(text, context, on_reply)` comes from the AI assistant tab (shared settings + transcript)."""

    def __init__(self, current, ask):
        super().__init__(objectName="aiBar")
        self.current, self._ask = current, ask        # current() -> (title, panel)
        self.chip = QLabel("AI", objectName="aiChip")
        self.inp = QLineEdit(placeholderText="Ask AI about this view, or describe a signal to play…")
        self.inp.returnPressed.connect(self.send)
        btn = QPushButton("Ask AI")
        btn.setProperty("role", "secondary")
        btn.clicked.connect(self.send)
        self.reply = QLabel(wordWrap=True, textInteractionFlags=Qt.TextSelectableByMouse)
        self.reply.setVisible(False)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.chip)
        row.addWidget(self.inp, 1)
        row.addWidget(btn)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(4)
        lay.addLayout(row)
        lay.addWidget(self.reply)

    def set_chip(self, view: str):
        self.chip.setText(f"AI · {view}")

    def send(self):
        text = self.inp.text().strip()
        if not text:
            return
        title, panel = self.current()
        self.inp.clear()
        self.reply.setVisible(True)
        self.reply.setText(f"… asking about {title}")
        self._ask(text, context_prefix(title, panel), self._show)

    def _show(self, reply: str):
        short = reply.strip()
        if len(short) > MAX_REPLY_CHARS:
            short = short[:MAX_REPLY_CHARS].rsplit(" ", 1)[0] + " … (full answer in the AI assistant tab)"
        self.reply.setText(short)
