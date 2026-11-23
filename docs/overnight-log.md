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

1. **~~Stale watchdog clock: CONFIRMED~~ — RETRACTED 2026-11-24 03:50, see "Session 2" below.**
   (was "suspected, unverified"). For every sub-cap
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
| stale watchdog clock "suspected, unverified" | ~~strengthened → confirmed~~ **RETRACTED** (Session 2) | the old watchdog reset its clock after every kill, and grid_v4 with a fresh clock shows the same pattern: run.sh ended its watch early |
| killer=unknown "journal gap, unverified" | **partly strengthened** — drops observed; per-row loss still inferred | journald Missed-message log; drops also in cells that attributed fine |
| "why oomd didn't fire" — inferred | **partly measured**, with a stated gap | oomctl dumps exist only for the mlock victim_only cell |
| "stale clock" sentence in the H4 summary | now conditional on the data, cites the evidence | so it stays true once grid_v4 supersedes the cells |

---

## Session 2 — 2026-11-24 (resumed after the usage limit)

### Check-ins
| host time | unit | rows | note |
| --- | --- | --- | --- |
| ~03:30 | `starving-rerun` inactive | grid_v4 40 / steer 15 | Phase 2 batch finished overnight; both CSVs + evidence copied read-only into the repo |
| 03:41 | `starving-modeb` launched | — | Phase 4 option (a) (Phase 2 done, >2 h left): `modeb_cells.sh --out /opt/starving-results/modeB.csv`, systemd-run unit as in decision 2 |
| 03:50 | `starving-modeb` active | modeB 6 | load 7–8; oomd/none/many/on/both repeat 1 = **killed=both, killer=oomd, 67 s** |
| 03:55 | `starving-modeb` finished (22:54:56 UTC) | modeB 10 | copied `modeB.csv` + `evidence-modeB/` (oomd journal, LLM/monitor journal, 10 oomctl dumps) |

### Decisions
6. **Phase 4: option (a), run Mode B on the VM.** Phase 2 had finished and >2 h remained.
   Deployed `run.sh`, `grid_lib.sh`, `modeb_cells.sh` by scp (sha256-checked); smoke test
   `oomd/none/single/on/both --monitor-placement shared` gave attacker/oomd, valid=1.
7. **Did not set `vm.oom_dump_tasks=0`** although it is the measured cause of the
   `killer=unknown` rows: it is a system setting. Recorded as a recommendation.
8. **Did not re-run the oom_score_adj many/off cells with the run.sh probe fix** while Mode B
   runs (one batch at a time). It would test the diagnosis below. `rerun_cells.sh` has no
   cell filter: `--out /opt/starving-results/grid_v5.csv` re-runs all 8 cells (~2.5 h); trim
   its cell list to the 4 `oom_score_adj,many,off` cells for a ~1 h run.

### Findings
1. **Stale watchdog clock — RETRACTED.** In grid_v4 every repeat had one watchdog kill at
   age ≥ 184 s, yet run.sh recorded ttk 36–179 s on 9 grid rows and 6 sweep rows, and one row
   `killed=attacker` (kernel/oom_score_adj repeat 2, 36 s vs age 184 s). The watchdog cannot be
   stale there (fresh per-inode clock; and the old one reset after every kill). The error is
   run.sh's: its watch ended while the attack ran on. Cause inferred, two candidates (forked
   probe misreading; loop stalling with `elapsed` taken before the stall); both fixed in
   `run.sh` (builtin `cgroup.events` read; `$EPOCHSECONDS` after the probes). Not re-run.
2. **`killer=unknown` mechanism measured.** `vm.oom_dump_tasks=1` + 256 KiB ring buffer +
   ~150-line OOM reports → the buffer holds ~12 kills. The dmesg fallback resolved 2 of 15.
3. **Steering sweep.** 64 MB children → LLM dies 3/3; ≥ 256 MB → LLM survives 12/12. The bar
   is the *reclaimed* LLM (~115–240 MB from its live oom_score), not 1.2 GB. At 1024/1536 MB
   the surviving LLM served 0.00 tok/s.

### Claims weakened or corrected (Session 2)
| claim | change | why |
| --- | --- | --- |
| "stale watchdog clock confirmed" | **retracted** | see Finding 1 |
| sub-cap watchdog rows "the attack was cut short" | **reversed**: the attack ran past the cap; ttk is a lower bound | watchdog age ≥ cap in every checked repeat |
| "oom_score_adj: the kernel contained the attack once" (v4 `attacker` row) | **not containment** | that scope was killed by the watchdog at 184 s |
| H4 text "run.sh's loop was still running — no livelock yet" | **removed** | the loop's own timing is the thing in doubt |
| "each child smaller than the 1.2 GB LLM" (integrity-checks, hog_many.c "~600 MB") | **corrected → smaller than the reclaimed LLM (~115–240 MB)** | steering sweep + live oom_score |
| dmesg fallback "resolved 3" | **corrected → 2 of 15** | recount |
| `attacker_peak_rss_kb` in the sweep | **flagged**: often "memory requested", not resident (up to 66 GB) | progress-file fallback after the scope is gone |
| Mode B "blinding" | **reported small**: oomd killed the LLM cgroup + monitor 1/5; vs Mode A 0/5 is not a difference (Fisher p = 1) | `results/control/modeB-finding.md` |
| "oomd exposes mmap — not observed" | **narrowed** to "not observed under victim_only"; observed once under `both` (Mode B), with oomd's candidate log | `evidence-modeB/oomd-journal.txt` |

### Step 3a review (Session 2)
| file | finding | action |
| --- | --- | --- |
| `llm/bench_protections.sh` | never run for the report, no output committed; its hog runs as root | header + `llm/README.md` say so |
| `llm/gate1_premise.sh` | verdict printed a fixed "mlock inverts both signals…" line regardless of data, and did not flag that mlock's tok/s is post-hog-kill | reworded as the hypothesis the premise is for + caveat (future runs only; `results/gate1/` untouched) |
| `llm/setup.sh` | header said Ubuntu 24.04 (VM is 26.04.1); model pulled from HF `main` (mutable) | header corrected; points at the recorded SHA256 |
| `harness/setup_attacker.sh` | no bug (refuses same user / privileged groups; lingering) | — |
| `attacker/hog_many.c` top | "~600 MB after reclaim" contradicted by the sweep | corrected (earlier commit) |
| `docs/gate1-findings.md`, `docs/partner-handoff.md` | H5 "strongly confirmed"/"✅ confirmed" vs final INCONCLUSIVE; handoff said swap 2 GB (grid used 1 GB) | dated correction notes added, original text kept |
| `harness/control_not_largest.sh`, `llm/measure_tokens.py` | reviewed in Session 1 | see above |
| H3 oom_score per swap setting | **checked: holds in both.** Median live LLM oom_score (grid_v3 valid rows) none vs mlock: swap=off 710 vs 867 (n 39/40); swap=on 722 vs 824 (n 25/25). The pooled 716 vs 866 is not a swap artefact (with grid_v4 superseding: off 715/867) | none needed |

### 3b–3d (Session 2)
- `docs/proposal-vs-delivered.md`, `docs/report-draft.md` written.
- `docs/make_figures.py`: **matplotlib is not installed on this host** (not installed by me), so it wrote only the figure-data CSVs in `docs/figures/`. Run it where matplotlib exists to get the 5 PNGs.
