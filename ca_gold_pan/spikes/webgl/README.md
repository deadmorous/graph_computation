# WebGL spike: stepping sum rules in a browser

A throwaway experiment for M5 of `vibes/000003_scanner-plan.md`: can a web page run our
cellular automata natively, exactly and fast enough (1024² at hundreds of steps per second,
up to 254 states)? Results are in the plan's Progress (2026-12-12, M5 spike).

- `index.html`: WebGL2. The field is two `R8UI` textures; a fragment shader per step sums
  the 3×3 torus neighbourhood with `texelFetch` and looks the sum up in the rule table, an
  `R8UI` texture 256 wide (the 1D table wrapped into rows: WebGL2 guarantees only 2048 texels
  per side, 254 states need 2278 entries). A second shader maps states to colours.
- `server.py`: serves the page, the inputs (a scan's run, at its size or another one, or a
  random rule and field with N states) and checks the page's field after n steps against
  C++ (`_ca_gold_pan.step_field`, i.e. `ca::step`).

```bash
export PYTHONPATH=ca_gold_pan/python:build/release/ca_gold_pan/python/module
.venv/bin/python ca_gold_pan/spikes/webgl/server.py      # then open http://127.0.0.1:8765/
```

In the page: a case query (`run=example-rules:3500`, `run=example-rules:3500&size=1024x1024`,
`synthetic=254&size=1024x1024&seed=3`), Load, Play, steps per frame, Verify (1000 steps
against C++). `?auto=1` runs the checks and benchmarks of `server.py`'s `SUITE` and posts a
report that the server prints (`--once`: then exits); headless, e.g.:

```bash
google-chrome --headless=new --user-data-dir=/tmp/x --ignore-gpu-blocklist \
    --use-gl=angle --use-angle=gl "http://127.0.0.1:8765/?auto=1"
```

On a hybrid-graphics laptop Chrome uses the integrated GPU unless told otherwise (for NVIDIA
with PRIME: `__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia`).
