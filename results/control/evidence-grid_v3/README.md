# grid_v3 runtime evidence (copied off the VM, 2026-11-23 16:00 UTC)

Read-only copies of state the grid_v3 run left on the VM. The VM had not rebooted since the
06:04 UTC recovery, but that recovery truncated the breadcrumb and the watchdog log, so these
cover the **post-recovery cells only** (the oomd `memory_min` re-run onward: the rest of the
oomd arm, then the earlyoom and kernel arms).

| file | source on the VM |
| --- | --- |
| `breadcrumb.txt` | `/opt/starving-grid-breadcrumb.log` — cell START/DONE epochs |
| `watchdog-log.txt` | `/run/starving-watchdog.log` — every watchdog kill with `age=` and `cap=` |
| `journald-drops.txt` | `journalctl -u systemd-journald` lines with Missed/Suppressed |
| `grid_v3-console.txt` | `/tmp/track-a/grid_v3.log` (run.sh console; renamed: `*.log` is git-ignored) |
| `oomctl/` | one `oomctl dump` per oomd repeat (taken after each kill) |
| `oomd-conf.txt` | `systemd-analyze cat-config systemd/oomd.conf` |

`xref.py` cross-references them against `results/grid_v3.csv`; its output is
`xref-output.md`. Run from the repo root: `python results/control/evidence-grid_v3/xref.py`.
What it shows is written up in `../killer-attribution.md`:

1. **Sub-cap watchdog rows: run.sh stopped watching early** (kernel 65 s, 76 s, 180 s; earlyoom
   164 s): the logged watchdog `age` (215–229 s) exceeds the recorded time-to-kill, so the attack
   ran past the cap and the ttk is an understatement. *Retracted:* this was first read as a
   **stale watchdog clock**, "confirmed". That was wrong — the watchdog reset its clock after
   every kill, and grid_v4 (fresh clock) shows the same pattern; see `../evidence-grid_v4/`.
2. **journald dropped kernel messages** in every many-hog × swap=off cell window (149
   "Missed N kernel messages" events) — the setting behind the `killer=unknown` rows.
3. **oomd pressure:** where oomd killed, the cgroup over its 60 % limit was the attacker's
   user.slice; in the one surviving `victim_only` × swap=on cell, system.slice peaked at
   38.6 % avg60. The VM's oomd duration is **20 s** (Ubuntu drop-in), not upstream's 30 s.
