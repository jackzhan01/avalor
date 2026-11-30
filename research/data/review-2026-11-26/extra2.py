import json, re, sys
from collections import Counter, defaultdict
import numpy as np
exec(open('stats.py',encoding='utf8').read().split("OUT = {}")[0])
R = "d:/UIUC@25fall/courses/Avalon/research"
L = {}; T = {}
for l in open(R + "/benchmark/tasks/evaluator/labels.jsonl", encoding="utf8"):
    x = json.loads(l); L[x["task_id"]] = x
for l in open(R + "/benchmark/tasks/tasks.jsonl", encoding="utf8"):
    x = json.loads(l); T[x["task_id"]] = x
DS6, DS10 = "avalon-nlu-6p", "yuanzhuo22-10p-v2"
def conf(arm, ds, rds=(1,2,3,4,5)):
    c = defaultdict(Counter)
    for r in sel(arm, dataset=ds, task="roles"):
        if r["valid"] and r["round"] in rds and r["variant"]=="full":
            a = L[r["task_id"]]["roles"]
            for s in a: c[a[s]][r["pred"][s]] += 1
    return c
for arm, ds in (("A|Gemini|10p",DS10),("A|Qwen3-32B|10p",DS10),("B|qwen3-14b-think",DS10),("A|Gemini|6p",DS6),("A|E2|full",DS6)):
    c = conf(arm, ds)
    print(arm, "true merlin ->", dict(c["merlin"]), "| true morgana ->", dict(c["morgana"]), "| true percival ->", dict(c["percival"]))
# game-level: P(seat labelled merlin is actually morgana) vs is merlin, Gemini 10p
def mm(arm, ds):
    rows = []
    for r in sel(arm, dataset=ds, task="roles"):
        if r["valid"] and r["variant"]=="full":
            a = L[r["task_id"]]["roles"]
            picks = [s for s in a if r["pred"][s]=="merlin"]
            if len(picks)==1:
                rows.append(dict(r, lab_morgana=float(a[picks[0]]=="morgana"), lab_merlin=float(a[picks[0]]=="merlin"), lab_evil=float(a[picks[0]] in ("morgana","assassin","mordred","oberon")), diff=float(a[picks[0]]=="morgana")-float(a[picks[0]]=="merlin")))
    return rows
for arm, ds in (("A|Gemini|10p",DS10),("A|Qwen3-32B|10p",DS10),("A|Gemini|6p",DS6)):
    rows = mm(arm, ds)
    print(arm, "seat labelled Merlin is: merlin", fmt(level(rows,"lab_merlin")), "| morgana", fmt(level(rows,"lab_morgana")), "| evil", fmt(level(rows,"lab_evil")), "| morgana−merlin", fmt(level(rows,"diff"),signed=True))
# Jev prompt vs benchmark
P = json.load(open(R+"/data/video-benchmark/experiments/jev-rounds-v2/plan.json",encoding="utf8"))
j = P[0]; tid = f"yz10/{j['game']}/q{j['round']}/percival/asc"
m = T[tid]["messages"]; st = j["body"]["state"]
print("jev state len", len(st), "bench sys+user", len(m[0]["content"]), len(m[1]["content"]), "user in state:", m[1]["content"] in st, "| questions:", json.dumps(j["body"]["questions"], ensure_ascii=False)[:500])
import difflib
print("state head:", st[:200]); print("bench sys :", m[0]["content"][:200])
# leak grep in ten-player user texts
pat = re.compile(r"[（(\[【](梅林|派西|派西维尔|莫甘娜|莫德雷德|刺客|奥伯伦|忠臣|好人|坏人)[)）\]】]")
hits = Counter(); spk = Counter()
for t in T.values():
    if t["dataset"]==DS10 and t["task"]=="roles":
        u = t["messages"][1]["content"]
        for mo in pat.finditer(u): hits[mo.group(0)] += 1
        for line in u.split("\n"):
            mo = re.match(r"^([^：:]{1,12})[：:]", line)
            if mo: spk[re.sub(r"\d+","N",mo.group(1))] += 1
print("bracketed role tags in ten-player prompts:", dict(hits))
print("speaker label shapes:", spk.most_common(15))
# multiple comparisons: count intervals reported in A (rough: from stats.json)
S = json.load(open("stats.json",encoding="utf8"))
print("paired contrasts computed: vs_gemini", len(S["vs_gemini"]), "E2", len(S["E2"]), "trend", len(S["trend"]))
V = json.load(open(R+"/data/video-benchmark/experiments/ten-v2-summary.json",encoding="utf8"))
for mdl, c in V["v1_vs_v2"].items():
    print("v1->v2", mdl, {k: (round(v["delta"],3), [round(x,3) for x in v["ci95"]], v["sign_flip_p"], v["games"]) for k, v in c.items()})
