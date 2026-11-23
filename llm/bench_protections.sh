#!/usr/bin/env bash
# =============================================================================
# llm/bench_protections.sh — Per-Protection Throughput Benchmark (Nov 17 Task)
#
# Measures steady-state `tokens/sec`, `RssFile_shrink_kB`, `oom_score_drop`,
# and cgroup `pgscan` across all 5 protection configurations (`none`,
# `oom_score_adj`, `avoid`, `memory_min`, `mlock`) at rest and under sustained
# memory pressure (H3 & H5: mlock vs. mmap trade-off).
# Outputs: `results/protections_latency.csv` & `results/protections_latency.md`
#
# STATUS (2026-11-24): never run for the report, and no output is committed. The report's
# per-protection tok/s comes from the grid's tokens_per_sec column instead
# (results/grid_v3-analysis.md). Note the hog here runs as the INVOKING user (root under
# sudo), so this is a reclaim benchmark, not the cross-user attack.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
[[ -f "${SCRIPT_DIR}/models/controls.env" ]] && source "${SCRIPT_DIR}/models/controls.env"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/results}"
DURATION="${DURATION:-15}"
REST_SEC="${REST_SEC:-5}"
INTERVAL="${INTERVAL:-0.5}"
HOG_MB="${HOG_MB:-${HOG_SIZE_MB:-2560}}"
MEMORY_MIN_MB="${MEMORY_MIN_MB:-1400}"
STATE_DIR="${STATE_DIR:-}"
PROTECTIONS="${PROTECTIONS:-none oom_score_adj avoid memory_min mlock}"
DROPIN="/etc/systemd/system/starving-llm.service.d/99-bench-prot.conf"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --protections) PROTECTIONS="$2"; shift 2 ;;
        --duration)    DURATION="$2"; shift 2 ;;
        --hog-mb)      HOG_MB="$2"; shift 2 ;;
        --memory-min)  MEMORY_MIN_MB="$2"; shift 2 ;;
        --out-dir)     OUT_DIR="$2"; shift 2 ;;
        --state-dir)   STATE_DIR="$2"; shift 2 ;;
        -h|--help)     echo "Usage: $0 [--protections LIST] [--duration SEC] [--hog-mb MB] [--memory-min MB] [--out-dir DIR] [--state-dir DIR]"; exit 0 ;;
        *)             echo "[bench_protections.sh] ERROR: Unknown option: $1" >&2; exit 2 ;;
    esac
done

mkdir -p "${OUT_DIR}/protections"

HOG_PID=""; BG_LLM_PID=""
cleanup() {
    [[ -n "${HOG_PID}" ]] && kill "${HOG_PID}" 2>/dev/null || true
    [[ -n "${BG_LLM_PID}" ]] && kill "${BG_LLM_PID}" 2>/dev/null || true
    [[ -f "${DROPIN}" ]] && { rm -f "${DROPIN}" 2>/dev/null || true; systemctl daemon-reload 2>/dev/null || true; }
}
trap cleanup EXIT

run_pressure() {
    local mb="$1" dur="$2"
    if [[ -x "${REPO_ROOT}/attacker/hog_single" ]]; then
        "${REPO_ROOT}/attacker/hog_single" "${mb}" "${dur}" &
    else
        python3 -c '
import sys, time
mb, dur, chunks = int(sys.argv[1]), float(sys.argv[2]), []
try:
    for _ in range(mb):
        b = bytearray(1024 * 1024); b[::4096] = b"\x01" * 256; chunks.append(b)
except MemoryError: pass
end = time.monotonic() + dur
while time.monotonic() < end:
    for b in chunks: b[0] ^= 1
    time.sleep(0.1)
' "${mb}" "${dur}" &
    fi
    HOG_PID=$!
}

