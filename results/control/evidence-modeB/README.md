# Mode B runtime evidence (copied off the VM, 2026-11-23 23:05 UTC, read-only)

| file | source on the VM |
| --- | --- |
| `modeb-console.txt` | `/opt/starving-results/modeb.log` (run.sh console; `*.log` is git-ignored) |
| `oomd-journal.txt` | `journalctl -u systemd-oomd --since 22:30` — every candidate list and kill |
| `llm-monitor-journal-repeat1.txt` | `journalctl -u starving-llm -u starving-monitor -u systemd-journald`, 22:41:50–22:44:00 (many-hog repeat 1) |
| `oomctl/` | one `oomctl dump` per repeat (`none_{many,single}_on_both_r{1..5}.txt`) |

Written up in `../modeB-finding.md`. Note: in Mode B the monitor runs inside
`starving-llm.service`, so its JSON alerts appear under the `starving-llm` unit.
