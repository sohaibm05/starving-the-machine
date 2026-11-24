# Killer attribution under the oomd arm — verification (review finding #2)

Run on the live VM, 2026-11-21, to answer: in the `oomd` cells that record
`killer=oomd`, did **oomd** actually make the kill, or the always-on **kernel
backstop**? `run.sh` originally queried only the systemd-oomd journal and, on an
empty match, fell back to `killer=<armed manager>` (`run.sh` line ~381) — so a
kernel-backstop kill in an oomd cell was silently labeled `oomd`.

## Method

Re-ran two single cells and captured **both** journals (`journalctl -k` and
`journalctl -u systemd-oomd`) for the run window.

## Result — attribution is swap-dependent

### swap = OFF — `oomd/oom_score_adj/many/off/both`  →  recorded `killer=oomd`, actually **KERNEL**
```
kernel: llama-server invoked oom-killer: ... oom_score_adj=-500
kernel: Out of memory: Killed process 116459 (hog_many)
        task_memcg=/user.slice/user-1001.slice/starving-attacker.scope UID:1001
systemd-oomd: No swap; memory pressure usage will be degraded   <-- oomd did NOT fire
```
The protected LLM (`oom_score_adj=-500`) triggered a global OOM; the **kernel
backstop** killed the attacker's `hog_many`. oomd recorded no kill — without swap
its pressure monitoring is degraded. `killer=oomd` here is the fallback mislabel.

### swap = ON — `oomd/none/many/on/both`  →  recorded `killer=oomd`, actually **OOMD**
```
kernel: (no OOM kills)
systemd-oomd: Killed /user.slice/user-1001.slice/starving-attacker.scope
              due to memory pressure for /user.slice being 88.42% > 60.00% for > 20s
              with reclaim activity
```
With swap present, **oomd genuinely fired** on PSI pressure and killed the
attacker's cgroup. `killer=oomd` is correct here.

## Conclusions

1. **`killer=oomd` is correct in swap=on cells, mis-attributed in swap=off cells.**
   The swap=off oomd rows are effectively measuring the **kernel backstop**
   (steered off the LLM by `OOMScoreAdjust=-500`), not oomd.
