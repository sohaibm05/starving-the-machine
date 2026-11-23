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
   The data does **not** establish a true livelock. A genuine watchdog kill needs the
   scope to reach `age > cap` (180 s swap=off), yet **11 of the 18** `oom_score_adj`
   many/off `killed=watchdog` rows ended with `time_to_kill_s` *below* that cap (9 of them
   clearly so — e.g. 65 s, 76 s, 109 s, 117 s, some while `run.sh`'s own ~1 Hz loop was
   still responsive, i.e. it had not even reached its 120 s timeout, so there was no
   livelock to break; the other two are oomd rows at 169 s/171 s, within ~10 s of the cap).
   The
   supported claim is only **"no manager contained the many-hog swap=off attack under
   `oom_score_adj` within the run window"**. The two earlyoom `no_kill` rows simply reached
   the 120 s timeout uncontained — **"not contained in 120 s"**, not a host DoS.

   **Cause: a stale watchdog age clock — CONFIRMED for every sub-cap row whose log
   survived.** `watchdog.sh` set `first_seen` once per non-empty scope and reset it only when
   a 3 s poll caught the scope *empty* or after a kill. Every repeat recreates
   `starving-attacker.scope` with the same name, so if the watchdog misses the empty gap
   between repeats (it polls every 3 s and is itself slowed by the thrash), `first_seen`
   carries over and `age` is already past the cap on the next repeat.

   *Evidence* (`evidence-grid_v3/`, copied off the VM on 2026-11-23; analysis in
   `evidence-grid_v3/xref.py` → `xref-output.md`). Each repeat had exactly one watchdog kill,
   logged with its `age`. The watchdog fires only at `age > cap`, and run.sh's
   `time_to_kill_s` is measured from that repeat's attack start, so **age − ttk > 15 s means
   the clock started before the attack** (15 s allows for run.sh starting its clock only
   after the scope populates, plus one poll):

   | cell | repeat | ttk | watchdog age | age − ttk | verdict |
   | --- | --- | --- | --- | --- | --- |
   | kernel/oom_score_adj/many/off | 1 | 65 s | 229 s | +164 s | **stale** |
   | kernel/oom_score_adj/many/off | 2 | 76 s | 227 s | +151 s | **stale** |
   | kernel/oom_score_adj/many/off | 4 | 180 s | 218 s | +38 s | **stale** |
   | earlyoom/oom_score_adj/many/off | 1 | 164 s | 215 s | +51 s | **stale** |
   | kernel/oom_score_adj/many/off | 3, 5 | 251, 220 s | 223, 208 s | −28, −12 s | fresh clock |
   | earlyoom/oom_score_adj/many/off | 2, 5 | 190, 187 s | 196, 195 s | +6, +8 s | within slop |

   So all 3 sub-cap rows with a surviving log (65 s, 76 s, 164 s) were the watchdog killing
   the attack *early on a stale clock* — the attack was cut short, not contained. The other 8
   sub-cap rows are the oomd `oom_score_adj` cells, which ran **before** the 06:04 UTC
   recovery truncated the log, so they cannot be checked; they share the mechanism.
   **Consequence:** those rows say nothing about whether the manager would have contained the
   attack, which is why the cells are re-run (Phase 2, `grid_v4.csv`) with the fixed watchdog.

   **Fixed for future runs:** `watchdog.sh` now resets `first_seen` whenever the scope's
   cgroup-directory **inode** changes (a new repeat's scope), not only when a poll sees it
   empty. No committed row is changed. **(The final analysis labels H4 SUPPORTED — no
   universal protection; H4 does not depend on this watchdog question, since `memory_min`
   and `mlock` each fail on clean LLM kills 5/5. Earlier drafts said "H4 falsified" and
   later "`oom_score_adj` defends under kernel/earlyoom"; both are superseded by
   `../grid_v3-analysis.md`.)**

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
journals were not kept). The Phase 2 re-run of these cells, with the dmesg fallback, tests it.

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
