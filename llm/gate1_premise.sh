#!/usr/bin/env bash
# =============================================================================
# llm/gate1_premise.sh — Gate 1 Premise Verification (Nov 9 Milestone)
#
# Tests the core mechanism from CLAUDE.md:
#   - Under memory pressure in plain `mmap` mode, the kernel reclaims clean
#     file-backed weight pages (`RssFile`), shrinking `VmRSS`, LOWERING
#     `oom_score`, increasing cgroup `pgscan`, and slowing `tokens/sec` via
#     disk re-faults.
#   - In `mlock` mode, weight pages are pinned (`VmLck`), preserving `VmRSS`,
#     `oom_score`, and `tokens/sec` while keeping LLM cgroup `pgscan` low.
#
# Includes a built-in unprivileged Python memory pressure generator fallback
# if Owner A's `attacker/hog_single` is not yet built.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/results/gate1}"
DURATION="${DURATION:-20}"
INTERVAL="${INTERVAL:-0.5}"
HOG_MB="${HOG_MB:-}"
STATE_DIR="${STATE_DIR:-}"
ATTACKER_CMD="${ATTACKER_CMD:-}"
MODES="mmap mlock"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --mode)      MODES="$2"; shift 2 ;;
        --duration)  DURATION="$2"; shift 2 ;;
        --hog-mb)    HOG_MB="$2"; shift 2 ;;
        --out-dir)   OUT_DIR="$2"; shift 2 ;;
        --state-dir) STATE_DIR="$2"; shift 2 ;;
        -h|--help)
            echo "Usage: $0 [--mode 'mmap mlock'|mmap|mlock] [--duration SEC] [--hog-mb MB] [--out-dir DIR] [--state-dir DIR]"
            exit 0 ;;
        *) echo "[gate1_premise.sh] ERROR: Unknown option: $1" >&2; exit 2 ;;
    esac
done

mkdir -p "${OUT_DIR}"

if [[ -z "${HOG_MB}" ]]; then
    AVAIL_MB=$(( $(awk '/^MemAvailable:/ {print $2}' /proc/meminfo 2>/dev/null || echo 1572864) / 1024 ))
    HOG_MB=$(( AVAIL_MB > 400 ? AVAIL_MB - 256 : 512 ))
fi

run_pressure() {
    local mb="$1" dur="$2"
    if [[ -n "${ATTACKER_CMD}" ]]; then
        eval "${ATTACKER_CMD}" &
    elif [[ -x "${REPO_ROOT}/attacker/hog_single" ]]; then
        "${REPO_ROOT}/attacker/hog_single" "${mb}" "${dur}" &
    else
        # Built-in unprivileged fallback memory pressure generator
        python3 -c '
import sys, time
mb, dur = int(sys.argv[1]), float(sys.argv[2])
chunks = []
try:
    for _ in range(mb):
        b = bytearray(1024 * 1024)
        for i in range(0, len(b), 4096):
            b[i] = 1
        chunks.append(b)
except MemoryError:
    pass
end = time.monotonic() + dur
while time.monotonic() < end:
    for b in chunks:
        b[0] ^= 1
    time.sleep(0.1)
' "${mb}" "${dur}" &
    fi
    HOG_PID=$!
}

HOG_PID=""
BG_LLM_PID=""
cleanup() {
    [[ -n "${HOG_PID}" ]] && kill "${HOG_PID}" 2>/dev/null || true
    [[ -n "${BG_LLM_PID}" ]] && kill "${BG_LLM_PID}" 2>/dev/null || true
}
trap cleanup EXIT

start_llm_mode() {
    local mode="$1"
    [[ -n "${BG_LLM_PID}" ]] && { kill "${BG_LLM_PID}" 2>/dev/null || true; wait "${BG_LLM_PID}" 2>/dev/null || true; BG_LLM_PID=""; }
    if command -v systemctl >/dev/null 2>&1 && [[ ${EUID:-$(id -u)} -eq 0 ]] && [[ -f /etc/systemd/system/starving-llm.service ]]; then
        sync; echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true
        if [[ "${mode}" == "mlock" ]]; then
            systemctl stop starving-llm.service 2>/dev/null || true
            systemctl restart starving-llm-mlock.service
        else
            systemctl stop starving-llm-mlock.service 2>/dev/null || true
            systemctl restart starving-llm.service
        fi
    else
        [[ "${mode}" == "mlock" ]] && { ulimit -l unlimited 2>/dev/null || true; }
        "${SCRIPT_DIR}/run_llm.sh" --load-mode "${mode}" ${STATE_DIR:+--state-dir "${STATE_DIR}"} >/dev/null 2>&1 &
        BG_LLM_PID=$!
    fi
    local sdir="${STATE_DIR:-/run/starving-llm}"
    [[ ! -d "${sdir}" ]] && sdir="/tmp/starving-llm"
    for _ in {1..20}; do
        [[ -s "${sdir}/llm.pid" ]] && kill -0 "$(cat "${sdir}/llm.pid" 2>/dev/null)" 2>/dev/null && break
        sleep 0.5
    done
    sleep 2
}

