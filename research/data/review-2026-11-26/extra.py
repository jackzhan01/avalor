import json, math, sys
from collections import defaultdict, Counter
import numpy as np
sys.argv=['x']
exec(open('stats.py',encoding='utf8').read().split("OUT = {}")[0])
R = "d:/UIUC@25fall/courses/Avalon/research"
L = {}
for l in open(R + "/benchmark/tasks/evaluator/labels.jsonl", encoding="utf8"):
    x = json.loads(l); L[x["task_id"]] = x
DS6, DS10 = "avalon-nlu-6p", "yuanzhuo22-10p-v2"
EVIL = {"morgana", "assassin", "oberon", "mordred"}
def adj(rows):
    """role/side minus the expectation under a random permutation of the response's own labels."""
    out = []
    for r in rows:
        if not r["valid"]: continue
        a = L[r["task_id"]]["roles"]; p = r["pred"]; n = len(a)
        cp, ca = Counter(p.values()), Counter(a.values())
        base_role = sum(cp[k] * ca[k] for k in cp) / n ** 2
        pe, ae = sum(v in EVIL for v in p.values()), sum(v in EVIL for v in a.values())
        base_side = (pe * ae + (n - pe) * (n - ae)) / n ** 2
        out.append(dict(r, role_base=base_role, side_base=base_side, role_skill=r["role"] - base_role, side_skill=r["side"] - base_side))
    return out
print("===== permutation-adjusted skill (role − E[role | own label multiset shuffled]) =====")
arms = ["A|Gemini|6p","A|Qwen3-32B|6p","A|E2|full","A|E2|actions","A|Gemini|10p","A|Qwen3-32B|10p"] + [k for k in ARMS if k.startswith("B|") and "smoke" not in k and "misrouted" not in k]
SK = {}
for arm in arms:
    for ds in (DS6, DS10):
        rows = adj([r for r in sel(arm, dataset=ds, task="roles") if r["variant"] in ("full","actions")])
        if not rows: continue
        c = {k: level(rows, k) for k in ("role","role_base","role_skill","side","side_base","side_skill","comp")}
        r1 = level([r for r in rows if r["round"]==1], "role_skill")
        SK[f"{arm}|{ds}"] = c | {"r1_skill": r1}
        print(f"{arm:28s} {ds[:6]} role {c['role']['mean']*100:5.1f} base {c['role_base']['mean']*100:5.1f} skill {fmt(c['role_skill'],signed=True)} | side {c['side']['mean']*100:5.1f} base {c['side_base']['mean']*100:5.1f} skill {c['side_skill']['mean']*100:+.1f} [{c['side_skill']['ci'][0]*100:+.1f},{c['side_skill']['ci'][1]*100:+.1f}] | comp {c['comp']['mean']*100:.0f}% | R1 skill {r1['mean']*100:+.1f} [{r1['ci'][0]*100:+.1f},{r1['ci'][1]*100:+.1f}]")
print("\n===== paired skill deltas =====")
PA = {"MaKTO-base": ("B|qwen3-8b-makto-nothink","B|qwen3-8b-nothink"), "Poisoned-base": ("B|qwen2.5-3b-poisoned","B|qwen2.5-3b-instruct"),
      "14B-4B": ("B|qwen3-14b-think","B|qwen3-4b-think"), "Qwen32(API)-Gemini": None}
for nm,(a,b) in [(k,v) for k,v in PA.items() if v]:
    for ds in (DS6, DS10):
        c = paired(adj(sel(a,dataset=ds,task="roles")), adj(sel(b,dataset=ds,task="roles")), "role_skill")
        print(nm, ds[:6], "role_skill", fmt(c, signed=True))
for ds, (a,b) in ((DS6,("A|Qwen3-32B|6p","A|Gemini|6p")),(DS10,("A|Qwen3-32B|10p","A|Gemini|10p"))):
    print("Qwen32-Gemini", ds[:6], "role_skill", fmt(paired(adj(sel(a,dataset=ds,task="roles",variant="full")), adj(sel(b,dataset=ds,task="roles",variant="full")), "role_skill"), signed=True))
# scaling slope on skill
SC = {4: "B|qwen3-4b-think", 8: "B|qwen3-8b-think", 14: "B|qwen3-14b-think"}
for ds in (DS6, DS10):
    per = {s: gm(adj(sel(a,dataset=ds,task="roles")), "role_skill") for s,a in SC.items()}
    games = sorted(set.intersection(*[set(v) for v in per.values()]))
    xs = np.log2(np.array(sorted(per)))
    sl = [float(np.polyfit(xs, [per[s][g] for s in sorted(per)], 1)[0]) for g in games]
    print("scaling slope role_skill", ds[:6], f"{np.mean(sl)*100:+.1f} {[round(x*100,1) for x in boot(sl)]} p={signflip(sl):.3f}")

