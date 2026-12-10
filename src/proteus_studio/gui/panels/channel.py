"""TX (generation) channel panel — amplitude, offset, sample rate, output. Example panel to copy."""
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QFormLayout, QPushButton, QSpinBox, QWidget

TITLE = "TX: Channel"
ORDER = 10


class Panel(QWidget):
    def __init__(self, get_inst):
        super().__init__()
        self.get_inst = get_inst
        f = QFormLayout(self)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        f.setContentsMargins(16, 16, 16, 16)
        self.ch = QSpinBox(minimum=1, maximum=12)
        self.sclk = QDoubleSpinBox(decimals=3, maximum=16.0, value=2.5, suffix=" GS/s")
        self.ampl = QDoubleSpinBox(decimals=3, maximum=1.2, value=0.5, suffix=" Vpp")
        self.offs = QDoubleSpinBox(decimals=3, minimum=-0.5, maximum=0.5, suffix=" V")
        self.out = QCheckBox("Output on")
        apply = QPushButton("Apply")
        apply.clicked.connect(self.apply)
        for label, w in [("TX channel", self.ch), ("Sample clock", self.sclk),
                         ("Amplitude", self.ampl), ("Offset", self.offs), ("", self.out), ("", apply)]:
            f.addRow(label, w)

    def apply(self):
        p = self.get_inst()
        if p is None:
            return
        c = p.channel(self.ch.value())
        c.sample_rate = self.sclk.value() * 1e9
        c.amplitude = self.ampl.value()
        c.offset = self.offs.value()
        c.output = self.out.isChecked()
