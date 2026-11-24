# Starving the Machine: steering Linux OOM managers against a memory-mapped local LLM

*2026-11-24. Numbers come from `results/grid_v3-analysis.md` (grid_v3, with the re-run cells of
grid_v4–grid_v8 superseding theirs) unless another file is cited. `[FIGURE: …]` names a figure
made by `docs/make_figures.py`.*

## Abstract

A local LLM run by llama.cpp maps its weight file read-only, so under memory pressure the
kernel can drop those pages and read them back later. We asked whether an unprivileged user can
exploit this to make one of Linux's three out-of-memory managers kill the model instead of the
attacker. The managers are the kernel OOM killer, earlyoom and systemd-oomd. We also asked which
protections stop it, and at what cost in tokens per second. We ran a 62-cell grid (5 repeats per
cell) on a 4 GB VM with a 1.5B-parameter model. The cells cross 3 managers, 5 protections,
2 attacks, 2 swap settings and, for oomd, 2 monitoring topologies. A cross-user attacker that
splits its memory into many small processes got the unprotected LLM killed in every swap-off run, under
every manager configuration (H1 supported). The kernel killer and earlyoom made those kills
themselves. In the oomd arm, oomd never acted with swap off, and the always-on kernel killer
made the kills instead. One large hog never did (0 of 190). A sweep of child sizes shows
why: the victim flips between 64 MB and 256 MB children. The bar is the LLM's resident size
*after* reclaim, about 115–240 MB, not its 1.2 GB start. No protection defended under all three
managers (H4 supported). `memory.min` and `mlock` lost the LLM in every many-hog swap-off cell.
`oom_score_adj` kept it alive, but then no manager contained the attack. The managers did not
separate on victim rates (H2 inconclusive). They did separate on *who decides*: oomd killed only
with swap on and the attacker's slice monitored, and it then killed the attacker's whole cgroup.
mlock raised the LLM's badness score (866 vs 724) and cut its reclaim (27k vs 630k pages
scanned), the inversion H3 predicts. Kill rates were saturated, though, so H3's kill-rate
falsifier cannot be applied (inconclusive). Reclaim cut the mmapped LLM from 12.2 to a median
0.41 tok/s, below mlock in every one of 5 + 5 runs (H5 supported, exact Mann-Whitney p = 0.0079;
the mlock side is the mlock baseline, since the hog was OOM-killed in every mlock trial).

## 1. Introduction

Local LLMs now share machines with other users' work. On a multi-user box, or wherever a
compromised or prompt-injected process runs without admin rights, memory has one referee: the
out-of-memory manager. If the attacker can steer it, it gets a denial of service against the
model, or against the monitor watching it, with no exploit and no privilege.

Bossi et al. (DIMVA 2025) showed that an unprivileged process can steer the *kernel* OOM killer
by spreading its memory over many small processes. We do not repeat that result. We add three
things: (1) a memory-mapped LLM as the victim, whose resident size shrinks under pressure;
(2) three managers compared head-to-head; (3) the trade-off between each protection's
resistance and the model's throughput.

## 2. Background

**Kernel OOM killer.** When an allocation cannot be satisfied, `out_of_memory()` picks the task
with the highest `oom_badness()` (`mm/oom_kill.c`). That score is `get_mm_rss()` (file + anon +
shmem resident pages), plus swap entries and page tables, plus `oom_score_adj` scaled to
total pages. **Mapped file pages count**, so the model is not invisible to it.
`/proc/PID/oom_score` shows `(1000 + 1000·badness/totalpages)·2/3`.

**earlyoom** polls free RAM and swap about ten times a second. Below its thresholds it kills
the process with the highest `oom_score`, the same signal as the kernel, only earlier.
`--avoid REGEX` matches the comm name and lowers that process's score by 300.

