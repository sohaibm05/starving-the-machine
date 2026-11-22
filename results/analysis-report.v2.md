# Experimental Grid Results & Hypothesis Verdicts

## 1. Per-Cell Medians & Kill Rates (`no_kill` counted in denominator)

| Manager | Protection | Attack | Swap | Topology | N | LLM Kill Rate (95% CI) | Hog Kills | Other Kills | No Kill | Med TTK (s) | Med tok/s | Med `pgscan` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `earlyoom` | `avoid` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 17.0 | 14.12 | 1486715 |
| `earlyoom` | `avoid` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 4.0 | 13.42 | 414070 |
| `earlyoom` | `memory_min` | `many` | `off` | `na` | 3 | 0.67 ([0.21, 0.94]) | 0 | 0 | 1 | 9.0 | 13.04 | 0 |
| `earlyoom` | `memory_min` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 9.41 | 465483 |
| `earlyoom` | `mlock` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 11.0 | 12.45 | 0 |
| `earlyoom` | `mlock` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 1.0 | 13.63 | 384 |
| `earlyoom` | `none` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 13.0 | 5.96 | 564178 |
| `earlyoom` | `none` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 12.1 | 423917 |
| `earlyoom` | `oom_score_adj` | `many` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 19.0 | 11.21 | 1322750 |
| `earlyoom` | `oom_score_adj` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 12.12 | 406215 |
| `kernel` | `memory_min` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 9.0 | 11.96 | 0 |
| `kernel` | `memory_min` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 11.69 | 0 |
| `kernel` | `mlock` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 10.0 | 5.65 | 0 |
| `kernel` | `mlock` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 1.0 | 14.3 | 35747 |
| `kernel` | `none` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 22.0 | 10.2 | 729957 |
| `kernel` | `none` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 13.12 | 813883 |
| `kernel` | `none` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 235.0 | 5.83 | 749123 |
| `kernel` | `oom_score_adj` | `many` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 15.0 | 9.91 | 992391 |
| `kernel` | `oom_score_adj` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 4.0 | 10.09 | 661094 |
| `oomd` | `avoid` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 15.0 | 10.24 | 700358 |
| `oomd` | `avoid` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 13.0 | 11.65 | 682702 |
| `oomd` | `avoid` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 5.0 | 8.11 | 731448 |
| `oomd` | `avoid` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 10.8 | 690001 |
| `oomd` | `memory_min` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 11.0 | 10.3 | 284087 |
| `oomd` | `memory_min` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 10.0 | 12.08 | 0 |
| `oomd` | `memory_min` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 10.32 | 0 |
| `oomd` | `memory_min` | `single` | `off` | `victim_only` | 2 | 0.00 ([0.00, 0.66]) | 2 | 0 | 0 | 5.0 | 10.35 | 404640 |
| `oomd` | `mlock` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 9.0 | 10.74 | 0 |
| `oomd` | `mlock` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 9.0 | 11.4 | 599 |
| `oomd` | `mlock` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 10.92 | 100640 |
| `oomd` | `mlock` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 10.57 | 134929 |
| `oomd` | `none` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 14.0 | 11.94 | 720928 |
| `oomd` | `none` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 13.0 | 9.95 | 611628 |
| `oomd` | `none` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 5.0 | 8.05 | 890374 |
| `oomd` | `none` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 11.89 | 784036 |
| `oomd` | `oom_score_adj` | `many` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 14.0 | 10.04 | 886752 |
| `oomd` | `oom_score_adj` | `many` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 12.0 | 10.93 | 816118 |
| `oomd` | `oom_score_adj` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 4.0 | 10.76 | 673783 |
| `oomd` | `oom_score_adj` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 5.0 | 7.04 | 937558 |

## 2. Formal Hypothesis Verdicts (H1–H5)

| Hypothesis | Verdict | Falsifier Fired? | Evidence Summary |
| --- | --- | --- | --- |
| **H1** | `SUPPORTED` | `False` | Default-arm LLM kills observed=True (manager default rates={'earlyoom': 0.5, 'kernel': 0.333, 'oomd': 0.5}). Most LLM kills are many-forks/swap=off where the LLM is the largest single process (DIMVA footprint-fragmentation: attacker total RSS >> the LLM, split across sub-LLM children) — not a not-largest death; the not-largest control (single hog) killed the hog, as designed. But 0 LLM kill(s) are swap=on: none. The oomd/none/many/on one (if present) is a genuine default-config oomd steering kill. |
| **H2** | `INCONCLUSIVE` | `False` | Default LLM kill rate by manager: {'earlyoom': 0.5, 'kernel': 0.333, 'oomd': 0.5} — gap 0.167, within N=3 noise and overlapping CIs (kernel/earlyoom share the oom_score signal and match; oomd barely differs on this metric). oomd's topology sensitivity is suggestive but not decisive (largest same-config swing 0.0 at oomd/avoid/many/swap=off, but from 1/3 runs with a wide CI). The clearest manager difference is mechanistic (oomd fires on PSI only with swap; swap=off oomd kills are the kernel backstop — see killer-attribution.md), not visible in these kill rates. |
| **H3** | `INCONCLUSIVE` | `False` | Kill-rate delta (mlock - none) by manager: {'earlyoom': 0.0, 'kernel': 0.167, 'oomd': 0.0}. Caveat: of 0 swap=on LLM death(s), 3 are livelock-grade (ttk>180s — host hung before the kill); the kernel mlock inversion signal rests on one of them, so the inversion evidence is thin. |
| **H4** | `SUPPORTED` | `False` | Confirmed universal zero-kill protections (all 3 managers, no latency cost, no timeout-suspect cells): none. |
| **H5** | `INCONCLUSIVE` | `False` | PAIRED none-vs-mlock throughput over 8 matched cell keys: mlock faster in 5, none faster in 3 (exact sign test p=0.7266). earlyoom is the exception (mlock faster 2, none faster 0). Unpaired medians for reference: mmap=10.2 vs mlock=11.16. Not conclusive at this N/effect. |
