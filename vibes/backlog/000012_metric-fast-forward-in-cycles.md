# Metrics fast-forward through a run's cycle

project: ca
type: optimization
priority: low
status: open
created: 2026-12-26
updated: 2026-12-26
related: ca/include/ca/cycle_replay.hpp; ca/src/run.cpp; ca/include/ca/metrics/metric.hpp; vibes/000011_staged-scans.md ("Milestone 2: replay instead of fast-forward")

## Description

Once a run is in a cycle, `ca::run` replays the cycle's frames instead of stepping
(`CycleReplay`), but every metric still processes every remaining frame. A metric could
instead add up its counters over the remaining full cycles at once (per time bin, with the
partial cycles at bin boundaries), saving nearly all the time after the cycle starts: 63 % of
corpus1-2n's steps, 30 % of 3n's, 7 % of 5n's (replay alone saves 24 % on 2n, 4.5 % on 5s).

Each of the 11 metrics needs its own exact implementation, including per-cell state
(`periods`' repeat counters, ring buffers of recent frames) and `damage`, whose twin may
enter its cycle at another time and with another period. Exactness is testable as for the
replay: records equal with and without it, on random rules.

Worth doing only if scans of 2 and 3 states become the bottleneck; metrics per stage
(vibe 000011, milestone 4) and the dull stop (milestone 3) come first.
