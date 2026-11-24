#!/usr/bin/env bash
# =============================================================================
# harness/modeb_cells.sh  (Refs #32 #33) — monitor Mode B
#
# CLAUDE.md's "blinds the defense" case: systemd-oomd kills a whole cgroup, so a monitor
# placed INSIDE the LLM's cgroup dies with the LLM. The grid only ever ran Mode A (the
# monitor in its own unit). This re-runs the two cells where oomd itself makes the kill
# (swap=on, topology=both) with the monitor SHARING the LLM's cgroup
# (run.sh --monitor-placement shared), into a separate file with the monitor_placement
# column. Compare against the same cells in grid_v3.csv (Mode A).
#
# Armed and breadcrumbed like the grid (harness/grid_lib.sh). RESUMABLE.
#
#   sudo ./harness/modeb_cells.sh [--repeats N] [--timeout SEC] [--out FILE] [--dry-run]
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPEATS=5
TIMEOUT=120
OUT="${REPO_ROOT}/results/control/modeB.csv"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --repeats) REPEATS="$2"; shift 2 ;;
        --timeout) TIMEOUT="$2"; shift 2 ;;
        --out)     OUT="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) sed -n '2,15p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "[modeb_cells.sh] unknown option: $1" >&2; exit 2 ;;
    esac
done
[[ ${EUID:-$(id -u)} -eq 0 || "${DRY_RUN}" == "1" ]] || { echo "[modeb_cells.sh] run as root (or --dry-run)"; exit 2; }

# shellcheck source=harness/grid_lib.sh
source "${SCRIPT_DIR}/grid_lib.sh"
RUN_EXTRA=(--monitor-placement shared)
[[ "${DRY_RUN}" != "1" ]] && arm_watchdog

run_cell oomd none many   on both
run_cell oomd none single on both

echo "[modeb_cells.sh] done -> ${OUT}"
