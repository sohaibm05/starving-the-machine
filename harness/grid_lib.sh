# harness/grid_lib.sh — shared by run_grid.sh, rerun_cells.sh and steer_sweep.sh.
# SOURCE this file; do not run it. The caller must set:
#   SCRIPT_DIR  — the harness/ directory
#   OUT         — the CSV that run.sh appends to
#   REPEATS     — repeats per cell
#   TIMEOUT     — run.sh --timeout (it raises swap=on runs to 300s itself)
#   DRY_RUN     — 1 = print what would run, run nothing
# Optional:
#   RUN_EXTRA   — array of extra run.sh args for every cell (e.g. --monitor-placement shared)
# Keeping these in one place means every driver arms the watchdog and drops breadcrumbs
# identically, so a re-run batch is collected exactly like the grid it supersedes.

# Disk-backed (not tmpfs): survives a VM reset, so the last START with no DONE names the
# cell that hung the VM.
BREADCRUMB="/opt/starving-grid-breadcrumb.log"

arm_watchdog() {
    # Arm the livelock watchdog (harness/watchdog.sh) in system.slice before any cell:
    # swap=off protected-LLM cells can thrash so hard the whole VM hangs, and run.sh's own
    # timeout can't be scheduled to recover. It must stay schedulable and must not itself be
    # an OOM victim: CPUWeight/MemoryMin keep it running, OOMScoreAdjust=-900 protects it from
    # the kernel killer and earlyoom, and ManagedOOMPreference=avoid deprioritises it for
    # oomd (which ignores oom_score_adj) when oomd monitors system.slice. This is how the
    # grid_v3 watchdog actually ran. run.sh sets the cap live (180s swap=off, 270s swap=on).
    # ALWAYS (re)start it from THIS checkout's watchdog.sh: a watchdog left running by an
    # earlier batch may be older code — on the VM the grid_v3 one still had the stale-clock bug
    # this re-run exists to remove — so never "keep" an existing one.
    systemctl stop starving-watchdog.service 2>/dev/null || true
    systemctl reset-failed starving-watchdog.service 2>/dev/null || true
    echo 180 > /run/starving-watchdog.cap 2>/dev/null || true
    if systemd-run --unit=starving-watchdog --slice=system.slice --collect \
            -p MemoryMin=32M -p CPUWeight=1000 -p OOMScoreAdjust=-900 \
            -p ManagedOOMPreference=avoid \
            /bin/bash "${SCRIPT_DIR}/watchdog.sh" >/dev/null 2>&1; then
        echo "[grid_lib] livelock watchdog armed (system.slice)."
        trap 'systemctl stop starving-watchdog.service 2>/dev/null || true' EXIT
    else
        echo "[grid_lib] WARNING: could not arm watchdog — swap=off cells may hang the VM."
    fi
}

# Count existing VALID rows for a cell key (manager,protection,attack,swap,topology) in OUT.
# Only valid=1 rows (column 17) count toward the quota — otherwise a cell whose repeats were
# all invalid (weights uncharged, mlock <80%, memory.min ineffective, earlyoom failed) would
# be treated as done and never re-run.
rows_done() {
    local key="$1"
    [[ -f "${OUT}" ]] || { echo 0; return; }
    awk -F, -v k="${key}" 'NR>1 { if ($1","$2","$3","$4","$5 == k && $17 == 1) n++ } END{print n+0}' "${OUT}"
}

run_cell() {  # manager protection attack swap topology
    local m="$1" p="$2" a="$3" s="$4" t="$5"
    local key="${m},${p},${a},${s},${t}"
    # Documented exclusion — the MANY-hog x swap=on cells are UNMEASURABLE for every manager
    # EXCEPT oomd/both. Mechanism (empirically confirmed on oomd,none,many,on,victim_only and
    # earlyoom,none,many,on): with swap on, the DIMVA many-hog attack respawns 64 MB children
    # faster than any PER-PROCESS killer can reap them. The kernel OOM killer and earlyoom kill
    # ONE process at a time, so they never relieve the pressure; the box thrashes and sshd is
    # starved. oomd under victim_only shares the fate (it does not monitor the user.slice
    # attacker). Only oomd/both resolves it, via its atomic cgroup.kill.
    # These cells are SKIPPED — no rows are written. The host-DoS behaviour is a QUALITATIVE
    # finding, with its real evidence, in results/control/host-dos-finding.md (2 cells actually
    # observed). We do NOT synthesize rows for cells we did not run: that would be extrapolated
    # data counted as measured (review blocker on 2cc7dab).
    if [[ "${a}" == "many" && "${s}" == "on" ]] && ! { [[ "${m}" == "oomd" && "${t}" == "both" ]]; }; then
        echo "[grid_lib] skip (excluded, unmeasurable many-hog swap=on for per-process killers; qualitative finding in results/control/host-dos-finding.md): ${key}"
        return
    fi
    local have; have="$(rows_done "${key}")"
    local need=$(( REPEATS - have ))
    if (( need <= 0 )); then echo "[grid_lib] skip (done ${have}/${REPEATS}): ${key}"; return; fi
    echo "[grid_lib] cell ${key} — have ${have}, running ${need} more"
    [[ "${DRY_RUN}" == "1" ]] && return
    local topo_arg=()
    [[ "${t}" != "na" ]] && topo_arg=(--topology "${t}")
    echo "$(date +%s) START ${key}" >> "${BREADCRUMB}" 2>/dev/null || true
    # ${RUN_EXTRA[@]+...}: expands to nothing (not an unbound-variable error) when unset.
    "${SCRIPT_DIR}/run.sh" --manager "${m}" --protection "${p}" --attack "${a}" \
        --swap "${s}" "${topo_arg[@]}" --repeats "${need}" --timeout "${TIMEOUT}" --out "${OUT}" \
        ${RUN_EXTRA[@]+"${RUN_EXTRA[@]}"}
    echo "$(date +%s) DONE  ${key}" >> "${BREADCRUMB}" 2>/dev/null || true
}
