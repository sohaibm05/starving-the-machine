# Gate 1 — Premise Verification: Findings & Plain-English Report

**Date:** 2026-11-14
**Author:** Track B (owner B)
**Status:** Gate 1 **PASSED** on all three criteria (3 repeats per mode).

This document records what Gate 1 tested, the result, the exact machine
configuration used, and plain-English explanations of the three mechanisms you
must be able to defend in the viva. Raw data is in `results/gate1/`.

---

## 1. What Gate 1 is actually testing

The whole project rests on one claim about how llama.cpp loads a model:

> llama.cpp **memory-maps** the weight file read-only. So the weights live in
> RAM as **clean, file-backed pages** — identical to the copy on disk. Under
> memory pressure the kernel is allowed to simply **drop** those pages (no need
> to write them anywhere, because disk already has them) and re-read them later.

Gate 1 asks: *when an unprivileged memory hog squeezes the machine, does the
kernel actually evict the LLM's weight pages, and what does that do to the LLM?*

Two load modes are compared:

- **mmap** (plain): weights are evictable clean pages.
- **mmap + mlock**: weights are **pinned** in RAM and cannot be evicted.

---

## 2. The result (medians across 3 repeats)

| Metric | **mmap** | **mlock** | What it shows |
|---|---|---|---|
| Median tokens/sec | **0.54** | **15.16** | mmap nearly stops under pressure; mlock's number is the *post-OOM-kill recovery* (see note) |
| Min tokens/sec | 0.0 | 10.49 | mmap fully stalls; mlock r3 also briefly hit 0.0, so this is a median of per-run minimums |
| Weight pages evicted (RssFile shrink) | **795,372 kB ≈ 777 MiB (~73%)** | ~6 MB | mmap's weights get reclaimed; mlock's stay pinned |
| oom_score drop | **132** (867→735) | 1 | reclaim **lowers** mmap's badness (NB: oom_score runs 0..1333, not a %) |
| cgroup pgscan (reclaim activity) | **2,211,573** | 6,891 | mmap drives huge reclaim; mlock almost none |
| VmLck (weights pinned) | 0 | **1.03 GB** | mlock integrity check passes (≥80% of model) |
| PSI memory pressure (some, avg10) | **27%** | 0% | mmap stalls on memory; mlock's 0% is the **LLM cgroup's** figure — the *system* still hit OOM |

> **Important:** mlock's 15.16 tok/s is **not** "mlock handling pressure." The
> journal shows the **hog was OOM-killed in every mlock trial**, so that number
> is the LLM's speed *after* the attacker died. The real mlock result is: pinned
> weights can't be reclaimed → pressure resolves via an OOM kill, not graceful
> slowdown. See §4.3.

**Verdict (reclaim mechanism):** clean-page reclaim ✅ PASS · mlock pin ✅ PASS ·
throughput degradation ✅ PASS. These confirm the **mechanism**; the kill-rate
hypotheses (H1–H4) are Gate 2, not Gate 1.

### The single most important observation
A direct before/during snapshot of one mmap run:

| | Before hog | During 3000 MB hog |
|---|---|---|
| RssFile (weights resident) | 1,095 MB | 700 MB |
| oom_score | 868 | 778 |
| tokens/sec | 13.45 | 0.00 |

The kernel evicted ~395 MB of **hot, in-use** weight pages to feed the hog, and
the LLM's badness score *fell* while it did.

> **Scope note (be precise in the viva):** in Gate 1 the hog ran as **root**, in
> the SSH session's scope — not as an unprivileged user in `user.slice`. That is
> fine for a *reclaim* test (pressure is pressure), but Gate 1 does **not** yet
> demonstrate the cross-user, unprivileged attack. That is Gate 2's job, using
> the real attacker user. So read this section as "the mechanism works," not "an
> unprivileged attacker did it."

---

## 3. The exact configuration used (controls)

| Control | Value | Why it matters |
|---|---|---|
| VM | VirtualBox, Ubuntu 26.04.1 LTS, kernel 7.0.0-43 | Real VM (not WSL): systemd + cgroup v2 + PSI all present |
| RAM | 3910 MB, fixed (no ballooning) | Small enough that pressure is cheap to reach |
| vCPUs | 4 | CPU-only inference, AVX2/FMA available (~16 tok/s baseline) |
| Model | Qwen2.5-1.5B-Instruct Q4_K_M, 1.04 GB | ~27% of RAM — not trivially the fattest process |
| **swap** | **OFF** for the premise test | **Critical** — see §4.1 |
| vm.overcommit_memory | **1** (fixed control) | Kept at 1 and recorded, but **not required** — see §4.2 |
| **Single-hog size** | **3000 MB** | The variable that actually mattered; tuned to this VM's RAM |
| Pressure duration | 30 s, 3 repeats | Sustained long enough for PSI/reclaim to register |

Swap on/off is a **variable** in the main grid, so the VM has been returned to
swap-ON as its default; the premise specifically needs swap OFF. overcommit=1 is
persisted in `/etc/sysctl.d/99-starving.conf`.

---

## 4. The three things you must be able to explain in the viva

### 4.1 Why swap had to be OFF (the "escape valve")
The hog allocates anonymous (private) memory. If swap is ON, the kernel can
relieve pressure by writing the **hog's own pages** out to swap, so it never
needs to touch the LLM's weights. With swap OFF, anonymous pages have nowhere to
go, so the only pages the kernel can reclaim are **clean file-backed** ones — and
the LLM's weights are exactly that. This is why swap "changes feasibility," as
the DIMVA paper noted. (In the full grid, swap-on is the harder, more realistic
case and is tested separately.)

