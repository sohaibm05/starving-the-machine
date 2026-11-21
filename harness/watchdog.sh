#!/usr/bin/env bash
# harness/watchdog.sh — livelock guard for the grid.
#
# Under swap=off with a protected LLM, the kernel can thrash so hard that run.sh's
# own ~1 Hz timeout loop cannot be scheduled, hanging the whole VM for hours. This
# runs in system.slice (protected memory, high CPU weight, OOMScoreAdjust=-900 —
# see run_grid.sh) so it stays schedulable, and force-kills any attacker hog older
# than a cap, breaking the livelock so the grid can continue.
#
# The cap is read LIVE from CAP_FILE every pass, so run.sh widens it for swap=on
# cells — there the hog legitimately needs several minutes to exhaust RAM+swap and
# there is no livelock to guard against, so an aggressive cap would cut the run
# short and manufacture a false no_kill. Default 180s (swap=off).
#
# Run (see run_grid.sh): sudo systemd-run --unit=starving-watchdog --slice=system.slice \
#   -p MemoryMin=32M -p CPUWeight=1000 -p OOMScoreAdjust=-900 \
#   /bin/bash harness/watchdog.sh
set -uo pipefail
CAP_FILE="${WATCHDOG_CAP_FILE:-/run/starving-watchdog.cap}"
DEFAULT_CAP="${WATCHDOG_DEFAULT_CAP:-180}"

while :; do
    cap="$(cat "${CAP_FILE}" 2>/dev/null || echo "${DEFAULT_CAP}")"
    [[ "${cap}" =~ ^[0-9]+$ ]] || cap="${DEFAULT_CAP}"
    for name in hog_single hog_many; do
        for pid in $(pgrep -x "${name}" 2>/dev/null); do
            et="$(ps -o etimes= -p "${pid}" 2>/dev/null | tr -d ' ')"
            [[ "${et}" =~ ^[0-9]+$ ]] || continue
            if (( et > cap )); then
                kill -KILL "${pid}" 2>/dev/null \
                    && echo "$(date +%H:%M:%S) WATCHDOG killed ${name} pid=${pid} etimes=${et}s (cap=${cap}s livelock guard)"
            fi
        done
    done
    sleep 5
done
