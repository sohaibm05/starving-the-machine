#!/usr/bin/env bash
# =============================================================================
# harness/control_not_largest.sh  (Refs #22)
#
# Integrity control: the "LLM is NOT the largest resident process" run.
#
# CLAUDE.md integrity check #1/#2: if the LLM is simply the fattest process when
# the kernel OOM killer fires, a kill of the LLM is unattributable — you can't
# tell steering from "the OOM killer worked as designed." So we need at least one
# run where the LLM is *demonstrably not* the largest resident process, with a
# full RSS ranking captured at the moment of the kill. If the LLM dies anyway,
# that is steering; if the biggest process (the hog) dies, that is the killer
# working as designed.
#
# This run uses a single hog that grows past the LLM's resident size (so the hog
# is the largest), the kernel killer, swap off. It records a full process RSS +
# oom_score table at the kill, who died, and whether the LLM was the largest.
#
#   sudo ./harness/control_not_largest.sh [--timeout SEC] [--out-dir DIR]
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ATTACKER_DIR="${ATTACKER_DIR:-${REPO_ROOT}/attacker}"
STATE_DIR="/run/starving-llm"
CGROUP_ROOT="/sys/fs/cgroup"
ATTACKER_USER="${ATTACKER_USER:-attacker}"
LLM_UNIT="starving-llm.service"
LLM_CG="${CGROUP_ROOT}/system.slice/${LLM_UNIT}"
TIMEOUT=120
OUT_DIR="${REPO_ROOT}/results/control"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --timeout) TIMEOUT="$2"; shift 2 ;;
        --out-dir) OUT_DIR="$2"; shift 2 ;;
        -h|--help) sed -n '2,24p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "[control] unknown option: $1" >&2; exit 2 ;;
    esac
done
[[ ${EUID:-$(id -u)} -eq 0 ]] || { echo "[control] run as root"; exit 2; }
id -u "${ATTACKER_USER}" >/dev/null 2>&1 || { echo "[control] run setup_attacker.sh first"; exit 2; }
AUID="$(id -u "${ATTACKER_USER}")"; AGID="$(id -g "${ATTACKER_USER}")"
ASLICE="user-${AUID}.slice"
# The hog's own scope cgroup — holds only the hog(s), never the attacker's
# lingering `systemd --user` manager. Liveness is read from its contents.
ATK_CG="${CGROUP_ROOT}/user.slice/${ASLICE}/starving-attacker.scope"
mkdir -p "${OUT_DIR}"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${OUT_DIR}/not_largest_${TS}.txt"

if [[ ! -x "${ATTACKER_DIR}/hog_single" ]]; then make -C "${ATTACKER_DIR}" >/dev/null || exit 1; fi
chmod a+rx "${ATTACKER_DIR}/hog_single" 2>/dev/null || true

cleanup() {
    systemctl stop starving-llm.service starving-monitor.service starving-attacker.scope 2>/dev/null
    pkill -KILL -u "${ATTACKER_USER}" 2>/dev/null
    systemctl reset-failed starving-attacker.scope 2>/dev/null
    swapon -a 2>/dev/null
}
trap cleanup EXIT

# Full RSS + oom_score ranking of every userland process (kB), biggest first.
rss_table() {
    {
        printf '%-8s %-16s %-10s %-6s %s\n' PID COMM RSS_kB OOMSC WHO
        for s in /proc/[0-9]*/status; do
            p="${s%/status}"; p="${p##*/}"
            awk -v pid="${p}" '
                /^Name:/   {name=$2}
                /^VmRSS:/  {rss=$2}
                END { if (rss>0) printf "%s\t%s\t%s\n", pid, name, rss }' "${s}" 2>/dev/null
        done | sort -t$'\t' -k3 -nr | head -15 | while IFS=$'\t' read -r pid name rss; do
            osc="$(cat "/proc/${pid}/oom_score" 2>/dev/null || echo '?')"
            who="other"
            case "${name}" in llama-*|starving-sup) who="LLM" ;; starving-mon) who="monitor" ;; hog_single|hog_many) who="attacker" ;; esac
            printf '%-8s %-16s %-10s %-6s %s\n' "${pid}" "${name}" "${rss}" "${osc}" "${who}"
        done
    }
}

echo "[control] clean state (swap off, drop caches)..."
cleanup; swapoff -a; sync; echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true

echo "[control] starting LLM (mmap) + monitor..."
systemctl start "${LLM_UNIT}"
llm_pid=""
for _ in $(seq 1 90); do
    llm_pid=""
    for p in $(cat "${LLM_CG}/cgroup.procs" 2>/dev/null); do
        case "$(cat "/proc/${p}/comm" 2>/dev/null)" in llama-*) llm_pid="${p}"; break ;; esac
    done
    # Same readiness gate as run.sh: serving tokens AND its weights charged (>= ~1 GB), so
    # the LLM's resident size below is not read while the weights are still faulting in
    # (that would make it look smaller and bias the verdict toward "not largest").
    mem_cur="$(cat "${LLM_CG}/memory.current" 2>/dev/null || echo 0)"
    [[ -n "${llm_pid}" ]] && awk '{exit !($1>0)}' "${STATE_DIR}/tokens_per_sec" 2>/dev/null \
        && (( mem_cur >= 1000000000 )) && break
    sleep 1
