# Overnight log — 2026-11-23 → 24 (unattended)

> **Morning summary is kept at the top and rewritten as work lands.** Everything below it is
> the running log, newest entries last. Times are the host's (+0500); the VM runs UTC.

## Morning summary — 2026-11-24, ~04:15 (Session 2)

**State:** all local, nothing pushed. Tests 26/26 OK at every commit. The working tree is clean
apart from line-ending stat noise (`git diff` is empty). **One VM job is still running**
(grid_v5, below).

**Commits since you left** (on top of `074ed13`):
`af167ed` Phase 2 results (grid_v4 + steering sweep + evidence + run.sh probe fix) ·
`53c59c7` **retraction of "stale watchdog clock"** + ttk fix + steering/ring-buffer write-ups ·
`262629f` Mode B results · `ed5685d` `rerun_cells.sh --only` · `09a2081` 3a review ·
`e108039` proposal-vs-delivered + report draft · `10e52bc` make_figures.py + figure CSVs ·
`3923483` slides outline + demo plan · `1a9900d` viva prep · (next: this summary, grid_v5 fold-in).

**Headline findings tonight**
1. **Steering dose-response:** 64 MB children → LLM dies 3/3; ≥ 256 MB → 0/12. The bar is the
   LLM's *reclaimed* size (~115–240 MB), not 1.2 GB. At ≥ 1 GB children the LLM survives at
   0 tok/s.
2. **Mode B:** once in 5, oomd ranked `starving-llm.service` first by pgscan and killed it; the
   monitor inside died with it; oomd then killed journald and snapd. This is CLAUDE.md's
   prediction, observed with oomd's own log (rate not established, Fisher p = 1 vs Mode A).
3. **`killer=unknown` explained:** `vm.oom_dump_tasks=1` + 256 KiB ring buffer + ~150-line
   reports. The dmesg fallback recovered only 2 of 15.

**Claims weakened (full table under Session 2):** "stale watchdog clock CONFIRMED" →
**retracted**. Watchdog ttk values are lower bounds, and one grid_v4 `killed=attacker` row is
false. "child smaller than the 1.2 GB LLM" → "smaller than the reclaimed LLM". Older docs'
"H5 confirmed" → dated notes that H5 is formally INCONCLUSIVE. Sweep `attacker_peak_rss_kb`
→ "memory requested".

**grid_v5 done (finished ~05:20) and folded in.** The 4 `oom_score_adj,many,off` cells re-run with
the fixed run.sh: 17 `no_kill` + 3 `watchdog` (ttk 192–313 s), 0 LLM deaths, **no early-ended
watch and no false `attacker` row**. The retraction's diagnosis is confirmed, and the 3 watchdog
rows show the polling loop stalling for over a minute. Verdicts unchanged (H1 S, H2 I, H3 I,
H4 S, H5 I). The VM is idle.

**Needs you**
1. `git push` (I never push).
2. ~~matplotlib not installed~~ — done: you installed it; the 5 PNGs are in `docs/figures/`
   (checked by eye: no clipped titles or hidden labels).
3. Decide on `vm.oom_dump_tasks=0` (system setting) if you re-run any many-hog × swap-off cell.
4. Optional: 2 extra Gate 1 repeats per mode (command under "Blocked / for you") to give H5 a
   usable test.
5. Fix the demo commands flagged in `docs/slides-outline.md` (three in
   `sohaibs-journal/demo-script.md` would fail or mislead on camera); record the demo.

**Deliverables now in `docs/`:** `report-draft.md` (full prose), `proposal-vs-delivered.md`,
`slides-outline.md` (12 slides + demo plan), `viva-prep.md` (20 Q),
`report-outline.md` (8-Q sheet), `make_figures.py` + `figures/*.csv`.

