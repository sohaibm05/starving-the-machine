#!/usr/bin/env bash
# harness/watchdog.sh — livelock guard for the grid.
#
# Under swap=off with a protected LLM, the kernel can thrash so hard that run.sh's
# own ~1 Hz timeout loop cannot be scheduled, hanging the whole VM for hours. This
# runs in system.slice (high CPU weight + OOMScoreAdjust=-900 so it stays
# schedulable and is not itself the OOM victim — see run_grid.sh) and kills the
# over-age attacker so the grid can continue.
#
# Two things matter (both were review findings):
#  * Kill the WHOLE attacker scope via cgroup.kill, not per-pid by age. hog_many
#    respawns children, which are always young, so a per-pid age test only ever
#    kills the parent while the children keep holding memory — the livelock never
#    breaks. cgroup.kill takes the whole scope atomically.
#  * LOG every kill (pid-less, scope-level) to LOG_FILE with an epoch timestamp, so
#    run.sh can see a watchdog kill happened in its run window and record
#    killed=watchdog instead of killed=attacker (which would read as "LLM defended").
#
# The cap is read LIVE from CAP_FILE each pass so run.sh can widen it for swap=on
# cells (the hog legitimately needs minutes to exhaust RAM+swap there, and there is
# no livelock to guard against). Default 180s (swap=off).
set -uo pipefail
CAP_FILE="${WATCHDOG_CAP_FILE:-/run/starving-watchdog.cap}"
LOG_FILE="${WATCHDOG_LOG_FILE:-/run/starving-watchdog.log}"
DEFAULT_CAP="${WATCHDOG_DEFAULT_CAP:-180}"

first_seen=0   # epoch when the CURRENT attacker scope was first observed non-empty
last_inode=0   # cgroup dir inode of that scope, to detect a new scope reusing the name
while :; do
    cap="$(cat "${CAP_FILE}" 2>/dev/null || echo "${DEFAULT_CAP}")"
    [[ "${cap}" =~ ^[0-9]+$ ]] || cap="${DEFAULT_CAP}"

    scope="" procs=""
    for d in /sys/fs/cgroup/user.slice/user-*.slice/starving-attacker.scope; do
        [[ -e "${d}/cgroup.procs" ]] || continue
        if [[ -n "$(cat "${d}/cgroup.procs" 2>/dev/null)" ]]; then scope="${d}"; break; fi
    done

    if [[ -n "${scope}" ]]; then
        # Reset the age clock when the scope IDENTITY changes, not only when a 3s poll
        # happens to catch it empty. Every repeat recreates starving-attacker.scope with
        # the SAME name but a NEW cgroup directory (new inode). If two repeats recycle the
        # scope faster than this 3s poll, first_seen would otherwise carry over from the
        # previous repeat and fire the watchdog almost immediately on the new one — the
        # stale-clock bug that produced sub-cap time_to_kill_s values in grid_v3. The
        # cgroup dir inode is a reliable per-scope identity (a launch token written by
        # run.sh would work too, at the cost of coupling the two scripts).
        inode="$(stat -c %i "${scope}" 2>/dev/null || echo 0)"
        if [[ "${inode}" != "${last_inode}" ]]; then
            first_seen="$(date +%s)"; last_inode="${inode}"
        fi
        age=$(( $(date +%s) - first_seen ))
        if (( age > cap )); then
            # Atomic: kill every process in the scope, respawned children included.
            echo 1 > "${scope}/cgroup.kill" 2>/dev/null \
                || { for p in $(cat "${scope}/cgroup.procs" 2>/dev/null); do kill -KILL "${p}" 2>/dev/null; done; }
            echo "$(date +%s) $(date +%H:%M:%S) WATCHDOG killed starving-attacker.scope age=${age}s cap=${cap}s (livelock guard)" >> "${LOG_FILE}"
            first_seen=0; last_inode=0
        fi
    else
        first_seen=0; last_inode=0   # scope torn down between cells — reset the clock
    fi
    sleep 3
done
