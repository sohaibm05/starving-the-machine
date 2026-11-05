#!/usr/bin/env bash
# Seed the Starving the Machine repo with milestones, labels and task issues.
# Mirrors the 2-week plan in docs/plan.md:
#   Week 1 (Nov 5-11)  foundation + first kill
#   Week 2 (Nov 12-18) harness, grid, results
#   Final stretch (Nov 19-26) analysis, demo, report, submit
#
# Tracks: owner:A = attacker + harness, owner:B = LLM + monitor + measurement.
#
# Prereqs: gh CLI logged in (`gh auth status` should be green).
# Usage:
#   ./scripts/seed-issues.sh <owner>/<repo>
# If the repo doesn't exist yet, pass --create to make it first:
#   ./scripts/seed-issues.sh <owner>/<repo> --create
#
# Re-running creates duplicate issues — run it once.

set -euo pipefail

REPO="${1:?Usage: seed-issues.sh <owner>/<repo> [--create]}"
CREATE="${2:-}"

if [[ "$CREATE" == "--create" ]]; then
  echo ">> Creating repo $REPO (private)…"
  gh repo create "$REPO" --private --description "Starving the Machine — Linux OOM-manager attack surface study" || true
fi

echo ">> Labels…"
mklabel() { gh label create "$1" --repo "$REPO" --color "$2" --description "$3" --force >/dev/null; }
mklabel "owner:A"   "1f6feb" "Attacker + harness"
mklabel "owner:B"   "8957e5" "LLM + monitor + measurement"
mklabel "both"      "0e8a16" "Both — gate / review"
mklabel "gate"      "d93f0b" "Gate — must pass before moving on"
mklabel "watch-out" "fbca04" "Integrity check the proposal requires"

echo ">> Milestones…"
mkms() { # title, due (YYYY-MM-DD), description
  gh api "repos/$REPO/milestones" -f title="$1" -f due_on="${2}T23:59:00Z" -f description="$3" >/dev/null 2>&1 \
    || echo "   (milestone '$1' may already exist, skipping)"
}
mkms "Week 1 — Foundation & first kill" "2026-11-11" "Stand up the VM, confirm the premise (gate Nov 9), reproduce a kill under the kernel killer."
mkms "Week 2 — Harness, grid & results" "2026-11-18" "Build the harness; H1 gate (Nov 15); run the full grid, trade-off visible (gate Nov 18)."
mkms "Final stretch — write-up & submit" "2026-11-26" "Analysis, pre-recorded demo, report halves, README, slides, cross-review — submit Nov 26."

echo ">> Issues…"
mkissue() { # title, milestone, labels(comma), body
  gh issue create --repo "$REPO" --title "$1" --milestone "$2" --label "$3" --body "$4" >/dev/null
  echo "   + $1"
}

# =========================================================================
# Week 1 — Foundation & first kill (Nov 5-11)
# =========================================================================
W1="Week 1 — Foundation & first kill"

mkissue "Nov 5 — Pin the sizing ratio (VM RAM / model / hog)" "$W1" "both,watch-out" \
"Choose VM RAM, model size and hog footprint so the LLM is NOT trivially the fattest process. This ratio decides whether a later kill is attributable to steering vs. the OOM killer just doing its job."
mkissue "Nov 5 — Create the Ubuntu VM (systemd + cgroup v2 + PSI)" "$W1" "owner:A" \
"Full Ubuntu VM, not WSL2. Disable ballooning / dynamic memory, fix the vCPU count, give it 4–6 GB RAM so pressure is cheap to reach."
mkissue "Nov 5 — Choose + download the model (1–3B Q4 GGUF)" "$W1" "owner:B" \
"Small quantized model, CPU only. Record the exact file + quantization for the controls table."

mkissue "Nov 6 — apt upgrade + CVE-2026-15059 patch check" "$W1" "owner:A,watch-out" \
"Record kernel + systemd package versions. Confirm CVE-2026-15059 (oomd varlink kill) is patched — an unpatched oomd contaminates every oomd result."
mkissue "Nov 6 — Build llama.cpp + run model on CPU; install earlyoom + systemd-oomd" "$W1" "owner:B" \
"Get the model generating text on CPU. Install both userspace daemons."

mkissue "Nov 7 — Snapshot + restore working end to end" "$W1" "owner:A" \
"Clean baseline snapshot + restore. Also note the cheaper per-repeat path: drop caches + restart services in a fresh cgroup instead of a full VM restore."

mkissue "Nov 8 — Read the DIMVA 2025 paper" "$W1" "owner:B,watch-out" \
"'Linux Hurt Itself in Its Confusion'. Write ~half a page of notes. Needed before the viva; the project is framed as building on it."

mkissue "Nov 9 — oomd cgroup topology + attacker placement" "$W1" "owner:A" \
"Configure which slices oomd monitors; place the attacker as an unprivileged user in user.slice."
mkissue "Nov 9 — Service-user placement + overcommit/swap controls" "$W1" "owner:B" \
"LLM + monitor as the service user in system.slice. Fix and record vm.overcommit_memory / ratio and swap (on/off)."
mkissue "Nov 9 — Premise measurement (RSS shrink + tokens/sec)" "$W1" "owner:B" \
"Under a simple hog, measure the LLM's resident-set shrink AND tokens/sec drop. Read the badness score in mm/oom_kill.c to connect it."
mkissue "Nov 9 — GATE 1: premise holds? mmap protects vs. exposes" "$W1" "both,gate" \
"Per manager. If the kernel does not reclaim the LLM's clean pages enough to move its score, write down the systemd-oomd PSI-path pivot and lean there."

