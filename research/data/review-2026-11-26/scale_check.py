"""Per-game slope of spectator-view side accuracy (quests 1-3) on log2(model size), local Qwen3 runs."""
import contextlib
import io
import math

import numpy as np

with contextlib.redirect_stdout(io.StringIO()):
    import local as L

sizes = {"Qwen3-4B think": 4, "Qwen3-8B think": 8, "Qwen3-14B think": 14, "Qwen3-32B think": 32}
for k in ("6p", "10p"):
    cells = {n: L.A[n][(k, "spectator")]["cells"] for n in sizes}
    games = sorted(set.intersection(*(set(c) for c in cells.values())))
    x = np.array([math.log2(v) for v in sizes.values()])
    slopes = [np.polyfit(x, [L.lvl(cells[n][g]) for n in sizes], 1)[0] for g in games]
    print(k, "slope per doubling", L.fmt(slopes, True, True))
