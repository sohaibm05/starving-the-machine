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
2. **`oom_score_adj` defends under the oomd arm via the kernel backstop, not via
   oomd honoring the setting** (oomd ignores `oom_score_adj` by design; CLAUDE.md).
   This is consistent with the oomd `oom_score_adj` cells showing the LLM cgroup
   with the *highest* pgscan yet surviving — oomd would have picked the LLM, so
   oomd did not make that kill. **(Updated: the final analysis labels H4 SUPPORTED —
   no universal protection. `oom_score_adj` defends under kernel/earlyoom but NOT under
   oomd, which ignores it. Earlier drafts here said "H4 falsified"; that is superseded by
   `../analysis-report.v2.md`.)** The honest mechanism under oomd with `oom_score_adj` is
   "kernel backstop wins the race," not "oomd obeys oom_score_adj".
3. **Fix applied and RELABELLED** (`run.sh`): the oomd arm now captures the kernel journal
   as well, so `parse_kills` attributes kernel-backstop kills to `kernel`. The relabel has
   been carried out — `results/grid_v2.csv` already records `killer=kernel` (not `oomd`) for
   the swap=off oomd cells (60/60). This is no longer "deferred".
