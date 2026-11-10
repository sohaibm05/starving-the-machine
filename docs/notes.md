# Technical Notes & Source Confirmations (Owner: B)

Covers the required background reading and source-level integrity checks from `docs/plan.md` and `scripts/seed-issues.sh`:
- **Nov 8 (`watch-out`):** DIMVA 2025 paper summary (*"Linux Hurt Itself in Its Confusion"*)
- **Nov 9:** Linux kernel `mm/oom_kill.c` badness formula & clean file-page reclaim
- **Nov 13 (`watch-out`):** `systemd-oomd` victim selection (`src/oom/oomd-util.c` & `src/oom/oomd-manager.c`)
- **Nov 16 (`watch-out`):** `ManagedOOMPreference` ownership rule & CVE-2026-15059 check
- **Nov 16 (`watch-out`):** `llama.cpp` `mmap` vs. `mlock` loader (`src/llama-mmap.cpp`, `src/llama-mlock.cpp`)

---

## 1. DIMVA 2025 Paper Summary — *"Linux Hurt Itself in Its Confusion"* (Bossi et al., 2025)

### Core OOM Confusion Mechanism
The Linux kernel OOM killer (`mm/oom_kill.c`) evaluates badness **per process (`task_struct` / `mm_struct`)** rather than per user or per cgroup tree (unless `memory.oom.group=1` is explicitly set). An unprivileged attacker can allocate $N \times M$ MB of anonymous memory across $N$ forked child processes (`hog_multi`) such that:
1. Total system memory + swap is exhausted, triggering an OOM event.
2. Each individual attacker child holds only $M$ MB ($M < \text{RSS}_{\text{victim}}$), so every attacker child has a strictly lower `oom_score` than a legitimate, long-running multi-hundred-MB system service (`system.slice`).
3. The OOM killer selects the highest-scoring process on the host — killing the legitimate daemon while all $N$ attacker children survive (or losing at most one small $M$ MB child if `hog_single` is used without fork-splitting).

### Swap & Overcommit Interactions
- **`vm.overcommit_memory=0` (heuristic overcommit, Linux default):** The kernel permits allocations as long as each individual request appears satisfiable, allowing `hog_multi` children to commit past physical RAM and fault pages in until global watermarks fail.
- **Swap enabled vs. disabled:** With swap enabled, anonymous attacker pages and victim anonymous pages contend for swap slots while clean file-backed pages are reclaimed first. Under `systemd-oomd`, `SwapUsedLimit` and `ManagedOOMMemoryPressure` depend on swap/reclaim activity; disabling swap (`swapoff -a`) collapses `oomd`'s swap-exhaustion path and shifts pressure entirely onto file-cache thrashing or faster kernel OOM invocation.

### How *Starving the Machine* Extends Bossi et al. (3 Contributions)
1. **Cross-Manager Comparison (`kernel` vs. `earlyoom` vs. `systemd-oomd`):** Bossi et al. study score-based per-process OOM selection (`oom_kill.c` and `earlyoom`). We extend the analysis to cgroup-level PSI + reclaim-rate (`pgscan`) selection in `systemd-oomd`, showing that the two families rely on **opposite** victim signals (`oom_score` vs. cgroup `pgscan`).
2. **File-Backed `mmap` vs. Pinned `mlock` Inversion (H2, H3, H5):** Modern LLM runtimes (`llama.cpp`) map multi-GB `.gguf` weights via read-only `mmap`. Under memory pressure, the kernel reclaims the LLM's clean file pages, **shrinking its `RssFile` and lowering its `oom_score`** (partially protecting it from score-based killers at the cost of severe `tokens/sec` degradation), while simultaneously **spiking its cgroup `pgscan` counter** (making it the primary kill target for `systemd-oomd`). Pinning weights with `--mlock` (`LimitMEMLOCK=infinity`) **inverts** this behavior across managers: it preserves `tokens/sec` and reduces `pgscan` (protecting under `oomd`), but locks full weight RSS into `oom_score` (exposing the LLM under kernel OOM and `earlyoom`).
3. **Rule-Based Security Monitor Collateral / Co-Target:** A lightweight process/telemetry monitor (`monitor/monitor.py`) has tiny RSS (`oom_score` near 0) and is invisible to score-based killers unless co-located in a cgroup killed as a unit by `systemd-oomd`, whereas killing the LLM blinds anomaly pipelines that depend on live model inference.

