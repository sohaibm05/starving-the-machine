# Slides outline (20 min + 10 min Q&A) and demo plan

12 slides, about 90 s each, plus a ~4 min demo. Each slide gives its one message, what is on
it, and its source. Numbers match `docs/report-draft.md`.

| # | Title | One message | On the slide | Source |
| --- | --- | --- | --- | --- |
| 1 | Starving the Machine | An unprivileged user can make Linux kill your local LLM, without any exploit | title, question in one line, both names | `docs/proposal.pdf` |
| 2 | Threat model | The attacker is a different user with no rights; it only asks for memory | the 3-box diagram: attacker (user.slice) → pressure → OOM manager → LLM / monitor / hog (system.slice) | proposal p.5, `harness/setup_attacker.sh` |
| 3 | Three referees | kernel & earlyoom kill the highest `oom_score` process; oomd kills the most-reclaiming *cgroup* | 3-row table: trigger / victim signal / kills | `mm/oom_kill.c`, earlyoom(1), `src/oom/oomd-util.c` |
| 4 | Why mmap is interesting | Clean weight pages are reclaimed first: the model shrinks (lower score) and slows (re-faults); mlock pins both | Gate 1: VmRSS −73 %, 12.2 → 0.54 tok/s vs mlock 15.2 | [FIGURE: fig3_gate1_tokens] `docs/gate1-findings.md` |
| 5 | Experiment | 62 cells × 5 repeats; who died + who killed, from the logs | grid factors, per-repeat loop, controls table; "excluded: 14 host-DoS cells" | `harness/run.sh`, report §4 |
| 6 | H1: it works | many-hog × swap off kills the LLM 5/5 under all three managers; one big hog 0/190 | [FIGURE: fig1_kill_rate_heatmap] | `results/grid_v3-analysis.md` §1–2 |
| 7 | Why: fragmentation (dose-response) | The victim flips between 64 and 256 MB children; the bar is the *reclaimed* LLM (~115–240 MB) | [FIGURE: fig2_steering_sweep]; 0 tok/s survivors at ≥ 1 GB | `results/control/integrity-checks.md` |
| 8 | H2: who decides | Victim rates don't separate the managers; the killers do. oomd only acts with swap on + user.slice watched | [FIGURE: fig4_killer_breakdown]; "swap-off oomd arm = kernel backstop" | `results/control/killer-attribution.md` |
| 9 | H3: mlock's two faces | mlock raises the score (866 vs 716) but cuts reclaim (27k vs 630k); kill rates are saturated so H3 stays inconclusive | [FIGURE: fig5_h3_signals] | report §5.4 |
| 10 | H4: no universal defence | memory.min, mlock, avoid lose 5/5; oom_score_adj saves the LLM but nothing contains the attack | protection × manager table (✓ / ✗ / "survives, attack uncontained") | report §5.5 |
| 11 | oomd blinds the monitor | Once, oomd ranked the LLM cgroup first by pgscan and killed it; the monitor inside died with it | oomd's own log lines (3 lines) + timeline: alert → kill → journald killed | `results/control/modeB-finding.md` |
| 12 | Limits & takeaways | N = 5, saturated kill rates, H5 underpowered (p floor 0.10), lower-bound ttk, unknown killers; mmap is the model's cover *and* its exposure | 4 bullets + one-sentence conclusion | report §7, §9 |

Backup slides (for Q&A, not presented): the not-largest control run; the ring-buffer
explanation of `killer=unknown`; the retracted "stale watchdog clock" and how we caught it
(an honest-methods example); the host-DoS finding.

## Demo plan (~4 min, slide 6 → 7)

Base it on `sohaibs-journal/demo-script.md`, with these **corrections**. As written, three of
its commands would fail or mislead on camera:

1. **Beat 3 (the money shot)** works as written:
   `sudo ./harness/run.sh --manager kernel --protection none --attack many --swap off --repeats 1 --out /tmp/demo.csv`
   Expected: `killed=llm`, killer `kernel` or `unknown`. If `unknown`, show the kill in
   `sudo dmesg | grep -i "killed process"` *during* the run, since the ring buffer overwrites it
   within seconds. Setting `vm.oom_dump_tasks=0` before the demo keeps the line, but it is a
   system setting: record it if you use it.
2. **Beat 4:** `control_not_largest.sh` takes only `--timeout` and `--out-dir`. The script's
   `--manager kernel --attack many` flags exit with "unknown option". It also shows the
   *opposite* case (one big hog dies, the LLM lives). Use it as "the killer is honest", then
   contrast with Beat 3: `sudo ./harness/control_not_largest.sh`.
3. **Beat 5 "inversion":** `--manager oomd --protection mlock --attack single --swap off` does
   **not** show oomd sparing the LLM because of mlock. A single hog dies under every
   protection, and with swap off the oomd arm is the kernel backstop. Better pair:
   `--manager kernel --protection mlock --attack many --swap off` (LLM dies, mlock doesn't
   help) vs `--manager kernel --protection oom_score_adj --attack many --swap off` (LLM
   survives, the attack goes on — the watchdog ends it after 180 s; say so).
4. `parse_kills.py` needs `--input FILE` (a `journalctl -k -o json` dump). `run.sh` already
   prints the attributed killer, so you can skip it on camera.

**Fallback if a kill won't land live:** play the recorded run, and show the matching row
in `results/grid_v3.csv` plus the evidence file.

**Pre-flight (10 min before):** clean state, swap off, `systemctl is-active starving-llm
starving-monitor`, one dry run of Beat 3 (OOM timing is noisy).
