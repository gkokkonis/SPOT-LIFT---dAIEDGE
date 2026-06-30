#!/usr/bin/env python3
"""Minimal client to the Isaac Sim MCP extension socket (localhost:8766).

Restores an `execute_script` channel when the host-side isaac-sim MCP client
is disconnected (e.g. after a sim relaunch). Ships Python over the wire to the
v5 adapter's `simulation.execute_script` handler and prints stdout/stderr.

The remote exec namespace does NOT preload RUNNER, so snippets must fetch it:
    import sys; R = sys.modules["__main__"].RUNNER

Usage:
    python3 tools/sim_exec.py -c "import sys; print(sys.modules['__main__'].RUNNER._demo_phase)"
    python3 tools/sim_exec.py -f snippet.py
"""
from __future__ import annotations

import argparse
import json
import socket
import sys


def send(code: str, host: str = "localhost", port: int = 8766,
         timeout: float = 300.0) -> dict:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect((host, port))
    cmd = {"type": "simulation.execute_script", "params": {"code": code}}
    s.sendall(json.dumps(cmd).encode("utf-8"))
    chunks = []
    try:
        while True:
            chunk = s.recv(16384)
            if not chunk:
                break
            chunks.append(chunk)
            try:
                return json.loads(b"".join(chunks).decode("utf-8"))
            except json.JSONDecodeError:
                continue
    finally:
        s.close()
    return json.loads(b"".join(chunks).decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-c", "--code", help="inline python to run in the sim")
    ap.add_argument("-f", "--file", help="path to a python snippet to run")
    args = ap.parse_args()
    if not args.code and not args.file:
        ap.error("need -c CODE or -f FILE")
    code = args.code if args.code else open(args.file).read()
    try:
        resp = send(code)
    except Exception as e:
        print("CLIENT_ERROR:", repr(e))
        return 2
    inner = resp.get("result", resp) if isinstance(resp, dict) else resp
    status = (inner.get("status") if isinstance(inner, dict) else None)
    if status is None and isinstance(resp, dict):
        status = resp.get("status")
    print("STATUS:", status)
    for key in ("stdout", "stderr", "message", "traceback"):
        val = None
        if isinstance(inner, dict) and inner.get(key):
            val = inner[key]
        elif isinstance(resp, dict) and resp.get(key):
            val = resp[key]
        if val:
            print(f"---- {key} ----")
            print(val if isinstance(val, str) else json.dumps(val, indent=2))
    return 0 if status == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
