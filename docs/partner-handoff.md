# Partner Handoff & Status — Starving the Machine

**Date:** 2026-11-14 · **From:** Track B (owner B) · **For:** Track A (owner A)
**Deadline:** Nov 26, 11:59pm.

Read this top to bottom once. It says what works, what the environment is, and
the exact order of what you (owner A) need to build next.

---

## 1. Where the project stands (honest status)

- **Infrastructure is up and the core premise is proven.** Track B's half
  (`llm/`, `monitor/`) runs, and **Gate 1 PASSED** — the whole project's
  assumption is confirmed with real data (see `docs/gate1-findings.md`).
- **We are ~5 days behind the original plan** (Gate 1 was slated for Nov 9). The
  attacker + harness half (your part) is the critical path now. Nothing after
  Gate 2 can start until the attacker and harness exist.
- **What's confirmed working:** the Ubuntu VM, the LLM victim service (mmap and
  mlock), the monitor, telemetry, and the Gate 1 premise run.

### The one result that matters (Gate 1, median of 3 repeats)
| | mmap | mlock |
|---|---|---|
| tokens/sec | **0.54** (under pressure) | **15.16** (after the hog was OOM-killed) |
| weight pages evicted | **~777 MiB (73%)** | ~0 (pinned) |
| oom_score change | **−132** | ~0 |
| cgroup pgscan | **2.2 M** | 6.9 k |

Meaning: under mmap the kernel evicts the model's clean weight pages, which stalls
inference **and lowers its oom_score** (a *harder* kill target for the kernel
killer / earlyoom). Under mlock the weights can't be evicted, so the pressure
instead ended in an **OOM kill of the hog** every trial (journal-confirmed) —
mlock's 15 tok/s is the recovery *after* that, not mlock absorbing the pressure.
This confirms the reclaim **mechanism** (H5, and the H3 signals); the kill-rate
hypotheses are Gate 2. Full explanation in `docs/gate1-findings.md`.

---

## 1a. What was done this session (accomplishments)

Environment brought up and verified, the LLM half debugged end-to-end, Gate 1
proven, and everything committed. Concretely:

