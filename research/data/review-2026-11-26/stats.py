"""All statistics for the review, from rows.json (re-scored receipts). Unit = game."""
import json, math, os, sys
from collections import defaultdict, Counter
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
S = json.load(open(HERE + "/rows.json", encoding="utf8"))
ARMS, META = S["arms"], S["meta"]
RNG = np.random.default_rng(20261127)
NB = 10000
TQ = {4: 2.776, 5: 2.571, 6: 2.447, 11: 2.201, 12: 2.179, 15: 2.131, 16: 2.120, 18: 2.101, 19: 2.093, 20: 2.086}
CH = {6: {"role": 8 / 36, "side": 20 / 36, "merlin": 1 / 6}, 10: {"role": .22, "side": .52, "merlin": .1}}
BEL = {"accuracy": .5, "prob": .5, "brier": .25, "logloss": math.log(2)}


def sel(arm, **kw):
    out = []
    for r in ARMS[arm]:
        if all((r.get(k) in v) if isinstance(v, (list, tuple, set)) else r.get(k) == v for k, v in kw.items()):
            out.append(r)
    return out


def gm(rows, key):
    c = defaultdict(list)
    for r in rows:
        if r.get("valid") and r.get(key) is not None:
            c[r["game"]].append(r[key])
    return {g: sum(v) / len(v) for g, v in c.items()}


def boot(v):
    v = np.asarray(v, float)
    n = len(v)
    m = v[RNG.integers(0, n, (NB, n))].mean(1)
    return [float(np.quantile(m, .025)), float(np.quantile(m, .975))]


def tci(v):
    v = np.asarray(v, float)
    n = len(v)
    if n < 3:
        return None
    se = v.std(ddof=1) / math.sqrt(n)
    t = TQ.get(n - 1) or 2.0
    return [float(v.mean() - t * se), float(v.mean() + t * se)]


def signflip(d):
    d = np.asarray(d, float)
    n = len(d)
    if n > 24:
        return None
    h = n // 2

    def sums(x):
        s = np.zeros(1)
        for a in x:
            s = np.concatenate([s + a, s - a])
        return s
    tot = (sums(d[:h])[:, None] + sums(d[h:])[None, :]).ravel()
    return float((np.abs(tot) >= abs(d.sum()) - 1e-12).mean())


def level(rows, key):
    g = gm(rows, key)
    v = list(g.values())
    if not v:
        return None
    return {"mean": float(np.mean(v)), "ci": boot(v), "t": tci(v), "n": len(v)}


def paired(a, b, key):
    A, B = gm(a, key), gm(b, key)
    common = sorted(set(A) & set(B))
    if not common:
        return None
    d = [A[g] - B[g] for g in common]
    return {"delta": float(np.mean(d)), "ci": boot(d), "t": tci(d), "p": signflip(d), "n": len(common),
            "a": float(np.mean([A[g] for g in common])), "b": float(np.mean([B[g] for g in common]))}


def balanced(rows):
    def one(rs):
        h = [list(gm([r for r in rs if r.get("merlin_first") is f], "accuracy").values()) for f in (True, False)]
        return (np.mean(h[0]) + np.mean(h[1])) / 2 if all(h) else float("nan")
    games = sorted({r["game"] for r in rows})
    by = defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    bs = []
    for _ in range(2000):
        pick = RNG.integers(0, len(games), len(games))
        rs = []
        for k, i in enumerate(pick):  # resampled games get fresh ids so duplicates stay separate games
            rs += [dict(r, game=f"{k}") for r in by[games[i]]]
        bs.append(one(rs))
    return {"mean": float(one(rows)), "ci": [float(np.nanquantile(bs, .025)), float(np.nanquantile(bs, .975))]}


