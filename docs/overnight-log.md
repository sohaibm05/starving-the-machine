# Overnight log — 2026-11-23 → 24 (unattended)

> **Morning summary is kept at the top and rewritten as work lands.** Everything below it is
> the running log, newest entries last. Times are the host's (+0500); the VM runs UTC.

## Morning summary (in progress)

- **Status:** Phase 2 re-run batch RUNNING on the VM since 21:05 (unit `starving-rerun`).
- Commits so far tonight: `2a46ece` (watchdog restart fix). Earlier this session, not yet
  pushed: `70454f1` (Phase 1), `fef200c` (Phase 2 scripts), `f013a3b` (Phase 3).
- Nothing has been pushed (ground rule). You push in the morning.

---

## Decisions made on your behalf

1. **Deployed to the VM by scp, not git.** You said never push; the VM worktree needs this
   branch's unpushed commits. I copied the 10 changed harness/llm files into
   `/tmp/track-a` and verified each by sha256 (identical to HEAD `2a46ece`). No git
   operation ran on the VM.
2. **`systemd-run` instead of `nohup`.** Same effect (backgrounded, logged to a file), but
   the orchestrator runs in `system.slice` at `oom_score_adj 0` with
   `ManagedOOMPreference=avoid` — the configuration that survived grid_v3. A `nohup` job
   from my SSH session would sit in `user.slice`, which the oomd `both` cells monitor and
   can kill. Unit: `starving-rerun`; log `/opt/starving-results/rerun.log`.
3. **Outputs on disk, not tmpfs.** `--out /opt/starving-results/{grid_v4,steer_sweep}.csv`
   so a VM reset cannot lose rows (`/tmp/track-a` is tmpfs). Copied into the repo when done.
4. **Restarted the stale watchdog.** The grid_v3 watchdog (pre-inode-fix code, started by the
   recovery at 01:05 UTC) was still running, and `arm_watchdog` would have *kept* it — so
   the re-run would have inherited the exact bug it exists to remove. Fixed `arm_watchdog`
   to always restart from the checkout (`2a46ece`); the new watchdog started 16:05:31 UTC.
5. **Did NOT run the 2 extra Gate 1 repeats.** They need `swapoff -a` (a system-setting
   change) and are not part of the Phase 2/4 VM work you authorised. Command is in
   "Blocked / for you" below.

## VM controls at launch (2026-11-23 16:00 UTC, idle, load 0.09)

| control | value |
| --- | --- |
| kernel | 7.0.0-43-generic |
| systemd | 259 (deb 259.9-0ubuntu0.1) |
| swap | `/swap.img` 1024 MB, on (run.sh toggles it per cell) |
| vm.overcommit_memory / ratio | 1 / 50 |
| RAM / vCPUs | 4,003,912 kB / 4 |
| oomd defaults (`systemd-analyze cat-config systemd/oomd.conf`) | limit 60% (upstream default), **duration 20 s** (Ubuntu drop-in `/usr/lib/systemd/oomd.conf.d/10-oomd-defaults.conf`, not upstream's 30 s) |
| idle check | no starving-* unit active except the stale grid_v3 watchdog; no grid process |

## Phase 2 batch

- 21:05 launched: `rerun_cells.sh` (8 cells × 5 → `grid_v4.csv`) then `steer_sweep.sh`
  (child_mb 64/256/512/1024/1536 × 3 → `steer_sweep.csv`). Expected ~2–2.5 h.

### Check-ins (every ~20 min)

| host time | unit | rows grid_v4 / steer | breadcrumb (last line) | note |
| --- | --- | --- | --- | --- |
| 21:05 | active | 0 / 0 | START kernel,oom_score_adj,many,off,na | launched |

## Blocked / for you

- **Push** the local commits (`git push`) — I never push.
- **2 extra Gate 1 repeats per mode** (makes H5's primary test able to reach p<0.05), same
  conditions as the original — swap OFF, overcommit 1, root hog 3000 MB for 30 s
  (`docs/gate1-findings.md`):
  ```
  sudo swapoff -a && cat /proc/sys/vm/overcommit_memory   # must print 1
  cd /tmp/track-a && sudo ./llm/gate1_premise.sh --mode 'mmap mlock' --repeats 2 --hog-mb 3000 --duration 30 --out-dir /opt/starving-results/gate1_extra
  sudo swapon -a
  ```
  Then `python llm/analyze_results.py results/grid_v3.csv --supersede results/grid_v4.csv --gate1-dir results/gate1 --gate1-dir results/gate1_extra -o results/grid_v3-analysis.md`.

## Findings tonight (from the grid_v3 evidence still on the VM)

(see entries below)
