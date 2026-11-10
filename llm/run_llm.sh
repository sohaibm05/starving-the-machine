#!/usr/bin/env bash
# =============================================================================
# llm/run_llm.sh — Continuous CPU inference runner for llama.cpp (`llama-cli`)
#
# Runs `llama-cli` on CPU in either:
#   - `mmap`  : default read-only file mapping (clean pages evictable under
#               memory pressure, shrinking RssFile/oom_score and slowing tok/s).
#   - `mlock` : `mmap` + `--mlock`, pinning weights in RAM (requires
#               LimitMEMLOCK=infinity; verifies VmLck in /proc/<PID>/status).
#
# State files written to STATE_DIR (/run/starving-llm or /tmp/starving-llm):
#   - `llm.pid`        : PID of the `llama-cli` process
#   - `load_mode`      : `mmap` or `mlock`
#   - `tokens_per_sec` : rolling 5-second inference throughput
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LLAMA_CLI="${LLAMA_CLI:-${SCRIPT_DIR}/llama.cpp/build/bin/llama-cli}"
MODEL_PATH="${MODEL_PATH:-${SCRIPT_DIR}/models/default.gguf}"
LOAD_MODE="${LOAD_MODE:-mmap}"
THREADS="${THREADS:-$(nproc 2>/dev/null || echo 2)}"
CTX_SIZE="${CTX_SIZE:-2048}"
N_PREDICT="${N_PREDICT:-65536}"
STATE_DIR="${STATE_DIR:-}"
PROMPT="${PROMPT:-Explain in detail how the Linux kernel virtual memory subsystem manages page cache eviction, anonymous swap, cgroup v2 watermarks, PSI, and OOM victim selection across kernel oom_kill, earlyoom, and systemd-oomd:}"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --load-mode) LOAD_MODE="$2"; shift 2 ;;
        --mmap)      LOAD_MODE="mmap"; shift ;;
        --mlock)     LOAD_MODE="mlock"; shift ;;
        --model)     MODEL_PATH="$2"; shift 2 ;;
        --threads)   THREADS="$2"; shift 2 ;;
        --ctx-size)  CTX_SIZE="$2"; shift 2 ;;
        --n-predict) N_PREDICT="$2"; shift 2 ;;
        --state-dir) STATE_DIR="$2"; shift 2 ;;
        -h|--help)
            echo "Usage: $0 [--load-mode mmap|mlock] [--mmap] [--mlock] [--model PATH] [--threads N] [--ctx-size N] [--n-predict N] [--state-dir DIR]"
            exit 0 ;;
        *) echo "[run_llm.sh] ERROR: Unknown option: $1" >&2; exit 2 ;;
    esac
done

if [[ "${LOAD_MODE}" != "mmap" && "${LOAD_MODE}" != "mlock" ]]; then
    echo "[run_llm.sh] ERROR: --load-mode must be 'mmap' or 'mlock' (got '${LOAD_MODE}')" >&2
    exit 2
fi

if [[ -z "${STATE_DIR}" ]]; then
    if mkdir -p /run/starving-llm 2>/dev/null && [[ -w /run/starving-llm ]]; then
        STATE_DIR="/run/starving-llm"
        [[ ! -e /tmp/starving-llm ]] && ln -s /run/starving-llm /tmp/starving-llm 2>/dev/null || true
    else
        STATE_DIR="/tmp/starving-llm"
        mkdir -p "${STATE_DIR}"
    fi
else
    mkdir -p "${STATE_DIR}"
fi

[[ -x "${LLAMA_CLI}" ]] || { echo "[run_llm.sh] ERROR: llama-cli not found at ${LLAMA_CLI} (run ./llm/setup.sh)" >&2; exit 1; }
[[ -f "${MODEL_PATH}" ]] || { echo "[run_llm.sh] ERROR: model not found at ${MODEL_PATH} (run ./llm/setup.sh)" >&2; exit 1; }

MODEL_REALPATH="$(readlink -f "${MODEL_PATH}" 2>/dev/null || echo "${MODEL_PATH}")"
MODEL_KB="$(( $(stat -c %s "${MODEL_REALPATH}" 2>/dev/null || wc -c < "${MODEL_REALPATH}") / 1024 ))"

LLAMA_ARGS=(-m "${MODEL_REALPATH}" -p "${PROMPT}" -n "${N_PREDICT}" -t "${THREADS}" -c "${CTX_SIZE}" --temp 0.7 --ignore-eos --no-display-prompt --simple-io -ngl 0)
[[ "${LOAD_MODE}" == "mlock" ]] && LLAMA_ARGS+=(--mlock)
"${LLAMA_CLI}" --help 2>&1 | grep -q -- "--no-cnv" && LLAMA_ARGS+=(--no-cnv)

echo "[run_llm.sh] Starting llama-cli (mode=${LOAD_MODE}, threads=${THREADS}, model_kb=${MODEL_KB}, state_dir=${STATE_DIR})"

# Launch llama-cli and supervise token rate + mandatory VmLck verification
exec python3 - "${STATE_DIR}" "${LOAD_MODE}" "${MODEL_KB}" "${LLAMA_CLI}" "${LLAMA_ARGS[@]}" <<'PYEOF'
from collections import deque
from pathlib import Path
import os, signal, subprocess, sys, threading, time

state_dir, load_mode, model_kb = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
proc = subprocess.Popen(sys.argv[4:], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, bufsize=0)

(state_dir / "llm.pid").write_text(f"{proc.pid}\n")
(state_dir / "load_mode").write_text(f"{load_mode}\n")
print(f"[run_llm.sh] llama-cli running with PID={proc.pid}", flush=True)

for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    signal.signal(sig, lambda _s, _f: proc.terminate())

timestamps = deque()
lock = threading.Lock()

def reader():
    fd = proc.stdout.fileno()
    while True:
        try:
            if not os.read(fd, 64):
                break
        except OSError:
            break
        with lock:
            timestamps.append(time.monotonic())

threading.Thread(target=reader, daemon=True).start()

vmlck_ok = (load_mode != "mlock")
min_vmlck_kb = int(model_kb * 0.8)
start = time.monotonic()

while proc.poll() is None:
    now = time.monotonic()
    if not vmlck_ok:
        vmlck_kb = 0
        try:
            for line in Path(f"/proc/{proc.pid}/status").read_text().splitlines():
                if line.startswith("VmLck:"):
                    vmlck_kb = int(line.split()[1])
        except OSError:
            pass
        if vmlck_kb >= min_vmlck_kb > 0:
            vmlck_ok = True
            print(f"[run_llm.sh] VmLck check OK: {vmlck_kb} kB >= {min_vmlck_kb} kB", flush=True)
        elif now - start >= 30.0:
            print(f"[run_llm.sh] ERROR: VmLck={vmlck_kb} kB < {min_vmlck_kb} kB after 30s (is LimitMEMLOCK=infinity set?)", file=sys.stderr, flush=True)
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
            sys.exit(3)

    with lock:
        while timestamps and timestamps[0] < now - 5.0:
            timestamps.popleft()
        tps = len(timestamps) / max(0.25, now - timestamps[0]) if len(timestamps) >= 2 else 0.0

    tmp = state_dir / "tokens_per_sec.tmp"
    tmp.write_text(f"{tps:.2f}\n")
    tmp.replace(state_dir / "tokens_per_sec")
    time.sleep(0.5)

rc = proc.wait()
sys.exit(128 - rc if rc < 0 else rc)
PYEOF
