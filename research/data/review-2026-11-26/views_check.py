"""Do the two views tell the same story? Scaling slopes (level and R1->R3 gain) of Qwen3 in both
views, and Gemini - Qwen3-32B in the spectator view on ten-player games."""
import contextlib
import io
import math

import numpy as np

with contextlib.redirect_stdout(io.StringIO()):
    import local as L

SIZES = {"Qwen3-4B think": 4, "Qwen3-8B think": 8, "Qwen3-14B think": 14, "Qwen3-32B think": 32}
x_all = {n: math.log2(s) for n, s in SIZES.items()}
for view in ("spectator", "percival"):
    for k in ("6p", "10p"):
        cells = {n: L.A[n][(k, view)]["cells"] for n in SIZES}
        games = sorted(set.intersection(*(set(c) for c in cells.values())))
        lvl = [np.polyfit([x_all[n] for n in SIZES], [L.lvl(cells[n][g]) for n in SIZES], 1)[0] for g in games]
        gains = []
        for g in games:
            pts = [(x_all[n], L.gain(cells[n][g])) for n in SIZES if L.gain(cells[n][g]) is not None]
            if len(pts) == len(SIZES):
                gains.append(np.polyfit([p[0] for p in pts], [p[1] for p in pts], 1)[0])
        print(f"{view:9s} {k:3s} level slope/doubling {L.fmt(lvl, True, True)} | gain slope/doubling {L.fmt(gains, True, True) if gains else 'n=0'}")
