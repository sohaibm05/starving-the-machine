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

### How *Starving the Machine* Extends Bossi et al. (3 Contributions & Testable Hypotheses)
1. **Cross-Manager Comparison (`kernel` vs. `earlyoom` vs. `systemd-oomd`):** Bossi et al. (DIMVA 2025) studied **only the in-kernel Linux OOM killer (`mm/oom_kill.c`)** on generic server applications; they did **not** evaluate userspace OOM daemons (`earlyoom` or `systemd-oomd`) or memory-mapped LLM workloads. We extend their methodology across all three managers to test whether score-based per-process selection (`oom_kill.c`, `earlyoom`) and cgroup-level PSI + reclaim-rate (`pgscan`) selection (`systemd-oomd`) diverge in which victim they kill (**H1, H2**).
2. **Hypothesized File-Backed `mmap` vs. Pinned `mlock` Inversion (H2, H3, H5 — To Be Tested Empirically):** Modern LLM runtimes (`llama.cpp`) map multi-GB `.gguf` weights via read-only `mmap`. We **hypothesize** that under memory pressure, kernel eviction of clean file-backed weight pages will:
   - Shrink `RssFile` and lower `/proc/<PID>/oom_score` while severely degrading `tokens/sec` via page re-fault stalls (**H5**; *falsifier:* `mmap` median `tokens/sec` stays within 10% of `mlock`).
   - Spike the LLM cgroup's `memory.stat:pgscan` counter, exposing the `mmap` LLM to `systemd-oomd` while partially shielding it from score-based killers (**H2**; *falsifier:* all three managers exhibit identical default LLM kill rates).
   - Invert victim vulnerability when weights are pinned with `--mlock` (`LimitMEMLOCK=infinity`), raising `oom_score` under `kernel`/`earlyoom` while cutting `pgscan` under `systemd-oomd` (**H3**; *falsifier:* `mlock` shifts LLM kill rates in the same direction across all managers).
3. **Rule-Based Security Monitor Collateral / Co-Target:** A lightweight process/telemetry monitor (`monitor/monitor.py`, `/proc/self/comm` set to `starving-mon`) has tiny RSS (`oom_score` near 0) and is hypothesized to survive score-based killers, whereas under `systemd-oomd` its survival depends on whether it runs in a separate unit (Mode A) or co-located inside `starving-llm.service`'s cgroup (Mode B, killed as a unit).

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

### Predicted Mechanism for `llama.cpp` (`mmap` vs. `mlock`, Tested in Gate 1)
- **In `mmap` mode:** Model weights reside in `MM_FILEPAGES` (`RssFile` in `/proc/<PID>/status`) as clean, read-only page-cache pages backed by the `.gguf` file on disk. When an unprivileged attacker allocates anonymous memory (`MM_ANONPAGES`), `kswapd` and direct reclaim can evict clean `MM_FILEPAGES` without writeback. Our testable premise (verified by `llm/gate1_premise.sh`) is that as `MM_FILEPAGES` drops:
  - `get_mm_rss(p->mm)` shrinks, lowering `/proc/<PID>/oom_score`.
  - Subsequent forward passes touch evicted weight pages, triggering page re-faults (`pgmajfault` / `pgscan`) and stalling CPU inference (`tokens/sec` drops, including `0.0` tok/s stalls).
- **In `mlock` mode (`--mlock`):** `mlock()` marks the VMA pages `VM_LOCKED` (`VmLck` in `/proc/<PID>/status`) on the unevictable LRU list. `MM_FILEPAGES` cannot be reclaimed, so `get_mm_rss(p->mm)` and `/proc/<PID>/oom_score` remain high throughout the attack, while `tokens/sec` is predicted to stay near baseline.

---

## 3. `systemd-oomd` Victim Selection (`src/oom/oomd-util.c` & `src/oom/oomd-manager.c`)

Unlike `oom_kill.c` and `earlyoom` (which inspect per-process `/proc/<PID>/oom_score`), `systemd-oomd` operates on **cgroup v2 subtrees** with `ManagedOOMMemoryPressure=kill` or `ManagedOOMSwap=kill`:

