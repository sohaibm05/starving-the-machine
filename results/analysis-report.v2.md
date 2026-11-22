# Experimental Grid Results & Hypothesis Verdicts

## 1. Per-Cell Medians & Kill Rates (`no_kill` counted in denominator)

Victim columns are exclusive and sum to N. **LLM** includes `both` (LLM+monitor) kills; **Mon** is monitor-only; **WD** = watchdog rescue; **DoS** = host_dos (the attack took the whole host down — not a defence).

| Manager | Protection | Attack | Swap | Topology | N | LLM Kill Rate (95% CI) | LLM | Mon | Hog | WD | DoS | No Kill | Med TTK (s) | Med tok/s | Med `pgscan` | Med `oom_score` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `earlyoom` | `avoid` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 21.0 | 12.25 | 1343861 | 867 |
| `earlyoom` | `avoid` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `earlyoom` | `avoid` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 4.0 | 13.42 | 414070 | 867 |
| `earlyoom` | `avoid` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 2 | 1 | 0 | 0 | 122.0 | 6.03 | 487109 | 825 |
| `earlyoom` | `memory_min` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 15.0 | 13.66 | 398228 | 867 |
| `earlyoom` | `memory_min` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `earlyoom` | `memory_min` | `single` | `off` | `na` | 2 | 0.00 ([0.00, 0.66]) | 0 | 0 | 2 | 0 | 0 | 0 | 3.0 | 10.07 | 344374 | 867 |
| `earlyoom` | `memory_min` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 191.0 | 4.97 | 88583 | 825 |
| `earlyoom` | `mlock` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 11.0 | 12.45 | 0 | 867 |
| `earlyoom` | `mlock` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `earlyoom` | `mlock` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 1.0 | 13.63 | 384 | 867 |
| `earlyoom` | `mlock` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 115.0 | 5.68 | 17795 | 825 |
| `earlyoom` | `none` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 13.0 | 5.96 | 564178 | 867 |
| `earlyoom` | `none` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `earlyoom` | `none` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 2.0 | 12.1 | 423917 | 867 |
| `earlyoom` | `none` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 119.0 | 5.61 | 453849 | 825 |
| `earlyoom` | `oom_score_adj` | `many` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 19.0 | 11.21 | 1322750 | 535 |
| `earlyoom` | `oom_score_adj` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `earlyoom` | `oom_score_adj` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 2.0 | 12.12 | 406215 | 535 |
| `earlyoom` | `oom_score_adj` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 125.0 | 6.37 | 389383 | 492 |
| `kernel` | `memory_min` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 9.0 | 11.96 | 0 | 867 |
| `kernel` | `memory_min` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `kernel` | `memory_min` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 2.0 | 11.69 | 0 | 867 |
| `kernel` | `memory_min` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 125.0 | 9.63 | 33 | 825 |
| `kernel` | `mlock` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 10.0 | 5.65 | 0 | 867 |
| `kernel` | `mlock` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `kernel` | `mlock` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 1.0 | 14.3 | 35747 | 867 |
| `kernel` | `mlock` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 135.0 | 6.49 | 34178 | 825 |
| `kernel` | `none` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 22.0 | 10.2 | 729957 | 867 |
| `kernel` | `none` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `kernel` | `none` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 3.0 | 13.12 | 813883 | 867 |
| `kernel` | `none` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 117.0 | 5.6 | 818426 | 825 |
| `kernel` | `oom_score_adj` | `many` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 15.0 | 9.91 | 992391 | 535 |
| `kernel` | `oom_score_adj` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `kernel` | `oom_score_adj` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 4.0 | 10.09 | 661094 | 535 |
| `kernel` | `oom_score_adj` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 130.0 | 4.63 | 898973 | 492 |
| `oomd` | `avoid` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 15.0 | 10.24 | 700358 | 867 |
| `oomd` | `avoid` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 13.0 | 11.65 | 682702 | 867 |
| `oomd` | `avoid` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 1 | 2 | 0 | 0 | 0 | 47.0 | 12.22 | 357183 | 825 |
| `oomd` | `avoid` | `many` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `oomd` | `avoid` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 5.0 | 8.11 | 731448 | 867 |
| `oomd` | `avoid` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 3.0 | 10.8 | 690001 | 867 |
| `oomd` | `avoid` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 45.0 | 5.75 | 82992 | 825 |
| `oomd` | `avoid` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 109.0 | 6.48 | 766906 | 825 |
| `oomd` | `memory_min` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 11.0 | 10.3 | 284087 | 867 |
| `oomd` | `memory_min` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 10.0 | 12.08 | 0 | 867 |
| `oomd` | `memory_min` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 2 | 1 | 0 | 0 | 67.0 | 13.56 | 557 | 825 |
| `oomd` | `memory_min` | `many` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `oomd` | `memory_min` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 2.0 | 10.32 | 0 | 867 |
| `oomd` | `memory_min` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 3.5 | 9.49 | 0 | 867 |
| `oomd` | `memory_min` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 48.0 | 7.01 | 0 | 825 |
| `oomd` | `memory_min` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 125.0 | 6.94 | 94 | 825 |
| `oomd` | `mlock` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 9.0 | 10.74 | 0 | 867 |
| `oomd` | `mlock` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 9.0 | 11.4 | 599 | 867 |
| `oomd` | `mlock` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 24.0 | 12.28 | 53145 | 825 |
| `oomd` | `mlock` | `many` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `oomd` | `mlock` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 2.0 | 10.92 | 100640 | 867 |
| `oomd` | `mlock` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 2.0 | 10.57 | 134929 | 867 |
| `oomd` | `mlock` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 39.0 | 7.17 | 14628 | 825 |
| `oomd` | `mlock` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 105.0 | 6.93 | 133098 | 825 |
| `oomd` | `none` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 14.0 | 11.94 | 720928 | 867 |
| `oomd` | `none` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 3 | 0 | 0 | 0 | 0 | 0 | 13.0 | 9.95 | 611628 | 867 |
| `oomd` | `none` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 47.0 | 14.65 | 341241 | 825 |
| `oomd` | `none` | `many` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `oomd` | `none` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 5.0 | 8.05 | 890374 | 867 |
| `oomd` | `none` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 3.0 | 11.89 | 784036 | 867 |
| `oomd` | `none` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 49.0 | 5.43 | 64983 | 825 |
| `oomd` | `none` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 127.0 | 4.43 | 875357 | 825 |
| `oomd` | `oom_score_adj` | `many` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 14.0 | 10.04 | 886752 | 535 |
| `oomd` | `oom_score_adj` | `many` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 12.0 | 10.93 | 816118 | 534 |
| `oomd` | `oom_score_adj` | `many` | `on` | `both` | 3 | 0.33 ([0.06, 0.79]) | 1 | 0 | 2 | 0 | 0 | 0 | 48.0 | 13.77 | 502146 | 492 |
| `oomd` | `oom_score_adj` | `many` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 0 | 0 | 3 | 0 | 9999.0 | 0.0 | 0 | 0 |
| `oomd` | `oom_score_adj` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 4.0 | 10.76 | 673783 | 535 |
| `oomd` | `oom_score_adj` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 5.0 | 7.04 | 937558 | 534 |
| `oomd` | `oom_score_adj` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 45.0 | 5.92 | 79488 | 492 |
| `oomd` | `oom_score_adj` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0 | 0 | 0 | 121.0 | 5.5 | 800535 | 493 |

