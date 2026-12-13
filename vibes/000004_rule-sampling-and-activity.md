# What random sum-based rules do, and how to sample them

- Created: 2026-12-13
- Kind: finding (a pilot measurement) and open question (how to sample rule spaces of 3+
  states). Context: `vibes/000003_scanner-plan.md`, M6 (first corpus).

## The pilot

2000 rules each of `sum9-uniform/v1` 3n, 4n, 5n (canonical), from fill-uniform and patch-5
(+ `~flip`), 64², 1000 steps, one seed: 24 000 runs, ~600 runs/s. Activity is the mean over
the last quarter of the run (`tail_mean(activity, 0.25)`), from fill-uniform:

| | 0 | < 0.01 | < 0.05 | < 0.2 | >= 0.2 |
|---|---|---|---|---|---|
| 3n uniform (2000) | 156 | 233 | 109 | 59 | 1443 (72 %) |
| 4n uniform (2000) | 46 | 71 | 22 | 26 | 1835 (92 %) |
| 5n uniform (2000) | 16 | 19 | 6 | 4 | 1955 (98 %) |
| example rules, hand-picked (342) | 67 | 95 | 40 | 59 | 81 (24 %) |

The catalog's first guesses (`is_frozen`, `is_noise`) call 28 / 36 / 46 % of the runs noise
(3n / 4n / 5n); much of the rest is high-activity too.

**The share of NoChange entries in a table drives activity.** By that share (`-` entries of
the code, from fill-uniform; "mid" = activity in [0.001, 0.2]):

| | share 0–0.2 | 0.2–0.4 | 0.4–0.6 |
|---|---|---|---|
| 3n: rules / mid / >= 0.2 | 696 / 8.5 % / 86 % | 1096 / 19 % / 70 % | 206 / 40 % / 37 % |
| 4n | 850 / 1.4 % / 97 % | 1113 / 7.9 % / 89 % | 37 / 22 % / 65 % |
| 5n | 1376 / 0.4 % / 99 % | 623 / 3 % / 95 % | 1 |

`sum9-uniform/v1` makes each entry NoChange with probability 1/(N+1), so the share
concentrates around 0.25 / 0.2 / 0.17 and high shares are rare, more so for larger N.

## Caveats (the user, 2026-12-13)

- NoChange was added ad hoc, to express Conway's rule. That it matters this much is a
  surprise, and a reason to study rule families rather than to steer by this one feature
  right away.
- Calling the NoChange share "Langton's λ" is too bold. λ (Langton 1990) is the fraction of
  table entries not mapping to a quiescent state; NoChange is different (it keeps whatever
  the cell is), and λ itself has been disputed as a predictor of complex behaviour (Mitchell,
  Hraber, Crutchfield 1993).
- Activity from fill-uniform is not interestingness: fractal fillers make noise from a random
  field and are interesting from a single pixel. A sampler biased towards low activity from
  random fields could miss them; scans need the pixel-type starts, and judgments must not
  rest on fill-uniform runs alone.

## What others did (a first search, 2026-12-13)

- **Langton's λ, the "edge of chaos"**, and its critique: Mitchell, Hraber, Crutchfield,
  "Revisiting the edge of chaos" (1993): evolved rules did not cluster at critical λ.
  <https://arxiv.org/abs/adap-org/9303003>
- **Wuensche**, "Classifying cellular automata automatically" (1998): ordered / complex /
  chaotic rules separated by the variance of input entropy over time (the frequency of
  table lookups); applied to k-totalistic multi-value rules, found glider rules such as the
  3-value hexagonal "beehive" rule. Also the Z parameter (computed from the table only),
  which correlates only approximately. <https://users.sussex.ac.uk/~andywu/downloads/papers/cplex.pdf>,
  <https://www.ddlab.com/downloads/papers/v3-glider-dynamics.pdf>
  - Our analogue: the distribution of sums (table entries) used over time. Cheap to
    measure; a candidate metric.
- **Eppstein**, "Which Life-like systems have gliders?" and "Searching for spaceships":
  gliders are not rare among Life-like (outer totalistic, 2-state) rules; dedicated search
  programs find them. <https://ics.uci.edu/~eppstein/ca/>, <https://arxiv.org/abs/cs/0004003>
- **Diversity search**: Reinke et al., "Intrinsically motivated discovery of diverse
  patterns in self-organizing systems" (ICLR 2020, IMGEP on Lenia), and Flow-Lenia follow-ups:
  exploring towards new behaviours in a learned behaviour space instead of sampling
  parameters uniformly. <https://arxiv.org/abs/1908.06663>, <https://arxiv.org/abs/2505.15998>
- **ASAL** (Kumar, ..., Ha, 2024): vision-language foundation models score simulation videos
  to find target phenomena, open-ended novelty and diverse maps; finds Life-like rules as
  open-ended as Life. <https://arxiv.org/abs/2412.17799>
- **Cisneros, Sivic, Mikolov** (2021): coarse-graining large CA to find behaviour at several
  scales. <https://arxiv.org/abs/2104.01008>
- A 2021 Berkeley report (Q. Liao) on automatic detection of interesting CA: uniform random
  transitions are almost always disordered; a learned complexity measure still found ~10 %
  interesting rules. <https://www2.eecs.berkeley.edu/Pubs/TechRpts/2021/EECS-2021-150.pdf>

Read from search summaries only so far; the papers themselves are still to read.

## Open questions

- Other rule families for N >= 3: tables with structure (monotone in the sum, "growth" rules,
  rules close to known good ones, outer-totalistic tables), families defined by the
  NoChange share or by quiescence, or the share drawn per rule. Which give more interesting
  runs per run, judged by marks, not by activity?
- An input-entropy metric (Wuensche) in `ca::metrics`.
- Diversity search (IMGEP-style, QD) once metrics mean something (after M6 marks).
