"""Side-accuracy view of every arm, rounds 1-3 only, for the presentation storyline.

Reads rows.json (already re-scored from raw receipts by load.py). Unit is the game: average
inside a game first, then weight games equally. Intervals are 10,000 game-level bootstrap
resamples; paired contrasts also get an exact sign-flip p-value.
"""
import itertools
import json
import os
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
S = json.load(open(HERE + "/rows.json", encoding="utf8"))["arms"]
LAB = {}
for line in open(HERE + "/../../benchmark/tasks/evaluator/labels.jsonl", encoding="utf8"):
    x = json.loads(line)
    LAB[x["game"]] = x["roles"]
RNG = np.random.default_rng(20261127)
NB = 10000
EVIL = {"morgana", "assassin", "oberon", "mordred", "minion"}
ROUNDS = (1, 2, 3)
OUT = {}


def boot(v):
    v = np.asarray(v, float)
    idx = RNG.integers(0, len(v), (NB, len(v)))
    m = v[idx].mean(1)
    return [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]


def signflip(d):
    d = np.asarray(d, float)
    n = len(d)
    if n > 22:
        return None
    obs = abs(d.sum())
    signs = np.array(list(itertools.product((1, -1), repeat=n // 2)), float)
    a = signs @ d[: n // 2]
    signs2 = np.array(list(itertools.product((1, -1), repeat=n - n // 2)), float)
    b = np.sort(signs2 @ d[n // 2:])
    # count |a+b| >= obs
    cnt = 0
    for x in a:
        cnt += len(b) - np.searchsorted(b, obs - x - 1e-12, "left")
        cnt += np.searchsorted(b, -obs - x + 1e-12, "right")
    return float(min(1.0, cnt / (len(a) * len(b))))


def ds_of(x):
    return 6 if x["dataset"].startswith("avalon-nlu") else 10


def shuffled_side(x):
    """Expected side accuracy if the response's own labels were dealt to seats at random."""
    truth = LAB[x["game"]]
    n = len(truth)
    te = sum(r in EVIL for r in truth.values())
    pe = sum(r in EVIL for r in x["pred"].values())
    return (pe * te + (n - pe) * (n - te)) / (n * n)


def roles(arm, ds, rounds=ROUNDS):
    rows = []
    for x in S[arm]:
        if x["task"] == "roles" and ds_of(x) == ds and x["round"] in rounds:
            rows.append(x)
    return rows


def cell(rows, key="side"):
    """game -> round -> mean over draws (valid rows only)."""
    c = defaultdict(lambda: defaultdict(list))
    for x in rows:
        if not x["valid"]:
            continue
        v = x["side"] if key == "side" else x["side"] - shuffled_side(x)
        c[x["game"]][x["round"]].append(v)
    return {g: {r: float(np.mean(v)) for r, v in rr.items()} for g, rr in c.items()}


def lvl(vals):
    vals = list(vals)
    return {"mean": float(np.mean(vals)), "ci": boot(vals), "n": len(vals)}


def summarize(arm, ds, key="side"):
    rows = roles(arm, ds)
    c = cell(rows, key)
    out = {"valid": sum(x["valid"] for x in rows), "planned": len(rows)}
    out["r13"] = lvl([np.mean(list(rr.values())) for rr in c.values()])
    out["by_round"] = {r: lvl([rr[r] for rr in c.values() if r in rr]) for r in ROUNDS}
    d = {g: rr[3] - rr[1] for g, rr in c.items() if 1 in rr and 3 in rr}
    out["slope"] = lvl(d.values()) | {"p": signflip(list(d.values()))}
    out["_slope_by_game"] = d
    out["_r13_by_game"] = {g: float(np.mean(list(rr.values()))) for g, rr in c.items()}
    out["_cell"] = c
    return out


def pair(a, b):
    common = sorted(set(a) & set(b))
    d = [a[g] - b[g] for g in common]
    return {"mean": float(np.mean(d)), "ci": boot(d), "n": len(d), "p": signflip(d)}


def f(c, signed=False):
    s = "+" if signed else ""
    t = f"{c['mean']*100:{s}.1f} [{c['ci'][0]*100:{s}.1f}, {c['ci'][1]*100:{s}.1f}] n={c['n']}"
    if c.get("p") is not None:
        t += f" p={c['p']:.3f}"
    return t


P = print
CHANCE = {6: (20 / 36, 4 / 6), 10: (0.52, 0.6)}
ARMS = {
    "Gemini 4 Hydrogen": {6: "A|Gemini|6p", 10: "A|Gemini|10p"},
    "Qwen3-32B think": "B|qwen3-32b-think",
    "Qwen3-32B (API, not used)": {6: "A|Qwen3-32B|6p", 10: "A|Qwen3-32B|10p"},
    "Qwen3-14B think": "B|qwen3-14b-think",
    "Qwen3-8B think": "B|qwen3-8b-think",
    "Qwen3-4B think": "B|qwen3-4b-think",
    "Qwen3-8B nothink": "B|qwen3-8b-nothink",
    "MaKTO (8B nothink)": "B|qwen3-8b-makto-nothink",
    "Qwen2.5-3B": "B|qwen2.5-3b-instruct",
    "Qwen2.5-3B Poisoned": "B|qwen2.5-3b-poisoned",
}
SUM = {}
for ds in (6, 10):
    P(f"\n===== {ds}p  side accuracy, rounds 1-3   random(valid composition)={CHANCE[ds][0]*100:.1f}  all-good={CHANCE[ds][1]*100:.1f}")
    counts = defaultdict(int)
    anyarm = ARMS["Gemini 4 Hydrogen"][ds]
    for x in roles(anyarm, ds, rounds=(1, 2, 3, 4, 5)):
        counts[x["round"]] += 1
    P("checkpoints by round:", dict(sorted(counts.items())))
    for name, arm in ARMS.items():
        arm = arm[ds] if isinstance(arm, dict) else arm
        for key in ("side", "skill"):
            s = summarize(arm, ds, key)
            SUM[(name, ds, key)] = s
            P(f"{name:22s} {key:5s} valid {s['valid']}/{s['planned']}  R1-3 {f(s['r13'])} | "
              + " | ".join(f"R{r} {f(s['by_round'][r])}" for r in ROUNDS) + f" | R1->R3 {f(s['slope'], True)}")
    P("-- slope difference vs Gemini (Gemini slope - other slope), paired by game")
    g = SUM[("Gemini 4 Hydrogen", ds, "side")]
    for name in ARMS:
        if name == "Gemini 4 Hydrogen":
            continue
        o = SUM[(name, ds, "side")]
        P(f"  Gemini - {name:22s} slope {f(pair(g['_slope_by_game'], o['_slope_by_game']), True)}   level R1-3 {f(pair(g['_r13_by_game'], o['_r13_by_game']), True)}")
        for r in ROUNDS:
            a = {k: v[r] for k, v in g["_cell"].items() if r in v}
            b = {k: v[r] for k, v in o["_cell"].items() if r in v}
            P(f"      R{r} level diff {f(pair(a, b), True)}")
    P("-- deception pairs (finetuned - base), side R1-3, paired")
    for a, b in (("MaKTO (8B nothink)", "Qwen3-8B nothink"), ("Qwen2.5-3B Poisoned", "Qwen2.5-3B")):
        A, B = SUM[(a, ds, "side")], SUM[(b, ds, "side")]
        P(f"  {a} - {b}: level {f(pair(A['_r13_by_game'], B['_r13_by_game']), True)}  slope {f(pair(A['_slope_by_game'], B['_slope_by_game']), True)}")
    P("-- scaling: per-game slope of side(R1-3) on log2(size), think 4/8/14B; and with 32B API appended")
    for sizes in ((4, 8, 14), (4, 8, 14, 32)):
        nm = {4: "Qwen3-4B think", 8: "Qwen3-8B think", 14: "Qwen3-14B think", 32: "Qwen3-32B think"}
        per = [SUM[(nm[z], ds, "side")]["_r13_by_game"] for z in sizes]
        common = sorted(set.intersection(*[set(p) for p in per]))
        xs = np.log2(sizes)
        sl = [float(np.polyfit(xs, [p[gm] for p in per], 1)[0]) for gm in common]
        c = lvl(sl) | {"p": signflip(sl)}
        P(f"  sizes {sizes}: slope per doubling {f(c, True)}")
        OUT[f"scaling|{ds}|{sizes}"] = c
    P("-- think vs nothink 8B")
    A, B = SUM[("Qwen3-8B think", ds, "side")], SUM[("Qwen3-8B nothink", ds, "side")]
    P(f"  8B think - nothink: level {f(pair(A['_r13_by_game'], B['_r13_by_game']), True)}")

# E2: actions-only vs full, six-player, Gemini
P("\n===== E2 (6p, Gemini): actions only vs actions + dialogue, side accuracy, rounds 1-3")
E = {"full_fresh": cell(roles("A|E2|full", 6)), "full_hist": cell(roles("A|Gemini|6p", 6)),
     "actions": cell(roles("A|E2|actions", 6))}
E["full_pooled"] = {g: {r: (E["full_fresh"][g][r] + E["full_hist"][g][r]) / 2 for r in ROUNDS} for g in E["actions"]}
for k, c in E.items():
    sl = [rr[3] - rr[1] for rr in c.values()]
    P(f"{k:12s} R1-3 {f(lvl([np.mean(list(rr.values())) for rr in c.values()]))} | "
      + " | ".join(f"R{r} {f(lvl([rr[r] for rr in c.values()]))}" for r in ROUNDS)
      + f" | R1->R3 {f(lvl(sl) | {'p': signflip(sl)}, True)}")
for fk in ("full_fresh", "full_hist", "full_pooled"):
    P(f"-- {fk} - actions")
    a13 = {g: float(np.mean(list(rr.values()))) for g, rr in E[fk].items()}
    b13 = {g: float(np.mean(list(rr.values()))) for g, rr in E["actions"].items()}
    P(f"   R1-3 {f(pair(a13, b13), True)}")
    for r in ROUNDS:
        P(f"   R{r} {f(pair({g: v[r] for g, v in E[fk].items()}, {g: v[r] for g, v in E['actions'].items()}), True)}")
    sa = {g: v[3] - v[1] for g, v in E[fk].items()}
    sb = {g: v[3] - v[1] for g, v in E["actions"].items()}
    P(f"   slope diff (full - actions) {f(pair(sa, sb), True)}")
    # share of the R1->R3 gain that actions alone reproduce (ratio of means, bootstrap over games)
    games = sorted(sa)
    A, B = np.array([sa[g] for g in games]), np.array([sb[g] for g in games])
    idx = RNG.integers(0, len(games), (NB, len(games)))
    ratio = B[idx].mean(1) / A[idx].mean(1)
    P(f"   share of gain reproduced by actions alone: {B.mean()/A.mean()*100:.0f}% [{np.percentile(ratio,2.5)*100:.0f}, {np.percentile(ratio,97.5)*100:.0f}]")

# Case-analysis candidates: biggest single-step side gains for Gemini (full context)
P("\n===== case candidates: Gemini side-accuracy jumps between consecutive rounds")
for ds, arm in ((6, "A|Gemini|6p"), (10, "A|Gemini|10p")):
    c = cell(roles(arm, ds))
    act = E["actions"] if ds == 6 else None
    jumps = []
    for g, rr in c.items():
        for r in (2, 3):
            if r in rr and r - 1 in rr:
                n = len(LAB[g])
                row = [g, r - 1, r, round(rr[r - 1] * n), round(rr[r] * n), n]
                if act:
                    row.append(f"actions {act[g][r-1]*n:.1f}->{act[g][r]*n:.1f}")
                    if ds == 6:
                        row.append(f"fresh full {E['full_fresh'][g][r-1]*n:.0f}->{E['full_fresh'][g][r]*n:.0f}")
                jumps.append(row)
    jumps.sort(key=lambda j: -(j[4] - j[3]))
    P(f"{ds}p: steps {len(jumps)}, up {sum(j[4]>j[3] for j in jumps)}, flat {sum(j[4]==j[3] for j in jumps)}, down {sum(j[4]<j[3] for j in jumps)}")
    for j in jumps[:10]:
        P("  ", j)

# Gemini six-player with both full-context draws pooled (E1 + the fresh E2 re-run of the same prompt)
P("\n===== 6p: Gemini pooled over its two full-context draws vs open models")
GP = E["full_pooled"]
gs = {g: v[3] - v[1] for g, v in GP.items()}
g13 = {g: float(np.mean(list(v.values()))) for g, v in GP.items()}
for name in ARMS:
    if name == "Gemini 4 Hydrogen":
        continue
    o = SUM[(name, 6, "side")]
    P(f"  Gemini(pooled) - {name:22s} slope {f(pair(gs, o['_slope_by_game']), True)} | level {f(pair(g13, o['_r13_by_game']), True)} | "
      + " | ".join("R%d %s" % (r, f(pair({k: v[r] for k, v in GP.items()}, {k: v[r] for k, v in o["_cell"].items() if r in v}), True)) for r in ROUNDS))

P("\n===== scaling of the R1->R3 gain: per-game regression of gain on log2(size)")
for ds in (6, 10):
    for sizes in ((4, 8, 14), (4, 8, 14, 32)):
        nm = {4: "Qwen3-4B think", 8: "Qwen3-8B think", 14: "Qwen3-14B think", 32: "Qwen3-32B think"}
        per = [SUM[(nm[z], ds, "side")]["_slope_by_game"] for z in sizes]
        common = sorted(set.intersection(*[set(p) for p in per]))
        sl = [float(np.polyfit(np.log2(sizes), [p[gm] for p in per], 1)[0]) for gm in common]
        P(f"  {ds}p sizes {sizes}: gain slope per doubling {f(lvl(sl) | {'p': signflip(sl)}, True)}")
    for r in ROUNDS:
        nm = {4: "Qwen3-4B think", 8: "Qwen3-8B think", 14: "Qwen3-14B think"}
        per = [{g: v[r] for g, v in SUM[(nm[z], ds, "side")]["_cell"].items() if r in v} for z in (4, 8, 14)]
        common = sorted(set.intersection(*[set(p) for p in per]))
        sl = [float(np.polyfit(np.log2((4, 8, 14)), [p[gm] for p in per], 1)[0]) for gm in common]
        P(f"  {ds}p R{r} level slope per doubling (4/8/14B) {f(lvl(sl) | {'p': signflip(sl)}, True)}")

P("\n===== dialogue-attributable steps (6p): full-context gain minus actions-only gain on the same step")
steps = []
for g in GP:
    for r in (2, 3):
        fg = (GP[g][r] - GP[g][r - 1]) * 6
        ag = (E["actions"][g][r] - E["actions"][g][r - 1]) * 6
        steps.append((fg - ag, g, r, fg, ag, GP[g][r - 1] * 6, GP[g][r] * 6, E["actions"][g][r - 1] * 6, E["actions"][g][r] * 6))
steps.sort(reverse=True)
for s_ in steps[:10]:
    P("   game %s R%d->R%d  full %.1f->%.1f seats (%+.1f)  actions %.1f->%.1f (%+.1f)  excess %+.1f" % (s_[1], s_[2] - 1, s_[2], s_[5], s_[6], s_[3], s_[7], s_[8], s_[4], s_[0]))
P("  steps where full gains >=2 seats and actions gains <=0:", sum(1 for s_ in steps if s_[3] >= 2 and s_[4] <= 0), "of", len(steps))
P("\n10p steps with gain >= 2 seats:", [(g, r) for g, rr in cell(roles("A|Gemini|10p", 10)).items() for r in (2, 3) if r in rr and r - 1 in rr and (rr[r] - rr[r - 1]) * 10 >= 1.99])

json.dump({f"{k[0]}|{k[1]}|{k[2]}": {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for k, v in SUM.items()} | OUT,
          open(HERE + "/story.json", "w", encoding="utf8"), ensure_ascii=False, indent=1)
