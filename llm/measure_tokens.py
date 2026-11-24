#!/usr/bin/env python3
"""
llm/measure_tokens.py — LLM throughput and kernel/cgroup v2 memory telemetry sampler

Attaches to the running LLM process (via --pid or STATE_DIR/llm.pid) and samples:
  - STATE_DIR/tokens_per_sec & load_mode
  - /proc/<pid>/status       : VmRSS, VmLck, RssFile, RssAnon (kB)
  - /proc/<pid>/oom_score*   : kernel badness score and oom_score_adj. NOTE the
                               displayed oom_score is (1000 + badness_permille) * 2/3
                               on this kernel (fs/proc/base.c): range 0..1333, and a
                               process using ~no memory reads ~666, not 0. It also
                               folds in swap, so raw scores are NOT comparable
                               between swap-on and swap-off cells.
  - /proc/<pid>/stat         : minor and major page faults (minflt, majflt)
  - /sys/fs/cgroup/<cg>/...  : memory.current, memory.stat (pgscan, pgmajfault),
                               and memory.pressure (PSI some/full avg10)
"""
import argparse, csv, json, os, statistics, sys, time
from pathlib import Path

PROC_ROOT = Path(os.environ.get("PROC_ROOT", "/proc"))
CGROUP_ROOT = Path(os.environ.get("CGROUP_ROOT", "/sys/fs/cgroup"))

COLUMNS = [
    "timestamp_unix", "elapsed_sec", "pid", "alive", "load_mode", "tokens_per_sec",
    "VmRSS_kB", "VmLck_kB", "RssFile_kB", "RssAnon_kB", "oom_score", "oom_score_adj",
    "proc_minflt", "proc_majflt", "cgroup_path", "cgroup_memory_current_bytes",
    "cgroup_pgscan", "cgroup_pgmajfault", "psi_some_avg10", "psi_full_avg10", "tps_fresh",
]
# run_llm.sh rewrites tokens_per_sec every 0.5 s (0.00 after 2 s without a token). A file older
# than this means its WRITER stalled, so the value is stale: such samples are kept in the
# timeseries (tps_fresh=0) but left out of the tok/s summary, not counted as 0.0 (which would
# bias tok/s downward). Same rule as harness/run.sh's watch loop.
TPS_STALE_S = 2.0


def read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return default


def sample(pid: int, state_dir: Path, start_mono: float) -> dict:
    proc = PROC_ROOT / str(pid)
    alive = pid > 0 and (proc / "status").exists()
    row = {
        "timestamp_unix": round(time.time(), 3), "elapsed_sec": round(time.monotonic() - start_mono, 3),
        "pid": pid, "alive": int(alive), "load_mode": read_text(state_dir / "load_mode", "mmap") or "mmap",
        "tokens_per_sec": 0.0, "VmRSS_kB": 0, "VmLck_kB": 0, "RssFile_kB": 0, "RssAnon_kB": 0,
        "oom_score": 0, "oom_score_adj": 0, "proc_minflt": 0, "proc_majflt": 0, "cgroup_path": "",
        "cgroup_memory_current_bytes": 0, "cgroup_pgscan": 0, "cgroup_pgmajfault": 0,
        "psi_some_avg10": 0.0, "psi_full_avg10": 0.0, "tps_fresh": 0,
    }
    if not alive:
        return row
    try:
        row["tokens_per_sec"] = round(float(read_text(state_dir / "tokens_per_sec", "0")), 2)
        row["tps_fresh"] = int(time.time() - (state_dir / "tokens_per_sec").stat().st_mtime <= TPS_STALE_S)
    except (ValueError, OSError):
        pass

    for line in read_text(proc / "status").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].rstrip(":") in ("VmRSS", "VmLck", "RssFile", "RssAnon"):
            row[f"{parts[0].rstrip(':')}_kB"] = int(parts[1])

    for field in ("oom_score", "oom_score_adj"):
        val = read_text(proc / field)
        if val.lstrip("-").isdigit():
            row[field] = int(val)

    stat_raw = read_text(proc / "stat")
    if ")" in stat_raw:
        fields = stat_raw[stat_raw.rfind(")") + 2:].split()
        if len(fields) > 9:
            row["proc_minflt"], row["proc_majflt"] = int(fields[7]), int(fields[9])

    # Resolve cgroup v2 path from /proc/<pid>/cgroup (line starting with "0::")
    for line in read_text(proc / "cgroup").splitlines():
        if line.startswith("0::"):
            cg_dir = CGROUP_ROOT / line.split("::", 1)[1].lstrip("/")
            if cg_dir.exists():
                row["cgroup_path"] = str(cg_dir)
                cur = read_text(cg_dir / "memory.current")
                if cur.isdigit():
                    row["cgroup_memory_current_bytes"] = int(cur)
                for sline in read_text(cg_dir / "memory.stat").splitlines():
                    sp = sline.split()
                    if len(sp) == 2 and sp[0] in ("pgscan", "pgmajfault"):
                        row[f"cgroup_{sp[0]}"] = int(sp[1])
                psi_path = cg_dir / "memory.pressure"
                if not psi_path.exists():
                    psi_path = PROC_ROOT / "pressure/memory"
                for pline in read_text(psi_path).splitlines():
                    pp = pline.split()
                    if pp and pp[0] in ("some", "full"):
                        for kv in pp[1:]:
                            if kv.startswith("avg10="):
                                row[f"psi_{pp[0]}_avg10"] = float(kv.split("=", 1)[1])
            break
    return row


