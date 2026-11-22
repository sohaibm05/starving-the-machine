# Finding: per-process OOM killers cannot contain a many-hog swap-backed attack (host DoS)

**Status: qualitative finding, not grid data.** The `many`-hog × `swap=on` cells for the
per-process killers (kernel, earlyoom) and for oomd under `victim_only` are **excluded from
`grid_v2.csv`** — no rows are written for them. This document records what was observed and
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

1. **`oomd / none / many / on / victim_only`**
   - Watchdog log (`/run/starving-watchdog.log`) fired twice:
     `WATCHDOG killed starving-attacker.scope age=224s cap=200s` and `age=393s cap=200s`
     (the second shows even the avoid-protected watchdog was starved past its 200 s cap).
   - `journalctl -u systemd-oomd` over the run window showed oomd killing **system.slice OS
     services** under the global pressure it could not trace to `user.slice`:
     `ssh.service` (×5), `systemd-journald.service` (×5), `snapd.service` (×3),
     `rsyslog.service`, `systemd-networkd.service`. Load reached ~30. This is **partly a setup
     artifact**: the harness sets `ManagedOOMMemoryPressure=kill` on the whole of `system.slice`,
     so oomd's victim set includes OS services; a tighter design would scope oomd to a dedicated
     sub-slice holding only the LLM + monitor. The *mechanism* (oomd under `victim_only` cannot
     reach the `user.slice` attacker) stands regardless.
   - Breadcrumb (`/opt/starving-grid-breadcrumb.log`): `START` with no matching `DONE`.

2. **`earlyoom / none / many / on`**
   - Box unreachable ~10 min; breadcrumb `START earlyoom,none,many,on,na` with no `DONE`.
   - Host CPU (from the hypervisor) stayed busy (~55–70%), i.e. actively thrashing, not idle;
     `dmesg` showed the kernel OOM killer reaping `hog_many` children one at a time while they
     respawned. Recovery required a VM reset.
   - **Gap:** whether earlyoom's own daemon fired during this window was **not captured** before
     the reset — the evidence here is the kernel backstop, not earlyoom. The "per-process killer"
     claim is directly evidenced for the kernel; for earlyoom it rests on the mechanism (earlyoom
     also kills one process at a time) plus its clean behaviour on the *single*-hog swap=on cells.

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
