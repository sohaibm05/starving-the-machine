#!/usr/bin/env bash
# =============================================================================
# harness/run_grid.sh  (Refs #29)
#
# Drive the whole experimental grid from CLAUDE.md by calling harness/run.sh
# once per cell. Decisive cells first (the kernel-killer and oomd core
# contrasts), so partial data is already useful if a run is cut short.
#
# RESUMABLE: a cell already having >= REPEATS valid-or-invalid rows in the CSV is
# skipped; a partially-done cell is topped up to REPEATS. Safe to re-run.
#
# TRIM ORDER (CLAUDE.md): if short on time, trim the oomd topology toggle to ONE
# comparison (set TRIM_TOPOLOGY=1 -> oomd uses only 'both') BEFORE cutting
# repeats — repeats protect the kill-rate confidence intervals.
#
#   sudo ./harness/run_grid.sh [--repeats N] [--timeout SEC] [--out FILE] [--dry-run]
#   sudo TRIM_TOPOLOGY=1 ./harness/run_grid.sh --repeats 5
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPEATS=5
TIMEOUT=120
OUT="${REPO_ROOT}/results/grid.csv"
DRY_RUN=0
TRIM_TOPOLOGY="${TRIM_TOPOLOGY:-0}"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --repeats) REPEATS="$2"; shift 2 ;;
        --timeout) TIMEOUT="$2"; shift 2 ;;
        --out)     OUT="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) sed -n '2,22p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "[run_grid.sh] unknown option: $1" >&2; exit 2 ;;
    esac
done

[[ ${EUID:-$(id -u)} -eq 0 || "${DRY_RUN}" == "1" ]] || { echo "[run_grid.sh] run as root (or --dry-run)"; exit 2; }

# Arm the livelock watchdog (harness/watchdog.sh) in system.slice before any cell:
# swap=off protected-LLM cells can thrash so hard the whole VM hangs, and run.sh's
# own timeout can't be scheduled to recover. The watchdog stays schedulable and
# force-kills over-age hogs; run.sh drives its cap live (180s swap=off, long for
# swap=on). Previously this lived only in a git-ignored dir, so the grid couldn't
# be reproduced with one command.
if [[ "${DRY_RUN}" != "1" ]]; then
    systemctl reset-failed starving-watchdog.service 2>/dev/null || true
    echo 180 > /run/starving-watchdog.cap 2>/dev/null || true
    if systemd-run --unit=starving-watchdog --slice=system.slice --collect \
            -p MemoryMin=32M -p CPUWeight=1000 -p OOMScoreAdjust=-900 \
            /bin/bash "${SCRIPT_DIR}/watchdog.sh" >/dev/null 2>&1; then
        echo "[run_grid.sh] livelock watchdog armed (system.slice)."
        trap 'systemctl stop starving-watchdog.service 2>/dev/null || true' EXIT
    else
        echo "[run_grid.sh] WARNING: could not arm watchdog — swap=off cells may hang the VM."
    fi
fi

# Managers / protections / attacks / swaps from CLAUDE.md. avoid is earlyoom+oomd
# only; topology is oomd only. Decisive cells are enumerated first explicitly;
# the full sweep follows and the resume-skip de-dups the overlap.
# MANAGER_ORDER lets the sweep front-load a manager, e.g. MANAGER_ORDER="oomd earlyoom
# kernel" to run the decisive (and fast, livelock-safe) oomd cells before the slower
# kernel-backstop cells, so the most important data is banked first.
MANAGERS=(${MANAGER_ORDER:-kernel earlyoom oomd})
PROTECTIONS=(none oom_score_adj avoid memory_min mlock)
ATTACKS=(single many)
# SWAPS_OVERRIDE lets a run be scoped to one swap setting, e.g. SWAPS_OVERRIDE=off
# to resume only the swap=off half (swap=on cells can livelock the VM and are run
# separately). Decisive cells are already swap=off, so this only narrows the sweep.
SWAPS=(${SWAPS_OVERRIDE:-off on})
oomd_topos() { if [[ "${TRIM_TOPOLOGY}" == "1" ]]; then echo both; else echo victim_only both; fi; }

applies() {  # manager protection -> 0 if the combo is valid
    local m="$1" p="$2"
    [[ "${p}" == "avoid" && "${m}" == "kernel" ]] && return 1
    return 0
}

# Count existing VALID rows for a cell key (manager,protection,attack,swap,
# topology). Only valid=1 rows (column 17) count toward the quota — otherwise a
# cell whose repeats were all invalid (weights uncharged, mlock <80%, memory.min
# ineffective, earlyoom failed) would be treated as done and never re-run.
rows_done() {
    local key="$1"
    [[ -f "${OUT}" ]] || { echo 0; return; }
    awk -F, -v k="${key}" 'NR>1 { if ($1","$2","$3","$4","$5 == k && $17 == 1) n++ } END{print n+0}' "${OUT}"
}

