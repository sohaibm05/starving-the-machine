# Proposal vs delivered

Compares `docs/proposal.pdf` (Nov 2) with what the repo holds on Nov 24. **Status:** ✅ done
as proposed · ◐ done differently or partly · ✗ not done. Every "differently" says why.

## Research question and hypotheses

| Proposal | Status | Delivered |
| --- | --- | --- |
| Three managers × protections, attack surface + latency trade-off | ✅ | `results/grid_v3.csv` (309 valid rows) + `grid_v4.csv` (8 re-run cells), analysed in `results/grid_v3-analysis.md` |
| H1 — a default-config hog makes ≥1 manager kill the LLM | ✅ **SUPPORTED** | every manager configuration, but only with the many-hog attack and swap off (75 of 76 LLM deaths); the kernel killer and earlyoom kill directly, while the oomd-arm deaths come from the kernel backstop |
| H2 — managers differ in how easily they are steered | ◐ **INCONCLUSIVE** | victim rates do not separate (gap 0.047). The difference is *who decides*: oomd made its own kills only with swap on and user.slice monitored |
| H3 — mlock inverts across managers | ◐ **INCONCLUSIVE** | kill rate saturated by attack × swap, so the falsifier (a kill-rate test) cannot resolve it; both signal halves measured (oom_score 866 vs 716, pgscan 27k vs 630k) |
| H4 — no single protection defends against all three | ✅ **SUPPORTED** | memory_min and mlock fail 5/5 in every many/off cell; oom_score_adj keeps the LLM alive but nothing contains the attack |
| H5 — reclaim lowers tok/s vs mlock | ✅ **SUPPORTED** | Gate 1, 5 vs 5: mmap 0.41 vs mlock 14.81 tok/s median, complete separation, exact Mann-Whitney p = 0.0079; grid sign test p = 0.0225 secondary. The mlock side is its baseline (the hog was killed in every mlock trial) |

## Experimental design

| Proposal | Status | Delivered / why different |
| --- | --- | --- |
| VM, not WSL2; fixed vCPU, no ballooning, 4–6 GB | ✅ | VirtualBox Ubuntu 26.04.1, 4 vCPU, 4,003,912 kB RAM |
| Clean snapshot every run | ◐ | **drop caches + restart services in a fresh cgroup** between repeats — the proposal's own "cheaper path". No full VM restore (it spans the Windows host and would not fit the time) |
| 3 manager configs, kernel killer always the backstop, log which killed | ✅ | and the log turned out to matter: `run.sh` attributes from the kernel journal, daemon journal and dmesg (`parse_kills.py`), never the armed manager |
| Protections: none, oom_score_adj, ManagedOOMPreference / earlyoom `--avoid`, memory.low *or* .min, mlock | ✅ | `memory.min` chosen (the stronger guarantee) |
| Attacks: one big hog; many small (DIMVA) | ✅ | `attacker/hog_single.c`, `attacker/hog_many.c` (64 MB children, respawn). Added `OOMPolicy=continue` so the attack persists past one kill |
| 2 swap settings | ✅ | swap off / 1 GB on, toggled per cell |
| oomd topology toggle (victim slice only vs both) | ✅ | on **every** oomd cell — not trimmed |
| ~50–70 cells × 10 repeats | ◐ | 62 measured cells × **5** repeats (one cell 4). 14 many-hog × swap=on cells of the per-process killers are **excluded** as unmeasurable host DoS and reported qualitatively (`results/control/host-dos-finding.md`) |
| Medians, run count reported | ✅ | + Wilson 95 % CIs, exact tests |
| Per-run timeout, "no kill" valid | ✅ | + a system.slice livelock watchdog (`harness/watchdog.sh`), recorded as `killed=watchdog` |
| Dependent variables: who, kill rate, time-to-kill, attacker peak RSS, tok/s | ◐ | all recorded. **Caveats:** a run.sh measurement bug shortened time-to-kill in 4 cells; fixed and re-run (grid_v5, `killer-attribution.md`); attacker peak RSS often falls back to "memory requested" after the scope is gone |
| Controls fixed + recorded | ✅ | on every CSV row (kernel, systemd, swap, overcommit, RAM) + `llm/models/controls.env` (model SHA256, llama.cpp commit) |
| Baselines: none, mlock-only | ✅ | |
| Monitor placement "deliberate, say which" | ✅ | Mode A (own unit) for the grid; Mode B (shared cgroup) on 2 oomd cells: `results/control/modeB-finding.md` |

## Integrity checks (CLAUDE.md "must happen")

| Check | Status | Where |
| --- | --- | --- |
| Sizing: LLM not trivially the fattest | ✅ | single hog > LLM → LLM died 0/190 |
| Not-largest-process control run | ✅ | `results/control/integrity-checks.md` (kernel killed the 3.5 GB hog, not the 1.2 GB LLM) |
| oomd victim = most-pgscan descendant (`oomd-util.c`) | ✅ | `docs/notes.md` §6.2; **observed live** in Mode B (oomd's candidate log ranks the LLM cgroup first by pgscan) |
| ManagedOOMPreference ownership rule | ✅ | `docs/notes.md` §6.1: honoured for the root-owned LLM unit on 259 |
| CVE-2026-15059 patched | ✅ | systemd 259.9-0ubuntu0.1 |
| `VmLck` checked every mlock run | ✅ | `vmlck_kb` column |

## Added beyond the proposal

- **Steering dose-response** (`results/control/steer_sweep.csv`): the victim flips with child
  size (64 MB → LLM dies 3/3; ≥ 256 MB → 0/12), and the bar is the *reclaimed* LLM (~115–240 MB).
- **Killer attribution audit** (`results/control/killer-attribution.md`): swap=off oomd cells
  were really the kernel backstop; `killer=unknown` traced to printk ring-buffer overrun.
- **Gate 1 premise run** (`docs/gate1-findings.md`): reclaim evicts ~73 % of weight pages;
  mmap falls to a median 0.41 tok/s over 5 repeats (H5 p = 0.0079).
- **Host-DoS finding** (qualitative): with swap on, the respawning many-hog outruns any
  per-process killer; only oomd's whole-cgroup kill contains it.

## Not done / weaker than proposed

| Proposal | Status | Why / what instead |
| --- | --- | --- |
| 10 repeats per cell | ✗ → 5 | time; CIs are wide and reported |
| "Striking demo (hog survives, LLM dies mid-inference)" reproducible on command | ◐ | `sohaibs-journal/demo-script.md` storyboard + `harness/run.sh` single cell; not yet recorded [PENDING: authors] |
| `bench_protections.sh` per-protection latency benchmark | ✗ | never run; per-protection tok/s comes from the grid's `tokens_per_sec` |
| H5 at p < 0.05 | ✅ (late) | 2 more Gate 1 repeats per mode run on Nov 24 (`results/gate1_extra/`): p = 0.0079 |
| Mode B across all oomd cells | ◐ | 2 cells × 5 only |
| Clean attribution of every LLM kill | ✅ (grid) | 0 grid rows `killer=unknown` after the live-capture re-runs (grid_v6–v8); the 3 sweep deaths stay unknown (sweep not re-run); the re-run with a live kernel-log capture attributed 15/15 (grid_v6). `vm.oom_dump_tasks=0` would also help; not applied |
