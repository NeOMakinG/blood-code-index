#!/usr/bin/env python3
"""bci vs codegraph vs codebase-memory-mcp (cbm): interleaved benchmark.

Usage:
  rivals.py --tools-dir T --repos-dir R --work-dir W --home H --bci BIN --out OUT.json [--rounds 5] [--repos django,vscode,caddy]

Layout expected:
  T/codegraph/x/codegraph-linux-x64/bin/codegraph   T/codegraph/*.tar.gz
  T/cbm/x/codebase-memory-mcp                        T/cbm/*.tar.gz
  T/bci-bin/                                         (the bci binary is copied here as T/bci-bin/bci)
  R/<repo>/                                          pristine public checkouts, never modified
  W/<repo>-{bci,cg,cbm}/                             scratch copies (.git excluded for every tool)
H is a throwaway HOME used for every rival process (telemetry/auto_watch already disabled there).

Process accounting: every process that is a descendant of the launched command, or whose exe
lives under one of the tool directories and started after the measurement began (daemons and
workers that outlive the parent), is sampled with psutil every ~20 ms. CPU = user+sys summed
over that set (max with the root's wait4 rusage), peak RSS = max over samples of the summed RSS,
threads = max over samples of the summed thread count. Wall = launch to exit of the root process;
daemons that keep running after it are tracked until they exit (settle_s) and counted in CPU/RSS.
No install/uninstall/update/upgrade command of any rival is ever run.
"""
import argparse, glob, json, os, platform, re, shutil, statistics, subprocess
import tempfile, threading, time
import psutil

REPOS = {
    "django": dict(sym="QuerySet", edit="django/db/models/query.py", cmt="#"),
    "vscode": dict(sym="IDisposable", edit="src/vs/base/common/lifecycle.ts", cmt="//"),
    "caddy": dict(sym="Provision", edit="caddy.go", cmt="//"),
}
TOOLS = ["bci", "cg", "cbm"]
SETTLE_MAX = 20.0
INTERVAL = 0.02


class Monitor:
    def __init__(self, exe_prefixes):
        self.prefixes = tuple(exe_prefixes)
        self.t0 = time.time() - 0.05
        self.old = set(psutil.pids())
        self.nonmatch = set()
        self.tracked = {}  # pid -> Process
        self.cpu = {}      # pid -> max user+sys seen
        self.names = {}
        self.peak_rss = 0
        self.peak_threads = 0
        self.peak_procs = 0
        self.cur = dict(rss=0, threads=0, procs=0)
        self.stop = False
        self.th = threading.Thread(target=self.loop, daemon=True)
        self.th.start()

    def add_root(self, pid):
        try:
            self.tracked[pid] = psutil.Process(pid)
        except psutil.Error:
            pass

    def discover(self):
        cur = set(psutil.pids())
        new = cur - self.old - self.nonmatch - set(self.tracked)
        for pid in new:
            try:
                p = psutil.Process(pid)
                if p.create_time() < self.t0:
                    self.nonmatch.add(pid); continue
                ok = p.ppid() in self.tracked
                if not ok:
                    try:
                        ok = (p.exe() or "").startswith(self.prefixes)
                    except psutil.Error:
                        ok = False
                if ok:
                    self.tracked[pid] = p
                else:
                    self.nonmatch.add(pid)
            except psutil.Error:
                pass

    def sample(self):
        self.discover()
        rss = thr = n = 0
        for pid, p in list(self.tracked.items()):
            try:
                with p.oneshot():
                    if p.status() == psutil.STATUS_ZOMBIE:
                        continue
                    if p.name() in ("systemd-run", "time"):
                        continue   # measurement wrappers: their own memory is not the tool's (children still found via ppid)
                    ct = p.cpu_times()
                    self.cpu[pid] = max(self.cpu.get(pid, 0.0), ct.user + ct.system)
                    rss += p.memory_info().rss
                    thr += p.num_threads()
                    n += 1
                    if pid not in self.names:
                        self.names[pid] = " ".join(p.cmdline()[:3])[-80:]
            except psutil.Error:
                pass
        self.cur = dict(rss=rss, threads=thr, procs=n)
        self.peak_rss = max(self.peak_rss, rss)
        self.peak_threads = max(self.peak_threads, thr)
        self.peak_procs = max(self.peak_procs, n)

    def loop(self):
        while not self.stop:
            t = time.perf_counter()
            try:
                self.sample()
            except Exception:
                pass
            time.sleep(max(0.0, INTERVAL - (time.perf_counter() - t)))

    def alive(self, skip=()):
        out = []
        for pid, p in self.tracked.items():
            if pid in skip:
                continue
            try:
                if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                    out.append(pid)
            except psutil.Error:
                pass
        return out

    def finish(self):
        self.stop = True
        self.th.join()

    def kill_all(self):
        for pid in self.alive():
            try:
                self.tracked[pid].kill()
            except psutil.Error:
                pass


