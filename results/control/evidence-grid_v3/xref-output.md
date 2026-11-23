## Per cell (post-recovery cells with a watchdog kill, a journal drop, or killer=unknown)

| cell | grid_v3 outcomes | time_to_kill_s | watchdog kills (age s) | journald drop events / messages missed |
| --- | --- | --- | --- | --- |
| `oomd,mlock,many,off,victim_only` | llm/kernel 5 | 11, 8, 9, 15, 16 | 183, 235, 219, 225, 215 | 5 / 173181 |
| `oomd,mlock,many,off,both` | llm/kernel 5 | 10, 10, 20, 12, 8 | 185, 188, 183, 191, 206 | 5 / 147841 |
| `earlyoom,none,many,off,na` | llm/earlyoom 5 | 11, 12, 14, 13, 13 | 197, 196, 211, 212, 204 | 11 / 120671 |
| `earlyoom,oom_score_adj,many,off,na` | watchdog/watchdog 3, no_kill/- 2 | 164, 190, 0, 0, 187 | 215, 196, 183, 223, 195 | 11 / 122710 |
| `earlyoom,avoid,many,off,na` | llm/kernel 4, llm/unknown 1 | 22, 25, 29, 33, 19 | 204, 199, 203, 183, 191 | 25 / 121028 |
| `earlyoom,mlock,many,off,na` | llm/earlyoom 5 | 8, 11, 16, 7, 8 | 197 | 1 / 25936 |
| `kernel,none,many,off,na` | llm/unknown 5 | 13, 57, 129, 20, 51 | 207, 186, 191, 188, 216 | 5 / 176163 |
| `kernel,oom_score_adj,many,off,na` | watchdog/watchdog 5 | 65, 76, 251, 180, 220 | 229, 227, 223, 218, 208 | 6 / 128869 |
| `kernel,mlock,many,off,na` | llm/kernel 5 | 8, 8, 10, 12, 8 | 205, 202, 208, 212, 199 | 6 / 195195 |

## Watch-ended-early test, repeat by repeat (kill i <-> repeat i)

| cell | repeat | killed | time_to_kill_s T | watchdog age A | A - T | verdict |
| --- | --- | --- | --- | --- | --- | --- |
| `earlyoom,oom_score_adj,many,off,na` | 1 | watchdog | 164 | 215 | +51 | attack ran 51 s past the recorded ttk — run.sh stopped watching early |
| `earlyoom,oom_score_adj,many,off,na` | 2 | watchdog | 190 | 196 | +6 | within the 15 s launch/poll slop — not evidence either way |
| `earlyoom,oom_score_adj,many,off,na` | 3 | no_kill | 0 | 183 | +183 | kill came after this row was decided (no_kill at the timeout) |
| `earlyoom,oom_score_adj,many,off,na` | 4 | no_kill | 0 | 223 | +223 | kill came after this row was decided (no_kill at the timeout) |
| `earlyoom,oom_score_adj,many,off,na` | 5 | watchdog | 187 | 195 | +8 | within the 15 s launch/poll slop — not evidence either way |
| `kernel,oom_score_adj,many,off,na` | 1 | watchdog | 65 | 229 | +164 | attack ran 164 s past the recorded ttk — run.sh stopped watching early |
| `kernel,oom_score_adj,many,off,na` | 2 | watchdog | 76 | 227 | +151 | attack ran 151 s past the recorded ttk — run.sh stopped watching early |
| `kernel,oom_score_adj,many,off,na` | 3 | watchdog | 251 | 223 | -28 | consistent (run.sh saw the kill late, not early) |
| `kernel,oom_score_adj,many,off,na` | 4 | watchdog | 180 | 218 | +38 | attack ran 38 s past the recorded ttk — run.sh stopped watching early |
| `kernel,oom_score_adj,many,off,na` | 5 | watchdog | 220 | 208 | -12 | consistent (run.sh saw the kill late, not early) |

## oomd monitored cgroups at dump time (max over the cell's repeats)

| oomd cell (protection_attack_swap_topology) | monitored cgroup | limit | max avg10 | max avg60 | max avg300 |
| --- | --- | --- | --- | --- | --- |
| `memory_min_many_off_both` | `/system.slice` | 60.00% | 15.93 | 6.17 | 4.36 |
| `memory_min_many_off_both` | `/user.slice` | 60.00% | 22.93 | 8.27 | 5.1 |
| `memory_min_many_off_victim_only` | `/system.slice` | 60.00% | 33.32 | 12.15 | 4.25 |
| `memory_min_many_on_both` | `/system.slice` | 60.00% | 60.36 | 38.1 | 27.85 |
| `memory_min_many_on_both` | `/user.slice` | 60.00% | 71.15 | 60.72 | 41.17 |
| `memory_min_many_on_both` | `/user.slice/user-1000.slice/user@1000.service` | 50.00% | 0.0 | 0.0 | 0.0 |
| `mlock_many_off_both` | `/system.slice` | 60.00% | 23.91 | 20.59 | 16.84 |
| `mlock_many_off_both` | `/user.slice` | 60.00% | 60.76 | 59.11 | 52.21 |
| `mlock_many_off_victim_only` | `/system.slice` | 60.00% | 18.58 | 20.3 | 21.76 |
| `mlock_many_off_victim_only` | `/user.slice/user-1000.slice/user@1000.service` | 50.00% | 0.0 | 0.0 | 0.0 |
| `mlock_many_on_both` | `/system.slice` | 60.00% | 37.84 | 25.98 | 19.58 |
| `mlock_many_on_both` | `/user.slice` | 60.00% | 73.54 | 56.94 | 51.66 |
| `mlock_many_on_both` | `/user.slice/user-1000.slice/user@1000.service` | 50.00% | 0.0 | 0.0 | 0.0 |
| `mlock_single_off_victim_only` | `/system.slice` | 60.00% | 1.08 | 0.19 | 0.04 |
| `mlock_single_on_both` | `/system.slice` | 60.00% | 35.33 | 31.43 | 32.32 |
| `mlock_single_on_both` | `/user.slice` | 60.00% | 66.84 | 55.57 | 48.98 |
| `mlock_single_on_both` | `/user.slice/user-1000.slice/user@1000.service` | 50.00% | 12.81 | 2.85 | 0.61 |
| `mlock_single_on_victim_only` | `/system.slice` | 60.00% | 35.17 | 38.57 | 34.16 |
| `mlock_single_on_victim_only` | `/user.slice/user-1000.slice/user@1000.service` | 50.00% | 17.55 | 23.0 | 7.08 |
