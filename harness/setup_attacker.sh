#!/usr/bin/env bash
# =============================================================================
# harness/setup_attacker.sh  (Refs #8)
#
# Create the unprivileged `attacker` user and make its processes land in
# `user.slice` — the cross-user threat model from CLAUDE.md. The attacker is a
# DIFFERENT unprivileged user from the LLM's `llm-svc`: no sudo, no extra
# groups, no capabilities. If it shared the LLM's user it could just `kill -9`
# the model and the whole OOM angle would be moot.
#
# Why `user.slice` matters: systemd-oomd under the "both" topology monitors
# user.slice; the kernel/earlyoom victim selection and the attacker's
# oom_score_adj also depend on how/where it is launched. A login user's
# processes live under /user.slice/user-<uid>.slice. We enable **lingering** so
# that slice and the user's systemd manager exist persistently, without needing
# an interactive login — harness/run.sh then launches each hog into
# user-<uid>.slice via `systemd-run --uid=<attacker> --slice=user-<uid>.slice`.
#
# Idempotent: safe to re-run.
#
#   sudo ./harness/setup_attacker.sh
# =============================================================================
set -euo pipefail

ATTACKER_USER="${ATTACKER_USER:-attacker}"
SERVICE_USER="${SERVICE_USER:-llm-svc}"

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
    echo "[setup_attacker.sh] ERROR: must run as root (needs useradd + loginctl)." >&2
    exit 1
fi

if [[ "${ATTACKER_USER}" == "${SERVICE_USER}" ]]; then
    echo "[setup_attacker.sh] ERROR: attacker must differ from the LLM service user '${SERVICE_USER}'." >&2
    exit 2
fi

# 1. Create the user (regular, unprivileged, own home + shell so it can have a
#    lingering user manager). useradd locks the password by default -> no login.
if ! id -u "${ATTACKER_USER}" >/dev/null 2>&1; then
    echo "[setup_attacker.sh] Creating unprivileged user '${ATTACKER_USER}'..."
    useradd --create-home --shell /bin/bash "${ATTACKER_USER}"
else
    echo "[setup_attacker.sh] User '${ATTACKER_USER}' already exists."
fi
AUID="$(id -u "${ATTACKER_USER}")"

# 2. Integrity: it must NOT be able to escalate. Fail loudly if someone put it in
#    sudo/admin, which would break the threat model.
PRIV_GROUPS="$(id -nG "${ATTACKER_USER}" | tr ' ' '\n' | grep -Ex 'sudo|admin|wheel|root' || true)"
if [[ -n "${PRIV_GROUPS}" ]]; then
    echo "[setup_attacker.sh] ERROR: '${ATTACKER_USER}' is in privileged group(s): ${PRIV_GROUPS}. Remove it." >&2
    exit 3
fi

# 3. Enable lingering so /user.slice/user-${AUID}.slice and the user manager
#    exist without an interactive login. This is what lets the harness place a
#    hog in user.slice as a cross-user attacker.
echo "[setup_attacker.sh] Enabling linger for '${ATTACKER_USER}' (uid ${AUID})..."
loginctl enable-linger "${ATTACKER_USER}"

# 4. Verify the user slice shows up (give logind a moment to spawn the manager).
for _ in {1..20}; do
    [[ -d "/sys/fs/cgroup/user.slice/user-${AUID}.slice" ]] && break
    sleep 0.5
done
if [[ -d "/sys/fs/cgroup/user.slice/user-${AUID}.slice" ]]; then
    echo "[setup_attacker.sh] OK: /sys/fs/cgroup/user.slice/user-${AUID}.slice is present."
else
    echo "[setup_attacker.sh] WARNING: user-${AUID}.slice not visible yet; it is created on first" >&2
    echo "[setup_attacker.sh]          placement. run.sh targets --slice=user-${AUID}.slice regardless." >&2
fi

echo "[setup_attacker.sh] Done. attacker user='${ATTACKER_USER}' uid=${AUID}, no sudo, lingering on."
echo "[setup_attacker.sh] Groups: $(id -nG "${ATTACKER_USER}")"
