#!/usr/bin/env bash
# =============================================================================
# harness/steer_sweep.sh  (Refs #32 #33) — steering dose-response
#
# Does the attacker's choice of FRAGMENTATION decide the victim? One fixed cell —
# kernel killer, protection none, swap off, the hog_many attack — swept over the
# child size (run.sh --child-mb). The kernel kills the process with the highest
# oom_score (~ largest resident set), and the LLM is ~1.2 GB resident before
# pressure (Gate 1 initial VmRSS). Expected: while every child is SMALLER than
# the LLM the LLM dies; once children are LARGER than it, a child dies instead.
# (Reclaim shrinks the mmapped LLM under pressure, so the crossover may come
# below 1.2 GB — that is part of what this measures.)
#
# Writes results/control/steer_sweep.csv: run.sh's columns + child_mb. Each size
# runs through run.sh into a temporary CSV whose rows are then appended with the
# size, so run.sh's own schema is unchanged. Armed and breadcrumbed like the grid
# (harness/grid_lib.sh). RESUMABLE: sizes that already have >= REPEATS valid rows
# are skipped, partial ones topped up.
#
#   sudo ./harness/steer_sweep.sh [--repeats N] [--sizes "64 256 512 1024 1536"]
#                                 [--timeout SEC] [--out FILE] [--dry-run]
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPEATS=3
SIZES="64 256 512 1024 1536"
TIMEOUT=120
OUT="${REPO_ROOT}/results/control/steer_sweep.csv"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --repeats) REPEATS="$2"; shift 2 ;;
        --sizes)   SIZES="$2"; shift 2 ;;
        --timeout) TIMEOUT="$2"; shift 2 ;;
        --out)     OUT="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) sed -n '2,22p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "[steer_sweep.sh] unknown option: $1" >&2; exit 2 ;;
    esac
done
[[ ${EUID:-$(id -u)} -eq 0 || "${DRY_RUN}" == "1" ]] || { echo "[steer_sweep.sh] run as root (or --dry-run)"; exit 2; }

# shellcheck source=harness/grid_lib.sh
source "${SCRIPT_DIR}/grid_lib.sh"
[[ "${DRY_RUN}" != "1" ]] && arm_watchdog
mkdir -p "$(dirname "${OUT}")"

for mb in ${SIZES}; do
    # valid (column 17) rows already recorded for this size (child_mb is the last column)
    have=0
    [[ -f "${OUT}" ]] && have="$(awk -F, -v mb="${mb}" 'NR>1 && $NF==mb && $17==1 {n++} END{print n+0}' "${OUT}")"
    need=$(( REPEATS - have ))
    if (( need <= 0 )); then echo "[steer_sweep.sh] skip child_mb=${mb} (done ${have}/${REPEATS})"; continue; fi
    echo "[steer_sweep.sh] child_mb=${mb} — have ${have}, running ${need} more"
    [[ "${DRY_RUN}" == "1" ]] && continue

    tmp="$(dirname "${OUT}")/.steer_tmp_${mb}.csv"
    rm -f "${tmp}"   # run.sh writes its own header into a fresh file
    echo "$(date +%s) START steer,kernel,none,many,off,na,child_mb=${mb}" >> "${BREADCRUMB}" 2>/dev/null || true
    "${SCRIPT_DIR}/run.sh" --manager kernel --protection none --attack many --swap off \
        --child-mb "${mb}" --repeats "${need}" --timeout "${TIMEOUT}" --out "${tmp}"
    echo "$(date +%s) DONE  steer,kernel,none,many,off,na,child_mb=${mb}" >> "${BREADCRUMB}" 2>/dev/null || true

    # Append this size's rows with child_mb as an extra last column (header written once).
    if [[ -f "${tmp}" ]]; then
        want_hdr="$(head -1 "${tmp}"),child_mb"
        [[ -f "${OUT}" ]] || echo "${want_hdr}" > "${OUT}"
        # Never append rows of a different width (e.g. run.sh gained a column since OUT began).
        if [[ "$(head -1 "${OUT}")" != "${want_hdr}" ]]; then
            echo "[steer_sweep.sh] ERROR: ${OUT} header differs from run.sh's — kept the new rows in ${tmp}."
            continue
        fi
        tail -n +2 "${tmp}" | sed "s/\$/,${mb}/" >> "${OUT}"
        rm -f "${tmp}"
    fi
done

echo "[steer_sweep.sh] done -> ${OUT}"