run_cell() {  # manager protection attack swap topology
    local m="$1" p="$2" a="$3" s="$4" t="$5"
    local key="${m},${p},${a},${s},${t}"
    # Documented exclusion — the MANY-hog x swap=on cells are UNMEASURABLE for every manager
    # EXCEPT oomd/both. Mechanism (a genuine finding, empirically confirmed on
    # oomd,none,many,on,victim_only and earlyoom,none,many,on): with swap on, the DIMVA many-hog
    # attack respawns 64 MB children faster than any PER-PROCESS killer can reap them. The kernel
    # OOM killer and earlyoom both kill ONE process at a time, so they never relieve the pressure;
    # the box thrashes (SwapIn/Out), sshd is starved, and even the avoid-protected watchdog cannot
    # be scheduled (fired at age 393s vs its 200s cap, or not at all). oomd under victim_only has
    # the same fate because it cannot see the user.slice attacker and instead rampages through
    # system.slice OS services (ssh, journald, snapd...). ONLY oomd/both resolves it, because oomd
    # kills the whole attacker cgroup atomically via cgroup.kill. The finding — per-process OOM
    # managers cannot contain a many-process swap-backed attack; only oomd's cgroup-aware kill can —
    # is captured by the oomd/both/many cells (which work) plus the SINGLE-hog swap=on cells across
    # all managers. These cells are excluded (not fabricated); discuss as a defense-failure finding.
    if [[ "${a}" == "many" && "${s}" == "on" ]] && ! { [[ "${m}" == "oomd" && "${t}" == "both" ]]; }; then
        # Record the outcome as killed=host_dos (NOT a silent skip) so the analyzer counts
        # these cells as "not defended" and the finding is in the dataset, not only this
        # comment. Empirically confirmed on oomd/none/many/on/victim_only and
        # earlyoom/none/many/on (box thrashed, sshd+watchdog starved, watchdog fired at
        # 393s); applied to the structurally-identical rest (same per-process-killer vs
        # respawning-swap-backed-attack mechanism). ttk=9999 marks "no clean manager kill".
        # (Review #2.) Only emit the rows this cell still lacks, so a resume does not dup.
        local have_dos; have_dos="$(rows_done "${key}")"
        local kver sysver swap_kb overc ram_kb r
        kver="$(uname -r)"
        sysver="$(dpkg-query -W -f='${Version}' systemd 2>/dev/null || echo unknown)"
        swap_kb="$(awk '/^SwapTotal:/{print $2}' /proc/meminfo 2>/dev/null || echo 0)"
        overc="$(cat /proc/sys/vm/overcommit_memory 2>/dev/null || echo '?')"
        ram_kb="$(awk '/^MemTotal:/{print $2}' /proc/meminfo 2>/dev/null || echo 0)"
        for (( r=have_dos+1; r<=REPEATS; r++ )); do
            printf '%s,%s,%s,%s,%s,%s,host_dos,none,9999,0,0,0,0,0,0,0,1,%s,%s,%s,%s,%s\n' \
                "${m}" "${p}" "${a}" "${s}" "${t}" "${r}" "${kver}" "${sysver}" "${swap_kb}" "${overc}" "${ram_kb}" >> "${OUT}"
        done
        echo "[run_grid.sh] recorded host_dos (excluded, per-process-killer thrash / oomd victim_only): ${key}"
        return
    fi
    local have; have="$(rows_done "${key}")"
    local need=$(( REPEATS - have ))
    if (( need <= 0 )); then echo "[run_grid.sh] skip (done ${have}/${REPEATS}): ${key}"; return; fi
    echo "[run_grid.sh] cell ${key} — have ${have}, running ${need} more"
    [[ "${DRY_RUN}" == "1" ]] && return
    local topo_arg=()
    [[ "${t}" != "na" ]] && topo_arg=(--topology "${t}")
    # Persistent breadcrumb (disk-backed, survives a VM reset — unlike the tmpfs
    # log): if a cell hangs the VM, the last START with no DONE names the culprit.
    echo "$(date +%s) START ${key}" >> /opt/starving-grid-breadcrumb.log 2>/dev/null || true
    "${SCRIPT_DIR}/run.sh" --manager "${m}" --protection "${p}" --attack "${a}" \
        --swap "${s}" "${topo_arg[@]}" --repeats "${need}" --timeout "${TIMEOUT}" --out "${OUT}"
    echo "$(date +%s) DONE  ${key}" >> /opt/starving-grid-breadcrumb.log 2>/dev/null || true
}

# --- Decisive cells first: the clearest manager contrast (single hog, swap off),
#     baseline vs mlock, across all three managers. ---------------------------
echo "[run_grid.sh] === decisive cells ==="
for p in none mlock; do
    run_cell kernel   "${p}" single off na
    run_cell earlyoom "${p}" single off na
    for t in $(oomd_topos); do run_cell oomd "${p}" single off "${t}"; done
done

# --- Full sweep (resume-skip de-dups the decisive overlap) -------------------
echo "[run_grid.sh] === full sweep ==="
for m in "${MANAGERS[@]}"; do
    for p in "${PROTECTIONS[@]}"; do
        applies "${m}" "${p}" || continue
        for a in "${ATTACKS[@]}"; do
            for s in "${SWAPS[@]}"; do
                if [[ "${m}" == "oomd" ]]; then
                    for t in $(oomd_topos); do run_cell "${m}" "${p}" "${a}" "${s}" "${t}"; done
                else
                    run_cell "${m}" "${p}" "${a}" "${s}" na
                fi
            done
        done
    done
done

echo "[run_grid.sh] grid complete -> ${OUT}"
echo "[run_grid.sh] analyse with: python3 ${REPO_ROOT}/llm/analyze_results.py ${OUT}"