def summarize(rows: list) -> dict:
    alive = [r for r in rows if r["alive"]]
    # Rows without the column (older timeseries) count as fresh.
    tps = [float(r["tokens_per_sec"]) for r in alive if int(r.get("tps_fresh", 1))]
    rss = [r["VmRSS_kB"] for r in alive if r["VmRSS_kB"] > 0]
    rfile = [r["RssFile_kB"] for r in alive if r["VmRSS_kB"] > 0]
    oom = [r["oom_score"] for r in alive if r["VmRSS_kB"] > 0]
    first, last = (alive[0], alive[-1]) if alive else (rows[0], rows[-1])
    return {
        "pid": first["pid"], "load_mode": first["load_mode"], "samples": len(rows),
        "survived": bool(rows[-1]["alive"]),
        "median_tokens_per_sec": round(statistics.median(tps), 2) if tps else 0.0,
        "min_tokens_per_sec": round(min(tps), 2) if tps else 0.0,
        "initial_VmRSS_kB": rss[0] if rss else 0, "min_VmRSS_kB": min(rss) if rss else 0,
        "VmRSS_shrink_kB": (rss[0] - min(rss)) if rss else 0,
        "RssFile_shrink_kB": (rfile[0] - min(rfile)) if rfile else 0,
        "max_VmLck_kB": max((r["VmLck_kB"] for r in alive), default=0),
        "initial_oom_score": oom[0] if oom else 0, "min_oom_score": min(oom) if oom else 0,
        "oom_score_drop": (oom[0] - min(oom)) if oom else 0,
        "cgroup_pgscan_delta": max(0, last["cgroup_pgscan"] - first["cgroup_pgscan"]),
        "cgroup_pgmajfault_delta": max(0, last["cgroup_pgmajfault"] - first["cgroup_pgmajfault"]),
        "proc_majflt_delta": max(0, last["proc_majflt"] - first["proc_majflt"]),
        "max_psi_some_avg10": max((r["psi_some_avg10"] for r in rows), default=0.0),
        "max_psi_full_avg10": max((r["psi_full_avg10"] for r in rows), default=0.0),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Sample LLM throughput and /proc + cgroup v2 memory stats.")
    ap.add_argument("--pid", type=int, default=None, help="LLM PID (default: read from state-dir/llm.pid)")
    ap.add_argument("--state-dir", default=None, help="State dir (/run/starving-llm or /tmp/starving-llm)")
    ap.add_argument("--duration", type=float, default=10.0, help="Sampling duration in seconds (default: 10)")
    ap.add_argument("--interval", type=float, default=0.5, help="Poll interval in seconds (default: 0.5)")
    ap.add_argument("--format", choices=("csv", "json", "summary", "summary-json", "summary-csv"), default="csv")
    ap.add_argument("-o", "--output", default=None, help="Output file path (default: stdout)")
    ap.add_argument("--summary-out", default=None, help="Optional file path to also write summary JSON")
    args = ap.parse_args()

    state_dir = Path(args.state_dir) if args.state_dir else (
        Path("/run/starving-llm") if Path("/run/starving-llm").exists() else Path("/tmp/starving-llm")
    )
    pid_str = read_text(state_dir / "llm.pid")
    pid = args.pid or (int(pid_str) if pid_str.isdigit() else 0)
    if pid <= 0 or not (PROC_ROOT / str(pid) / "status").exists():
        print(f"[measure_tokens.py] ERROR: No running LLM found (state_dir={state_dir})", file=sys.stderr)
        return 1

    out = open(args.output, "w", encoding="utf-8", newline="") if args.output else sys.stdout
    writer = csv.DictWriter(out, fieldnames=COLUMNS) if args.format == "csv" else None
    if writer:
        writer.writeheader()

    rows, start = [], time.monotonic()
    while True:
        row = sample(pid, state_dir, start)
        rows.append(row)
        if writer:
            writer.writerow(row)
            out.flush()
        elif args.format == "json":
            out.write(json.dumps(row) + "\n")
            out.flush()
        now = time.monotonic()
        if now - start >= args.duration or not row["alive"]:
            break
        time.sleep(max(0.05, min(args.interval, start + args.duration - now)))

    if args.format in ("summary", "summary-json", "summary-csv") or args.summary_out:
        s = summarize(rows)
        if args.summary_out:
            Path(args.summary_out).write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
        if args.format == "summary-csv":
            w = csv.DictWriter(out, fieldnames=list(s.keys()))
            w.writeheader()
            w.writerow(s)
        elif args.format in ("summary", "summary-json"):
            out.write(json.dumps(s, indent=2) + "\n")
    if out is not sys.stdout:
        out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
