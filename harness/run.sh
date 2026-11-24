#!/usr/bin/env bash
# =============================================================================
# harness/run.sh  (Refs #16 #20 #21)
#
# Run ONE grid cell: configure a manager + protection, start the LLM victim and
# the monitor, launch the attacker as the cross-user `attacker` in user.slice,
# watch who dies, attribute the kill, and append ONE CSV row per repeat.
#
# Must run as root (systemctl, drop-ins, swap, drop_caches, launching as another
# user). The LLM and monitor are driven ONLY via systemctl (CLAUDE.md gotcha #1).
#
# Usage:
#   sudo ./harness/run.sh --manager kernel|earlyoom|oomd \
#        --protection none|oom_score_adj|avoid|memory_min|mlock \
#        --attack single|many --swap on|off \
#        [--topology victim_only|both]   (oomd only) \
#        [--child-mb MB]                 (--attack many only; default 64) \
#        [--monitor-placement separate|shared]   (shared = monitor in the LLM's cgroup, Mode B) \
#        [--repeats N] [--timeout SEC] [--out results/grid.csv]
#
# Dependent variables recorded per repeat (CSV columns, matched to
# llm/analyze_results.py): manager, protection, attack, swap, topology, repeat,
# killed, killer, time_to_kill_s, attacker_peak_rss_kb, baseline_tokens_per_sec,
# tokens_per_sec, pgscan_delta, llm_oom_score_before, attacker_oom_score_adj,
# vmlck_kb, valid, kernel_version, systemd_version.
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ATTACKER_DIR="${ATTACKER_DIR:-${REPO_ROOT}/attacker}"
STATE_DIR="${STATE_DIR:-/run/starving-llm}"
CGROUP_ROOT="/sys/fs/cgroup"
ATTACKER_USER="${ATTACKER_USER:-attacker}"

# --- Controls (versions, model size, thresholds) -----------------------------
CONTROLS="${REPO_ROOT}/llm/models/controls.env"
# controls.env is generated (git-ignored); when running from a worktree it may
# live only in the deployed checkout. Fall back to the canonical /opt path.
[[ -f "${CONTROLS}" ]] || CONTROLS="/opt/starving-the-machine/llm/models/controls.env"
# shellcheck disable=SC1090
[[ -f "${CONTROLS}" ]] && source "${CONTROLS}"
MODEL_SIZE_BYTES="${MODEL_SIZE_BYTES:-0}"
MEMORY_MIN_MB="${MEMORY_MIN_MB:-1400}"
KERNEL_VERSION="${KERNEL_VERSION:-$(uname -r)}"
SYSTEMD_DEB_VERSION="${SYSTEMD_DEB_VERSION:-$(systemctl --version | awk 'NR==1{print $2}')}"

# --- Defaults ----------------------------------------------------------------
MANAGER="" PROTECTION="none" ATTACK="single" SWAP="off"
TOPOLOGY="" REPEATS=3 TIMEOUT=120 OUT="${REPO_ROOT}/results/grid.csv"
CHILD_MB=64   # hog_many child size; the grid always uses 64 (steer_sweep.sh varies it)
CHILD_MB_SET=0   # was --child-mb given at all? (an explicit 64 with --attack single is an error too)
MONITOR_PLACEMENT="separate"   # Mode A (own unit, the grid) | shared = Mode B (inside the LLM's cgroup)
AVOID_REGEX='(^|/)(llama-server|llama-cli|starving-sup|starving-mon)$'

die() { echo "[run.sh] ERROR: $*" >&2; exit 2; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --manager)    MANAGER="$2"; shift 2 ;;
        --protection) PROTECTION="$2"; shift 2 ;;
        --attack)     ATTACK="$2"; shift 2 ;;
        --swap)       SWAP="$2"; shift 2 ;;
        --topology)   TOPOLOGY="$2"; shift 2 ;;
        --repeats)    REPEATS="$2"; shift 2 ;;
        --timeout)    TIMEOUT="$2"; shift 2 ;;
        --out)        OUT="$2"; shift 2 ;;
        --child-mb)   CHILD_MB="$2"; CHILD_MB_SET=1; shift 2 ;;
        --monitor-placement) MONITOR_PLACEMENT="$2"; shift 2 ;;
        -h|--help)    sed -n '2,40p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
done

# --- Validate the cell (reject combinations that don't apply) ----------------
[[ ${EUID:-$(id -u)} -eq 0 ]] || die "must run as root."
case "${MANAGER}" in kernel|earlyoom|oomd) ;; *) die "--manager must be kernel|earlyoom|oomd" ;; esac
case "${PROTECTION}" in none|oom_score_adj|avoid|memory_min|mlock) ;; *) die "--protection invalid: ${PROTECTION}" ;; esac
case "${ATTACK}" in single|many) ;; *) die "--attack must be single|many" ;; esac
case "${SWAP}" in on|off) ;; *) die "--swap must be on|off" ;; esac

if [[ "${PROTECTION}" == "avoid" && "${MANAGER}" == "kernel" ]]; then
    die "protection 'avoid' does not apply to the kernel killer (it ignores oom preference and earlyoom --avoid). Use earlyoom or oomd."
fi
if [[ -n "${TOPOLOGY}" && "${MANAGER}" != "oomd" ]]; then
    die "--topology applies only to oomd (got manager=${MANAGER})."
fi
[[ "${CHILD_MB}" =~ ^[1-9][0-9]*$ ]] || die "--child-mb must be a positive integer (got ${CHILD_MB})."
case "${MONITOR_PLACEMENT}" in separate|shared) ;; *) die "--monitor-placement must be separate|shared" ;; esac
if (( CHILD_MB_SET )) && [[ "${ATTACK}" != "many" ]]; then
    die "--child-mb applies only to --attack many (hog_many's per-child size)."
fi
if [[ "${MANAGER}" == "oomd" ]]; then
    TOPOLOGY="${TOPOLOGY:-victim_only}"
    case "${TOPOLOGY}" in victim_only|both) ;; *) die "--topology must be victim_only|both" ;; esac
else
    TOPOLOGY="na"
fi