def order_avg(arm, ds, asc="asc", desc="desc"):
    a = {(r["game"], r["round"]): r for r in sel(arm, dataset=ds, task="percival", variant=asc) if r["valid"]}
    d = {(r["game"], r["round"]): r for r in sel(arm, dataset=ds, task="percival", variant=desc) if r["valid"]}
    rows = []
    for k in sorted(set(a) & set(d)):
        p = (a[k]["prob"] + d[k]["prob"]) / 2
        rows.append({"game": k[0], "round": k[1], "valid": True, "prob": p,
                     "accuracy": .5 if abs(p - .5) < 1e-12 else float(p > .5), "brier": (1 - p) ** 2,
                     "logloss": -math.log(min(max(p, .01), .99)),
                     "bias": (a[k]["p_first"] + d[k]["p_first"]) / 2 - .5, "gap": abs(a[k]["prob"] - d[k]["prob"]),
                     "flip": float((a[k]["prob"] > .5) != (d[k]["prob"] > .5)) if a[k]["prob"] != .5 and d[k]["prob"] != .5 else None,
                     "pa": a[k]["prob"], "pd": d[k]["prob"]})
    return rows


def fmt(c, pct=True, signed=False):
    if c is None:
        return "—"
    m = c.get("mean", c.get("delta"))
    lo, hi = c["ci"]
    s = "+" if signed else ""
    if pct:
        return f"{m*100:{s}.1f} [{lo*100:{s}.1f}, {hi*100:{s}.1f}]" + (f" t[{c['t'][0]*100:{s}.1f}, {c['t'][1]*100:{s}.1f}]" if c.get("t") else "") + (f" p={c['p']:.3f}" if c.get("p") is not None else "") + f" n={c.get('n')}"
    return f"{m:{s}.3f} [{lo:{s}.3f}, {hi:{s}.3f}]" + (f" t[{c['t'][0]:{s}.3f}, {c['t'][1]:{s}.3f}]" if c.get("t") else "") + (f" p={c['p']:.3f}" if c.get("p") is not None else "") + f" n={c.get('n')}"


OUT = {}
P = print
DS6, DS10 = "avalon-nlu-6p", "yuanzhuo22-10p-v2"

# ---------- chance level for `within` under a random composition-valid assignment ----------
def within_chance(board, evil):
    board = np.array(board)
    ev = np.isin(board, list(evil))
    w = []
    for _ in range(200000):
        p = RNG.permutation(board)
        side = np.isin(p, list(evil)) == ev
        w.append(((p == board) & side).sum() / max(1, side.sum()))
    return float(np.mean(w))
WC = {6: within_chance(["merlin", "percival", "servant", "servant", "morgana", "assassin"], {"morgana", "assassin"}),
      10: within_chance(["merlin", "percival"] + ["loyal"] * 4 + ["mordred", "morgana", "assassin", "oberon"], {"mordred", "morgana", "assassin", "oberon"})}
P("within chance (random valid permutation):", WC)
OUT["within_chance"] = WC

# ---------- E1 / E3 levels ----------
def api_block(tag, ds, arms):
    P(f"\n===== {tag} levels =====")
    res = {}
    for name, arm in arms.items():
        r = {}
        roles = sel(arm, dataset=ds, task="roles", variant="full")
        if roles:
            for k in ("role", "side", "within", "merlin", "exact", "comp"):
                r[k] = level(roles, k)
            r["n_roles"] = len(roles)
            r["comp_invalid"] = sum(1 for x in roles if x["valid"] and x["comp"] == 0)
            r["role_compvalid_only"] = level([x for x in roles if x["valid"] and x["comp"] == 1], "role")
            r["within_compvalid_only"] = level([x for x in roles if x["valid"] and x["comp"] == 1], "within")
            r["role_r1"] = level([x for x in roles if x["round"] == 1], "role")
        bel = sel(arm, dataset=ds, task="percival", variant="asc")
        for k in ("accuracy", "prob", "brier", "logloss", "picks_first"):
            r["p_" + k] = level(bel, k)
        r["p_bal"] = balanced(bel)
        r["p_ties"] = int(sum(x["tie"] for x in bel if x["valid"]))
        r["p_n"] = len(bel)
        dec = [x for x in bel if x["valid"] and not x["tie"]]
        r["p_decisive_correct"] = [int(sum(x["accuracy"] for x in dec)), len(dec)]
        r["p_ties_by_round"] = {rd: [int(sum(x["tie"] for x in bel if x["round"] == rd)), sum(1 for x in bel if x["round"] == rd)] for rd in range(1, 6)}
        res[name] = r
        P(f"-- {name}")
        for k, v in r.items():
            if isinstance(v, dict) and "mean" in v:
                P(f"   {k:22s}", fmt(v, pct=k not in ("p_brier", "p_logloss")))
            else:
                P(f"   {k:22s}", v)
    return res