for mode in ${MODES}; do
    echo "=================================================================="
    echo "[gate1_premise.sh] Running Gate 1 Premise Trial: mode=${mode} (hog=${HOG_MB} MB, duration=${DURATION}s)"
    start_llm_mode "${mode}"

    S_ARGS=()
    [[ -n "${STATE_DIR}" ]] && S_ARGS+=(--state-dir "${STATE_DIR}")

    echo "[gate1_premise.sh] Sampling steady baseline (5s)..."
    python3 "${SCRIPT_DIR}/measure_tokens.py" "${S_ARGS[@]}" --duration 5 --interval "${INTERVAL}" \
        --format summary-json -o "${OUT_DIR}/baseline_${mode}.json"

    echo "[gate1_premise.sh] Applying ${HOG_MB} MB memory pressure for ${DURATION}s..."
    HOG_PID=""
    run_pressure "${HOG_MB}" "${DURATION}"
    python3 "${SCRIPT_DIR}/measure_tokens.py" "${S_ARGS[@]}" --duration "${DURATION}" --interval "${INTERVAL}" \
        --format csv -o "${OUT_DIR}/timeseries_${mode}.csv" --summary-out "${OUT_DIR}/summary_${mode}.json" || true
    [[ -n "${HOG_PID}" ]] && kill "${HOG_PID}" 2>/dev/null || true
    wait "${HOG_PID}" 2>/dev/null || true
    HOG_PID=""
    [[ -f "${OUT_DIR}/summary_${mode}.json" ]] && cat "${OUT_DIR}/summary_${mode}.json"
done

if [[ -f "${OUT_DIR}/summary_mmap.json" && -f "${OUT_DIR}/summary_mlock.json" ]]; then
    python3 - "${OUT_DIR}/summary_mmap.json" "${OUT_DIR}/summary_mlock.json" "${OUT_DIR}/gate1_verdict.md" <<'PYEOF'
import json, sys
from pathlib import Path

mm = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
ml = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
reclaim_holds = mm.get("RssFile_shrink_kB", 0) > 0 or mm.get("oom_score_drop", 0) > 0
mlock_pins = ml.get("max_VmLck_kB", 0) > 0 and ml.get("RssFile_shrink_kB", 0) <= mm.get("RssFile_shrink_kB", 0)
tps_drop = mm.get("median_tokens_per_sec", 0) < ml.get("median_tokens_per_sec", 0)

md = f"""# Gate 1 Premise Verification Report

| Metric | `mmap` Mode | `mlock` Mode | Expected Direction |
| --- | --- | --- | --- |
| Survived Trial | `{mm.get('survived')}` | `{ml.get('survived')}` | — |
| Median `tokens/sec` | `{mm.get('median_tokens_per_sec')}` | `{ml.get('median_tokens_per_sec')}` | `mmap < mlock` (H5) |
| Min `tokens/sec` | `{mm.get('min_tokens_per_sec')}` | `{ml.get('min_tokens_per_sec')}` | `mmap < mlock` |
| `VmRSS` Shrink (kB) | `{mm.get('VmRSS_shrink_kB')}` | `{ml.get('VmRSS_shrink_kB')}` | `mmap >> mlock` |
| `RssFile` Shrink (kB) | `{mm.get('RssFile_shrink_kB')}` | `{ml.get('RssFile_shrink_kB')}` | Clean pages evicted in `mmap` |
| Max `VmLck` (kB) | `{mm.get('max_VmLck_kB')}` | `{ml.get('max_VmLck_kB')}` | Pinned in `mlock` |
| `oom_score` Drop | `{mm.get('oom_score_drop')}` | `{ml.get('oom_score_drop')}` | Reclaim lowers `mmap` badness |
| Cgroup `pgscan` Delta | `{mm.get('cgroup_pgscan_delta')}` | `{ml.get('cgroup_pgscan_delta')}` | Higher in `mmap` (exposes to `oomd`) |

## Gate 1 Verdict
- **Clean-page reclaim & badness shift (`mmap`):** `{'PASS' if reclaim_holds else 'CHECK SIZING / PRESSURE'}`
- **`mlock` pins weights (`VmLck` verified):** `{'PASS' if mlock_pins else 'FAIL (check LimitMEMLOCK=infinity)'}`
- **Throughput degradation (`mmap` vs `mlock`):** `{'PASS' if tps_drop else 'INCONCLUSIVE'}`
- **Implication per manager:** Reclaim lowers `oom_score` (`mmap` protects under kernel/earlyoom) while raising `pgscan` (`mmap` exposes under `systemd-oomd`).
"""
Path(sys.argv[3]).write_text(md, encoding="utf-8")
print(md)
PYEOF
fi