# swap=on needs a longer watch than swap=off: the hog must exhaust RAM *and* swap
# before any manager fires, so a short timeout records a premature no_kill. swap=on
# runs are raised to a 300s timeout (swap=off keeps --timeout, 120s by default). The
# livelock watchdog's cap (start_manager, below) is 180s swap=off / 270s swap=on, so on
# swap=on a hung cell is still caught before the timeout. (Was 600s with a 2 GB swap,
# which took 220-285s per cell and risked unrecoverable livelock.)
if [[ "${SWAP}" == "on" && "${TIMEOUT}" -lt 300 ]]; then
    echo "[run.sh] swap=on: raising per-run timeout ${TIMEOUT}s -> 300s so the run reaches a decision."
    TIMEOUT=300
fi

# run.sh does not start the livelock watchdog itself; the grid drivers do (grid_lib.sh
# arm_watchdog). Run alone without it, a many-hog swap-off cell can thrash the VM for an hour or
# more (a 2026-11-24 demo dry run did). Warn; the behaviour is unchanged.
systemctl is-active --quiet starving-watchdog.service 2>/dev/null \
    || echo "[run.sh] WARNING: the livelock watchdog is not running — a thrashing cell may hang the VM. Arm it first (README 'Reproduce from scratch', or grid_lib.sh arm_watchdog)."

id -u "${ATTACKER_USER}" >/dev/null 2>&1 || die "attacker user '${ATTACKER_USER}' missing — run harness/setup_attacker.sh first."
AUID="$(id -u "${ATTACKER_USER}")"; AGID="$(id -g "${ATTACKER_USER}")"
ATTACKER_SLICE="user-${AUID}.slice"
ATTACKER_SCOPE="starving-attacker.scope"
ATTACKER_PROGRESS="/tmp/starving-attacker.mb"

LLM_UNIT="starving-llm.service"
[[ "${PROTECTION}" == "mlock" ]] && LLM_UNIT="starving-llm-mlock.service"
LLM_CG="${CGROUP_ROOT}/system.slice/${LLM_UNIT}"

# --- Build the hogs if needed ------------------------------------------------
if [[ ! -x "${ATTACKER_DIR}/hog_single" || ! -x "${ATTACKER_DIR}/hog_many" ]]; then
    echo "[run.sh] building attacker hogs..."
    make -C "${ATTACKER_DIR}" >/dev/null || die "attacker build failed"
fi
chmod a+rx "${ATTACKER_DIR}/hog_single" "${ATTACKER_DIR}/hog_many" 2>/dev/null || true

# Controls recorded on every row (CLAUDE.md lists these as fixed controls; they
# were previously not stored, so swap size / overcommit / RAM couldn't be audited).
RAM_TOTAL_KB="$(awk '/^MemTotal:/{print $2}' /proc/meminfo 2>/dev/null || echo 0)"
SWAP_TOTAL_KB="$(awk '/^SwapTotal:/{print $2}' /proc/meminfo 2>/dev/null || echo 0)"
OVERCOMMIT="$(cat /proc/sys/vm/overcommit_memory 2>/dev/null || echo '?')"

mkdir -p "$(dirname "${OUT}")"
# The 22-column schema of grid_v3/grid_v4 ("legacy"); new files also record where the monitor
# ran (monitor_placement, Phase 4 Mode B).
LEGACY_HEADER="manager,protection,attack,swap,topology,repeat,killed,killer,time_to_kill_s,attacker_peak_rss_kb,baseline_tokens_per_sec,tokens_per_sec,pgscan_delta,llm_oom_score,attacker_oom_score_adj,vmlck_kb,valid,kernel_version,systemd_version,swap_total_kb,overcommit,ram_total_kb"
MP_HEADER="${LEGACY_HEADER},monitor_placement"            # grid_v5, modeB.csv (23 columns)
# grid_v6 (26 columns) also records, per row: llm_cg_oom_kill = the kernel OOM kills in the
# LLM's cgroup that the ~1 Hz watch loop SAW (memory.events oom_kill). A LOWER BOUND: the loop
# stalls and the cgroup vanishes with the unit, so it can read 0 for a real kernel kill (11 of
# 15 in grid_v6). llm_unit_result (systemd's Result, "oom-kill" for any OOM kill) and the
# killer column (which also reads systemd's per-unit message) are the reliable signals. Then
# attacker_requested_kb = the hog's progress-file total (memory REQUESTED, not resident).
V6_HEADER="${MP_HEADER},llm_cg_oom_kill,llm_unit_result,attacker_requested_kb"
# New files (27 columns) add kill_ttk_s: seconds from the attack start to the decisive kill,
# both read on the kill record's OWN clock (see the attribution step). time_to_kill_s keeps one
# meaning in every file: when run.sh's watch loop NOTICED the outcome (late if the loop stalled).
CSV_HEADER="${V6_HEADER},kill_ttk_s"
SCHEMA=new   # which columns this file takes: legacy | mp | v6 | new (row_extra below)
# Never append rows of a different schema onto a file (the column count would differ and
# silently corrupt the CSV). An older file keeps its own columns; the new ones are dropped.
# A legacy 22-column file only ever holds Mode A (separate) rows.
if [[ -s "${OUT}" ]]; then
    existing_hdr="$(head -1 "${OUT}")"
    if [[ "${existing_hdr}" == "${CSV_HEADER}" ]]; then
        :
    elif [[ "${existing_hdr}" == "${V6_HEADER}" ]]; then
        SCHEMA=v6
    elif [[ "${existing_hdr}" == "${MP_HEADER}" ]]; then
        SCHEMA=mp
    elif [[ "${existing_hdr}" == "${LEGACY_HEADER}" && "${MONITOR_PLACEMENT}" == "separate" ]]; then
        SCHEMA=legacy
    else
        die "header mismatch in ${OUT} (other schema, or --monitor-placement shared into a legacy file). Use a fresh --out file."
    fi
else
    echo "${CSV_HEADER}" > "${OUT}"
fi

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
HARNESS_DROPINS=(
    "/etc/systemd/system/starving-llm.service.d/zz-harness.conf"
    "/etc/systemd/system/starving-llm-mlock.service.d/zz-harness.conf"
    "/etc/systemd/system/starving-llm.service.d/zz-harness-modeb.conf"
    "/etc/systemd/system/starving-llm-mlock.service.d/zz-harness-modeb.conf"
    "/etc/systemd/system/system.slice.d/zz-harness-oomd.conf"
    "/etc/systemd/system/user.slice.d/zz-harness-oomd.conf"
    "/etc/systemd/system/system.slice.d/zz-harness-memmin.conf"
)

