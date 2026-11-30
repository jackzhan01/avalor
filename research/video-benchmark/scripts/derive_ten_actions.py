"""Derive a ten-player actions-only roles task (spectator view, player talk removed).

The published benchmark has roles/actions for the six-player set only. This adds the same
ablation for yuanzhuo22-10p-v2: the system prompt is byte-identical to roles/full, and the user
record keeps every structural line (round headers, team leader, team, votes, outcomes, Lady of
the Lake) while dropping what players said. Written as a superset of the percival-roles task
set so one --data scores everything:

  python derive_percival_roles.py   # first, -> research/data/role-tasks-percival-roles/
  python derive_ten_actions.py      # -> research/data/role-tasks-frontier/
"""
import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "research/data/role-tasks-percival-roles"
OUT = REPO / "research/data/role-tasks-frontier"
# Speech lines, and the notes that only describe speech coverage.
SPEECH = re.compile(r"^(?:\d+号|说话人未知)：|^发言：")


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf8").splitlines() if line.strip()]


def actions_only(record):
    kept = [line for line in record.split("\n") if not SPEECH.match(line)]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip("\n")
    assert not re.search(r"(?m)^\d+号：", text)
    return text


def main():
    tasks = load_jsonl(SRC / "tasks.jsonl")
    labels = {l["task_id"]: l for l in load_jsonl(SRC / "evaluator/labels.jsonl")}
    new_tasks, new_labels = [], []
    for t in tasks:
        if t["dataset"] != "yuanzhuo22-10p-v2" or t["task"] != "roles" or t["variant"] != "full":
            continue
        tid = t["task_id"].replace("/roles/full", "/roles/actions")
        record = actions_only(t["messages"][1]["content"])
        assert "车主：" in record, tid  # every checkpoint has at least one proposal
        new_tasks.append(t | {"task_id": tid, "variant": "actions",
                              "messages": [t["messages"][0], {"role": "user", "content": record}]})
        new_labels.append(labels[t["task_id"]] | {"task_id": tid})
    for path, rows in ((OUT / "tasks.jsonl", tasks + new_tasks),
                       (OUT / "evaluator/labels.jsonl", list(labels.values()) + new_labels)):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf8", newline="\n") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    digests = {rel: hashlib.sha256((OUT / rel).read_bytes()).hexdigest() for rel in ("tasks.jsonl", "evaluator/labels.jsonl")}
    (OUT / "sha256.json").write_text(json.dumps(digests, indent=2) + "\n", encoding="utf8")
    print(json.dumps({"source": len(tasks), "ten-player roles/actions": len(new_tasks)}))


if __name__ == "__main__":
    main()
