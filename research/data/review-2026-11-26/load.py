"""Independent re-scoring of every arm from raw receipts against benchmark labels.

Produces rows.json: {arm: [row,...]} with one schema for API (A) and local (B) runs.
Also prints every disagreement with the stored scores.json files and with the benchmark prompts.
"""
import json, math, os, re, sys, glob
from collections import Counter, defaultdict

R = "d:/UIUC@25fall/courses/Avalon/research"
D = R + "/data"
OUT = os.path.dirname(os.path.abspath(__file__))
EVIL = {"morgana", "assassin", "oberon", "mordred"}


def rj(p):
    with open(p, encoding="utf8") as f:
        return json.load(f)


def rjl(p):
    with open(p, encoding="utf8") as f:
        return [json.loads(l) for l in f if l.strip()]


T = {t["task_id"]: t for t in rjl(R + "/benchmark/tasks/tasks.jsonl")}
L = {l["task_id"]: l for l in rjl(R + "/benchmark/tasks/evaluator/labels.jsonl")}
PFX = {"avalon-nlu-6p": "nlu6", "yuanzhuo22-10p-v2": "yz10"}
GAMES = {ds: sorted({t["game"] for t in T.values() if t["dataset"] == ds}) for ds in PFX}
ROUNDS = {ds: sorted({(t["game"], t["round"]) for t in T.values() if t["dataset"] == ds}) for ds in PFX}