A6 = {"Gemini": "A|Gemini|6p", "Qwen3-32B": "A|Qwen3-32B|6p", "Jev": "A|Jev|6p"}
A10 = {"Gemini": "A|Gemini|10p", "Qwen3-32B": "A|Qwen3-32B|10p", "Jev": "A|Jev|10p"}
OUT["E1"] = api_block("E1 six-player", DS6, A6)
OUT["E3"] = api_block("E3 ten-player v2", DS10, A10)

# position baselines
for ds, arm in ((DS6, "A|Gemini|6p"), (DS10, "A|Gemini|10p")):
    bel = sel(arm, dataset=ds, task="percival", variant="asc")
    share = np.mean([x["merlin_first"] for x in bel])
    first = level([dict(x, a=float(x["merlin_first"])) for x in bel], "a")
    P(f"\nposition trap {ds}: merlin listed first in {share:.3f} of checkpoints; 'always first' game-equal accuracy {fmt(first)}; 'always second' = {100-first['mean']*100:.1f}")
    OUT[f"always_first_{ds}"] = first

# ---------- round 1 -> 3 trends ----------
def trend(rows, key, r1=1, r3=3):
    a = {x["game"]: x[key] for x in rows if x["round"] == r1 and x["valid"]}
    b = {x["game"]: x[key] for x in rows if x["round"] == r3 and x["valid"]}
    cm = sorted(set(a) & set(b))
    d = [b[g] - a[g] for g in cm]
    return {"r1": float(np.mean([a[g] for g in cm])), "r3": float(np.mean([b[g] for g in cm])), "delta": float(np.mean(d)),
            "ci": boot(d), "t": tci(d), "p": signflip(d), "n": len(cm)}
P("\n===== trends R1->R3 =====")
OUT["trend"] = {}
for ds, arms in ((DS6, A6), (DS10, A10)):
    for name, arm in arms.items():
        for task, var, keys in (("roles", "full", ("role", "side", "within", "merlin")), ("percival", "asc", ("accuracy", "prob"))):
            rows = sel(arm, dataset=ds, task=task, variant=var)
            for k in keys:
                if rows:
                    t = trend(rows, k)
                    OUT["trend"][f"{ds}|{name}|{task}|{k}"] = t
                    P(f"{ds[:6]} {name:10s} {task}|{k:9s} {t['r1']*100:5.1f} -> {t['r3']*100:5.1f}  {fmt(t, signed=True)}")

def by_round(rows, key):
    return {rd: (lambda g: [round(float(np.mean(list(g.values()))), 4), len(g)] if g else None)(gm([x for x in rows if x["round"] == rd], key)) for rd in range(1, 6)}
P("\n===== by round =====")
OUT["by_round"] = {}
for ds, arms in ((DS6, A6), (DS10, A10)):
    for name, arm in arms.items():
        for task, var, keys in (("roles", "full", ("role", "side", "within", "merlin")), ("percival", "asc", ("accuracy", "prob"))):
            rows = sel(arm, dataset=ds, task=task, variant=var)
            for k in keys:
                if rows:
                    OUT["by_round"][f"{ds}|{name}|{task}|{k}"] = by_round(rows, k)
                    P(f"{ds[:6]} {name:10s} {task}|{k:9s}", by_round(rows, k))

