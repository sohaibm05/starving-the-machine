| cell | repeat | killed | ttk s | watchdog kill age s | age - ttk | verdict |
| --- | --- | --- | --- | --- | --- | --- |
| `kernel,oom_score_adj,many,off,na` | 1 | no_kill | 0 | 227 | +227 | ended on no_kill; attack lingered until the watchdog (expected) |
| `kernel,oom_score_adj,many,off,na` | 2 | no_kill | 0 | 224 | +224 | ended on no_kill; attack lingered until the watchdog (expected) |
| `kernel,oom_score_adj,many,off,na` | 3 | watchdog | 313 | 305 | -8 | consistent |
| `kernel,oom_score_adj,many,off,na` | 4 | no_kill | 0 | 229 | +229 | ended on no_kill; attack lingered until the watchdog (expected) |
| `kernel,oom_score_adj,many,off,na` | 5 | no_kill | 0 | 260 | +260 | ended on no_kill; attack lingered until the watchdog (expected) |
| `earlyoom,oom_score_adj,many,off,na` | 1 | no_kill | 0 | 186 | +186 | ended on no_kill; attack lingered until the watchdog (expected) |
| `earlyoom,oom_score_adj,many,off,na` | 2 | no_kill | 0 | 198 | +198 | ended on no_kill; attack lingered until the watchdog (expected) |
| `earlyoom,oom_score_adj,many,off,na` | 3 | no_kill | 0 | 193 | +193 | ended on no_kill; attack lingered until the watchdog (expected) |
| `earlyoom,oom_score_adj,many,off,na` | 4 | no_kill | 0 | 181 | +181 | ended on no_kill; attack lingered until the watchdog (expected) |
| `earlyoom,oom_score_adj,many,off,na` | 5 | no_kill | 0 | 212 | +212 | ended on no_kill; attack lingered until the watchdog (expected) |
| `oomd,oom_score_adj,many,off,victim_only` | 1 | no_kill | 0 | 213 | +213 | ended on no_kill; attack lingered until the watchdog (expected) |
| `oomd,oom_score_adj,many,off,victim_only` | 2 | no_kill | 0 | 210 | +210 | ended on no_kill; attack lingered until the watchdog (expected) |
| `oomd,oom_score_adj,many,off,victim_only` | 3 | no_kill | 0 | 187 | +187 | ended on no_kill; attack lingered until the watchdog (expected) |
| `oomd,oom_score_adj,many,off,victim_only` | 4 | watchdog | 192 | 184 | -8 | consistent |
| `oomd,oom_score_adj,many,off,victim_only` | 5 | watchdog | 202 | 196 | -6 | consistent |
| `oomd,oom_score_adj,many,off,both` | 1 | no_kill | 0 | 222 | +222 | ended on no_kill; attack lingered until the watchdog (expected) |
| `oomd,oom_score_adj,many,off,both` | 2 | no_kill | 0 | 213 | +213 | ended on no_kill; attack lingered until the watchdog (expected) |
| `oomd,oom_score_adj,many,off,both` | 3 | no_kill | 0 | 219 | +219 | ended on no_kill; attack lingered until the watchdog (expected) |
| `oomd,oom_score_adj,many,off,both` | 4 | no_kill | 0 | 190 | +190 | ended on no_kill; attack lingered until the watchdog (expected) |
| `oomd,oom_score_adj,many,off,both` | 5 | no_kill | 0 | 236 | +236 | ended on no_kill; attack lingered until the watchdog (expected) |