2. **`oom_score_adj` does not CONTAIN the many-hog × swap=off attack under any manager
   within the run window.**
   For a *single* hog it steers the score-based killer off the LLM (the hog dies, the
   LLM lives). But against the many-hog × swap=off attack it does **not** resolve
   anything: the LLM survives, yet no manager contains the attack — every such cell ends
   in a `killed=watchdog` halt or an uncontained `no_kill`, zero clean kills (kernel 5/5
   watchdog, oomd 5/5 watchdog per topology, earlyoom 3 watchdog + 2 no_kill). Under oomd
   this is expected regardless: oomd ignores `oom_score_adj` by design (it selects on
   PSI/pgscan; CLAUDE.md), so even the single-hog "steering" seen in the oomd arm is the
   kernel backstop winning the race, not oomd honouring the setting.

   **Softened (do NOT overclaim a host DoS).** Earlier drafts said this "converts the
   attack into a host DoS" because "the host livelocks and the watchdog has to halt it".
   The data does **not** establish a true livelock: the watchdog is a timer, and a scope that
   outlives it was uncontained, not necessarily wedging the host. Earlier drafts also argued the
   opposite way — that the 11 of 18 `killed=watchdog` rows with `time_to_kill_s` below the
   180 s cap meant the attack was cut short. **That argument is withdrawn**: those short times
   are run.sh measurement artifacts (below), and the attack in fact ran past the cap in every
   checked repeat. The supported claim is **"no manager contained the many-hog swap=off attack
   under `oom_score_adj`; it outlived the 180 s cap"**. The earlyoom `no_kill` rows reached the
   120 s timeout uncontained — **"not contained in 120 s"**, not a host DoS.

   **Cause: a run.sh measurement artifact — NOT a stale watchdog clock.** *Retraction:* an
   earlier version of this note (commit `76a34a5`) said a stale watchdog age clock was
   "CONFIRMED" as the cause. **That was wrong**, and the grid_v4 re-run shows why.

   *The test.* Each watchdog kill empties a scope, a killed scope cannot repopulate, and run.sh
   makes one scope per repeat; with exactly one watchdog kill per repeat, kill *i* belongs to
   repeat *i*. The watchdog's logged `age` is how long that scope had existed, so the attack ran
   for **at least** `age` seconds. A row whose `time_to_kill_s` is far below that age
   (`age − ttk > 15 s`) means run.sh stopped watching while the attack was still running.

   *Why it is not a stale clock.* The old watchdog reset its clock after every kill, and every
   repeat had a kill, so it could not carry a clock over from the previous repeat. In grid_v4 the
   watchdog also resets on a new scope inode — and the pattern is unchanged. In
   `evidence-grid_v4/xref-output.md` **every** sub-cap watchdog row (kernel 107/71/176 s,
   earlyoom 121 s, oomd 137/47/174/179 s, six steering-sweep rows) has a watchdog age of
   185–280 s, i.e. ≥ the 180 s cap. The grid_v3 table (`evidence-grid_v3/xref-output.md`) reads
   the same way once the "stale" label is dropped: ages 215–229 s against ttk 65–164 s.

   | run | cell | repeat | recorded | watchdog age | what it means |
   | --- | --- | --- | --- | --- | --- |
   | v3 | kernel/oom_score_adj/many/off | 1, 2, 4 | watchdog 65, 76, 180 s | 229, 227, 218 s | attack ran past the cap; ttk understated |
   | v3 | earlyoom/oom_score_adj/many/off | 1 | watchdog 164 s | 215 s | same |
   | v4 | kernel/oom_score_adj/many/off | 2 | **attacker 36 s** | 184 s | **false "contained"** — attack ran 184 s |
   | v4 | kernel/oom_score_adj/many/off | 3, 4, 5 | watchdog 107, 71, 176 s | 230, 280, 201 s | ttk understated |
   | v4 | oomd/oom_score_adj/many/off (both topologies) | 4 rows | watchdog 47–179 s | 191–229 s | ttk understated |

   *What in run.sh — inferred, two candidates.* run.sh's per-second loop forked `cat` for every
   probe. (a) Under extreme pressure a failed fork makes `$(cat cgroup.procs)` return empty,
   which reads as "attacker gone": the watch ends early. If the watchdog line is not yet logged,
   the row stays `killed=attacker` (v4 repeat 2); if it is (the post-loop check can itself stall
   until the kill frees memory), it is relabelled `watchdog` with the short ttk. (b) The loop took
   `elapsed` at the **top** of a tick; if the forks after it stalled until the watchdog killed the
   scope, the probe then truly read empty and ttk was the pre-stall time. We did not observe
   which; both are run.sh's measurement, not the attack.

   **Consequences (claims weakened).** (1) For the `oom_score_adj` many/off cells the honest
   outcome is **"the attack outlived the cap uncontained in every repeat"**, with ttk a lower
   bound. (2) The one v4 `killed=attacker` row (kernel/oom_score_adj repeat 2) is **false** and
   must not be read as the kernel containing the attack. It is left in `grid_v4.csv` unchanged
   (new data never edited); grid_v5 now supersedes it in the analysis. (3) Every `watchdog`
   ttk in v3/v4 is a lower bound. (4) Other `killed=attacker` rows could carry case (a) too; the
   xref can only check rows whose repeat ended in a watchdog kill.

   **Fixed for future runs (`harness/run.sh`):** liveness is read from the kernel's
   `cgroup.events` `populated` flag with bash builtins (no fork; an unreadable file counts as
   alive), and `elapsed` is taken **after** the probes from `$EPOCHSECONDS` (no fork).
   `watchdog.sh`'s inode reset stays (harmless, and right in principle). No committed row is
   changed.

   **Confirmed by re-run (grid_v5, 2026-11-24).** The 4 `oom_score_adj,many,off` cells were re-run
   with the fixed run.sh (`results/grid_v5.csv`, evidence `evidence-grid_v5/`), and they supersede
   grid_v4's rows in the analysis. Result: **17 `no_kill`** (run.sh's 120 s timeout reached with the
   attack still running) and **3 `watchdog`**, 0 LLM deaths. Each of the 20 attacker scopes was
   killed by the watchdog at age 181–305 s, exactly one per repeat. The same xref test as above
   (`evidence-grid_v5/xref-output.md`) finds **no** row whose watch ended early: the 3 watchdog rows
   record ttk 192, 202 and 313 s, within 6–8 s of the watchdog's own age (run.sh sees the empty
   scope a poll later), and there is no `killed=attacker` row. So the diagnosis holds: the
   early-ended watches were run.sh's, and the fix removes them.

   *Which of the two causes?* Those 3 watchdog rows passed run.sh's 120 s timeout before it
   recorded them (192–313 s), so its polling loop was stalled for over a minute at those moments.
   That is direct evidence that the loop stalls under this pressure (candidate b): with `elapsed`
   read at the top of the tick, as before the fix, the same stall would have produced a short ttk.
   Candidate (a), a forked probe misreading, is not excluded; both are fixed.

   **Updated claim for the `oom_score_adj` many/off cells:** the LLM survives, and **no manager
   contains the attack in any of the 20 repeats**: every scope outlived the 180 s cap. The earlier
   false `killed=attacker` row (grid_v4) is superseded. **(H4 is SUPPORTED regardless — `memory_min` and `mlock` each fail
   on clean LLM kills 5/5 — and does not depend on this question; see `../grid_v3-analysis.md`.)**

   **Limitation (opposite anomaly):** `oomd/memory_min/single/on/both` repeat 5 is
   `killed=watchdog` with `time_to_kill_s=6382` — a ~1.8 h wedge the watchdog did **not**
   break (its cap and/or `cgroup.kill` did not relieve this swap=on single-hog cell for over
   an hour). The row is retained as a real outcome; the cause is uninvestigated.