def mb(x):
    return round(x / 1048576, 1)


SCOPE_LIMIT = os.environ.get("BCI_SCOPE_LIMIT", "")   # e.g. 12G; empty = no systemd scope
UNIT_SEQ = __import__("itertools").count()
MIN_AVAIL_GB = 15


def health():
    mi = {}
    for ln in open("/proc/meminfo"):
        k, v = ln.split(":")
        mi[k] = int(v.split()[0])
    vm = {}
    for ln in open("/proc/vmstat"):
        k, v = ln.split()
        if k in ("pswpin", "pswpout"):
            vm[k] = int(v)
    try:
        psi = float(open("/proc/pressure/memory").readline().split("avg60=")[1].split()[0])
    except Exception:
        psi = -1.0
    return dict(t=time.time(), avail_gb=round(mi["MemAvailable"] / 1048576, 1),
                swap_gb=round((mi["SwapTotal"] - mi["SwapFree"]) / 1048576, 1),
                psi60=psi, load1=round(os.getloadavg()[0], 1), **vm)


def oom_events(unit, since):
    """Kernel/scope OOM kills since `since` (journalctl; no root needed)."""
    hits = []
    cmds = [["journalctl", "-k", "--since", since, "--no-pager", "-q"]]
    if unit:
        cmds.append(["journalctl", "--user", "-u", unit + ".scope", "--no-pager", "-q"])
    for c in cmds:
        r = subprocess.run(c, capture_output=True, text=True)
        for ln in r.stdout.splitlines():
            if re.search(r"Out of memory|oom-kill|oom_reaper|Killed process|memory\.max|OOM", ln, re.I):
                hits.append(re.sub(r"^\S+\s+\d+\s+[\d:]+\s+\S+\s+", "", ln)[:200])
    return hits[:5]


@__import__("contextlib").contextmanager
def heavy_lock():
    """Shared machine lock (BCI_HEAVY_LOCK); held per tool-round so other workers get a turn."""
    import fcntl
    path = os.environ.get("BCI_HEAVY_LOCK")
    if not path:
        yield; return
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def wait_healthy(max_wait=1800):
    """Block until memory is quiet: >=15 GB available, PSI avg60 ~0, no swap traffic."""
    t0 = time.time()
    while True:
        a = health(); time.sleep(5); b = health()
        swapping = (b["pswpin"] - a["pswpin"]) + (b["pswpout"] - a["pswpout"]) > 500
        if b["avail_gb"] >= MIN_AVAIL_GB and b["psi60"] < 1.0 and not swapping:
            return b
        if time.time() - t0 > max_wait:
            raise SystemExit("machine not healthy after %ds: %s" % (max_wait, b))