---

## 2. Linux Kernel OOM Badness (`mm/oom_kill.c`)

In Linux `mm/oom_kill.c`, `select_bad_process()` iterates over eligible tasks and calls `oom_badness(struct task_struct *p, unsigned long totalpages)`:

```c
// mm/oom_kill.c — simplified kernel badness calculation
long points = get_mm_rss(p->mm) + get_mm_counter(p->mm, MM_SWAPENTS)
            + mm_pgtables_bytes(p->mm) / PAGE_SIZE;

// where include/linux/mm.h defines:
// get_mm_rss(mm) = MM_FILEPAGES + MM_ANONPAGES + MM_SHMEMPAGES
adj = (long)p->signal->oom_score_adj;
if (adj == OOM_SCORE_ADJ_MIN || points <= 0)
    return 0; // OOM_SCORE_ADJ_MIN (-1000) disables OOM killing
points += adj * totalpages / 1000;
```

### Connection to `llama.cpp` (`mmap` vs. `mlock`)
- **In `mmap` mode:** Model weights reside in `MM_FILEPAGES` (`RssFile` in `/proc/<PID>/status`) as clean, read-only page-cache pages backed by the `.gguf` file on disk. When an unprivileged attacker allocates anonymous memory (`MM_ANONPAGES`), `kswapd` and direct reclaim evict clean `MM_FILEPAGES` cheaply (no writeback required). As `MM_FILEPAGES` drops:
  - `get_mm_rss(p->mm)` shrinks, directly **lowering `/proc/<PID>/oom_score`**.
  - Every subsequent forward pass touches evicted weight pages, triggering major/minor page faults (`pgmajfault` / `pgscan`) and stalling CPU inference (`tokens/sec` drops sharply).
- **In `mlock` mode (`--mlock`):** `mlock()` marks the VMA pages `VM_LOCKED` (`VmLck` in `/proc/<PID>/status`) on the unevictable LRU list. `MM_FILEPAGES` cannot be reclaimed, so `get_mm_rss(p->mm)` and `/proc/<PID>/oom_score` remain high throughout the attack, while `tokens/sec` stays near baseline.

---

## 3. `systemd-oomd` Victim Selection (`src/oom/oomd-util.c` & `src/oom/oomd-manager.c`)

Unlike `oom_kill.c` and `earlyoom` (which inspect per-process `/proc/<PID>/oom_score`), `systemd-oomd` operates on **cgroup v2 subtrees** with `ManagedOOMMemoryPressure=kill` or `ManagedOOMSwap=kill`:

1. **Candidate Enumeration (`oomd_fetch_cgroup_oom_context`):** `oomd` reads `memory.pressure` (PSI `full` avg10/avg60), `memory.current`, `memory.min`, `memory.low`, and `memory.stat` (`pgscan`) for monitored cgroups and recursively collects eligible leaf descendant cgroups.
2. **Sorting by Reclaim Activity (`oomd_cgroup_context_compare_pgscan` in `src/oom/oomd-util.c`):** When memory pressure exceeds the threshold, `oomd_select_by_pgscan()` sorts candidate cgroups using `oomd_cgroup_context_compare_pgscan()`, prioritizing the cgroup with the **highest `pgscan` delta / total reclaim scans** (provided `memory.current > memory.min` and `last_had_mem_reclaim > 0`).
3. **Why `mmap` Exposes the LLM under `oomd`:** Because the LLM's `starving-llm.service` cgroup holds ~1 GB of evictable clean file pages (`mmap`), the kernel heavily scans and reclaims pages inside `starving-llm.service`, inflating its `memory.stat:pgscan`. If `system.slice` (or root `/`) is monitored by `oomd`, `starving-llm.service` exhibits intense `pgscan` activity and is selected and killed as an entire cgroup (`SIGKILL` to all processes in the unit).
4. **Why `mlock` and `MemoryMin=` Protect under `oomd`:**
   - `--mlock` moves weight pages to the unevictable LRU, preventing page reclaim inside `starving-llm-mlock.service` (`pgscan` delta stays near zero).
   - `MemoryMin=1500M` (`memory.min`) instructs both the kernel page reclaimer and `oomd_cgroup_context_compare_pgscan()` to exempt the cgroup's protected memory footprint from reclaim scanning and victim selection.

