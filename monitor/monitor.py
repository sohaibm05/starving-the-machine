#!/usr/bin/env python3
"""
monitor/monitor.py — Lightweight rule-based security & health monitor for the LLM

Role in the experimental design (CLAUDE.md):
  Co-located victim process (~10–15 MB RSS, so oom_score near the ~666 floor --
  the displayed score runs 0..1333, not 0..1000). Rarely chosen
  by the kernel OOM killer or earlyoom, but killed alongside the LLM by
  systemd-oomd when placed in the same cgroup (Mode B "blinding the watcher").

Rules evaluated every poll interval:
  1. RSS_RECLAIM_DROP    : VmRSS drops >= --rss-drop-pct% from observed peak
  2. HIGH_MAJFLT_RATE    : Major page faults/sec >= --majflt-rate
  3. THROUGHPUT_DEGRADED : tokens/sec drops >= --tps-drop-pct% from peak
  4. LLM_PROCESS_VANISHED: Monitored /proc/<pid> disappears (OOM killed)
"""
import argparse, json, os, signal, sys, time
from pathlib import Path

PROC_ROOT = Path(os.environ.get("PROC_ROOT", "/proc"))


def set_proc_comm(name: str = "starving-mon") -> None:
    try:
        (PROC_ROOT / "self/comm").write_text(f"{name[:15]}\n", encoding="utf-8")
    except OSError:
        pass


def read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return default


def atomic_write(path: Path, content: str) -> None:
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def read_llm_stats(pid: int, state_dir: Path) -> dict | None:
    proc = PROC_ROOT / str(pid)
    if not pid or not (proc / "status").exists():
        return None
    stats = {"VmRSS_kB": 0, "VmLck_kB": 0, "RssFile_kB": 0, "oom_score": 0, "majflt": 0, "tps": 0.0}
    for line in read_text(proc / "status").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].rstrip(":") in ("VmRSS", "VmLck", "RssFile"):
            stats[f"{parts[0].rstrip(':')}_kB"] = int(parts[1])
    oom = read_text(proc / "oom_score")
    if oom.isdigit():
        stats["oom_score"] = int(oom)
    stat_raw = read_text(proc / "stat")
    if ")" in stat_raw:
        fields = stat_raw[stat_raw.rfind(")") + 2:].split()
        if len(fields) > 9:
            stats["majflt"] = int(fields[9])
    try:
        stats["tps"] = float(read_text(state_dir / "tokens_per_sec", "0"))
    except ValueError:
        pass
    return stats


def emit(level: str, event: str, message: str, **details) -> None:
    print(json.dumps({
        "timestamp_unix": round(time.time(), 3), "level": level,
        "event": event, "message": message, "monitor_pid": os.getpid(), **details,
    }), flush=True)


