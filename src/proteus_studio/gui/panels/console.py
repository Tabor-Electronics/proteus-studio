"""SCPI console — send raw SCPI or WDS command keys, see the response."""
from proteus_driver.commands import CMD
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget

TITLE = "SCPI console"
ORDER = 90


class Panel(QWidget):
    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst
        lay = QVBoxLayout(self)
        self.log = QPlainTextEdit(readOnly=True)
        self.line = QLineEdit(placeholderText="*IDN?   or a WDS key like  TRIGGER_LEVEL 0.3")
        self.line.returnPressed.connect(self.send)
        lay.addWidget(self.log)
        lay.addWidget(self.line)

    def send(self):
        p = self.get_inst()
        text = self.line.text().strip()
        self.line.clear()
        if not p or not text:
            return
        key, *args = text.split()
        scpi = CMD.build(key, *args) if key in CMD else text
        try:
            resp = p.t.send_scpi(scpi).response
            self.log.appendPlainText(f"> {scpi}\n{resp}" if resp else f"> {scpi}")
        except Exception as e:  # noqa: BLE001 - show any error in the console
            self.log.appendPlainText(f"> {scpi}\n!! {e}")