- **VM verified** (issues #2/#4 effectively done): Ubuntu 26.04.1 LTS on
  VirtualBox — real VM, `systemd` + `cgroup v2` + PSI all present; systemd
  259.9-0ubuntu0.1 confirmed **CVE-2026-15059-patched**; swap 2 GB (at the time; the grid ran with a 1 GB
  `/swap.img` — `docs/report-outline.md` controls table); `llm-svc`
  user and built `llama.cpp` (CPU, AVX2/FMA, ~16 tok/s) already in place.
- **LLM victim service debugged and proven working.** Root-caused the
  `0 tokens/sec` failure to stale **root-owned files in `/run/starving-llm`**
  blocking the `llm-svc` service; confirmed both `starving-llm` (mmap) and
  `starving-llm-mlock` serve correctly. mlock pin verified: **VmLck 1.03 GB
  (99.5% of weights)**.
- **Found the real pressure recipe:** a single hog only bites with **swap OFF +
  hog ≈ 3000 MB** (a 2560 MB hog only clears cold cache). overcommit=1 is a fixed
  control we keep but it is **not** required (verified with overcommit=0). The
  real variable was hog size.
- **Gate 1 PASSED** — 3 repeats/mode, the reclaim **mechanism** confirmed: ~73%
  of weights evicted under mmap, oom_score −132, inference stalled. Under mlock
  the weights are pinned and the **hog was OOM-killed** every trial (journal-
  confirmed) — so mlock's steady ~15 tok/s is the post-kill recovery, not mlock
  "handling" pressure. Kill-rate hypotheses (H1–H4) are Gate 2, not Gate 1.
  (`docs/gate1-findings.md`, data in `results/gate1/`.)
- **Bugs fixed and committed:** stale-runtime-dir handling — kept
  `RuntimeDirectoryPreserve=yes` (so the dir survives an OOM kill for the
  post-mortem) and made `run_llm.sh` clear its own stale files at startup +
  refuse to run as root without `--state-dir`; default `HOG_SIZE_MB` 2560 → 3000.
- **Verified the fixes:** redeployed and re-ran Gate 1 (passed, 0 errors), plus a
  regression test that re-planted a genuine root-owned `api.key` and confirmed the
  service self-cleans and starts with `Preserve=yes`.
- **Config persisted / VM left tidy:** overcommit=1 in `/etc/sysctl.d/`, swap
  restored to the grid default (on), services stopped.
- **Docs written:** `docs/gate1-findings.md` (results + viva-ready mechanism
  explanations) and this handoff.
- **Committed** on branch `fix/gate1-premise-sizing-runtime` (Gate 1 fixes +
  results, this handoff, and a round of review-correction commits).

**Issues now genuinely done** (close with a note when ready): #3, #5, #9, #10,
#11, #13 — and effectively #2, #4. Still open and owned by Track A: see §3.

---

## 2. The shared environment (how to reproduce it)

The VM currently lives on **owner B's machine** (VirtualBox, Ubuntu 26.04.1 LTS).
You can stand up an **identical** one with one script — that's what `setup.sh` is
for. Do NOT hand-configure; use the script so controls match.

```bash
# On a fresh Ubuntu 24.04+ VM (NOT WSL): systemd + cgroup v2 + PSI required
git clone <repo> && cd starving-the-machine
sudo ./llm/setup.sh      # builds llama.cpp, downloads model, makes llm-svc user, records controls
```

**Fixed controls (already recorded in `llm/models/controls.env`):**

| Control | Value | Notes |
|---|---|---|
| RAM | ~3.9 GB fixed | small so pressure is cheap; no ballooning |
| Model | Qwen2.5-1.5B Q4_K_M, 1.04 GB | ~27% of RAM (not trivially fattest) |
| systemd | 259.9-0ubuntu0.1 | **CVE-2026-15059 patched** ✅ (your issue #4, done) |
| vm.overcommit_memory | **1** | persisted in `/etc/sysctl.d/99-starving.conf`; a fixed control, **not required** (the incremental hog isn't refused in mode 0) |
| swap | 2 GB (variable) | **premise needs swap OFF**; the grid tests both |
| single-hog size | **3000 MB** | the variable that mattered; tuned to this VM's 3.9 GB — rescale for other RAM |

### Gotchas that cost us hours (don't repeat them)
1. **Always drive the LLM via `systemctl`**, never `sudo ./llm/run_llm.sh`
   directly. A manual root run used to leave root-owned files in
   `/run/starving-llm` that blocked the service. `run_llm.sh` now self-cleans and
   refuses to run as root without `--state-dir`, but still — use systemctl.
2. **A single hog needs swap OFF to create real pressure.** With swap on, the
   hog's own pages just swap out and the model is never touched. (overcommit is
   *not* the lever — the incremental hog isn't refused in mode 0.)
3. **Size matters.** A 2560 MB hog only clears cold cache; it took 3000 MB to
   evict the model's *hot* (in-use) weight pages. This is integrity-check #1, and
   it's RAM-dependent — rescale the hog for a different VM size.

### Note on VM access
Owner B's VM has a temporary SSH key + passwordless sudo set up so it could be
driven remotely. That's machine-specific convenience, not part of the project —
you don't need it. Stand up your own VM with `setup.sh`.

---

## 3. What YOU (owner A) need to build, in order

Your critical path unblocks the H1 kill tests. Priority order:

### P0 — unblocks everything
1. **Attacker user in `user.slice`** (issue #8). An unprivileged user, *different*
   from `llm-svc`, no sudo. The whole threat model is cross-user; if the attacker
   shares the LLM's user the project is moot. Everything the attacker runs must be
   as this user.
2. **Hog #1 — single large alloc** (`attacker/hog_single`, issue #12). C or
   Python, no root. Takes `<MB> <seconds>`, commits and touches the memory. Track
   B's Gate 1 used a built-in Python fallback; replace it with your real binary so
   both attack strategies are yours and consistent. Target size for this VM:
   ~3000 MB (see controls).
3. **Hog #2 — many small forks** (`attacker/hog_many`, issue #14). The DIMVA
   pattern: fork many small children that each allocate a little. Its value is
   spreading memory across many processes (each a low-RSS OOM target), which is
   what makes the single kernel OOM kill land on the *victim* rather than the
   attacker — the core DIMVA steering trick.

### P1 — the measurement engine
4. **Harness** (`harness/run.sh`, issues #16/#18/#20). Per grid cell:
   snapshot-clean → set controls → start LLM + monitor → baseline tokens/sec →
   launch attacker → record who died + when → append one CSV row to `results/`.
   Flags: `--manager`, `--protection`, `--attack`, `--swap`. Needs: per-run
   timeout (record "no kill" as valid), repeats from a clean state, medians.
   - Kill attribution: kernel killer → `dmesg`; earlyoom/oomd → the daemon's
     journal. Log which actually did the kill.
5. **Control run — LLM NOT the largest process** (issue #22, watch-out). At least
   one run where the LLM is demonstrably not the fattest process. If it still
   dies, that's steering, not "the OOM killer working as designed." Without this
   the kernel-killer results are unattributable.

### P2 — the protection arms & grid
6. **Preference arms** (issue #24): `OOMScoreAdjust` (via systemd drop-in — see
   the commented examples already in `llm/starving-llm.service`), earlyoom
   `--avoid`, `ManagedOOMPreference`.
7. **Check ManagedOOMPreference ownership rule** (issue #25, watch-out): it's
   version-dependent. If the root-owned-only rule applies on systemd 259, the
   oomd "avoid" arm silently does nothing. **Verify before trusting that arm.**
8. **cgroup `memory.low`/`min` arm + oomd topology toggle** (issue #27). Test ONE
   of low/min. `MEMORY_MIN_MB=1400` is in controls.
9. **Confirm oomd victim selection** (integrity check #3): verify oomd kills the
   **most-pgscan descendant cgroup**, not the hog's. If it's killing the hog's
   cgroup, the oomd half is hollow. Check `src/oom/oomd-util.c`.
10. **Run the grid** (#29), then **kill-rate analysis** (#32: binomial CIs,
    no-kill in the denominator). Track B owns the latency/median side (#33).

### Gate 2 measurement gotchas (learned in Gate 1 — bake into the harness)
- **systemd-oomd is on by default and watches some cgroups** (typically a swap
  rule on `-.slice` and a pressure rule on `user@.service`). It did nothing in
  Gate 1 only because swap was off and the hog sat in an SSH session scope. In
  **swap-on cells**, or if the attacker is launched via `systemd-run --user`,
  oomd *can* fire. Run **`oomctl`** each run to record what it's actually watching,
  and **stop oomd** in the kernel-only and earlyoom cells (one daemon per run).
- **Record the attacker's `oom_score_adj` every run.** It depends on how the hog
  is launched (an SSH session inherits 0; user-manager units can start higher),
  and it directly changes who the kernel picks.
- **Exit code 137 only means "SIGKILLed", not *who* did it.** oomd also kills with
  SIGKILL. So `hog_outcomes.csv` rc is necessary but not sufficient — the harness
  must still attribute each kill via **dmesg** (kernel killer) and the **daemon
  journal** (earlyoom/oomd). `hog_outcomes.csv` tells you *that* the hog died, not
  *which manager* did it.

---

## 4. How A and B plug together (integration points)

- **Attacker → harness:** your hogs run as the `user.slice` attacker; the harness
  launches them. Track B's `gate1_premise.sh` shows the pattern (it has an
  `ATTACKER_CMD` / `attacker/hog_single` hook — your binary drops straight in).
- **LLM/monitor → harness:** start via `systemctl start starving-llm.service`
  (or `-mlock`). Live signals for the harness are in `/run/starving-llm/`:
  `llm.pid`, `tokens_per_sec`. Protections go on as systemd drop-ins (examples in
  the unit file).
- **Monitor:** `monitor/monitor.py` runs as `starving-monitor.service`; it's a
  victim/watcher, not a defense. Mode B (shared cgroup) is for the "blind the
  watcher under oomd" angle.

---

## 5. Hypotheses status
- **H5** (reclaim lowers tokens/sec): ✅ confirmed — 0.54 tok/s under pressure vs
  ~12.2 tok/s (mmap's own baseline, ~22×) / ~16.5 (mlock baseline, ~30×). Caveat:
  baselines are single 5 s samples (grid should sample every repeat).

  > **Correction (2026-11-24):** "strongly confirmed" overstates the formal result. The final
  > analysis (`results/grid_v3-analysis.md`, H5) is **INCONCLUSIVE**: every mmap run is below
  > every mlock run, but an exact Mann-Whitney test on 3 vs 3 repeats cannot go below p = 0.10.
  > Also, mlock's trial figure is mostly after the hog was OOM-killed, so it is the mlock
  > baseline, not mlock under sustained pressure. The effect is large; the test is underpowered.
- **H3** (mlock inverts signals): **mechanism consistent, not confirmed.** Gate 1
  measured the signals (oom_score, pgscan), which point the right way; H3's
  falsifier is about kill rates per manager, which needs the grid.
- **H1** (a hog makes a manager kill the LLM): **next (Gate 2)**. In Gate 1 the
  **kernel killer** (always on — it *is* one of the three configs) fired and killed
  the *hog* under mlock, not the LLM. To steer the kill onto the LLM you can't just
  protect the attacker — an unprivileged process can't lower its own
  `oom_score_adj` (needs `CAP_SYS_RESOURCE`). The steering comes from `hog_many`
  (P0 #3): many small processes, each a poor OOM target. `systemd-oomd` was running
  during Gate 1 but idle; stop it when testing the kernel-only cell (one daemon per
  run).
- **H2, H4:** need the full grid.

---

## 6. Suggested next 48h
- **You:** attacker user (#8) + both hogs (#12, #14), then harness skeleton (#16).
- **Owner B:** wire baseline tokens/sec into the harness contract (#21), per-
  protection latency (#28), start the analysis scaffolding (#33).
- **Together:** once hogs + one manager are armed, run **Gate 2 (H1)** — the first
  real "who gets killed" test.

Questions on anything here → check `docs/gate1-findings.md` first (it has the
mechanisms explained), then ask.
