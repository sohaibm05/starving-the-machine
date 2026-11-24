# Starving the Machine

Applied OS, Cyber Defense and AI Agents — final research project (group of two).
Due **Nov 26, 2026, 11:59pm**.

How three Linux out-of-memory managers — the kernel OOM killer, earlyoom, and
systemd-oomd — differ as attack surfaces when an unprivileged process induces
memory pressure against a memory-mapped local LLM and its security monitor, and
what the protection-vs-latency trade-off is for each defense.

See `docs/proposal.pdf` for the full proposal.

## Threat model

LLM + monitor run as a service user in `system.slice`. The attacker is a
different unprivileged user in `user.slice`, no admin rights, no capabilities.
The experiment is cross-user by design — if the attacker shared the LLM's user
it could just `kill -9` the model and the OOM angle would be moot.

## Repository layout

| Path | Owner | What it is |
| --- | --- | --- |
| `attacker/` | A | Two unprivileged memory exhausters: single large hog, many-small-forks (DIMVA pattern) |
| `harness/` | A | Per-cell runner: snapshot → configure → run → parse kill log → one result row |
| `llm/` | B | llama.cpp victim (small Q4 GGUF, CPU), mmap and mmap+mlock load modes |
| `monitor/` | B | Rule-based watcher — a victim process, not a defense being evaluated |
| `results/` | — | One CSV row per repeat (`grid_v3.csv`: 62 cells, 5 valid repeats in 61 of them and 4 in `kernel/memory_min/single/off`, topped up to 5 by the `grid_v4.csv` re-run); analysis + H1–H5 verdicts in `grid_v3-analysis.md`; re-runs, controls, evidence and host-DoS / attribution notes in `results/control/` |
| `docs/` | — | Proposal, notes, sources |
| `scripts/` | — | `seed-issues.sh` — creates milestones, labels and task issues |

## Owners

- **A** — attacker + harness
- **B** — LLM + monitor + measurement
- Both review every week gate.

## Running the grid

One grid cell:
`harness/run.sh --manager <kernel|earlyoom|oomd> --protection <none|oom_score_adj|avoid|memory_min|mlock> --attack <single|many> --swap <on|off> [--topology <victim_only|both>] --repeats N --out results/grid_v3.csv`

`run.sh` does **not** start the livelock watchdog; the grid drivers below do. Before running a
single cell by hand (a demo, say), arm it the same way, or a many-hog swap-off cell can thrash
the VM for an hour or more:
```
echo 180 | sudo tee /run/starving-watchdog.cap
sudo systemd-run --unit=starving-watchdog --slice=system.slice --collect -p MemoryMin=32M \
  -p CPUWeight=1000 -p OOMScoreAdjust=-900 -p ManagedOOMPreference=avoid /bin/bash "$PWD/harness/watchdog.sh"
```

The whole grid in one command (resumable; arms the livelock watchdog, skips the
unmeasurable many-hog × swap=on cells):
`sudo harness/run_grid.sh --repeats 5 --out results/grid_v3.csv`

Analyse (the exact command, with the re-run files, is in "Reproduce from scratch", step 6):
`python3 llm/analyze_results.py results/grid_v3.csv …` → per-cell medians,
Wilson CIs, and the H1–H5 verdicts (written to `results/grid_v3-analysis.md`).

**What the time-to-kill columns mean, per file.** The harness changed while the data was
collected, so read these columns by file (details: `results/control/killer-attribution.md`):

| file(s) | `time_to_kill_s` | `kill_ttk_s` |
| --- | --- | --- |
| `grid_v2.csv`, `grid_v3.csv`, `grid_v4.csv`, `control/steer_sweep.csv`, `control/modeB.csv` | watch-loop clock read at the top of a tick; can be too SHORT (the watch could end early on a misread attacker probe: sub-cap watchdog rows) or late | — |
| `grid_v5.csv`, `grid_v6.csv` | clock read after the probes: for LLM deaths an UPPER bound (the loop notices late when it stalls) | — |
| `grid_v7.csv`, `grid_v8.csv` | as v5/v6 (v8 also has the stale-liveness fix) | attack start → the kernel's kill line, one clock; within 0–2.2 s of systemd's own report |

## Environment note

Full Ubuntu VM only — **not WSL2** (systemd-oomd needs systemd + cgroup v2 + PSI).
Disable ballooning, fix vCPU count, ~4–6 GB RAM. Record `vm.overcommit_memory`,
swap size, kernel + systemd versions up front. Confirm CVE-2026-15059 patched
(`apt upgrade`, record the systemd package version).

## Reproduce from scratch

Every step below is what the repo's scripts actually do; the values are the ones recorded on
every row of `results/grid_v3.csv`.

**1. The VM.** Must match these recorded controls, or the sizing (hog vs LLM) no longer holds:

