"""Keep a capture thread alive until it really ends.

Qt aborts the whole program if a QThread object is destroyed while its thread is still
running. A stopped capture can be mid-transfer for several seconds over a slow LAN or
with a busy instrument, so instead of dropping it we park it here until it finishes.
"""
from __future__ import annotations

from PySide6.QtCore import QThread

_RETIRED: set[QThread] = set()


def retire(thread: QThread | None, wait_ms: int = 300) -> None:
    """Stop waiting for `thread`; it is kept referenced until its run() returns."""
    if thread is None or thread.wait(wait_ms):
        return
    _RETIRED.add(thread)
    thread.finished.connect(lambda t=thread: _RETIRED.discard(t))


def wait_all(ms: int = 15_000) -> None:
    """At exit: give parked threads time to finish (a LAN timeout is 10 s)."""
    for t in list(_RETIRED):
        t.wait(ms)
