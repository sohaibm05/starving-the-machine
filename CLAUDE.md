# CLAUDE.md — Starving the Machine

Context for Claude Code working on this repo. Read this before writing code.
The full proposal is in `docs/proposal.pdf`; this file is the working summary.

## What this project is

A research project for a university course (Applied OS, Cyber Defense and AI
Agents). Group of two. **Due Nov 26, 2026, 11:59pm.** Graded out of 30: report
(8), code + README (7), viva (10), presentation + demo (5).

**Research question.** For a local LLM whose weights are loaded by memory
mapping, and a co-located rule-based security monitor, how do three Linux
out-of-memory managers — the kernel OOM killer, earlyoom, and systemd-oomd —
differ as attack surfaces when an unprivileged process induces memory pressure?
For each protection (`oom_score_adj`, systemd's `ManagedOOMPreference`, cgroup v2
`memory.low`/`memory.min`, and `mlock`), what is the trade-off between resisting
the attack and the LLM's inference latency (tokens/sec)?

This builds on Bossi et al., "Linux Hurt Itself in Its Confusion" (DIMVA 2025),
which showed an unprivileged process can steer the **kernel** OOM killer into
killing a chosen victim. We do NOT rediscover that. The new angles are: the
memory-mapped LLM as victim, three managers compared head-to-head, and the
protection-vs-latency trade-off.

## Threat model (this fixes everything else)

- LLM + security monitor run as a **service user** in `system.slice` (a systemd
  service unit).
- Attacker is a **different unprivileged user** in `user.slice` — no admin
  rights, no capabilities.
- Cross-user by design. If the attacker shared the LLM's user it could just
  `kill -9` the model and the whole OOM angle is moot. Never collapse this to a
  single-user setup.

## The mechanism (and the trap in it)

llama.cpp maps the weight file read-only, so the weights are **clean file-backed
pages**: under memory pressure the kernel can evict them and re-fault from disk,
no swap. The kernel badness score uses `get_mm_rss` (file + anon + shmem), so
resident mapped pages DO count — the model is not invisible to the kernel killer.

The subtle effect, which is the actual mechanism:
- Under pressure the kernel reclaims the LLM's clean pages first, which **shrinks
  its resident set and LOWERS its oom_score**, and forces re-faults that **slow
  inference**.
- `mlock` pins the pages: removes both effects — fast inference, but a large
  fixed resident set that **raises oom_score**.

**The trap (important for anyone reasoning about results):** the kernel killer
and earlyoom pick the *highest* oom_score. So reclaim makes the mmapped LLM a
*harder* target for those two, not easier. The DoS story holds most cleanly via
**systemd-oomd**, which picks the cgroup with the most reclaim (pgscan) activity,
not the highest score. Expect mmap to possibly *protect* the LLM under the
score-based managers and *expose* it under oomd. If the data shows that, it's a
finding, not a bug.

## The three managers

| Manager | Trigger | Victim signal | Kills |
| --- | --- | --- | --- |
| Kernel OOM killer | hard OOM condition | highest `oom_score` | one process |
| earlyoom | polls free mem/swap ~10x/s, threshold | highest `oom_score` (same) | one process |
| systemd-oomd | cgroup v2 PSI stall over limit | most-pgscan descendant cgroup | a whole cgroup |

- Kernel killer is always the backstop; it cannot be turned off. Each run has at
  most one userspace daemon + the kernel killer. Log which actually did the kill.
- earlyoom `--avoid REGEX` matches the process comm name and subtracts 300 from
  its oom_score.
- systemd-oomd is opt-in: only monitors a unit if `ManagedOOMMemoryPressure=kill`
  or `ManagedOOMSwap=kill` is set. Needs systemd + cgroup v2 + PSI + usually swap.

## The protections (they do NOT map 1:1 to managers)

| Protection | Steers | Note |
| --- | --- | --- |
| `oom_score_adj` | kernel killer + earlyoom | oomd ignores it |
| `ManagedOOMPreference=avoid/omit` | oomd only | ownership rule is version-dependent (see checks) |
| earlyoom `--avoid` | earlyoom only | comm-name regex |
| cgroup `memory.low`/`memory.min` | reclaim protection | kernel killer + earlyoom ignore for victim selection; raises oom_score; lowers pgscan (helps under oomd). Test ONE of low/min. |
| `mlock` the weights | — | fast inference, raises oom_score; cuts the LLM cgroup's pgscan |

## Experimental design

One independent-variable grid, run in a VM from an identical snapshot each run.
The two victims (LLM, monitor) both run every trial — who dies is an **outcome**,
not a grid factor.

Grid: 3 manager configs × ~5 protections × 2 attack strategies × 2 swap settings,
plus a cgroup-topology toggle on the oomd cells only (~50–70 cells once
non-applicable combos are dropped: `ManagedOOMPreference` is oomd-only, `--avoid`
is earlyoom-only). If too large, restrict topology to one comparison and drop
repeats on less decisive cells. **Trim order if overrunning: cut the oomd
topology toggle to one comparison BEFORE cutting repeat count** — repeats protect
the kill-rate confidence intervals.

- **Manager configs:** kernel killer alone; earlyoom + kernel killer; oomd +
  kernel killer.
- **Protections:** none (baseline); `oom_score_adj` on victim; `ManagedOOMPreference`
  (oomd) / earlyoom `--avoid`; cgroup `memory.low` or `min`; `mlock`.
- **Attack strategies:** one large hog; many small processes (DIMVA pattern).
  Both run as the attacker user in `user.slice`.
- **Cgroup topology (a variable, not a constant):** victim-slice-only monitoring
  vs both slices. If only `system.slice` is monitored and the attacker is in
  `user.slice`, oomd can never pick the attacker.

