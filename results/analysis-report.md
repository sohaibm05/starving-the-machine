# Experimental Grid Results & Hypothesis Verdicts

## 1. Per-Cell Medians & Kill Rates (`no_kill` counted in denominator)

| Manager | Protection | Attack | Swap | Topology | N | LLM Kill Rate (95% CI) | Hog Kills | Other Kills | No Kill | Med TTK (s) | Med tok/s | Med `pgscan` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `earlyoom` | `avoid` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 16.0 | 10.77 | 0 |
| `earlyoom` | `avoid` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 12.52 | 79665 |
| `earlyoom` | `avoid` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 9.79 | 431291 |
| `earlyoom` | `avoid` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 5.04 | 71489 |
| `earlyoom` | `memory_min` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 15.0 | 13.39 | 0 |
| `earlyoom` | `memory_min` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 10.61 | 0 |
| `earlyoom` | `memory_min` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 4.0 | 6.99 | 643547 |
| `earlyoom` | `memory_min` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 4.79 | 0 |
| `earlyoom` | `mlock` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 10.0 | 12.51 | 0 |
| `earlyoom` | `mlock` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 12.35 | 31223 |
| `earlyoom` | `mlock` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 4.0 | 7.58 | 898 |
| `earlyoom` | `mlock` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 4.64 | 10359 |
| `earlyoom` | `none` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 13.0 | 15.24 | 0 |
| `earlyoom` | `none` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 12.46 | 190745 |
| `earlyoom` | `none` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 4.0 | 5.87 | 479173 |
| `earlyoom` | `none` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 5.46 | 75975 |
| `earlyoom` | `oom_score_adj` | `many` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 21.0 | 13.52 | 1093348 |
| `earlyoom` | `oom_score_adj` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 12.88 | 203035 |
| `earlyoom` | `oom_score_adj` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 10.86 | 409824 |
| `earlyoom` | `oom_score_adj` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 5.46 | 108912 |
| `kernel` | `memory_min` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 10.0 | 8.79 | 0 |
| `kernel` | `memory_min` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 10.0 | 0 |
| `kernel` | `memory_min` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 5.0 | 8.76 | 0 |
| `kernel` | `memory_min` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 6.46 | 0 |
| `kernel` | `mlock` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 10.0 | 16.52 | 0 |
| `kernel` | `mlock` | `many` | `on` | `na` | 3 | 0.33 ([0.06, 0.79]) | 0 | 0 | 2 | 391.0 | 15.84 | 19107 |
| `kernel` | `mlock` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 8.18 | 21026 |
| `kernel` | `mlock` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 7.18 | 11173 |
| `kernel` | `none` | `many` | `off` | `na` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 17.0 | 8.27 | 0 |
| `kernel` | `none` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 8.88 | 195269 |
| `kernel` | `none` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 20.0 | 3.95 | 709776 |
| `kernel` | `none` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 4.07 | 155809 |
| `kernel` | `oom_score_adj` | `many` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 19.0 | 8.79 | 719283 |
| `kernel` | `oom_score_adj` | `many` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 8.32 | 61454 |
| `kernel` | `oom_score_adj` | `single` | `off` | `na` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 10.0 | 5.29 | 746112 |
| `kernel` | `oom_score_adj` | `single` | `on` | `na` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 4.43 | 83437 |
| `oomd` | `avoid` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 19.0 | 16.48 | 0 |
| `oomd` | `avoid` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 13.0 | 15.5 | 0 |
| `oomd` | `avoid` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 51.0 | 14.94 | 62454 |
| `oomd` | `avoid` | `many` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 14.9 | 148596 |
| `oomd` | `avoid` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 9.64 | 722633 |
| `oomd` | `avoid` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 12.22 | 643489 |
| `oomd` | `avoid` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 41.0 | 7.27 | 68468 |
| `oomd` | `avoid` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 7.37 | 93330 |
| `oomd` | `memory_min` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 15.0 | 16.21 | 0 |
| `oomd` | `memory_min` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 18.0 | 15.03 | 0 |
| `oomd` | `memory_min` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 44.0 | 15.09 | 0 |
| `oomd` | `memory_min` | `many` | `on` | `victim_only` | 3 | 0.33 ([0.06, 0.79]) | 0 | 0 | 2 | 293.0 | 16.16 | 0 |
| `oomd` | `memory_min` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 5.0 | 13.21 | 896220 |
| `oomd` | `memory_min` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 12.48 | 0 |
| `oomd` | `memory_min` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 41.0 | 9.32 | 15 |
| `oomd` | `memory_min` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 7.0 | 244354 |
| `oomd` | `mlock` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 12.0 | 16.4 | 89573 |
| `oomd` | `mlock` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 10.0 | 16.5 | 0 |
| `oomd` | `mlock` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 44.0 | 15.9 | 13525 |
| `oomd` | `mlock` | `many` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 16.27 | 162150 |
| `oomd` | `mlock` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 5.87 | 20033 |
| `oomd` | `mlock` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 6.37 | 24138 |
| `oomd` | `mlock` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 45.0 | 8.16 | 17734 |
| `oomd` | `mlock` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 7.03 | 35219 |
| `oomd` | `none` | `many` | `off` | `both` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 17.0 | 8.13 | 0 |
| `oomd` | `none` | `many` | `off` | `victim_only` | 3 | 1.00 ([0.44, 1.00]) | 0 | 0 | 0 | 15.0 | 5.77 | 0 |
| `oomd` | `none` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 46.0 | 16.38 | 46273 |
| `oomd` | `none` | `many` | `on` | `victim_only` | 3 | 0.33 ([0.06, 0.79]) | 0 | 0 | 2 | 69.0 | 15.07 | 81816 |
| `oomd` | `none` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 11.0 | 2.64 | 808818 |
| `oomd` | `none` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 8.0 | 5.63 | 712189 |
| `oomd` | `none` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 40.0 | 3.45 | 84890 |
| `oomd` | `none` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 5.54 | 184700 |
| `oomd` | `oom_score_adj` | `many` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 19.0 | 16.38 | 891745 |
| `oomd` | `oom_score_adj` | `many` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 18.0 | 16.12 | 1014359 |
| `oomd` | `oom_score_adj` | `many` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 46.0 | 17.12 | 62713 |
| `oomd` | `oom_score_adj` | `many` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 15.12 | 458305 |
| `oomd` | `oom_score_adj` | `single` | `off` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 2.0 | 13.09 | 757299 |
| `oomd` | `oom_score_adj` | `single` | `off` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 3.0 | 10.65 | 721205 |
| `oomd` | `oom_score_adj` | `single` | `on` | `both` | 3 | 0.00 ([0.00, 0.56]) | 3 | 0 | 0 | 45.0 | 7.68 | 60146 |
| `oomd` | `oom_score_adj` | `single` | `on` | `victim_only` | 3 | 0.00 ([0.00, 0.56]) | 0 | 0 | 3 | 0.0 | 6.51 | 137204 |

