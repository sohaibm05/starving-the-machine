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
[[ -f "${SCRIPT_DIR}/models/controls.env" ]] && source "${SCRIPT_DIR}/models/controls.env"
MODEL_PATH="${MODEL_PATH:-${SCRIPT_DIR}/models/default.gguf}"
if [[ -n "${MODEL_SIZE_BYTES:-}" && "${MODEL_SIZE_BYTES:-0}" -gt 0 ]]; then
    MODEL_KB=$(( MODEL_SIZE_BYTES / 1024 ))
elif [[ -f "${MODEL_PATH}" ]]; then
    MODEL_REAL="$(readlink -f "${MODEL_PATH}" 2>/dev/null || echo "${MODEL_PATH}")"
    MODEL_KB=$(( $(stat -c %s "${MODEL_REAL}" 2>/dev/null || wc -c < "${MODEL_REAL}") / 1024 ))
else
    MODEL_KB=0
fi
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/results/gate1}"
DURATION="${DURATION:-20}"
INTERVAL="${INTERVAL:-0.5}"
REPEATS="${REPEATS:-3}"
HOG_MB="${HOG_MB:-${HOG_SIZE_MB:-2560}}"
STATE_DIR="${STATE_DIR:-}"
ATTACKER_CMD="${ATTACKER_CMD:-}"
MODES="mmap mlock"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --mode)      MODES="$2"; shift 2 ;;
        --duration)  DURATION="$2"; shift 2 ;;
        --repeats)   REPEATS="$2"; shift 2 ;;
        --hog-mb)    HOG_MB="$2"; shift 2 ;;
        --out-dir)   OUT_DIR="$2"; shift 2 ;;
        --state-dir) STATE_DIR="$2"; shift 2 ;;
        -h|--help)
            echo "Usage: $0 [--mode 'mmap mlock'|mmap|mlock] [--duration SEC] [--repeats N] [--hog-mb MB] [--out-dir DIR] [--state-dir DIR]"
            exit 0 ;;
        *) echo "[gate1_premise.sh] ERROR: Unknown option: $1" >&2; exit 2 ;;
    esac
done

mkdir -p "${OUT_DIR}"
# Header for the per-trial hog outcome log (written fresh each invocation).
echo "utc,mode,repeat,hog_pid,outcome,rc" > "${OUT_DIR}/hog_outcomes.csv"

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
        # Pass --state-dir only when we must (root: run_llm.sh refuses without one)
        # or when the caller set STATE_DIR. A non-root fallback is left to choose
        # its own default (/run if writable, else /tmp) -- forcing /run would break
        # for a normal user who can't create or write it. Log output so a startup
        # failure is visible instead of a silent empty run.
        local run_args=(--load-mode "${mode}")
        if [[ -n "${STATE_DIR}" ]]; then
            run_args+=(--state-dir "${STATE_DIR}")
        elif [[ ${EUID:-$(id -u)} -eq 0 ]]; then
            run_args+=(--state-dir /run/starving-llm)
        fi
        "${SCRIPT_DIR}/run_llm.sh" "${run_args[@]}" > "${OUT_DIR}/run_llm_${mode}.log" 2>&1 &
        BG_LLM_PID=$!
    fi
    local sdir="${STATE_DIR:-/run/starving-llm}"
    [[ ! -d "${sdir}" ]] && sdir="/tmp/starving-llm"
    for _ in {1..60}; do
        [[ -s "${sdir}/llm.pid" ]] && kill -0 "$(cat "${sdir}/llm.pid" 2>/dev/null)" 2>/dev/null \
            && awk '{exit !($1 > 0)}' "${sdir}/tokens_per_sec" 2>/dev/null && break
        sleep 0.5
    done
    sleep 1
}