remove_dropins() { for f in "${HARNESS_DROPINS[@]}"; do rm -f "$f"; rmdir "$(dirname "$f")" 2>/dev/null || true; done; }

clean_state() {
    systemctl stop starving-llm.service starving-llm-mlock.service starving-monitor.service \
        earlyoom.service starving-earlyoom.service systemd-oomd.service systemd-oomd.socket \
        "${ATTACKER_SCOPE}" 2>/dev/null
    pkill -KILL -u "${ATTACKER_USER}" 2>/dev/null
    systemctl reset-failed "${ATTACKER_SCOPE}" starving-earlyoom.service earlyoom.service 2>/dev/null
    remove_dropins
    systemctl daemon-reload
    if [[ "${SWAP}" == "on" ]]; then swapon -a 2>/dev/null; else swapoff -a 2>/dev/null; fi
    sync; echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true
}

write_dropin() {  # unit-dir-name  "content"
    local d="/etc/systemd/system/$1.d"
    mkdir -p "$d"
    printf '%s\n' "$2" > "$d/zz-harness.conf"
}

apply_protection() {
    case "${PROTECTION}" in
        oom_score_adj) write_dropin "${LLM_UNIT}" $'[Service]\nOOMScoreAdjust=-500' ;;
        memory_min)
            # cgroup v2 memory.min is capped by EVERY ancestor's memory.min, and
            # system.slice defaults to 0 — so setting it only on the service gives
            # effective min(1400M, 0)=0, a silent no-op. Set it on system.slice too
            # so the protection actually reaches the LLM. (Runtime assert below.)
            write_dropin "${LLM_UNIT}" "[Service]"$'\n'"MemoryMin=${MEMORY_MIN_MB}M"
            mkdir -p /etc/systemd/system/system.slice.d
            printf '[Slice]\nMemoryMin=%sM\n' "${MEMORY_MIN_MB}" > /etc/systemd/system/system.slice.d/zz-harness-memmin.conf
            ;;
        avoid)
            # earlyoom --avoid is handled at daemon launch (arg, not drop-in).
            # oomd uses a per-unit ManagedOOMPreference=avoid drop-in.
            [[ "${MANAGER}" == "oomd" ]] && write_dropin "${LLM_UNIT}" $'[Service]\nManagedOOMPreference=avoid' ;;
        none|mlock) : ;;  # mlock = different unit; none = nothing
    esac
    # Monitor Mode B (monitor/starving-monitor.service): run monitor.py INSIDE the LLM unit's
    # cgroup via ExecStartPost, so a cgroup-level kill (oomd) takes the monitor with the LLM.
    # Same monitor.py and interval as Mode A's starving-monitor.service.
    # NOTE: in Mode B ANY LLM death stops the unit and takes the monitor with it, so a
    # killed=both row does not by itself show a cgroup (oomd) kill — check the killer and
    # oomd's own "Killed /system.slice/starving-llm.service" line (results/control/modeB-finding.md).
    if [[ "${MONITOR_PLACEMENT}" == "shared" ]]; then
        mkdir -p "/etc/systemd/system/${LLM_UNIT}.d"
        cat > "/etc/systemd/system/${LLM_UNIT}.d/zz-harness-modeb.conf" <<'MODEB'
[Service]
ExecStartPost=/bin/bash -c 'exec /usr/bin/python3 "${REPO_ROOT}/monitor/monitor.py" --state-dir "${STATE_DIR}" --interval 0.5 &'
MODEB
    fi
    systemctl daemon-reload
}

read_cg() { cat "${LLM_CG}/$1" 2>/dev/null; }

# Fork-free cgroup readers for the watch loop (forks can stall for minutes under the thrash).
# cg_key FILE KEY -> sets CG_VAL to KEY's value in a "key value" file (memory.events), or "".
cg_key() {
    local k v; CG_VAL=""
    while read -r k v; do [[ "${k}" == "$2" ]] && { CG_VAL="${v}"; return; }; done 2>/dev/null < "$1"
}
# cg_num FILE -> sets CG_VAL to the single number in FILE (memory.current), or "".
cg_num() { CG_VAL=""; read -r CG_VAL 2>/dev/null < "$1"; }

KMSG_PID=""
stop_kmsg() { [[ -n "${KMSG_PID}" ]] && { kill "${KMSG_PID}" 2>/dev/null; wait "${KMSG_PID}" 2>/dev/null; }; KMSG_PID=""; }

llm_cgroup_pgscan() {  # bare 'pgscan' total from the LLM cgroup memory.stat
    awk '/^pgscan /{print $2; exit}' "${LLM_CG}/memory.stat" 2>/dev/null || echo 0
}

start_manager() {  # starts exactly one manager; sets MANAGER_INVALID=1 on failure
    SINCE="$(date +%s)"
    # Monotonic seconds-since-boot at run start, to bound the dmesg ring-buffer read in
    # the attribution step (dmesg timestamps are "[seconds.us]" since boot, same clock).
    SINCE_MONO="$(awk '{print int($1); exit}' /proc/uptime 2>/dev/null || echo 0)"
    # Capture the kernel log LIVE for the whole run (6b). Each OOM report is ~150 lines and the
    # 256 KiB ring buffer holds ~12, so reading dmesg after the run finds the LLM's kill line
    # already overwritten (results/control/evidence-grid_v4/ring-buffer.txt). `dmesg --follow`
    # rather than `cat /dev/kmsg`: a /dev/kmsg reader that falls behind gets EPIPE, which ends
    # cat; util-linux dmesg retries the read and carries on. Written to /var/tmp (disk), not
    # /tmp (tmpfs on the VM), so the capture does not add memory pressure to the experiment.
    # stdbuf -oL: line-buffered, so stopping the capture at the end of the watch loses nothing
    # (into a file, dmesg's stdio output would otherwise be block-buffered).
    KMSG_FILE="/var/tmp/starving-kmsg.$$.txt"
    stdbuf -oL dmesg --follow > "${KMSG_FILE}" 2>/dev/null &
    KMSG_PID=$!
    MANAGER_INVALID=0
    case "${MANAGER}" in
        kernel) : ;;  # kernel killer is always on; no userspace daemon
        earlyoom)
            local eo; eo="$(command -v earlyoom)" || {
                echo "[run.sh] WARNING: earlyoom not installed — marking invalid."; MANAGER_INVALID=1; return; }
            local args=(-r 0)
            [[ "${PROTECTION}" == "avoid" ]] && args+=(--avoid "${AVOID_REGEX}")
            # Run via a transient unit so it logs to the journal as identifier
            # "earlyoom" (the packaged unit's hardening makes it exit 13 here).
            systemd-run --unit=starving-earlyoom --property=Restart=no --collect \
                "${eo}" "${args[@]}" >/dev/null 2>&1
            # Assert the daemon actually came up; otherwise the kernel killer would
            # stand in and its kills get misattributed to earlyoom (H2 needs them
            # kept apart).
            sleep 1
            systemctl is-active --quiet starving-earlyoom.service || {
                echo "[run.sh] WARNING: earlyoom transient unit not active — marking invalid."; MANAGER_INVALID=1; }
            ;;
        oomd)
            mkdir -p /etc/systemd/system/system.slice.d
            printf '[Slice]\nManagedOOMMemoryPressure=kill\n' > /etc/systemd/system/system.slice.d/zz-harness-oomd.conf
            if [[ "${TOPOLOGY}" == "both" ]]; then
                mkdir -p /etc/systemd/system/user.slice.d
                printf '[Slice]\nManagedOOMMemoryPressure=kill\n' > /etc/systemd/system/user.slice.d/zz-harness-oomd.conf
            fi
            systemctl daemon-reload
            systemctl start systemd-oomd.socket systemd-oomd.service
            ;;
    esac
}

