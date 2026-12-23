# Experiment-status page

[`docs/status.html`](../status.html) shows the hw-rapo experiment pipeline as one self-contained page: the
README stages 0–7 and round 3, each expanded to its `gates/experiments` directories and the planned round 3
items, 37 nodes in all. Click a box for its side panel: status, date, PR, numbers, question and links, in
Korean or English. The page is generated; do not edit it by hand.

| File | Role |
|---|---|
| `nodes.yaml` | The manifest: every node (parent, status, ko/en label, question and note, its files, the JSON fields it shows, links) and the extra edges with their ko/en reason |
| `build.py` | Writes `docs/status.html` from the manifest, the result files and git history |
| `check.py` | Builds twice, compares with the committed page and checks it (rules below) |
| `../../gates/tests/test_status_page.py` | Runs `check.py` inside the gates unit tests, under 60 s |

All three scripts use the Python 3 standard library only. `nodes.yaml` is read by a strict parser of a
small YAML subset (no PyYAML), which rejects an unknown key, a missing `ko` or `en` string, a bad status or a
duplicate id with its line number.

## Rebuild and check

```bash
python3 docs/status/build.py           # writes docs/status.html
python3 docs/status/check.py           # exit 0, or one line per failure naming its rule
python3 docs/status/build.py --node-table   # the table below, for pasting after a manifest change
```

The build needs a full clone (node dates come from the commits on HEAD; each git call has a 30 s timeout).
It never reads `origin/main` or any other remote ref, so the same checked-out commit always gives the same bytes.

## Rule for every later round 3 PR

**Each PR that adds a round 3 result updates `docs/status/nodes.yaml` and rebuilds the page in the same PR**:
set the item's status from `planned` to `done`, write the PR's own number as `pr`, add the JSON fields it should show under `numbers`, add its
directory (`dir`, `files`) and links, then run `python3 docs/status/build.py`, commit `docs/status.html` and run
`python3 docs/status/check.py`. The page test runs with the gates suite (`cd gates && python3 -m unittest
discover -s tests`), so a result without a page update fails it with the message to rebuild. The round 3 parent
turns `done` only when all six items are done. `results/round3.seed.yaml` is not changed for this.

A new `gates/experiments/r3_<item>_*` directory belongs to that item's node (`c3`, `c4`, `c2`, `c1`, `n2`,
`pragma` → pilot) and `r3_acceptance` to the round 3 parent, so the node count stays 37.

## What the page shows

- **Status** is set by hand in `nodes.yaml` and enforced by `check.py`: *done* = its listed result files exist;
  *stub* = its `gates/README.md` §1 row says stub and the directory has no `results/`; *not run* = the directory
  has `gen_jobs.py` and no `results/`, with a ko/en note giving the reason; *planned* = a round 3 item whose own
  result files are absent; *in progress* = only the round 3 parent, while any of its six items is not done.
  Stub, not run and planned nodes show no numbers.
- **Numbers** come only from the fields named in `nodes.yaml`, in `results/*.json[l]` or
  `gates/experiments/*/results/*.json[l]`. A path is split on `/`; `[key=value,...]` picks the one list element
  whose fields match; `op: len` takes a length. A file that does not parse, a missing path or a value that is not
  a finite number fails the build with rule NUM. A node without JSON links its `summary.md` (or its report).
  No verdict words, numbers only.
- **Date** = the latest commit on HEAD touching the node's own files (results, Seed, experiment directory; never
  `docs/` or the top READMEs).
- **PR** is written by hand as `pr` in `nodes.yaml`: the earliest merged PR that added any of the node's files,
  left out (`—`) for planned items and for nodes whose files all predate PR #1. A round 3 PR writes its own
  number before it is merged. `check.py` verifies a written number only once its `Merge pull request #N` commit
  is in `git log --first-parent HEAD`: it must then be the earliest such merge adding any of the node's files.
  On the PR's own branch the number is not checked yet.
- **Edges**: the `gates/README.md` §2 DAG (dashed where the DAG marks an optional input), the round 3 order
  C3 → C4 → C2 → C1 → N2 → pilot, and the extra edges listed in `nodes.yaml`, each with the result that feeds the
  next node. `check.py` rejects an extra edge that duplicates or reverses a DAG edge or closes a cycle. A stage
  contains its experiments; that is drawn as grouping, not as edges.
- **Layout**: the diagram is its own scroll container and the side panel docks to its right (440px), so it never
  covers a node; opening it narrows the diagram and scrolls the clicked node and its highlighted neighbourhood into
  view. Below 900px the panel is a bottom sheet (55vh) under the diagram. The legend sits in its own box.
- **Hover**: hovering or focusing a node highlights everything upstream of it (orange `#ea580c`, it feeds this
  node) and downstream (teal `#0d9488`, it depends on this node) over all edge kinds, and dims the rest; a stage
  title does the same for all its experiments. A clicked node keeps its highlight while its panel is open. The
  adjacency is embedded as sorted JSON (`script#graph`), and each panel shows the upstream and downstream counts,
  both computed at build time; `check.py` (EDGE) compares them with the edges.

## Check rules

Each failure line of `check.py` starts with its rule.