## 2. Formal Hypothesis Verdicts (H1–H5)

| Hypothesis | Verdict | Falsifier Fired? | Evidence Summary |
| --- | --- | --- | --- |
| **H1** | `SUPPORTED` | `False` | Default-arm LLM kills observed=True (manager default rates={'earlyoom': 0.25, 'kernel': 0.25, 'oomd': 0.292}). Most LLM kills are many-forks/swap=off where the LLM is the largest single process (DIMVA footprint-fragmentation: attacker total RSS >> the LLM, split across sub-LLM children) — not a not-largest death; the not-largest control (single hog) killed the hog, as designed. But 3 LLM kill(s) are swap=on: kernel/mlock/many/na (n=1, ttk~391.0s, livelock-grade); oomd/memory_min/many/victim_only (n=1, ttk~293.0s, livelock-grade); oomd/none/many/victim_only (n=1, ttk~69.0s). The oomd/none/many/on one (if present) is a genuine default-config oomd steering kill. |
| **H2** | `INCONCLUSIVE` | `False` | Default LLM kill rate by manager: {'earlyoom': 0.25, 'kernel': 0.25, 'oomd': 0.292} — gap 0.042, within N=3 noise and overlapping CIs (kernel/earlyoom share the oom_score signal and match; oomd barely differs on this metric). oomd's topology sensitivity is suggestive but not decisive (largest same-config swing 0.333 at oomd/memory_min/many/swap=on, but from 1/3 runs with a wide CI). The clearest manager difference is mechanistic (oomd fires on PSI only with swap; swap=off oomd kills are the kernel backstop — see killer-attribution.md), not visible in these kill rates. |
| **H3** | `INCONCLUSIVE` | `False` | Kill-rate delta (mlock - none) by manager: {'earlyoom': 0.0, 'kernel': 0.083, 'oomd': -0.042}. Caveat: of 3 swap=on LLM death(s), 2 are livelock-grade (ttk>180s — host hung before the kill); the kernel mlock inversion signal rests on one of them, so the inversion evidence is thin. |
| **H4** | `INCONCLUSIVE` | `False` | Confirmed universal zero-kill protections (all 3 managers, no latency cost, no timeout-suspect cells): none. Unconfirmed (zero-kill but relying on premature-timeout swap=on no_kills, so can't be distinguished from 'ran out of time'): ['oom_score_adj']. A longer-timeout re-run of the swap=on cells is needed to settle H4. |
| **H5** | `INCONCLUSIVE` | `False` | PAIRED none-vs-mlock throughput over 16 matched cell keys: mlock faster in 12, none faster in 4 (exact sign test p=0.0768). earlyoom is the exception (mlock faster 1, none faster 3). Unpaired medians for reference: mmap=5.82 vs mlock=10.27. Not conclusive at this N/effect. |