1. **Candidate Enumeration (`oomd_fetch_cgroup_oom_context`):** `oomd` reads `memory.pressure` (PSI `full` avg10/avg60), `memory.current`, `memory.min`, `memory.low`, and `memory.stat` (`pgscan`) for monitored cgroups and recursively collects eligible leaf descendant cgroups.
2. **Sorting by Reclaim Activity (`oomd_cgroup_context_compare_pgscan` in `src/oom/oomd-util.c`):** When memory pressure exceeds the threshold, `oomd_select_by_pgscan()` sorts candidate cgroups using `oomd_cgroup_context_compare_pgscan()`, prioritizing the cgroup with the **highest `pgscan` delta / total reclaim scans** (with `last_had_mem_reclaim` tracking recent reclaim activity).
3. **Hypothesized Exposure of `mmap` under `oomd` (H2 & H3):** Because `starving-llm.service` holds ~1 GB of evictable clean file pages in `mmap` mode, we hypothesize that page reclaim inside `starving-llm.service` will inflate its `memory.stat:pgscan`, causing `systemd-oomd` to select and kill `starving-llm.service` when `system.slice` (or root `/`) is monitored.
4. **Hypothesized Effect of `mlock` and `MemoryMin=` under `oomd` (H3 & H4):**
   - `--mlock` moves weight pages to the unevictable LRU, which is hypothesized to keep `pgscan` delta near zero in `starving-llm-mlock.service`.
   - `MemoryMin=1400M` (`MEMORY_MIN_MB` in `llm/models/controls.env`, writing `memory.min`) instructs the kernel page reclaimer to protect up to 1400 MB in the cgroup from reclaim scanning; whether `memory.min` causes `systemd-oomd` to skip or deprioritize the cgroup (indirectly via reduced `pgscan` or via explicit `memory.min` handling in `src/oom/oomd-util.c`) is a hypothesis to confirm against the exact `systemd` source (`src/oom/oomd-util.c`) and empirical trials during #19.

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
In `src/core/cgroup.c` and `src/oom/oomd-util.c` (`oomd_fetch_cgroup_oom_context`), PID 1 writes boolean extended attributes **`user.oomd_avoid`** (`"1"`) and **`user.oomd_omit`** (`"1"`) on the unit's cgroup directory when `ManagedOOMPreference=avoid` or `omit` is configured:
- **Security check in `oomd`:** To prevent unprivileged users in `user.slice` from setting `user.oomd_avoid` or `user.oomd_omit` on their own delegated cgroups to evade `oomd`, `oomd` checks the **owner UID of the cgroup directory** (`/sys/fs/cgroup/system.slice/starving-llm.service`) against root (`uid == 0`).
- **Why `starving-llm.service` (`User=llm-svc` in `system.slice`) works when managed by PID 1:** Even though the process runs as `User=llm-svc` (`Delegate=` is **not** set), PID 1 (`systemd` running as root) creates `/sys/fs/cgroup/system.slice/starving-llm.service` owned by `root:root` (`uid 0`) and sets `user.oomd_avoid="1"`.
- **Verification commands on the VM:**
  ```bash
  systemctl show -p ManagedOOMPreference starving-llm.service
  stat -c '%U:%G (%u:%g) %n' /sys/fs/cgroup/system.slice/starving-llm.service
  getfattr -d -m 'user\.oomd_' /sys/fs/cgroup/system.slice/starving-llm.service
  oomctl dump | grep -A 12 "starving-llm"
  ```
  Confirm `getfattr` shows `user.oomd_avoid="1"` and `oomctl dump` reports `Preference: avoid` for `starving-llm.service`. If `Preference:` shows `none` despite the drop-in, the cgroup was delegated to a non-root UID and `ManagedOOMPreference=avoid` was ignored by `oomd`.

---

## 5. `llama.cpp` Loader Confirmation (`src/llama-mmap.cpp` & `src/llama-mlock.cpp`) & Local Server Hardening

- **`src/llama-mmap.cpp`:** By default (`use_mmap = true`), `llama_mmap` maps the `.gguf` file with `mmap(NULL, size, PROT_READ, MAP_SHARED, fd, 0)`. Pages are faulted into `RssFile` on demand and remain clean page-cache pages eligible for kernel eviction.
- **`src/llama-mlock.cpp`:** When `--mlock` (`use_mlock = true`) is passed, `llama_mlock::raw_lock()` calls `mlock(ptr, size)`. If `RLIMIT_MEMLOCK` is too small, `llama.cpp` logs a warning (`failed to mlock ... bytes: Cannot allocate memory`) and **continues execution without failing the process**. Therefore:
  1. `llm/starving-llm-mlock.service` explicitly sets `LimitMEMLOCK=infinity`.
  2. `llm/run_llm.sh` parses `VmLck:` from `/proc/<PID>/status` every 0.5s after launch and aborts with exit code `3` if `VmLck < 0.8 * model_kb` after 30s.
- **Cross-User Localhost Isolation (`llm/run_llm.sh`):** Because the unprivileged attacker runs in `user.slice` on the same host (`127.0.0.1`), `llm/run_llm.sh` hardens `llama-server` by:
  1. Verifying `127.0.0.1:${PORT}` is not already bound before launching `llama-server`, and then verifying in `/proc/<pid>/fd` + `/proc/net/tcp` that the listening socket inode belongs to `llama-server`'s PID (preventing port squatting, exit code `4` on failure).
  2. Generating a per-run random 256-bit secret key in `${STATE_DIR}/api.key` with mode `0600` (readable only by `llm-svc`), passing `--api-key-file` to `llama-server`, and sending `Authorization: Bearer <key>` on supervisor `/completion` requests so the attacker UID cannot query or interfere with the server.
