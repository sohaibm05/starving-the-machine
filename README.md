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
| `results/` | — | One CSV row per grid cell (`grid_v3.csv`, N=5); analysis + H1–H5 verdicts in `grid_v3-analysis.md`; qualitative host-DoS & attribution notes in `results/control/` |
| `docs/` | — | Proposal, notes, sources |
| `scripts/` | — | `seed-issues.sh` — creates milestones, labels and task issues |

## Owners

- **A** — attacker + harness
- **B** — LLM + monitor + measurement
- Both review every week gate.

## Running the grid

One grid cell:
`harness/run.sh --manager <kernel|earlyoom|oomd> --protection <none|oom_score_adj|avoid|memory_min|mlock> --attack <single|many> --swap <on|off> [--topology <victim_only|both>] --repeats N --out results/grid_v3.csv`

The whole grid in one command (resumable; arms the livelock watchdog, skips the
unmeasurable many-hog × swap=on cells):
`sudo harness/run_grid.sh --repeats 5 --out results/grid_v3.csv`

Analyse: `python3 llm/analyze_results.py results/grid_v3.csv` → per-cell medians,
Wilson CIs, and the H1–H5 verdicts (written to `results/grid_v3-analysis.md`).

## Environment note

Full Ubuntu VM only — **not WSL2** (systemd-oomd needs systemd + cgroup v2 + PSI).
Disable ballooning, fix vCPU count, ~4–6 GB RAM. Record `vm.overcommit_memory`,
swap size, kernel + systemd versions up front. Confirm CVE-2026-15059 patched
(`apt upgrade`, record the systemd package version).
