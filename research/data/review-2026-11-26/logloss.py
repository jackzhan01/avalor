"""Log loss of Percival's Merlin probability (percival task, asc + desc), rounds 1-3, local Qwen3 runs.

For each checkpoint the model reports P(first candidate is Merlin). We convert to P(true Merlin),
average the asc and desc orders when both are valid (order-averaged belief, as in score_role_tasks.py),
clip to [0.01, 0.99], and take -log p. Unit is the game; 10,000 game-level bootstrap resamples;
scaling slope = per-game OLS slope on log2(params), with an exact sign-flip p.
"""
import itertools
import json
import math
import os
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
D = HERE + "/.."
RNG = np.random.default_rng(20261129)


def jl(path):
    return [json.loads(l) for l in open(path, encoding="utf8") if l.strip()]


T = {t["task_id"]: t for t in jl(D + "/role-tasks-frontier/tasks.jsonl")}
L = {l["task_id"]: l for l in jl(D + "/role-tasks-frontier/evaluator/labels.jsonl")}
DS = {"6p": "avalon-nlu-6p", "10p": "yuanzhuo22-10p-v2"}


def boot(v):
    v = np.asarray(v, float)
    m = v[RNG.integers(0, len(v), (10000, len(v)))].mean(1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def signflip(d):
    d = np.asarray(d, float)
    s = np.array(list(itertools.product((1, -1), repeat=len(d))), float) @ d
    return float(min(1.0, (np.abs(s) >= abs(d.sum()) - 1e-12).mean()))


def fmt(v, signed=False, p=False, nd=3):
    lo, hi = boot(v)
    s = "+" if signed else ""
    out = f"{np.mean(v):{s}.{nd}f} [{lo:{s}.{nd}f}, {hi:{s}.{nd}f}] n={len(v)}"
    return out + (f" p={signflip(v):.3f}" if p else "")


def beliefs(name):
    """-> {(ds, game, round): P(true Merlin)} order-averaged, plus validity counts."""
    per = defaultdict(list)
    planned = valid = 0
    for r in jl(D + f"/role-runs/{name}.jsonl"):
        t = T.get(r["task_id"])
        if not t or t["task"] != "percival" or t["round"] > 3:
            continue
        planned += 1
        try:
            fp = json.loads(r["text"])["first_percent"] if r.get("finish_reason") == "stop" else None
        except (TypeError, ValueError, KeyError):
            fp = None
        if not isinstance(fp, int) or not 0 <= fp <= 100:
            continue
        valid += 1
        lab = L[r["task_id"]]
        p = fp / 100 if lab["first_listed_is_merlin"] else 1 - fp / 100
        per[(t["dataset"], t["game"], t["round"])].append(p)
    return {k: float(np.mean(v)) for k, v in per.items()}, valid, planned


def metric(p, kind):
    q = min(max(p, 0.01), 0.99)
    return {"logloss": -math.log(q), "brier": (1 - p) ** 2, "acc": 0.5 if p == 0.5 else float(p > 0.5)}[kind]


def by_game(b, ds, kind):
    g = defaultdict(list)
    for (d, game, rnd), p in b.items():
        if d == ds:
            g[game].append(metric(p, kind))
    return {k: float(np.mean(v)) for k, v in g.items()}


SIZES = [("Qwen3-4B", "qwen3-4b-think", 4), ("Qwen3-8B", "qwen3-8b-think", 8),
         ("Qwen3-14B", "qwen3-14b-think", 14), ("Qwen3-32B", "qwen3-32b-think", 32)]
B = {}
for label, name, _ in SIZES:
    b, v, n = beliefs(name)
    B[label] = b
    print(f"{label}: valid {v}/{n} percival rows (asc+desc, rounds 1-3)")
print("reference: always 50% -> log loss ln2 = 0.693, Brier 0.25")
for k, ds in DS.items():
    print(f"\n===== {k}")
    for kind in ("logloss", "brier", "acc"):
        per = {label: by_game(B[label], ds, kind) for label, _, _ in SIZES}
        for label, _, _ in SIZES:
            print(f"  {kind:7s} {label:10s} {fmt(list(per[label].values()))}")
        games = sorted(set.intersection(*(set(v) for v in per.values())))
        x = np.array([math.log2(s) for _, _, s in SIZES])
        slopes = [np.polyfit(x, [per[label][g] for label, _, _ in SIZES], 1)[0] for g in games]
        print(f"  {kind:7s} slope per doubling {fmt(slopes, True, True)}")
