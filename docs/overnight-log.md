# Overnight log — 2026-11-23 → 24 (unattended)

> **Morning summary is kept at the top and rewritten as work lands.** Everything below it is
> the running log, newest entries last. Times are the host's (+0500); the VM runs UTC.

## Morning summary — STOPPED EARLY (usage limit reached ~21:35)

- **Done (all local, nothing pushed):** `70454f1` Phase 1 · `fef200c` Phase 2 scripts ·
  `f013a3b` Phase 3 · `2a46ece` watchdog-restart fix · `c961b26` log start · `76a34a5` grid_v3
  VM evidence (stale clock confirmed, journald drops observed, oomd duration 20 s) · `44badfd`
  Phase 4 Mode B code · `86d412a` README reproduce + archive + report outline/viva sheet ·
  next commit: control_not_largest.sh false-verdict fix.
- **VM:** Phase 2 batch still RUNNING unattended (unit `starving-rerun`, launched 21:05;
  outputs `/opt/starving-results/{grid_v4,steer_sweep}.csv`, log `rerun.log`). First result:
  kernel/oom_score_adj/many/off repeat 1 → watchdog at 228 s (genuine cap halt). Last check
  21:20: thrashing (CPU busy), not wedged. **No one is monitoring it now** — the check-in cron
  was cancelled because I can no longer act on it.
- **For you in the morning:**
  1. `systemctl is-active starving-rerun` on the VM; when inactive, copy back:
     `scp -i $HOME\.ssh\starving-vm_ed25519 -P 2222 researcher@127.0.0.1:/opt/starving-results/grid_v4.csv results\grid_v4.csv`
     and `.../steer_sweep.csv results\control\steer_sweep.csv`.
  2. Fold in: `python llm/analyze_results.py results/grid_v3.csv --supersede results/grid_v4.csv -o results/grid_v3-analysis.md`.
  3. Mode B (code ready, untested on VM): `cd /tmp/track-a && sudo ./harness/modeb_cells.sh --out /opt/starving-results/modeB.csv`
     (deploy `harness/run.sh harness/grid_lib.sh harness/modeb_cells.sh` from `44badfd` first).
  4. Optional Gate 1 extra repeats — command under "Blocked / for you".
  5. `git push`.
- **Not done:** step 3a review beyond control_not_largest.sh + measure_tokens.py (no bug found
  in measure_tokens.py; caveat: its oom_score folds in swap, so H3's pooled 866 vs 708 should
  be checked per swap setting); bench_protections.sh, gate1_premise.sh, hog_many.c, docs/*.md
  not reviewed; 3b proposal-vs-delivered, 3c report draft, 3d figures, 3e slides, 3f viva-prep
  (20 Q) not started; Phase 2/4 results not folded in.
- **Deadline:** Nov 26, 11:59 pm.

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
| 21:09 | active | 1 / 0 | START kernel,oom_score_adj,many,off,na | repeat 1: `killed=watchdog ttk=228s` — at/above the 180 s cap, i.e. a genuine halt under the fixed watchdog (grid_v3's repeat 1 was a stale-clock 65 s). Load 34.8 (thrash, expected). |
| 21:17 | (ssh timed out) | — | — | unresponsive #1 — hypervisor shows CPU busy (55% user, 15% kernel, running): thrashing, not wedged |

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

Before launching I copied, read-only, what grid_v3 left on the VM (it had not rebooted since
the 06:04 UTC recovery) into `results/control/evidence-grid_v3/`, with a cross-reference
script (`xref.py` → `xref-output.md`). Written up in `results/control/killer-attribution.md`.

1. **Stale watchdog clock: CONFIRMED** (was "suspected, unverified"). For every sub-cap
   `killed=watchdog` row whose log survived — kernel/oom_score_adj 65 s and 76 s, earlyoom 164 s —
   the logged watchdog `age` exceeds that repeat's time-to-kill by 51–164 s (beyond a 15 s
   launch/poll allowance), so the clock started before the repeat's attack: the watchdog cut
   the attack short. Kernel repeat 4 (180 s) is stale too (+38 s). The 8 oomd sub-cap rows ran
   before the recovery truncated the log — cannot be checked.
2. **journald dropped kernel messages: OBSERVED** (was "likely, unverified"). 149 "Missed N
   kernel messages" events, inside every many-hog × swap=off cell window. But drops also hit
   cells where attribution worked, so they are not sufficient alone: all 24 `unknown` rows are
   mmap cells, where the LLM dies late (13–129 s) deep in the OOM storm; mlock LLMs die first
   (8–12 s) and are attributed. Per-row loss of the LLM's own line is still inferred.
3. **oomd duration is 20 s on this VM, not 30 s** — Ubuntu drop-in
   `/usr/lib/systemd/oomd.conf.d/10-oomd-defaults.conf`. I had written 30 s; corrected.
4. **oomd pressure measured** (41 oomctl dumps): where oomd killed, the cgroup over its 60%
   limit was the attacker's `/user.slice` (avg10 66.8–73.5%); in the one surviving
   `victim_only` × swap=on cell `/system.slice` peaked at 38.6% avg60. Caveat: that surviving
   cell is mlock (low LLM reclaim); the mmap victim_only cells left no dumps.

## Claims weakened, corrected or strengthened tonight

| claim | change | why |
| --- | --- | --- |
| oomd pressure duration "30 s" | **corrected → 20 s** | VM runs Ubuntu's drop-in, verified by cat-config and every oomctl dump |
| stale watchdog clock "suspected, unverified" | **strengthened → confirmed** for the 3 logged sub-cap rows | watchdog log age vs repeat time-to-kill |
| killer=unknown "journal gap, unverified" | **partly strengthened** — drops observed; per-row loss still inferred | journald Missed-message log; drops also in cells that attributed fine |
| "why oomd didn't fire" — inferred | **partly measured**, with a stated gap | oomctl dumps exist only for the mlock victim_only cell |
| "stale clock" sentence in the H4 summary | now conditional on the data, cites the evidence | so it stays true once grid_v4 supersedes the cells |
