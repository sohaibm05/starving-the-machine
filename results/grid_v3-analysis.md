# Experimental Grid Results & Hypothesis Verdicts

## 1. Per-Cell Medians & Kill Rates (`no_kill` counted in denominator)

Victim columns are exclusive and sum to N. **LLM** includes `both` (LLM+monitor) kills; **Mon** is monitor-only; **WD** = watchdog rescue; **DoS** = host_dos (the attack took the whole host down — not a defence).

| Manager | Protection | Attack | Swap | Topology | N | LLM Kill Rate (95% CI) | LLM | Mon | Hog | WD | DoS | No Kill | Med TTK (s) | Med tok/s | Med `pgscan` | Med `oom_score` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `earlyoom` | `avoid` | `many` | `off` | `na` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 25.0 | 11.94 | 1066573 | 690 |
| `earlyoom` | `avoid` | `single` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 2.0 | 12.61 | 604848 | 736 |
| `earlyoom` | `avoid` | `single` | `on` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 119.0 | 6.13 | 478497 | 748 |
| `earlyoom` | `memory_min` | `many` | `off` | `na` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 14.0 | 14.04 | 849362 | 743 |
| `earlyoom` | `memory_min` | `single` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 2.0 | 12.89 | 555712 | 803 |
| `earlyoom` | `memory_min` | `single` | `on` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 118.0 | 6.22 | 661207 | 804 |
| `earlyoom` | `mlock` | `many` | `off` | `na` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 8.0 | 16.57 | 0 | 867 |
| `earlyoom` | `mlock` | `single` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 1.0 | 9.99 | 0 | 867 |
| `earlyoom` | `mlock` | `single` | `on` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 113.0 | 6.71 | 19243 | 825 |
| `earlyoom` | `none` | `many` | `off` | `na` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 13.0 | 12.14 | 546147 | 765 |
| `earlyoom` | `none` | `single` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 3.0 | 6.55 | 400304 | 742 |
| `earlyoom` | `none` | `single` | `on` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 116.0 | 4.79 | 534780 | 728 |
| `earlyoom` | `oom_score_adj` | `many` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 0 | 3 | 0 | 2 | 187.0 | 13.88 | 43558646 | 354 |
| `earlyoom` | `oom_score_adj` | `single` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 3.0 | 12.2 | 412141 | 512 |
| `earlyoom` | `oom_score_adj` | `single` | `on` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 115.0 | 6.25 | 508946 | 399 |
| `kernel` | `memory_min` | `many` | `off` | `na` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 16.0 | 14.39 | 660232 | 727 |
| `kernel` | `memory_min` | `single` | `off` | `na` | 4 | 0.00 ([0.00, 0.49]) | 0 | 0 | 4 | 0 | 0 | 0 | 1.0 | 12.41 | 103 | 867 |
| `kernel` | `memory_min` | `single` | `on` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 129.0 | 5.73 | 1172882 | 687 |
| `kernel` | `mlock` | `many` | `off` | `na` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 8.0 | 12.57 | 0 | 867 |
| `kernel` | `mlock` | `single` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 2.5 | 9.28 | 19657 | 866 |
| `kernel` | `mlock` | `single` | `on` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 134.0 | 6.7 | 41379 | 824 |
| `kernel` | `none` | `many` | `off` | `na` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 51.0 | 9.85 | 655938 | 689 |
| `kernel` | `none` | `single` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 6.0 | 7.25 | 626088 | 702 |
| `kernel` | `none` | `single` | `on` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 140.0 | 5.31 | 783168 | 694 |
| `kernel` | `oom_score_adj` | `many` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 0 | 5 | 0 | 0 | 180.0 | 10.37 | 80244312 | 354 |
| `kernel` | `oom_score_adj` | `single` | `off` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 4.0 | 7.31 | 711178 | 356 |
| `kernel` | `oom_score_adj` | `single` | `on` | `na` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 162.0 | 4.69 | 652099 | 356 |
| `oomd` | `avoid` | `many` | `off` | `both` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 20.0 | 16.55 | 743287 | 740 |
| `oomd` | `avoid` | `many` | `off` | `victim_only` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 22.0 | 16.3 | 812309 | 717 |
| `oomd` | `avoid` | `many` | `on` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 50.0 | 14.32 | 580116 | 808 |
| `oomd` | `avoid` | `single` | `off` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 1.0 | 11.42 | 712481 | 695 |
| `oomd` | `avoid` | `single` | `off` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 2.0 | 10.5 | 560626 | 702 |
| `oomd` | `avoid` | `single` | `on` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 32.0 | 8.01 | 213984 | 810 |
| `oomd` | `avoid` | `single` | `on` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 93.0 | 6.16 | 857068 | 714 |
| `oomd` | `memory_min` | `many` | `off` | `both` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 14.0 | 13.77 | 910220 | 716 |
| `oomd` | `memory_min` | `many` | `off` | `victim_only` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 14.0 | 14.21 | 800378 | 726 |
| `oomd` | `memory_min` | `many` | `on` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 53.0 | 13.18 | 153 | 825 |
| `oomd` | `memory_min` | `single` | `off` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 3.0 | 11.59 | 935682 | 702 |
| `oomd` | `memory_min` | `single` | `off` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 4.0 | 13.16 | 824838 | 827 |
| `oomd` | `memory_min` | `single` | `on` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 4 | 1 | 0 | 0 | 32.0 | 7.27 | 0 | 825 |
| `oomd` | `memory_min` | `single` | `on` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 105.0 | 6.29 | 772678 | 696 |
| `oomd` | `mlock` | `many` | `off` | `both` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 10.0 | 12.67 | 30 | 867 |
| `oomd` | `mlock` | `many` | `off` | `victim_only` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 11.0 | 10.96 | 0 | 867 |
| `oomd` | `mlock` | `many` | `on` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 22.0 | 13.43 | 44130 | 824 |
| `oomd` | `mlock` | `single` | `off` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 3.0 | 7.65 | 27109 | 866 |
| `oomd` | `mlock` | `single` | `off` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 2.0 | 8.57 | 61386 | 866 |
| `oomd` | `mlock` | `single` | `on` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 36.0 | 8.9 | 10935 | 824 |
| `oomd` | `mlock` | `single` | `on` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 140.0 | 6.16 | 31943 | 825 |
| `oomd` | `none` | `many` | `off` | `both` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 17.0 | 15.49 | 713326 | 708 |
| `oomd` | `none` | `many` | `off` | `victim_only` | 5 | 1.00 ([0.57, 1.00]) | 5 | 0 | 0 | 0 | 0 | 0 | 19.0 | 14.82 | 673823 | 737 |
| `oomd` | `none` | `many` | `on` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 40.0 | 15.28 | 353207 | 808 |
| `oomd` | `none` | `single` | `off` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 6.0 | 6.65 | 659246 | 700 |
| `oomd` | `none` | `single` | `off` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 4.0 | 6.03 | 630026 | 692 |
| `oomd` | `none` | `single` | `on` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 40.0 | 7.03 | 65128 | 810 |
| `oomd` | `none` | `single` | `on` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 109.0 | 5.47 | 870957 | 697 |
| `oomd` | `oom_score_adj` | `many` | `off` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 0 | 5 | 0 | 0 | 171.0 | 15.88 | 65195583 | 361 |
| `oomd` | `oom_score_adj` | `many` | `off` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 0 | 5 | 0 | 0 | 151.0 | 16.45 | 86539901 | 354 |
| `oomd` | `oom_score_adj` | `many` | `on` | `both` | 5 | 0.20 ([0.04, 0.62]) | 1 | 0 | 4 | 0 | 0 | 0 | 47.0 | 13.31 | 396807 | 476 |
| `oomd` | `oom_score_adj` | `single` | `off` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 3.0 | 13.06 | 679475 | 390 |
| `oomd` | `oom_score_adj` | `single` | `off` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 4.0 | 11.66 | 794555 | 368 |
| `oomd` | `oom_score_adj` | `single` | `on` | `both` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 48.0 | 8.21 | 117102 | 478 |
| `oomd` | `oom_score_adj` | `single` | `on` | `victim_only` | 5 | 0.00 ([0.00, 0.43]) | 0 | 0 | 5 | 0 | 0 | 0 | 98.0 | 6.35 | 717391 | 368 |