| control | value used (source) |
| --- | --- |
| RAM | 4,003,912 kB ≈ 3.8 GiB, fixed — no ballooning / dynamic memory (`ram_total_kb`, all 309 valid rows) |
| vCPUs | 4, fixed (VM config; not in the CSV) |
| kernel / systemd | `7.0.0-43-generic` / `259.9-0ubuntu0.1`, CVE-2026-15059 patched (`kernel_version`, `systemd_version`) |
| swap | 1 GB swap file **listed in `/etc/fstab`** — run.sh toggles it per cell with `swapon -a` / `swapoff -a` (`swap_total_kb` = 1,048,572 on swap=on rows, 0 on swap=off rows) |
| overcommit | `vm.overcommit_memory=1`, persisted in `/etc/sysctl.d/` (`overcommit` = 1) |
| oomd | distro defaults: limit 60 %, duration **20 s** on Ubuntu (`systemd-analyze cat-config systemd/oomd.conf`) |

```
sudo fallocate -l 1G /swap.img && sudo chmod 600 /swap.img && sudo mkswap /swap.img
grep -q '^/swap.img' /etc/fstab || echo '/swap.img none swap sw 0 0' | sudo tee -a /etc/fstab
sudo swapon -a
echo 'vm.overcommit_memory = 1' | sudo tee /etc/sysctl.d/99-starving.conf && sudo sysctl --system
```

**2. Checkout and LLM.** Clone to `/opt/starving-the-machine` (the unit files' `REPO_ROOT`),
then `llm/setup.sh` installs the packages (build tools, `earlyoom`, `systemd-oomd`), creates
the `llm-svc` service user, builds llama.cpp at the pinned ref `b4762` CPU-only, downloads
`Qwen2.5-1.5B-Instruct-Q4_K_M.gguf`, and **writes `llm/models/controls.env`** (git-ignored):
kernel/systemd versions, RAM, swap, overcommit, the llama.cpp commit, model path/size/sha256,
`HOG_SIZE_MB=3000`, `MEMORY_MIN_MB=1400`. `run.sh` sources it (falling back to
`/opt/starving-the-machine/llm/models/controls.env` when run from a worktree).
```
sudo git clone <this repo> /opt/starving-the-machine && cd /opt/starving-the-machine
./llm/setup.sh
```

**3. Units and attacker.** Link the three units (`llm/README.md`, `monitor/README.md`), then
create the unprivileged, lingering `attacker` user (no sudo; its hogs land in `user.slice`):
```
sudo ln -sf "$PWD/llm/starving-llm.service" "$PWD/llm/starving-llm-mlock.service" "$PWD/monitor/starving-monitor.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo ./harness/setup_attacker.sh
make -C attacker            # run.sh also builds it if missing
```

**4. Gate 1 premise** (reclaim + throughput, swap OFF, root hog 3000 MB for 30 s —
`docs/gate1-findings.md`):
```
sudo swapoff -a && sudo ./llm/gate1_premise.sh --mode 'mmap mlock' --repeats 3 --hog-mb 3000 --duration 30; sudo swapon -a
```

**5. The grid** (grid_v3 ran overnight, with one wedge recovery; resumable). Launch it as a `system.slice` unit at `oom_score_adj 0`
with `ManagedOOMPreference=avoid`: from an SSH shell the orchestrator would sit in
`user.slice`, which oomd's `both` topology monitors and can kill (`-1000` is wrong too — the
attacker it launches would inherit it and become unkillable):
```
sudo systemd-run --unit=starving-grid --slice=system.slice --collect \
  -p ManagedOOMPreference=avoid -p OOMScoreAdjust=0 -p WorkingDirectory=$PWD \
  -p StandardOutput=append:$PWD/grid.log -p StandardError=append:$PWD/grid.log \
  /bin/bash -c './harness/run_grid.sh --repeats 5 --out results/grid_v3.csv'
```
Then the re-runs, the same way: `./harness/rerun_cells.sh --out results/grid_v4.csv`
(cells collected before the watchdog/attribution fixes), `./harness/rerun_cells.sh --only '*,oom_score_adj,many,off,*' --out results/grid_v5.csv`
(those 4 cells again after the run.sh liveness fix),
`./harness/rerun_cells.sh --only '*,none,many,off,*' --out results/grid_v6.csv` (the 3 cells
that had `killer=unknown`, with the live kernel-log capture),
`./harness/rerun_cells.sh --only '*,avoid,many,off,*' --out results/grid_v7.csv` (the last
unknowns) and `--only 'oomd,avoid,many,off,both' --out results/grid_v8.csv` (that cell again
after the false-`no_kill` fix), `./harness/steer_sweep.sh`
(fragmentation dose-response → `results/control/steer_sweep.csv`) and
`./harness/modeb_cells.sh` (monitor in the LLM's cgroup → `results/control/modeB.csv`).
Every driver supports `--dry-run`.

**6. Analyse and test** (Python 3 standard library only):
```
python3 llm/analyze_results.py results/grid_v3.csv --supersede results/grid_v4.csv \
  --supersede results/grid_v5.csv --supersede results/grid_v6.csv \
  --supersede results/grid_v7.csv --supersede results/grid_v8.csv \
  --gate1-dir results/gate1 --gate1-dir results/gate1_extra -o results/grid_v3-analysis.md
python3 -m unittest harness/test_parse_kills.py llm/test_owner_b.py
```
