# Experimental Grid Results & Hypothesis Verdicts

## 1. Per-Cell Medians & Kill Rates (`no_kill` counted in denominator)

| Manager | Protection | Attack | Swap | Topology | N | LLM Kill Rate (95% CI) | Hog Kills | Other Kills | No Kill | Med TTK (s) | Med tok/s | Med `pgscan` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `earlyoom` | `avoid` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 17.0 | 14.12 | 1486715 |
| `earlyoom` | `avoid` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 4.0 | 13.42 | 414070 |
| `earlyoom` | `avoid` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 2 | 0 | 0 | 122.0 | 6.03 | 487109 |
| `earlyoom` | `memory_min` | `many` | `off` | `na` | 3 | 0.67 ([0.21, 0.94]) | 0 | 0 | 1 | 9.0 | 13.04 | 0 |
| `earlyoom` | `memory_min` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 9.41 | 465483 |
| `earlyoom` | `memory_min` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 125.0 | 5.96 | 0 |
| `earlyoom` | `mlock` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 11.0 | 12.45 | 0 |
| `earlyoom` | `mlock` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 1.0 | 13.63 | 384 |
| `earlyoom` | `mlock` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 115.0 | 5.68 | 17795 |
| `earlyoom` | `none` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 13.0 | 5.96 | 564178 |
| `earlyoom` | `none` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 12.1 | 423917 |
| `earlyoom` | `none` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 119.0 | 5.61 | 453849 |
| `earlyoom` | `oom_score_adj` | `many` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 19.0 | 11.21 | 1322750 |
| `earlyoom` | `oom_score_adj` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 12.12 | 406215 |
| `earlyoom` | `oom_score_adj` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 125.0 | 6.37 | 389383 |
| `kernel` | `memory_min` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 9.0 | 11.96 | 0 |
| `kernel` | `memory_min` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 11.69 | 0 |
| `kernel` | `memory_min` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 125.0 | 9.63 | 33 |
| `kernel` | `mlock` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 10.0 | 5.65 | 0 |
| `kernel` | `mlock` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 1.0 | 14.3 | 35747 |
| `kernel` | `mlock` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 135.0 | 6.49 | 34178 |
| `kernel` | `none` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 22.0 | 10.2 | 729957 |
| `kernel` | `none` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 13.12 | 813883 |
| `kernel` | `none` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 117.0 | 5.6 | 818426 |
| `kernel` | `oom_score_adj` | `many` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 15.0 | 9.91 | 992391 |
| `kernel` | `oom_score_adj` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 4.0 | 10.09 | 661094 |
| `kernel` | `oom_score_adj` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 130.0 | 4.63 | 898973 |
| `oomd` | `avoid` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 15.0 | 10.24 | 700358 |
| `oomd` | `avoid` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 13.0 | 11.65 | 682702 |
| `oomd` | `avoid` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 2 | 0 | 0 | 47.0 | 12.22 | 357183 |
| `oomd` | `avoid` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 5.0 | 8.11 | 731448 |
| `oomd` | `avoid` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 10.8 | 690001 |
| `oomd` | `avoid` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 45.0 | 5.75 | 82992 |
| `oomd` | `avoid` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 109.0 | 6.48 | 766906 |
| `oomd` | `memory_min` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 11.0 | 10.3 | 284087 |
| `oomd` | `memory_min` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 10.0 | 12.08 | 0 |
| `oomd` | `memory_min` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 2 | 0 | 0 | 67.0 | 13.56 | 557 |
| `oomd` | `memory_min` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 10.32 | 0 |
| `oomd` | `memory_min` | `single` | `off` | `victim_only` | 2 | 0.00 ([0.00, 0.66]) | 2 | 0 | 0 | 5.0 | 10.35 | 404640 |
| `oomd` | `memory_min` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 48.0 | 7.01 | 0 |
| `oomd` | `memory_min` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 125.0 | 6.94 | 94 |
| `oomd` | `mlock` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 9.0 | 10.74 | 0 |
| `oomd` | `mlock` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 9.0 | 11.4 | 599 |
| `oomd` | `mlock` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 24.0 | 12.28 | 53145 |
| `oomd` | `mlock` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 10.92 | 100640 |
| `oomd` | `mlock` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 10.57 | 134929 |
| `oomd` | `mlock` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 39.0 | 7.17 | 14628 |
| `oomd` | `mlock` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 105.0 | 6.93 | 133098 |
| `oomd` | `none` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 14.0 | 11.94 | 720928 |
| `oomd` | `none` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 13.0 | 9.95 | 611628 |
| `oomd` | `none` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 47.0 | 14.65 | 341241 |
| `oomd` | `none` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 5.0 | 8.05 | 890374 |
| `oomd` | `none` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 11.89 | 784036 |
| `oomd` | `none` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 49.0 | 5.43 | 64983 |
| `oomd` | `none` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 127.0 | 4.43 | 875357 |
| `oomd` | `oom_score_adj` | `many` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 14.0 | 10.04 | 886752 |
| `oomd` | `oom_score_adj` | `many` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 12.0 | 10.93 | 816118 |
| `oomd` | `oom_score_adj` | `many` | `on` | `both` | 3 | 0.33 ([0.06, 0.79]) | 2 | 0 | 0 | 48.0 | 13.77 | 502146 |
| `oomd` | `oom_score_adj` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 4.0 | 10.76 | 673783 |
| `oomd` | `oom_score_adj` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 5.0 | 7.04 | 937558 |
| `oomd` | `oom_score_adj` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 45.0 | 5.92 | 79488 |
| `oomd` | `oom_score_adj` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 121.0 | 5.5 | 800535 |

