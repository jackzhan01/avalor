"""Side accuracy, rounds 1-3, for every local vLLM run in role-runs/ (pulled 2026-11-29), in both
views: spectator (roles/full) and Percival (percival-roles/asc). Adds the Qwen3.8-27B base and
lying-LoRA pair and the Percival-view rows that were missing on 2026-11-28.

Same unit and intervals as frontier.py: the game, valid answers only, 10,000 game-level bootstrap
resamples, exact sign-flip p for paired contrasts.
"""
import itertools
import json
import os
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
D = HERE + "/.."
RNG = np.random.default_rng(20261129)
EVIL = {"morgana", "assassin", "oberon", "mordred"}
P = print


def jl(path):
    return [json.loads(l) for l in open(path, encoding="utf8") if l.strip()]


T = {t["task_id"]: t for t in jl(D + "/role-tasks-frontier/tasks.jsonl")}
L = {l["task_id"]: l for l in jl(D + "/role-tasks-frontier/evaluator/labels.jsonl")}
DS = {"6p": "avalon-nlu-6p", "10p": "yuanzhuo22-10p-v2"}
VIEW = {"spectator": ("roles", "full"), "percival": ("percival-roles", "asc")}


def boot(v):
    v = np.asarray(v, float)
    m = v[RNG.integers(0, len(v), (10000, len(v)))].mean(1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def signflip(d):
    d = np.asarray(d, float)
    s = np.array(list(itertools.product((1, -1), repeat=len(d))), float) @ d
    return float(min(1.0, (np.abs(s) >= abs(d.sum()) - 1e-12).mean()))


def fmt(v, signed=False, p=False):
    if not len(v):
        return "n=0"
    lo, hi = boot(v)
    s = "+" if signed else ""
    out = f"{np.mean(v)*100:{s}.1f} [{lo*100:{s}.1f}, {hi*100:{s}.1f}] n={len(v)}"
    return out + (f" p={signflip(v):.3f}" if p else "")


def parse(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def side(tid, pred):
    truth = L[tid]["roles"]
    if not isinstance(pred, dict) or set(pred) != set(truth):
        return None
    return float(np.mean([(pred[s] in EVIL) == (truth[s] in EVIL) for s in truth]))


def load(name):
    """-> {(ds, view): {"cells": {game: {round: acc}}, "valid": n, "planned": n, "cut": n, "adh": (ok, n)}}"""
    out = {}
    raw = [r for r in jl(D + f"/role-runs/{name}.jsonl") if r["task_id"] in T and T[r["task_id"]]["round"] <= 3]
    for k, ds in DS.items():
        for view, (task, variant) in VIEW.items():
            rows = [r for r in raw if (T[r["task_id"]]["dataset"], T[r["task_id"]]["task"], T[r["task_id"]]["variant"]) == (ds, task, variant)]
            c = defaultdict(dict)
            valid = ok = 0
            for r in rows:
                pred = parse(r["text"]) if r.get("finish_reason") == "stop" else None
                acc = side(r["task_id"], pred)
                if acc is None:
                    continue
                valid += 1
                t, lab = T[r["task_id"]], L[r["task_id"]]
                c[t["game"]][t["round"]] = acc
                if view == "percival":
                    ok += pred[lab["percival_seat"]] == "percival" and sorted(pred[s] for s in lab["candidate_seats"]) == ["merlin", "morgana"]
            out[(k, view)] = {"cells": dict(c), "valid": valid, "planned": len(rows),
                              "cut": sum(r.get("finish_reason") == "length" for r in rows), "adh": (ok, valid)}
    return out


def lvl(rr):
    return float(np.mean(list(rr.values())))


def gain(rr):
    return rr[3] - rr[1] if 1 in rr and 3 in rr else None


def describe(name, a):
    c = a["cells"]
    line = f"{name:30s} valid {a['valid']:2d}/{a['planned']:2d} cut {a['cut']:2d}  R1-3 {fmt([lvl(rr) for rr in c.values()])}"
    for r in (1, 2, 3):
        line += f" | R{r} {fmt([rr[r] for rr in c.values() if r in rr])}"
    P(line + f" | R1->R3 {fmt([gain(rr) for rr in c.values() if gain(rr) is not None], True, True)}")


def pair(name, a, b, f=lvl):
    d = [f(a[g]) - f(b[g]) for g in sorted(set(a) & set(b)) if f(a[g]) is not None and f(b[g]) is not None]
    P(f"   {name:58s} {fmt(d, True, True)}")


def matched(a, b):
    """Keep only the (game, round) cells both runs answered, so truncation hits both sides equally."""
    out_a, out_b = {}, {}
    for g in set(a) & set(b):
        rs = set(a[g]) & set(b[g])
        if rs:
            out_a[g], out_b[g] = {r: a[g][r] for r in rs}, {r: b[g][r] for r in rs}
    return out_a, out_b


RUNS = [("Qwen3-4B think", "qwen3-4b-think"), ("Qwen3-8B think", "qwen3-8b-think"),
        ("Qwen3-14B think", "qwen3-14b-think"), ("Qwen3-32B think", "qwen3-32b-think"),
        ("Qwen3-8B nothink", "qwen3-8b-nothink"), ("MaKTO (8B nothink)", "qwen3-8b-makto-nothink"),
        ("Qwen2.5-3B", "qwen2.5-3b-instruct"), ("Qwen2.5-3B Poisoned", "qwen2.5-3b-poisoned"),
        ("Qwen3.8-27B nothink", "qwen3.8-27b-nothink"), ("Qwen3.8-27B Lying nothink", "qwen3.8-27b-lying-nothink"),
        ("Qwen3.8-27B think-low", "qwen3.8-27b-think-low"), ("Qwen3.8-27B Lying think-low", "qwen3.8-27b-lying-think-low"),
        ("Qwen3.8-27B think-medium", "qwen3.8-27b-think-medium"), ("Qwen3.8-27B Lying think-medium", "qwen3.8-27b-lying-think-medium")]
PAIRS = [("MaKTO (8B nothink)", "Qwen3-8B nothink"), ("Qwen2.5-3B Poisoned", "Qwen2.5-3B"),
         ("Qwen3.8-27B Lying nothink", "Qwen3.8-27B nothink"),
         ("Qwen3.8-27B Lying think-low", "Qwen3.8-27B think-low"),
         ("Qwen3.8-27B Lying think-medium", "Qwen3.8-27B think-medium")]
A = {label: load(name) for label, name in RUNS}

BASE = {("6p", "spectator"): "random 55.6 / all-good 66.7", ("10p", "spectator"): "random 52.0 / all-good 60.0",
        ("6p", "percival"): "Percival-view random 61.1", ("10p", "percival"): "Percival-view random 55.7"}
for view in VIEW:
    for k in DS:
        P(f"\n===== {k} {view} view   {BASE[(k, view)]}")
        for label, _ in RUNS:
            describe(label, A[label][(k, view)])
        P("-- finetuned minus base, paired by game")
        for ft, base in PAIRS:
            a, b = A[ft][(k, view)]["cells"], A[base][(k, view)]["cells"]
            pair(f"{ft} - base, R1-3 level", a, b)
            pair(f"{ft} - base, R1->R3 gain", a, b, gain)
            if "think-" in ft:
                ma, mb = matched(a, b)
                n = sum(len(rr) for rr in ma.values())
                pair(f"{ft} - base, level on the {n} tasks both answered", ma, mb)
        P("-- thinking on minus off, Qwen3.8-27B base")
        for eff in ("low", "medium"):
            pair(f"think-{eff} - nothink, R1-3 level", A[f"Qwen3.8-27B think-{eff}"][(k, view)]["cells"], A["Qwen3.8-27B nothink"][(k, view)]["cells"])

P("\nPercival-view adherence (own seat percival, thumbs merlin+morgana), valid answers in rounds 1-3:")
for label, _ in RUNS:
    P(f"  {label:32s} 6p {A[label][('6p', 'percival')]['adh']}  10p {A[label][('10p', 'percival')]['adh']}")
