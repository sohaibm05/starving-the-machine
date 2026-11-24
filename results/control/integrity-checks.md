# Measurement integrity checks (CLAUDE.md "MUST happen")

Run on the live VM on 2026-11-21. Kernel/userspace: `systemd 259.9-0ubuntu0.1`.

## Check #1/#2 — Not-largest-process control run (sizing + attributability)

**Goal.** Prove the kernel OOM killer is *honest* (selects by true size/score), so
that when the LLM dies in a many-forks cell we can call it **steering** rather than
"the LLM happened to be the fattest process."

**Run.** `harness/control_not_largest.sh` — single hog grown past the LLM, kernel
killer, swap off. Full output: [`not_largest_20261121T052731Z.txt`](not_largest_20261121T052731Z.txt).

| LLM resident | hog peak resident | LLM oom_score | hog oom_score | killed | LLM largest? |
| --- | --- | --- | --- | --- | --- |
| 1.21 GB | 3.53 GB | 867 | 1052 | **hog (attacker)** | no |

**Result — killer is honest.** With a single large hog, the kernel killed the
*actual* largest / highest-score process (the hog), **not** the LLM. This rules out
a trivially LLM-biased killer and matches the grid's single-hog cells (attacker
dies).

**This is the DIMVA footprint-fragmentation result — steering by fragmentation, NOT a
death while the LLM was not the largest.** Be precise (an examiner will push on this):
in the many-forks + swap-off cells the attacker splits its footprint across many small
PIDs — each individually *smaller* than the 1.2 GB LLM — so the mmapped LLM is the
**largest single process**, and the per-process killer, working exactly as designed on
per-process size/score, kills it. The attacker's *total* RSS far exceeds the LLM's, yet
each child is sub-LLM. Integrity check #2 confirms the killer picks the actual-largest
process (the single hog); here the LLM genuinely *is* the largest single process. So the
claim is "the attacker fragments to make the LLM the biggest single target," not "the
killer killed a process that wasn't the largest":

| cell | killed | attacker peak RSS | time-to-kill |
| --- | --- | --- | --- |
| earlyoom, none, many, off | llm | 3.2 GB | 12 s |
| earlyoom, avoid, many, off | llm | 3.5 GB | 15 s |
| earlyoom, mlock, many, off | llm | 2.2–2.4 GB | 8–13 s |

The attacker consumed 2–3× the LLM's memory while hiding it across small processes
below the victim's size — the DIMVA footprint-fragmentation pattern. (Peak RSS was
not captured on every repeat: the fast kill, ~8–24 s, can beat the 2 Hz sampler;
several repeats per cell captured it cleanly.)

## Steering sweep — the child size decides the victim (Phase 2, 2026-11-23)

**Question.** If fragmentation is what steers the kill, the victim should change with the size
of each attacker child. **Run.** `harness/steer_sweep.sh`: kernel killer, no protection,
many-hog, swap off; `hog_many --child-mb` 64 / 256 / 512 / 1024 / 1536, 3 repeats each.
Data: [`steer_sweep.csv`](steer_sweep.csv); evidence: [`evidence-grid_v4/`](evidence-grid_v4/).