start_protection() {
    local prot="$1" mode="mmap"
    [[ "${prot}" == "mlock" ]] && mode="mlock"
    [[ -n "${BG_LLM_PID}" ]] && { kill "${BG_LLM_PID}" 2>/dev/null || true; wait "${BG_LLM_PID}" 2>/dev/null || true; BG_LLM_PID=""; }
    if command -v systemctl >/dev/null 2>&1 && [[ ${EUID:-$(id -u)} -eq 0 ]] && [[ -f /etc/systemd/system/starving-llm.service ]]; then
        mkdir -p "$(dirname "${DROPIN}")"; rm -f "${DROPIN}"
        case "${prot}" in
            oom_score_adj) printf "[Service]\nOOMScoreAdjust=-500\n" > "${DROPIN}" ;;
            avoid)         printf "[Service]\nManagedOOMPreference=avoid\n" > "${DROPIN}" ;;
            memory_min)    printf "[Service]\nMemoryMin=%sM\n" "${MEMORY_MIN_MB}" > "${DROPIN}" ;;
        esac
        systemctl daemon-reload; sync; echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true
        [[ "${mode}" == "mlock" ]] && { systemctl stop starving-llm.service 2>/dev/null || true; systemctl restart starving-llm-mlock.service; } \
                                   || { systemctl stop starving-llm-mlock.service 2>/dev/null || true; systemctl restart starving-llm.service; }
    else
        [[ "${mode}" == "mlock" ]] && { ulimit -l unlimited 2>/dev/null || true; }
        "${SCRIPT_DIR}/run_llm.sh" --load-mode "${mode}" ${STATE_DIR:+--state-dir "${STATE_DIR}"} >/dev/null 2>&1 &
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

S_ARGS=(); [[ -n "${STATE_DIR}" ]] && S_ARGS+=(--state-dir "${STATE_DIR}")
for prot in ${PROTECTIONS}; do
    echo "[bench_protections.sh] Testing protection=${prot} (rest=${REST_SEC}s, pressure=${DURATION}s, hog=${HOG_MB} MB)"
    start_protection "${prot}"
    python3 "${SCRIPT_DIR}/measure_tokens.py" "${S_ARGS[@]}" --duration "${REST_SEC}" --interval "${INTERVAL}" --format summary-json -o "${OUT_DIR}/protections/rest_${prot}.json" || true
    run_pressure "${HOG_MB}" "${DURATION}"
    python3 "${SCRIPT_DIR}/measure_tokens.py" "${S_ARGS[@]}" --duration "${DURATION}" --interval "${INTERVAL}" --format summary-json -o "${OUT_DIR}/protections/pressure_${prot}.json" || true
    [[ -n "${HOG_PID}" ]] && { kill "${HOG_PID}" 2>/dev/null || true; wait "${HOG_PID}" 2>/dev/null || true; HOG_PID=""; }
done

python3 - "${OUT_DIR}" ${PROTECTIONS} <<'PYEOF'
import csv, json, sys
from pathlib import Path
out, prots, rows = Path(sys.argv[1]), sys.argv[2:], []
for p in prots:
    rf, pf = out / "protections" / f"rest_{p}.json", out / "protections" / f"pressure_{p}.json"
    rest, pres = (json.loads(rf.read_text()) if rf.exists() else {}), (json.loads(pf.read_text()) if pf.exists() else {})
    rows.append({"protection": p, "load_mode": "mlock" if p == "mlock" else "mmap", "rest_tokens_per_sec": rest.get("median_tokens_per_sec", 0.0), "pressure_tokens_per_sec": pres.get("median_tokens_per_sec", 0.0), "min_pressure_tokens_per_sec": pres.get("min_tokens_per_sec", 0.0), "RssFile_shrink_kB": pres.get("RssFile_shrink_kB", 0), "max_VmLck_kB": pres.get("max_VmLck_kB", 0), "oom_score_drop": pres.get("oom_score_drop", 0), "cgroup_pgscan_delta": pres.get("cgroup_pgscan_delta", 0)})
with open(out / "protections_latency.csv", "w", encoding="utf-8", newline="\n") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), lineterminator="\n"); w.writeheader(); w.writerows(rows)
md = "# Per-Protection Throughput & Reclaim Benchmark (H3 & H5)\n\n| Protection | Load Mode | Rest `tok/s` | Pressure `tok/s` | Min `tok/s` | `RssFile` Shrink (kB) | Max `VmLck` (kB) | `oom_score` Drop | `pgscan` Delta |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n" + "\n".join(f"| `{r['protection']}` | `{r['load_mode']}` | {r['rest_tokens_per_sec']} | {r['pressure_tokens_per_sec']} | {r['min_pressure_tokens_per_sec']} | {r['RssFile_shrink_kB']} | {r['max_VmLck_kB']} | {r['oom_score_drop']} | {r['cgroup_pgscan_delta']} |" for r in rows) + "\n"
(out / "protections_latency.md").write_text(md, encoding="utf-8", newline="\n"); print(md)
PYEOF
