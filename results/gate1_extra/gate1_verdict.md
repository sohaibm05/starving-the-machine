# Gate 1 Premise Verification Report

| Metric (Median across 2 repeats) | `mmap` Mode | `mlock` Mode | Expected Direction / Threshold |
| --- | --- | --- | --- |
| Survived Trial | `True` | `True` | — |
| Median `tokens/sec` | `0.0` | `12.62` | `mmap <= 0.85 * mlock` (H5) |
| Min `tokens/sec` | `0.0` | `4.88` | `mmap < mlock` (includes `0.0` stalls) |
| Initial `VmRSS` (kB) | `1206756` | `1206654` | Comparable initial footprint |
| `VmRSS` Shrink (kB) | `799510` | `6128` | `mmap >> mlock` |
| `RssFile` Shrink (kB) | `799528` | `6156` | `>= 20%` (or `>= 100 MB`) evicted in `mmap` |
| Max `VmLck` (kB) | `0` | `1085328` | `>= 80%` of model weights (`1091133` kB) pinned in `mlock` |
| `oom_score` Drop | `133` | `1` | Reclaim lowers `mmap` badness (`>= 50`) |
| Cgroup `pgscan` Delta | `1794743` | `11878` | Higher in `mmap` (exposes to `oomd`) |

## Gate 1 Verdict
- **Clean-page reclaim & badness shift (`mmap`):** `PASS`
- **`mlock` pins weights (`VmLck` verified):** `PASS`
- **Throughput degradation (`mmap` vs `mlock`):** `PASS`
- **Testable Hypothesis (H1–H5):** Clean-page reclaim lowers `oom_score` in `mmap` while raising cgroup `pgscan`, whereas `mlock` inverts both signals across score-based vs PSI/reclaim-based managers.
