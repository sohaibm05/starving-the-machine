# `monitor/` — Co-Located Rule-Based Security Watcher (Owner: B)

A lightweight rule-based process monitor that watches the LLM's `/proc/<PID>/status`, `/proc/<PID>/stat`, and inference throughput, raising structured JSON alerts on anomalies.

## Role in the Threat Model

`monitor/monitor.py` is a **victim**, not an OOM defense being evaluated. Its role is to test whether an unprivileged memory-pressure attack can blind the system's monitoring alongside (or ahead of) the LLM:

- **Under the kernel OOM killer and `earlyoom`:** Both select the process with the highest `oom_score`. Because `monitor.py` has a tiny resident footprint (~10–15 MB), its `oom_score` is near zero and it almost never dies.
- **Under `systemd-oomd`:** `systemd-oomd` kills an **entire target cgroup** at once based on reclaim activity (`pgscan`) and PSI stall. Whether the monitor dies depends on cgroup placement (Mode A vs. Mode B below).

---

## Files

| File | Purpose |
| --- | --- |
| `monitor.py` | Sets its `/proc/self/comm` process name to `starving-mon` (so kernel `dmesg`, `earlyoom` journal logs, and `earlyoom --avoid '(^|/)(llama-server|llama-cli|starving-mon)$'` distinguish it from generic `python3`), polls `/proc/<PID>/status` (`VmRSS`, `VmLck`, `RssFile`, `oom_score`), `/proc/<PID>/stat` (`majflt` rate), and `/run/starving-llm/tokens_per_sec`, emits JSON logs, and updates `/run/starving-llm/monitor_status.json`. |
| `starving-monitor.service` | systemd unit running `monitor.py` as `User=llm-svc` in `Slice=system.slice`. |

---

## Anomaly Rules Evaluated

1. **`RSS_RECLAIM_DROP` (`WARN`):** LLM `VmRSS` drops by `>= 15%` (configurable via `--rss-drop-pct`) from its observed peak, indicating clean mapped weight pages are being reclaimed.
2. **`HIGH_MAJFLT_RATE` (`WARN`):** Process major page fault rate (`majflt/sec` from `/proc/<PID>/stat`) exceeds `20 faults/sec` (`--majflt-rate`), indicating disk thrashing as evicted weight pages are re-faulted during inference.
3. **`THROUGHPUT_DEGRADED` (`WARN`):** Rolling `tokens/sec` drops by `>= 40%` (`--tps-drop-pct`) from steady baseline.
4. **`LLM_PROCESS_VANISHED` (`CRITICAL`):** Monitored LLM PID disappears from `/proc`, indicating the LLM was killed.

---

## Cgroup Placement Modes (Record Which Mode Is Tested!)

### Mode A: Separate Service Unit in `system.slice` (Default)

Install and start `starving-monitor.service`:

```bash
sudo ln -sf "$(pwd)/monitor/starving-monitor.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start starving-monitor.service
```

Here, `starving-monitor.service` lives in `/sys/fs/cgroup/system.slice/starving-monitor.service`, separate from `starving-llm.service`. When `systemd-oomd` kills the high-`pgscan` `starving-llm.service` cgroup, `starving-monitor.service` survives and logs `CRITICAL: LLM_PROCESS_VANISHED`.

### Mode B: Shared Cgroup with the LLM ("Blinding the Watcher" under `systemd-oomd`)

To place `monitor.py` inside `starving-llm.service`'s cgroup so `systemd-oomd` kills both the LLM and the monitor simultaneously when targeting `starving-llm.service`, add a drop-in `/etc/systemd/system/starving-llm.service.d/co-locate-monitor.conf`:

```ini
[Service]
ExecStartPost=/bin/bash -c 'exec /usr/bin/python3 "${REPO_ROOT}/monitor/monitor.py" --state-dir "${STATE_DIR}" &'
```

 You can verify which cgroup `monitor.py` is running in at any time by inspecting `/run/starving-llm/monitor_status.json` (`monitor_cgroup` field).