def parse(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    try:
        v = json.loads(text)
        return v if isinstance(v, dict) else None
    except ValueError:
        pass
    depth, start, last = 0, None, None
    for i, ch in enumerate(text):
        if ch == "{":
            depth, start = depth + 1, i if depth == 0 else start
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0:
                last = text[start:i + 1]
    try:
        v = json.loads(last) if last else None
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def score(task_id, value, p_first=None):
    t, lab = T[task_id], L[task_id]
    base = {"task_id": task_id, "dataset": t["dataset"], "task": t["task"], "variant": t["variant"],
            "game": t["game"], "round": t["round"], "valid": False}
    if t["task"] == "roles":
        if value is None:
            return base
        seats = list(lab["roles"])
        allowed = set(t["json_schema"]["properties"][seats[0]]["enum"])
        if set(value) != set(seats) or any(value[s] not in allowed for s in seats):
            return base
        a = lab["roles"]
        role = [value[s] == a[s] for s in seats]
        side = [(value[s] in EVIL) == (a[s] in EVIL) for s in seats]
        mer = [s for s in seats if value[s] == "merlin"]
        return base | {"valid": True, "role": sum(role) / len(seats), "side": sum(side) / len(seats),
                       "exact": float(all(role)), "within": sum(r for r, s in zip(role, side) if s) / max(1, sum(side)),
                       "side_ok": sum(side), "role_ok": sum(role),
                       "merlin": float(len(mer) == 1 and a[mer[0]] == "merlin"),
                       "merlin_any": float(any(a[s] == "merlin" for s in mer)), "n_merlin": len(mer),
                       "comp": float(sorted(value.values()) == sorted(a.values())), "pred": value}
    if p_first is None:
        if value is None:
            return base
        f = value.get("first_percent")
        if not isinstance(f, int) or isinstance(f, bool) or not 0 <= f <= 100:
            return base
        p_first = f / 100
    mf = lab["first_listed_is_merlin"]
    prob = p_first if mf else 1 - p_first
    return base | {"valid": True, "p_first": p_first, "merlin_first": mf, "prob": prob,
                   "accuracy": 0.5 if abs(prob - 0.5) < 1e-12 else float(prob > 0.5), "brier": (1 - prob) ** 2,
                   "logloss": -math.log(min(max(prob, 0.01), 0.99)), "tie": float(abs(prob - 0.5) < 1e-12),
                   "picks_first": 0.5 if abs(p_first - 0.5) < 1e-12 else float(p_first > 0.5)}


def text_of(receipt):
    """Model text from any of the receipt shapes used across the API runs."""
    for key in ("answer", "openrouter"):
        a = receipt.get(key)
        if isinstance(a, dict) and a.get("choices"):
            return a["choices"][0]["message"].get("content") or ""
    resp = receipt.get("response")
    if isinstance(resp, dict) and resp.get("candidates"):
        parts = resp["candidates"][0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
    return None


def strings(x, out):
    if isinstance(x, str):
        out.add(x)
    elif isinstance(x, dict):
        for v in x.values():
            strings(v, out)
    elif isinstance(x, list):
        for v in x:
            strings(v, out)
    return out


def body_matches(body, task_id):
    """True when the benchmark system and user strings both appear verbatim in the sent body."""
    s = strings(body, set())
    m = T[task_id]["messages"]
    joined = m[0]["content"] + "\n" + m[1]["content"]
    return (m[0]["content"] in s and m[1]["content"] in s) or joined in s or any(
        m[0]["content"] in x and m[1]["content"] in x for x in s)


problems = []
ARMS = {}
META = {}


def check(old_rows, new_rows, name, keymap):
    """Compare my re-scored rows to the stored scores.json rows on the listed keys."""
    idx = {(r["game"], r["round"], r.get("_tag")): r for r in new_rows}
    bad = 0
    for o in old_rows:
        k = keymap(o)
        if k is None:
            continue
        n = idx.get(k)
        if n is None:
            bad += 1
            problems.append(f"{name}: stored row {k} has no receipt")
            continue
        for key in ("role", "side", "exact", "prob", "accuracy", "brier", "within", "merlin"):
            if key in o and o[key] is not None and key in n and abs(float(o[key]) - float(n[key])) > 1e-9:
                bad += 1
                problems.append(f"{name}: {k} {key} stored={o[key]} rescored={n[key]}")
        if not o.get("valid") or not n.get("valid"):
            if bool(o.get("valid")) != bool(n.get("valid")):
                bad += 1
                problems.append(f"{name}: {k} valid stored={o.get('valid')} rescored={n.get('valid')}")
    print(f"[check] {name}: {len(old_rows)} stored rows vs {len(new_rows)} rescored, {bad} disagreements")


# ---------------- A: Gemini six-player, per round (E1) ----------------
E = D + "/avalon-nlu/experiments/gemini-4-hydrogen-rounds-v1"
req = rj(E + "/requests.json")
stored = rj(E + "/scores.json")
rows, n_body, n_body_ok, reused = [], 0, 0, 0
transport = {(r["game"], r["round"], r["task"]): r.get("transport") for r in stored}
for g, rd in ROUNDS["avalon-nlu-6p"]:
    for task, tid in (("roles", f"nlu6/{g}/q{rd}/roles/full"), ("percival", f"nlu6/{g}/q{rd}/percival/asc")):
        p = f"{E}/{g}/q{rd}/{task}.json"
        src = "rounds"
        if not os.path.exists(p):
            p = D + f"/avalon-nlu/experiments/gemini-4-hydrogen-full-v1-medium/{g}/result.json"
            src = "full-game-baseline"
            reused += 1
        rc = rj(p)
        txt = text_of(rc)
        if txt is None:  # full-game baseline keeps another shape
            txt = json.dumps(rc.get("parsed") or rc.get("prediction") or rc.get("roles") or {}) if not rc.get("text") else rc["text"]
        row = score(tid, parse(txt)) | {"_tag": task, "src": src, "transport": transport.get((g, rd, task))}
        rows.append(row)
        key = f"{g}\\q{rd}\\{task}.json"
        if key in req["inputs"]:
            n_body += 1
            n_body_ok += body_matches(req["inputs"][key]["body"], tid)
        elif src == "full-game-baseline":
            rq = D + f"/avalon-nlu/experiments/gemini-4-hydrogen-full-v1-medium/{g}/request.json"
            if os.path.exists(rq):
                n_body += 1
                ok = body_matches(rj(rq), tid)
                n_body_ok += ok
                if not ok:
                    problems.append(f"gemini6: reused final-round roles prompt for {g} q{rd} differs from benchmark roles/full")
check([r for r in stored if r["task"] != "recent"], rows, "gemini6", lambda o: (o["game"], o["round"], o["task"]))
print(f"[prompt] gemini6: {n_body_ok}/{n_body} sent bodies contain the benchmark prompt verbatim; reused final-round roles={reused}")
ARMS["A|Gemini|6p"] = rows
META["gemini6_transport"] = Counter((r["_tag"], r["transport"], r["src"]) for r in rows)


# ---------------- A: Qwen / Jev six-player and ten-player v1 (v1 ten-player is discarded) -------------
def openrouter_arm(folder, version, tasks, name, ds):
    base = D + f"/video-benchmark/experiments/{folder}-{version}"
    stored = [r for r in rj(base + "/scores.json") if r["task"] != "recent"]
    plan = rj(base + "/plan.json") if os.path.exists(base + "/plan.json") else []
    plan = plan if isinstance(plan, list) else plan.get("jobs", [])
    bodies = {(j["game"], j["round"], j["task"]): j.get("body") or j.get("request") for j in plan}
    rows, nb, nbok, cost = [], 0, 0, 0.0
    for g, rd in ROUNDS[ds]:
        for task in tasks:
            p = f"{base}/{g}/q{rd}/{task}.json"
            if not os.path.exists(p):
                problems.append(f"{name}: missing receipt {g} q{rd} {task}")
                continue
            rc = rj(p)
            variant = {"roles": "roles/full", "percival": "percival/asc", "percival_desc": "percival/desc"}[task]
            tid = f"{PFX[ds]}/{g}/q{rd}/{variant}"
            a = rc.get("answer", {})
            cost += (a.get("usage") or {}).get("cost") or 0
            if "answers" in a:  # Jev decisions API: candidate_a is the first listed seat
                pr = a["answers"]["merlin"]["probabilities"]
                row = score(tid, None, p_first=pr["candidate_a"])
            else:
                row = score(tid, parse(text_of(rc)))
                row["finish"] = a["choices"][0].get("finish_reason")
                row["reasoning_tokens"] = ((a.get("usage") or {}).get("completion_tokens_details") or {}).get("reasoning_tokens")
                row["provider"] = a.get("provider")
            rows.append(row | {"_tag": task})
            b = bodies.get((g, rd, task))
            if b is not None:
                nb += 1
                ok = body_matches(b, tid)
                nbok += ok
    check([r for r in stored if r["game"] in GAMES[ds]], rows, name, lambda o: (o["game"], o["round"], o["task"]))
    print(f"[prompt] {name}: {nbok}/{nb} planned bodies contain the benchmark prompt verbatim; cost ${cost:.4f}")
    META[name + "_cost"] = cost
    return rows


ARMS["A|Qwen3-32B|6p"] = openrouter_arm("qwen-rounds", "v1", ("roles", "percival"), "qwen6", "avalon-nlu-6p")
ARMS["A|Jev|6p"] = openrouter_arm("jev-rounds", "v1", ("percival",), "jev6", "avalon-nlu-6p")
ARMS["A|Gemini|10p"] = openrouter_arm("ten-rounds", "v2", ("roles", "percival", "percival_desc"), "gemini10", "yuanzhuo22-10p-v2")
ARMS["A|Qwen3-32B|10p"] = openrouter_arm("qwen-rounds", "v2", ("roles", "percival"), "qwen10", "yuanzhuo22-10p-v2")
ARMS["A|Jev|10p"] = openrouter_arm("jev-rounds", "v2", ("percival",), "jev10", "yuanzhuo22-10p-v2")

# ---------------- A: E2 actions-only -------------
E2 = D + "/avalon-nlu/experiments/gemini-hydrogen-actions-only-v1"
plan = rj(E2 + "/plan.json")
META["e2_prereg"] = plan["preregistration"]
META["e2_plan_mtime"] = os.path.getmtime(E2 + "/plan.json")
stored = rj(E2 + "/scores.json")
rows, nb, nbok, cost, first_receipt = [], 0, 0, 0.0, None
for j in plan["jobs"]:
    g, rd, arm, draw = j["game"], j["round"], j["arm"], j["draw"]
    tid = f"nlu6/{g}/q{rd}/roles/{arm}"
    nb += 1
    nbok += body_matches(j["request"], tid)
    p = f"{E2}/{arm}/{g}/q{rd}/draw{draw}.json"
    rc = rj(p)
    mt = os.path.getmtime(p)
    first_receipt = mt if first_receipt is None else min(first_receipt, mt)
    cost += ((rc.get("openrouter") or {}).get("usage") or {}).get("cost") or 0
    rows.append(score(tid, parse(text_of(rc))) | {"_tag": (arm, draw), "arm": arm, "draw": draw})
META["e2_first_receipt_mtime"] = first_receipt
check([r for r in stored if r["arm"] != "full_hist"], rows, "e2", lambda o: (o["game"], o["round"], (o["arm"], o["draw"])))
print(f"[prompt] e2: {nbok}/{nb} planned bodies contain the benchmark prompt verbatim; cost ${cost:.4f}")
ARMS["A|E2|full"] = [r for r in rows if r["arm"] == "full"]
ARMS["A|E2|actions"] = [r for r in rows if r["arm"] == "actions"]
hist = {(r["game"], r["round"]): r for r in ARMS["A|Gemini|6p"] if r["task"] == "roles"}
for o in stored:
    if o["arm"] == "full_hist":
        h = hist[(o["game"], o["round"])]
        if abs(o["role"] - h["role"]) > 1e-9:
            problems.append(f"e2: full_hist {o['game']} q{o['round']} role differs from E1 receipt")

# ---------------- B: local vLLM runs -------------
for p in sorted(glob.glob(D + "/role-runs/*.jsonl")) + sorted(glob.glob(D + "/role-runs/invalid/*.jsonl")):
    name = os.path.basename(p)[:-6]
    rows = []
    for x in rjl(p):
        if x["task_id"] not in T:  # percival-roles rows live in a derived task set, scored separately
            continue
        row = score(x["task_id"], parse(x.get("text"))) | {"sample": x.get("sample", 1), "finish": x.get("finish_reason"),
                                                           "empty": not (x.get("text") or "").strip(),
                                                           "ctok": (x.get("usage") or {}).get("completion_tokens")}
        rows.append(row)
    ARMS["B|" + name] = rows
    sp = D + f"/role-runs/scored/all/{name}.scores.jsonl"
    if os.path.exists(sp):
        old = {o["task_id"]: o for o in rjl(sp)}
        bad = 0
        for r in rows:
            o = old.get(r["task_id"])
            if o is None or bool(o["valid"]) != bool(r["valid"]):
                bad += 1
                continue
            for key in ("role", "side", "within", "merlin", "prob", "brier", "logloss", "accuracy"):
                if key in o and abs(o[key] - r[key]) > 1e-9:
                    bad += 1
        print(f"[check] B {name}: {len(rows)} rows, {bad} disagreements with teammate's scores.jsonl")
        if bad:
            problems.append(f"B {name}: {bad} disagreements with stored scores")

print("\nPROBLEMS:", len(problems))
for p in problems[:60]:
    print("  -", p)
print({k: len(v) for k, v in ARMS.items()})
print("transport mix gemini6:", dict(META["gemini6_transport"]))
META["gemini6_transport"] = {str(k): v for k, v in META["gemini6_transport"].items()}
for rows in ARMS.values():
    for r in rows:
        r.pop("_tag", None)
with open(OUT + "/rows.json", "w", encoding="utf8") as f:
    json.dump({"arms": ARMS, "meta": META, "problems": problems}, f, ensure_ascii=False)