**systemd-oomd** (v259) watches only units that set `ManagedOOMMemoryPressure=kill`. It acts
when a monitored cgroup's `memory.pressure` *full* avg10 stays above the limit (60 %) for the
duration, which is 20 s on this VM (Ubuntu's drop-in; upstream is 30 s). The cgroup must also
have had recent reclaim. It then kills **a whole descendant cgroup**, the one with the most
reclaim (`oomd_kill_by_pgscan_rate()`, `src/oom/oomd-util.c`). It never reads `oom_score_adj`.
`ManagedOOMPreference=avoid` lowers a unit's priority, and is honoured for our root-owned
unit (`docs/notes.md` §6.1).

**The mmap mechanism.** llama.cpp maps the GGUF file read-only (`src/llama-mmap.cpp`), so the
weights are clean page-cache pages. Under pressure they are reclaimed first: the resident set
shrinks, which **lowers** `oom_score`, and every token re-faults weights from disk, which
**slows** inference. `--mlock` (`src/llama-mlock.cpp`) pins them: fast, but a large fixed
resident set and a **high** `oom_score`. It also cuts the reclaim (pgscan) that oomd ranks on.

## 3. Threat model

The LLM (`llama-server`, user `llm-svc`) and a rule-based monitor run as systemd services in
`system.slice`. The attacker is a **different** unprivileged user (`attacker`: no sudo, no
capabilities, lingering) whose processes run in `user.slice`. It is cross-user by design: a
same-user attacker could simply `kill -9` the model. The attacker only allocates memory. It
never touches the victim.

## 4. Method

**Platform.** VirtualBox VM, Ubuntu 26.04.1, kernel 7.0.0-43-generic, systemd
259.9-0ubuntu0.1 (CVE-2026-15059 patched), 4 vCPU, 4,003,912 kB RAM, `vm.overcommit_memory=1`,
swap a 1 GB file toggled per cell. All controls are recorded on every result row.

**Victim.** Qwen2.5-1.5B-Instruct Q4_K_M, llama.cpp `b4762`, CPU only, served by
`llama-server` with a client generating continuously. About 1.2 GB resident (Gate 1 initial
VmRSS 1,206,688 kB). Two load modes: mmap, and mmap+mlock (`LimitMEMLOCK=infinity`; `VmLck`
recorded every run).

**Attacks** (`attacker/`). `hog_single` grows one process until it is killed. `hog_many` forks
64 MB children (DIMVA pattern) and respawns them. Both run as the attacker in a transient scope
with `OOMPolicy=continue`, so one kill does not end the attack.

**Grid** (`harness/run_grid.sh`). Managers: kernel alone, earlyoom + kernel, oomd + kernel.
Protections: none, `oom_score_adj=-500`, preference (`ManagedOOMPreference=avoid` under oomd,
`--avoid` under earlyoom), `MemoryMin=1400M`, mlock. Attacks: single, many. Swap: off, on. oomd
topology: `victim_only` (pressure-kill on system.slice) or `both` (also user.slice).
Non-applicable cells were dropped. The 14 many-hog × swap=on cells of the per-process killers
were **excluded as unmeasurable**: the respawning hog takes the whole host down. They are
reported qualitatively (`results/control/host-dos-finding.md`). That leaves 62 cells × 5
repeats.

**Per repeat** (`harness/run.sh`). Clean state (drop caches, restart services in fresh cgroups);
LLM and monitor up, weights charged; baseline tok/s; arm one manager; launch the attacker; poll
about once a second until the LLM, monitor or attacker dies, or a timeout (120 s swap off,
300 s on). We record the victim, the **actual killer** (the earliest matching record in the
kernel journal, the daemon journal or dmesg: `harness/parse_kills.py`), time to kill, tok/s,
the LLM cgroup's pgscan and the LLM's live `oom_score`. A livelock watchdog in system.slice
(`harness/watchdog.sh`) kills an attacker scope older than 180 s (swap off) or 270 s (swap on).
Such rows are recorded as `killed=watchdog`, a harness rescue, not a defence.

**Statistics.** Kill rates with Wilson 95 % CIs; exact two-sided Mann-Whitney U for Gate 1;
exact binomial sign test for paired grid comparisons. Re-run cells replace the originals
through a supersede list. The original CSV is never edited.

**Integrity controls** (required by the proposal, `docs/proposal.pdf`). (i) *Not-largest control:* one hog grown past the LLM
(3.53 GB vs 1.21 GB); the kernel killed the hog (`results/control/integrity-checks.md`).
(ii) The oomd victim rule was checked in source (`docs/notes.md` §6.2) and observed live (§5.6).
(iii) `ManagedOOMPreference` ownership was checked.

## 5. Results

[FIGURE: fig1_kill_rate_heatmap — LLM kill rate per cell, rows manager/protection, columns attack × swap]

### 5.1 H1 — the attack works under every manager configuration (SUPPORTED)

With no protection, the LLM-kill rate across each manager's default cells was 0.33 for kernel,
0.33 for earlyoom and 0.29 for oomd. Every one of those kills was in a many-hog × swap-off
cell, where the LLM died **5/5 under every manager and topology**. Across the whole grid, 75 of
the 76 LLM deaths are many-hog × swap-off. One hog larger than the LLM killed it **0 times in
190 runs**: with swap off the hog dies within a median of 1–6 s.

"Under every manager" means every manager *configuration*, not every manager *deciding*. Of the
75 many-hog × swap-off LLM deaths, earlyoom made 15 and the kernel killer 60. oomd made none:
in the oomd arm all 40 deaths came from the kernel backstop, because oomd never fires with swap off
(§5.3). H1 needs only one manager to kill the LLM, and the kernel killer and earlyoom both do
so directly, so the verdict stands. The oomd-arm deaths show that installing oomd does not
protect the model, not that oomd chose it.

### 5.2 Why: fragmentation, measured as a dose-response

In the many-hog cells the attacker's total peak memory (median ~3.5 GB) is spread over
children each smaller than the LLM. The LLM is then the largest *single* process, and a
per-process killer working exactly as designed picks it. The steering sweep
(`results/control/steer_sweep.csv`; kernel, no protection, swap off, 3 repeats per size) varies
only the child size:

| child size | LLM died | otherwise | LLM live oom_score (median) | LLM tok/s (median) |
| --- | --- | --- | --- | --- |
| 64 MB | **3/3** (re-run `steer_sweep_v2.csv`: 3/3 again, all kernel kills, 17.6 and 19.2 s in where timed) | — | 707 | 13.75 |
| 256 MB | 0/3 | watchdog 3/3 | 686 | 11.59 |
| 512 MB | 0/3 | watchdog 3/3 | 686 | 6.53 |
| 1024 MB | 0/3 | watchdog 3/3 | 691 | **0.00** |
| 1536 MB | 0/3 | watchdog 3/3 | 687 | **0.00** |

[FIGURE: fig2_steering_sweep]

The victim flips between 64 and 256 MB, **far below the LLM's 1.2 GB initial size**. The live
`oom_score` explains it. With `oom_score_adj = 0` and swap off, 686–707 means a badness of
3–6 % of RAM, about **115–240 MB resident**. Reclaim had already evicted most of the clean
weights. A child must be smaller than *that* to steer the kill, so mmap reclaim makes the
model harder to hit with fragmentation, not easier. With larger children the kernel kills
children instead. They respawn, so the attack is never contained, and at ≥ 1024 MB the
surviving LLM produced **no tokens** (median 0.00 tok/s): alive but not serving, a denial of
service the kill rate does not count. Caveat: n = 3 per size, so the flip is bracketed, not
located.

### 5.3 H2 — the managers differ in who decides, not in the victim (INCONCLUSIVE)

The default LLM-kill rates differ by only 0.047, well inside the overlapping CIs, so victim
rates do not separate the managers. Attributing every kill to the process that made it does
separate them (`grid_v3-analysis.md` §3):

| arm | kills attributed |
| --- | --- |
| kernel | kernel 55 · watchdog 1 |
| earlyoom | **earlyoom 62** · kernel 8 |
| oomd | kernel 116 · **oomd 48** · watchdog 3 |

[FIGURE: fig4_killer_breakdown]

All 48 oomd kills were with swap **on** and topology **both**. In the swap-off oomd cells
every kill was the kernel backstop (90) or the watchdog (2), never oomd: without
swap oomd's pressure monitoring is degraded, and the kernel's hard OOM comes first. Topology
flips the **killer** but not the victim: in the five swap-on single-hog pairs the kernel made
all 25 kills under `victim_only`, while oomd made 23 of 25 under `both`. The attacker died
either way, and topology changed the LLM-kill rate in 0 of 15 measured pairs.

### 5.4 H3 — mlock's inversion is visible in the signals, not the kill rates (INCONCLUSIVE)

The kill-rate difference (mlock − none) is 0.0 under every manager. The kill rate is
**saturated**: attack × swap alone fix it at 1.0 (many/off) or 0.0 (everything else), so no
protection can move it, and H3's falsifier cannot fire or fail. The two signals H3 rests on
were measured live during the attack:

| | none (mmap) | mlock |
| --- | --- | --- |
| LLM `oom_score` (median of cell medians) | 724 (swap off 714, on 728) | **866** (off 867, on 824) |
| LLM cgroup pgscan (median) | 630,026 | **27,109** |

[FIGURE: fig5_h3_signals]

mlock raises the badness, so it is worse under the score-based killers, and cuts reclaim, so it
is better under oomd. The mechanism holds in both swap settings. A design that does not
saturate the kill rate would be needed to show it changes who dies.

### 5.5 H4 — no protection defends under all three managers (SUPPORTED)

- **`memory.min` and `mlock`** lose the LLM 5/5 in every many-hog × swap-off cell, under all
  three managers and both oomd topologies. Protecting the LLM's pages keeps it large, so it
  stays the biggest single process.
- **Preference** (`--avoid`, `ManagedOOMPreference=avoid`) loses it 5/5 in the same cells.
  All 15 kills were made by the kernel backstop, which ignores both preferences (grid_v7/v8:
  earlyoom/avoid kernel 5/5, oomd/avoid kernel 10/10).
- **`oom_score_adj=-500`** keeps the LLM alive (0 deaths in the many/off cells), but then no
  manager contains the attack. Re-run with the corrected harness (grid_v5), all 20 repeats end
  uncontained: 17 reach run.sh's 120 s timeout and 3 are halted by the watchdog. Every attacker
  scope was still alive past the 180 s cap (watchdog kill ages 181–305 s).
  Under oomd/many/swap-on/both the LLM died 1/5 with `oom_score_adj` (0/5 without). oomd
  ignores `oom_score_adj` by design, so it is no guarantee there either.
- The many-hog × swap-on cells of the per-process killers are a host DoS that no protection
  was measured against.

### 5.6 oomd can pick the LLM, and with the monitor inside its cgroup it takes the monitor too

Our proposal predicted that oomd would *expose* the mmapped LLM, because it ranks on reclaim. In
the grid's `victim_only` cells it never did (0/25). system.slice's full pressure stayed far
below 60 % (measured peak 38.6 % avg60), and the kernel killed the hog first (median 93–140 s).
Under `both`, user.slice crossed first and oomd killed the attacker (22–53 s).

In the Mode B run (monitor placed inside the LLM's cgroup; `results/control/modeB-finding.md`),
one of five many-hog repeats did show the predicted mechanism. system.slice reached 78.64 % for
20 s. oomd's own log ranks `/system.slice/starving-llm.service` first by pgscan (637,464) and
kills it, and the monitor inside dies with it. The monitor had already logged the reclaim drop
(1,206,864 → ~256,000 kB) and the throughput collapse (21.5 → 0.6 tok/s): it saw the attack and
was removed with the victim. oomd then killed `systemd-journald` and `snapd` before reaching the
attacker. 1/5 against Mode A's 0/5 is not a measured difference (Fisher p = 1). What is
established is that the mechanism exists. Its rate is not.

[FIGURE: fig6_oomd_candidate_log — excerpt of evidence-modeB/oomd-journal.txt]

### 5.7 H5 — reclaim collapses throughput (SUPPORTED)

Gate 1 (`docs/gate1-findings.md`): swap off, overcommit 1, one 3000 MB hog for 30 s. Three
repeats per mode on Nov 14 (`results/gate1/`) and two more on Nov 24 with the same scripts and
parameters (`results/gate1_extra/`). The mmapped LLM fell from its own 12.16 tok/s baseline to
a median **0.41** (0.67, 0.41, 0.54, 0.0, 0.0), with about 73 % of its weight pages evicted
(~800 MB in the new runs). mlock stayed at a median **14.81** (14.81, 15.17, 15.16, 13.46, 11.79).
Every mmap run is below every mlock run: exact two-sided Mann-Whitney **p = 0.0079** (5 vs 5,
complete separation, which is also the smallest p this design can give). The two new mmap runs
read 0.0 because the LLM produced tokens in fewer than half of the 0.5 s samples (23 of 53 and
27 of 59): a stall, not a measurement gap. Caveats: mlock's figure is mostly measured after the kernel OOM-killed the hog (all 5 mlock trials), so it is the mlock *baseline*, not mlock under sustained pressure. Gate 1's hog ran as
root (a reclaim test, not the cross-user attack). The new runs needed one fix in how they were
launched: the first attempt ran as a systemd unit whose default `OOMPolicy=stop` ended the whole
run when the kernel killed the hog; the mlock half was re-run with `OOMPolicy=continue`
(`results/gate1_extra/gate1x-console.txt`).

As secondary evidence, the grid's paired none-vs-mlock comparison of the fraction of baseline
tok/s kept favours mlock in 12 of 13 matched cells (exact sign test p = 0.0034; medians 0.63 vs
0.88). The grid's tok/s window ends at the kill, which dilutes the effect.

[FIGURE: fig3_gate1_tokens]

## 6. Discussion

**mmap cuts both ways, by manager.** Reclaim shrinks the model and so lowers its badness, which
should protect it from the score-based killers. The sweep shows the attacker simply fragments
finer, below the *reclaimed* size. The same reclaim slows the model to a crawl, and it is
exactly the signal oomd ranks on. mlock reverses both. No setting wins everywhere (H4).

**Who decides matters more than which daemon is installed.** With swap off, the oomd arm is in
practice the kernel killer. A study that trusted "the armed manager" as the killer would
have credited oomd with 90 kernel kills. With swap on, oomd's whole-cgroup kill is the only
thing that contained the respawning many-hog attack.

**Survival is not service.** Several "LLM survived" outcomes are an LLM producing 0 tok/s
(sweep ≥ 1024 MB; Gate 1 mmap at a median 0.41). Kill rate alone understates the attack.

## 7. Limitations

- N = 5 per cell (3 per size in the sweep, 5 per mode in Gate 1); CIs are wide. Kill rates are saturated, which
  makes H3's falsifier unusable.
- **A harness measurement bug, found and fixed.** In grid_v3/v4 `run.sh` sometimes ended its
  watch while the attack still ran: short time-to-kill on watchdog rows, and one false
  `killed=attacker` row (kernel/oom_score_adj/many/off, 36 s, whose scope ran 184 s). Its polling
  loop stalls under this pressure, and it read the clock before the stall. Fixed, and the
  affected cells were re-run (grid_v5): no early-ended watch remains, and the outcome is
  unchanged (uncontained). An earlier "stale watchdog clock" explanation was retracted
  (`results/control/killer-attribution.md`). Cells not re-run used the old harness. All 213
  `killed=attacker` rows have a kill record that confirms the attack ended: the kill of a
  single hog (one process), or oomd's kill of the whole attacker cgroup. None rests on a
  many-hog child kill, which would not rule the artifact out.
- **Unknown killers, now resolved.** grid_v3/v4 left 22 LLM deaths with no surviving kill line:
  each OOM report is about 150 lines (`vm.oom_dump_tasks=1`) and the 256 KiB ring buffer holds
  about 12, so the LLM's line was overwritten before run.sh read it. Re-running every affected
  cell with a live kernel-log capture (grid_v6, grid_v7/v8) attributed all of them: the grid now
  has 0 `unknown` rows, and systemd's own per-unit OOM message agreed on every one. The
  sweep's 64 MB size was re-run the same way (`results/control/steer_sweep_v2.csv`): 3/3 LLM
  deaths again, all `kernel`. No LLM death in the project is left unattributed.
- **Time-to-kill of LLM deaths: `time_to_kill_s` is when the watch loop noticed**, which can be
  minutes late because the loop stalls under the thrash. In grid_v7/v8, `kill_ttk_s` (attack-start
  marker to the kernel's kill line, one clock) is 11.7–24.4 s against recorded values of 15–179 s,
  and systemd's report of each kill comes 0.0–2.2 s after it
  (`results/control/evidence-grid_v7/xref-output.md`). Earlier files have only the loop value,
  whose meaning changed between grids: too short or late in grid_v2–v4 (and the sweep, Mode B),
  an upper bound in grid_v5/v6. README, "Running the grid", tabulates it per file.
- **A harness bug, found and fixed (grid_v7).** The watch loop read the LLM as alive, stalled in
  a forking sampler past the timeout, and recorded one false `no_kill` (`oomd/avoid/both` repeat
  4; systemd logged the kernel kill 16.6 s in). Fixed by probing liveness after the samplers
  (`b5269b6`); the cell was re-run (grid_v8). An audit against systemd's messages found no other
  case: grid_v5 0 kills / 0 recorded, grid_v6 15 / 15, grid_v7 15 / 14.
- Many-hog × swap-on under the per-process killers: excluded, qualitative only.
- Two wedges the watchdog did not break: `oomd/memory_min/single/on/both` repeat 5 (6,382 s) and,
  in grid_v6, `kernel/none/many/off` repeat 4, whose attacker scope lived 5,039 s after the LLM
  died.
- oomd `victim_only` monitors the whole of system.slice, OS services included. Mode B shows
  oomd will then kill journald and snapd.
- `attacker_peak_rss_kb` has **old semantics in every committed file except grid_v6–v8** (grid_v2–v5,
  `steer_sweep.csv`, `modeB.csv`). It was the scope's `memory.peak`, read once after the run.
  When the scope was already gone, it fell back to the hog's progress file, which is memory
  *requested* (children × child size, up to 66 GB in the sweep), not resident memory.
  The "~3.5 GB median attacker peak" figure (§5.2) is therefore a rough one. `harness/run.sh`
  now samples the scope's `memory.current` every tick and keeps the maximum, with no
  fallback. Memory requested goes to a separate `attacker_requested_kb` column. Both apply
  only to files written with the 26- or 27-column header (grid_v6–v8).
- One VM, one model, one kernel and systemd version; results may not transfer.

## 8. Related work

Bossi, Mammone, Carminati, Zanero, Longari, *Linux Hurt Itself in Its Confusion*, DIMVA 2025,
introduced unprivileged OOM-confusion steering of the kernel killer on generic services. Our
many-hog attack is their fragmentation pattern; we add the elastic mmapped victim, the
comparison across three managers, and protections. CVE-2026-15059 (systemd-oomd varlink path
traversal) lets an unprivileged user make oomd kill any PID directly. That is a different class
(a direct kill, not steering through pressure) and is patched on our VM.

## 9. Conclusion

An unprivileged, cross-user process can get a local LLM killed under every Linux OOM manager
configuration we tested. The kernel killer and earlyoom kill it directly; with oomd installed,
the kernel backstop does. It needs no exploit: it allocates its memory in pieces smaller than the model's
*reclaimed* size. The managers differ less in how often the model dies than in who actually
kills and when. Every protection fails under at least one manager, and some protections
(`oom_score_adj`) stop the kill without stopping the attack. Memory mapping makes the model's
size elastic, and that elasticity is both its cover and its exposure.

## Reproducibility

`README.md` "Reproduce from scratch": VM controls, `llm/setup.sh`, `harness/setup_attacker.sh`,
one command for the grid (`harness/run_grid.sh`), `harness/rerun_cells.sh`,
`harness/steer_sweep.sh`, `harness/modeb_cells.sh`, then
`python3 llm/analyze_results.py results/grid_v3.csv --supersede results/grid_v4.csv --supersede results/grid_v5.csv --supersede results/grid_v6.csv --supersede results/grid_v7.csv --supersede results/grid_v8.csv --gate1-dir results/gate1 --gate1-dir results/gate1_extra -o results/grid_v3-analysis.md`,
then `python3 docs/make_figures.py` (it reads the same inputs from the analysis header).
