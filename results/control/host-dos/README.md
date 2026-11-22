# host-DoS evidence

Evidence for the qualitative host-DoS finding (`../host-dos-finding.md`). Two provenance
classes, labelled per file:

- **`*-LIVE.txt`** — pulled fresh from the VM and reproducible (`journalctl -u systemd-oomd`).
- **`*-SESSION.txt`** — excerpts **recorded during the 2026-11-22 data-collection session**, as
  the monitoring commands printed them. Their raw sources were **tmpfs or kernel ring buffers**
  (`/run/starving-watchdog.log`, `dmesg`) or the **volatile** systemd journal (journald
  `Storage=auto` with no `/var/log/journal`), and the VM was **reset several times** during
  collection, so the originals no longer exist on the VM. These files are the recorded
  excerpts, transcribed verbatim from the session output — they are not re-pullable, and that
  limitation is stated rather than hidden.

## Files
- `oomd-cgroup-kill-LIVE.txt` — oomd killing the **whole attacker cgroup** (`starving-attacker.scope`)
  via `cgroup.kill`. This is the mechanism by which oomd/both *contains* the many-hog attack
  (the other managers cannot). Reproducible on the current boot.
- `watchdog-log-SESSION.txt` — the livelock watchdog firing on `oomd/none/many/on/victim_only`,
  including a fire at age **393 s** (past its 200 s cap — the avoid-protected watchdog was
  itself starved).
- `oomd-victim_only-rampage-SESSION.txt` — oomd under `victim_only` killing `system.slice` OS
  services (ssh, journald, snapd, rsyslog, networkd) because it cannot see the `user.slice`
  attacker. (Partly a setup artifact: the harness sets `ManagedOOMMemoryPressure=kill` on the
  whole of `system.slice` — see `../host-dos-finding.md`.)
- `breadcrumb-SESSION.txt` — `START` with no matching `DONE` for the two observed cells.
- `dmesg-earlyoom-SESSION.txt` — the kernel OOM killer reaping `hog_many` children one at a
  time (uid 1001, `oom_score_adj:0`) during `earlyoom/none/many/on`.
