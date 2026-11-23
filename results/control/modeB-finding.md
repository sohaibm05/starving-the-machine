# Monitor Mode B — the monitor inside the LLM's cgroup (Phase 4, 2026-11-23)

**Question (CLAUDE.md).** systemd-oomd kills a whole cgroup. If the security monitor shares the
LLM's cgroup, does an oomd kill "blind the defense" by taking the monitor down with the LLM?
The grid only ran **Mode A** (monitor in its own unit, `starving-monitor.service`).

**Run.** `harness/modeb_cells.sh` → `run.sh --monitor-placement shared` (a drop-in starts the
monitor inside `starving-llm.service`), on the two cells where oomd itself makes the kills:
`oomd / none / {many, single} / swap=on / both`, 5 repeats each, 22:41–22:55 UTC on the VM
(unit `starving-modeb`, orchestrator in system.slice as in grid_v3). Data:
[`modeB.csv`](modeB.csv) (`monitor_placement=shared`); evidence:
[`evidence-modeB/`](evidence-modeB/).

## Result

| cell | Mode A (`grid_v3.csv`, separate) | Mode B (`modeB.csv`, shared) |
| --- | --- | --- |
| oomd/none/**many**/on/both | attacker 5/5 (oomd), ttk 12–48 s | **LLM + monitor 1/5** (oomd, 67 s); attacker 4/5 (oomd), 49–56 s |
| oomd/none/**single**/on/both | attacker 5/5 (oomd), 30–63 s | attacker 5/5 (oomd), 31–39 s |

**1. oomd can pick the mmap'd LLM — observed directly, once.** In Mode B many-hog repeat 1 the
attack drove **system.slice** over its limit, not only user.slice. oomd's log
(`evidence-modeB/oomd-journal.txt`, 22:42:56 UTC):

```
Considered 34 cgroups for killing, top candidates were:
    Path: /system.slice/starving-llm.service   Pgscan: 637464
Killed /system.slice/starving-llm.service due to memory pressure for /system.slice
    being 78.64% > 60.00% for > 20s with reclaim activity
```

This is the selection rule from `src/oom/oomd-util.c` working as written: among the
descendants of the cgroup over its limit, kill the one with the most reclaim. The LLM's clean
weight pages were being reclaimed — its resident size fell 1,206,864 → ~256,000 kB in the
first ~3 s of the attack, as the monitor logged (`RSS_RECLAIM_DROP`) — so it topped the
pgscan ranking. This is the CLAUDE.md prediction "oomd exposes the mmapped LLM", which the
grid had **not** observed under `victim_only` (`killer-attribution.md`). It is one run of
five. The grid has one more (`oomd/oom_score_adj/many/on/both`, 1/5). It shows the mechanism
exists, not how often it fires.

**2. The monitor died with the LLM (Mode B blinding).** The evidence is oomd's log, not the
CSV's `killed=both`. In Mode B, `both` follows from *any* LLM death: the monitor lives inside
`starving-llm.service`, so if the kernel killed only `llama-server`, the service would stop and
systemd would kill the monitor with it, and run.sh would still record `both`. What shows that
oomd did it here is oomd's own line (`Killed /system.slice/starving-llm.service`, above) and
systemd's "systemd-oomd killed 3 process(es) in this unit" for `starving-llm.service`
(`llm-monitor-journal-repeat1.txt`, 22:43:09). So the blinding claim stands for this run
because of those two log lines. A future Mode B `both` row without an oomd line for the
service would only mean "the LLM died and took the monitor with it". The monitor **had** detected the
attack before it died: it logged `RSS_RECLAIM_DROP`, `HIGH_MAJFLT_RATE` (up to 586 faults/s)
and `THROUGHPUT_DEGRADED` (21.53 → 0.60 tok/s). So in Mode B the defense sees the attack and is
then removed by the same kill that removes the victim. In Mode A the monitor is a separate unit
and survived every oomd kill of these cells.

**3. Collateral: oomd went on to kill system services.** In the same episode oomd then killed
`systemd-journald.service` (22:43:11, pgscan 31 M) and `snapd.service` (22:43:27). Only then
did user.slice's pressure lead it to the attacker scope (22:43:42). Killing journald is itself
a blinding effect: the monitor's alerts go to the journal. Here the alerts logged before the
kill survived, as the journal excerpt shows.

## How strong is this (claims kept small)

- **1/5 vs 0/5 is not a measured difference between Mode A and Mode B** (exact Fisher p = 1).
  Nothing here shows that sharing the cgroup *causes* the LLM kill. The monitor is tiny; what
  decides the victim is pgscan. Mode B changes only **what dies with the LLM**: the monitor.
- What is established: (i) oomd's victim rule **can** select the mmap'd LLM cgroup by reclaim,
  observed with oomd's own candidate log; (ii) when it does, a monitor in that cgroup dies too.
- Single-hog: no difference (attacker 5/5 in both modes).
- Anomaly: Mode B many-hog repeat 5 has `baseline_tokens_per_sec = 1.23` (others 8–16), i.e.
  the LLM was slow before the attack started. The row is valid by run.sh's checks; we do not
  know why. Repeat 2's baseline (8.42) is also low.
- The ttk values carry the run.sh measurement caveat (`killer-attribution.md`), but none of
  these rows is a watchdog row, and oomd's journal timestamps agree with them.
