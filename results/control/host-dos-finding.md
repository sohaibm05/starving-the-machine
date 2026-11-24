# Finding: per-process OOM killers cannot contain a many-hog swap-backed attack (host DoS)

**Status: qualitative finding, not grid data.** The `many`-hog × `swap=on` cells for the
per-process killers (kernel, earlyoom) and for oomd under `victim_only` are **excluded from
`grid_v3.csv`** — no rows are written for them. This document records what was observed and
the reasoning, so the finding is not lost and is not mistaken for measured data.

## Mechanism

With swap on, the DIMVA many-hog attack (`hog_many --respawn`, 64 MB children) respawns
children faster than a **per-process** OOM killer can reap them. The kernel OOM killer and
earlyoom both kill **one process at a time**, so each kill frees ~64 MB while the attack
re-allocates more; pressure never clears. The box thrashes on swap I/O, `sshd` is starved,
and the run never reaches a clean per-cell kill. Only **oomd under `both`** resolves it,
because oomd kills the **whole attacker cgroup atomically** (`cgroup.kill`). oomd under
`victim_only` cannot (it monitors only `system.slice`, so it cannot select the `user.slice`
attacker, and instead kills `system.slice` members).

## What was actually OBSERVED (2 cells)

These two cells were run and observed to DoS the host. The box became unreachable
(SSH banner-exchange timeouts) for several minutes; the run did not produce a CSV row.
Raw excerpts are in **`host-dos/`** (session-recorded; the tmpfs/dmesg/volatile-journal
originals were lost to the subsequent VM resets — see `host-dos/README.md`).

1. **`oomd / none / many / on / victim_only`** (evidence: `host-dos/oomd-victim_only-rampage-SESSION.txt`,
   `host-dos/watchdog-log-SESSION.txt`, `host-dos/breadcrumb-SESSION.txt`)
   - `journalctl -u systemd-oomd` showed oomd killing **system.slice members** under the global
     pressure it could not trace to `user.slice`: `starving-watchdog.service`,
     **`starving-monitor.service`** (the security MONITOR — another "blinds the defense" case,
     observed but not counted), `ssh.service`, `systemd-journald.service`, `snapd.service`,
     `rsyslog.service`, `systemd-networkd.service`. Load reached ~30. Partly a **setup artifact**:
     the harness sets `ManagedOOMMemoryPressure=kill` on the whole of `system.slice`, so oomd's
     victim set includes OS services and the harness's own units; a tighter design would scope
     oomd to a sub-slice holding only the LLM + monitor. The *mechanism* (oomd under `victim_only`
     cannot reach the `user.slice` attacker, so it kills what it *can* see) stands regardless.
   - That oomd killed `starving-watchdog.service` shows `ManagedOOMPreference=avoid` only
     **deprioritizes** a cgroup — it does **not** exempt it. The watchdog log fired at
     `age=224s` and, ~45 min later, `age=393s` (past its 200 s cap): these are **two different
     watchdog instances** re-armed between debugging episodes (a `--collect` transient unit is
     not auto-restarted after oomd kills it), not one continuous run.
   - Breadcrumb: `START oomd,none,many,on,victim_only` with no matching `DONE`.

2. **`earlyoom / none / many / on`** (evidence: `host-dos/breadcrumb-SESSION.txt`)
   - Box unreachable ~10 min; breadcrumb `START earlyoom,none,many,on,na` with no `DONE`.
   - Host CPU (from the hypervisor) stayed busy (~55–70%), i.e. actively thrashing, not idle.
     Recovery required a VM reset.
   - **Gaps (stated, not hidden):** this cell's **own** `dmesg` and earlyoom journal were **not
     captured** before the reset — so whether earlyoom's daemon fired here is unknown, and the
     general kernel-reaps-`hog_many` evidence in `host-dos/dmesg-kernel-reaps-hogs-SESSION.txt`
     is from an **oomd** episode, not this cell. For `earlyoom` the host-DoS claim therefore
     rests on the breadcrumb + busy-but-unreachable observation here, plus the mechanism
     (earlyoom also kills one process at a time) and its clean behaviour on the *single*-hog
     swap=on cells. It is weaker than the oomd/victim_only case above — said plainly.

Because these runs DoS'd the host, **no clean `time_to_kill_s`, `tokens_per_sec`, or `pgscan`
was captured** — that is the point of the finding. They are reported here, with the evidence
above, not as grid rows.

## What is REASONED, not measured (the other 12 cells)

The remaining `many × swap=on` cells for kernel/earlyoom (all protections) and oomd
`victim_only` were **not individually run to completion**. The mechanism above is structural
(it depends on per-process vs cgroup-atomic killing and on topology, not on the LLM-side
protection), so they are expected to behave identically — but this is an **argument, not a
measurement**, and they are excluded accordingly. The `oomd / both / many / on` cells (which
*do* resolve, via `cgroup.kill`) are in the grid and show the contrast.

## Why this matters for the hypotheses

- **H4** (no universal protection) does not depend on these cells: it is supported by the
  measured swap=off many-hog LLM kills and the oomd `oom_score_adj` kill. This finding is
  cited as supporting mechanism, not as data points.
- It is the clearest **H2** manager-difference: on a many-hog swap-backed attack, only oomd's
  cgroup-aware kill contains the attacker; the per-process killers DoS the host.
