#!/usr/bin/env python3
"""Cross-reference the Phase 2 re-run evidence (grid_v4 + steering sweep) with its CSVs.

Copied off the VM on 2026-11-24 03:40 UTC+5 (read-only): breadcrumb.txt (cell START/DONE),
watchdog-log.txt (each watchdog kill with age=), journald-drops.txt, rerun-console.txt,
oomctl/ (the re-run oomd cells). The watchdog ran with the per-scope (inode) clock.

The test. Each watchdog kill empties a scope, and only run.sh creates a scope (one per
repeat), so with exactly one kill per repeat, kill i belongs to repeat i, and that repeat's
attack demonstrably ran for at least the kill's `age`. A row whose recorded time_to_kill_s
is much SHORTER than that age (`age - ttk > SLOP_S`) cannot be right: run.sh stopped watching
while the attack was still running. If the outcome is `attacker`, the row is a false
"contained"; if `watchdog`, only its ttk is understated. (`no_kill` and `llm` rows end on the
timeout or on the LLM's own death, so the attack lingering afterwards is expected.)

Run from the repo root:  python results/control/evidence-grid_v4/xref.py
"""
import csv
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SLOP_S = 15   # run.sh starts its clock after the scope populates (<=10 s) + one 3 s poll


def main():
    win = {}
    for line in (HERE / "breadcrumb.txt").read_text().splitlines():
        if m := re.match(r"(\d+) (START|DONE)\s+(\S+)", line):
            win.setdefault(m[3], [None, None])[0 if m[2] == "START" else 1] = int(m[1])
    kills = [(int(m[1]), int(m[2])) for line in (HERE / "watchdog-log.txt").read_text().splitlines()
             if (m := re.match(r"(\d+) \S+ WATCHDOG .* age=(\d+)s", line))]
    rows = defaultdict(list)
    with open(ROOT / "results" / "grid_v4.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows[",".join(r[k] for k in ("manager", "protection", "attack", "swap", "topology"))].append(r)
    with open(ROOT / "results" / "control" / "steer_sweep.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows[f"steer,kernel,none,many,off,na,child_mb={r['child_mb']}"].append(r)

    print("| cell | repeat | killed | ttk s | watchdog kill age s | age - ttk | verdict |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for key, (s, d) in sorted(win.items(), key=lambda kv: kv[1][0] or 0):
        if s is None or d is None or key not in rows:
            continue
        ages = [a for t, a in kills if s <= t <= d + 5]
        rs = sorted(rows[key], key=lambda r: int(r["repeat"]))
        if len(ages) != len(rs):
            print(f"| `{key}` | — | — | — | {ages} | — | {len(ages)} kills vs {len(rs)} repeats: not paired |")
            continue
        for r, a in zip(rs, ages):
            t = int(float(r["time_to_kill_s"]))
            if r["killed"] in ("attacker", "watchdog") and a - t > SLOP_S:
                v = ("FALSE 'contained' — the attack ran on" if r["killed"] == "attacker"
                     else "ttk understated — watch ended early")
            elif r["killed"] in ("attacker", "watchdog"):
                v = "consistent"
            else:
                v = f"ended on {r['killed']}; attack lingered until the watchdog (expected)"
            print(f"| `{key}` | {r['repeat']} | {r['killed']} | {t} | {a} | {a - t:+d} | {v} |")


if __name__ == "__main__":
    main()
