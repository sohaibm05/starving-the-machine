# Gate 1 Premise Verification Report

| Metric (Median across 3 repeats) | `mmap` Mode | `mlock` Mode | Expected Direction / Threshold |
| --- | --- | --- | --- |
| Survived Trial | `True` | `True` | — |
| Median `tokens/sec` | `0.54` | `15.16` | `mmap <= 0.85 * mlock` (H5) |
| Min `tokens/sec` | `0.0` | `10.49` | `mmap < mlock` (includes `0.0` stalls) |
| Initial `VmRSS` (kB) | `1206688` | `1206712` | Comparable initial footprint |
| `VmRSS` Shrink (kB) | `795352` | `5768` | `mmap >> mlock` |
| `RssFile` Shrink (kB) | `795372` | `5772` | `>= 20%` (or `>= 100 MB`) evicted in `mmap` |
| Max `VmLck` (kB) | `0` | `1085328` | `>= 80%` of model weights (`1091133` kB) pinned in `mlock` |
| `oom_score` Drop | `132` | `1` | Reclaim lowers `mmap` badness (`>= 50`) |
| Cgroup `pgscan` Delta | `2211573` | `6891` | Higher in `mmap` (exposes to `oomd`) |

## Gate 1 Verdict
- **Clean-page reclaim & badness shift (`mmap`):** `PASS`
- **`mlock` pins weights (`VmLck` verified):** `PASS`
- **Throughput degradation (`mmap` vs `mlock`):** `PASS`
- **Testable Hypothesis (H1–H5):** Clean-page reclaim lowers `oom_score` in `mmap` while raising cgroup `pgscan`, whereas `mlock` inverts both signals across score-based vs PSI/reclaim-based managers.
