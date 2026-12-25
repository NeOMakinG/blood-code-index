#!/usr/bin/env python3
"""Thin MCP stdio wrapper around the bci CLI, used only for the agent evaluation.

Usage: bci_mcp.py BCI_BINARY REPO_DIR
Exposes two tools, find_definition and find_references, which shell out to `bci find` / `bci refs --context`
(with --fresh so the answer is current). It exists so that all arms of the evaluation reach their
index through the same kind of interface (MCP tools); it adds no logic of its own.
"""
import json, subprocess, sys

BCI, REPO = sys.argv[1], sys.argv[2]

TOOLS = [
    {"name": "find_definition",
     "description": "Where is a symbol (function, class, type, method, constant) defined? Exact name match from a code index. Returns path:line: kind name, one per line.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string", "description": "exact symbol name"}}, "required": ["name"]}},
    {"name": "find_references",
     "description": "Where is a symbol used? Lexical identifier matches outside comments and strings (no type or scope resolution, so same-named symbols are mixed). Returns one line per hit: `path:line: in ENCLOSING | source line`. ENCLOSING is the innermost named function, method (Class.method) or class that contains the hit; hits in anonymous callbacks resolve to the enclosing named function. `(definition)` = the hit is the symbol's own definition, `(top level)` = outside every named definition, `?` = unknown (read the file to find out). At most 200 hits are listed; a last line starting with `... ` says how many were left out.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string", "description": "exact identifier"}}, "required": ["name"]}},
]

def call(name, args):
    sym = str(args.get("name", ""))
    if not sym or sym.startswith("-"):
        return "error: name required", True
    cmd = [BCI, "find", sym, REPO, "--fresh"] if name == "find_definition" else [BCI, "refs", sym, REPO, "--fresh", "--context"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    text = r.stdout
    if r.stderr.strip():
        text += ("\n" if text else "") + r.stderr.strip()
    return (text or "no output"), r.returncode != 0

def reply(id_, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": id_}
    if error is not None:
        msg["error"] = error
    else:
        msg["result"] = result
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        req = json.loads(line)
    except ValueError:
        continue
    method, id_ = req.get("method"), req.get("id")
    if method == "initialize":
        reply(id_, {"protocolVersion": req.get("params", {}).get("protocolVersion", "2024-11-05"),
                    "capabilities": {"tools": {}}, "serverInfo": {"name": "bci", "version": "0.1.0"}})
    elif method == "tools/list":
        reply(id_, {"tools": TOOLS})
    elif method == "tools/call":
        p = req.get("params", {})
        text, is_err = call(p.get("name"), p.get("arguments", {}))
        reply(id_, {"content": [{"type": "text", "text": text}], "isError": is_err})
    elif method == "ping":
        reply(id_, {})
    elif id_ is not None:
        reply(id_, error={"code": -32601, "message": "method not found"})