def measured(cmd, cwd, env, prefixes):
    """Run cmd under the process-tree monitor. Returns dict of metrics (+ stdout/stderr text)."""
    out = tempfile.TemporaryFile(); err = tempfile.TemporaryFile()
    mon = Monitor(prefixes)
    h0 = health()
    unit = None
    if SCOPE_LIMIT:
        unit = "bcibench-%d-%d" % (os.getpid(), next(UNIT_SEQ))
        # /usr/bin/time reports the kernel's ru_maxrss of the command itself; the wait4 value of the root
        # would include the harness/systemd-run RSS inherited across fork+exec (~70 MB floor).
        tfile = os.path.join(os.environ.get("TMPDIR", "/tmp"), unit + ".time")
        cmd = ["systemd-run", "--user", "--scope", "--quiet", "--unit=" + unit,
               "-p", "MemoryMax=" + SCOPE_LIMIT, "/usr/bin/time", "-f", "%M", "-o", tfile] + list(cmd)
    t = time.perf_counter()
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=out, stderr=err, stdin=subprocess.DEVNULL)
    mon.add_root(p.pid)
    _, status, ru = os.wait4(p.pid, 0)
    wall = time.perf_counter() - t
    rc = os.waitstatus_to_exitcode(status)
    t1 = time.perf_counter(); leftovers = []
    while time.perf_counter() - t1 < SETTLE_MAX:  # daemons/workers that outlive the root
        if not mon.alive(skip=(p.pid,)):
            break
        time.sleep(0.05)
    else:
        leftovers = mon.alive(skip=(p.pid,))
    settle = time.perf_counter() - t1
    time.sleep(0.05)
    mon.finish()
    for pid in leftovers:
        try:
            mon.tracked[pid].kill()
        except psutil.Error:
            pass
    sampled = sum(mon.cpu.values())
    ru_cpu = ru.ru_utime + ru.ru_stime
    out.seek(0); err.seek(0)
    kernel_rss = None
    if unit:
        try:
            lines = open(tfile).read().split("\n")
            kernel_rss = int([x for x in lines if x.strip().isdigit()][-1]) / 1024   # KB -> MB
            os.unlink(tfile)
        except Exception:
            pass
    h1 = health()
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(h0["t"] - 1))
    oom = oom_events(unit, since)
    res = dict(
        health=dict(avail_gb_before=h0["avail_gb"], swap_used_gb_before=h0["swap_gb"],
                    psi_avg60_before=h0["psi60"], load1_before=h0["load1"],
                    swapin_pages=h1["pswpin"] - h0["pswpin"], swapout_pages=h1["pswpout"] - h0["pswpout"],
                    avail_gb_after=h1["avail_gb"], oom_events=oom,
                    swap_active=(h1["pswpin"] - h0["pswpin"]) + (h1["pswpout"] - h0["pswpout"]) > 2000),
        needs_more_than_limit=bool(oom) and bool(SCOPE_LIMIT),
        rc=rc, wall_s=round(wall, 3), cpu_s=round(max(sampled, ru_cpu), 3),
        cpu_sampled_s=round(sampled, 3), cpu_rusage_root_s=round(ru_cpu, 3),
        # headline: kernel ru_maxrss of the command (exact for one process) or the sampled sum over the
        # process tree, whichever is larger; the wait4 figure is only used when no wrapper measured it
        peak_rss_mb=round(max(mon.peak_rss / 1048576, kernel_rss if kernel_rss is not None else ru.ru_maxrss / 1024), 1),
        kernel_maxrss_root_mb=None if kernel_rss is None else round(kernel_rss, 1),
        sampled_tree_peak_mb=mb(mon.peak_rss),
        peak_threads=mon.peak_threads, peak_procs=mon.peak_procs,
        settle_s=round(settle, 2), killed_leftovers=len(leftovers),
        procs=sorted(set(mon.names.values())),
        loadavg1=round(os.getloadavg()[0], 1),
        stdout=out.read().decode("utf-8", "replace"), stderr=err.read().decode("utf-8", "replace"),
    )
    out.close(); err.close()
    return res


def timed_calls(cmd, cwd, env, n=10):
    subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, stdin=subprocess.DEVNULL)  # warm-up
    ts = []; last = None
    for _ in range(n):
        t = time.perf_counter()
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, stdin=subprocess.DEVNULL)
        ts.append((time.perf_counter() - t) * 1000); last = r
    return dict(ms_median=round(statistics.median(ts), 1), ms_min=round(min(ts), 1),
                ms_max=round(max(ts), 1), rc=last.returncode,
                stdout=last.stdout.decode("utf-8", "replace"), stderr=last.stderr.decode("utf-8", "replace")[:300])


def dir_bytes(paths):
    tot = 0
    for p in paths:
        if os.path.isfile(p):
            tot += os.path.getsize(p)
        elif os.path.isdir(p):
            for dp, _, fs in os.walk(p):
                for f in fs:
                    try:
                        tot += os.lstat(os.path.join(dp, f)).st_size
                    except OSError:
                        pass
    return tot