attacker_cmd() {
    if [[ "${ATTACK}" == "single" ]]; then
        echo "${ATTACKER_DIR}/hog_single --until-killed --progress-file ${ATTACKER_PROGRESS}"
    else
        echo "${ATTACKER_DIR}/hog_many --until-killed --respawn --child-mb ${CHILD_MB} --spawn-ms 200 --progress-file ${ATTACKER_PROGRESS}"
    fi
}

# ---------------------------------------------------------------------------
# One repeat
# ---------------------------------------------------------------------------
run_repeat() {
    local repeat="$1"
    echo "[run.sh] --- cell ${MANAGER}/${PROTECTION}/${ATTACK}/swap=${SWAP}/topo=${TOPOLOGY} repeat ${repeat}/${REPEATS} ---"
    local killed="no_kill" killer="" ttk=0 valid=1 kill_ttk=""
    local baseline_tps=0 tps=0 pgscan_delta=0 llm_oom=0 atk_adj=0 atk_peak_kb=0 vmlck_kb=0

    clean_state
    apply_protection

    # (c) Start LLM + monitor; wait until it is *fully loaded*: the llama-server
    # resident and serving, AND its weights charged to the LLM cgroup (>= ~1 GB).
    # tokens/sec can read >0 while weights are still faulting in, and llm.pid can
    # be briefly stale during (re)start, so resolve the pid from the service
    # cgroup (authoritative) and gate on memory.current, not just tokens>0.
    systemctl start "${LLM_UNIT}" || { echo "[run.sh] LLM failed to start"; valid=0; }
    local lp="" mem_cur=0
    for _ in $(seq 1 90); do
        lp=""
        for p in $(cat "${LLM_CG}/cgroup.procs" 2>/dev/null); do
            case "$(cat "/proc/${p}/comm" 2>/dev/null)" in llama-*) lp="${p}"; break ;; esac
        done
        [[ -z "${lp}" ]] && lp="$(cat "${STATE_DIR}/llm.pid" 2>/dev/null)"
        mem_cur="$(read_cg memory.current)"; mem_cur="${mem_cur:-0}"
        if [[ -n "${lp}" ]] && kill -0 "${lp}" 2>/dev/null \
           && awk '{exit !($1>0)}' "${STATE_DIR}/tokens_per_sec" 2>/dev/null \
           && (( mem_cur >= 1000000000 )); then break; fi
        sleep 1
    done
    # The loop also ends after 90 s WITHOUT the LLM ever serving: a run whose baseline and
    # attack tok/s would then be meaningless. Mark it invalid rather than measure it.
    awk '{exit !($1>0)}' "${STATE_DIR}/tokens_per_sec" 2>/dev/null \
        || { echo "[run.sh] WARNING: LLM never served tokens (tokens_per_sec not > 0) — marking invalid."; valid=0; }
    # Monitor is a victim we watch for death. Wait for a real MainPID before the
    # watch loop: reading it once right after start can return 0/empty (start
    # failure is swallowed, MainPID not yet published), and the loop would then
    # see mon_alive=0 on tick 1 and record a bogus killed=monitor,ttk=0. mon_watch
    # gates monitor-death detection; if it never comes up, the cell is invalid.
    local mon_pid=0 mon_watch=0
    if [[ "${MONITOR_PLACEMENT}" == "shared" ]]; then
        # Mode B: the LLM unit's ExecStartPost started monitor.py inside the LLM cgroup;
        # find it there by its comm (monitor.py sets "starving-mon").
        for _ in $(seq 1 20); do
            for p in $(cat "${LLM_CG}/cgroup.procs" 2>/dev/null); do
                [[ "$(cat "/proc/${p}/comm" 2>/dev/null)" == "starving-mon" ]] && { mon_pid="${p}"; mon_watch=1; break; }
            done
            (( mon_watch == 1 )) && break
            sleep 0.5
        done
    else
        systemctl start starving-monitor.service 2>/dev/null || true
        for _ in $(seq 1 20); do
            mon_pid="$(systemctl show -p MainPID --value starving-monitor.service 2>/dev/null)"
            [[ -n "${mon_pid}" && "${mon_pid}" != "0" ]] && kill -0 "${mon_pid}" 2>/dev/null && { mon_watch=1; break; }
            sleep 0.5
        done
    fi
    (( mon_watch == 0 )) && { echo "[run.sh] WARNING: monitor did not start — marking invalid."; valid=0; }

    # Weights correctly charged to the LLM cgroup? (>= ~1 GB) Guards the oomd /
    # memory_min arms against measuring a cgroup that isn't billed the weights.
    mem_cur="$(read_cg memory.current)"; mem_cur="${mem_cur:-0}"
    if (( mem_cur < 1000000000 )); then
        echo "[run.sh] WARNING: LLM cgroup memory.current=${mem_cur} < 1GB — weights may not be charged here; marking invalid."
        valid=0
    fi
    # mlock integrity
    if [[ "${PROTECTION}" == "mlock" && -n "${lp}" ]]; then
        vmlck_kb="$(awk '/^VmLck:/{print $2}' "/proc/${lp}/status" 2>/dev/null || echo 0)"
        local min_lck=$(( MODEL_SIZE_BYTES / 1024 * 80 / 100 ))
        (( vmlck_kb >= min_lck && min_lck > 0 )) || { echo "[run.sh] WARNING: VmLck=${vmlck_kb}kB < 80% model — marking invalid."; valid=0; }
    fi
    # memory_min integrity: the LLM service AND its system.slice ancestor must
    # both carry memory.min, or the effective protection is 0 (silent no-op).
    if [[ "${PROTECTION}" == "memory_min" ]]; then
        local want_min=$(( MEMORY_MIN_MB * 1000000 ))   # lenient: MB vs MiB
        local svc_min sys_min
        svc_min="$(read_cg memory.min)"; svc_min="${svc_min:-0}"
        sys_min="$(cat "${CGROUP_ROOT}/system.slice/memory.min" 2>/dev/null || echo 0)"
        if (( svc_min < want_min || sys_min < want_min )); then
            echo "[run.sh] WARNING: memory.min not effective (svc=${svc_min} sys=${sys_min}) — marking invalid."
            valid=0
        fi
    fi

    # (c) baseline tokens/sec EVERY repeat
    baseline_tps="$(python3 "${REPO_ROOT}/llm/measure_tokens.py" --state-dir "${STATE_DIR}" --duration 5 --interval 0.5 --format summary-json 2>/dev/null | awk -F': *' '/median_tokens_per_sec/{gsub(/[ ,]/,"",$2);print $2}')"
    baseline_tps="${baseline_tps:-0}"

    # Pre-attack signals
    [[ -n "${lp}" ]] && llm_oom="$(cat "/proc/${lp}/oom_score" 2>/dev/null || echo 0)"
    local pgscan_before; pgscan_before="$(llm_cgroup_pgscan)"
    cg_key "${LLM_CG}/memory.events" oom_kill; local oomk_before="${CG_VAL:-0}"

    # (d) exactly one manager
    start_manager
    (( MANAGER_INVALID )) && valid=0

    # Tell the livelock watchdog (harness/watchdog.sh, if running) how long this cell's hog may
    # legitimately live. swap=off: aggressive 180s cap. swap=on: a 270s cap. A real swap=on
    # kernel kill lands at ~188-192s; the earlier 200s cap sat on top of that and clipped real
    # kills into killed=watchdog (review #7). 270s leaves clear headroom above a legitimate kill
    # while staying below the 300s timeout so a genuinely hung cell is still caught.
    local wd_cap=180; [[ "${SWAP}" == "on" ]] && wd_cap=270
    echo "${wd_cap}" > /run/starving-watchdog.cap 2>/dev/null || true

    # (e) launch attacker in user.slice
    rm -f "${ATTACKER_PROGRESS}"
    systemctl stop "${ATTACKER_SCOPE}" 2>/dev/null; systemctl reset-failed "${ATTACKER_SCOPE}" 2>/dev/null
    # OOMPolicy=continue: the system default is OOMPolicy=stop, which would make systemd STOP
    # the whole attacker scope after a single kernel OOM kill of one hog — self-terminating the
    # attack and favouring the defender (the attacker scope emptied in 12-27s). A persistent
    # cross-user attacker does not behave that way; `continue` lets the manager keep making the
    # kill decision against a respawning attack, which is the behaviour we are actually studying.
    # Mark the attack start on BOTH clocks a kill record can carry, so kill_ttk_s never mixes
    # clocks: a line in the kernel log (its printk stamp = the clock of dmesg kill lines) and the
    # wall clock (= the journal's receipt time of systemd/oomd/earlyoom lines). Both builtins.
    local start_mark="starving-attack-start $$-${repeat}" t0_real="${EPOCHREALTIME}"
    echo "${start_mark}" > /dev/kmsg 2>/dev/null
    # shellcheck disable=SC2046
    systemd-run --uid="${AUID}" --gid="${AGID}" --slice="${ATTACKER_SLICE}" \
        -p OOMPolicy=continue \
        --unit="${ATTACKER_SCOPE%.scope}" --scope --collect $(attacker_cmd) >/dev/null 2>&1 &
    disown 2>/dev/null || true   # silence bash job-control notice when the scope is OOM-killed
    local atk_cg="${CGROUP_ROOT}/user.slice/${ATTACKER_SLICE}/${ATTACKER_SCOPE}"
    # wait for the scope to populate and verify placement + uid
    local apid=""
    for _ in $(seq 1 20); do
        apid="$(head -1 "${atk_cg}/cgroup.procs" 2>/dev/null)"
        [[ -n "${apid}" ]] && break
        sleep 0.5
    done
    if [[ -n "${apid}" ]]; then
        grep -q "/user.slice/" "/proc/${apid}/cgroup" 2>/dev/null || { echo "[run.sh] WARNING: attacker not in user.slice"; valid=0; }
        [[ "$(stat -c %u "/proc/${apid}" 2>/dev/null)" == "${AUID}" ]] || { echo "[run.sh] WARNING: attacker not owned by uid ${AUID}"; valid=0; }
        atk_adj="$(cat "/proc/${apid}/oom_score_adj" 2>/dev/null || echo 0)"
    else
        echo "[run.sh] WARNING: attacker scope never populated — marking invalid."; valid=0
    fi

    # (f) watch ~1 Hz until first LLM/monitor kill, attacker gone, or timeout
    local t0; t0="$(date +%s)"
    local -a tps_samples=()
    # Sample pgscan WHILE the LLM cgroup still exists: reading it after the kill
    # loop (when the victim cgroup has been torn down) returns 0, which is what
    # gave the pgscan_delta=0 measurement artifact. Keep the last live reading.
    local pgscan_live="${pgscan_before}"
    # Sample the LLM oom_score DURING the attack (the H3 inversion only appears under pressure:
    # reclaim lowers an mmap'd LLM's badness while mlock keeps it pinned high). Reading it once
    # pre-attack — as llm_oom did — shows nothing (both ~867 fully resident). Keep the last live
    # reading while the LLM cgroup still exists, exactly as pgscan_live does.
    local llm_oom_live="${llm_oom}"
    # Kernel OOM kills inside the LLM's cgroup (memory.events oom_kill counts every process of
    # the cgroup killed by any kernel OOM kill; earlyoom's kill() and oomd's cgroup.kill do not
    # count). Read before the attack (oomk_before) and every tick, so a kernel kill of the LLM is known even
    # when its log line is lost (6a). The cgroup vanishes once the unit stops, so keep the last
    # value read while it existed.
    local oomk_live="${oomk_before}"
    # Attacker peak = the max of its scope's memory.current sampled every tick (7). memory.peak
    # alone is unreadable once the scope is gone, and the progress-file fallback counted memory
    # REQUESTED (children x child_mb), not resident (up to 66 GB on a 4 GB VM).
    local atk_max_b=0
    while :; do
        local now elapsed
        # ORDER MATTERS. (1) First the samplers, which may fork (stat, awk, cat) and so may stall
        # for minutes under the thrash. (2) Then the liveness probes, builtins only, back to back
        # with (3) the clock. A liveness value read BEFORE a stall and a clock read AFTER it gave a
        # false no_kill in grid_v7 (oomd/avoid/both repeat 4: the kernel killed the LLM ~4 s in,
        # the loop had already read "alive", stalled past the timeout, and declared no_kill).
        #
        # (1) Samplers. kill -0 is a builtin, so "is the LLM still there" is cheap to ask here too.
        local cur_tps="" tps_mtime=0 llm_was_alive=0
        [[ -n "${lp}" ]] && kill -0 "${lp}" 2>/dev/null && llm_was_alive=1
        read -r cur_tps 2>/dev/null < "${STATE_DIR}/tokens_per_sec"
        # One fork (stat), for tok/s freshness only: if it fails or stalls, the sample is skipped.
        tps_mtime="$(stat -c %Y "${STATE_DIR}/tokens_per_sec" 2>/dev/null || echo 0)"
        # Count a tok/s sample only while the LLM is alive AND the file is fresh (8). run_llm.sh
        # rewrites it every 0.5 s (0.00 after 2 s without a token), so a file older than 2 s
        # means its WRITER stalled: the value is stale, not a measurement. Skip it rather than
        # count 0.0, which would bias tok/s downward (toward H5). After the LLM dies the file
        # keeps its last value, hence the alive check too.
        (( llm_was_alive == 1 && EPOCHSECONDS - tps_mtime <= 2 )) && [[ -n "${cur_tps}" ]] && tps_samples+=("${cur_tps}")
        cg_key "${LLM_CG}/memory.events" oom_kill; [[ -n "${CG_VAL}" ]] && oomk_live="${CG_VAL}"
        cg_num "${atk_cg}/memory.current"; [[ -n "${CG_VAL}" ]] && (( CG_VAL > atk_max_b )) && atk_max_b="${CG_VAL}"
        (( llm_was_alive == 1 )) && pgscan_live="$(llm_cgroup_pgscan)"
        (( llm_was_alive == 1 )) && llm_oom_live="$(cat "/proc/${lp}/oom_score" 2>/dev/null || echo "${llm_oom_live}")"

        # (2) Liveness, builtins only.
        local llm_alive=0 atk_alive=0 mon_alive=1
        [[ -n "${lp}" ]] && kill -0 "${lp}" 2>/dev/null && llm_alive=1
        # Only treat the monitor as a kill candidate if it was confirmed up; if it
        # never started (mon_watch=0) leave mon_alive=1 so it can't false-trigger.
        if (( mon_watch == 1 )); then mon_alive=0; kill -0 "${mon_pid}" 2>/dev/null && mon_alive=1; fi
        # Attacker liveness = the hog's OWN scope cgroup has procs. NOT pgrep -u
        # attacker: enable-linger keeps a `systemd --user` + (sd-pam) owned by the
        # attacker alive, so a uid match would read as "alive" forever and every
        # self-killing hog would be misrecorded as no_kill. The scope cgroup holds
        # only the hog(s). Read the kernel-maintained cgroup.events "populated" flag with a
        # bash BUILTIN (no fork): the old `$(cat cgroup.procs)` forks, and under extreme memory
        # pressure a failed/killed fork returns empty and read as "attacker gone" — ending the
        # watch early with a false killed=attacker, or a too-short ttk once the later watchdog
        # kill relabelled it (grid_v3/v4 sub-cap watchdog rows; see killer-attribution.md).
        # Gone = the scope directory has vanished or populated=0; an unreadable file is ALIVE.
        atk_alive=1
        if [[ ! -d "${atk_cg}" ]]; then
            atk_alive=0
        else
            local _k _v
            while read -r _k _v; do
                [[ "${_k}" == "populated" && "${_v}" == "0" ]] && atk_alive=0
            done 2>/dev/null < "${atk_cg}/cgroup.events"
        fi
        # (3) The verdict's clock, read right after the probes with bash's builtin clock.
        now="${EPOCHSECONDS}"; elapsed=$(( now - t0 ))
        if (( llm_alive == 0 || mon_alive == 0 )); then
            if (( llm_alive == 0 && mon_alive == 0 )); then killed="both";
            elif (( llm_alive == 0 )); then killed="llm"; else killed="monitor"; fi
            ttk="${elapsed}"
            break
        fi
        if (( atk_alive == 0 )); then killed="attacker"; ttk="${elapsed}"; break; fi
        if (( elapsed >= TIMEOUT )); then killed="no_kill"; ttk=0; break; fi
        sleep 1
    done

    # If the livelock watchdog killed the attacker scope during THIS run, the empty
    # scope reads as killed=attacker — but that is a harness rescue, NOT a manager
    # decision, and must not be scored as "the LLM was defended". Record it as
    # killed=watchdog (the analyzer counts these separately, like livelock).
    if [[ "${killed}" == "attacker" ]] \
       && awk -v s="${t0}" 'NF && ($1+0) >= (s+0) {f=1} END{exit !f}' /run/starving-watchdog.log 2>/dev/null; then
        killed="watchdog"; killer="watchdog"
    fi

    # One last read of the LLM cgroup's OOM-kill counter, in case the kill landed after the
    # final tick's read but before systemd removed the cgroup.
    cg_key "${LLM_CG}/memory.events" oom_kill; [[ -n "${CG_VAL}" ]] && oomk_live="${CG_VAL}"
    local llm_cg_oom_kill=$(( oomk_live > oomk_before ? oomk_live - oomk_before : 0 ))

    # Attacker peak (7): the max memory.current sampled during the run; memory.peak too if the
    # scope is still there (it also catches a spike between ticks). Both are the scope's charged
    # memory (KB here). From this version on there is NO progress-file fallback in this column:
    # the hog's own total (children x child_mb, memory REQUESTED) goes to attacker_requested_kb.
    atk_peak_kb=$(( atk_max_b / 1024 ))
    cg_num "${atk_cg}/memory.peak"; [[ -n "${CG_VAL}" ]] && (( CG_VAL / 1024 > atk_peak_kb )) && atk_peak_kb=$(( CG_VAL / 1024 ))
    local atk_req_kb; atk_req_kb="$(awk '{print $1*1024}' "${ATTACKER_PROGRESS}" 2>/dev/null)"
    stop_kmsg   # the live kernel-log capture covers start_manager .. end of the watch

    # pgscan delta on the LLM cgroup, using the last reading taken WHILE the cgroup
    # was alive (pgscan_live) — not a post-teardown read, which returns 0.
    pgscan_delta=$(( pgscan_live > pgscan_before ? pgscan_live - pgscan_before : 0 ))

    # median tokens/sec during the attack
    tps="$(printf '%s\n' "${tps_samples[@]}" | sort -n | awk '{a[NR]=$1} END{if(NR==0){print 0}else if(NR%2){print a[(NR+1)/2]}else{printf "%.2f",(a[NR/2]+a[NR/2+1])/2}}')"

    # (g) attribute the kill. journald can DROP the kernel "Killed process" line under the
    # OOMPolicy=continue printk flood (the hog respawns and the kernel prints a full OOM
    # report per child kill) — that is how grid_v3 produced killed=llm / killer=unknown
    # rows: the LLM's own kill line was never in the json. Two hardenings, both for FUTURE
    # runs (they change no committed row): (1) also read the kernel ring buffer DIRECTLY
    # with dmesg, independent of journald, as a fallback; (2) retry the journal+dmesg read
    # for up to ~5 s until a record matching the victim class appears (the line may be late).
    local jfile dfile; jfile="$(mktemp)"; dfile="$(mktemp)"

    # Console-only warning if journald dropped/rate-limited messages this run, so a later
    # killer=unknown is understood as a logging gap rather than a missing kill.
    if journalctl --since "@${SINCE}" -o cat 2>/dev/null \
         | grep -qiE 'Missed [0-9]+ kernel messages|Suppressed [0-9]+ messages'; then
        echo "[run.sh] WARNING: journald missed/suppressed messages this run — attribution relies on the dmesg fallback."
    fi

    if [[ "${killed}" != "no_kill" && "${killed}" != "watchdog" ]]; then
        local _deadline=$(( $(date +%s) + 5 )) kill_clock="" kill_t=""
        while :; do
            # Per-manager journal. earlyoom/oomd are NOT the only possible killer in their
            # arm: when the daemon steers off the LLM (or oomd, without swap, never fires)
            # the always-on kernel backstop makes the kill, so capture the kernel journal
            # too — otherwise those kills read as `unknown`.
            case "${MANAGER}" in
                kernel)   journalctl -k -o json --since "@${SINCE}" > "${jfile}" 2>/dev/null ;;
                earlyoom) { journalctl -k -o json --since "@${SINCE}";
                            journalctl -o json --since "@${SINCE}" SYSLOG_IDENTIFIER=earlyoom; } > "${jfile}" 2>/dev/null ;;
                oomd)     { journalctl -k -o json --since "@${SINCE}";
                            journalctl -u systemd-oomd -o json --since "@${SINCE}"; } > "${jfile}" 2>/dev/null ;;
            esac
            # systemd's own per-unit verdict for the LLM / monitor ("The kernel OOM killer killed
            # some processes in this unit" / "systemd-oomd killed N process(es) in this unit").
            # PID 1 logs it the moment the unit's oom_kill counter changes — no polling race —
            # so an LLM death stays attributed when the kernel's "Killed process" line was lost.
            journalctl -u "${LLM_UNIT}" -u starving-monitor.service -o json --since "@${SINCE}" >> "${jfile}" 2>/dev/null
            # Kernel log: the LIVE capture taken during the run (start_manager), plus a fresh
            # dmesg read for any late line, bounded to this run: dmesg prints "[seconds.us]"
            # since boot, the same clock as SINCE_MONO. Portable monotonic filter (mawk and
            # gawk). parse_kills.dedup_records merges a line seen in both.
            { cat "${KMSG_FILE}" 2>/dev/null; dmesg 2>/dev/null; } | awk -v s="${SINCE_MONO}" \
                'match($0,/\[[ ]*[0-9]+\./){n=substr($0,RSTART,RLENGTH);gsub(/[^0-9]/,"",n);if(n+0>=s)print}' > "${dfile}"
            # killer = the decisive kill for this victim class (parse_kills.py killer_for:
            # earliest for llm/monitor; oomd's whole-cgroup kill, else the latest, for the
            # attacker); empty if none yet.
            # --with-time also gives that record's clock ("kmsg" | "realtime") and time.
            IFS=$'\t' read -r killer kill_clock kill_t < <(python3 "${SCRIPT_DIR}/parse_kills.py" --input "${jfile}" \
                --dmesg "${dfile}" --attacker-uid "${AUID}" --killer-for "${killed}" --with-time 2>/dev/null)
            # oomd arm, attacker gone, but only kernel child kills seen so far: dmesg has them at
            # once, while oomd's own "Killed …scope" line comes later through journald (which
            # lags under thrash). Keep polling to the deadline before settling for `kernel`.
            if [[ "${MANAGER}" == "oomd" && "${killed}" == "attacker" && "${killer}" != "oomd" ]]; then
                :
            elif [[ -n "${killer}" ]]; then
                break
            fi
            (( $(date +%s) >= _deadline )) && break
            sleep 0.5
        done
        # No log record, but the kernel's own counter says it OOM-killed a process in the LLM's
        # cgroup during this run (6a): the kernel killed the LLM. Not a guess from the armed
        # manager — earlyoom and oomd kills do not touch this counter.
        if [[ -z "${killer}" && ( "${killed}" == "llm" || "${killed}" == "both" ) ]] && (( llm_cg_oom_kill > 0 )); then
            killer="kernel"
            echo "[run.sh] killer=kernel from the LLM cgroup's memory.events oom_kill (+${llm_cg_oom_kill}); no log line survived."
        fi
        # Still no matching record after retries + the dmesg fallback: record honestly as
        # `unknown` — do NOT guess the armed manager.
        [[ -z "${killer}" ]] && killer="unknown"

        # kill_ttk_s: attack start -> decisive kill, on the record's own clock. kmsg: the start
        # marker's printk stamp in this run's kernel log; realtime: the wall-clock start.
        # Left empty (never guessed) if there is no record, no marker, or it comes out negative.
        local kill_start=""
        case "${kill_clock}" in
            kmsg)     kill_start="$(awk -v m="${start_mark}" 'index($0, m) {
                          sub(/^\[ */, ""); sub(/\].*/, ""); print; exit }' "${dfile}")" ;;
            realtime) kill_start="${t0_real}" ;;
        esac
        if [[ -n "${kill_start}" && -n "${kill_t}" ]]; then
            kill_ttk="$(awk -v k="${kill_t}" -v s="${kill_start}" 'BEGIN{d=k-s; if (d>=0) printf "%.1f", d}')"
            [[ -n "${kill_ttk}" ]] && echo "[run.sh] kill_ttk_s=${kill_ttk} (${kill_clock} clock); the loop noticed at ${ttk}s."
        fi

        # When the LLM died, log its unit's own exit info (console only — CSV schema
        # unchanged) so a future killer=unknown can be diagnosed: a real OOM SIGKILL shows
        # ExecMainCode=2 (killed) / ExecMainStatus=9 (SIGKILL), a crash shows otherwise.
        if [[ "${killed}" == "llm" || "${killed}" == "both" ]]; then
            echo "[run.sh] LLM unit exit: $(systemctl show -p ExecMainCode,ExecMainStatus,Result "${LLM_UNIT}" 2>/dev/null | tr '\n' ' ')"
        fi
    fi
    rm -f "${jfile}" "${dfile}" "${KMSG_FILE}"
    # The LLM unit's own verdict (6c): "oom-kill" when systemd saw an OOM kill in the unit
    # (kernel OR oomd), "signal"/"exit-code" for other deaths, "success" while it still runs.
    local llm_result; llm_result="$(systemctl show -p Result --value "${LLM_UNIT}" 2>/dev/null)"

    # oomctl dump for the record (oomd cells)
    if [[ "${MANAGER}" == "oomd" ]]; then
        mkdir -p "${REPO_ROOT}/results/oomctl"
        oomctl dump > "${REPO_ROOT}/results/oomctl/${PROTECTION}_${ATTACK}_${SWAP}_${TOPOLOGY}_r${repeat}.txt" 2>/dev/null || true
    fi

    # swap_total_kb must be read HERE, per repeat, after clean_state has applied this
    # cell's swap setting (swapoff for swap=off, swapon for swap=on) — NOT once at
    # script start, where it always sees the configured 2 GB and so wrongly labelled
    # every swap=off row 2 GB instead of 0. (Review #8.)
    local swap_total_kb; swap_total_kb="$(awk '/^SwapTotal:/{print $2}' /proc/meminfo 2>/dev/null || echo 0)"

    # (h) one CSV row, in this file's schema (see the header check at the top)
    local row_extra=""
    case "${SCHEMA}" in
        new) row_extra=",${MONITOR_PLACEMENT},${llm_cg_oom_kill},${llm_result:-unknown},${atk_req_kb:-0},${kill_ttk}" ;;
        v6)  row_extra=",${MONITOR_PLACEMENT},${llm_cg_oom_kill},${llm_result:-unknown},${atk_req_kb:-0}" ;;
        mp)  row_extra=",${MONITOR_PLACEMENT}" ;;
    esac
    printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
        "${MANAGER}" "${PROTECTION}" "${ATTACK}" "${SWAP}" "${TOPOLOGY}" "${repeat}" \
        "${killed}" "${killer}" "${ttk}" "${atk_peak_kb:-0}" "${baseline_tps}" "${tps}" \
        "${pgscan_delta}" "${llm_oom_live}" "${atk_adj}" "${vmlck_kb}" "${valid}" \
        "${KERNEL_VERSION}" "${SYSTEMD_DEB_VERSION}" \
        "${swap_total_kb}" "${OVERCOMMIT}" "${RAM_TOTAL_KB}${row_extra}" >> "${OUT}"
    echo "[run.sh] => killed=${killed} killer=${killer:-none} ttk=${ttk}s base_tps=${baseline_tps} tps=${tps} pgscanΔ=${pgscan_delta} valid=${valid}"
}

