#!/usr/bin/env python3
"""Cross-reference the grid_v3 VM evidence in this folder against results/grid_v3.csv.

Copied off the VM on 2026-11-23 16:00 UTC (read-only; the VM had not rebooted since the
06:04 UTC recovery, so these cover the POST-recovery cells only — the recovery truncated the
breadcrumb and the watchdog log):
  breadcrumb.txt      /opt/starving-grid-breadcrumb.log   (cell START/DONE epochs)
  watchdog-log.txt    /run/starving-watchdog.log          (each kill: epoch, age, cap)
  journald-drops.txt  journalctl -u systemd-journald | grep Missed/Suppressed
  grid_v3-console.txt /tmp/track-a/grid_v3.log            (run.sh console, no timestamps)
  oomctl/             one `oomctl dump` per oomd repeat
  oomd-conf.txt       systemd-analyze cat-config systemd/oomd.conf

Two tests:
1. WATCH ENDED EARLY. A watchdog kill logged with age A, matched to a repeat whose recorded
   time_to_kill_s is T. The watchdog fires only at age > cap, so the attack ran for >= A
   seconds. This script was first written to test a STALE WATCHDOG CLOCK (A > T read as "the
   clock started before the attack"); that reading is RETRACTED: the old watchdog reset its
   clock after every kill and every repeat had one, and grid_v4 (fresh per-inode clock) shows
   the same pattern. A - T > SLOP_S now means run.sh stopped watching while the attack ran on,
   so T understates it (results/control/killer-attribution.md, evidence-grid_v4/).
   Allowance: run.sh starts its clock only after the attacker scope has populated and passed
   its placement checks (up to ~10 s), and the watchdog polls every 3 s: SLOP_S.
   Repeats are sequential and each repeat here has exactly one kill, so kill i <-> repeat i.
2. JOURNAL DROPS. journald 'Missed N kernel messages' events inside each cell's window.
3. OOMD PRESSURE. Each `oomctl dump` (taken at the end of a repeat, AFTER the kill) lists
   every cgroup oomd monitors with its limit and its full-pressure avg10/avg60/avg300. avg60
   and avg300 still span the attack, so they show how close the trigger ever came.

Run from the repo root:  python results/control/evidence-grid_v3/xref.py
"""
import csv
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRID = HERE.parents[2] / "results" / "grid_v3.csv"
SLOP_S = 15   # scope-populate wait (<=10 s) + one watchdog poll (3 s), rounded up


def windows():
    w = {}
    for line in (HERE / "breadcrumb.txt").read_text().splitlines():
        m = re.match(r"(\d+) (START|DONE)\s+(\S+)", line)
        if m:
            w.setdefault(m[3], [None, None])[0 if m[2] == "START" else 1] = int(m[1])
    return {k: v for k, v in w.items() if None not in v}


def watchdog_kills():
    out = []
    for line in (HERE / "watchdog-log.txt").read_text().splitlines():
        m = re.match(r"(\d+) \S+ WATCHDOG .* age=(\d+)s cap=(\d+)s", line)
        if m:
            out.append((int(m[1]), int(m[2]), int(m[3])))
    return out


def journal_drops():
    out = []
    for line in (HERE / "journald-drops.txt").read_text().splitlines():
        m = re.match(r"(\w{3} +\d+ \d\d:\d\d:\d\d) .*Missed (\d+) kernel messages", line)
        if m:
            t = datetime.strptime("2026 " + m[1], "%Y %b %d %H:%M:%S").replace(tzinfo=timezone.utc)
            out.append((int(t.timestamp()), int(m[2])))
    return out


def main():
    rows = defaultdict(list)
    with open(GRID, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["valid"] == "1":
                rows[",".join(r[k] for k in ("manager", "protection", "attack", "swap", "topology"))].append(r)
    wd, drops = watchdog_kills(), journal_drops()

    print("## Per cell (post-recovery cells with a watchdog kill, a journal drop, or killer=unknown)\n")
    print("| cell | grid_v3 outcomes | time_to_kill_s | watchdog kills (age s) | journald drop events / messages missed |")
    print("| --- | --- | --- | --- | --- |")
    for key, (s, d) in sorted(windows().items(), key=lambda kv: kv[1][0]):
        kills = [a for t, a, _ in wd if s <= t <= d + 5]
        dr = [n for t, n in drops if s <= t <= d + 5]
        rs = rows.get(key, [])
        if kills or dr or any(r["killer"] == "unknown" for r in rs):
            out = ", ".join(f"{k} {v}" for k, v in Counter(f"{r['killed']}/{r['killer'] or '-'}" for r in rs).items())
            print(f"| `{key}` | {out} | {', '.join(r['time_to_kill_s'] for r in rs)} | "
                  f"{', '.join(map(str, kills)) or '—'} | {len(dr)} / {sum(dr)} |")

    print("\n## Watch-ended-early test, repeat by repeat (kill i <-> repeat i)\n")
    print("| cell | repeat | killed | time_to_kill_s T | watchdog age A | A - T | verdict |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for key, (s, d) in sorted(windows().items(), key=lambda kv: kv[1][0]):
        if ",oom_score_adj,many,off," not in key:
            continue
        kills = [a for t, a, _ in wd if s <= t <= d + 5]
        rs = sorted(rows.get(key, []), key=lambda r: int(r["repeat"]))
        if len(kills) != len(rs):
            print(f"| `{key}` | — | — | — | — | — | {len(kills)} kills vs {len(rs)} repeats: not paired |")
            continue
        for r, a in zip(rs, kills):
            t = int(float(r["time_to_kill_s"]))
            if r["killed"] != "watchdog":
                verdict = "kill came after this row was decided (no_kill at the timeout)"
            elif a - t > SLOP_S:
                verdict = f"attack ran {a - t} s past the recorded ttk — run.sh stopped watching early"
            elif a > t:
                verdict = f"within the {SLOP_S} s launch/poll slop — not evidence either way"
            else:
                verdict = "consistent (run.sh saw the kill late, not early)"
            print(f"| `{key}` | {r['repeat']} | {r['killed']} | {t} | {a} | {a - t:+d} | {verdict} |")

    print("\n## oomd monitored cgroups at dump time (max over the cell's repeats)\n")
    print("| oomd cell (protection_attack_swap_topology) | monitored cgroup | limit | max avg10 | max avg60 | max avg300 |")
    print("| --- | --- | --- | --- | --- | --- |")
    per: dict = defaultdict(lambda: defaultdict(lambda: [None, 0.0, 0.0, 0.0]))
    for f in sorted((HERE / "oomctl").glob("*_r*.txt")):
        cell = re.sub(r"_r\d+\.txt$", "", f.name)
        path = None
        for line in f.read_text().splitlines():
            if m := re.match(r"\s+Path: (\S+)", line):
                path = m[1]
            elif path and (m := re.match(r"\s+Memory Pressure Limit: (\S+)", line)):
                per[cell][path][0] = m[1]
            elif path and (m := re.match(r"\s+Pressure: Avg10: ([\d.]+), Avg60: ([\d.]+), Avg300: ([\d.]+)", line)):
                p = per[cell][path]
                p[1], p[2], p[3] = max(p[1], float(m[1])), max(p[2], float(m[2])), max(p[3], float(m[3]))
    for cell in sorted(per):
        for path, (lim, a10, a60, a300) in sorted(per[cell].items()):
            if path.startswith("/system.slice") or path == "/user.slice" or "user@" in path:
                print(f"| `{cell}` | `{path}` | {lim} | {a10} | {a60} | {a300} |")


if __name__ == "__main__":
    main()