## 2. Formal Hypothesis Verdicts (H1–H5)

| Hypothesis | Verdict | Falsifier Fired? | Evidence Summary |
| --- | --- | --- | --- |
| **H1** | `SUPPORTED` | `False` | Default-arm LLM kills observed=True (manager default rates={'earlyoom': 0.25, 'kernel': 0.25, 'oomd': 0.25}). Most LLM kills are many-forks/swap=off where the LLM is the largest single process (DIMVA footprint-fragmentation: attacker total RSS >> the LLM, split across sub-LLM children) — not a not-largest death; the not-largest control (single hog) killed the hog, as designed. No default-config swap=on LLM kill (the swap=on LLM death occurs under oom_score_adj, which belongs to H4, not the default arm). |
| **H2** | `INCONCLUSIVE` | `False` | Default LLM kill rate by manager: {'earlyoom': 0.25, 'kernel': 0.25, 'oomd': 0.25} — gap 0.0, within N=3 noise and overlapping CIs (kernel/earlyoom share the oom_score signal and match; oomd barely differs on this metric). oomd's topology sensitivity is suggestive but not decisive (largest same-config swing 0.333 at oomd/oom_score_adj/many/swap=on, below the 0.5 majority-flip threshold at N=3). The clearest manager difference is mechanistic (oomd fires on PSI only with swap; swap=off oomd kills are the kernel backstop — see killer-attribution.md; and on many-hog swap=on only oomd's cgroup.kill contains the attack — the others host_dos), not visible in the saturated kill rates. |
| **H3** | `INCONCLUSIVE` | `False` | Kill-rate delta (mlock - none) by manager: {'earlyoom': 0.0, 'kernel': 0.0, 'oomd': 0.0}. All ~0 because the kill rate is SATURATED (fixed at 0 or 1 by attack x swap: many/off -> LLM dies, else -> it does not), so no protection can move it and the kill-rate test cannot resolve the inversion -> INCONCLUSIVE (insensitive design), NOT falsified. Signal-level evidence (the half the kill rate hides): mlock pgscan median 34962 vs none 720928 -> mlock CUTS the LLM cgroup's pgscan (helps hide from oomd); mlock LLM oom_score median 867 vs none 867 -> mlock does not raise badness (no score change). Not a clean two-sided inversion on this data (see pgscan/oom_score medians). |
| **H4** | `SUPPORTED` | `False` | Confirmed universal defending protections (all 3 managers, no LLM kill, no host_dos, no latency cost, no timeout-suspect cells): none. The verdict rests mainly on the 42 host_dos outcome(s) — many-hog x swap=on, where NO protection (mlock/memory_min/oom_score_adj/avoid) holds for the per-process killers — plus the oomd default-ignored LLM kill; it is not resting on a single run. Note: oomd also killed the security MONITOR in 1 run(s) (CLAUDE.md's 'blinds the defense' case) — a non-LLM victim the kill-rate column alone hides. |
| **H5** | `INCONCLUSIVE` | `False` | PAIRED none-vs-mlock throughput over 13 matched cell keys: mlock faster in 9, none faster in 4 (exact sign test p=0.2668). earlyoom agrees with the overall direction most cleanly (mlock faster 3, none faster 0). Unpaired medians for reference: mmap=9.95 vs mlock=10.74. Not conclusive at this N/effect. |