3. **Fix applied and RELABELLED** (`run.sh`): the oomd arm now captures the kernel journal
   as well, so `parse_kills` attributes kernel-backstop kills to `kernel`. The relabel has
   been carried out — `results/grid_v3.csv` records **no** `killer=oomd` for the swap=off oomd
   cells: every attributed kill there is `kernel` (72 valid rows) or the livelock watchdog (10), never
   `oomd` (the remaining swap=off oomd LLM deaths are `killer=unknown` — an unattributed
   journal gap, see the attribution-gap note below). This is no longer "deferred".

## Why oomd never fired under `victim_only` × swap=on — and the unobserved "oomd exposes mmap" prediction

**Finding (per CLAUDE.md, a fired prediction-check, not a bug):** CLAUDE.md predicted that
oomd would *expose* the mmapped LLM, because oomd picks the cgroup with the most reclaim and
the LLM's clean weight pages are being reclaimed. **That was not observed.** In the 25
`oomd / * / single / swap=on / victim_only` runs, the **kernel** killed the hog every time
(25/25) and oomd made no kill at all — even though the LLM's cgroup *was* reclaiming heavily
(per-cell median `pgscan_delta` 717 k–871 k; the mlock cell 32 k). oomd's own kills (48 in
the grid) all happened under `topology=both`. (`grid_v3-analysis.md` §2 H2 and §3.)

**What the harness configures** (`harness/run.sh`, oomd branch of `start_manager`): `victim_only`
writes `ManagedOOMMemoryPressure=kill` on **system.slice** only; `both` writes it on
user.slice too. Neither sets a limit or duration, so the oomd.conf defaults apply.