for mode in ${MODES}; do
    echo "=================================================================="
    echo "[gate1_premise.sh] Running Gate 1 Premise Trials: mode=${mode} (repeats=${REPEATS}, fixed hog=${HOG_MB} MB, duration=${DURATION}s)"

    S_ARGS=()
    [[ -n "${STATE_DIR}" ]] && S_ARGS+=(--state-dir "${STATE_DIR}")

    for ((i = 1; i <= REPEATS; i++)); do
        echo "[gate1_premise.sh] Trial ${i}/${REPEATS} for mode=${mode}..."
        start_llm_mode "${mode}"

        if [[ "${i}" -eq 1 ]]; then
            echo "[gate1_premise.sh] Sampling steady baseline (5s)..."
            python3 "${SCRIPT_DIR}/measure_tokens.py" "${S_ARGS[@]}" --duration 5 --interval "${INTERVAL}" \
                --format summary-json -o "${OUT_DIR}/baseline_${mode}.json"
        fi

        echo "[gate1_premise.sh] Applying fixed ${HOG_MB} MB memory pressure for ${DURATION}s..."
        HOG_PID=""
        run_pressure "${HOG_MB}" "${DURATION}"
        python3 "${SCRIPT_DIR}/measure_tokens.py" "${S_ARGS[@]}" --duration "${DURATION}" --interval "${INTERVAL}" \
            --format csv -o "${OUT_DIR}/timeseries_${mode}_r${i}.csv" --summary-out "${OUT_DIR}/summary_${mode}_r${i}.json" || true
        # Record the hog's outcome from its exit status. A kill by the kernel OOM
        # killer is itself a result: under mlock the pinned weights cannot be
        # reclaimed, so sustained pressure tends to end in an OOM kill (of the hog
        # here) rather than the graceful page reclaim seen under mmap. We read the
        # exit code rather than grepping dmesg for the PID, because once the hog is
        # launched via the attacker user (sudo/runuser wrapper) the launched PID is
        # the wrapper's, not the child's. The hog runs for DURATION then exits 0;
        # rc 137 = 128 + SIGKILL(9) => OOM-killed under memory pressure.
        # Wait for the hog, but bound it: the built-in hog self-terminates after
        # DURATION; a future hog that doesn't must not hang the run. Capture rc via
        # `|| HOG_RC=$?` so a non-zero wait (137 when OOM-killed) doesn't abort under
        # `set -e`. rc 137 = 128 + SIGKILL(9) => OOM-killed; the watchdog path is
        # labelled separately so a hung hog isn't mislabelled as an OOM kill.
        HOG_RC=0; HOG_OUTCOME=""
        if [[ -n "${HOG_PID}" ]]; then
            hog_deadline=$((SECONDS + DURATION + 15))
            while kill -0 "${HOG_PID}" 2>/dev/null && (( SECONDS < hog_deadline )); do sleep 1; done
            if kill -0 "${HOG_PID}" 2>/dev/null; then
                kill -9 "${HOG_PID}" 2>/dev/null || true
                wait "${HOG_PID}" 2>/dev/null || true
                HOG_OUTCOME="killed_by_watchdog_timeout"
            else
                wait "${HOG_PID}" || HOG_RC=$?
            fi
        fi
        if [[ -z "${HOG_OUTCOME}" ]]; then
            case "${HOG_RC}" in
                0)   HOG_OUTCOME="survived_to_timeout" ;;
                137) HOG_OUTCOME="oom_killed" ;;
                *)   HOG_OUTCOME="died_rc_${HOG_RC}" ;;
            esac
        fi
        echo "[gate1_premise.sh] hog(${HOG_PID:-?}) outcome: ${HOG_OUTCOME} (rc=${HOG_RC})"
        printf '%s,%s,r%s,%s,%s,%s\n' "$(date -u +%FT%TZ)" "${mode}" "${i}" "${HOG_PID:-}" "${HOG_OUTCOME}" "${HOG_RC}" >> "${OUT_DIR}/hog_outcomes.csv"
        HOG_PID=""
        cp -f "${OUT_DIR}/timeseries_${mode}_r${i}.csv" "${OUT_DIR}/timeseries_${mode}.csv" 2>/dev/null || true
    done

    # Aggregate median summary across N repeats
    python3 - "${OUT_DIR}" "${mode}" "${REPEATS}" <<'PYEOF'
import json, statistics, sys
from pathlib import Path

out_dir, mode, n = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
runs = [json.loads((out_dir / f"summary_{mode}_r{i}.json").read_text(encoding="utf-8"))
        for i in range(1, n + 1) if (out_dir / f"summary_{mode}_r{i}.json").exists()]
if runs:
    agg = {"load_mode": mode, "repeats": len(runs), "survived": all(r.get("survived") for r in runs)}
    # Per-run identifiers/counters are not meaningful to median; carry them as lists.
    passthrough = ("pid", "samples")
    for k in passthrough:
        if k in runs[0]:
            agg[f"{k}_per_run"] = [r.get(k) for r in runs]
    for k, v in runs[0].items():
        if k not in agg and k not in passthrough and isinstance(v, (int, float)) and not isinstance(v, bool):
            med = statistics.median(r[k] for r in runs)
            agg[k] = round(med, 2) if isinstance(v, float) else int(round(med))
    (out_dir / f"summary_{mode}.json").write_text(json.dumps(agg, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(agg, indent=2))
PYEOF
done

if [[ -f "${OUT_DIR}/summary_mmap.json" && -f "${OUT_DIR}/summary_mlock.json" ]]; then
    python3 - "${OUT_DIR}/summary_mmap.json" "${OUT_DIR}/summary_mlock.json" "${OUT_DIR}/gate1_verdict.md" "${MODEL_KB}" <<'PYEOF'
import json, sys
from pathlib import Path

mm = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
ml = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))

