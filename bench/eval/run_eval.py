#!/usr/bin/env python3
"""Agent evaluation: the same model and prompts with four tool sets.

Arms: builtin (Read/Grep/Glob only), bci, codegraph, cbm (codebase-memory-mcp). Every arm gets the same
base tools; the index arms add MCP tools from a throwaway HOME. The agent is Claude Code in headless
mode with user/project settings disabled. Results go to a JSONL file under an anonymous run id; the
arm label is kept in a separate map so grading (grade.py) can be done without it.

Usage:
  run_eval.py setup  --repos DIR --work DIR --home DIR --bci BIN --cg BIN --cbm BIN
  run_eval.py run    --tasks tasks.json --ids id1,id2 --runs N --arms a,b --out DIR [same path args] [--jobs 4]
"""
import argparse, json, os, random, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor

ARMS = ["builtin", "bci", "codegraph", "cbm"]
BASE_TOOLS = ["Read", "Grep", "Glob"]
HERE = os.path.dirname(os.path.abspath(__file__))

def load_tasks(path):
    d = json.load(open(path))
    return d["tasks"] if isinstance(d, dict) else d

def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)

def workdir(a, repo, arm):
    return os.path.join(a.work, f"{repo}-{arm}")

def cbm_project(path):
    return path.strip("/").replace("/", "-").replace("_", "-")

def setup(a):
    os.makedirs(a.work, exist_ok=True)
    env = dict(os.environ, HOME=a.home)
    for repo in sorted({t["repo"] for t in load_tasks(a.tasks)}):
        for arm in ARMS:
            w = workdir(a, repo, arm)
            if os.path.exists(w):
                continue
            shutil.copytree(os.path.join(a.repos, repo), w, symlinks=True,
                            ignore=shutil.ignore_patterns(".git", ".bci", ".codegraph"))
            t0 = time.time()
            if arm == "bci":
                r = sh([a.bci, "index", w])
            elif arm == "codegraph":
                r = sh([a.cg, "init", "-y", w], env=env)
            elif arm == "cbm":
                r = sh([a.cbm, "cli", "--quiet", "index_repository", json.dumps({"repo_path": w})], env=env)
            else:
                r = None
            print(repo, arm, "indexed" if r is None or r.returncode == 0 else f"FAILED {r.stderr[:200]}", f"{time.time()-t0:.1f}s", flush=True)

def mcp_config(a, arm, w):
    env = {"HOME": a.home}
    if arm == "bci":
        srv = {"command": "python3", "args": [os.path.join(HERE, "bci_mcp.py"), a.bci, w]}
    elif arm == "codegraph":
        srv = {"command": a.cg, "args": ["serve", "--mcp", "-p", w, "--no-watch"], "env": env}
    else:
        srv = {"command": a.cbm, "args": [], "env": env}
    return {"mcpServers": {arm: srv}}

INSTR = {
    "bci": "A code index is available through the find_definition and find_references tools. Use them before grep or reading files when you need to locate where a symbol is defined or used.",
    "codegraph": "## CodeGraph\n\nIn repositories indexed by CodeGraph (a `.codegraph/` directory exists at the repo root), reach for it BEFORE grep/find or reading files when you need to understand or locate code. The MCP tool `codegraph_explore` answers most code questions in one call: the relevant symbols' verbatim source plus the call paths between them.",
    "cbm": "Use codebase-memory-mcp for structural discovery. Start with search_graph, use trace_path for callers and callees, and get_code_snippet for exact source. The repository is already indexed.",
}

def parse_stream(out):
    """Returns (final_result_event, tool_counts, init_event) from stream-json output."""
    final, init, counts = None, None, {}
    for line in out.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        t = e.get("type")
        if t == "result":
            final = e
        elif t == "system" and e.get("subtype") == "init":
            init = e
        elif t == "assistant":
            for b in e.get("message", {}).get("content", []):
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    counts[b["name"]] = counts.get(b["name"], 0) + 1
    return final, counts, init

