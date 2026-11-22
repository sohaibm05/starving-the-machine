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