**Deadline:** Nov 26, 11:59 pm.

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
| 03:59 | `starving-rerun5` launched | — | decision 9: grid_v5 test of the run.sh fix (`--only oom_score_adj`, the old substring form); run.sh + rerun_cells.sh deployed by scp, sha256 = HEAD |
| ~04:05 | (ssh banner timeout) | — | thrash during a many/off cell, expected; next check OK |
| 04:08 | active | v5 2 | repeats 1–2: `no_kill` at the 120 s timeout |
| 04:37 / 04:53 / 05:04 | active | v5 9 / 13 / 15 | SSH timed out on most other checks (thrash mid-cell, expected) |
| ~05:20 | inactive (done) | v5 20 | 17 `no_kill` + 3 `watchdog`; copied to `results/grid_v5.csv` + `evidence-grid_v5/`; analysis regenerated with `--supersede results/grid_v4.csv --supersede results/grid_v5.csv` |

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

9. **Ran grid_v5** (the 4 `oom_score_adj,many,off` cells × 5) once Mode B was done, to test
   the diagnosis below with the fixed run.sh. New file only; Phase 2 authorisation.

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

### PR #44 review fixes (Session 2, 2026-11-24)
| # | finding | fix | effect on data |
| --- | --- | --- | --- |
| 1 | `killed=attacker` credited to the FIRST attacker kill, so kernel child-kills could hide an oomd scope kill | `parse_kills.killer_for()`: whole-cgroup (oomd) kill if any, else the LATEST attacker kill; victims still earliest. 3 tests | **none**: every many-hog `killed=attacker` row under earlyoom/oomd is already `killer=oomd` (grid_v3 24, Mode B 4); H2's topology counts are single-hog, where one kill empties the scope |
| 2 | Mode B `killed=both` follows from ANY LLM death (the unit stop takes the monitor) | `modeB-finding.md`, `viva-prep.md`, `run.sh` comment: the blinding claim rests on oomd's `Killed /system.slice/starving-llm.service` line + systemd's "systemd-oomd killed 3 process(es)" | claim unchanged, evidence named correctly |
| 3 | `steer_sweep.sh` resume deleted the temp CSV holding completed repeats | `fold_tmp`: recover leftover temp rows into OUT before counting; tested locally | none (the sweep finished in one go) |
| 4 | `make_figures.py` hard-coded grid_v4 + `results/gate1` | reads the inputs from `grid_v3-analysis.md`'s "Generated by … from:" line; writes `docs/figures/SOURCES.txt` | none (figure data unchanged) |
| 5 | oomd left stopped after a run died without its trap | `run.sh` restores oomd if it was active OR enabled | none |
| 6 | `rerun_cells.sh --only` substring match could select too many cells | whole-key glob, selection printed first, no match = abort | none (grid_v5 used the old form; it selected exactly the 4 intended cells) |

### grid_v5 result (Session 2)
- Diagnosis **confirmed**: `evidence-grid_v5/xref-output.md` flags no row; the 3 watchdog rows are
  within 6–8 s of the watchdog's age. Claims updated in `killer-attribution.md`, `report-draft.md`,
  `report-outline.md`, `viva-prep.md`, `proposal-vs-delivered.md`.
- Killer counts after superseding: kernel arm 51 / watchdog 1 / unknown 4; earlyoom arm 62 /
  kernel 7 / unknown 1; oomd arm kernel 99 / oomd 48 / watchdog 3 / unknown 17.
- Analyzer caveat now states the artifact is confined to the re-run cells; all 213
  `killed=attacker` rows elsewhere have a matching kill record.


### Review round 2 (2026-11-24) — Parts A and B done, pushed
- A: analysis command fixed in README + report (regenerating with it is byte-identical);
  `analysis-report.v2.md` banner (kept in place: `results/v1/` is the first generation);
  run_grid quota comment; run.sh timeout comment; viva Q21 (H3 falsifier).