# ---------- vs Gemini ----------
P("\n===== paired vs Gemini =====")
OUT["vs_gemini"] = {}
for ds, arms in ((DS6, A6), (DS10, A10)):
    for name in ("Qwen3-32B", "Jev"):
        for task, var, keys in (("roles", "full", ("role", "side", "within", "merlin")), ("percival", "asc", ("accuracy", "prob", "brier", "logloss"))):
            a, b = sel(arms[name], dataset=ds, task=task, variant=var), sel(arms["Gemini"], dataset=ds, task=task, variant=var)
            for k in keys:
                if a:
                    c = paired(a, b, k)
                    OUT["vs_gemini"][f"{ds}|{name}|{task}|{k}"] = c
                    P(f"{ds[:6]} {name:10s}-Gemini {task}|{k:9s}", fmt(c, pct=k not in ("brier", "logloss"), signed=True))

# ---------- E2 ----------
P("\n===== E2 actions-only =====")
P(json.dumps(META["e2_prereg"], ensure_ascii=False, indent=1))
import datetime
P("plan.json mtime", datetime.datetime.fromtimestamp(META["e2_plan_mtime"]), "first receipt mtime", datetime.datetime.fromtimestamp(META["e2_first_receipt_mtime"]))
full, act = ARMS["A|E2|full"], ARMS["A|E2|actions"]
hist = sel("A|Gemini|6p", task="roles")
OUT["E2"] = {}
for scope, rds in (("r1-3", (1, 2, 3)), ("all", (1, 2, 3, 4, 5)), ("r4-5", (4, 5))):
    f = [x for x in full if x["round"] in rds]
    a = [x for x in act if x["round"] in rds]
    h = [x for x in hist if x["round"] in rds]
    for k in ("role", "side", "within", "merlin"):
        for nm, (x, y) in {"full-actions": (f, a), "hist-actions": (h, a), "full-hist": (f, h)}.items():
            c = paired(x, y, k)
            OUT["E2"][f"{scope}|{k}|{nm}"] = c
            P(f"{scope:5s} {k:7s} {nm:13s}", fmt(c, signed=True))
    # pooled full arms (2 draws vs 2 draws)
    c = paired(f + h, a, "role")
    OUT["E2"][f"{scope}|role|pooledfull-actions"] = c
    P(f"{scope:5s} role    pooled(full+hist)-actions", fmt(c, signed=True))
    c = paired(f + h, a, "within"); P(f"{scope:5s} within  pooled(full+hist)-actions", fmt(c, signed=True))
    c = paired(f + h, a, "side"); P(f"{scope:5s} side    pooled(full+hist)-actions", fmt(c, signed=True))
for nm, rows in (("full", full), ("actions", act), ("full_hist", hist)):
    for k in ("role", "side", "within", "merlin"):
        OUT["by_round"][f"E2|{nm}|{k}"] = by_round(rows, k)
        P(f"E2 {nm:10s} {k:7s}", by_round(rows, k))
    for k in ("role", "side"):
        t = trend(rows, k)
        OUT["trend"][f"E2|{nm}|{k}"] = t
        P(f"E2 {nm:10s} trend {k}: {t['r1']*100:.1f}->{t['r3']*100:.1f} {fmt(t, signed=True)}")
