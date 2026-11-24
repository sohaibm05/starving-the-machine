#!/usr/bin/env python3
"""grid_v6: recorded time-to-kill vs the time-to-kill the system logs show.

Copied off the VM on 2026-11-24 (read-only): breadcrumb.txt, watchdog-log.txt (one watchdog kill
per repeat, with the scope's age), llm-unit-messages.txt (systemd's "The kernel OOM killer killed
some processes in this unit" for starving-llm.service, one per LLM death), rerun6-console.txt.

For repeat i (sequential, one watchdog kill and one LLM kill each):
  attack start   = watchdog kill time - age          (the attacker scope's creation)
  LLM kill time  = systemd's unit message time        (PID 1 logs it ~1 s after the kernel kill)
  logged ttk     = LLM kill time - attack start
The recorded time_to_kill_s is when run.sh's watch loop NOTICED the death; the loop stalls under
the thrash, so it can be much later.

Run from the repo root:  python results/control/evidence-grid_v6/xref.py
"""
import csv
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def main():
    wd = [(int(m[1]), int(m[2])) for line in (HERE / "watchdog-log.txt").read_text().splitlines()
          if (m := re.match(r"(\d+) \S+ WATCHDOG .* age=(\d+)s", line))]
    kills = [float(line.split()[0]) for line in (HERE / "llm-unit-messages.txt").read_text().splitlines()
             if "The kernel OOM killer killed" in line]
    with open(ROOT / "results" / "grid_v6.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(wd) == len(kills) == len(rows), (len(wd), len(kills), len(rows))

    print("| cell | repeat | recorded ttk s | logged ttk s | attack lived s | killer | systemd says |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for r, (wd_t, age), k in zip(rows, wd, kills):
        start = wd_t - age
        cell = f"{r['manager']}/{r['topology']}"
        print(f"| `{cell}` | {r['repeat']} | {r['time_to_kill_s']} | {k - start:.0f} | {age} "
              f"| {r['killer']} | kernel ({r['llm_unit_result']}) |")


if __name__ == "__main__":
    main()