def trim(d):
    return {k: v for k, v in d.items() if k not in ("stdout", "stderr")}


def tail(s, n=400):
    return s[-n:]


class Ctx:
    pass


def setup_ctx(a):
    c = Ctx()
    c.tools = os.path.abspath(a.tools_dir)
    c.cg = os.path.join(c.tools, "codegraph/x/codegraph-linux-x64/bin/codegraph")
    c.cbm = os.path.join(c.tools, "cbm/x/codebase-memory-mcp")
    c.bci_dir = os.path.join(c.tools, "bci-bin")
    os.makedirs(c.bci_dir, exist_ok=True)
    c.bci = os.path.join(c.bci_dir, "bci")
    shutil.copy2(a.bci, c.bci)
    c.prefixes = [os.path.join(c.tools, "codegraph"), os.path.join(c.tools, "cbm"), c.bci_dir]
    c.home = os.path.abspath(a.home)
    c.env_rival = {**os.environ, "HOME": c.home}
    c.env_bci = dict(os.environ)
    c.repos = os.path.abspath(a.repos_dir)
    c.work = os.path.abspath(a.work_dir)
    c.cbm_db_dir = os.path.join(c.home, ".cache/codebase-memory-mcp")
    return c


def env_for(c, tool):
    return c.env_bci if tool == "bci" else c.env_rival


def prepare_copy(c, repo, tool):
    d = os.path.join(c.work, f"{repo}-{tool}")
    if not os.path.isdir(d):
        subprocess.run(["rsync", "-a", "--exclude=.git", c.repos + "/" + repo + "/", d + "/"], check=True)
    return d


def cbm_dbs(c, d):
    return glob.glob(os.path.join(c.cbm_db_dir, f"*-{os.path.basename(d)}.db*"))


def ensure_no_daemons(c):
    """Kill (by PID) any rival-tool process left over from an earlier run of this harness, so each
    measurement starts cold with no warm shared daemon."""
    killed = 0
    for p in psutil.process_iter(["pid", "exe"]):
        if (p.info["exe"] or "").startswith(tuple(c.prefixes[:2])):
            try:
                p.kill(); killed += 1
            except psutil.Error:
                pass
    time.sleep(0.3)
    return killed


def delete_index(c, tool, d):
    if tool == "bci":
        shutil.rmtree(os.path.join(d, ".bci"), ignore_errors=True)
    elif tool == "cg":
        shutil.rmtree(os.path.join(d, ".codegraph"), ignore_errors=True)
    else:
        ensure_no_daemons(c)
        for f in cbm_dbs(c, d):
            os.remove(f)


def index_size(c, tool, d):
    if tool == "bci":
        return mb(dir_bytes([os.path.join(d, ".bci")]))
    if tool == "cg":
        return mb(dir_bytes([os.path.join(d, ".codegraph")]))
    return mb(dir_bytes(cbm_dbs(c, d)))


def full_cmd(c, tool, d):
    if tool == "bci":
        return [c.bci, "index", d]
    if tool == "cg":
        return [c.cg, "init", "-y", d]
    return [c.cbm, "cli", "--quiet", "index_repository", json.dumps({"repo_path": d})]


def parse_full(tool, r):
    s = r["stdout"] + "\n" + r["stderr"]
    info = {}
    if tool == "bci":
        m = re.search(r"files=(\d+) changed=(\d+).*?skipped=(\d+)", s)
        if m:
            info = dict(files=int(m[1]), skipped=int(m[3]))
    elif tool == "cg":
        m = re.search(r"Indexed ([\d,]+) files", s)
        n = re.search(r"([\d,]+) nodes, ([\d,]+) edges", s)
        if m:
            info["files"] = int(m[1].replace(",", ""))
        if n:
            info["nodes"] = int(n[1].replace(",", "")); info["edges"] = int(n[2].replace(",", ""))
    else:
        try:
            j = json.loads(r["stdout"])
            info = {k: j.get(k) for k in ("project", "status", "files_indexed", "nodes", "edges",
                                          "parse_partial_count", "parse_unusable_count",
                                          "not_indexed_files_count", "skipped_count",
                                          "unresolved_calls_count")}
        except Exception:
            info = dict(parse_error=tail(r["stdout"], 200))
    return info