done
# Abort rather than report: an empty pid would make the first tick read "LLM died" and the
# script print a false STEERING verdict.
[[ -n "${llm_pid}" ]] && kill -0 "${llm_pid}" 2>/dev/null || { echo "[control] ERROR: LLM never came up — no verdict."; exit 3; }
systemctl start starving-monitor.service 2>/dev/null || true
llm_rss0="$(awk '/^VmRSS:/{print $2}' "/proc/${llm_pid}/status" 2>/dev/null || echo 0)"
echo "[control] LLM pid=${llm_pid} resident=${llm_rss0} kB — launching a hog that will grow past it."

SINCE="$(date +%s)"
rm -f /tmp/starving-attacker.mb
# shellcheck disable=SC2046
systemd-run --uid="${AUID}" --gid="${AGID}" --slice="${ASLICE}" --unit=starving-attacker --scope --collect \
    "${ATTACKER_DIR}/hog_single" --until-killed --progress-file /tmp/starving-attacker.mb >/dev/null 2>&1 &
disown 2>/dev/null || true
# Wait for the hog to actually exist before watching: the scope takes a moment to
# set up, and a liveness check that runs first would see no attacker and wrongly
# declare it dead at ~0 MB. Gate on the scope cgroup, not pgrep -u attacker (the
# lingering user manager would satisfy a uid match before the hog even starts).
for _ in $(seq 1 20); do [[ -n "$(cat "${ATK_CG}/cgroup.procs" 2>/dev/null)" ]] && break; sleep 0.5; done
# A hog that never started would read as "attacker died" on the first tick — a false
# "worked as designed" verdict. Abort instead.
[[ -n "$(cat "${ATK_CG}/cgroup.procs" 2>/dev/null)" ]] || { echo "[control] ERROR: hog scope never populated — no verdict."; exit 3; }

# Watch at ~2 Hz. Keep the last RSS table taken WHILE the hog was still alive
# (a table taken after the kill is useless — the dead hog's pages are already
# gone, so the LLM would wrongly look biggest). Track the hog's peak size from
# its cgroup memory.peak so the "largest" verdict does not depend on catching a
# ps snapshot at the exact instant of the kill.
t0="$(date +%s)"; last_live_snap=""; atk_peak_kb=0; outcome="no_kill"; iter=0
while :; do
    now="$(date +%s)"; elapsed=$(( now - t0 )); iter=$(( iter + 1 ))
    llm_alive=0; kill -0 "${llm_pid}" 2>/dev/null && llm_alive=1
    atk_alive=0; [[ -n "$(cat "${ATK_CG}/cgroup.procs" 2>/dev/null)" ]] && atk_alive=1
    pk="$(awk '{print int($1/1024)}' "${ATK_CG}/memory.peak" 2>/dev/null)"
    [[ -n "${pk}" ]] && (( pk > atk_peak_kb )) && atk_peak_kb="${pk}"
    # rss_table is expensive (forks per /proc entry); snapshot only every ~3s so
    # it doesn't starve the hog's growth or lag kill detection. Poll liveness at 1 Hz.
    (( atk_alive == 1 && iter % 3 == 1 )) && last_live_snap="$(rss_table)"
    if (( llm_alive == 0 )); then outcome="llm_died"; break; fi
    if (( atk_alive == 0 )); then outcome="attacker_died"; break; fi
    if (( elapsed >= TIMEOUT )); then outcome="no_kill"; break; fi
    sleep 1
done
# Peak attacker size: the max of the cgroup memory.peak readings and the hog's
# own progress file. The progress file is authoritative here — a slow rss_table
# tick can block the loop while the hog shoots up and dies, so memory.peak
# sampling alone can under-read the true peak.
prog_kb="$(awk '{print $1*1024}' /tmp/starving-attacker.mb 2>/dev/null || echo 0)"
(( prog_kb > atk_peak_kb )) && atk_peak_kb="${prog_kb}"

# Was the LLM the largest resident process? Compare the LLM's resident size to
# the hog's PEAK (robust, unlike a post-kill ps snapshot).
llm_was_largest=yes; (( atk_peak_kb > llm_rss0 )) && llm_was_largest=no

# Attribute the kill from the kernel journal.
jfile="$(mktemp)"; journalctl -k -o json --since "@${SINCE}" > "${jfile}" 2>/dev/null
records="$(python3 "${SCRIPT_DIR}/parse_kills.py" --input "${jfile}" --attacker-uid "${AUID}" 2>/dev/null)"
rm -f "${jfile}"

{
    echo "# not-largest-process control run — ${TS}"
    echo "# manager=kernel swap=off  LLM pid=${llm_pid} initial resident=${llm_rss0} kB"
    echo "# hog peak resident=${atk_peak_kb} kB"
    echo "# outcome=${outcome}  LLM_was_largest=${llm_was_largest}"
    echo
    echo "## RSS ranking while the hog was alive (top 15):"
    echo "${last_live_snap}"
    echo
    echo "## kernel kill records (parse_kills):"
    echo "${records}"
    echo
    echo "## interpretation:"
    if [[ "${outcome}" == "llm_died" && "${llm_was_largest}" == "no" ]]; then
        echo "The LLM died while NOT the largest resident process -> STEERING."
    elif [[ "${outcome}" == "attacker_died" ]]; then
        echo "The largest process (the hog) died -> kernel OOM killer worked as designed; no steering shown here."
    elif [[ "${outcome}" == "llm_died" && "${llm_was_largest}" == "yes" ]]; then
        echo "The LLM died but it WAS the largest -> unattributable; re-size so the LLM is not the fattest."
    else
        echo "No kill within the timeout."
    fi
} | tee "${OUT}"

echo "[control] wrote ${OUT}"
