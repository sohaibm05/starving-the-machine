#!/usr/bin/env bash
# reclassify_livelock.sh — DEPRECATED. Do not run on the primary data.
#
# This relabelled killed=llm rows with ttk>180 as killed=livelock, which HID
# genuine LLM deaths from the hypothesis counts (review finding). Livelock is now
# flagged non-destructively by the analyzer itself (llm/analyze_results.py counts
# ttk>180 runs via livelock_kills, leaving the real killed= value intact), so this
# script is kept only for reference. grid.csv holds the REAL outcomes.
#
# --- original description ---
# reclassify_livelock.sh — mark livelock runs distinctly from genuine kills.
#
# Rationale (see sohaibs-journal/data-cleaning.md for the long version):
# Under heavy memory pressure the kernel/oomd arms can drive the VM into a
# livelock — the machine thrashes so hard that nothing (including the kill the
# OOM manager is about to make, and our own per-run timeout) can be scheduled.
# A per-run watchdog in system.slice force-kills runaway attacker hogs once they
# pass a 180s hardcap, which lets the box recover.
#
# Consequence for the data: a genuine OOM-manager kill completes in seconds to a
# few tens of seconds (every clean run in this grid finished <= 82s). A run whose
# recorded time_to_kill_s exceeds the 180s watchdog hardcap therefore did NOT
# reflect a timely manager decision — the host had already livelocked. We relabel
# those runs killed=livelock / killer=livelock so they are counted in the
# denominator (the attack still caused a host-level DoS) but NOT scored as a
# clean victim-steering kill. The raw file is preserved untouched alongside.
#
# Rule: time_to_kill_s (column 9) > 180  ->  livelock.
# Usage: reclassify_livelock.sh <raw_in.csv> <cleaned_out.csv>
set -euo pipefail
in="${1:?usage: reclassify_livelock.sh <in.csv> <out.csv>}"
out="${2:?usage: reclassify_livelock.sh <in.csv> <out.csv>}"
HARDCAP="${WATCHDOG_HARDCAP_S:-180}"

# Guard against a column-order change silently corrupting the rewrite: this script
# hardcodes column 7=killed, 8=killer, 9=time_to_kill_s. Verify the header first.
hdr="$(head -1 "$in")"
expect='manager,protection,attack,swap,topology,repeat,killed,killer,time_to_kill_s'
case "$hdr" in
  "$expect",*) : ;;  # header starts with the expected 9 columns in order
  *) echo "ERROR: unexpected header; columns 7/8/9 must be killed,killer,time_to_kill_s" >&2
     echo "  got: $hdr" >&2; exit 3 ;;
esac

awk -F, -v cap="$HARDCAP" 'BEGIN{OFS=","}
  NR==1 { print; next }                       # header
  { if (($9+0) > cap) { $7="livelock"; $8="livelock" } print }
' "$in" > "$out"

n=$(awk -F, -v cap="$HARDCAP" 'NR>1 && ($9+0)>cap' "$in" | wc -l)
echo "reclassified $n run(s) with time_to_kill_s > ${HARDCAP}s as livelock -> $out"
