# grid_v4 + steering-sweep runtime evidence (copied off the VM, 2026-11-23/24)

Read-only copies from the Phase 2 batch (unit `starving-rerun`, 16:05–~22:00 UTC), run with the
fixed watchdog (per-scope inode clock).

| file | source on the VM |
| --- | --- |
| `breadcrumb.txt` | `/opt/starving-grid-breadcrumb.log` — cell START/DONE epochs |
| `watchdog-log.txt` | `/run/starving-watchdog.log` — every watchdog kill with `age=` |
| `journald-drops.txt` | `journalctl -u systemd-journald` Missed/Suppressed lines |
| `rerun-console.txt` | `/opt/starving-results/rerun.log` (run.sh console) |
| `oomctl/` | one `oomctl dump` per re-run oomd repeat |
| `ring-buffer.txt` | `sysctl vm.oom_dump_tasks`, kernel `CONFIG_LOG_BUF_SHIFT`, OOM report sizes in `dmesg` |

`xref.py` → `xref-output.md` (run from the repo root). It pairs each watchdog kill with its
repeat and flags rows whose recorded time-to-kill is far below the watchdog's own age for that
scope. Result: every sub-cap watchdog row, and one `killed=attacker` row
(kernel/oom_score_adj/many/off repeat 2, 36 s vs age 184 s), ended run.sh's watch while the
attack was still running. Written up in `../killer-attribution.md`; the earlier "stale watchdog
clock" explanation is retracted there.
