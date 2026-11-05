# Two-Week Task Plan — Starving the Machine

A day-by-day checklist for two people, built from `docs/proposal.pdf` and `CLAUDE.md`.
Work is split into two tracks so you and your partner can progress in parallel.

- **Build window:** Thu Nov 5 → Wed Nov 18 (2 weeks)
- **Final stretch (write-up, demo, viva):** Nov 19 → Nov 26
- **Hard deadline:** Nov 26, 2026, 11:59 PM

The deadline gives ~1 week of buffer *after* the build window — that's deliberate.
Keep the daily load small; don't pull the write-up forward into a crunch.

## Roles

| Track | Owner | Covers |
| --- | --- | --- |
| **A** | **You** | attacker (the two hogs) + harness (runner, snapshot/restore, kill-log parsing, results) |
| **B** | **Partner** | LLM (llama.cpp, mmap / mmap+mlock) + monitor + all measurement (tokens/sec) |

Swap the labels if you'd rather own the other half — the split is what matters, not who's A/B.
Both of you review every **gate** together before moving on.

## Legend

- 👤 **You** (Track A)
- 🤝 **Partner** (Track B)
- ⭐ **Both** / gate checkpoint
- ⚠️ **Integrity check** — easy to skip, fatal to the result if skipped. Do not skip these.

---

## Week 1 — Foundation & first kill (Nov 5–11)

### Thu Nov 5 (today)
- [ ] ⭐ **Both — Pin the sizing ratio.** Choose VM RAM, model size, and hog footprint so the LLM is **not** trivially the fattest process. ⚠️ This single decision determines whether any later kill is attributable to *steering* vs. "the OOM killer just did its job."
- [ ] 👤 Create the Ubuntu VM: systemd + cgroup v2 + PSI. Disable ballooning / dynamic memory, fix the vCPU count, give it 4–6 GB RAM.
- [ ] 🤝 Choose the model (1–3B, Q4 GGUF) and download it. Record the exact file + quantization for the controls table.

### Fri Nov 6
- [ ] 👤 `apt upgrade`; record the kernel and **systemd package versions**. ⚠️ Confirm **CVE-2026-15059** (oomd varlink kill) is patched — an unpatched oomd silently contaminates every oomd result.
- [ ] 🤝 Build llama.cpp; get the model generating text on CPU. Install `earlyoom` and `systemd-oomd`.

### Sat Nov 7 *(light)*
- [ ] 👤 Get a clean **snapshot + restore** working end-to-end. Note the cheaper per-repeat path too: drop caches + restart services in a fresh cgroup instead of a full VM restore.

### Sun Nov 8 *(light)*
- [ ] 🤝 Read the **DIMVA 2025 paper** ("Linux Hurt Itself in Its Confusion") and write ~half a page of notes. ⚠️ The project is framed as building on it — you need this before the viva. (You should skim it this week too.)

### Mon Nov 9
- [ ] 👤 Configure the **oomd cgroup topology** (which slices oomd monitors) and place the attacker as an unprivileged user in `user.slice`.
- [ ] 🤝 Place the LLM + monitor as the **service user in `system.slice`**. Fix and record `vm.overcommit_memory` / ratio and swap (on/off).
- [ ] 🤝 **Premise measurement:** under a simple hog, measure the LLM's resident-set shrink *and* tokens/sec drop. Read the badness score in `mm/oom_kill.c` to connect it.
- [ ] ⭐ **GATE 1 — Premise holds?** Does the kernel reclaim the LLM's clean pages, moving its OOM score and slowing inference? Decide *mmap-protects vs. mmap-exposes* per manager. **If it fails:** write down the systemd-oomd PSI-path pivot and lean the study there.

### Tue Nov 10
- [ ] 👤 Build **hog #1** — one large allocation that touches its pages. Unprivileged, no root, no capabilities.
- [ ] 🤝 Build the **rule-based monitor** — a watcher that reads the model's process stats. It's a *victim*, not a defense.

### Wed Nov 11
- [ ] 👤 Build **hog #2** — a launcher that forks many small children each holding memory (the DIMVA pattern).
- [ ] 🤝 Reproduce a successful LLM kill under the **kernel OOM killer**. Save the `dmesg` evidence.

---

## Week 2 — Harness, grid & results (Nov 12–18)

### Thu Nov 12
- [ ] 👤 Start the **harness**: snapshot → set controls → start LLM+monitor → launch attacker (one cell, end to end).
- [ ] 🤝 Reproduce the kill under **earlyoom**.

### Fri Nov 13
- [ ] 👤 Harness: parse the **kill log** (dmesg for the kernel killer; the daemon journal for earlyoom/oomd) into one CSV row — who died + timestamp.
- [ ] 🤝 Reproduce under **systemd-oomd** (needs PSI, opt-in `ManagedOOM*`, swap). ⚠️ Confirm oomd kills the **most-pgscan descendant cgroup**, not the hog's (check `src/oom/oomd-util.c`). Catch this now — if oomd is killing the hog's cgroup, the whole oomd half is hollow.

