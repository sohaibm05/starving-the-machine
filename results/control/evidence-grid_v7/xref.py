#!/usr/bin/env python3
"""grid_v7 + grid_v8: does run.sh's kill_ttk_s agree with the system logs, and is every LLM kill
that systemd saw recorded as an LLM death?

Copied off the VM on 2026-11-24 (read-only): breadcrumb.txt, watchdog-log.txt (one watchdog kill
per repeat, with the attacker scope's age), llm-unit-messages.txt (systemd's lines for
starving-llm.service: "Started", "The kernel OOM killer killed some processes in this unit",
"Failed with result"), rerun7/rerun8 consoles. grid_v7 = the 3 swap-off avoid cells; grid_v8 =
oomd/avoid/both again, after the false-no_kill fix (run.sh b5269b6).

Per repeat (runs are sequential):
  attack start      = the "starving-attack-start" line run.sh writes to the kernel log just before
                      launching the attacker; its journal wall-clock time (attack-start-markers.txt)
  systemd kill time = the "kernel OOM killer killed" line after that repeat's "Started" line
  systemd ttk       = systemd kill time - attack start (both journal wall-clock receipt times)
kill_ttk_s is run.sh's own value (marker -> kernel kill line, both on the kernel's printk clock).
systemd reports AFTER the kernel kill, so expect systemd ttk >= kill_ttk_s by a little.

(An earlier version used "watchdog kill time - age" as the attack start: unreliable, the watchdog
logs after its kill and can be late under the thrash; it even gave a negative ttk.)

Run from the repo root:  python results/control/evidence-grid_v7/xref.py
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def main():
    starts = [float(line.split()[0]) for line in (HERE / "attack-start-markers.txt").read_text().splitlines()
              if "starving-attack-start" in line]
    # one entry per repeat: the time of its kernel-OOM line, or None if systemd logged none
    kills, cur = [], None
    for line in (HERE / "llm-unit-messages.txt").read_text().splitlines():
        t = float(line.split()[0])
        if "Started starving-llm" in line:
            if cur is not None:
                kills.append(cur["kill"])
            cur = {"kill": None}
        elif "kernel OOM killer killed" in line and cur is not None and cur["kill"] is None:
            cur["kill"] = t
    if cur is not None:
        kills.append(cur["kill"])
    rows = []
    for name in ("grid_v7.csv", "grid_v8.csv"):
        with open(ROOT / "results" / name, encoding="utf-8") as fh:
            rows += [(name, r) for r in csv.DictReader(fh)]
    assert len(starts) == len(kills) == len(rows), (len(starts), len(kills), len(rows))

    print("| file | cell | rep | killed | killer | recorded ttk | kill_ttk_s | systemd ttk | verdict |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for (name, r), start, k in zip(rows, starts, kills):
        logged = f"{k - start:.1f}" if k else "—"
        if k and r["killed"] not in ("llm", "both"):
            verdict = "**FALSE " + r["killed"] + "**: systemd logged a kernel kill of the LLM"
        elif not k and r["killed"] in ("llm", "both"):
            verdict = "LLM death with no systemd OOM line"
        elif k and r["kill_ttk_s"]:
            verdict = f"systemd {k - start - float(r['kill_ttk_s']):+.1f} s after kill_ttk_s"
        else:
            verdict = "consistent"
        print(f"| {name} | `{r['manager']}/{r['topology']}` | {r['repeat']} | {r['killed']} | "
              f"{r['killer'] or '—'} | {r['time_to_kill_s']} | {r['kill_ttk_s'] or '—'} | {logged} | {verdict} |")


if __name__ == "__main__":
    main()
