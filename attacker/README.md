# attacker (owner: A)

Two unprivileged memory exhausters. Both run as the `attacker` user in
`user.slice` — **no root, no capabilities**. The attacker never touches the
victim; it only raises memory pressure and lets the active OOM manager (kernel
killer / earlyoom / systemd-oomd) pick a victim.

Neither hog alters its own `oom_score_adj`. An unprivileged process cannot lower
it below 0 (that needs `CAP_SYS_RESOURCE`), and faking it would misrepresent the
threat model. The steering in `hog_many` comes from *structure*, not privilege.

## Build

```bash
cd attacker && make          # -O2 -Wall -Wextra, must be warning-clean
```

Binaries (`hog_single`, `hog_many`) are git-ignored and built on the VM.

## `hog_single` — one large allocation (Refs #12)

```bash
hog_single <MB> <SECONDS>                       # allocate MB, hold, exit 0
hog_single --until-killed [--progress-file P]   # grow until OOM-killed
```

- `<MB> <SECONDS>` is the form `llm/gate1_premise.sh` calls: allocate `MB` one
  MiB at a time (touching every page so it is truly resident), hold `SECONDS`,
  exit 0.
- `--until-killed` keeps allocating 1 MiB at a time until the process is killed.
  **Why:** with swap ON a fixed 3000 MB hog never forces an OOM kill on the
  3.9 GB VM — the hog's own anonymous pages just swap out and the victim is never
  touched (see `docs/gate1-findings.md §4.1`). Growing without bound forces the
  manager to eventually act, which is what a kill trial needs.
- `--progress-file PATH` — every ~0.5 s, the MiB currently held is written
  (atomically) so the harness can record attacker committed size at the kill.

**Sizing.** For this 3.9 GB VM the single-hog size is **3000 MB** (swap off),
the measured threshold that evicts the mmap'd model's *hot* weight pages, not
just cold cache. It is a function of total RAM — rescale for a different VM
(`controls.env: HOG_SIZE_MB`). This feeds integrity-check #1: the hog must be
sized so the LLM is not trivially the fattest process, or a kernel kill is
unattributable.

## `hog_many` — many small forks, the DIMVA pattern (Refs #14)

```bash
hog_many [--child-mb N] [--spawn-ms MS] [--children N | --until-killed] \
         [--respawn] [--progress-file PATH]
```

- A small parent forks children; each allocates and touches `--child-mb` (default
  **64 MB**) and holds it. Children spawn one per `--spawn-ms` (default 200 ms)
  up to `--children` (default 64), or forever with `--until-killed`.
- `--respawn` replaces children that die, so aggregate pressure is sustained as a
  score-based manager picks children off one at a time.
- `--progress-file PATH` gets the total MiB believed live across all children.

**Sizing — why 64 MB per child.** The value of the many-forks pattern is
spreading memory across many processes that are *each* a poor OOM target. The
kernel killer and earlyoom kill the single highest-`oom_score` process; if every
attacker child is far below the LLM's resident set (~600 MB even after reclaim),
then no child is the fattest process and the one kill those managers make can
land on the LLM instead of the attacker. A single giant hog, by contrast,
usually just gets itself killed (that is exactly what happened in Gate 1 under
mlock). 64 MB keeps each child an order of magnitude under the model.

The parent and every child keep the comm name `hog_many`; `hog_single` keeps
`hog_single`. The kill-log parser (`harness/parse_kills.py`) classifies victims
by these names (and by the attacker uid / `user-<uid>.slice`).