print("\n===== per-true-role recall, ten-player =====")
for arm in ("A|Gemini|10p","A|Qwen3-32B|10p","B|qwen3-14b-think","B|qwen3-8b-nothink"):
    for rds, nm in (((1,),"R1"),((1,2,3,4,5),"all")):
        hit, tot, predc = Counter(), Counter(), Counter()
        for r in sel(arm, dataset=DS10, task="roles"):
            if not r["valid"] or r["round"] not in rds: continue
            a = L[r["task_id"]]["roles"]
            for s in a:
                tot[a[s]] += 1; hit[a[s]] += r["pred"][s]==a[s]; predc[r["pred"][s]] += 1
        print(arm, nm, {k: f"{hit[k]}/{tot[k]}={hit[k]/tot[k]:.2f}" for k in tot}, "pred counts", dict(predc))
print("\n===== per-true-role recall, six-player Gemini =====")
for rds, nm in (((1,),"R1"),((1,2,3),"R1-3"),((4,5),"R4-5")):
    hit, tot = Counter(), Counter()
    for r in sel("A|Gemini|6p", task="roles"):
        if r["round"] not in rds: continue
        a = L[r["task_id"]]["roles"]
        for s in a:
            tot[a[s]] += 1; hit[a[s]] += r["pred"][s]==a[s]
    print(nm, {k: f"{hit[k]}/{tot[k]}={hit[k]/tot[k]:.2f}" for k in tot})
# actions trend with two draws averaged
def trend2(rows, key):
    a = gm([x for x in rows if x["round"]==1], key); b = gm([x for x in rows if x["round"]==3], key)
    d = [b[g]-a[g] for g in sorted(a)]
    return f"{np.mean(list(a.values()))*100:.1f}->{np.mean(list(b.values()))*100:.1f} d={np.mean(d)*100:+.1f} {[round(x*100,1) for x in boot(d)]} p={signflip(d):.3f}"
for k in ("role","side","within"):
    print("E2 actions trend (2 draws averaged)", k, trend2(ARMS["A|E2|actions"], k), "| full", trend2(ARMS["A|E2|full"], k), "| hist", trend2(sel("A|Gemini|6p",task="roles"), k))
# Jev picks
for arm in ("A|Jev|6p","A|Jev|10p","A|Gemini|6p"):
    b = [r for r in ARMS[arm] if r["task"]=="percival" and r["variant"]=="asc"]
    print(arm, "picks first/second/tie", sum(r["p_first"]>.5 for r in b), sum(r["p_first"]<.5 for r in b), sum(r["p_first"]==.5 for r in b), "| p_first range", min(r["p_first"] for r in b), max(r["p_first"] for r in b))
# game-level always-second
b = [r for r in ARMS["A|Gemini|6p"] if r["task"]=="percival"]
print("6p merlin_first by game:", Counter(r["merlin_first"] for r in b if r["round"]==1))
b = [r for r in ARMS["A|Gemini|10p"] if r["task"]=="percival" and r["variant"]=="asc"]
print("10p merlin_first by game:", Counter(r["merlin_first"] for r in b if r["round"]==1))
# Gemini vs always-second paired (6p)
G = gm([r for r in ARMS["A|Gemini|6p"] if r["task"]=="percival"], "accuracy")
S2 = gm([dict(r, a=float(not r["merlin_first"])) for r in ARMS["A|Gemini|6p"] if r["task"]=="percival"], "a")
d = [G[g]-S2[g] for g in G]; print("Gemini − always-second (6p accuracy):", f"{np.mean(d)*100:+.1f} {[round(x*100,1) for x in boot(d)]} p={signflip(d):.3f}")
# Qwen3-32B API vs local Qwen3 (asc only)
for ds, arm in ((DS6,"A|Qwen3-32B|6p"),(DS10,"A|Qwen3-32B|10p")):
    for nm, loc in SC.items():
        c = paired(sel(arm,dataset=ds,task="roles",variant="full"), sel(loc,dataset=ds,task="roles"), "role")
        c2 = paired(sel(arm,dataset=ds,task="percival",variant="asc"), sel(loc,dataset=ds,task="percival",variant="asc"), "logloss")
        print(f"API Qwen3-32B − local {nm}B {ds[:6]} role {fmt(c,signed=True)} | asc logloss {fmt(c2,pct=False,signed=True)}")
json.dump({k: {m: v for m, v in c.items()} for k, c in SK.items()}, open("skill.json","w"), indent=1)