- B: run.sh — LLM-cgroup `memory.events oom_kill` fallback to `killer=kernel`, live
  `stdbuf -oL dmesg --follow` capture to /var/tmp, `llm_unit_result`, sampled attacker peak +
  `attacker_requested_kb` (26-column header for new files only), fresh-only tok/s (stale
  samples skipped, NOT zeroed: zeroing would bias toward H5), `--child-mb` check, never-served
  LLM → valid=0. measure_tokens: same freshness rule + test. hog_single: array growth + latent
  overflow fix (built warning-free on the VM). monitor: WARN on rising edge (test: 7 → 1).
- Not yet exercised end-to-end: the run.sh changes need a VM run (item 13).

### Gate 1 extra repeats (item 12, 2026-11-24 ~06:26–06:42)
- 2 more repeats per mode, same scripts (VM copies byte-identical to the Nov 14 Gate 1 commit
  `89a51ba`) and parameters (swap off, overcommit 1, 3000 MB root hog, 30 s) →
  `results/gate1_extra/`. mmap 0.0, 0.0 tok/s (tokens in < half the samples: a stall);
  mlock 13.46, 11.79 (hog OOM-killed both times, as in all original mlock trials).
- **H5 INCONCLUSIVE → SUPPORTED**: 5 vs 5, complete separation, exact MWU p = 0.0079. The
  mlock-side-is-its-baseline caveat stays.
- Launch mistake, fixed: the first attempt ran as a systemd unit; the kernel OOM-killed the hog
  inside it and the unit's default `OOMPolicy=stop` ended the run (and its `swapon -a`), leaving
  swap OFF until I restored it. The mlock half was re-run with `-p OOMPolicy=continue`.

### grid_v6 (item 13, 2026-11-24 06:34–08:52) and the follow-up fix
- `*,none,many,off,*` × 5 with the round-2 harness (live dmesg capture, oom_kill counter,
  unit Result, sampled peak) → `results/grid_v6.csv` (26-column schema). **15/15 LLM deaths,
  all `kernel`, 0 unknown** (was 13–14/15 unknown). systemd's per-unit message agreed 15/15.
  Grid-wide unknowns 22 → 9 (all in `avoid` swap-off cells, not re-run). Verdicts unchanged.
- The oom_kill counter (6a) caught only 4/15 (polling race), so `17f02ec` adds systemd's
  race-free per-unit verdict to parse_kills, and takes ttk from the kill record's timestamp.
  Written after grid_v6 started, not deployed during it; **not yet exercised in a full run**.
- **Claim weakened:** LLM-death ttk is when the stalled loop noticed (recorded 15–219 s vs
  logged 2–19 s). The "mmap LLM dies late (13–129 s), deep in the flood" argument in
  killer-attribution is withdrawn; analysis caveat added; report Limitations updated.
- Side finding: a second watchdog-proof wedge (kernel/none/many/off repeat 4, scope lived
  5,039 s after the LLM died).

### grid_v7 + grid_v8 (2026-11-24 10:28–12:00)
- grid_v7: the 3 swap-off `avoid` cells (last 9 unknowns) with the round-3 harness. 14 LLM
  deaths, all `kernel`; `kill_ttk_s` first real use: 11.7–24.4 s, within 0–2.2 s of systemd's own
  timing (marker-based check, `evidence-grid_v7/xref-output.md`). **Grid-wide unknown: 0.**
- Bug found by the check-up: repeat 4 of oomd/avoid/both was a false `no_kill` (stale liveness
  after a stall in forking samplers). Fixed `b5269b6`; audited v5/v6/v7 against systemd (only
  that row); cell re-run as grid_v8 (5/5 LLM, kernel), superseding grid_v7's rows for it.
- **Claim weakened:** grid_v6's "kernel logged the kill 2–19 s in" used the watchdog log for the
  attack start, which grid_v7 shows can be ~20 s late → "roughly 2–40 s". The conclusion (recorded
  ttk far later than the kill in 10/15 rows) stands.
