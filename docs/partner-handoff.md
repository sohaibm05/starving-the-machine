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
| tokens/sec under pressure | **0.54** | **15.16** |
| weight pages evicted | **795 MB (73%)** | ~0 |
| oom_score change | **−132** | ~0 |
| cgroup pgscan | **2.2 M** | 6.9 k |

Meaning: under memory pressure the kernel evicts the mmap'd model's clean weight
pages. That stalls inference **and lowers its oom_score** (so it's a *harder*
kill target for the kernel killer / earlyoom). mlock prevents both. This is the
H3/H5 story. Full explanation in `docs/gate1-findings.md`.

---

## 1a. What was done this session (accomplishments)

Environment brought up and verified, the LLM half debugged end-to-end, Gate 1
proven, and everything committed. Concretely:

- **VM verified** (issues #2/#4 effectively done): Ubuntu 26.04.1 LTS on
  VirtualBox — real VM, `systemd` + `cgroup v2` + PSI all present; systemd
  259.9-0ubuntu0.1 confirmed **CVE-2026-15059-patched**; swap 2 GB; `llm-svc`
  user and built `llama.cpp` (CPU, AVX2/FMA, ~16 tok/s) already in place.
- **LLM victim service debugged and proven working.** Root-caused the
  `0 tokens/sec` failure to stale **root-owned files in `/run/starving-llm`**
  blocking the `llm-svc` service; confirmed both `starving-llm` (mmap) and
  `starving-llm-mlock` serve correctly. mlock pin verified: **VmLck 1.03 GB
  (99.5% of weights)**.
- **Found the real pressure recipe:** a single hog only bites with **swap OFF +
  `vm.overcommit_memory=1` + hog ≈ 3000 MB** (smaller hogs/other settings leave
  the model untouched). Documented why (swap escape valve; overcommit refusal).
- **Gate 1 PASSED** — 3 repeats/mode, all three criteria. Premise confirmed:
  ~73% of weights evicted under mmap, oom_score −132, inference stalled; mlock
  pinned and fast. (`docs/gate1-findings.md`, data in `results/gate1/`.)
- **Two bugs fixed and committed:** `RuntimeDirectoryPreserve=no` in both unit
  files (self-clean the runtime dir); default `HOG_SIZE_MB` 2560 → 3000.
- **Verified the fixes:** redeployed the fixed units and re-ran Gate 1 (passed,
  0 errors), plus a regression test that re-planted the original root-owned-file
  bug and confirmed the service now self-cleans and starts.
- **Config persisted / VM left tidy:** overcommit=1 in `/etc/sysctl.d/`, swap
  restored to the grid default (on), services stopped.
- **Docs written:** `docs/gate1-findings.md` (results + viva-ready mechanism
  explanations) and this handoff.
- **Committed** on branch `fix/gate1-premise-sizing-runtime` (2 commits: the
  Gate 1 fixes + results, and this doc). **Not yet pushed.**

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
| vm.overcommit_memory | **1** | persisted in `/etc/sysctl.d/99-starving.conf`; **required** or a single big hog gets refused and fizzles |
| swap | 2 GB (variable) | **premise needs swap OFF**; the grid tests both |
| single-hog size | **3000 MB** | measured: evicts hot weight pages w/o OOM on this VM |

### Gotchas that cost us hours (don't repeat them)
1. **Always drive the LLM via `systemctl`**, never `sudo ./llm/run_llm.sh`
   directly. A manual root run leaves root-owned files in `/run/starving-llm`
   that block the service. (Fixed now with `RuntimeDirectoryPreserve=no`, but
   still — use systemctl.)
2. **A single hog needs swap OFF + overcommit=1 to create real pressure.** With
   swap on, the hog's own pages just swap out and the model is never touched.
3. **Size matters.** A 2560 MB hog only clears cold cache; it took 3000 MB to
   evict the model's *hot* (in-use) weight pages. This is integrity-check #1.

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
   pattern: fork many small children that each allocate a little. This is the
   strategy that works *even with overcommit=0*, so it matters for the grid.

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
- **H5** (reclaim lowers tokens/sec): ✅ confirmed (0.54 vs 15.16).
- **H3** (mlock inverts signals): ✅ direction confirmed (oom_score + pgscan).
- **H1** (a hog makes a manager kill the LLM): **next** — needs your hogs + the
  managers armed. This is Gate 2.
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