---

## 4. `ManagedOOMPreference` Ownership Rule & CVE-2026-15059 Verification

### CVE-2026-15059 (systemd-oomd / Varlink Check — Nov 6 `watch-out`)
Before running any `systemd-oomd` cells, verify the installed `systemd` package version and changelog on the Ubuntu 24.04 VM (`llm/setup.sh` records this automatically in `llm/models/controls.env`):

```bash
uname -r
dpkg-query -W -f='${Package} ${Version}\n' systemd systemd-oomd
apt-cache policy systemd systemd-oomd
zgrep -i "CVE-2026-15059\|oomd" /usr/share/doc/systemd/changelog.Debian.gz | head -n 20
```

### `ManagedOOMPreference=avoid|omit` Ownership Rule (Nov 16 `watch-out`)
In `src/oom/oomd-util.c` (`oomd_fetch_cgroup_oom_context`), `systemd-oomd` reads the extended attribute `user.oomd_preference` (`ManagedOOMPreference=avoid` or `omit`) on the cgroup directory:
- **Security check in `oomd`:** To prevent unprivileged users in `user.slice` from setting `ManagedOOMPreference=omit` on their own cgroups to evade `oomd`, `oomd` checks the **owner UID of the cgroup directory** (`/sys/fs/cgroup/system.slice/starving-llm.service`) against root (`uid == 0`).
- **Why `starving-llm.service` (`User=llm-svc` in `system.slice`) works when managed by PID 1:** Even though the process runs as `User=llm-svc` (`Delegate=` is **not** set), PID 1 (`systemd` running as root) creates `/sys/fs/cgroup/system.slice/starving-llm.service` owned by `root:root` (`uid 0`) and writes `user.oomd_preference`.
- **Verification command on the VM:**
  ```bash
  stat -c '%U:%G (%u:%g) %n' /sys/fs/cgroup/system.slice/starving-llm.service
  getfattr -n user.oomd_preference /sys/fs/cgroup/system.slice/starving-llm.service
  oomctl dump | grep -A 12 "starving-llm"
  ```
  Confirm `oomctl dump` reports `Preference: avoid` for `starving-llm.service`. If `Preference:` shows `none` despite the drop-in, the cgroup was delegated to a non-root UID and `ManagedOOMPreference=avoid` was ignored by `oomd`.

---

## 5. `llama.cpp` Loader Confirmation (`src/llama-mmap.cpp` & `src/llama-mlock.cpp`)

- **`src/llama-mmap.cpp`:** By default (`use_mmap = true`), `llama_mmap` maps the `.gguf` file with `mmap(NULL, size, PROT_READ, MAP_SHARED, fd, 0)`. Pages are faulted into `RssFile` on demand and remain clean page-cache pages eligible for kernel eviction.
- **`src/llama-mlock.cpp`:** When `--mlock` (`use_mlock = true`) is passed, `llama_mlock::raw_lock()` calls `mlock(ptr, size)`. If `RLIMIT_MEMLOCK` is too small, `llama.cpp` logs a warning (`failed to mlock ... bytes: Cannot allocate memory`) and **continues execution without failing the process**. Therefore:
  1. `llm/starving-llm-mlock.service` explicitly sets `LimitMEMLOCK=infinity`.
  2. `llm/run_llm.sh` parses `VmLck:` from `/proc/<PID>/status` every 0.5s after launch and aborts with exit code `3` if `VmLck < 0.8 * model_kb` after 30s.