**Dependent variables, every run:** who was killed (dmesg for kernel killer,
daemon journal otherwise); kill rate (fraction of N repeats where victim died
first); time-to-kill; attacker peak RSS at kill; LLM tokens/sec under each
protection.

**Controls, fixed + recorded:** kernel version; systemd version;
`vm.overcommit_memory` + ratio; swap size (on/off — DIMVA found swap changes
feasibility); total VM RAM; model file + quantization. Every data point is a
median of repeated runs from a clean snapshot; report the run count.

## Hypotheses (each with its falsifier)

- **H1** Under defaults, an unprivileged hog makes ≥1 manager kill the mmapped
  LLM instead of the hog. *Falsified if every manager kills the hog first in all
  runs.*
- **H2** The three managers differ in how easily they're steered (kernel + earlyoom
  share the oom_score signal; oomd uses pgscan). *Falsified if all three behave
  identically.*
- **H3** `mlock` inverts across managers: raises oom_score (worse under kernel +
  earlyoom) but cuts the LLM cgroup's pgscan (better under oomd). *Falsified if
  mlock moves kill rate the same direction under all three.*
- **H4** No single protection defends against all three managers. *Falsified if one
  protection stops the kill under all three at no meaningful latency cost.*
- **H5** Reclaiming the LLM's clean pages measurably lowers tokens/sec vs the mlock
  baseline. *Falsified if tokens/sec is statistically unchanged.*

A fired falsifier is a reportable finding, not a failure.

## What to build (four components + harness)

1. **`llm/`** (owner B) — llama.cpp, small quantized model (1–3B Q4 GGUF) on CPU,
   no GPU. Two load modes: plain `mmap`, and `mmap`+`mlock`.
2. **`monitor/`** (owner B) — small rule-based watcher reading the model's process
   stats; a victim, not a defense. Tiny process → rarely dies under kernel/earlyoom;
   "blinds the defense" realistically only under oomd if it shares the LLM's cgroup.
3. **`attacker/`** (owner A) — two unprivileged exhausters: single-alloc hog;
   launcher forking many small children. C or Python, no root, no capabilities.
4. **`harness/`** (owner A) — per grid cell: snapshot VM clean → set controls →
   start LLM + monitor → measure baseline tokens/sec → launch attacker → record
   who died + when from the kill log → write one result row. Repeat N, report
   medians. Per-run timeout; record "no kill" as a valid outcome.

Nothing here needs kernel programming — all managers/protections are stock Linux
configured from userspace. Keep it that way; it's what makes a two-person,
~3-week build feasible.

## Environment constraints (do not ignore)

- **Full Ubuntu VM, NOT WSL2.** systemd-oomd needs systemd + cgroup v2 + PSI,
  flaky/absent on WSL. Disable dynamic memory/ballooning, fix vCPU count, give
  ~4–6 GB RAM so pressure is cheap to reach. Pinned sizing for our host (i7
  laptop, 16 GB): 4 GB VM, 4 vCPUs, CPU-only inference — see `docs/sizing.md`.
- OOM timing is noisy — always repeat from a clean snapshot, report medians,
  never single runs.
- Fix and document `vm.overcommit_memory` and swap up front.
- `mlock` needs `LimitMEMLOCK=infinity` in the service unit, or `--mlock` can
  partially fail — check `VmLck` in `/proc/PID/status` every run.
- The kernel-killer arm can livelock under heavy file-page thrashing — add a
  per-run timeout, record "no kill" as valid.
- Cheaper than full VM restore between repeats: drop caches + restart services in
  a fresh cgroup.
- Run `apt upgrade`, record the exact systemd package version, confirm
  CVE-2026-15059 (oomd varlink path-traversal kill) is patched — an unpatched
  oomd contaminates the oomd results. That CVE is a *different* attack class
  (direct kill, not steering via pressure); cite it as related work only.

## Integrity checks that MUST happen (easy to skip, fatal if skipped)

1. **Sizing** — pick VM RAM / model / hog so the LLM is NOT trivially the fattest
   process. Otherwise a kernel kill is unattributable: you can't tell steering
   from "the OOM killer worked as designed."
2. **Not-biggest-process control run** — at least one run where the LLM is
   demonstrably not the largest resident process. If it still dies, that's
   steering.
3. **Confirm oomd victim selection** — verify oomd kills the *most-pgscan
   descendant cgroup*, not the hog's. Check `src/oom/oomd-util.c`. If it's killing
   the hog's cgroup, the oomd half of the project is hollow.
4. **ManagedOOMPreference ownership rule** — version-dependent (originally
   root-owned cgroups only; a later commit extended it to same-user). If the
   root-only rule applies on the pinned systemd version, the avoid arm silently
   does nothing under oomd. Check before relying on that arm.

## Coding conventions

- Everything scriptable — a full grid run should be one command.
- `harness/run.sh` takes `--manager`, `--protection`, `--attack`, `--swap`,
  appends one CSV row to `results/`.
- Weights and VM images are git-ignored (see `.gitignore`); never commit them.
- Prefer small, legible scripts over cleverness — this is graded partly on a viva
  where each author must defend the whole thing.

## Primary sources to confirm against (not memory)

- DIMVA 2025 paper (read before viva).
- llama.cpp weight mapping: `src/llama-mmap.cpp`, `src/llama-mlock.cpp`.
- Kernel badness: `mm/oom_kill.c` (`oom_badness`, `get_mm_rss`).
- earlyoom man page (victim = highest oom_score; `--avoid` subtracts 300).
- systemd-oomd + systemd.resource-control manuals; victim selection in
  `src/oom/oomd-util.c`.
