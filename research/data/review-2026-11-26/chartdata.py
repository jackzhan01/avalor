import json, sys
exec(open('stats.py',encoding='utf8').read().split("OUT = {}")[0])
exec(open('extra.py',encoding='utf8').read().split('print("===== permutation-adjusted')[0].split("exec(open('stats.py'")[1].split("\n",1)[1])
DS6, DS10 = "avalon-nlu-6p", "yuanzhuo22-10p-v2"
R = "d:/UIUC@25fall/courses/Avalon/research"
# teammate summary check
for d, a, b in (("qwen3-8b-makto-nothink-vs-qwen3-8b-nothink","B|qwen3-8b-makto-nothink","B|qwen3-8b-nothink"),("qwen2.5-3b-poisoned-vs-qwen2.5-3b-instruct","B|qwen2.5-3b-poisoned","B|qwen2.5-3b-instruct")):
    s = json.load(open(f"{R}/data/role-runs/scored/{d}/summary.json",encoding="utf8"))
    dl = s["compare"]["deltas"]
    for k in ("yuanzhuo22-10p-v2|roles|full|role","avalon-nlu-6p|roles|full|role","avalon-nlu-6p|percival|asc|logloss"):
        ds, task, var, key = k.split("|")
        mine = paired(sel(a,dataset=ds,task=task,variant=var), sel(b,dataset=ds,task=task,variant=var), key)
        print(d[:22], k, "theirs", round(dl[k]["delta"],4), [round(x,4) for x in dl[k]["ci95"]], "mine", round(mine["delta"],4), [round(x,4) for x in mine["ci"]])
    f = s["files"]; kk = [x for x in f if "makto" in x or "poisoned" in x][0]
    print("  their order-averaged cell:", {k: round(v["mean"],4) for k, v in f[kk]["avalon-nlu-6p|percival|order-averaged"].items() if isinstance(v, dict)})
    print("  compare keys include order-averaged?", any("order" in k for k in dl))
r = lambda x: round(x*100, 1)
r3 = lambda x: round(x, 3)
# chart 1: forest
print("\nFOREST")
PAIRS = [("MaKTO − Qwen3-8B","关思考","B|qwen3-8b-makto-nothink","B|qwen3-8b-nothink",1),("Poisoned − Qwen2.5-3B","","B|qwen2.5-3b-poisoned","B|qwen2.5-3b-instruct",1),
         ("Qwen3-8B 开思考 − 关思考","","B|qwen3-8b-think","B|qwen3-8b-nothink",0),("Qwen3-14B − 4B","开思考","B|qwen3-14b-think","B|qwen3-4b-think",0)]
rows=[]
for nm, note, a, b, pre in PAIRS:
    for ds, dn in ((DS6,"六人局"),(DS10,"十人局")):
        c = paired(sel(a,dataset=ds,task="roles"), sel(b,dataset=ds,task="roles"), "role")
        rows.append(dict(panel="role", pair=nm, ds=dn, d=r(c["delta"]), lo=r(c["ci"][0]), hi=r(c["ci"][1]), p=round(c["p"],3), n=c["n"], pre=int(pre and ds==DS10)))
        c = paired(order_avg(a,ds), order_avg(b,ds), "logloss")
        rows.append(dict(panel="ll", pair=nm, ds=dn, d=r3(c["delta"]), lo=r3(c["ci"][0]), hi=r3(c["ci"][1]), p=round(c["p"],3), n=c["n"], pre=int(pre and ds==DS6)))
print(json.dumps(rows, ensure_ascii=False))
# chart 2: levels
print("\nLEVELS")
M = [("Gemini 4 Hydrogen","API","A|Gemini|6p","A|Gemini|10p"),("Qwen3-32B","API","A|Qwen3-32B|6p","A|Qwen3-32B|10p"),("Jev 1.14","API","A|Jev|6p","A|Jev|10p"),
     ("Qwen3-14B","本地·开思考","B|qwen3-14b-think",None),("Qwen3-8B","本地·开思考","B|qwen3-8b-think",None),("Qwen3-4B","本地·开思考","B|qwen3-4b-think",None),
     ("Qwen3-8B","本地·关思考","B|qwen3-8b-nothink",None),("Qwen3-8B MaKTO","本地·关思考","B|qwen3-8b-makto-nothink",None),
     ("Qwen2.5-3B-Instruct","本地","B|qwen2.5-3b-instruct",None),("Qwen2.5-3B Poisoned","本地","B|qwen2.5-3b-poisoned",None)]
rows=[]
for i,(nm, grp, a6, a10) in enumerate(M):
    for ds, dn, arm in ((DS6,"六人局",a6),(DS10,"十人局",a10 or a6)):
        rr = adj([x for x in sel(arm,dataset=ds,task="roles") if x["variant"]=="full"])
        if rr:
            c = level(rr,"role_skill"); raw = level(rr,"role")
            rows.append(dict(panel="skill", m=nm, g=grp, ds=dn, v=r(c["mean"]), lo=r(c["ci"][0]), hi=r(c["ci"][1]), raw=r(raw["mean"]), n=c["n"], asc=0))
        oa = order_avg(arm, ds)
        if oa:
            c = level(oa,"logloss"); asc=0
        else:
            c = level(sel(arm,dataset=ds,task="percival",variant="asc"),"logloss"); asc=1
        rows.append(dict(panel="ll", m=nm, g=grp, ds=dn, v=r3(c["mean"]), lo=r3(c["ci"][0]), hi=r3(c["ci"][1]), raw=0, n=c["n"], asc=asc))
print(json.dumps(rows, ensure_ascii=False))
# chart 3: E2 by round
print("\nE2")
rows=[]
for nm, lab, rws in (("full","完整输入（新抽 1 次）",ARMS["A|E2|full"]),("hist","完整输入（历史 1 次）",sel("A|Gemini|6p",task="roles")),("actions","只给行动（2 次平均）",ARMS["A|E2|actions"])):
    for rd in range(1,6):
        g = gm([x for x in rws if x["round"]==rd],"role"); v=list(g.values())
        rows.append(dict(arm=nm, label=lab, round=rd, role=r(np.mean(v)), n=len(v)))
print(json.dumps(rows, ensure_ascii=False))
# chart 4: scatter
print("\nSCATTER")
rows=[]
for nm, arm in (("Gemini 4 Hydrogen","A|Gemini|10p"),("Qwen3-8B（本地·关思考）","B|qwen3-8b-nothink")):
    for x in order_avg(arm, DS10):
        rows.append(dict(m=nm, a=round(x["pa"]*100), d=round(x["pd"]*100)))
print(json.dumps(rows, ensure_ascii=False, separators=(",",":")))
for nm, arm in (("Gemini","A|Gemini|10p"),("8B","B|qwen3-8b-nothink")):
    oa = order_avg(arm, DS10); fl=[x["flip"] for x in oa if x["flip"] is not None]
    print(nm, "flips", sum(fl), len(fl), "of", len(oa), "corr", np.corrcoef([x["pa"] for x in oa],[x["pd"] for x in oa])[0,1])