### Sat Nov 14 *(light)*
- [ ] 👤 Harness: **repeats from a clean snapshot** + report medians. Add a per-run **timeout** and record "no kill" as a valid outcome (the kernel-killer arm can livelock).

### Sun Nov 15 *(light)*
- [ ] 🤝 Wire in the **baseline tokens/sec** measurement so every run logs it.
- [ ] ⭐ **GATE 2 — H1 holds?** At least one manager reliably kills the LLM under defaults, with repeatable numbers. ⚠️ Include one **control run where the LLM is demonstrably NOT the largest process** — if it still dies, that's steering, and that's the finding.

### Mon Nov 16
- [ ] 👤 Wire the **preference arms**: `oom_score_adj`, earlyoom `--avoid`, `ManagedOOMPreference`. ⚠️ Check the `ManagedOOMPreference` **ownership rule** on your pinned systemd version (root-only vs. same-user). If root-only applies, the oomd avoid arm silently does nothing.
- [ ] 🤝 Add the **`mlock`** load mode. Set `LimitMEMLOCK=infinity` in the service unit. ⚠️ Check `VmLck` in `/proc/PID/status` every run — otherwise `--mlock` can partially fail without you noticing.

### Tue Nov 17
- [ ] 👤 Add the cgroup **`memory.low` / `memory.min`** arm (pick one) and the oomd **topology toggle**. Run the decisive cells first (kernel-killer + oomd core contrasts).
- [ ] 🤝 Measure **tokens/sec per protection** — especially the mlock-vs-mmap contrast under sustained pressure (H3, H5).

### Wed Nov 18
- [ ] 👤 Run the **remaining grid**. If overrunning, trim the oomd topology toggle to one comparison **before** cutting repeat count. Fill the results table.
- [ ] 🤝 Finish latency measurements; watch for **swap-off collapsing oomd**.
- [ ] ⭐ **GATE 3 — Grid populated.** Results table complete; the protection-vs-latency trade-off is visible in the data.

---

## Final stretch — write-up, demo, submit (Nov 19–26)

### Thu Nov 19
- [ ] 👤 **Kill-rate analysis** — binomial confidence intervals, with "no kill" counted in the denominator.
- [ ] 🤝 Compute **medians**; write the **H2 / H3 / H4 / H5 verdicts** (a fired falsifier is a reportable finding, not a failure).

### Fri Nov 20
- [ ] 🤝 Capture the **demo**: hog survives, LLM dies mid-inference. **Pre-record it** — don't promise a deterministic live kill.

### Sat–Sun Nov 21–22 *(light)*
- [ ] 👤 Write the **attacker/harness half** of the report.
- [ ] 🤝 Write the **LLM/measurement half** of the report.

### Mon Nov 23
- [ ] 👤 **README + one-command repro.** Test it from a clean checkout — a non-running repo is an instant zero.
- [ ] 🤝 **Slides**: the connection diagram, the results grid, the demo.

### Tue Nov 24
- [ ] ⭐ **Both — Cross-review.** Each of you must be able to defend the *whole* project. Use the falsifiers + confidence flags as your defense script.

### Wed Nov 25
- [ ] ⭐ **Both** — Final polish; rehearse the 20-min talk + 10-min Q&A; dry-run the demo once more.

### Thu Nov 26
- [ ] ⭐ **Both — SUBMIT by 11:59 PM.**

---

## If you fall behind

Trim in this order (from the proposal), so the novel results survive:

1. **Drop the earlyoom arm first** — it's the least distinct from the kernel killer (same victim signal).
2. **Within the grid, cut the oomd topology toggle to one comparison before cutting repeats** — repeats protect the kill-rate confidence intervals.

The systemd-oomd and mlock results carry the novelty; protect those last.

## Integrity checklist (don't let any of these slip)

- [ ] ⚠️ **Sizing** — LLM is not trivially the fattest process (Nov 5).
- [ ] ⚠️ **CVE-2026-15059 patched** + systemd version recorded (Nov 6).
- [ ] ⚠️ **DIMVA paper read** before the viva (Nov 8).
- [ ] ⚠️ **oomd victim = most-pgscan cgroup**, confirmed in `oomd-util.c` (Nov 13).
- [ ] ⚠️ **Not-biggest-process control run** — if the LLM still dies, that's steering (Nov 15).
- [ ] ⚠️ **`ManagedOOMPreference` ownership rule** checked on the pinned systemd version (Nov 16).
- [ ] ⚠️ **`VmLck` checked every mlock run** (Nov 16).

## Controls to fix and record up front (never single runs)

Kernel version · systemd version · `vm.overcommit_memory` + ratio · swap size (on/off) ·
total VM RAM · model file + quantization. Every data point is a **median** of repeated runs
from a clean snapshot — report the run count.

---
*Environment: full Ubuntu VM only — not WSL2. systemd-oomd needs systemd + cgroup v2 + PSI.*