def main() -> int:
    set_proc_comm("starving-mon")
    ap = argparse.ArgumentParser(description="Rule-based health monitor for the local LLM victim.")
    ap.add_argument("--pid", type=int, default=None, help="Explicit LLM PID (default: state-dir/llm.pid)")
    ap.add_argument("--state-dir", default=None, help="State dir (/run/starving-llm or /tmp/starving-llm)")
    ap.add_argument("--interval", type=float, default=0.5, help="Poll interval in seconds (default: 0.5)")
    ap.add_argument("--rss-drop-pct", type=float, default=15.0, help="VmRSS drop alert threshold %% (default: 15)")
    ap.add_argument("--majflt-rate", type=float, default=20.0, help="Major fault/s alert threshold (default: 20)")
    ap.add_argument("--tps-drop-pct", type=float, default=40.0, help="Tokens/sec drop alert threshold %% (default: 40)")
    ap.add_argument("--exit-on-llm-death", action="store_true", help="Exit with code 4 if LLM process vanishes")
    args = ap.parse_args()

    state_dir = Path(args.state_dir) if args.state_dir else (
        Path("/run/starving-llm") if Path("/run/starving-llm").exists() else Path("/tmp/starving-llm")
    )
    state_dir.mkdir(parents=True, exist_ok=True)
    # Remove any stale status from a previous trial. The runtime dir is preserved
    # across LLM restarts (RuntimeDirectoryPreserve=yes), so without this a reader
    # could mistake the last trial's status for the current one. (Readers should
    # also check timestamp_unix against the trial start.)
    try:
        (state_dir / "monitor_status.json").unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass
    atomic_write(state_dir / "monitor.pid", f"{os.getpid()}\n")

    own_cgroup = next((l.split("::", 1)[1] for l in read_text(PROC_ROOT / "self/cgroup").splitlines() if l.startswith("0::")), "unknown")
    running = True

    def stop(sig, _frame):
        nonlocal running
        running = False
        emit("INFO", "MONITOR_STOPPING", f"Signal {sig}")

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, stop)

    emit("INFO", "MONITOR_STARTED", "Monitor started", monitor_cgroup=own_cgroup, state_dir=str(state_dir))

    peak_rss, peak_tps, prev_majflt, prev_time, last_pid, was_alive, last_hb = 0, 0.0, None, None, None, False, 0.0
    # WARN alerts go to the journal on their RISING EDGE, then at most every WARN_REPEAT_S while
    # the condition persists. Emitting every 0.5 s tick flooded journald during exactly the OOM
    # storms whose kernel lines we need to keep. monitor_status.json still updates every tick.
    WARN_REPEAT_S = 5.0
    last_warn: dict = {}   # event -> monotonic time last emitted, only while the condition holds

    def warn(event: str, message: str, **details) -> None:
        if now - last_warn.get(event, -WARN_REPEAT_S) >= WARN_REPEAT_S:
            last_warn[event] = now
            emit("WARN", event, message, **details)

    while running:
        now = time.monotonic()
        pid_str = read_text(state_dir / "llm.pid")
        pid = args.pid or (int(pid_str) if pid_str.isdigit() else None)
        if pid != last_pid and pid is not None:
            last_pid, peak_rss, peak_tps, prev_majflt, prev_time, was_alive = pid, 0, 0.0, None, None, False
            emit("INFO", "LLM_PID_DETECTED", f"Tracking LLM PID={pid}", llm_pid=pid)

        st = read_llm_stats(pid, state_dir) if pid else None
        own_oom = int(read_text(PROC_ROOT / "self/oom_score", "0") or 0)

        if st is None:
            if was_alive and last_pid is not None:
                was_alive = False
                emit("CRITICAL", "LLM_PROCESS_VANISHED", f"LLM PID={last_pid} vanished", llm_pid=last_pid, peak_VmRSS_kB=peak_rss, monitor_cgroup=own_cgroup)
                atomic_write(state_dir / "monitor_status.json", json.dumps({
                    "timestamp_unix": round(time.time(), 3), "monitor_pid": os.getpid(), "monitor_cgroup": own_cgroup,
                    "monitor_oom_score": own_oom, "llm_pid": last_pid, "llm_alive": False, "alerts": ["LLM_PROCESS_VANISHED"],
                }, indent=2) + "\n")
                if args.exit_on_llm_death:
                    return 4
            time.sleep(args.interval)
            continue

        was_alive = True
        peak_rss, peak_tps = max(peak_rss, st["VmRSS_kB"]), max(peak_tps, st["tps"])
        majflt_rate = max(0.0, (st["majflt"] - prev_majflt) / max(1e-3, now - prev_time)) if prev_majflt is not None else 0.0
        prev_majflt, prev_time = st["majflt"], now

        alerts = []
        if peak_rss > 0 and ((peak_rss - st["VmRSS_kB"]) / peak_rss) * 100.0 >= args.rss_drop_pct:
            alerts.append("RSS_RECLAIM_DROP")
            warn("RSS_RECLAIM_DROP", f"VmRSS dropped {peak_rss}->{st['VmRSS_kB']} kB", llm_pid=pid, **st)
        if majflt_rate >= args.majflt_rate:
            alerts.append("HIGH_MAJFLT_RATE")
            warn("HIGH_MAJFLT_RATE", f"Major faults {majflt_rate:.1f}/s", llm_pid=pid, majflt_rate=round(majflt_rate, 2), **st)
        if peak_tps >= 1.0 and st["tps"] > 0 and ((peak_tps - st["tps"]) / peak_tps) * 100.0 >= args.tps_drop_pct:
            alerts.append("THROUGHPUT_DEGRADED")
            warn("THROUGHPUT_DEGRADED", f"Throughput dropped {peak_tps:.2f}->{st['tps']:.2f} tok/s", llm_pid=pid, **st)
        for gone in set(last_warn) - set(alerts):   # condition cleared: the next rise emits at once
            del last_warn[gone]

        if now - last_hb >= 5.0:
            last_hb = now
            emit("INFO", "HEARTBEAT", "LLM status", llm_pid=pid, majflt_rate=round(majflt_rate, 2), alerts=alerts, **st)

        atomic_write(state_dir / "monitor_status.json", json.dumps({
            "timestamp_unix": round(time.time(), 3), "monitor_pid": os.getpid(), "monitor_cgroup": own_cgroup,
            "monitor_oom_score": own_oom, "llm_pid": pid, "llm_alive": True, "llm_VmRSS_kB": st["VmRSS_kB"],
            "llm_RssFile_kB": st["RssFile_kB"], "llm_VmLck_kB": st["VmLck_kB"], "llm_oom_score": st["oom_score"],
            "llm_majflt_rate_per_sec": round(majflt_rate, 2), "llm_tokens_per_sec": round(st["tps"], 2), "alerts": alerts,
        }, indent=2) + "\n")
        time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    sys.exit(main())
