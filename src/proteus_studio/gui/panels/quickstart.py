"""TX (generation) - Quick Start > Standard waveforms (like the WDS Quick Start tab)."""
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QWidget,
)

from ...standard_waves import SHAPES

TITLE = "TX: Quick Start"
ORDER = 5

# shape -> (param name, label, min, max, default)
PARAMS = {
    "sine": ("phase_deg", "Phase (deg)", 0, 360, 0),
    "triangle": ("phase_deg", "Phase (deg)", 0, 360, 0),
    "square": ("duty", "Duty cycle (%)", 0, 100, 50),
    "sinc": ("zero_crossings", "Zero crossings", 2, 100, 10),
    "gaussian": ("exponent", "Exponent", 1, 1000, 20),
    "exponential": ("exponent", "Exponent", -1000, 1000, -20),
}


class Panel(QWidget):
    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst
        f = QFormLayout(self)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        f.setContentsMargins(16, 16, 16, 16)
        self.ch = QSpinBox(minimum=1, maximum=12)
        self.shape = QComboBox()
        self.shape.addItems(list(SHAPES))
        self.shape.currentTextChanged.connect(self._shape_changed)
        self.length = QSpinBox(minimum=64, maximum=2_000_000_000, value=4096, singleStep=64)
        self.cycles = QDoubleSpinBox(minimum=0.01, maximum=1e6, value=1)
        self.plabel = QLabel()
        self.param = QDoubleSpinBox(decimals=2)
        self.status = QLabel()
        go = QPushButton("Download && play")
        go.clicked.connect(self.download)
        for label, w in [("TX channel", self.ch), ("Shape", self.shape), ("Length (samples)", self.length),
                         ("Cycles", self.cycles), (self.plabel, self.param), ("", go), ("", self.status)]:
            f.addRow(label, w)
        self._shape_changed(self.shape.currentText())

    def _shape_changed(self, shape):
        spec = PARAMS.get(shape)
        self.plabel.setVisible(bool(spec))
        self.param.setVisible(bool(spec))
        if spec:
            _, label, lo, hi, default = spec
            self.plabel.setText(label)
            self.param.setRange(lo, hi)
            self.param.setValue(default)

    def download(self):
        p = self.get_inst()
        if p is None:
            self.status.setText("Not connected")
            return
        shape = self.shape.currentText()
        kw = {}
        if shape in PARAMS:
            name = PARAMS[shape][0]
            kw[name] = int(self.param.value()) if name == "zero_crossings" else self.param.value()
        try:
            p.channel(self.ch.value()).play_standard(shape, self.length.value(),
                                                     cycles=self.cycles.value(), **kw)
            self.status.setText(f"Playing {shape} on TX CH{self.ch.value()}")
        except Exception as e:  # noqa: BLE001 - surface any instrument error
            self.status.setText(f"Error: {e}")