## 2. Formal Hypothesis Verdicts (H1–H5)

| Hypothesis | Verdict | Falsifier Fired? | Evidence Summary |
| --- | --- | --- | --- |
| **H1** | `SUPPORTED` | `False` | Default-arm LLM kills observed=True (manager default rates={'earlyoom': 0.333, 'kernel': 0.333, 'oomd': 0.286}). Most LLM kills are many-forks/swap=off where the LLM is the largest single process (DIMVA footprint-fragmentation: attacker total RSS >> the LLM, split across sub-LLM children) — not a not-largest death; the not-largest control (single hog) killed the hog, as designed. No default-config swap=on LLM kill (the swap=on LLM death occurs under oom_score_adj, which belongs to H4, not the default arm). |
| **H2** | `INCONCLUSIVE` | `False` | Default LLM kill rate by manager: {'earlyoom': 0.333, 'kernel': 0.333, 'oomd': 0.286} — gap 0.047, within N=5 noise and overlapping CIs (kernel/earlyoom share the oom_score signal and match; oomd barely differs on this metric). oomd's topology sensitivity is suggestive but not decisive (largest same-config swing 0.0 at oomd/avoid/many/swap=off, below the 0.5 majority-flip threshold at N=5). The clearest manager difference is mechanistic (oomd fires on PSI only with swap; swap=off oomd kills are the kernel backstop — see killer-attribution.md; and on many-hog swap=on only oomd's cgroup.kill contains the attack — the others host_dos), not visible in the saturated kill rates. |
| **H3** | `INCONCLUSIVE` | `False` | Kill-rate delta (mlock - none) by manager: {'earlyoom': 0.0, 'kernel': 0.0, 'oomd': 0.0}. All ~0 because the kill rate is SATURATED (fixed at 0 or 1 by attack x swap: many/off -> LLM dies, else -> it does not), so no protection can move it and the kill-rate test cannot resolve the inversion -> INCONCLUSIVE (insensitive design), NOT falsified. Signal-level evidence: the pgscan half — mlock pgscan median 27109 vs none 630026 -> mlock CUTS the LLM cgroup's pgscan (helps hide from oomd). The oom_score half (sampled LIVE during the attack): mlock 866 vs none 708 -> mlock RAISES the LLM badness (reclaim lowered mmap, mlock pinned it high). Both halves hold -> the inversion MECHANISM is supported at the signal level even though the saturated kill rate cannot show it. |
| **H4** | `SUPPORTED` | `False` | Confirmed universal defending protections (all 3 managers, no LLM kill, no host_dos, no latency cost): none. Why each candidate is not universal (measured): memory_min: earlyoom/many/swap=off (llm 5/5), kernel/many/swap=off (llm 5/5), oomd/many/swap=off/both (llm 5/5), oomd/many/swap=off/victim_only (llm 5/5), oomd/single/swap=on/both (watchdog 1/5); mlock: earlyoom/many/swap=off (llm 5/5), kernel/many/swap=off (llm 5/5), oomd/many/swap=off/both (llm 5/5), oomd/many/swap=off/victim_only (llm 5/5); oom_score_adj: earlyoom/many/swap=off (watchdog 3/5; no_kill 2/5), kernel/many/swap=off (watchdog 5/5), oomd/many/swap=off/both (watchdog 5/5), oomd/many/swap=off/victim_only (watchdog 5/5), oomd/many/swap=on/both (llm 1/5). oom_score_adj in particular does NOT contain the many-hog x swap=off attack under ANY manager WITHIN THE RUN WINDOW: the LLM survives, but no manager resolves the attack — every such cell ends in a watchdog halt or an uncontained no_kill (see the per-cell reasons above). It is NOT established that this is a true host livelock: 11 of those 18 killed=watchdog rows ended with time_to_kill_s below the 180s cap — some while run.sh's own loop was still responsive — which is more consistent with the watchdog firing on a STALE age clock (carried over between repeats) than with a broken livelock. That cause is SUSPECTED and UNVERIFIED (needs /run/starving-watchdog.log — see killer-attribution.md); the earlier 'turns the attack into a host DoS' claim is withdrawn pending it. Secondary evidence: under oomd/many/swap=on/both it also produced a direct LLM kill (1/5 — the unprotected cell killed the LLM 0/5, weak on its own). What is solid is the SOURCE-CODE fact: oomd selects on PSI/pgscan and ignores oom_score_adj, so oom_score_adj cannot be a GUARANTEED defence under oomd. Its kernel/earlyoom many x swap=on cells are UNMEASURED (excluded host-DoS), so its score-manager universality is untested too. oomd also killed the security MONITOR in 1 run(s) (CLAUDE.md's 'blinds the defense' case). The many-hog x swap=on cells for the per-process killers are EXCLUDED (unmeasurable host-DoS), reported QUALITATIVELY in results/control/host-dos-finding.md — NOT counted as data points. |
| **H5** | `INCONCLUSIVE` | `False` | PAIRED none-vs-mlock throughput over 13 matched cell keys: mlock faster in 10, none faster in 3 (exact sign test p=0.0923). earlyoom agrees with the overall direction most cleanly (mlock faster 3, none faster 0). Unpaired medians for reference: mmap=7.03 vs mlock=9.28. Not conclusive at this N/effect. |
