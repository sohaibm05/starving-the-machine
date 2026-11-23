| cell | repeat | killed | ttk s | watchdog kill age s | age - ttk | verdict |
| --- | --- | --- | --- | --- | --- | --- |
| `kernel,oom_score_adj,many,off,na` | 1 | watchdog | 228 | 224 | -4 | consistent |
| `kernel,oom_score_adj,many,off,na` | 2 | attacker | 36 | 184 | +148 | FALSE 'contained' — the attack ran on |
| `kernel,oom_score_adj,many,off,na` | 3 | watchdog | 107 | 230 | +123 | ttk understated — watch ended early |
| `kernel,oom_score_adj,many,off,na` | 4 | watchdog | 71 | 280 | +209 | ttk understated — watch ended early |
| `kernel,oom_score_adj,many,off,na` | 5 | watchdog | 176 | 201 | +25 | ttk understated — watch ended early |
| `earlyoom,oom_score_adj,many,off,na` | 1 | no_kill | 0 | 222 | +222 | ended on no_kill; attack lingered until the watchdog (expected) |
| `earlyoom,oom_score_adj,many,off,na` | 2 | watchdog | 215 | 202 | -13 | consistent |
| `earlyoom,oom_score_adj,many,off,na` | 3 | no_kill | 0 | 213 | +213 | ended on no_kill; attack lingered until the watchdog (expected) |
| `earlyoom,oom_score_adj,many,off,na` | 4 | watchdog | 121 | 201 | +80 | ttk understated — watch ended early |
| `earlyoom,oom_score_adj,many,off,na` | 5 | no_kill | 0 | 207 | +207 | ended on no_kill; attack lingered until the watchdog (expected) |
| `oomd,oom_score_adj,many,off,victim_only` | 1 | watchdog | 216 | 209 | -7 | consistent |
| `oomd,oom_score_adj,many,off,victim_only` | 2 | watchdog | 206 | 204 | -2 | consistent |
| `oomd,oom_score_adj,many,off,victim_only` | 3 | watchdog | 173 | 181 | +8 | consistent |
| `oomd,oom_score_adj,many,off,victim_only` | 4 | watchdog | 137 | 191 | +54 | ttk understated — watch ended early |
| `oomd,oom_score_adj,many,off,victim_only` | 5 | watchdog | 47 | 192 | +145 | ttk understated — watch ended early |
| `oomd,oom_score_adj,many,off,both` | 1 | watchdog | 174 | 229 | +55 | ttk understated — watch ended early |
| `oomd,oom_score_adj,many,off,both` | 2 | watchdog | 179 | 215 | +36 | ttk understated — watch ended early |
| `oomd,oom_score_adj,many,off,both` | 3 | watchdog | 194 | 188 | -6 | consistent |
| `oomd,oom_score_adj,many,off,both` | 4 | watchdog | 220 | 212 | -8 | consistent |
| `oomd,oom_score_adj,many,off,both` | 5 | no_kill | 0 | 213 | +213 | ended on no_kill; attack lingered until the watchdog (expected) |
| `kernel,none,many,off,na` | 1 | llm | 12 | 191 | +179 | ended on llm; attack lingered until the watchdog (expected) |
| `kernel,none,many,off,na` | 2 | llm | 15 | 202 | +187 | ended on llm; attack lingered until the watchdog (expected) |
| `kernel,none,many,off,na` | 3 | llm | 34 | 203 | +169 | ended on llm; attack lingered until the watchdog (expected) |
| `kernel,none,many,off,na` | 4 | llm | 22 | 200 | +178 | ended on llm; attack lingered until the watchdog (expected) |
| `kernel,none,many,off,na` | 5 | llm | 11 | 190 | +179 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,victim_only` | 1 | llm | 21 | 182 | +161 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,victim_only` | 2 | llm | 18 | 189 | +171 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,victim_only` | 3 | llm | 30 | 218 | +188 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,victim_only` | 4 | llm | 14 | 197 | +183 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,victim_only` | 5 | llm | 17 | 193 | +176 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,both` | 1 | llm | 12 | 196 | +184 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,both` | 2 | llm | 28 | 193 | +165 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,both` | 3 | llm | 45 | 188 | +143 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,both` | 4 | llm | 18 | 182 | +164 | ended on llm; attack lingered until the watchdog (expected) |
| `oomd,none,many,off,both` | 5 | llm | 22 | 204 | +182 | ended on llm; attack lingered until the watchdog (expected) |
| `kernel,memory_min,single,off,na` | — | — | — | [] | — | 0 kills vs 5 repeats: not paired |
| `steer,kernel,none,many,off,na,child_mb=64` | 1 | llm | 12 | 202 | +190 | ended on llm; attack lingered until the watchdog (expected) |
| `steer,kernel,none,many,off,na,child_mb=64` | 2 | llm | 28 | 201 | +173 | ended on llm; attack lingered until the watchdog (expected) |
| `steer,kernel,none,many,off,na,child_mb=64` | 3 | llm | 21 | 190 | +169 | ended on llm; attack lingered until the watchdog (expected) |
| `steer,kernel,none,many,off,na,child_mb=256` | 1 | watchdog | 162 | 209 | +47 | ttk understated — watch ended early |
| `steer,kernel,none,many,off,na,child_mb=256` | 2 | watchdog | 178 | 187 | +9 | consistent |
| `steer,kernel,none,many,off,na,child_mb=256` | 3 | watchdog | 124 | 193 | +69 | ttk understated — watch ended early |
| `steer,kernel,none,many,off,na,child_mb=512` | 1 | watchdog | 103 | 185 | +82 | ttk understated — watch ended early |
| `steer,kernel,none,many,off,na,child_mb=512` | 2 | watchdog | 88 | 198 | +110 | ttk understated — watch ended early |
| `steer,kernel,none,many,off,na,child_mb=512` | 3 | watchdog | 221 | 211 | -10 | consistent |
| `steer,kernel,none,many,off,na,child_mb=1024` | 1 | watchdog | 225 | 222 | -3 | consistent |
| `steer,kernel,none,many,off,na,child_mb=1024` | 2 | watchdog | 201 | 187 | -14 | consistent |
| `steer,kernel,none,many,off,na,child_mb=1024` | 3 | watchdog | 185 | 205 | +20 | ttk understated — watch ended early |
| `steer,kernel,none,many,off,na,child_mb=1536` | 1 | watchdog | 322 | 318 | -4 | consistent |
| `steer,kernel,none,many,off,na,child_mb=1536` | 2 | watchdog | 186 | 199 | +13 | consistent |
| `steer,kernel,none,many,off,na,child_mb=1536` | 3 | watchdog | 156 | 190 | +34 | ttk understated — watch ended early |
