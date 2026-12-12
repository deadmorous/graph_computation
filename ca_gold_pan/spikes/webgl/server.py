"""WebGL spike: a tiny local server for index.html (vibes/000003_scanner-plan.md, M5 spike).

    build/release/ca_gold_pan/python/ca_gold_pan --help    # (the launcher sets PYTHONPATH)
    PYTHONPATH=... python ca_gold_pan/spikes/webgl/server.py [--port 8765] [--once]

Endpoints (all JSON):
    GET  /api/case?run=SCAN:INDEX[&size=WxH]        a scan's run (optionally at another size)
    GET  /api/case?synthetic=N&size=WxH&seed=S[&count_self=1]
                                                     a random rule and field with N states
    POST /api/check {case, steps, field}             compares the page's field after `steps`
                                                     steps with the C++ reference (ca::step)
    GET  /api/suite                                  the cases of the automatic run (?auto=1)
    POST /api/report {...}                           prints the page's report (--once: exits)

A case: {label, code, state_count, count_self, table (NoChange = 255), width, height,
field (base64, row-major uint8)}. The page computes; the server only provides inputs and
checks results.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

import _ca_gold_pan as core

from ca_gold_pan import run as run_mod
from ca_gold_pan.scan import ScanDir
from ca_gold_pan.store import RecipeStore

HERE = Path(__file__).resolve().parent
NO_CHANGE = 255

SUITE = {
    "checks": [   # [case query, steps]: the page's field must equal C++ after `steps`
        ["run=example-rules:3500", 1000],                    # 5n, fill-uniform, 64x64
        ["run=example-rules:3500&size=1024x1024", 1000],
        ["synthetic=2&size=1024x1024&seed=1", 1000],
        ["synthetic=10&size=1024x1024&seed=2&count_self=1", 1000],
        ["synthetic=254&size=1024x1024&seed=3", 1000],
        ["synthetic=254&size=1000x600&seed=4&count_self=1", 500],   # not a power of two
        ["synthetic=3&size=1x7&seed=5", 50],                          # degenerate torus
    ],
    "benchmarks": [   # [case query, steps]: steps/s without display
        ["synthetic=2&size=1024x1024&seed=1", 2000],
        ["synthetic=10&size=1024x1024&seed=2", 2000],
        ["synthetic=254&size=1024x1024&seed=3", 2000],
        ["synthetic=10&size=2048x2048&seed=2", 1000],
        ["synthetic=10&size=4096x4096&seed=2", 300],
    ],
}


def _size(text: str) -> tuple[int, int]:
    w, h = run_mod.parse_size(text)
    return w, h


def make_case(query: dict[str, str]) -> tuple[dict, np.ndarray]:
    """(case without the field, field) for a query."""
    if "run" in query:
        name, _, index = query["run"].rpartition(":")
        run = ScanDir(name).spec.run_at(int(index))
        width, height = _size(query["size"]) if "size" in query else (run.width, run.height)
        store = RecipeStore()
        n, count_self, table = core.parse_rule_code(run.rule.code)
        field = core.initial_state(store.resolved_text(run.recipe_id), width, height,
                                   run.seed, n)
        label = (f"{query['run']} {run.rule.code} {run.recipe_name or run.recipe_id[:12]} "
                 f"{width}x{height} seed {run.seed}")
        code = run.rule.code
    else:
        n = int(query["synthetic"])
        width, height = _size(query.get("size", "256"))
        seed = int(query.get("seed", "1"))
        count_self = query.get("count_self", "0") == "1"
        rng = np.random.default_rng(seed)
        table_size = core.required_map_size(n, count_self)
        table = rng.integers(0, n, table_size).astype(np.uint8)
        table[rng.random(table_size) < 0.1] = NO_CHANGE
        field = rng.integers(0, n, (height, width)).astype(np.uint8)
        code = core.rule_code(n, count_self, table)
        label = f"synthetic {n} states{' (self)' if count_self else ''} {width}x{height}"
    case = {"label": label, "code": code, "state_count": int(n), "count_self": bool(count_self),
            "table": [int(v) for v in table], "width": width, "height": height}
    return case, np.ascontiguousarray(field, dtype=np.uint8)


class Handler(BaseHTTPRequestHandler):
    once = False

    def log_message(self, fmt, *args):
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value, status: int = 200) -> None:
        self._send(status, json.dumps(value).encode(), "application/json")

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        try:
            if url.path in ("/", "/index.html"):
                self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/api/case":
                case, field = make_case(query)
                case["field"] = base64.b64encode(field.tobytes()).decode()
                self._json(case)
            elif url.path == "/api/suite":
                self._json(SUITE)
            else:
                self._send(404, b"not found", "text/plain")
        except Exception as e:    # a spike: report everything to the page
            self._json({"error": f"{type(e).__name__}: {e}"}, 400)

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        try:
            if url.path == "/api/check":
                case, field = make_case(dict(urllib.parse.parse_qsl(data["case"])))
                t = time.perf_counter()
                expected = core.step_field(case["code"], field, int(data["steps"]))
                cpu_seconds = time.perf_counter() - t
                got = np.frombuffer(base64.b64decode(data["field"]), np.uint8)
                got = got.reshape(expected.shape)
                diff = np.argwhere(got != expected)
                self._json({"equal": len(diff) == 0, "mismatches": int(len(diff)),
                            "first": diff[0].tolist() if len(diff) else None,
                            "cpu_seconds": cpu_seconds,
                            "cpu_steps_per_second": int(data["steps"]) / cpu_seconds})
            elif url.path == "/api/report":
                print(json.dumps(data, indent=1), flush=True)
                self._json({"ok": True})
                if self.once:
                    threading.Thread(target=self.server.shutdown).start()
            else:
                self._send(404, b"not found", "text/plain")
        except Exception as e:
            self._json({"error": f"{type(e).__name__}: {e}"}, 400)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--once", action="store_true", help="exit after the first report")
    args = parser.parse_args()
    Handler.once = args.once
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"http://127.0.0.1:{args.port}/   (?auto=1: checks + benchmarks)", file=sys.stderr)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