def run_one(a, task, arm, run_idx, rid, results, lock):
    w = a.out if arm == "notools" else workdir(a, task["repo"], arm)
    cfgdir = os.path.join(a.out, "cfg"); os.makedirs(cfgdir, exist_ok=True)
    clean = os.path.join(a.out, "claude_config"); os.makedirs(clean, exist_ok=True)  # empty: no CLAUDE.md, hooks, plugins
    cmd = ["claude", "-p", task["question"].replace("{REPO}", "the current directory"), "--model", a.model,
           "--output-format", "stream-json", "--verbose",
           "--no-session-persistence", "--setting-sources", "", "--strict-mcp-config",
           "--permission-mode", "dontAsk", "--max-budget-usd", "1.50"]
    allowed = list(BASE_TOOLS)
    if arm == "notools":
        cmd += ["--tools", ""]
    else:
        if arm in INSTR:
            cmd += ["--append-system-prompt", INSTR[arm]]
        if arm != "builtin":
            cfg = os.path.join(cfgdir, f"{rid}.json")
            json.dump(mcp_config(a, arm, w), open(cfg, "w"))
            cmd += ["--mcp-config", cfg]
            allowed.append(f"mcp__{arm}")
        cmd += ["--tools", ",".join(BASE_TOOLS), "--allowedTools"] + allowed
    env = dict(os.environ, CLAUDE_CONFIG_DIR=clean)
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=w, capture_output=True, text=True, timeout=900, env=env)
        out, err, rc = r.stdout, r.stderr[-500:], r.returncode
    except subprocess.TimeoutExpired:
        out, err, rc = "", "timeout", -9
    wall = time.time() - t0
    rec = {"rid": rid, "task": task["id"], "run": run_idx, "wall_s": round(wall, 1), "rc": rc, "stderr": err}
    final, counts, init = parse_stream(out)
    if final is not None:
        u = final.get("usage", {})
        index_calls = sum(v for k, v in counts.items() if k.startswith("mcp__"))
        rec.update({
            "result": final.get("result", ""), "turns": final.get("num_turns"), "cost_usd": final.get("total_cost_usd"),
            "in": u.get("input_tokens", 0), "cache_read": u.get("cache_read_input_tokens", 0),
            "cache_create": u.get("cache_creation_input_tokens", 0), "out": u.get("output_tokens", 0),
            "is_error": final.get("is_error"), "denials": len(final.get("permission_denials", [])),
            "tool_calls": counts, "index_calls": index_calls,
            "fallback_calls": sum(v for k, v in counts.items() if not k.startswith("mcp__")),
        })
        if init is not None and run_idx == 0:
            rec["init_tools"] = init.get("tools"); rec["init_mcp"] = init.get("mcp_servers")
            rec["init_plugins"] = init.get("plugins"); rec["init_slash"] = len(init.get("slash_commands", []) or [])
    else:
        rec.update({"result": "", "parse_error": out[:300]})
    with lock:
        results.append(rec)
        with open(os.path.join(a.out, "runs.jsonl"), "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(f"[{len(results)}] {rid} done rc={rc} {wall:.0f}s turns={rec.get('turns')}", flush=True)

def run(a):
    os.makedirs(a.out, exist_ok=True)
    tasks = {t["id"]: t for t in load_tasks(a.tasks)}
    ids = a.ids.split(",") if a.ids else list(tasks)
    arms = a.arms.split(",")
    jobs = []
    amap = {}
    for tid in ids:
        for arm in arms:
            for i in range(a.runs):
                rid = uuid.uuid4().hex[:10]
                amap[rid] = {"arm": arm, "task": tid, "run": i}
                jobs.append((tasks[tid], arm, i, rid))
    random.Random(1234).shuffle(jobs)  # interleave arms and tasks
    json.dump(amap, open(os.path.join(a.out, "arm_map.json"), "w"), indent=1)  # not read by the grader
    results, lock = [], threading.Lock()
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for j in jobs:
            ex.submit(run_one, a, j[0], j[1], j[2], j[3], results, lock)
    print("done", len(results))

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["setup", "run"])
    for k in ("repos", "work", "home", "bci", "cg", "cbm", "tasks", "out", "ids", "arms"):
        p.add_argument("--" + k, default=None)
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--model", default="claude-haiku-5-5")
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    a.arms = a.arms or ",".join(ARMS)
    a.ids = a.ids or ""
    a.tasks = a.tasks or os.path.join(HERE, "tasks.json")
    (setup if a.mode == "setup" else run)(a)