def apply_edit(d, pristine, spec, n):
    with open(pristine, "rb") as f:
        data = f.read()
    if not data.endswith(b"\n"):
        data += b"\n"
    data += f"{spec['cmt']} bench edit {n}\n".encode()
    with open(os.path.join(d, spec["edit"]), "wb") as f:
        f.write(data)


def restore_edit(d, pristine, spec):
    shutil.copy2(pristine, os.path.join(d, spec["edit"]))


def cbm_incremental_log(c, d):
    logs = sorted(glob.glob(os.path.join(c.cbm_db_dir, "logs", f"*-{os.path.basename(d)}-*.log")), key=os.path.getmtime)
    if not logs:
        return []
    with open(logs[-1], errors="replace") as f:
        return [l.strip()[:200] for l in f if "incremental" in l.lower()][:8]


def parse_cbm_search(out, sym):
    m = re.search(r"^total:\s*(\d+)", out, re.M)
    exact = rows = 0; in_rows = False
    for line in out.splitlines():
        if line.startswith("results:"):
            in_rows = True; continue
        if in_rows:
            if not line.startswith("  "):
                in_rows = False; continue
            tok = line.split()[0]
            name = tok.split("+", 1)[1] if tok.startswith("@") and "+" in tok else tok
            rows += 1
            if name.split(".")[-1] == sym:
                exact += 1
    return dict(total_case_insensitive=int(m[1]) if m else None, rows=rows, exact_case_name=exact)


def parse_cbm_trace(out):
    if out.lstrip().startswith("{"):
        try:
            j = json.loads(out)
            m = re.search(r"(\d+) matches", j.get("message", ""))
            sug = j.get("suggestions") or []
            return dict(status=j.get("status") or ("error:" + str(j.get("error"))),
                        matches=int(m[1]) if m else None,
                        first_qn=sug[0]["qualified_name"] if sug else None)
        except Exception:
            return dict(status="unparsed", raw=tail(out, 120))
    m = re.search(r"^callers_total:\s*(\d+)", out, re.M)
    return dict(status="ok", callers_total=int(m[1]) if m else None)


def queries(c, tool, d, sym, proj):
    env = env_for(c, tool)
    res = {}
    if tool == "bci":
        f = timed_calls([c.bci, "find", sym, d], d, env)
        res["find"] = dict(trim(f), hits=len([l for l in f["stdout"].splitlines() if l.strip()]))
        r = timed_calls([c.bci, "refs", sym, d], d, env)
        res["refs"] = dict(trim(r), hits=len([l for l in r["stdout"].splitlines() if l.strip()]),
                           kind="lexical name matches")
    elif tool == "cg":
        f = timed_calls([c.cg, "query", sym, "--json", "--limit", "100000"], d, env)
        try:
            j = json.loads(f["stdout"])
            hits = dict(returned=len(j), exact_name=sum(1 for x in j if x["node"]["name"] == sym))
        except Exception:
            hits = dict(parse_error=tail(f["stdout"], 150))
        res["find"] = dict(trim(f), **hits)
        r = timed_calls([c.cg, "callers", sym, "--json", "--limit", "100000"], d, env)
        try:
            j = json.loads(r["stdout"])
            hits = dict(callers=j.get("total"), definitions=len(j.get("definitions") or []), ambiguous=j.get("ambiguous"))
        except Exception:
            hits = dict(parse_error=tail(r["stdout"], 150))
        res["refs"] = dict(trim(r), **hits, kind="resolved call edges")
    else:
        a = json.dumps({"name_pattern": f"^{sym}$", "project": proj, "limit": 100000})
        f = timed_calls([c.cbm, "cli", "--quiet", "search_graph", a], d, env)
        res["find"] = dict(trim(f), **parse_cbm_search(f["stdout"], sym))
        a = json.dumps({"function_name": sym, "direction": "inbound", "project": proj})
        r = timed_calls([c.cbm, "cli", "--quiet", "trace_path", a], d, env)
        info = parse_cbm_trace(r["stdout"])
        res["refs"] = dict(trim(r), **info, kind="resolved call edges (trace_path inbound, bare name)")
        if info.get("status") == "ambiguous" and info.get("first_qn"):
            a = json.dumps({"function_name": info["first_qn"], "direction": "inbound", "project": proj})
            t = time.perf_counter()
            q = subprocess.run([c.cbm, "cli", "--quiet", "trace_path", a], cwd=d, env=env,
                               capture_output=True, stdin=subprocess.DEVNULL)
            res["refs_first_suggestion"] = dict(
                ms=round((time.perf_counter() - t) * 1000, 1), qn=info["first_qn"],
                **parse_cbm_trace(q.stdout.decode("utf-8", "replace")))
    return res


