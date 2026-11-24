# Steering sweep, 64 MB size re-run (steer_sweep_v2.csv), 2026-11-24

Why: the original sweep's three 64 MB LLM deaths were `killer=unknown` (the printk ring-buffer
overrun). Re-run with the current harness (live kernel-log capture, systemd per-unit verdict,
`kill_ttk_s`): `harness/steer_sweep.sh --sizes 64 --repeats 3 --out steer_sweep_v2.csv`.

Result: **3/3 LLM deaths, all `killer=kernel`**; systemd logged "The kernel OOM killer killed
some processes in this unit" each time (`markers-and-systemd.txt`).

| repeat | killer | loop ttk | `kill_ttk_s` | systemd: marker → kill message |
| --- | --- | --- | --- | --- |
| 1 | kernel | 43 s | — (marker not in the live capture; left empty, not guessed) | 19.7 s |
| 2 | kernel | 112 s | 17.6 s | 17.8 s |
| 3 | kernel | 92 s | 19.2 s | 19.9 s |

The original `steer_sweep.csv` is kept as the dose-response data (oom_score, tok/s per size);
this file only settles who killed the LLM at 64 MB. Its own medians (oom_score 701, tok/s 8.63)
are within the run-to-run spread of the original's (707, 13.75).