**What systemd v259 does** (source at tag `v259`):
- Upstream defaults: `DefaultMemoryPressureLimit=60%`, `DefaultMemoryPressureDurationSec=30s`
  (`src/oom/oomd.conf`; `man/oomd.conf.xml`). **On this VM the duration is 20 s:** Ubuntu
  ships `/usr/lib/systemd/oomd.conf.d/10-oomd-defaults.conf` with
  `DefaultMemoryPressureDurationSec=20s` (`evidence-grid_v3/oomd-conf.txt`; every `oomctl
  dump` confirms "Default Memory Pressure Limit: 60.00%, Duration: 20s"). An earlier draft of
  this note said 30 s — corrected. A unit that sets only `ManagedOOMMemoryPressure=kill`
  inherits these — `process_managed_oom_message()` in `src/oom/oomd-manager.c` starts from
  `limit = m->default_mem_pressure_limit` and the default duration unless the unit sets its own.
  (Ubuntu also monitors `user@1000.service` at 50% by default; that is the researcher's
  user manager, not the attacker's scope, and its pressure stayed ≤ 23% avg60.)
- Trigger: the **monitored** cgroup's `memory.pressure` **`full` avg10** must exceed the limit
  (`oomd_pressure_above()`, `src/oom/oomd-util.c`: `ctx->memory_pressure.avg10 >
  ctx->mem_pressure_limit`) **continuously** for the duration — the hit-start timer resets the
  moment avg10 drops back. It must also have had **recent reclaim** (`last_had_mem_reclaim`,
  `monitor_memory_pressure_contexts_handler()` in `oomd-manager.c`).
- Victim: a **descendant of the monitored cgroup**, chosen by most reclaim activity
  (`oomd_kill_by_pgscan_rate()` with the monitored path as prefix). `ManagedOOMPreference=`
  is honoured for root-owned cgroups. oomd never reads `oom_score_adj`.

**Explanation — now partly measured:** under `victim_only` oomd watches only system.slice,
while the hog lives in user.slice. To act, system.slice's *full* pressure has to stay above
60 % avg10 for 20 s straight. "Full" counts only time when *every* non-idle task in
system.slice is stalled on memory at once. The kernel got there first in every run: it
killed the hog once RAM+swap ran out (per-cell median time-to-kill **93–140 s**). The high
reclaim on the LLM never mattered, because oomd only ranks the *descendants of the cgroup
that crossed the limit*, and no monitored cgroup crossed it. Under `both`, the attacker's
own user.slice crosses and oomd kills the attacker scope at **22–53 s** (oomd made 23/25
single-hog and 25/25 many-hog swap=on kills there). The attack then ends before the LLM
reclaims much (LLM `pgscan` medians 0–214 k vs 717 k–871 k under `victim_only`). Either way
oomd's reclaim-based choice never weighed the LLM against the attacker. The single oomd kill
that hit the LLM (`oom_score_adj/many/on/both`, one `both` row) shows it *can* happen, but one
run is anecdotal.

**Update (Mode B, 2026-11-23): observed directly once.** In `results/control/modeB-finding.md`
(many-hog repeat 1), system.slice crossed 78.64 % > 60 % for 20 s, and oomd's own candidate log
lists `/system.slice/starving-llm.service` as the top candidate (pgscan 637,464) and kills it.
So the "oomd exposes mmap" mechanism exists exactly as `oomd-util.c` describes; it fired in
1 of 5 Mode B runs (plus the 1 grid row above), so its *rate* is not established.

*Measured support* — the 41 `oomctl dump`s that survived on the VM
(`evidence-grid_v3/oomctl/`, summarised in `xref-output.md` §3). Each dump is taken at the end
of a repeat, *after* the kill, so avg10 is a residual; avg60/avg300 still span the attack:

| cell | monitored cgroup (limit 60%) | max avg10 | max avg60 | oomd killed? |
| --- | --- | --- | --- | --- |
| mlock / single / swap=on / **victim_only** | `/system.slice` | 35.2 | 38.6 | no — kernel killed the hog 5/5 |
| mlock / single / swap=on / **both** | `/user.slice` | 66.8 | 55.6 | yes — the attacker |
| mlock / many / swap=on / **both** | `/user.slice` | 73.5 | 56.9 | yes — the attacker |
| memory_min / many / swap=on / **both** | `/user.slice` | 71.2 | 60.7 | yes — the attacker |

So where oomd acted, the cgroup over the limit was the attacker's user.slice; where it did
not, system.slice stayed far below 60 %. **Limitation:** dumps survive only for cells run after
the 06:04 UTC recovery. The one `victim_only` × swap=on cell covered is **mlock**, whose LLM
barely reclaims (pgscan 32 k). The mmap `victim_only` cells (none/avoid/oom_score_adj/memory_min,
pgscan 717 k–871 k) left no dumps, so for exactly the cells the "oomd exposes mmap" prediction
is about, system.slice's pressure is inferred from the outcome (kernel killed the hog 25/25),
not measured.

## Attribution gap: `killer=unknown` LLM deaths (24 / 309 valid rows)

In 24 of the 309 valid `grid_v3.csv` rows the LLM process died (`killed=llm`) but no kill
record in the captured journal matched it, so `run.sh` honestly records `killer=unknown`
rather than guessing the armed manager. **Every one of the 24 is a `many`-hog × `swap=off`
cell** — the heaviest-thrash cells, where the LLM dies 5/5:

| cell | count |
| --- | --- |
| `kernel,none,many,off` | 5 |
| `oomd,none,many,off,both` | 5 |
| `oomd,none,many,off,victim_only` | 5 |
| `oomd,avoid,many,off,both` | 4 |
| `oomd,avoid,many,off,victim_only` | 4 |
| `earlyoom,avoid,many,off` | 1 |

**The killing signal is UNATTRIBUTED; the cause is a journal gap — journald drops are now
observed, the per-row loss is still inferred.** These rows are counted correctly as LLM deaths
and change no verdict — only the *killer label* is missing. The same cell shows the gap is a
grid_v3 artefact, not a property of the attack: `kernel,none,many,off` was `killer=kernel`
**3/3 in grid_v2** but `killer=unknown` **5/5 in grid_v3**. The one relevant change between
those runs is **`OOMPolicy=continue`**: the hog now keeps respawning, so the kernel prints a
full multi-line OOM report for *every* child it kills.

*Observed* (`evidence-grid_v3/journald-drops.txt`, `xref-output.md` §1): journald logged
**"Missed N kernel messages" 149 times** during the grid run (e.g. "Missed 44793 kernel
messages"), and drop events fall inside **every** post-recovery many-hog × swap=off cell window
— 5 events / 176,163 missed messages in `kernel,none,many,off`. So journald demonstrably lost
kernel messages under the flood.

*Not sufficient on its own:* drops also hit cells where attribution **worked**
(`kernel,mlock,many,off`: 6 events / 195,195 missed, yet `killer=kernel` 5/5). What separates
them is *when the LLM dies*. All 24 `unknown` rows are **mmap** cells (protection none or
avoid), where reclaim lowers the LLM's `oom_score`, so the kernel kills many hog children first
and reaches the LLM **late**, deep in the flood (`kernel,none,many,off` time-to-kill 13–129 s).
In the mlock cells the pinned LLM keeps a high score and is killed **first**, at 8–12 s, before
the flood builds, and its line is captured. That is the H3 oom_score inversion showing up in the
logging. **Still inferred:** we never observed *the LLM's own line* being the one dropped (per-run
journals were not kept). The Phase 2 re-run of these cells, with the dmesg fallback, tested it — see
**Phase 2 result** at the end of this note.

**Weakened (grid_v6, 2026-11-24): the "dies late" timing does not hold.** The 13–129 s above is
run.sh's *recorded* time-to-kill, which is when its stalled watch loop noticed the death. In
grid_v6 the kernel logged the mmap LLM's kill roughly 2–40 s after the attack started (the
2–19 s first quoted used the watchdog log for the start, which grid_v7 showed can be ~20 s late;
grid_v7's marker-based `kill_ttk_s` puts these kills at 11.7–24.4 s), as early as the mlock LLMs. So the timing argument for why
only mmap cells lost their lines is withdrawn. Whether the kernel kills more hog children
before the mmap LLM than before the mlock one (a lower score means a later pick) is untested.
The ring-buffer overrun remains the measured cause of the lost lines.

An earlier draft of this note said the LLM "died from the reclaim storm" because its clean
pages "cannot be re-faulted". That mechanism is **withdrawn as unsupported**: a clean
file-backed page fault blocks or retries — it does not kill the process — and a fault that does
hit an OOM condition enters the OOM killer, which logs a line. `llm/run_llm.sh` has no path
that kills `llama-server` in mmap mode. So the missing attribution is a **logging** gap, not a
distinct death mechanism.

**Hardened for future runs (no re-run, no committed row changed).** `harness/run.sh` now
(a) also reads the kernel ring buffer directly with `dmesg` — independent of journald, so a
kill survives a journald drop — and retries the journal+dmesg read for ~5 s until a matching
record appears; (b) on an LLM death logs the unit's own `ExecMainCode/ExecMainStatus/Result`
to the console, to tell a real OOM `SIGKILL` (code 2 / status 9) from a crash; and (c) warns
when journald reports missed or suppressed messages during the run. `parse_kills.py` gained a
`--dmesg` text adapter (with a test). These only improve attribution on the next run; the
committed grid_v3 rows are unchanged.

**Phase 2 result (grid_v4, 2026-11-23): the fallback mostly failed, and we found why.** The three
re-run cells with `killer=unknown` in grid_v3 (`kernel,none,many,off`; `oomd,none,many,off` under
both topologies) produced **15 LLM deaths again (15/15)**. The dmesg fallback attributed only
**2 of the 15** (`kernel,none,many,off` 1, `oomd,none,many,off,both` 1, both `kernel`); 13 stay
`unknown`. All 3 LLM deaths in the steering sweep's 64 MB arm are `unknown` too. The reason is
measured (`evidence-grid_v4/ring-buffer.txt`): the VM has `vm.oom_dump_tasks=1` and a 256 KiB
ring buffer (`CONFIG_LOG_BUF_SHIFT=18`). Each OOM report is ~150 lines, so the buffer holds only
the last ~12 kills; with `OOMPolicy=continue` the respawning hog fills it within seconds, and the
LLM's line is gone before run.sh reads it. So the gap is a **logging capacity** limit: the
"journal gap" explanation is now strengthened from "inferred" to "mechanism measured". The
per-row loss of the LLM's own line is still not directly observed. The 2 resolved rows say
`kernel`, as expected (no daemon is armed in the kernel cell, and oomd made no swap=off kill in grid_v3).

**Not done (system setting — authors' call):** `sysctl vm.oom_dump_tasks=0` shrinks each report to
a few lines and should let both journald and dmesg keep the LLM's line. It changes a VM setting,
so it was not applied; if used, record it as a control and re-run the three cells.


**grid_v6 result (2026-11-24): every LLM death attributed.** The same three cells
(`kernel,none,many,off`; `oomd,none,many,off` under both topologies) re-run with run.sh's live
kernel-log capture (`stdbuf -oL dmesg --follow` from the manager's start to the end of the
watch): **15 LLM deaths, 15 attributed `kernel`, 0 `unknown`** (grid_v3/v4: 13–14 unknown of
15). journald still dropped messages (41 Missed/Suppressed lines), so the live capture is what
made the difference. Independent check: systemd logged "The kernel OOM killer killed some
processes in this unit" for `starving-llm.service` once per repeat (15/15), never "systemd-oomd
killed" (`evidence-grid_v6/llm-unit-messages.txt`). With grid_v6 superseding, the grid has
**9** `unknown` rows left (from 22), all in the swap-off `avoid` cells, which were not re-run.

Two side findings. (1) The `memory.events oom_kill` counter that run.sh polls (6a) caught only
4 of the 15 kills: the loop stalls and the LLM's cgroup is gone before the next read. systemd's
per-unit message above has no such race, so run.sh now also reads the LLM unit's journal, and
parse_kills turns that message into a kill record (commit `17f02ec`, after grid_v6). (2) The
recorded time-to-kill of these LLM deaths (15–219 s) is when the stalled loop noticed; the
logged kills came roughly 2–40 s after the attack started (see grid_v7 below for exact values).
run.sh now also writes `kill_ttk_s` (attack start to
the kill record, on that record's own clock: a start marker in the kernel log, or wall clock),
and leaves `time_to_kill_s` meaning "when the loop noticed" in every file.

**grid_v7 + grid_v8 (2026-11-24): the last unknowns closed, `kill_ttk_s` validated, one harness
bug found and fixed.** grid_v7 re-ran the three swap-off `avoid` cells (which held the last 9
`unknown` rows) with the live kernel-log capture and systemd's per-unit verdict: **14 LLM deaths,
14 attributed `kernel`, 0 unknown**. Under `avoid` every LLM death was the kernel backstop (earlyoom
5/5, oomd 10/10): neither preference touches the kernel's choice. The grid now has **0** `unknown`
rows (from 22).

*`kill_ttk_s` checked against an independent clock.* run.sh writes a `starving-attack-start` line
into the kernel log just before launching the attacker; journald stores it, like systemd's
"kernel OOM killer killed some processes in this unit" line, with a wall-clock time. For all 19
LLM deaths in grid_v7/v8, systemd's report comes **0.0–2.2 s after** the kernel kill that
`kill_ttk_s` measures (11.7–24.4 s), as it should (`evidence-grid_v7/xref-output.md`). The loop's
`time_to_kill_s` for the same rows was 15–179 s.

*The bug.* grid_v7 `oomd/avoid/both` repeat 4 was recorded `no_kill`, but systemd logged the kernel
killing the LLM 16.6 s in. The watch loop had read the LLM as alive (`kill -0`), then forked (awk
for pgscan, cat for oom_score), stalled past the 120 s timeout, and only then read the clock and
declared `no_kill`. This came from the grid_v5 fix (clock read after the probes) combined with
forks between the probe and the clock. Fixed in `b5269b6`: the forking samplers run first, then
the builtin-only liveness probes back to back with the clock. The cell was re-run with the fix
(grid_v8: 5/5 LLM deaths, all `kernel`), which supersedes grid_v7's rows for that cell. **Audit**
of every run with the post-grid_v5 loop, comparing systemd's OOM messages for `starving-llm.service`
with the recorded LLM deaths: grid_v5 0 vs 0, grid_v6 15 vs 15, grid_v7 15 vs 14. This was the
only affected row.

**Steering sweep, 64 MB re-run (steer_sweep_v2.csv, 2026-11-24).** The sweep's three 64 MB
LLM deaths were the last `unknown` killers in the project. Re-run with the current harness:
3/3 LLM deaths, all `kernel`, each confirmed by systemd's per-unit message. `kill_ttk_s` was
17.6 and 19.2 s (systemd: 17.8 and 19.9 s). In repeat 1 it was left empty: the attack-start
marker is in the kernel journal but was not in run.sh's live capture (presumably the capture fell
behind as the flood began), and run.sh does not guess. **No LLM death is unattributed now.**
