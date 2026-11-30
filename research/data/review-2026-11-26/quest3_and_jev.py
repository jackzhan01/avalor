"""(1) Qwen3 accuracy after quest 3 by size, with the per-game slope on log2(size).
(2) Jev 1.14 on ten-player spectator snapshots (rounds 1-3): cost of those queries."""
import contextlib
import io
import json
import math
import os

import numpy as np

with contextlib.redirect_stdout(io.StringIO()):
    import local as L

SIZES = {"Qwen3-4B think": 4, "Qwen3-8B think": 8, "Qwen3-14B think": 14, "Qwen3-32B think": 32}
for k in ("6p", "10p"):
    cells = {n: L.A[n][(k, "spectator")]["cells"] for n in SIZES}
    for n in SIZES:
        v = [rr[3] for rr in cells[n].values() if 3 in rr]
        print(k, n, "after Q3", L.fmt(v))
    games = [g for g in set.intersection(*(set(c) for c in cells.values())) if all(3 in cells[n][g] for n in SIZES)]
    x = [math.log2(s) for s in SIZES.values()]
    slopes = [np.polyfit(x, [cells[n][g][3] for n in SIZES], 1)[0] for g in sorted(games)]
    print(k, "Q3 slope per doubling", L.fmt(slopes, True, True))

D = os.path.dirname(os.path.abspath(__file__)) + "/.."
T = {t["task_id"]: t for t in (json.loads(l) for l in open(D + "/role-tasks-frontier/tasks.jsonl", encoding="utf8"))}
cost = n = 0
for line in open(D + "/frontier-runs/jev-1.14.jsonl", encoding="utf8"):
    r = json.loads(line)
    t = T[r["task_id"]]
    if t["players"] == 10 and t["task"] == "roles" and t["variant"] == "full" and t["round"] <= 3:
        n += 1
        cost += (r.get("usage") or {}).get("cost") or 0
print("Jev ten-player spectator queries", n, "cost $%.4f" % cost)