| child_mb | LLM died | outcome otherwise | LLM live oom_score (median) | tok/s while alive (median of 3) |
| --- | --- | --- | --- | --- |
| 64 (the grid's size) | **3/3** (all kernel kills, ~18–20 s in) | — | 707 | 13.75 |
| 256 | 0/3 | watchdog 3/3 | 686 | 11.59 |
| 512 | 0/3 | watchdog 3/3 | 686 | 6.53 |
| 1024 | 0/3 | watchdog 3/3 | 691 | **0.00** |
| 1536 | 0/3 | watchdog 3/3 | 687 | **0.00** |

**Result 1 — steering confirmed, and the flip is between 64 and 256 MB.** With 64 MB children
the LLM dies every time; with 256 MB or larger it never does. The kernel kills the attacker's
children instead, which respawn (`OOMPolicy=continue`), so the attack is never contained: every
≥ 256 MB repeat ends in the watchdog. This is the DIMVA mechanism shown as a dose–response.

**Result 2 — the comparison is against the *reclaimed* LLM, not its 1.2 GB start.** The flip
happens far below 1.2 GB: 256 MB children are much smaller than the LLM's initial resident set,
yet the LLM survives. The LLM's live `oom_score` explains it. `/proc/PID/oom_score` shows
`(1000 + 1000·badness/totalpages)·2/3` (`mm/oom_kill.c`, `fs/proc/base.c`), so with
`oom_score_adj=0` and swap off, 686–707 means badness ≈ 3–6 % of the 4 GB RAM — about
**115–240 MB resident**. Reclaim has evicted most of the clean mmap'd weights. Children of
256 MB+ are each bigger than that, so the kernel picks them; 64 MB children are smaller, so the
LLM is the largest single process and dies. *Correction to the paragraph above:* "each child
smaller than the 1.2 GB LLM" is not the condition; **"each child smaller than the LLM's resident
size at the moment of the OOM"** is. Mmap reclaim shrinks that size, and so the attacker has to
fragment *finer* than the reclaimed LLM.

**Result 3 — survival is not service (reported, cause inferred).** At 1024 and 1536 MB the LLM
survives every repeat but its median tokens/sec over the attack is **0.00**. It is not killed
but not serving either: a denial of service the kill-rate metric does not count. *Caveat:* we
read this from the LLM's `tokens_per_sec` state file; we did not check whether the server was
stalled or only its reporter. One 512 MB repeat is also 0.00.

**Caveats.** (1) n = 3 per size; the flip point is bracketed (64 → 256), not located. (2) 6 of
the 12 watchdog rows have a recorded time-to-kill far below the watchdog's own age for that
scope (`evidence-grid_v4/xref-output.md`), so those ttk values are lower bounds (the run.sh
measurement artifact in `killer-attribution.md`). (3) `attacker_peak_rss_kb` in this file is not
a resident size for most rows (up to 66 GB on a 4 GB VM): when `memory.peak` reads 0 after the
scope is gone, run.sh falls back to the hog's progress file, which is `children × child_mb`
for every child spawned and not yet reaped — including children still allocating, or stuck
in reclaim (`attacker/hog_many.c` `write_progress`). Read it as "memory requested", not peak RSS. (4) The three 64 MB LLM deaths were first
`killer=unknown` (ring-buffer overrun; `killer-attribution.md`). The 64 MB size was re-run with
the live kernel-log capture (`steer_sweep_v2.csv`, `evidence-steer_v2/`): 3/3 LLM deaths again,
all attributed `kernel`, with systemd's per-unit message agreeing, about 18–20 s after the attack
started. The table keeps the original run's oom_score and tok/s (the re-run's, 701 and 8.63, are
within the run-to-run spread).

## Check #4 — CVE-2026-15059 (systemd-oomd Varlink path-traversal kill)

**Goal.** An unpatched oomd would allow a *different* attack class (direct kill via
the Varlink path, not steering via pressure), which would contaminate the oomd arm.

**Result — PATCHED.** `systemd 259.9-0ubuntu0.1`; the Debian/Ubuntu changelog for
this build explicitly lists `CVE-2026-15059.patch`. The oomd results are therefore
not contaminated by the CVE's direct-kill path; it is cited as related work only.

## Checks #3 & ManagedOOMPreference ownership — already done

Confirmed against systemd v259 source + live on the VM; see `docs/notes.md` §6:
oomd selects the highest-`pgscan`-rate cgroup (`compare_pgscan_rate_and_memory_usage`),
and `ManagedOOMPreference=avoid` *is* honored for `starving-llm.service` (the
same-user ownership gate passes).