# two action draws against each other = pure resampling noise at the game level
d1, d2 = [x for x in act if x["draw"] == 1], [x for x in act if x["draw"] == 2]
c = paired([x for x in d1 if x["round"] <= 3], [x for x in d2 if x["round"] <= 3], "role")
P("actions draw1 - draw2, r1-3 role:", fmt(c, signed=True))
OUT["E2"]["noise|actions_d1-d2|r1-3"] = c
k1 = {(x["game"], x["round"]): x for x in d1}; k2 = {(x["game"], x["round"]): x for x in d2}
same = np.mean([k1[k]["pred"] == k2[k]["pred"] for k in k1]); seat = np.mean([np.mean([k1[k]["pred"][s] == k2[k]["pred"][s] for s in k1[k]["pred"]]) for k in k1])
P(f"actions draws: identical full assignment in {same:.3f} of checkpoints; per-seat agreement {seat:.3f}")
kf = {(x["game"], x["round"]): x for x in full}; kh = {(x["game"], x["round"]): x for x in hist}
seat = np.mean([np.mean([kf[k]["pred"][s] == kh[k]["pred"][s] for s in kf[k]["pred"]]) for k in kf])
P(f"full vs full_hist per-seat agreement {seat:.3f}; abs per-checkpoint role gap {np.mean([abs(kf[k]['role']-kh[k]['role']) for k in kf]):.3f}")
OUT["E2"]["agree"] = {"actions_seat": float(np.mean([np.mean([k1[k]['pred'][s] == k2[k]['pred'][s] for s in k1[k]['pred']]) for k in k1])), "full_seat": float(seat)}

# ---------- E4 order control (Gemini ten-player) ----------
P("\n===== E4 order control =====")
oa = order_avg("A|Gemini|10p", DS10)
OUT["E4"] = {"n": len(oa)}
for k in ("bias", "gap", "accuracy", "prob", "brier", "logloss"):
    c = level(oa, k); OUT["E4"][k] = c
    P(f"order-avg {k:9s}", fmt(c, pct=k not in ("brier", "logloss"), signed=k == "bias"))
fl = [x["flip"] for x in oa if x["flip"] is not None]
P("flips", int(sum(fl)), "/", len(fl), "ties", len(oa) - len(fl))
OUT["E4"]["flips"] = [int(sum(fl)), len(fl)]
asc, desc = sel("A|Gemini|10p", task="percival", variant="asc"), sel("A|Gemini|10p", task="percival", variant="desc")
for k in ("accuracy", "logloss", "brier"):
    P(f"desc {k}", fmt(level(desc, k), pct=k == "accuracy"))
P("desc balanced", balanced(desc))
c = paired(asc, desc, "accuracy"); P("asc-desc accuracy", fmt(c, signed=True)); OUT["E4"]["asc-desc"] = c
for nm, rows, kk in (("asc", asc, ("accuracy", "prob")), ("desc", desc, ("accuracy", "prob")), ("avg", oa, ("accuracy", "prob"))):
    for k in kk:
        t = trend(rows, k); OUT["trend"][f"E4|{nm}|{k}"] = t
        P(f"E4 trend {nm} {k}: {t['r1']*100:.1f}->{t['r3']*100:.1f} {fmt(t, signed=True)}")
OUT["E4"]["scatter"] = [[round(x["pa"], 3), round(x["pd"], 3), x["round"]] for x in oa]
a_t, d_t = trend(asc, "accuracy"), trend(desc, "accuracy")
a = {x["game"]: x for x in asc if x["round"] == 1}; a3 = {x["game"]: x for x in asc if x["round"] == 3}
d = {x["game"]: x for x in desc if x["round"] == 1}; d3 = {x["game"]: x for x in desc if x["round"] == 3}
cm = sorted(set(a) & set(a3)); dd = [(a3[g]["accuracy"] - a[g]["accuracy"]) - (d3[g]["accuracy"] - d[g]["accuracy"]) for g in cm]
P("E4 trend difference asc - desc (accuracy):", f"{np.mean(dd)*100:+.1f} {boot(dd)} p={signflip(dd):.3f} n={len(cm)}")
OUT["E4"]["trend_diff"] = {"delta": float(np.mean(dd)), "ci": boot(dd), "p": signflip(dd), "n": len(cm)}