def one_round(c, repo, spec, tool, rnd):
    d = prepare_copy(c, repo, tool)
    pristine = os.path.join(c.repos, repo, spec["edit"])
    env = env_for(c, tool)
    rec = dict(round=rnd)
    delete_index(c, tool, d)
    r = measured(full_cmd(c, tool, d), d, env, c.prefixes)
    rec["full"] = dict(trim(r), index_mb=index_size(c, tool, d), info=parse_full(tool, r),
                       tail=tail(r["stdout"] + r["stderr"], 200))
    if r["rc"] != 0:
        rec["error"] = f"full index rc={r['rc']}: {tail(r['stderr'] or r['stdout'])}"
        return rec
    proj = rec["full"]["info"].get("project")
    upd = {}
    try:
        if tool == "bci":
            apply_edit(d, pristine, spec, 1)
            u = measured([c.bci, "index", d], d, env, c.prefixes)
            upd["walk"] = dict(trim(u), tail=tail(u["stdout"], 200))
            apply_edit(d, pristine, spec, 2)
            u = measured([c.bci, "index", d, spec["edit"]], d, env, c.prefixes)
            upd["told_path"] = dict(trim(u), tail=tail(u["stdout"], 200))
        elif tool == "cg":
            apply_edit(d, pristine, spec, 1)
            u = measured([c.cg, "sync", d], d, env, c.prefixes)
            upd["sync"] = dict(trim(u), tail=tail(u["stdout"] + u["stderr"], 300))
        else:
            apply_edit(d, pristine, spec, 1)
            u = measured(full_cmd(c, tool, d), d, env, c.prefixes)
            upd["reindex_default"] = dict(trim(u), info=parse_full(tool, u),
                                          incremental_log=cbm_incremental_log(c, d))
    except Exception as e:
        upd["error"] = repr(e)
    rec["update"] = upd
    try:
        rec["queries"] = queries(c, tool, d, spec["sym"], proj)
    except Exception as e:
        rec["queries_error"] = repr(e)
    return rec


def jsonrpc(p, obj):
    p.stdin.write((json.dumps(obj) + "\n").encode()); p.stdin.flush()


