#!/usr/bin/env python3
"""Blind grader: scores each run from its answer and the task truth. It reads runs.jsonl and tasks.json
only; the arm map is not opened here. Writes graded.jsonl (rid, task, correct, f1, parse).

Rule (see README.md): sets are correct when F1 == 1.0 (truth size <= 6) or F1 >= 0.9 (larger); a single
string is correct when equal after trimming. The answer is the JSON object after the last `ANSWER:`.
"""
import json, re, sys

def parse_answer(text):
    i = text.rfind("ANSWER:")
    if i < 0:
        return None
    s = text[i + 7:].strip()
    s = re.sub(r"^```(?:json)?", "", s).strip()
    s = re.sub(r"```.*$", "", s, flags=re.S).strip()
    try:
        obj = json.loads(s.splitlines()[0] if s.startswith("{") and "\n" in s and s.splitlines()[0].endswith("}") else s)
    except ValueError:
        m = re.search(r"\{.*\}", s, flags=re.S)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
        except ValueError:
            return None
    return obj.get("answer") if isinstance(obj, dict) else None

def norm(x):
    return str(x).strip().strip("`").lstrip("./")

def grade(task, ans):
    if ans is None:
        return False, 0.0
    if task["match"] == "exact_string":
        a = ans if isinstance(ans, str) else (ans[0] if isinstance(ans, list) and len(ans) == 1 else None)
        ok = a is not None and norm(a) == norm(task["truth"])
        return ok, 1.0 if ok else 0.0
    got = {norm(x) for x in (ans if isinstance(ans, list) else [ans])}
    want = {norm(x) for x in task["truth"]}
    tp = len(got & want)
    p = tp / len(got) if got else 0.0
    r = tp / len(want) if want else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return (f1 == 1.0 if len(want) <= 6 else f1 >= 0.9), round(f1, 3)

if __name__ == "__main__":
    tasks_path, runs_path, out_path = sys.argv[1:4]
    _d = json.load(open(tasks_path)); tasks = {t["id"]: t for t in (_d["tasks"] if isinstance(_d, dict) else _d)}
    with open(out_path, "w") as out:
        for line in open(runs_path):
            r = json.loads(line)
            ans = parse_answer(r.get("result", "") or "")
            ok, f1 = grade(tasks[r["task"]], ans)
            out.write(json.dumps({"rid": r["rid"], "task": r["task"], "correct": ok, "f1": f1, "parsed": ans is not None}) + "\n")
