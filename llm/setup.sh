#!/usr/bin/env bash
# =============================================================================
# llm/setup.sh — Build and environment setup for Owner B (LLM + Monitor track)
#
# Target: an Ubuntu VM with systemd + cgroup v2 + PSI, CPU-only (the experiments ran on
# Ubuntu 26.04.1 LTS, kernel 7.0.0-43, systemd 259.9-0ubuntu0.1 — docs/report-outline.md).
# The model is fetched from Hugging Face's `main` revision, which can change upstream: the
# SHA256 recorded in controls.env (step 5) is what identifies the model actually used.
#   1. Installs prerequisites (cmake, earlyoom, systemd-oomd, etc.)
#   2. Creates the unprivileged `llm-svc` service user (for system.slice)
#   3. Builds llama.cpp (`llama-server`, `llama-cli`, `llama-bench`) at a
#      pinned commit with -DGGML_CUDA=OFF
#   4. Downloads a small Q4_K_M GGUF model and links /opt/starving-the-machine
#   5. Records experimental controls to llm/models/controls.env
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
LLAMA_DIR="${SCRIPT_DIR}/llama.cpp"
MODELS_DIR="${SCRIPT_DIR}/models"

SERVICE_USER="${SERVICE_USER:-llm-svc}"
LLAMA_CPP_COMMIT="${LLAMA_CPP_COMMIT:-b4762}"
MODEL_NAME="${MODEL_NAME:-Qwen2.5-1.5B-Instruct-Q4_K_M.gguf}"
MODEL_URL="${MODEL_URL:-https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf}"
# Single-hog size, TUNED FOR A ~3.9 GB VM. A 2560 MB hog only clears cold page
# cache; 3000 MB (swap off) is the measured size that forces clean-page reclaim
# of the mmap'd weights. Under mmap the kernel reclaims and the LLM survives;
# under mlock the weights are pinned and unreclaimable, so the same hog ends in
# an OOM kill. This is a function of total RAM, not a universal constant --
# rescale it if TOTAL_RAM_MB differs. (overcommit=1 is NOT required: the hog
# allocates incrementally, which heuristic overcommit mode 0 never refuses.)
# See docs/gate1-findings.md.
HOG_SIZE_MB="${HOG_SIZE_MB:-3000}"
MEMORY_MIN_MB="${MEMORY_MIN_MB:-1400}"
[[ ${EUID:-$(id -u)} -ne 0 ]] && SUDO="sudo" || SUDO=""

log() { printf '[setup.sh] %s\n' "$*"; }

# 1. Install build prerequisites and userspace OOM daemons
if [[ "${SKIP_APT:-0}" != "1" ]] && command -v apt-get >/dev/null 2>&1; then
    log "Installing packages via apt..."
    $SUDO apt-get update -y
    $SUDO apt-get install -y build-essential cmake git curl python3 earlyoom systemd-oomd procps util-linux
fi

# 2. Create dedicated unprivileged service user `llm-svc`
if ! id -u "${SERVICE_USER}" >/dev/null 2>&1; then
    log "Creating system service user '${SERVICE_USER}'..."
    $SUDO useradd --system --no-create-home --home-dir /opt/starving-the-machine \
        --shell /usr/sbin/nologin "${SERVICE_USER}"
fi

# 3. Clone and build llama.cpp at pinned commit (CPU-only)
if [[ ! -d "${LLAMA_DIR}/.git" ]]; then
    log "Cloning llama.cpp at pinned ref '${LLAMA_CPP_COMMIT}'..."
    git clone --depth 1 --branch "${LLAMA_CPP_COMMIT}" https://github.com/ggml-org/llama.cpp.git "${LLAMA_DIR}" || {
        git clone https://github.com/ggml-org/llama.cpp.git "${LLAMA_DIR}"
        git -C "${LLAMA_DIR}" checkout "${LLAMA_CPP_COMMIT}"
    }
else
    log "Checking out pinned llama.cpp ref '${LLAMA_CPP_COMMIT}'..."
    git -C "${LLAMA_DIR}" fetch --depth 1 origin "${LLAMA_CPP_COMMIT}" && git -C "${LLAMA_DIR}" checkout FETCH_HEAD
fi

if [[ ! -x "${LLAMA_DIR}/build/bin/llama-server" || ! -x "${LLAMA_DIR}/build/bin/llama-cli" || "${FORCE_REBUILD:-0}" == "1" ]]; then
    log "Building llama-server, llama-cli, and llama-bench (CPU-only, -DGGML_CUDA=OFF)..."
    cmake -S "${LLAMA_DIR}" -B "${LLAMA_DIR}/build" \
        -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=OFF -DGGML_METAL=OFF \
        -DGGML_VULKAN=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_SERVER=ON
    cmake --build "${LLAMA_DIR}/build" --config Release --target llama-server llama-cli llama-bench -j "$(nproc 2>/dev/null || echo 2)"
