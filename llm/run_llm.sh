#!/usr/bin/env bash
# =============================================================================
# llm/run_llm.sh — Continuous CPU inference runner for llama.cpp (`llama-server`)
#
# Runs `llama-server` (or `llama-cli -n -1` fallback) on CPU in either:
#   - `mmap`  : default read-only file mapping (clean pages evictable under
#               memory pressure, shrinking RssFile/oom_score and slowing tok/s).
#   - `mlock` : `mmap` + `--mlock`, pinning weights in RAM (requires
#               LimitMEMLOCK=infinity; verifies VmLck in /proc/<PID>/status).
#
# Uses `llama-server` with continuous `/completion` micro-batches so the LLM:
#   1. Never exits when `CTX_SIZE` (2048 tokens) is reached.
#   2. Reports `llama.cpp`'s own internal `timings.predicted_per_second` metric
#      (falling back to `0.00` during >2s memory-reclaim stalls).
#
# State files written to STATE_DIR (/run/starving-llm or /tmp/starving-llm):
#   - `llm.pid`        : PID of the `llama-server` / `llama-cli` process
#   - `load_mode`      : `mmap` or `mlock`
#   - `tokens_per_sec` : `llama.cpp` `predicted_per_second` (0.00 when stalled)
#   - `api.key`        : `0600` random Bearer token securing `llama-server`
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LLAMA_SERVER="${LLAMA_SERVER:-${SCRIPT_DIR}/llama.cpp/build/bin/llama-server}"
LLAMA_CLI="${LLAMA_CLI:-${SCRIPT_DIR}/llama.cpp/build/bin/llama-cli}"
MODEL_PATH="${MODEL_PATH:-${SCRIPT_DIR}/models/default.gguf}"
LOAD_MODE="${LOAD_MODE:-mmap}"
THREADS="${THREADS:-$(nproc 2>/dev/null || echo 2)}"
CTX_SIZE="${CTX_SIZE:-2048}"
N_PREDICT="${N_PREDICT:--1}"
PORT="${PORT:-18080}"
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
        --port)      PORT="$2"; shift 2 ;;
        --state-dir) STATE_DIR="$2"; shift 2 ;;
        -h|--help)
            echo "Usage: $0 [--load-mode mmap|mlock] [--mmap] [--mlock] [--model PATH] [--threads N] [--ctx-size N] [--port PORT] [--state-dir DIR]"
            exit 0 ;;
        *) echo "[run_llm.sh] ERROR: Unknown option: $1" >&2; exit 2 ;;
    esac
done

if [[ "${LOAD_MODE}" != "mmap" && "${LOAD_MODE}" != "mlock" ]]; then
    echo "[run_llm.sh] ERROR: --load-mode must be 'mmap' or 'mlock' (got '${LOAD_MODE}')" >&2
    exit 2
fi

# Refuse to run as root without an explicit --state-dir: that would default to the
# shared /run/starving-llm and write root-owned files there, which the llm-svc
# service then can't overwrite. Always start the victim via systemctl.
if [[ ${EUID:-$(id -u)} -eq 0 && -z "${STATE_DIR}" ]]; then
    echo "[run_llm.sh] ERROR: refusing to run as root without --state-dir (would leave root-owned files in the shared runtime dir). Use 'systemctl start starving-llm.service' instead." >&2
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

[[ -f "${MODEL_PATH}" ]] || { echo "[run_llm.sh] ERROR: model not found at ${MODEL_PATH} (run ./llm/setup.sh)" >&2; exit 1; }
MODEL_REALPATH="$(readlink -f "${MODEL_PATH}" 2>/dev/null || echo "${MODEL_PATH}")"
MODEL_KB="$(( $(stat -c %s "${MODEL_REALPATH}" 2>/dev/null || wc -c < "${MODEL_REALPATH}") / 1024 ))"