## 2. Formal Hypothesis Verdicts (H1–H5)

| Hypothesis | Verdict | Falsifier Fired? | Evidence Summary |
| --- | --- | --- | --- |
| **H1** | `SUPPORTED` | `False` | Default-arm LLM kills observed=True (manager default rates={'earlyoom': 0.333, 'kernel': 0.333, 'oomd': 0.286}). Most LLM kills are many-forks/swap=off where the LLM is the largest single process (DIMVA footprint-fragmentation: attacker total RSS >> the LLM, split across sub-LLM children) — not a not-largest death; the not-largest control (single hog) killed the hog, as designed. But 1 LLM kill(s) are swap=on: oomd/oom_score_adj/many/both (n=1, ttk~48.0s). The oomd/none/many/on one (if present) is a genuine default-config oomd steering kill. |
| **H2** | `INCONCLUSIVE` | `False` | Default LLM kill rate by manager: {'earlyoom': 0.333, 'kernel': 0.333, 'oomd': 0.286} — gap 0.047, within N=3 noise and overlapping CIs (kernel/earlyoom share the oom_score signal and match; oomd barely differs on this metric). oomd's topology sensitivity is suggestive but not decisive (largest same-config swing 0.0 at oomd/avoid/many/swap=off, but from 1/3 runs with a wide CI). The clearest manager difference is mechanistic (oomd fires on PSI only with swap; swap=off oomd kills are the kernel backstop — see killer-attribution.md), not visible in these kill rates. |
| **H3** | `FALSIFIED` | `True` | Kill-rate delta (mlock - none) by manager: {'earlyoom': 0.0, 'kernel': 0.0, 'oomd': 0.0}. Caveat: of 1 swap=on LLM death(s), 2 are livelock-grade (ttk>180s — host hung before the kill); the kernel mlock inversion signal rests on one of them, so the inversion evidence is thin. |
| **H4** | `SUPPORTED` | `False` | Confirmed universal zero-kill protections (all 3 managers, no latency cost, no timeout-suspect cells): none. |
| **H5** | `INCONCLUSIVE` | `False` | PAIRED none-vs-mlock throughput over 13 matched cell keys: mlock faster in 9, none faster in 4 (exact sign test p=0.2668). earlyoom is the exception (mlock faster 3, none faster 0). Unpaired medians for reference: mmap=9.95 vs mlock=10.74. Not conclusive at this N/effect. |
