# Viva prep — 22 questions

Each answer is 3–5 sentences and cites the file or source to point at. "Source" means the
upstream code: kernel `mm/oom_kill.c`, systemd v259 `src/oom/`, llama.cpp `src/llama-mmap.cpp`
and `src/llama-mlock.cpp`. Both authors should be able to give every answer.

## Mechanism

**1. How does the kernel OOM killer choose its victim?**
`out_of_memory()` calls `select_bad_process()`, which scores every eligible task with
`oom_badness()` (`mm/oom_kill.c`) and kills the highest. The score is
`get_mm_rss(mm)` (file + anon + shmem resident pages), plus swap entries
(`MM_SWAPENTS`), plus page-table pages, plus `oom_score_adj × totalpages / 1000`. It kills one
process (and processes sharing its mm), not a cgroup. `/proc/PID/oom_score` shows it as
`(1000 + 1000·badness/totalpages)·2/3`, which is how we turn a live score into a resident size.

**2. Is a memory-mapped model invisible to that score?**
No. `get_mm_rss()` includes `MM_FILEPAGES`, so resident mapped weight pages count in full. Our
fully loaded LLM reads about 867. What mmap changes is that those pages are *clean* and can be
dropped under pressure. The resident count, and the score, then fall: we measured the LLM down
to roughly 115–240 MB (score 686–707) during the attack (`results/control/steer_sweep.csv`).

**3. What exactly does llama.cpp do with the weights?**
`llama_mmap` (`src/llama-mmap.cpp`) maps the GGUF file read-only (`PROT_READ`), so the
weights are shared, clean page-cache pages, never anonymous memory. With `--mlock`,
`llama_mlock` (`src/llama-mlock.cpp`) calls `mlock()` on that mapping. If `RLIMIT_MEMLOCK` is
too low it can lock only part of it and warn. That is why the unit sets
`LimitMEMLOCK=infinity` and `run.sh` records `VmLck` every run (`vmlck_kb`), marking a run
invalid below 80 %.

**4. How does systemd-oomd choose differently?**
It only watches units with `ManagedOOMMemoryPressure=kill`. When a watched cgroup's
`memory.pressure` full avg10 stays above the limit for the whole duration
(`oomd_pressure_above()`, `src/oom/oomd-util.c`; 60 % / 20 s on our VM) *and* it had recent
reclaim, oomd ranks that cgroup's **descendants** by reclaim rate and kills one whole cgroup
(`oomd_kill_by_pgscan_rate()`). It never reads `oom_score_adj`. `ManagedOOMPreference=avoid`
moves a unit down the ranking (`docs/notes.md` §6.1–6.2).

**5. And earlyoom?**
It polls `/proc/meminfo` about ten times a second. When available memory *and* free swap drop
below its thresholds, it kills the process with the highest `oom_score`: the same signal as the
kernel, only earlier. `--avoid REGEX` matches the comm name and lowers that process's score by
300 (earlyoom(1)). It is still a per-process killer, so fragmentation steers it as it steers the
kernel: 5/5 LLM deaths in its many-hog × swap-off cells.

## Results

**6. Isn't the LLM simply the biggest process, so the killer is just doing its job?**
In the many-hog cells it is the biggest *single* process, and that is the attack: the attacker
chooses to split ~3.5 GB into children smaller than the LLM. One hog larger than the LLM killed
it 0 times in 190 runs, and the not-largest control shows the kernel picks the real largest
(`results/control/integrity-checks.md`). The steering sweep varies only the child size: 64 MB
children kill the LLM 3/3, 256 MB+ children never do (0/12).

**7. Why does the flip happen at 64–256 MB when the model is 1.2 GB?**
The LLM has to be larger than each child *when the OOM happens*, and by then reclaim has
evicted most of its clean weights. Its live `oom_score` of 686–707 corresponds to about
115–240 MB resident (formula in Q1). So the bar is the reclaimed size: mmap makes the model a
smaller target, and the attacker just fragments finer. With 1 GB children the LLM survived but
served 0 tok/s.

**8. H2 is inconclusive. Did the managers behave identically, then?**
Their *victim* rates did not separate (gap 0.047, overlapping CIs), so the falsifier as written
cannot be claimed either way. Who made the kill did differ, sharply: oomd made 48 kills, all
with swap on and user.slice monitored. Every attributed swap-off oomd-arm kill was the kernel
backstop (90) or the watchdog (2). earlyoom made 62 of its arm's 70 kills
(`results/grid_v3-analysis.md` §3).