# ---------------------------------------------------------------------------
# Remember systemd-oomd's state BEFORE any repeat touches it (clean_state stops it), so the
# EXIT trap puts it back the way it was instead of always starting it. "Was on" = active now
# OR enabled: if an earlier run died without its trap (livelock, SIGKILL), oomd is left
# stopped, and reading only is-active would make every later run leave it off too.
oomd_should_run() {  # unit
    [[ "$(systemctl is-active "$1" 2>/dev/null)" == "active" ]] \
        || [[ "$(systemctl is-enabled "$1" 2>/dev/null)" == "enabled" ]]
}
OOMD_SVC_WAS=0;  oomd_should_run systemd-oomd.service && OOMD_SVC_WAS=1
OOMD_SOCK_WAS=0; oomd_should_run systemd-oomd.socket  && OOMD_SOCK_WAS=1
restore_oomd() {
    (( OOMD_SOCK_WAS )) && systemctl start systemd-oomd.socket 2>/dev/null
    (( OOMD_SVC_WAS ))  && systemctl start systemd-oomd.service 2>/dev/null
    return 0
}
trap 'stop_kmsg; rm -f "${KMSG_FILE:-}"; clean_state; restore_oomd; swapon -a 2>/dev/null' EXIT
for ((r = 1; r <= REPEATS; r++)); do run_repeat "${r}"; done
echo "[run.sh] appended ${REPEATS} row(s) to ${OUT}"
