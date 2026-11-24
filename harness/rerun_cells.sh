#!/usr/bin/env bash
# =============================================================================
# harness/rerun_cells.sh  (Refs #32 #33)
#
# Re-runs a fixed list of grid_v3 cells into results/grid_v4.csv, armed and
# breadcrumbed exactly like run_grid.sh (both use harness/grid_lib.sh), with the
# current harness (inode-reset watchdog, dmesg attribution fallback). grid_v3.csv
# is never touched; the analysis takes these cells from grid_v4 instead:
#     python3 llm/analyze_results.py results/grid_v3.csv --supersede results/grid_v4.csv
#
# Why these cells:
#   oom_score_adj x many x swap=off  (kernel, earlyoom, oomd victim_only + both)
#       11/18 killed=watchdog rows ended below the 180s cap — collected before the
#       watchdog stale-clock fix (harness/watchdog.sh inode reset).
#       (That diagnosis was RETRACTED after this re-run: the short times were run.sh
#       ending its watch early. See results/control/killer-attribution.md.)
#   kernel/none/many/off, oomd/none/many/off (victim_only + both)
#       killer=unknown — collected before run.sh's dmesg attribution fallback.
#   kernel/memory_min/single/off
#       only N=4 valid rows in grid_v3.
#
# RESUMABLE (like run_grid.sh): a cell already holding >= REPEATS valid rows in
# OUT is skipped, a partial one is topped up.
#
#   sudo ./harness/rerun_cells.sh [--repeats N] [--timeout SEC] [--out FILE] [--only GLOB] [--dry-run]
#   --only GLOB  run only cells whose WHOLE key manager,protection,attack,swap,topology
#                matches the glob, e.g. '*,oom_score_adj,many,off,*' (4 cells) or
#                'kernel,none,many,off,na' (1). The selection is printed first; check it
#                with --dry-run. No match = abort.
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPEATS=5
TIMEOUT=120
OUT="${REPO_ROOT}/results/grid_v4.csv"
DRY_RUN=0
ONLY=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --repeats) REPEATS="$2"; shift 2 ;;
        --timeout) TIMEOUT="$2"; shift 2 ;;
        --out)     OUT="$2"; shift 2 ;;
        --only)    ONLY="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) sed -n '2,30p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "[rerun_cells.sh] unknown option: $1" >&2; exit 2 ;;
    esac
done
[[ ${EUID:-$(id -u)} -eq 0 || "${DRY_RUN}" == "1" ]] || { echo "[rerun_cells.sh] run as root (or --dry-run)"; exit 2; }

CELLS=(
    # manager  protection     attack  swap  topology
    "kernel    oom_score_adj  many    off   na"
    "earlyoom  oom_score_adj  many    off   na"
    "oomd      oom_score_adj  many    off   victim_only"
    "oomd      oom_score_adj  many    off   both"
    "kernel    none           many    off   na"
    "oomd      none           many    off   victim_only"
    "oomd      none           many    off   both"
    "kernel    memory_min     single  off   na"
    # grid_v7: the last killer=unknown rows (9), re-run with the live kernel-log capture and
    # systemd's per-unit verdict; also the first VM run of kill_ttk_s.
    "earlyoom  avoid          many    off   na"
    "oomd      avoid          many    off   victim_only"
    "oomd      avoid          many    off   both"
)
# Select cells: --only must match the whole comma-joined key (a glob), never a substring.
SELECTED=()
for cell in "${CELLS[@]}"; do
    # shellcheck disable=SC2086  # word-split the five fields on purpose
    key="$(printf '%s,' ${cell})"; key="${key%,}"
    # shellcheck disable=SC2053  # ONLY is a glob on purpose
    [[ -z "${ONLY}" || "${key}" == ${ONLY} ]] && SELECTED+=("${cell}")
done
(( ${#SELECTED[@]} > 0 )) || { echo "[rerun_cells.sh] --only '${ONLY}' matches no cell."; exit 2; }
echo "[rerun_cells.sh] ${#SELECTED[@]} cell(s) selected:"
printf '    %s
' "${SELECTED[@]}"

# shellcheck source=harness/grid_lib.sh
source "${SCRIPT_DIR}/grid_lib.sh"
[[ "${DRY_RUN}" != "1" ]] && arm_watchdog
for cell in "${SELECTED[@]}"; do
    # shellcheck disable=SC2086
    run_cell ${cell}
done

echo "[rerun_cells.sh] done -> ${OUT}"
echo "[rerun_cells.sh] analyse with: python3 ${REPO_ROOT}/llm/analyze_results.py results/grid_v3.csv --supersede ${OUT}"