**9. Why is H3 inconclusive if mlock clearly changes both signals?**
H3's falsifier is about kill rates, and ours are saturated: attack × swap alone fix them at
0 or 1, so mlock − none is 0.0 under every manager. The signals do move as predicted. mlock
raises the live `oom_score` (median of cell medians: 867 vs 714 swap off, 824 vs 728 swap on) and cuts the LLM cgroup's
pgscan (27k vs 630k). We report the mechanism as supported at the signal level and the
hypothesis as inconclusive, rather than overclaim.

**10. How strong is H5, and what is it compared against?**
The primary test is an exact two-sided Mann-Whitney on the Gate 1 repeats. With 3 vs 3 its
smallest possible p was 2/C(6,3) = 0.10, so we ran 2 more per mode (same scripts, same
parameters; `results/gate1_extra/`). At 5 vs 5 every mmap run (0.0–0.67 tok/s) is below every
mlock run (11.79–15.17): p = 2/C(10,5) = 0.0079, H5 supported. The honest limit is the
comparator: mlock's figure is mostly after the kernel OOM-killed the hog, so it is the mlock
baseline, not mlock under pressure. The cleanest statement is mmap against its own 12.16 tok/s
baseline (~30x slower).

**11. Does `oom_score_adj` defend the LLM?**
Under the kernel and earlyoom it keeps the LLM alive in the many-hog cells (0 deaths), but
then no manager contains the attack. In the grid_v4 re-run every attacker scope was still
alive at the 180 s cap and was ended by our watchdog. Under oomd it is no guarantee by
construction: oomd ignores it, and the LLM died 1/5 in oomd/many/swap-on/both. So it moves the
damage; it does not stop the attack (H4).

**12. Why didn't oomd go after the mmapped LLM, as you predicted?**
Under `victim_only` it never acted. system.slice's full pressure peaked at 38.6 % avg60, under
the 60 % trigger, and the kernel killed the hog first. Under `both` the attacker's user.slice
crossed first, so oomd killed the attacker. The mechanism does exist: in one Mode B run
system.slice hit 78.6 %, and oomd's log ranked `starving-llm.service` first by pgscan (637k)
and killed it (`results/control/modeB-finding.md`). So we observed it once; its rate is not
established.

**13. What does "blinding the monitor" mean here, and did it happen?**
oomd kills a whole cgroup, so a monitor in the LLM's cgroup dies with the LLM. In that Mode B
run it did: systemd logged that oomd killed 3 processes in the unit. The monitor had already
logged the reclaim drop and the throughput collapse, so it saw the attack and was removed with
the victim. oomd then killed journald too. The proof is oomd's log line for the service, not
the CSV's `killed=both`: in Mode B *any* LLM death stops the unit and takes the monitor with it. 1/5 vs Mode A's 0/5 is not a measured difference
(Fisher p = 1).

## Method and integrity

**14. How do you know which manager made each kill?**
We never trust the armed manager. `harness/parse_kills.py` reads the kernel journal, the
daemon's journal and dmesg, and takes the **earliest** kill record that matches the victim
(`--killer-for`). That is how we found that `killer=oomd` in swap-off cells had been a
mislabel of kernel kills, and fixed it (`results/control/killer-attribution.md`).

**15. What are the `killer=unknown` rows?**
LLM deaths whose kill line we could not find: originally 22 grid rows, all mmap many-hog × swap-off. The
VM has `vm.oom_dump_tasks=1`, so every OOM report is about 150 lines. The 256 KiB ring buffer
holds about 12, and the respawning hog triggers one per child, so the LLM's line is overwritten
within seconds; journald also logged "Missed N kernel messages" 149 times. The dmesg fallback
recovered only 2 of 15 (`evidence-grid_v4/ring-buffer.txt`). The fix was to capture the kernel
log *live* during the run: in the re-run (grid_v6) all 15 LLM deaths were attributed, and
systemd's own per-unit messages agreed every time; grid_v7/v8 did the same for the `avoid` cells,
so no unknown rows remain. They still count as LLM deaths.