mkissue "Nov 10 — Hog #1 (single large alloc)" "$W1" "owner:A" \
"One large allocation that touches its pages. Unprivileged, no root, no capabilities."
mkissue "Nov 10 — Build the rule-based monitor" "$W1" "owner:B" \
"A watcher that reads the model's process stats. A victim, not a defense being evaluated."

mkissue "Nov 11 — Hog #2 (many small forks, DIMVA pattern)" "$W1" "owner:A" ""
mkissue "Nov 11 — Reproduce kill under the kernel OOM killer" "$W1" "owner:B" \
"Save the dmesg evidence."

# =========================================================================
# Week 2 — Harness, grid & results (Nov 12-18)
# =========================================================================
W2="Week 2 — Harness, grid & results"

mkissue "Nov 12 — Start the harness (snapshot → configure → run)" "$W2" "owner:A" \
"One cell end to end: snapshot → set controls → start LLM+monitor → launch attacker."
mkissue "Nov 12 — Reproduce under earlyoom" "$W2" "owner:B" ""

mkissue "Nov 13 — Harness: parse kill log → one CSV row" "$W2" "owner:A" \
"dmesg for the kernel killer; the daemon journal for earlyoom/oomd. Who died + timestamp."
mkissue "Nov 13 — Reproduce under systemd-oomd + confirm pgscan victim" "$W2" "owner:B,watch-out" \
"Needs PSI, opt-in ManagedOOM*, swap. Confirm oomd kills the most-pgscan descendant cgroup, not the hog's (check src/oom/oomd-util.c). If it's killing the hog's cgroup, the oomd half is hollow — catch it here, not at write-up."

mkissue "Nov 14 — Harness: repeats-from-snapshot + medians + timeout" "$W2" "owner:A" \
"Per-run timeout; record 'no kill' as a valid outcome (the kernel-killer arm can livelock)."

mkissue "Nov 15 — Wire in baseline tokens/sec" "$W2" "owner:B" \
"Every run logs steady-inference tokens/sec."
mkissue "Nov 15 — Control run: LLM NOT the largest process" "$W2" "owner:A,watch-out" \
"At least one run where the LLM is demonstrably not the biggest resident process. If it still dies, that's steering — without this, an H1 kill is unattributable."
mkissue "Nov 15 — GATE 2: ≥1 manager kills LLM under defaults (H1)" "$W2" "both,gate" \
"Repeatable numbers."

mkissue "Nov 16 — Wire preference arms (oom_score_adj, --avoid, ManagedOOMPreference)" "$W2" "owner:A" ""
mkissue "Nov 16 — Check ManagedOOMPreference ownership rule" "$W2" "owner:A,watch-out" \
"Version-dependent (root-only vs. same-user). If the root-only rule applies on the pinned systemd version, the oomd avoid arm silently does nothing."
mkissue "Nov 16 — mlock mode + LimitMEMLOCK + VmLck check" "$W2" "owner:B,watch-out" \
"Set LimitMEMLOCK=infinity in the service unit. Check VmLck in /proc/PID/status every run — otherwise --mlock can partially fail unnoticed."

mkissue "Nov 17 — cgroup memory.low/min arm + oomd topology toggle" "$W2" "owner:A" \
"Pick one of low/min. Run the decisive cells first (kernel-killer + oomd core contrasts)."
mkissue "Nov 17 — tokens/sec per protection; mlock-vs-mmap (H3, H5)" "$W2" "owner:B" \
"Especially the mlock-vs-mmap contrast under sustained pressure."

mkissue "Nov 18 — Run remaining grid; trim if overrunning" "$W2" "owner:A" \
"Trim the oomd topology toggle to one comparison BEFORE cutting repeats. Fill the results table."
mkissue "Nov 18 — Finish latency measurements; watch swap-off collapsing oomd" "$W2" "owner:B" ""
mkissue "Nov 18 — GATE 3: grid populated, trade-off visible" "$W2" "both,gate" ""

# =========================================================================
# Final stretch — write-up & submit (Nov 19-26)
# =========================================================================
W3="Final stretch — write-up & submit"

mkissue "Nov 19 — Kill-rate analysis (binomial CIs; no-kill in denominator)" "$W3" "owner:A" ""
mkissue "Nov 19 — Medians + H2/H3/H4/H5 verdicts" "$W3" "owner:B" \
"A fired falsifier is a reportable finding, not a failure."

mkissue "Nov 20 — Capture the demo (hog lives, LLM dies mid-inference)" "$W3" "owner:B" \
"Pre-record; don't promise a deterministic live kill."

mkissue "Nov 21 — Write the attacker/harness half of the report" "$W3" "owner:A" ""
mkissue "Nov 21 — Write the LLM/measurement half of the report" "$W3" "owner:B" ""

mkissue "Nov 23 — README + one-command repro (clean-checkout test)" "$W3" "owner:A" \
"A non-running repo is an instant zero."
mkissue "Nov 23 — Slides (diagram, results grid, demo)" "$W3" "owner:B" ""

mkissue "Nov 24 — Cross-review: each can defend the whole project" "$W3" "both,gate" \
"Use the falsifiers + confidence flags as the defense script."
mkissue "Nov 25 — Final polish + rehearse talk + dry-run demo" "$W3" "both" ""
mkissue "Nov 26 — SUBMIT by 11:59pm" "$W3" "both,gate" ""

echo ">> Done. Issues: https://github.com/$REPO/issues  Milestones: https://github.com/$REPO/milestones"
