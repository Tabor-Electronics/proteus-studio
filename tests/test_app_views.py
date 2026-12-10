"""Main window: paired views, Instrument-now strip, and the AI switching views."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from types import SimpleNamespace as NS

from proteus_driver import rf

from proteus_studio.ai import assistant as ai_mod


def _tool(id_, name, inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


class FakeClient:
    def __init__(self, turns):
        self.turns = iter(turns)
        self.messages = self

    def create(self, **kw):
        return NS(content=next(self.turns))


@pytest.fixture
def window(monkeypatch):
    from proteus_studio.gui import app as app_mod

    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    scripts = []

    class Fake(ai_mod.Assistant):
        def __init__(self, inst, provider="auto", dry_run=False):
            super().__init__(inst, client=FakeClient(scripts.pop(0)))

    import proteus_studio.ai as ai_pkg
    monkeypatch.setattr(ai_pkg, "Assistant", Fake)
    rf.CHANNEL_MODE.clear()
    w = app_mod.MainWindow()
    w.toggle()                                     # connect to the simulator

    def pump(s=1.5):
        t = time.time()
        while time.time() - t < s:
            qapp.processEvents()
            time.sleep(0.01)
    yield w, scripts, pump
    w._stop_panels()
    w.close()


def test_panels_are_grouped_into_pairs(window):
    w, _, _ = window
    titles = {k: [type(p).__module__.rsplit(".", 1)[1] for p in w.pages[k].panels] for k in ("direct", "iq")}
    assert titles == {"direct": ["quickstart", "scope"], "iq": ["vsg", "vsa"]}
    tools = [w.tools.tabText(i) for i in range(w.tools.count())]
    assert "SCPI console" in tools and "AI assistant" in tools


def test_ai_from_direct_view_switches_to_iq_and_says_so(window):
    w, scripts, pump = window
    w.show_view("direct")
    scripts.append([[_tool("1", "play_standard", {"channel": 1, "shape": "sine", "frequency_hz": 400e6})],
                    [NS(type="text", text="ok")]])
    w.ai_bar.inp.setText("400 MHz sine")
    w.ai_bar.send()
    pump()
    assert w.current_view() == "direct" and w._chip_text[0][0].startswith("CH1 Direct · sine 400 MHz")
    scripts.append([[_tool("1", "play_rf_signal", {"channel": 1, "center_freq_hz": 1.2e9, "signal": "16QAM",
                                                   "params": {"symbol_rate": 10e6}})],
                    [NS(type="text", text="ok")]])
    w.ai_bar.inp.setText("16QAM at 1.2 GHz on CH1")
    w.ai_bar.send()
    pump(2.5)
    assert w.current_view() == "iq"
    assert "CH1 switched Direct → IQ" in w.ai_bar.reply.text()
    assert w._chip_text[0][0].startswith("CH1 IQ · 16QAM")


def test_layouts(window):
    from proteus_studio.gui.app import LAYOUTS
    w, _, _ = window
    page = w.pages["iq"]
    for name in (*LAYOUTS, LAYOUTS[0]):
        w.set_layout(name)
        assert (page.currentWidget() is page.tabs) == (name == LAYOUTS[2])
        assert len(page.panels) == 2
        if name != LAYOUTS[2]:                        # both panels visible again after tabs
            assert all(box.isVisibleTo(page) for _, box in page.boxes)


def test_hide_tx_folds_to_a_summary_with_play(window):
    from proteus_studio.gui.ai_bar import context_prefix
    from proteus_studio.gui.app import LAYOUTS
    w, _, pump = window
    w.set_layout(LAYOUTS[0])
    for key in ("direct", "iq"):
        w.show_view(key)
        page = w.pages[key]
        page.collapse()
        pump(0.6)
        assert page.bar.isVisibleTo(page) and not page.tx.isVisibleTo(page)
        assert page.bar_text.text().startswith(("CH1", "TX1"))
        assert "TX settings (panel folded)" in context_prefix("x", page)
        page._play()                                   # Play from the bar
        pump(0.3)
        assert "Error" not in page.tx.status.text()
        page.expand()
        assert not page.bar.isVisibleTo(page) and page.tx.isVisibleTo(page)


def test_channel_tab_reads_back_after_the_ai(window):
    w, scripts, pump = window
    chan = next(p for p in w.panels if type(p).__module__.endswith(".channel"))
    scripts.append([[_tool("1", "play_standard", {"channel": 2, "shape": "sine", "frequency_hz": 1e9,
                                                  "sample_rate_hz": 9e9})],
                    [NS(type="text", text="ok")]])
    w.ai_bar.inp.setText("1 GHz sine on CH2 at 9 GS/s")
    w.ai_bar.send()
    pump(2.0)
    assert chan.ch.value() == 2 and abs(chan.sclk.value() - 9.0) < 1e-6
    assert chan.out.isChecked() and "direct (AFG)" in chan.status.text()