fi

# 4. Download Q4_K_M GGUF model and configure /opt/starving-the-machine symlink
mkdir -p "${MODELS_DIR}"
MODEL_PATH="${MODELS_DIR}/${MODEL_NAME}"
if [[ ! -s "${MODEL_PATH}" ]]; then
    log "Downloading ${MODEL_NAME}..."
    curl -L --fail --retry 3 -o "${MODEL_PATH}.part" "${MODEL_URL}"
    mv "${MODEL_PATH}.part" "${MODEL_PATH}"
fi
ln -sf "${MODEL_PATH}" "${MODELS_DIR}/default.gguf"

# Ensure `llm-svc` can traverse to the checkout via /opt/starving-the-machine
if [[ "${REPO_ROOT}" != "/opt/starving-the-machine" ]]; then
    $SUDO ln -sfn "${REPO_ROOT}" /opt/starving-the-machine 2>/dev/null || true
fi
$SUDO chmod a+rx "${REPO_ROOT}" "$(dirname "${REPO_ROOT}")" 2>/dev/null || true
chmod -R a+rX "${SCRIPT_DIR}" "${REPO_ROOT}/monitor" 2>/dev/null || true

# 5. Record and print experimental controls
MODEL_BYTES="$(stat -c %s "${MODEL_PATH}" 2>/dev/null || wc -c < "${MODEL_PATH}")"
MODEL_SHA256="$(sha256sum "${MODEL_PATH}" 2>/dev/null | awk '{print $1}' || echo "unknown")"
CONTROLS_FILE="${MODELS_DIR}/controls.env"

cat > "${CONTROLS_FILE}" <<EOF
# Recorded experimental controls (generated by llm/setup.sh)
RECORDED_AT_UTC=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
KERNEL_VERSION=$(uname -r 2>/dev/null || echo unknown)
SYSTEMD_DEB_VERSION=$(dpkg-query -W -f='${Version}' systemd 2>/dev/null || echo unknown)
CGROUP_FILESYSTEM=$(stat -fc %T /sys/fs/cgroup 2>/dev/null || echo unknown)
PSI_MEMORY_AVAILABLE=$([[ -r /proc/pressure/memory ]] && echo yes || echo no)
TOTAL_RAM_MB=$(( $(awk '/^MemTotal:/ {print $2}' /proc/meminfo 2>/dev/null || echo 0) / 1024 ))
SWAP_TOTAL_MB=$(( $(awk '/^SwapTotal:/ {print $2}' /proc/meminfo 2>/dev/null || echo 0) / 1024 ))
VM_OVERCOMMIT_MEMORY=$(cat /proc/sys/vm/overcommit_memory 2>/dev/null || echo unknown)
VM_OVERCOMMIT_RATIO=$(cat /proc/sys/vm/overcommit_ratio 2>/dev/null || echo unknown)
SERVICE_USER=${SERVICE_USER}
LLAMA_CPP_REF=${LLAMA_CPP_COMMIT}
LLAMA_CPP_COMMIT=$(git -C "${LLAMA_DIR}" rev-parse HEAD 2>/dev/null || echo "${LLAMA_CPP_COMMIT}")
MODEL_NAME=${MODEL_NAME}
MODEL_PATH=${MODEL_PATH}
MODEL_SIZE_BYTES=${MODEL_BYTES}
MODEL_SHA256=${MODEL_SHA256}
HOG_SIZE_MB=${HOG_SIZE_MB}
MEMORY_MIN_MB=${MEMORY_MIN_MB}
EOF

log "Recorded controls to ${CONTROLS_FILE}:"
cat "${CONTROLS_FILE}"
log "Reminder: verify systemd package has CVE-2026-15059 patched and model (~$(( MODEL_BYTES / 1048576 )) MB) < hog RSS."

# HOG_SIZE_MB=3000 is calibrated for a ~3910 MB VM. Warn if this host's RAM
# differs enough that the hog would under- or over-shoot the reclaim window.
_RAM_MB=$(( $(awk '/^MemTotal:/ {print $2}' /proc/meminfo 2>/dev/null || echo 0) / 1024 ))
if [[ "${_RAM_MB}" -gt 0 ]] && { [[ "${_RAM_MB}" -lt 3500 ]] || [[ "${_RAM_MB}" -gt 4400 ]]; }; then
    _SUGGEST=$(( _RAM_MB - MODEL_BYTES / 1048576 + 300 ))
    log "WARNING: this VM has ${_RAM_MB} MB RAM, not ~3910 MB. HOG_SIZE_MB=${HOG_SIZE_MB} is tuned for 3910 MB; consider HOG_SIZE_MB≈${_SUGGEST} (RAM - model + ~300 MB) so pressure reaches the weights without trivial OOM. Re-run with HOG_SIZE_MB set."
fi
