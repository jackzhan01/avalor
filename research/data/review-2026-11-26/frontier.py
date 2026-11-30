"""Side accuracy, rounds 1-3, for the API runs added on 2026-11-28 (Gemini Percival view, Gemini
ten-player actions-only, Jev on every task) next to the stored spectator-view runs.

Unit is the game; 10,000 game-level bootstrap resamples; exact sign-flip p for paired contrasts.
"""
import itertools
import json
import os
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
D = HERE + "/.."
RNG = np.random.default_rng(20261128)
EVIL = {"morgana", "assassin", "oberon", "mordred"}
P = print


def jl(path):
    return [json.loads(l) for l in open(path, encoding="utf8") if l.strip()] if os.path.exists(path) else []


T = {t["task_id"]: t for t in jl(D + "/role-tasks-frontier/tasks.jsonl")}
L = {l["task_id"]: l for l in jl(D + "/role-tasks-frontier/evaluator/labels.jsonl")}


def boot(v):
    v = np.asarray(v, float)
    m = v[RNG.integers(0, len(v), (10000, len(v)))].mean(1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def signflip(d):
    d = np.asarray(d, float)
    if len(d) > 20:
        return float("nan")
    s = np.array(list(itertools.product((1, -1), repeat=len(d))), float) @ d
    return float(min(1.0, (np.abs(s) >= abs(d.sum()) - 1e-12).mean()))


def fmt(v, signed=False, p=None):
    lo, hi = boot(v)
    s = "+" if signed else ""
    out = f"{np.mean(v)*100:{s}.1f} [{lo*100:{s}.1f}, {hi*100:{s}.1f}] n={len(v)}"
    return out + (f" p={signflip(v):.3f}" if p else "")


def parse(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def side_of_roles(tid, pred):
    truth = L[tid]["roles"]
    if not isinstance(pred, dict) or set(pred) != set(truth):
        return None
    return {s: (pred[s] in EVIL) == (truth[s] in EVIL) for s in truth}


def cells(rows):
    """rows: (task_id, {seat: side_correct}) -> {game: {round: mean accuracy over draws}}"""
    c = defaultdict(lambda: defaultdict(list))
    for tid, ok in rows:
        if ok is not None and T[tid]["round"] <= 3:
            c[T[tid]["game"]][T[tid]["round"]].append(float(np.mean(list(ok.values()))))
    return {g: {r: float(np.mean(v)) for r, v in rr.items()} for g, rr in c.items()}


def describe(name, c):
    r13 = [np.mean(list(rr.values())) for rr in c.values()]
    line = f"{name:44s} R1-3 {fmt(r13)}"
    for r in (1, 2, 3):
        v = [rr[r] for rr in c.values() if r in rr]
        line += f" | R{r} {fmt(v)}"
    d = [rr[3] - rr[1] for rr in c.values() if 1 in rr and 3 in rr]
    P(line + f" | R1->R3 {fmt(d, True, True)}")


def pair(name, a, b, f=lambda rr: np.mean(list(rr.values()))):
    d = [f(a[g]) - f(b[g]) for g in sorted(set(a) & set(b)) if f(a[g]) is not None and f(b[g]) is not None]
    P(f"   {name:50s} {fmt(d, True, True)}")


def gain(rr):
    return rr[3] - rr[1] if 1 in rr and 3 in rr else None


def sel(rows, ds, task, variant):
    return [(tid, ok) for tid, ok in rows if T[tid]["dataset"] == ds and T[tid]["task"] == task and T[tid]["variant"] == variant]


DS = {"6p": "avalon-nlu-6p", "10p": "yuanzhuo22-10p-v2"}
OUT = {}

# ---------- stored spectator-view runs (Gemini) ----------
stored = json.load(open(HERE + "/rows.json", encoding="utf8"))["arms"]


def stored_rows(arm):
    return [(x["task_id"], side_of_roles(x["task_id"], x.get("pred"))) for x in stored[arm] if x["task"] == "roles" and x["valid"]]


GEM = {("6p", "full"): cells(stored_rows("A|Gemini|6p") + stored_rows("A|E2|full")),
       ("6p", "actions"): cells(stored_rows("A|E2|actions")),
       ("10p", "full"): cells(stored_rows("A|Gemini|10p"))}

# ---------- new chat-model runs ----------
def chat_rows(path):
    return [(r["task_id"], side_of_roles(r["task_id"], parse(r["text"])) if r.get("finish_reason") == "stop" else None)
            for r in jl(path)]


gem_new = chat_rows(D + "/frontier-runs/gemini-4-hydrogen.jsonl") + chat_rows(D + "/frontier-runs/gemini-4-hydrogen.actions10.jsonl")
raw_new = jl(D + "/frontier-runs/gemini-4-hydrogen.jsonl") + jl(D + "/frontier-runs/gemini-4-hydrogen.actions10.jsonl")
P("Gemini new rows:", len(raw_new), "valid", sum(ok is not None for _, ok in gem_new),
  "cost $%.2f" % sum((r.get("usage") or {}).get("cost") or 0 for r in raw_new))
GEM[("10p", "actions")] = cells(sel(gem_new, DS["10p"], "roles", "actions"))
for k in DS:
    GEM[(k, "percival")] = cells(sel(gem_new, DS[k], "percival-roles", "asc"))

# ---------- Jev (one good/evil question per seat) ----------
def jev_rows(rule):
    rows = []
    for r in jl(D + "/frontier-runs/jev-1.14.jsonl"):
        truth = L[r["task_id"]]["roles"]
        a = r.get("answers") or {}
        try:
            pe = {s: a[f"seat_{s}"]["probabilities"]["evil"] for s in truth}
        except (KeyError, TypeError):
            rows.append((r["task_id"], None))
            continue
        if rule == "threshold":
            pred = {s: pe[s] > 0.5 for s in truth}
        else:  # the k seats with the highest P(evil), k = number of evil roles on the board
            k = sum(role in EVIL for role in truth.values())
            top = sorted(truth, key=lambda s: -pe[s])[:k]
            pred = {s: s in top for s in truth}
        rows.append((r["task_id"], {s: pred[s] == (truth[s] in EVIL) for s in truth}))
    return rows


jev_raw = jl(D + "/frontier-runs/jev-1.14.jsonl")
P("Jev rows:", len(jev_raw), "cost $%.3f" % sum((r.get("usage") or {}).get("cost") or 0 for r in jev_raw))
evil_calls = defaultdict(list)
for r in jev_raw:
    a = r.get("answers") or {}
    t = T[r["task_id"]]
    evil_calls[(t["players"], t["task"], t["variant"])].append(sum(v["probabilities"]["evil"] > 0.5 for v in a.values()))
P("Jev: mean number of seats called evil at threshold 0.5:", {str(k): round(float(np.mean(v)), 2) for k, v in evil_calls.items()})
JEV = {rule: {(k, name): cells(sel(jev_rows(rule), DS[k], task, variant))
              for k in DS for name, task, variant in (("full", "roles", "full"), ("actions", "roles", "actions"), ("percival", "percival-roles", "asc"))}
       for rule in ("threshold", "topk")}

# ---------- Percival-view adherence and local Qwen3 for within-view comparison ----------
def adherence(raw):
    out = defaultdict(lambda: [0, 0])
    for r in raw:
        t = T.get(r["task_id"])
        if not t or t["task"] != "percival-roles" or t["round"] > 3:
            continue
        pred, lab = parse(r["text"]), L[r["task_id"]]
        if not isinstance(pred, dict) or set(pred) != set(lab["roles"]):
            continue
        ok = pred[lab["percival_seat"]] == "percival" and sorted(pred[s] for s in lab["candidate_seats"]) == ["merlin", "morgana"]
        out[t["players"]][0] += ok
        out[t["players"]][1] += 1
    return {k: tuple(v) for k, v in out.items()}


QW = {}
for name in ("qwen3-32b-think", "qwen3-14b-think", "qwen3-8b-think", "qwen3-4b-think"):
    path = D + f"/role-runs/{name}.jsonl"
    raw = [r for r in jl(path) if r["task_id"] in T]
    rows = [(r["task_id"], side_of_roles(r["task_id"], parse(r["text"]))) for r in raw]
    QW[name] = {k: cells(sel(rows, DS[k], "percival-roles", "asc")) for k in DS}
    QW[name]["adherence"] = adherence(raw)

for k, base in (("6p", "random 55.6 / all-good 66.7 / Percival-view random 61.1"), ("10p", "random 52.0 / all-good 60.0 / Percival-view random 55.7")):
    P(f"\n===== {k}   {base}")
    P("-- spectator view")
    describe("Gemini full record", GEM[(k, "full")])
    describe("Gemini actions only", GEM[(k, "actions")]) if GEM.get((k, "actions")) else None
    for rule in ("topk", "threshold"):
        describe(f"Jev [{rule}] full record", JEV[rule][(k, "full")])
        describe(f"Jev [{rule}] actions only", JEV[rule][(k, "actions")])
    if GEM.get((k, "actions")):
        pair("Gemini full - actions, R1-3 level", GEM[(k, "full")], GEM[(k, "actions")])
        for r in (1, 2, 3):
            pair(f"Gemini full - actions, R{r}", GEM[(k, "full")], GEM[(k, "actions")], lambda rr, r=r: rr.get(r))
        pair("Gemini full - actions, R1->R3 gain", GEM[(k, "full")], GEM[(k, "actions")], gain)
        ga = [gain(GEM[(k, "full")][g]) for g in GEM[(k, "full")] if gain(GEM[(k, "full")][g]) is not None and g in GEM[(k, "actions")] and gain(GEM[(k, "actions")][g]) is not None]
        gb = [gain(GEM[(k, "actions")][g]) for g in GEM[(k, "full")] if gain(GEM[(k, "full")][g]) is not None and g in GEM[(k, "actions")] and gain(GEM[(k, "actions")][g]) is not None]
        if ga and np.mean(ga):
            A, B = np.array(ga), np.array(gb)
            idx = RNG.integers(0, len(A), (10000, len(A)))
            ratio = B[idx].mean(1) / A[idx].mean(1)
            P(f"   share of the gain reproduced by actions alone: {B.mean()/A.mean()*100:.0f}% [{np.percentile(ratio,2.5)*100:.0f}, {np.percentile(ratio,97.5)*100:.0f}]")
    pair("Gemini - Jev[topk], full record, R1-3 level", GEM[(k, "full")], JEV["topk"][(k, "full")])
    pair("Gemini - Jev[topk], full record, R3", GEM[(k, "full")], JEV["topk"][(k, "full")], lambda rr: rr.get(3))
    pair("Gemini - Jev[topk], full record, R1->R3 gain", GEM[(k, "full")], JEV["topk"][(k, "full")], gain)
    pair("Jev[topk] full - actions, R1-3 level", JEV["topk"][(k, "full")], JEV["topk"][(k, "actions")])
    P("-- Percival view")
    if GEM.get((k, "percival")):
        describe("Gemini", GEM[(k, "percival")])
    for name in QW:
        if QW[name][k]:
            describe(name, QW[name][k])
    describe("Jev [topk]", JEV["topk"][(k, "percival")])
    describe("Jev [threshold]", JEV["threshold"][(k, "percival")])
    for name in QW:
        if QW[name][k] and GEM.get((k, "percival")):
            pair(f"Gemini - {name}, R1-3 level", GEM[(k, "percival")], QW[name][k])
            pair(f"Gemini - {name}, R3", GEM[(k, "percival")], QW[name][k], lambda rr: rr.get(3))
            pair(f"Gemini - {name}, R1->R3 gain", GEM[(k, "percival")], QW[name][k], gain)
P("\nPercival-view adherence (answers that keep own seat percival and thumbs merlin+morgana), rounds 1-3:")
P("  Gemini", adherence(raw_new))
for name in QW:
    P(" ", name, QW[name]["adherence"])

# ---------- three frontier models, ten-player spectator view (added 2026-11-28) ----------
P("\n===== 10p spectator view, three frontier models   random 52.0 / all-good 60.0")
TRI = {"Gemini 4 Hydrogen": GEM[("10p", "full")]}
for label, name in (("GPT-6.2 Sol", "gpt-6.2-sol"), ("Claude Opus 5.5", "claude-opus-5.5")):
    raw = jl(D + f"/frontier-runs/{name}.spectator10.jsonl")
    u = [r["usage"] for r in raw]
    P(f"{label}: rows {len(raw)}, valid {sum(side_of_roles(r['task_id'], parse(r['text'])) is not None for r in raw)}, "
      f"cost ${sum(x['cost'] for x in u):.2f}, mean completion tokens {np.mean([x['completion_tokens'] for x in u]):.0f}")
    TRI[label] = cells(sel(chat_rows(D + f"/frontier-runs/{name}.spectator10.jsonl"), DS["10p"], "roles", "full"))
for label, c in TRI.items():
    describe(label, c)
for a, b in itertools.combinations(TRI, 2):
    pair(f"{a} - {b}, R1-3 level", TRI[a], TRI[b])
    for r in (1, 2, 3):
        pair(f"{a} - {b}, R{r}", TRI[a], TRI[b], lambda rr, r=r: rr.get(r))
    pair(f"{a} - {b}, R1->R3 gain", TRI[a], TRI[b], gain)
# Share of evil seats named, and of seats called evil that are evil (pooled over rounds 1-3 answers).
def evil_stats(rows_raw):
    tp = fp = fn = n = called = 0
    for tid, pred in rows_raw:
        if T[tid]["round"] > 3 or not isinstance(pred, dict):
            continue
        truth = L[tid]["roles"]
        for s in truth:
            pe, te = pred.get(s) in EVIL, truth[s] in EVIL
            tp += pe and te; fp += pe and not te; fn += te and not pe
        called += sum(pred.get(s) in EVIL for s in truth); n += 1
    return f"seats called evil per answer {called/n:.2f} (truth 4), recall {tp/(tp+fn)*100:.0f}%, precision {tp/(tp+fp)*100:.0f}%"
for label, name in (("GPT-6.2 Sol", "gpt-6.2-sol"), ("Claude Opus 5.5", "claude-opus-5.5")):
    P(f"   {label}: " + evil_stats([(r["task_id"], parse(r["text"])) for r in jl(D + f"/frontier-runs/{name}.spectator10.jsonl")]))
P("   Gemini 4 Hydrogen: " + evil_stats([(x["task_id"], x.get("pred")) for x in stored["A|Gemini|10p"] if x["task"] == "roles" and x["valid"]]))