if [[ -x "${LLAMA_SERVER}" ]]; then
    BACKEND="server"
    LLAMA_BIN="${LLAMA_SERVER}"
    LLAMA_ARGS=(-m "${MODEL_REALPATH}" -c "${CTX_SIZE}" -t "${THREADS}" -ngl 0 --host 127.0.0.1 --port "${PORT}")
    [[ "${LOAD_MODE}" == "mlock" ]] && LLAMA_ARGS+=(--mlock)
    if "${LLAMA_SERVER}" --help 2>&1 | grep -q -- "--api-key-file"; then
        API_KEY_FLAG="--api-key-file"
    else
        API_KEY_FLAG="--api-key"
    fi
elif [[ -x "${LLAMA_CLI}" ]]; then
    BACKEND="cli"
    API_KEY_FLAG="none"
    LLAMA_BIN="${LLAMA_CLI}"
    LLAMA_ARGS=(-m "${MODEL_REALPATH}" -p "${PROMPT}" -n -1 -t "${THREADS}" -c "${CTX_SIZE}" --temp 0.7 --ignore-eos --no-display-prompt --simple-io -ngl 0)
    [[ "${LOAD_MODE}" == "mlock" ]] && LLAMA_ARGS+=(--mlock)
    "${LLAMA_CLI}" --help 2>&1 | grep -q -- "--no-cnv" && LLAMA_ARGS+=(--no-cnv)
else
    echo "[run_llm.sh] ERROR: neither llama-server nor llama-cli found (run ./llm/setup.sh)" >&2
    exit 1
fi

echo "[run_llm.sh] Starting llama-${BACKEND} (mode=${LOAD_MODE}, threads=${THREADS}, model_kb=${MODEL_KB}, state_dir=${STATE_DIR})"

# Launch LLM binary and supervise llama.cpp timings + mandatory VmLck & port-ownership verification
exec python3 - "${STATE_DIR}" "${LOAD_MODE}" "${MODEL_KB}" "${BACKEND}" "${PORT}" "${API_KEY_FLAG}" "${PROMPT}" "${LLAMA_BIN}" "${LLAMA_ARGS[@]}" <<'PYEOF'
from collections import deque
from pathlib import Path
import json, os, secrets, signal, socket, subprocess, sys, threading, time, urllib.request

try:
    Path("/proc/self/comm").write_bytes(b"starving-sup\n")
except OSError:
    pass

def reset_state_files(state_dir: Path) -> None:
    # Remove stale state from a previous run before recreating it. These files may
    # be owned by root (e.g. left by a manual run) but live in a dir owned by
    # llm-svc, so unlinking them only needs write permission on the directory --
    # which the service user has. This keeps RuntimeDirectoryPreserve=yes safe so
    # the shared dir survives an OOM kill of the LLM (the monitor and harness read
    # it), while never letting a stale api.key block startup.
    for name in ("api.key", "llm.pid", "load_mode", "tokens_per_sec", "tokens_per_sec.tmp"):
        try:
            (state_dir / name).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass

