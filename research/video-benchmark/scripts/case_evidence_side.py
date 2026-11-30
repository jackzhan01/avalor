"""Case analysis for the spectator roles task: which new records moved the side judgement?

Same method as nlu_case_evidence.py (blind post-hoc citation, then matched deletion with a
placebo), rebuilt on the published task file so it covers both datasets and scores sides.

For a case (game, round k) the model's archived answers at k-1 and k are shown next to the
numbered record, and it names one to three NEW lines most relevant to the change. Then the
round-k task is re-asked three times each with (a) the full record, (b) the cited lines
removed, (c) the same number of other new lines removed, matched on speaker and length.
If the cited lines carried the change, (b) should lose seats that (c) keeps.

  python case_evidence_side.py run     # resumable; receipts under research/data/frontier-runs/case-evidence-side-v1/
  python case_evidence_side.py score
"""
import concurrent.futures
import copy
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "research/data"
TASKS = DATA / "role-tasks-frontier/tasks.jsonl"
LABELS = DATA / "role-tasks-frontier/evaluator/labels.jsonl"
ROOT = DATA / "frontier-runs/case-evidence-side-v1"
ARCHIVE = {"nlu6": DATA / "avalon-nlu/experiments/gemini-4-hydrogen-rounds-v1/scores.json",
           "yz10": DATA / "video-benchmark/experiments/ten-rounds-v2/scores.json"}
URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "google/gemini-4-hydrogen"
EVIL = {"morgana", "assassin", "oberon", "mordred"}
DRAWS = 3
# (dataset prefix, game, round k). Six-player: five steps where the full record gained seats and
# actions-only did not, plus mep2bM where actions-only gained the same (a contrast case).
CASES = [("nlu6", "YerEdO", 3), ("nlu6", "1aKReQ", 3), ("nlu6", "9avmeG", 2), ("nlu6", "xbojag", 2),
         ("nlu6", "DdwRb1", 3), ("nlu6", "mep2bM", 2),
         ("yz10", "BV1pYtc6mEcd", 3), ("yz10", "BV1ypYT6jEyy", 3), ("yz10", "BV1MfxT6TEJS", 2)]
CITE = ("Audit two archived forecasts from consecutive quest checkpoints of one Avalon game. These are model "
        "predictions, not verified roles. Using the numbered public record below, select one to three specific NEW "
        "record IDs most relevant to the change between the forecasts. Give a brief public-evidence justification "
        "and an alternative reading{lang}. Avoid treating a public claim as fact. No access to ground truth.")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf8").splitlines() if line.strip()]


def speaker(line):
    m = re.match(r"^\[Record[^\]]*\] ([^:]+):", line) or re.match(r"^(\d+号|说话人未知)：", line)
    return m[1] if m else "system"


def body_for(task, content=None, system=None, schema=None):
    return {"model": MODEL,
            "messages": [{"role": "system", "content": system or task["messages"][0]["content"]},
                         {"role": "user", "content": task["messages"][1]["content"] if content is None else content}],
            "temperature": 1.0, "max_tokens": 32768, "reasoning": {"effort": "medium", "exclude": True},
            "response_format": {"type": "json_schema", "json_schema": {"name": "prediction", "strict": True,
                                                                        "schema": schema or task["json_schema"]}},
            "provider": {"only": ["google-ai-studio"], "allow_fallbacks": False, "require_parameters": True},
            "service_tier": "default"}


def ask(path, body, key):
    if path.exists():
        saved = read(path)
        assert saved["request"] == body, path
        return saved["prediction"]
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=900) as response:
                raw = json.load(response)
            choice = raw["choices"][0]
            if choice["finish_reason"] != "stop":
                raise ValueError("unfinished: " + str(choice["finish_reason"]))
            prediction = json.loads(choice["message"]["content"])
            break
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 4:
                raise RuntimeError(exc.read().decode(errors="replace").replace(key, "[redacted]")[:300])
            time.sleep(8 * 2 ** attempt)
        except (OSError, ValueError, KeyError):
            if attempt == 4:
                raise
            time.sleep(8 * 2 ** attempt)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"request": body, "prediction": prediction, "receipt": raw}, ensure_ascii=False, indent=1),
                    encoding="utf8")
    print(path.relative_to(ROOT), flush=True)
    return prediction


