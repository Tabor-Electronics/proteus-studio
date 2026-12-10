"""Play a 1024-point sine on channel 1.  Usage: python sine_out.py [sim|dll|lan] [ip]"""
import sys

import numpy as np

from proteus_studio import Proteus

kind = sys.argv[1] if len(sys.argv) > 1 else "sim"
kw = {"host": sys.argv[2]} if kind == "lan" else {}

with Proteus.connect(kind, **kw) as p:
    print(p.idn)
    ch = p.channel(1)
    ch.sample_rate = 1e9
    ch.download_segment(1, np.sin(np.linspace(0, 2 * np.pi, 1024, endpoint=False)))
    ch.play_segment(1)
    ch.amplitude = 0.5
    ch.output = True
    p.check_errors()
    print("Playing ~0.98 MHz sine on CH1")