| Rule | Checks |
|---|---|
| NUM | Every number on the page equals the named JSON field (re-read by `check.py`), from an allowed file |
| LINK | Every GitHub link points to a file or directory in the committed tree, or to a PR written in `nodes.yaml`; no other assets |
| NODE | Exactly 37 nodes; the table below matches `nodes.yaml` and `git ls-tree HEAD gates/experiments/` |
| EDGE | The drawn edges are exactly the DAG, the round 3 order and the listed extra edges; no cycle |
| STATUS | Each status follows its rule above |
| TEXT | Every label and note has Korean and English text; nothing outside a ko/en pair except numbers, ids, dates and paths; no verdict words |
| PANEL | Every node has a panel with the six keys status, date, PR, numbers, question, links (`—` when blank) |
| STYLE | Soople Design tokens in the page CSS: ink `#020024` on cream `#FAF9F6`, borders only top and left, 0-blur shadows, radii ≤ 5px, NanumSquare Neo and IBM Plex Mono from a CDN with system fallbacks, body line-height 2.1 |
| README | `README.md` and `README.ko.md` Status sections have the round 3 row and link this page and the round 3 Seed |
| PR | A written PR whose merge is on HEAD is the earliest merge adding the node's files; a blank one has no such merge; the panel shows it |
| STALE | Two builds are identical and equal the working-tree and committed `docs/status.html` |

## Design

Soople Design System (2026-10): ink `#020024` text and lines on cream `#FAF9F6`, neutral gray `#C4C4C4`,
borders only on the top and left, hard offset shadows with 0 blur, near-zero radii (pills 5px), body
line-height 2.1. Fonts load from CDNs only: NanumSquare Neo from Naver
(`https://hangeul.pstatic.net/hangeul_static/css/nanum-square-neo.css`) and IBM Plex Mono from Google Fonts;
offline the page falls back to the system sans-serif and monospace fonts. Status colours: done `#16a34a`,
in progress `#2563eb`, planned `#7c3aed`, stub `#ca8a04`, not run `#374151`.

## Node table

Stages 0 and 7 own no directory. `probe` is `gates/probe`, not an experiment directory. Each of the 21
`gates/experiments` directories other than `r3_*` sits under the stage whose README Status row and
`gates/HANDOFF.md` row name it: stage 2 holds the pass gates G0, G-noise, G-proxy and the unrun G1, G-motif,
G-crash, G-impl; stage 3 holds Gate A, E3 and its scoring; stage 6 holds Gates 1–4 and the later gate plan
(Gate B, Gate C, Gate D, H2), which follows Gate A and E3 in the §2 DAG. Planned round 3 items list the result
files the round 3 Seed names and the directory it will add.

| id | parent | directory or files |
|---|---|---|
| `s0` | — | `gates/probe/ASSUMPTIONS_RESOLVED.md` |
| `probe` | `s0` | `gates/probe` |
| `s1` | — | `results/transfer_hlsyn_internal.json`, `results/hlsyn_sweep_results.json` |
| `t1` | `s1` | `gates/experiments/t1_hlsyn_internal` |
| `s2` | — | `gates/common/report_notes/gates.md` |
| `g0` | `s2` | `gates/experiments/g0_e0a_injection` |
| `g3` | `s2` | `gates/experiments/g3_noise_floor` |
| `g5` | `s2` | `gates/experiments/g5_adpcm_crash_min` |
| `g2` | `s2` | `gates/experiments/g2_proxy_validity` |
| `g1` | `s2` | `gates/experiments/g1_e1_survival` |
| `g4` | `s2` | `gates/experiments/g4_order_motifs` |
| `g6` | `s2` | `gates/experiments/g6_impl_check` |
| `s3` | — | `results/transfer_e3.json`, `results/transfer_e3_measurements.jsonl` |
| `ga` | `s3` | `gates/experiments/ga_gate_a_baselines` |
| `e3` | `s3` | `gates/experiments/e3_transfer` |
| `t2` | `s3` | `gates/experiments/t2_e3` |
| `s4` | — | `results/transfer_cross.json`, `results/transfer_cross_measurements.jsonl`, `results/transfer_cross_proposals.json` |
| `t3` | `s4` | `gates/experiments/t3_cross` |
| `s5` | — | `results/TRANSFER_REPORT.md`, `results/transfer.seed.yaml` |
| `acceptance` | `s5` | `gates/experiments/acceptance` |
| `s6` | — | `results/NSGA2_REPORT.md`, `results/nsga2.seed.yaml` |
| `n1` | `s6` | `gates/experiments/n1_cache_select` |
| `n2` | `s6` | `gates/experiments/n2_set_search` |
| `n3` | `s6` | `gates/experiments/n3_warm_start` |
| `n4` | `s6` | `gates/experiments/n4_objectives` |
| `gb` | `s6` | `gates/experiments/gb_gate_b_oracle` |
| `gc` | `s6` | `gates/experiments/gc_full_hvr` |
| `gd` | `s6` | `gates/experiments/gd_break_even` |
| `h2` | `s6` | `gates/experiments/h2_sched_boundary` |
| `s7` | — | `results/vitis-container.seed.yaml`, `results/vitis_container_gate.json`, `results/vitis_container_verification.json`, `results/vitis_container_baseline.json` |
| `r3` | — | `results/round3.seed.yaml`, `results/ROUND3_REPORT.md` |
| `r3_c3` | `r3` | `gates/experiments/r3_c3_feasible` |
| `r3_c4` | `r3` | `results/impl_check.json`, `gates/experiments/r3_c4_impl` |
| `r3_c2` | `r3` | `results/seeds_stencil.json`, `gates/experiments/r3_c2_seeds` |
| `r3_c1` | `r3` | `results/genome_probe.json`, `gates/experiments/r3_c1_genome` |
| `r3_n2` | `r3` | `results/perm_control.json`, `gates/experiments/r3_n2_perm` |
| `r3_pilot` | `r3` | `results/pragma_pilot.json`, `results/pragma_placement.json`, `gates/experiments/r3_pragma_pilot` |
