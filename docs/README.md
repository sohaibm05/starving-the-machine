# `docs/` — Project Proposal, Task Plan & Technical Notes

- [`proposal.pdf`](proposal.pdf) — Full project proposal (*Starving the Machine*, Nov 2, 2026)
- [`plan.md`](plan.md) — Two-week day-by-day checklist and gate schedule (Track A & Track B)
- [`notes.md`](notes.md) — Technical notes & source confirmations:
  - DIMVA 2025 paper summary (*"Linux Hurt Itself in Its Confusion"*, Bossi et al., 2025)
  - Linux kernel OOM badness formula (`mm/oom_kill.c`) and clean file-page reclaim (`RssFile`)
  - `systemd-oomd` cgroup victim selection (`src/oom/oomd-util.c` `oomd_cgroup_context_compare_pgscan`)
  - `ManagedOOMPreference=avoid` cgroup root-ownership rule and CVE-2026-15059 verification commands
  - `llama.cpp` loader analysis (`src/llama-mmap.cpp` vs. `src/llama-mlock.cpp` + `LimitMEMLOCK=infinity` + `VmLck` check)
