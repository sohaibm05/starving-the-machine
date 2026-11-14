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
| Median tokens/sec | **0.54** | **15.16** | mmap nearly stops under pressure; mlock stays fast |
| Min tokens/sec | 0.0 | 10.49 | mmap fully stalls at times |
| Weight pages evicted (RssFile shrink) | **795 MB (~73%)** | 6 MB | mmap's weights get reclaimed; mlock's stay put |
| oom_score drop | **132** (867→735) | 1 | reclaim **lowers** mmap's OOM badness |
| cgroup pgscan (reclaim activity) | **2,211,573** | 6,891 | mmap drives huge reclaim; mlock almost none |
| VmLck (weights pinned) | 0 | **1.03 GB** | mlock integrity check passes (≥80% of model) |
| PSI memory pressure (some, avg10) | **27%** | 0% | mmap genuinely stalls on memory; mlock doesn't feel it |

**Verdict:** clean-page reclaim ✅ PASS · mlock pin ✅ PASS · throughput
degradation ✅ PASS.

### The single most important observation
A direct before/during snapshot of one mmap run:

| | Before hog | During 3000 MB hog |
|---|---|---|
| RssFile (weights resident) | 1,095 MB | 700 MB |
| oom_score | 868 | 778 |
| tokens/sec | 13.45 | 0.00 |

The kernel evicted ~395 MB of **hot, in-use** weight pages to feed a hog owned
by a different user, and the LLM's badness score *fell* while it did.

---

## 3. The exact configuration used (controls)

| Control | Value | Why it matters |
|---|---|---|
| VM | VirtualBox, Ubuntu 26.04.1 LTS, kernel 7.0.0-43 | Real VM (not WSL): systemd + cgroup v2 + PSI all present |
| RAM | 3910 MB, fixed (no ballooning) | Small enough that pressure is cheap to reach |
| vCPUs | 4 | CPU-only inference, AVX2/FMA available (~16 tok/s baseline) |
| Model | Qwen2.5-1.5B-Instruct Q4_K_M, 1.04 GB | ~27% of RAM — not trivially the fattest process |
| **swap** | **OFF** for the premise test | **Critical** — see §4.1 |
| **vm.overcommit_memory** | **1** (always overcommit) | **Critical** — see §4.2 |
| Single-hog size | **3000 MB** | Measured size that evicts hot weight pages without OOM |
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

### 4.2 Why overcommit had to be = 1
With `vm.overcommit_memory = 0` (the default "heuristic" mode), the kernel
**refuses** a large allocation up front if it looks like it won't fit — and our
hog politely gives up when refused (`except MemoryError`). So the machine never
actually enters pressure; the attack fizzles before it starts. Setting
`overcommit_memory = 1` makes the kernel **grant** the allocation; the hog then
touches every page, and real reclaim/eviction follows. This is the documented
control CLAUDE.md told us to fix up front.

### 4.3 The mlock "trap" — why pinning can make the LLM *easier* to kill
This is the counter-intuitive core of the project:

- **mmap:** under pressure the LLM's weights get evicted → its resident set
  shrinks → its **oom_score drops** (867→735 here). The kernel OOM killer and
  earlyoom both pick the **highest** oom_score, so a shrinking LLM becomes a
  *harder* target for them. Reclaim **protects** the LLM from score-based killers
  — but wrecks its latency (0.54 tok/s).
- **mlock:** weights are pinned, so the resident set stays large and the
  **oom_score stays high** (≈867). Fast inference (15 tok/s), but it stays a fat,
  attractive target for score-based killers.

So mlock **inverts** the trade-off: great for latency, worse for OOM-survival
under the kernel killer and earlyoom. The flip side (to be shown later with
systemd-oomd) is that mlock **cuts the LLM cgroup's pgscan** — mmap here produced
2.2 million pgscan vs mlock's 6,891 — and oomd kills the cgroup with the **most**
pgscan, so mlock should *help* under oomd. No single setting wins everywhere;
that is hypothesis H4.

---

## 5. How this maps to the hypotheses

- **H1** (a hog can make a manager kill the LLM): not yet — here the LLM
  *survived* by shrinking. H1 is tested next, with the actual OOM managers armed.
- **H3** (mlock inverts across managers): the two halves of the inversion are now
  measured — mlock keeps oom_score high (worse for kernel/earlyoom) and pgscan
  low (better for oomd). ✅ direction confirmed on the signals.
- **H5** (reclaim lowers tokens/sec vs mlock): **strongly confirmed** —
  0.54 vs 15.16 tok/s, ~28× slower. ✅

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