**16. What is the watchdog, and doesn't it bias results?**
`harness/watchdog.sh` runs in system.slice and kills any attacker scope older than the cap
(180 s swap off, 270 s on). It exists because the kernel arm can thrash for minutes. Its rows
are recorded as `killed=watchdog`, a harness rescue, and never scored as a defence. It
affects only cells where nothing else contained the attack, which is itself the finding.

**17. You retracted a claim overnight. What was it?**
We had read short `time_to_kill` values on watchdog rows as a stale watchdog clock. The
re-run with a fresh per-scope clock showed the same pattern, and the watchdog's own log showed
every scope lived past the cap. So `run.sh` had stopped watching early, which also produced one
false `killed=attacker` row. We weakened the claim, fixed the probe (builtin read of
`cgroup.events`, clock taken after the probes), and documented the retraction in
`killer-attribution.md`. Then we re-ran the 4 affected cells with the fix (grid_v5): 17
`no_kill` + 3 `watchdog`, every ttk consistent with the watchdog's own log, and no false
`attacker` row. The 3 watchdog rows also show the polling loop stalling for over a minute,
which is exactly how the old clock read produced short times.

**18. Why cross-user, and why not run the attacker as root?**
A same-user attacker can just `kill -9` the model, so the OOM angle only matters across users.
`harness/setup_attacker.sh` creates `attacker` with no sudo or privileged groups and lingering,
and `run.sh` launches each hog with `systemd-run --uid=attacker --slice=user-<uid>.slice`.
Gate 1 used a root hog, but only to check the reclaim mechanism, not as the attack.

**19. Why did you exclude the many-hog × swap-on cells?**
With swap on, the respawning many-hog under a per-process killer takes the whole VM down:
swap thrash, no clean kill, SSH lost. There is no row to record that is not an artifact of the
host dying. We report it qualitatively (`results/control/host-dos-finding.md`) and do not count
it. Only oomd's whole-cgroup kill contained that attack, which is a finding in itself.

**20. What would you change with more time?**
More repeats (10, as proposed). A Gate 1 variant where mlock stays under pressure (a hog the
kernel does not kill), so H5 compares against mlock *under* pressure, not its baseline. A design
that does not saturate kill rates (vary hog size or timing), so H3's kill-rate falsifier can
be applied. `vm.oom_dump_tasks=0`, to attribute every kill. Mode B on all oomd cells. And a
second kernel/systemd version, because oomd's behaviour is version-dependent.

**21. H3's falsifier is "mlock moves the kill rate the same direction under all three managers".
The delta is 0 under all three. Why isn't that falsified?**
Because a delta of 0 here is not "the same direction", it is no measurement: in every cell the
kill rate is pinned at 1.0 (many-hog, swap off: none 5/5 and mlock 5/5, all managers) or 0.0
(every other measured cell), so mlock *could not* move it either way (`results/grid_v3-analysis.md`
§1–2, H3 row). A falsifier needs a test that could have come out the other way; a ceiling/floor
cannot. Our first analysis did call H3 FALSIFIED from those zeros, and we changed it to
INCONCLUSIVE for that reason (`results/v1/README.md`, "Verdict logic"). The examiner's strict
reading is defensible, so we do not claim H3 *supported*: we report the kill-rate test as
uninformative and the two signals it rests on as measured (oom_score 867 vs 714 swap off,
824 vs 728 on; pgscan 27k vs 630k; `docs/figures/fig5`). Q20 says what design would test it.

**22. You added 2 Gate 1 runs per mode after seeing p = 0.10. Isn't that p-hacking?**
It would be if we had kept adding runs until p dropped. We didn't: 0.10 was not a near miss but
the *floor* of an exact test at 3 vs 3, so that design could never reach 0.05 whatever the data.
The extension was fixed in advance and written down before it ran: exactly 2 more per mode, with
the p it would allow if separation held (analyzer text, commit `70454f1`, Nov 23; command in
`docs/overnight-log.md`, `c961b26`; runs on Nov 24, `7fce234`). It was one extension, not a loop.
Even counting it as two looks and halving alpha, 0.0079 < 0.025. And the outcome is complete
separation: all 10 runs, every mmap run slower than every mlock run, so no ordering of results
is borderline. The honest caveats are elsewhere: the two batches ran ten days apart (same
scripts, byte-identical), and mlock's figure is its baseline (Q10).