def write_api_key(state_dir: Path) -> str:
    api_key = secrets.token_hex(32)
    api_key_file = state_dir / "api.key"
    try:
        api_key_file.unlink()  # drop any stale (possibly root-owned) key first
    except FileNotFoundError:
        pass
    fd = os.open(str(api_key_file), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(f"{api_key}\n")
    try:
        os.chmod(api_key_file, 0o600)
    except OSError:
        pass
    return api_key

def verify_port_owner(pid: int, port: int, proc_root: Path = Path("/proc")):
    tcp_path = proc_root / "net/tcp"
    try:
        tcp_lines = tcp_path.read_text(encoding="utf-8").splitlines()[1:]
    except OSError:
        return None
    target_local = f"0100007F:{port:04X}"
    listen_inodes = set()
    for line in tcp_lines:
        parts = line.split()
        if len(parts) >= 10 and parts[1].upper() == target_local and parts[3].upper() == "0A":
            listen_inodes.add(parts[9])
    if not listen_inodes:
        return False
    fd_dir = proc_root / str(pid) / "fd"
    try:
        for entry in os.listdir(fd_dir):
            p = fd_dir / entry
            try:
                target = os.readlink(p)
            except OSError:
                if proc_root != Path("/proc") and p.is_file():
                    target = p.read_text(encoding="utf-8").strip()
                else:
                    continue
            if target.startswith("socket:[") and target.endswith("]"):
                if target[8:-1] in listen_inodes:
                    return True
    except OSError:
        return False
    return False

state_dir, load_mode, model_kb = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
backend, port, api_key_flag, prompt, cmd = sys.argv[4], int(sys.argv[5]), sys.argv[6], sys.argv[7], sys.argv[8:]

reset_state_files(state_dir)

api_key = ""
if backend == "server":
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
            print(f"[run_llm.sh] ERROR: port {port} is already in use on 127.0.0.1 before launch", file=sys.stderr, flush=True)
            sys.exit(4)
    except OSError:
        pass
    api_key = write_api_key(state_dir)
    if api_key_flag == "--api-key-file":
        cmd = [*cmd, "--api-key-file", str(state_dir / "api.key")]
    else:
        cmd = [*cmd, "--api-key", api_key]

proc = subprocess.Popen(
    cmd, stdin=subprocess.DEVNULL,
    stdout=(subprocess.DEVNULL if backend == "server" else subprocess.PIPE),
    bufsize=0,
)

(state_dir / "llm.pid").write_text(f"{proc.pid}\n")
(state_dir / "load_mode").write_text(f"{load_mode}\n")
print(f"[run_llm.sh] {Path(cmd[0]).name} running with PID={proc.pid}", flush=True)

for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    signal.signal(sig, lambda _s, _f: proc.terminate())

if backend == "server":
    port_ok = False
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline and proc.poll() is None:
        owned = verify_port_owner(proc.pid, port)
        if owned is True:
            port_ok = True
            break
        if owned is None:
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/health",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                with urllib.request.urlopen(req, timeout=0.5) as resp:
                    if resp.status == 200 and proc.poll() is None:
                        port_ok = True
                        break
            except Exception:
                pass
        time.sleep(0.1)
    if not port_ok or proc.poll() is not None:
        print(f"[run_llm.sh] ERROR: llama-server (PID={proc.pid}) failed port ownership check on 127.0.0.1:{port}", file=sys.stderr, flush=True)
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
        sys.exit(4)

lock = threading.Lock()
latest_pps = 0.0
last_token_time = 0.0
timestamps = deque()

def server_worker():
    global latest_pps, last_token_time
    url = f"http://127.0.0.1:{port}/completion"
    payload = json.dumps({
        "prompt": prompt, "n_predict": 16, "ignore_eos": True, "stream": True, "cache_prompt": True, "timings_per_token": True
    }).encode("utf-8")
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    while proc.poll() is None:
        try:
            req = urllib.request.Request(url, data=payload, headers=headers)
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                t_first, b_tokens = None, 0
                for raw in resp:
                    if proc.poll() is not None:
                        break
                    line = raw.decode("utf-8", errors="ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    data = json.loads(line[5:].strip())
                    now = time.monotonic()
                    b_tokens += 1
                    if b_tokens == 1:
                        t_first = now
                    pps = float(data.get("timings", {}).get("predicted_per_second") or 0.0)
                    if pps <= 0.0 and t_first is not None and b_tokens >= 2 and now - t_first >= 0.25:
                        pps = (b_tokens - 1) / (now - t_first)
                    with lock:
                        last_token_time = now
                        if pps > 0.0:
                            latest_pps = pps
        except Exception:
            time.sleep(0.25)

def cli_reader():
    global last_token_time
    fd = proc.stdout.fileno()
    while True:
        try:
            if not os.read(fd, 64):
                break
        except OSError:
            break
        with lock:
            now = time.monotonic()
            last_token_time = now
            timestamps.append(now)

threading.Thread(target=(server_worker if backend == "server" else cli_reader), daemon=True).start()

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
        if now - last_token_time > 2.0:
            tps = 0.0
        elif backend == "server":
            tps = latest_pps
        else:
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