def idle_run(c, repo, spec, tool, rnd):
    d = os.path.join(c.work, f"{repo}-{tool}")
    if tool == "bci":
        # bci has no resident server of its own; agents reach it through the eval's Python MCP wrapper,
        # which shells out to `bci find ... --fresh` per call. Measure that wrapper.
        wrapper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval", "bci_mcp.py")
        ensure_no_daemons(c)
        cmd = ["python3", wrapper, c.bci, d]
    elif tool == "cg":
        ensure_no_daemons(c)
        cmd = [c.cg, "serve", "--mcp", "-p", d]
    else:
        ensure_no_daemons(c)
        cmd = [c.cbm]
    mon = Monitor(c.prefixes)
    p = subprocess.Popen(cmd, cwd="/", env=c.env_rival, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    mon.add_root(p.pid)
    rec = dict(round=rnd)
    try:
        jsonrpc(p, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "bench", "version": "1"}}})
        rec["init_ok"] = b'"result"' in p.stdout.readline()
        jsonrpc(p, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        # one real query so the index is actually opened, as a client would
        if tool == "bci":
            call = {"name": "find_definition", "arguments": {"name": spec["sym"]}}
        elif tool == "cg":
            call = {"name": "codegraph_explore", "arguments": {"query": spec["sym"]}}
        else:
            proj = d.replace("/", "-").lstrip("-")
            call = {"name": "search_graph", "arguments": {"name_pattern": f"^{spec['sym']}$", "project": proj, "limit": 5}}
        jsonrpc(p, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": call})
        resp = p.stdout.readline()
        rec["query_ok"] = b'"result"' in resp and b'"isError":true' not in resp
        # per-call latency through the running MCP server (the way an agent calls it): 10 timed calls
        ts = []
        for k in range(10):
            t0 = time.perf_counter()
            jsonrpc(p, {"jsonrpc": "2.0", "id": 100 + k, "method": "tools/call", "params": call})
            p.stdout.readline()
            ts.append((time.perf_counter() - t0) * 1000)
        rec["mcp_call_ms"] = dict(median=round(statistics.median(ts), 1), min=round(min(ts), 1), max=round(max(ts), 1),
                                  tool=call["name"])
        time.sleep(1.0)
        rec["after_handshake"] = dict(rss_mb=mb(mon.cur["rss"]), procs=mon.cur["procs"], threads=mon.cur["threads"])
        time.sleep(10.0)
        mon.sample()
        rec["idle_10s"] = dict(rss_mb=mb(mon.cur["rss"]), procs=mon.cur["procs"], threads=mon.cur["threads"])
        rec["peak_rss_mb"] = mb(mon.peak_rss)
        rec["procs"] = sorted(set(mon.names.values()))
    except Exception as e:
        rec["error"] = repr(e)
    finally:
        mon.finish()
        mon.kill_all()  # only processes this run started (descendants / tool exes newer than the run)
        try:
            p.kill(); p.wait(timeout=5)
        except Exception:
            pass
    return rec


def med(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    return dict(median=round(statistics.median(xs), 3), min=round(min(xs), 3), max=round(max(xs), 3), n=len(xs))


def summarize(rounds):
    s = {}
    ok = [r for r in rounds if "full" in r and "error" not in r]
    s["rounds_ok"] = len(ok); s["rounds_total"] = len(rounds)
    for k in ("wall_s", "cpu_s", "peak_rss_mb", "peak_threads", "settle_s"):
        s["full_" + k] = med([r["full"][k] for r in ok])
    s["index_mb"] = med([r["full"]["index_mb"] for r in ok])
    for ph in ("walk", "told_path", "sync", "reindex_default"):
        v = [r["update"][ph] for r in ok if ph in r.get("update", {})]
        if v:
            for k in ("wall_s", "cpu_s", "peak_rss_mb"):
                s[f"upd_{ph}_{k}"] = med([x[k] for x in v])
    for q in ("find", "refs"):
        v = [r["queries"][q] for r in ok if q in r.get("queries", {})]
        if v:
            s[f"{q}_ms"] = med([x["ms_median"] for x in v])
            last = v[-1]
            keep = ("hits", "returned", "exact_name", "callers", "definitions", "ambiguous",
                    "total_case_insensitive", "rows", "exact_case_name", "status", "matches",
                    "callers_total", "kind")
            s[f"{q}_counts"] = {k: last[k] for k in last if k in keep}
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tools-dir", required=True)
    ap.add_argument("--repos-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--home", required=True)
    ap.add_argument("--bci", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--idle-rounds", type=int, default=3)
    ap.add_argument("--repos", default="django,vscode,caddy")
    ap.add_argument("--only", default="", help="comma list of tools to run (bci,cg,cbm); default all")
    a = ap.parse_args()
    if a.only:
        TOOLS[:] = [t for t in TOOLS if t in a.only.split(",")]
    c = setup_ctx(a)
    ensure_no_daemons(c)
    repos = a.repos.split(",")
    for r in repos:
        for t in TOOLS:
            prepare_copy(c, r, t)

    def ver(cmd):
        try:
            return subprocess.run(cmd, env=c.env_rival, capture_output=True, text=True, timeout=30).stdout.strip()
        except Exception as e:
            return repr(e)
    cpu = ""
    with open("/proc/cpuinfo") as f:
        for l in f:
            if l.startswith("model name"):
                cpu = l.split(":", 1)[1].strip(); break
    arch = lambda p: sorted(glob.glob(os.path.join(c.tools, p, "*.tar.gz")))
    receipts = dict(
        meta=dict(
            started=time.strftime("%Y-%m-%dT%H:%M:%S"), cpu=cpu, cores=os.cpu_count(),
            mem_total_mb=mb(psutil.virtual_memory().total), kernel=platform.release(),
            versions=dict(codegraph=ver([c.cg, "--version"]), cbm=ver([c.cbm, "--version"]),
                          bci_binary_bytes=os.path.getsize(c.bci)),
            rounds=a.rounds, repos=repos, repo_specs={r: REPOS[r] for r in repos},
            notes=[".git excluded from all scratch copies",
                   "tool order rotated every round; each tool has its own scratch copy",
                   "full index deletes the tool's index first (bci .bci, codegraph .codegraph, cbm per-project db)",
                   "update = append one comment line to the edit file, then run the update command",
                   "queries: 1 warm-up + 10 timed process launches; cbm CLI spawns a short-lived daemon per call",
                   "codegraph timing uses --json --limit 100000 (full result set); cbm search uses ^SYM$ (case-insensitive regex)",
                   "refs counts are NOT comparable: bci = lexical name matches; codegraph callers / cbm trace_path = resolved call edges"],
            commands=dict(
                bci=["bci index DIR", "bci index DIR FILE", "bci find SYM DIR", "bci refs SYM DIR"],
                codegraph=["codegraph init -y DIR", "codegraph sync DIR", "codegraph query SYM --json --limit 100000 (cwd=DIR)",
                           "codegraph callers SYM --json --limit 100000 (cwd=DIR)", "codegraph serve --mcp -p DIR"],
                cbm=["cbm cli --quiet index_repository {repo_path}", "cbm cli --quiet search_graph {name_pattern:^SYM$,project,limit}",
                     "cbm cli --quiet trace_path {function_name:SYM,direction:inbound,project}", "cbm (no args, MCP stdio)"]),
        ),
        install=dict(
            codegraph=dict(unpacked_mb=mb(dir_bytes([os.path.join(c.tools, "codegraph/x")])),
                           archive_mb=[mb(os.path.getsize(f)) for f in arch("codegraph")]),
            cbm=dict(unpacked_mb=mb(dir_bytes([os.path.join(c.tools, "cbm/x")])),
                     archive_mb=[mb(os.path.getsize(f)) for f in arch("cbm")]),
            bci=dict(binary_mb=round(os.path.getsize(c.bci) / 1048576, 3)),
        ),
        repos={}, idle={},
    )

    def save():
        with open(a.out, "w") as f:
            json.dump(receipts, f, indent=1)

    for repo in repos:
        spec = REPOS[repo]
        rr = {t: [] for t in TOOLS}
        for rnd in range(a.rounds):
            order = TOOLS[rnd % 3:] + TOOLS[:rnd % 3]
            for tool in order:
                print(f"[{time.strftime('%H:%M:%S')}] {repo} round {rnd} {tool}", flush=True)
                with heavy_lock():
                    h = wait_healthy()
                    try:
                        rec = one_round(c, repo, spec, tool, rnd)
                    except Exception as e:
                        rec = dict(round=rnd, error=repr(e))
                rec["start_health"] = h
                rec["order"] = order
                rr[tool].append(rec)
                restore_edit(prepare_copy(c, repo, tool), os.path.join(c.repos, repo, spec["edit"]), spec)
                receipts["repos"][repo] = dict(rounds=rr, summary={t: summarize(rr[t]) for t in TOOLS})
                save()
    for repo in repos:
        spec = REPOS[repo]
        ir = {t: [] for t in TOOLS}
        for rnd in range(a.idle_rounds):
            order = TOOLS[rnd % 3:] + TOOLS[:rnd % 3]
            for tool in order:
                print(f"[{time.strftime('%H:%M:%S')}] idle {repo} {rnd} {tool}", flush=True)
                with heavy_lock():
                    wait_healthy()
                    try:
                        ir[tool].append(idle_run(c, repo, spec, tool, rnd))
                    except Exception as e:
                        ir[tool].append(dict(round=rnd, error=repr(e)))
                receipts["idle"][repo] = ir
                save()
    receipts["leftover_tool_processes_killed_at_end"] = ensure_no_daemons(c)
    receipts["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    save()
    print("done")


if __name__ == "__main__":
    main()
