# host-DoS evidence

Evidence for the qualitative host-DoS finding (`../host-dos-finding.md`). Each file states its
own source and format honestly — "verbatim" is used only where the line really is the exact,
full output.

## Provenance

- **Live & reproducible:** `oomd-cgroup-kill-LIVE.txt` is pulled fresh from the VM
  (`journalctl -u systemd-oomd`, full default format) and can be re-pulled.
- **Session-recorded:** the `*-SESSION.txt` files are the output the monitoring commands printed
  into this session on 2026-11-22. Their raw sources were **tmpfs / kernel ring buffer**
  (`/run/starving-watchdog.log`, `dmesg`) or the **volatile** systemd journal, and the VM was
  **reset several times** during collection, so the originals no longer exist on the VM.

## What is exact vs. reduced-format

- `watchdog-log-SESSION.txt` — **verbatim** (the exact `/run/starving-watchdog.log` lines).
- `breadcrumb-SESSION.txt` — **verbatim** (the exact `/opt/starving-grid-breadcrumb.log` lines).
- `oomd-victim_only-rampage-SESSION.txt` — the **exact `journalctl -o cat` output**. `-o cat` is
  a real journalctl format that **omits the timestamp / host / `systemd-oomd[pid]:` prefix by
  design** — so these are not paraphrased, but they are the reduced `cat` line, not the full one.
- `dmesg-kernel-reaps-hogs-SESSION.txt` — the **exact `dmesg` lines** (real pids and all fields).
  Provenance is stated in the file: the pids are from an **oomd** many-hog episode, so they show
  the **general** kernel-reaps-hog_many mechanism, **not** specifically the earlyoom cell.

## Files

- `oomd-cgroup-kill-LIVE.txt` — oomd killing the **whole attacker cgroup** (`starving-attacker.scope`)
  via `cgroup.kill` under `topology=both`: how oomd *contains* the many-hog attack where the
  per-process killers cannot.
- `oomd-victim_only-rampage-SESSION.txt` — oomd under `victim_only` killing `system.slice` members
  it should not, **including `starving-watchdog.service` and `starving-monitor.service`** (the
  monitor kill is another "blinds the defense" case; the watchdog kill shows `avoid` only
  **deprioritizes**, it does not exempt). Includes the timeline note on the two watchdog fires.
- `watchdog-log-SESSION.txt` — the watchdog firing (age=224s, and age=393s past its 200s cap).
- `breadcrumb-SESSION.txt` — `START` with no matching `DONE` for the two observed cells.
- `dmesg-kernel-reaps-hogs-SESSION.txt` — the kernel reaping `hog_many` children one at a time.