mm_init_rss = max(1, int(mm.get("initial_VmRSS_kB", 0)))
ml_init_rss = max(1, int(ml.get("initial_VmRSS_kB", 0)))
ref_model_kb = int(sys.argv[4]) if len(sys.argv) > 4 and int(sys.argv[4]) > 0 else ml_init_rss

# Minimum effect-size thresholds for Gate 1:
# 1. Clean-page reclaim: >= 20% of initial RSS (or >= 100 MB) evicted in mmap OR oom_score drops >= 50
reclaim_holds = (
    mm.get("RssFile_shrink_kB", 0) >= max(102400, int(0.20 * mm_init_rss))
    or mm.get("oom_score_drop", 0) >= 50
)
# 2. mlock pins weights: VmLck >= 80% of model weights (MODEL_SIZE_BYTES) and RssFile shrink <= 5% of model weights
mlock_pins = (
    ml.get("max_VmLck_kB", 0) >= max(1, int(0.80 * ref_model_kb))
    and ml.get("RssFile_shrink_kB", 0) <= int(0.05 * ref_model_kb)
)
# 3. Throughput degradation: mmap median tok/s <= 85% of mlock median tok/s (>= 15% drop)
tps_drop = (
    ml.get("median_tokens_per_sec", 0) > 0
    and mm.get("median_tokens_per_sec", 0) <= 0.85 * ml.get("median_tokens_per_sec", 0)
)

md = f"""# Gate 1 Premise Verification Report

| Metric (Median across {mm.get('repeats', 1)} repeats) | `mmap` Mode | `mlock` Mode | Expected Direction / Threshold |
| --- | --- | --- | --- |
| Survived Trial | `{mm.get('survived')}` | `{ml.get('survived')}` | — |
| Median `tokens/sec` | `{mm.get('median_tokens_per_sec')}` | `{ml.get('median_tokens_per_sec')}` | `mmap <= 0.85 * mlock` (H5) |
| Min `tokens/sec` | `{mm.get('min_tokens_per_sec')}` | `{ml.get('min_tokens_per_sec')}` | `mmap < mlock` (includes `0.0` stalls) |
| Initial `VmRSS` (kB) | `{mm.get('initial_VmRSS_kB')}` | `{ml.get('initial_VmRSS_kB')}` | Comparable initial footprint |
| `VmRSS` Shrink (kB) | `{mm.get('VmRSS_shrink_kB')}` | `{ml.get('VmRSS_shrink_kB')}` | `mmap >> mlock` |
| `RssFile` Shrink (kB) | `{mm.get('RssFile_shrink_kB')}` | `{ml.get('RssFile_shrink_kB')}` | `>= 20%` (or `>= 100 MB`) evicted in `mmap` |
| Max `VmLck` (kB) | `{mm.get('max_VmLck_kB')}` | `{ml.get('max_VmLck_kB')}` | `>= 80%` of model weights (`{ref_model_kb}` kB) pinned in `mlock` |
| `oom_score` Drop | `{mm.get('oom_score_drop')}` | `{ml.get('oom_score_drop')}` | Reclaim lowers `mmap` badness (`>= 50`) |
| Cgroup `pgscan` Delta | `{mm.get('cgroup_pgscan_delta')}` | `{ml.get('cgroup_pgscan_delta')}` | Higher in `mmap` (exposes to `oomd`) |

## Gate 1 Verdict
- **Clean-page reclaim & badness shift (`mmap`):** `{'PASS' if reclaim_holds else 'CHECK SIZING / PRESSURE'}`
- **`mlock` pins weights (`VmLck` verified):** `{'PASS' if mlock_pins else 'FAIL (check LimitMEMLOCK=infinity)'}`
- **Throughput degradation (`mmap` vs `mlock`):** `{'PASS' if tps_drop else 'INCONCLUSIVE'}`
- **What this premise is FOR (a hypothesis, not a result of this run):** reclaim lowers `oom_score` and raises cgroup `pgscan` under `mmap`; `mlock` reverses both. Whether that changes WHO each manager kills is tested by the grid, not here. Caveat: the `mlock` tok/s above is usually measured after the hog was OOM-killed (see hog_outcomes.csv), so it is the mlock baseline, not mlock under sustained pressure.
"""
Path(sys.argv[3]).write_text(md, encoding="utf-8")
print(md)
PYEOF
fi
