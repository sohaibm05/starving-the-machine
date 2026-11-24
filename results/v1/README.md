# results/v1 — superseded

These two files are the **first-generation** grid results, kept only for provenance.
**Do not cite them.** The authoritative results are `../grid_v3.csv` with
`../grid_v4.csv` and `../grid_v5.csv` superseding their re-run cells, analysed in
`../grid_v3-analysis.md`. (`../grid_v2.csv` / `../analysis-report.v2.md` are the second
generation, N = 3, also superseded. The notes below describe the v1 → v2 corrections.)

## Why v1 is superseded

`grid.csv` / `analysis-report.md` were produced before several corrections:

- **swap=on timeout** was 120 s (then 600 s), which recorded premature `no_kill` rows; v2
  uses a 240 s timeout with a 200 s watchdog cap and a **1 GB** swap (v1 ran a 2 GB swap,
  which livelocked the VM for hours).
- **earlyoom kill attribution** read only the earlyoom journal, so kernel-backstop kills in
  earlyoom cells were mislabelled `killer=unknown`; v2 also reads the kernel journal.
- **`swap_total_kb`** was read once at startup (before `swapoff`), so swap=off rows wrongly
  said 2 GB; v2 reads it per-repeat after the swap toggle (swap=off → 0). NB: the existing
  swap=off rows in `grid_v2.csv` were **corrected in place** (set to 0) rather than re-run,
  since the value is a fixed control the swap-toggle determines; only the kill-attribution
  and timing cells were re-run.
- **Controls to state in the report:** `vm.overcommit_memory=1` (fixed); swap=on uses a
  **1 GB** active swap with a **240 s** per-run timeout and a **200 s** watchdog cap, whereas
  the swap=off half had a **2 GB** swap file configured (disabled during the run). The swap=on
  cells therefore use a smaller swap than the original 2 GB design — a deliberate control
  change (a 2 GB swap livelocked the VM); the report should say so.
- **many-hog × swap=on** cells are now **recorded** as `killed=host_dos` (per-process killers
  can't contain a respawning swap-backed attack) rather than silently skipped.
- **Verdict logic**: v1 reported H3 as FALSIFIED from an all-zero kill-rate delta that is a
  floor/ceiling (saturation) artifact; v2 treats that as INCONCLUSIVE and evaluates the
  pgscan/oom_score signal half instead. H4 is now grounded on the host_dos cells and the
  monitor kill, not a single run.