### 4.2 Overcommit — a fixed control, NOT a requirement
We keep `vm.overcommit_memory = 1` as a fixed, recorded control. But — correcting
an earlier claim — it is **not** required for the premise. The hog allocates
memory **1 MiB at a time**, and heuristic mode (`0`) only refuses a *single*
request larger than RAM+swap (`mm/util.c:__vm_enough_memory`); it never refuses a
stream of small ones. Verified directly: with `overcommit_memory = 0`, swap off,
hog 3000 MB, the premise still fires (RssFile −864 MB, oom_score −143, pgscan
3.1 M, PSI 33%). The variable that actually mattered in the earlier failed
attempts was **hog size** (2560 → 3000 MB), not overcommit. Do **not** tell Track
A that `hog_single` needs overcommit=1 while `hog_many` doesn't.

### 4.3 The mlock "trap" — and what actually happened under pressure
This is the counter-intuitive core of the project:

- **mmap:** under pressure the LLM's weights get evicted → its resident set
  shrinks → its **oom_score drops** (867→735 here). The kernel OOM killer and
  earlyoom both pick the **highest** oom_score, so a shrinking LLM becomes a
  *harder* target for them. Reclaim **protects** the LLM from score-based killers
  — but wrecks its latency (0.54 tok/s). No process was OOM-killed under mmap;
  reclaim alone relieved the pressure.
- **mlock:** weights are pinned and **cannot be reclaimed**. So the kernel can't
  make room by evicting them — and under our 3000 MB hog on a 3910 MB VM, the
  only way out was an **OOM kill**. The journal confirms the **hog itself was
  OOM-killed in every mlock trial** (`python3`, ~2.4 GB anon-rss, at 15:25:56 /
  15:26:31 / 15:27:05). The LLM's steady ~15 tok/s and 0% PSI are therefore
  **not** "mlock shrugging off pressure" — they're the readings *after* the
  attacker died and pressure vanished. The 0% PSI is the **LLM cgroup's** figure
  (its pinned pages never stall it); system-wide PSI was high enough to trigger
  the OOM killer. The frozen sampler (14 s in r3, ~6.8 s in r2) is the stall
  during the OOM event.

**Why this is a *better* finding:** pinning doesn't make pressure disappear — it
changes the *resolution* from graceful reclaim (mmap) to an outright OOM kill
(mlock). Here the hog had the higher badness so it died; but with the real OOM
managers armed and the attacker protected (Gate 2), that same unreclaimable
pressure is what can force the LLM or monitor to be the victim instead. This
bears directly on H1 and H3.

The flip side (to be shown later with systemd-oomd): mlock **cuts the LLM
cgroup's pgscan** — mmap produced 2.2 M pgscan vs mlock's 6,891 — and oomd kills
the cgroup with the **most** pgscan, so mlock should *help* under oomd. No single
setting wins everywhere; that is hypothesis H4.

---

## 5. How this maps to the hypotheses

- **H1** (a hog can make a manager kill the LLM): not tested yet — here no OOM
  *manager* was armed; under mmap the LLM survived by shrinking, and under mlock
  the kernel killed the *hog*. H1 is Gate 2, with the managers armed and the
  attacker protected.
- **H3** (mlock inverts across managers): **mechanism consistent, not confirmed.**
  Gate 1 measured the *signals* (mlock keeps oom_score high and pgscan low), which
  point the right way. But H3's falsifier is about **kill rates under each
  manager**, which Gate 1 did not measure. Don't mark H3 done until the grid runs.
- **H5** (reclaim lowers tokens/sec vs mlock): **strongly confirmed** — 0.54 tok/s
  (mmap under pressure) vs the mlock **baseline** of ~16.5 tok/s, ~30× slower.
  (H5 compares against the mlock baseline, which is correct, since mlock *under*
  pressure here just reflects the post-OOM-kill recovery.) ✅

---

## 6. What went wrong during bring-up (and the fixes)

Two real bugs were found and fixed; both are committed.

1. **Service produced 0 tokens/sec.** A manual `sudo run_llm.sh` had left a
   **root-owned `api.key`** in `/run/starving-llm`; the unit had
   `RuntimeDirectoryPreserve=yes`, so the service (running as `llm-svc`) couldn't
   overwrite it and crashed. **Fix:** `RuntimeDirectoryPreserve=no` in both unit
   files, so the runtime dir is recreated clean on every start. **Lesson:** always
   drive the LLM via `systemctl`, never mix in `sudo run_llm.sh`.
2. **No memory pressure.** The hog was sized 2560 MB — only enough to clear cold
   page cache, never the LLM's hot weight pages. **Fix:** default hog raised to
   3000 MB (the measured threshold on this VM).

---

## 7. How to reproduce

```bash
# On the VM, from /opt/starving-the-machine
sudo sysctl vm.overcommit_memory=1      # persisted in /etc/sysctl.d/99-starving.conf
sudo swapoff -a                         # premise needs swap off
sudo systemctl stop  starving-llm.service starving-llm-mlock.service
sudo rm -rf /run/starving-llm
sudo ./llm/gate1_premise.sh --hog-mb 3000 --duration 30 --repeats 3
# ... then restore the grid default:
sudo swapon -a
```

Outputs land in `results/gate1/` (`summary_*.json`, `timeseries_*.csv`,
`gate1_verdict.md`).