def materials(tasks, archive, prefix, game, k):
    here = tasks[f"{prefix}/{game}/q{k}/roles/full"]
    before = tasks[f"{prefix}/{game}/q{k - 1}/roles/full"]
    text, old = here["messages"][1]["content"], before["messages"][1]["content"]
    assert text.startswith(old), (game, k)
    lines = text.split("\n")
    first_new = len(old.split("\n"))
    ids = {i + 1: line for i, line in enumerate(lines) if line.strip()}  # 1-based over all lines, blanks unnumbered
    new = {i: line for i, line in ids.items() if i > first_new}
    previous = next(r["predicted"] for r in archive if (r["game"], r["round"], r["task"]) == (game, k - 1, "roles"))
    current = next(r["predicted"] for r in archive if (r["game"], r["round"], r["task"]) == (game, k, "roles"))

    def without(hidden):
        return "\n".join(line for i, line in enumerate(lines) if i + 1 not in hidden)

    return here, ids, new, previous, current, without


def run():
    key = os.environ["OPENROUTER_API_KEY"]
    tasks = {t["task_id"]: t for t in load_jsonl(TASKS)}
    archive = {p: read(path) for p, path in ARCHIVE.items()}

    def one(case):
        prefix, game, k = case
        folder = ROOT / f"{game}-q{k}"
        here, ids, new, previous, current, without = materials(tasks, archive[prefix], prefix, game, k)
        zh = here["language"] == "zh"
        schema = {"type": "object", "additionalProperties": False, "properties": {
            "ids": {"type": "array", "items": {"type": "integer", "enum": sorted(new)}, "minItems": 1, "maxItems": 3},
            "justification": {"type": "string"}, "alternative": {"type": "string"}},
            "required": ["ids", "justification", "alternative"]}
        numbered = "\n".join(f"[ID {i}{' NEW' if i in new else ''}] {line}" for i, line in ids.items())
        cite = body_for(here, system=CITE.format(lang=" in Chinese" if zh else " in English"), schema=schema,
                        content=numbered + f"\nPrevious forecast: {json.dumps(previous)}\nCurrent forecast: "
                                           f"{json.dumps(current)}\nCurrent quest: {k}.")
        cited = set(ask(folder / "citation.json", cite, key)["ids"])
        assert cited and cited <= new.keys()
        placebo = set()
        for i in sorted(cited):  # same speaker where possible, then closest length
            other = min(new.keys() - cited - placebo,
                        key=lambda j: (speaker(new[j]) != speaker(new[i]), abs(len(new[j]) - len(new[i])), j))
            placebo.add(other)
        (folder / "design.json").write_text(json.dumps({
            "task_id": here["task_id"], "previous": previous, "current": current,
            "cited": {i: new[i] for i in sorted(cited)}, "placebo": {i: new[i] for i in sorted(placebo)}},
            ensure_ascii=False, indent=1), encoding="utf8")
        for draw in range(1, DRAWS + 1):
            for arm, hidden in (("full", set()), ("without_cited", cited), ("placebo", placebo)):
                body = body_for(here, content=without(hidden))
                if arm == "full":
                    assert body["messages"] == here["messages"]
                ask(folder / f"{arm}-{draw}.json", copy.deepcopy(body), key)

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(one, CASES))


def score():
    labels = {l["task_id"]: l["roles"] for l in load_jsonl(LABELS)}
    report, cost, calls = {}, 0.0, 0
    for prefix, game, k in CASES:
        folder = ROOT / f"{game}-q{k}"
        design = read(folder / "design.json")
        truth = labels[design["task_id"]]
        seats = list(truth)

        def right(pred):
            return sum((pred.get(s) in EVIL) == (truth[s] in EVIL) for s in seats)

        arms = {}
        for path in sorted(folder.glob("*.json")):
            if path.name == "design.json":
                continue
            trial = read(path)
            calls += 1
            cost += trial["receipt"]["usage"].get("cost") or 0
            if path.name != "citation.json":
                arms.setdefault(path.stem.rsplit("-", 1)[0], []).append(right(trial["prediction"]))
        citation = read(folder / "citation.json")["prediction"]
        report[f"{game}-q{k}"] = {"seats": len(seats), "archived_side_correct": [right(design["previous"]), right(design["current"])],
                                  "cited": design["cited"], "placebo": design["placebo"],
                                  "justification": citation["justification"], "alternative": citation["alternative"],
                                  "side_correct": arms, "true_roles": truth,
                                  "previous": design["previous"], "current": design["current"]}
    out = {"model": MODEL, "draws": DRAWS, "requests": calls, "cost_usd": round(cost, 4), "cases": report}
    (ROOT / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf8")
    for name, case in report.items():
        print(name, case["archived_side_correct"], case["side_correct"], "cited", list(case["cited"]))
    print("requests", calls, "cost", round(cost, 3))


if __name__ == "__main__":
    {"run": run, "score": score}[sys.argv[1]]()