# ---------- B ----------
P("\n===== B: validity =====")
B = [k for k in ARMS if k.startswith("B|") and "smoke" not in k]
OUT["B_valid"] = {}
for arm in B:
    cells = {}
    for ds in (DS6, DS10):
        for task, var in (("roles", "full"), ("percival", "asc"), ("percival", "desc")):
            rows = sel(arm, dataset=ds, task=task, variant=var)
            cells[f"{ds[:6]}|{task}|{var}"] = [sum(r["valid"] for r in rows), len(rows), sum(r.get("finish") == "length" for r in rows)]
    OUT["B_valid"][arm] = cells
    P(arm, cells)
P("\n===== B: levels =====")
OUT["B"] = {}
def b_levels(arm, label=None):
    res = {}
    for ds in (DS6, DS10):
        n = 6 if ds == DS6 else 10
        roles = sel(arm, dataset=ds, task="roles", variant="full")
        r = {k: level(roles, k) for k in ("role", "side", "within", "merlin", "comp")}
        r["role_r1"] = level([x for x in roles if x["round"] == 1], "role")
        for var in ("asc", "desc"):
            bel = sel(arm, dataset=ds, task="percival", variant=var)
            if not bel:
                continue
            for k in ("accuracy", "prob", "brier", "logloss", "picks_first"):
                r[f"{var}_{k}"] = level(bel, k)
            r[f"{var}_ties"] = [int(sum(x["tie"] for x in bel if x["valid"])), sum(x["valid"] for x in bel)]
            r[f"{var}_distinct_p"] = len({x["p_first"] for x in bel if x["valid"]})
        oa = order_avg(arm, ds)
        if oa:
            for k in ("accuracy", "prob", "brier", "logloss", "bias", "gap"):
                r[f"oa_{k}"] = level(oa, k)
            fl = [x["flip"] for x in oa if x["flip"] is not None]
            r["oa_flips"] = [int(sum(fl)), len(fl), len(oa)]
        res[ds] = r
        P(f"-- {arm} {ds[:6]}")
        for k, v in r.items():
            if isinstance(v, dict) and "mean" in v:
                P(f"   {k:18s}", fmt(v, pct=not any(s in k for s in ("brier", "logloss")), signed="bias" in k))
            elif v is not None:
                P(f"   {k:18s}", v)
    return res
for arm in B + ["A|Gemini|10p"]:
    OUT["B"][arm] = b_levels(arm)

def oa_paired(a, b, ds, key):
    return paired(order_avg(a, ds), order_avg(b, ds), key)
P("\n===== B: paired fine-tune - base =====")
OUT["B_pairs"] = {}
PAIRS = {"MaKTO − Qwen3-8B (thinking off)": ("B|qwen3-8b-makto-nothink", "B|qwen3-8b-nothink"),
         "Poisoned − Qwen2.5-3B-Instruct": ("B|qwen2.5-3b-poisoned", "B|qwen2.5-3b-instruct"),
         "[explore] Qwen3-8B think − nothink": ("B|qwen3-8b-think", "B|qwen3-8b-nothink"),
         "[explore] Qwen3-14B − 4B (think)": ("B|qwen3-14b-think", "B|qwen3-4b-think"),
         "[explore] Qwen3-14B − 8B (think)": ("B|qwen3-14b-think", "B|qwen3-8b-think"),
         "[explore] Qwen3-8B − 4B (think)": ("B|qwen3-8b-think", "B|qwen3-4b-think")}
for nm, (a, b) in PAIRS.items():
    res = {}
    P("--", nm)
    for ds in (DS6, DS10):
        for k in ("logloss", "brier", "accuracy", "prob"):
            c = oa_paired(a, b, ds, k); res[f"{ds}|oa_{k}"] = c
            P(f"   {ds[:6]} order-avg {k:9s}", fmt(c, pct=k in ("accuracy", "prob"), signed=True), f"(a={c['a']:.3f} b={c['b']:.3f})")
        for k in ("role", "side", "within", "merlin"):
            c = paired(sel(a, dataset=ds, task="roles"), sel(b, dataset=ds, task="roles"), k); res[f"{ds}|{k}"] = c
            P(f"   {ds[:6]} roles {k:9s}", fmt(c, signed=True), f"(a={c['a']:.3f} b={c['b']:.3f})")
        c = paired(sel(a, dataset=ds, task="percival", variant="asc"), sel(b, dataset=ds, task="percival", variant="asc"), "logloss"); res[f"{ds}|asc_logloss"] = c
        P(f"   {ds[:6]} asc-only logloss", fmt(c, pct=False, signed=True))
    OUT["B_pairs"][nm] = res

