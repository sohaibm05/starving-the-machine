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
2. **`oom_score_adj` is NOT a defence against the many-hog attack under ANY manager.**
   For a *single* hog it steers the score-based killer off the LLM (the hog dies, the
   LLM lives). But against the many-hog × swap=off attack it does **not** resolve
   anything: the LLM survives, yet no manager contains the attack — the per-process
   killer keeps reaping respawning 64 MB children while new ones outpace it, the host
   livelocks, and the system.slice watchdog has to halt the cell. In `grid_v3` every
   such cell ends that way: **kernel 5/5 watchdog, oomd 10/10 watchdog (both topologies),
   earlyoom 3 watchdog + 2 uncontained no_kill** — zero clean kills. So `oom_score_adj`
   *converts the many-hog attack into a host DoS* rather than defending against it.
   Under oomd this is doubly true: oomd ignores `oom_score_adj` by design (it selects on
   PSI/pgscan; CLAUDE.md), so even the single-hog "steering" seen in the oomd arm is the
   kernel backstop winning the race, not oomd honouring the setting. **(The final analysis
   labels H4 SUPPORTED — no universal protection. Earlier drafts here said "H4 falsified"
   and later "`oom_score_adj` defends under kernel/earlyoom"; both are superseded by
   `../grid_v3-analysis.md`, which records the host-DoS result above.)**
3. **Fix applied and RELABELLED** (`run.sh`): the oomd arm now captures the kernel journal
   as well, so `parse_kills` attributes kernel-backstop kills to `kernel`. The relabel has
   been carried out — `results/grid_v3.csv` records **no** `killer=oomd` for the swap=off oomd
   cells: every attributed kill there is `kernel` (73) or the livelock watchdog (10), never
   `oomd` (the remaining swap=off oomd LLM deaths are `killer=unknown` — an unattributed
   journal gap, see the attribution-gap note below). This is no longer "deferred".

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

**The killing signal is UNATTRIBUTED; the likely cause is a journal gap (NOT verified).**
These rows are counted correctly as LLM deaths and change no verdict — only the *killer label*
is missing. The same cell shows the gap is a grid_v3 artefact, not a property of the attack:
`kernel,none,many,off` was `killer=kernel` **3/3 in grid_v2** but `killer=unknown` **5/5 in
grid_v3**. The one relevant change between those runs is **`OOMPolicy=continue`**: the hog now
keeps respawning, so the kernel prints a full multi-line OOM report for *every* child it kills
and journald is very plausibly flooded/rate-limited. `run.sh` parses the journal the moment the
LLM pid vanishes, so the LLM's own "Killed process" line is most likely **delayed or dropped**
under that printk flood. This is the likely cause; it has **not been verified** (the per-run
journals were not persisted, and we do not re-run the grid).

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
