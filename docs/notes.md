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

---

## 6. Phase 3 — Source + Live Confirmation of §3/§4 (Track A, issues #19 & #25)

Confirms the **hypothesized** claims in §3 (oomd victim selection) and §4 (`ManagedOOMPreference` ownership) against the **actual systemd v259 source** (`src/oom/oomd-util.c`, `src/oom/oomd-util.h`, tag `v259`) and a **live check on the VM** (`systemd 259.9-0ubuntu0.1`). Exact line numbers need `grep -n` on a v259 checkout; function names and verbatim logic are below.

### 6.1 `ManagedOOMPreference` ownership rule (#25) — CONFIRMED: `avoid` **is** honored for `starving-llm.service`

`oomd_fetch_cgroup_oom_preference(OomdCGroupContext *ctx, const char *prefix)` — `src/oom/oomd-util.c`:
- Rejects cgroups not under `prefix` (`path_startswith(...)` → `-EINVAL`).
- Reads the cgroup **directory owner**: `cg_get_owner(ctx->path, &uid)`.
- Ownership gate (verbatim logic):
  ```c
  if (uid != 0) {
          uid_t prefix_uid;
          cg_get_owner(prefix, &prefix_uid);
          if (uid != prefix_uid) { ctx->preference = MANAGED_OOM_PREFERENCE_NONE; return 0; }
  }
  r = cg_get_xattr_bool(ctx->path, "user.oomd_avoid");  /* -> AVOID */
  r = cg_get_xattr_bool(ctx->path, "user.oomd_omit");   /* -> OMIT (applied after, so OMIT wins) */
  ```
  Header doc (`oomd-util.h`): *"If the cgroup is owned by root, or the cgroups represented by ctx and prefix are owned by the same user, then set ctx->preference using the user.oomd_avoid and user.oomd_omit xattrs. Otherwise, set ctx->preference to MANAGED_OOM_PREFERENCE_NONE."*

**Rule:** the xattr is honored **iff the cgroup owner is uid 0 (root) OR equals the prefix cgroup's owner.** The forced-`NONE` path fires only for a *non-root* owner that differs from the prefix owner. (This is the later, broadened rule — not the original root-owned-only one CLAUDE.md worried about.)

**Live on the VM — does `starving-llm.service` qualify?**
- The unit sets **no `Delegate=`** (`grep -i delegate` on the unit → none), so systemd does **not** chown the service cgroup to `User=llm-svc`.
- `stat -c %U /sys/fs/cgroup/system.slice/starving-llm.service` → **`root` (uid 0)**.
- `getfattr -n user.oomd_avoid` on that cgroup → **`user.oomd_avoid="1"`** (systemd set it from the drop-in).
- Hence the `uid != 0` gate is skipped, the `user.oomd_avoid="1"` xattr is read, and `ManagedOOMPreference=avoid` **is honored**.

> **Flag vs CLAUDE.md integrity check #4:** CLAUDE.md warns the avoid arm "may silently do nothing under oomd" if the root-only rule applied on the pinned systemd version. On **v259 the rule is root-OR-same-owner**, and the service cgroup is **root-owned**, so the worry **does not bite — the oomd `avoid` arm is active, not a no-op.** It would become a no-op only if the unit set `Delegate=yes` (which chowns the cgroup to the non-root `llm-svc`); it does not. **Trust the oomd `avoid` cells.**

### 6.2 oomd victim selection (#19) — CONFIRMED: highest-`pgscan`-rate descendant cgroup

Comparator `compare_pgscan_rate_and_memory_usage` — `src/oom/oomd-util.h` (verbatim):
```c
r = CMP((*c1)->preference, (*c2)->preference);   /* preference band first; AVOID enum largest -> sorts LAST */
if (r != 0) return r;
diff1 = oomd_pgscan_rate(*c1); diff2 = oomd_pgscan_rate(*c2);
r = CMP(diff2, diff1);                            /* pgscan RATE descending: highest reclaim first */
if (r != 0) return r;
return CMP((*c2)->current_memory_usage, (*c1)->current_memory_usage);  /* tie-break: usage descending */
```
Header comment: *"The compare functions will sort from largest to smallest, putting all the contexts with 'avoid' at the end."* `oomd_pgscan_rate(c)` = `c->pgscan - c->last_pgscan` (clamped ≥ 0).
- `oomd_sort_cgroup_contexts()` **excludes OMIT** before sorting (`if (preference == MANAGED_OOM_PREFERENCE_OMIT) continue;`) and only considers cgroups under `prefix`.
- `oomd_kill_by_pgscan_rate()` kills the **first** candidate (recursive kill of that cgroup's subtree), skipping only cgroups with **both** `pgscan == 0` **and** `current_memory_usage == 0`.

> **Correction to the open question in §3 item 4:** there is **NO explicit `memory.min`/`memory.low` handling in oomd victim selection.** Both fields are read into `OomdCGroupContext` (`oomd_cgroup_context_acquire`) but **no comparator or filter uses them to skip or deprioritize a candidate.** So `MemoryMin=` does **not** make oomd deprioritize the LLM directly. Its effect is **indirect**: `memory.min` protects the LLM's clean pages from reclaim → the LLM cgroup's `pgscan` rate drops → its selection priority falls.

**Live confirmation (matches the source):** `oomd/none/single/off/both` → LLM `pgscanΔ=792256`, oomd killed the attacker's high-`pgscan` user slice. `oomd/memory_min/...` → LLM `pgscanΔ=0` (pages protected), oomd again killed the attacker. The protection acts **through `pgscan`**, exactly as the source predicts — not through any oomd-side `memory.min` rule.

### 6.3 Symbol / location corrections for §3
- §3 item 2 names `oomd_cgroup_context_compare_pgscan`; the actual v259 symbol is **`compare_pgscan_rate_and_memory_usage`** (in `oomd-util.h`), invoked via `oomd_sort_cgroup_contexts()` → `oomd_kill_by_pgscan_rate()`.
- The kill **message** (`"Killed %s due to memory pressure for %s being … with reclaim activity"`) is in `src/oom/oomd-manager.c`, not `oomd-util.c` (cited in `harness/parse_kills.py`).

**Net:** §3 and §4's model holds. The one substantive refinement is §6.2 — `memory.min`'s oomd effect is **indirect via `pgscan`**, which the live grid data confirms — and the §6.1 flag that the `avoid` arm is genuinely active on this build.
