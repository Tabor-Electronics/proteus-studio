"""The one-line 'Impairments' row for TX tabs, and the small window that edits them.

The tab shows only:   Impairments: noise 30 dB SNR, quadrature 3°      [Edit…]
Edit… opens a dialog; every value starts at Off, so nothing is added until you set it.
"""
from __future__ import annotations

from proteus_driver.impairments import DIRECT_KEYS, IQ_KEYS, Impairments
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

# key -> (label, min (= Off), max, step, decimals, suffix)
FIELDS = {
    "snr_db": ("Noise: SNR", 0, 80, 1, 1, " dB"),
    "spur_freq_hz": ("Spur frequency", 0, 4500, 1, 3, " MHz"),
    "spur_dbc": ("Spur level", -121, 0, 1, 1, " dBc"),
    "gain_imbalance_db": ("IQ gain imbalance", 0, 6, 0.1, 2, " dB"),
    "quadrature_error_deg": ("Quadrature error", 0, 30, 0.5, 2, " °"),
    "iq_offset_dbc": ("Carrier leakage", -121, 0, 1, 1, " dBc"),
    "freq_offset_hz": ("Frequency offset", 0, 10_000, 1, 3, " kHz"),
    "phase_noise_deg_rms": ("Phase noise", 0, 30, 0.5, 2, " ° rms"),
}
SCALE = {"spur_freq_hz": 1e6, "freq_offset_hz": 1e3}      # shown in MHz / kHz, stored in Hz
HINT = {
    "direct": "Added to the waveform before download. Noise SNR is over the whole DAC band.",
    "iq": "Each one shows up in RX: VSA: noise as MER, imbalance, quadrature, carrier leakage as "
          "IQ offset, frequency offset, phase noise as phase error. Noise SNR is in the signal's band.",
}


class ImpairmentsDialog(QDialog):
    def __init__(self, kind: str, values: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Impairments")
        keys = DIRECT_KEYS if kind == "direct" else IQ_KEYS
        form = QFormLayout(self)
        hint = QLabel(HINT[kind], wordWrap=True)
        hint.setMaximumWidth(360)
        form.addRow(hint)
        self.boxes: dict[str, QDoubleSpinBox] = {}
        for k in keys:
            label, lo, hi, step, dec, suf = FIELDS[k]
            b = QDoubleSpinBox(minimum=lo, maximum=hi, singleStep=step, decimals=dec, suffix=suf)
            b.setSpecialValueText("Off")                 # the minimum means: not added
            v = values.get(k)
            b.setValue(lo if v is None else v / SCALE.get(k, 1))
            self.boxes[k] = b
            form.addRow(label, b)
        if "freq_offset_hz" in self.boxes:
            self.boxes["freq_offset_hz"].setMinimum(-10_000)
            self.boxes["freq_offset_hz"].setSpecialValueText("")
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        clear = btns.addButton("All off", QDialogButtonBox.ResetRole)
        clear.clicked.connect(self.clear)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        form.addRow(btns)

    def clear(self):
        for k, b in self.boxes.items():
            b.setValue(0 if k == "freq_offset_hz" else b.minimum())

    def values(self) -> dict:
        out = {}
        for k, b in self.boxes.items():
            v = b.value()
            if k == "freq_offset_hz":
                if v:
                    out[k] = v * SCALE[k]
            elif v > b.minimum():
                out[k] = v * SCALE.get(k, 1)
        return Impairments.from_dict(out).as_dict()


class ImpairmentsRow(QWidget):
    """'Impairments: …  [Edit…]'. `values` holds what is set; `changed` is called after an edit."""

    def __init__(self, kind: str, changed=None):
        super().__init__()
        self.kind, self.changed, self.values = kind, changed, {}
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(wordWrap=True)
        edit = QPushButton("Edit…")
        edit.setProperty("role", "secondary")
        edit.clicked.connect(self.edit)
        lay.addWidget(self.label, 1)
        lay.addWidget(edit)
        self.set_values({})

    def text(self) -> str:
        return Impairments.from_dict(self.values).describe() or "none"

    def set_values(self, values: dict | None):
        self.values = dict(values or {})
        on = bool(self.values)
        self.label.setText(self.text())
        self.label.setStyleSheet("color: #B26B00; font-weight: 600;" if on else "color: #51606B;")

    def edit(self):
        dlg = ImpairmentsDialog(self.kind, self.values, self)
        if dlg.exec():
            self.set_values(dlg.values())
            if self.changed:
                self.changed()