# scaling: per-game slope on log2(size) over 4B, 8B, 14B (thinking on)
P("\n===== Qwen3 scaling (thinking on) =====")
SC = {4: "B|qwen3-4b-think", 8: "B|qwen3-8b-think", 14: "B|qwen3-14b-think"}
OUT["scaling"] = {}
def slope(metric_rows, key):
    per = {s: gm(rows, key) for s, rows in metric_rows.items()}
    games = sorted(set.intersection(*[set(v) for v in per.values()]))
    xs = np.log2(np.array(sorted(per)))
    sl = [float(np.polyfit(xs, [per[s][g] for s in sorted(per)], 1)[0]) for g in games]
    return {"delta": float(np.mean(sl)), "ci": boot(sl), "t": tci(sl), "p": signflip(sl), "n": len(games)}
for ds in (DS6, DS10):
    for k in ("role", "side", "within", "merlin"):
        c = slope({s: sel(a, dataset=ds, task="roles") for s, a in SC.items()}, k)
        OUT["scaling"][f"{ds}|{k}"] = c
        P(f"{ds[:6]} roles {k:8s} slope per doubling", fmt(c, signed=True))
    for k in ("logloss", "accuracy", "prob"):
        c = slope({s: order_avg(a, ds) for s, a in SC.items()}, k)
        OUT["scaling"][f"{ds}|oa_{k}"] = c
        P(f"{ds[:6]} order-avg {k:8s} slope per doubling", fmt(c, pct=k != "logloss", signed=True))

# invalid-as-chance sensitivity for the thinking runs
P("\n===== sensitivity: invalid outputs scored at chance (thinking runs) =====")
def impute(arm, ds):
    n = 6 if ds == DS6 else 10
    out = []
    for r in sel(arm, dataset=ds, task="roles"):
        out.append(r if r["valid"] else dict(r, valid=True, role=CH[n]["role"], side=CH[n]["side"], merlin=CH[n]["merlin"], within=WC[n]))
    return out
for s, a in SC.items():
    for ds in (DS6, DS10):
        P(f"{a} {ds[:6]} role valid-only {fmt(level(sel(a, dataset=ds, task='roles'), 'role'))} | invalid=chance {fmt(level(impute(a, ds), 'role'))}")
for nm in ("[explore] Qwen3-14B − 4B (think)", "[explore] Qwen3-8B think − nothink"):
    a, b = PAIRS[nm]
    for ds in (DS6, DS10):
        P(nm, ds[:6], "role invalid=chance:", fmt(paired(impute(a, ds), impute(b, ds), "role"), signed=True))

# round-1 memorisation check
P("\n===== round-1 role accuracy vs chance =====")
OUT["r1"] = {}
for arm in ["A|Gemini|6p", "A|Qwen3-32B|6p", "A|E2|full", "A|E2|actions", "A|Gemini|10p", "A|Qwen3-32B|10p"] + B:
    for ds in (DS6, DS10):
        rows = [x for x in sel(arm, dataset=ds, task="roles") if x["round"] == 1 and x.get("variant") in ("full", "actions")]
        if rows:
            c = level(rows, "role"); OUT["r1"][f"{arm}|{ds}"] = c
            P(f"{arm:42s} {ds[:6]} {fmt(c)} chance {CH[6 if ds == DS6 else 10]['role']*100:.1f}")

json.dump(OUT, open(HERE + "/stats.json", "w", encoding="utf8"), ensure_ascii=False, indent=1)
