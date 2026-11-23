# `llm/` — Local LLM Victim & Telemetry (Owner: B)

`llama.cpp` running a small quantized model (1–3B, Q4 GGUF) on **CPU only** (`-DGGML_CUDA=OFF`) as the unprivileged `llm-svc` service user in `system.slice`.

## Files

| File | Purpose |
| --- | --- |
| `setup.sh` | Installs prerequisites (`build-essential`, `cmake`, `earlyoom`, `systemd-oomd`), creates the `llm-svc` service user, builds `llama-server`, `llama-cli`, and `llama-bench` at a pinned `LLAMA_CPP_COMMIT` (CPU-only), downloads the default Q4_K_M GGUF model (`Qwen2.5-1.5B-Instruct-Q4_K_M.gguf`), and records experimental controls to `llm/models/controls.env`. |
| `run_llm.sh` | Launches `llama-server` (or `llama-cli -n -1` fallback) in continuous CPU inference mode (`--load-mode mmap` or `mlock`), sets supervisor `/proc/self/comm` to `starving-sup`, secures `127.0.0.1:${PORT}` with a `0600` `--api-key-file` (`api.key`) and `/proc/<pid>/fd` + `/proc/net/tcp` socket inode ownership check against cross-user access or port squatting, enforces the mandatory `VmLck` check on `/proc/<PID>/status` in `mlock` mode, and writes live `llm.pid`, `load_mode`, and `llama.cpp`'s internal `predicted_per_second` timing (`0.00` during stalls) to `/run/starving-llm` (or `/tmp/starving-llm`). |
| `starving-llm.service` | systemd unit for plain `mmap` mode (`User=llm-svc`, `Slice=system.slice`). |
| `starving-llm-mlock.service` | systemd unit for `mmap` + `mlock` mode (`User=llm-svc`, `Slice=system.slice`, `LimitMEMLOCK=infinity`). |
| `measure_tokens.py` | Standalone sampler for Gate 1 premise verification and harness throughput/memory logging (`tokens/sec` including `0.0` stalls while alive, `VmRSS`, `VmLck`, `RssFile`, `RssAnon`, `oom_score`, cgroup v2 `pgscan`/`pgmajfault`, and PSI `memory.pressure`). |
| `gate1_premise.sh` | Automated **Gate 1 Premise Verification** script (Nov 9 milestone). Compares `mmap` vs. `mlock` across `N` repeats under a fixed `HOG_SIZE_MB` from `controls.env` and writes `results/gate1/gate1_verdict.md`. |
| `bench_protections.sh` | Automated **Per-Protection Throughput Benchmark** (Nov 17 milestone). Iterates across `none`, `oom_score_adj`, `avoid`, `memory_min`, and `mlock` at rest and under memory pressure, writing `results/protections_latency.csv` and `results/protections_latency.md`. *Never run for the report (no output committed); per-protection tok/s comes from the grid.* |
| `analyze_results.py` | **Grid Medians & Hypothesis Verdicts** analyzer (Nov 19 milestone). Aggregates trial CSVs in `results/` (counting `no_kill` and `other_kills` in the denominator), computes 95% Wilson CIs, and evaluates **H1–H5** and their falsifiers into Markdown/JSON/CSV. |
| `test_owner_b.py` | Automated stdlib `unittest` suite testing `measure_tokens.py`, `monitor.py` (all 4 anomaly rules), and `analyze_results.py` against temporary mock `/proc` and cgroup v2 files. |

---

## 1. One-Time Setup

 inside the Ubuntu 24.04 VM:

```bash
./llm/setup.sh
```

To override the model URL or filename:

```bash
MODEL_NAME="Llama-3.2-1B-Instruct-Q4_K_M.gguf" \
MODEL_URL="https://huggingface.co/bartowski/Llama-3.2-1B-Instruct-GGUF/resolve/main/Llama-3.2-1B-Instruct-Q4_K_M.gguf" \
./llm/setup.sh
```

`setup.sh` creates `llm/models/default.gguf` (symlinked to the downloaded model) and writes the recorded baseline controls (`KERNEL_VERSION`, `SYSTEMD_DEB_VERSION`, `TOTAL_RAM_MB`, `SWAP_TOTAL_MB`, `VM_OVERCOMMIT_MEMORY`, `MODEL_SHA256`) to `llm/models/controls.env`.

---

## 2. Installing & Running the systemd Units

Copy or symlink the units into `/etc/systemd/system` and point `REPO_ROOT` at your checkout path (if not `/opt/starving-the-machine`):

```bash
sudo ln -sf "$(pwd)/llm/starving-llm.service" /etc/systemd/system/
sudo ln -sf "$(pwd)/llm/starving-llm-mlock.service" /etc/systemd/system/
echo "REPO_ROOT=$(pwd)" | sudo tee /etc/default/starving-llm
sudo systemctl daemon-reload
```

Start plain `mmap` mode:

```bash
sudo systemctl start starving-llm.service
cat /run/starving-llm/tokens_per_sec
```

Start `mmap` + `mlock` mode (automatically stops `starving-llm.service` via `Conflicts=` and verifies `VmLck` in `/proc/<PID>/status`):

```bash
sudo systemctl start starving-llm-mlock.service
journalctl -u starving-llm-mlock.service -n 20 --no-pager
```

---

## 3. Configuring Experimental Grid Protections (Drop-Ins)

Use systemd drop-ins in `/etc/systemd/system/starving-llm.service.d/override.conf` (or `starving-llm-mlock.service.d/override.conf`):

```ini
[Service]
# Protection 1: Kernel OOM killer + earlyoom badness adjustment
OOMScoreAdjust=-500

# Protection 2: systemd-oomd preference (pair with earlyoom --avoid '(^|/)(llama-server|llama-cli|starving-mon)$')
ManagedOOMPreference=avoid

# Protection 3: cgroup v2 reclaim protection (MEMORY_MIN_MB from llm/models/controls.env)
MemoryMin=1400M
```

> **Note on `systemd-oomd` cells:** Track A's harness sets `ManagedOOMMemoryPressure=kill` on the monitored slice/unit when running `oomd` trials. For `earlyoom`'s `avoid` arm, pass `--avoid '(^|/)(llama-server|llama-cli|starving-mon)$'` so `earlyoom` matches the distinct `/proc/<PID>/comm` names of the LLM (`llama-server`/`llama-cli`) and monitor (`starving-mon`).

Reload and restart after changing drop-ins:

```bash
sudo systemctl daemon-reload
sudo systemctl restart starving-llm.service
```

---

## 4. Measuring Throughput & Reclaim (`measure_tokens.py`)

### Gate 1 Premise Test (Time-Series CSV)
While the LLM is running and an unprivileged hog applies memory pressure, record `tokens/sec`, `RssFile_kB`, `oom_score`, and cgroup `pgscan` every 0.5 seconds:

```bash
python3 ./llm/measure_tokens.py --duration 30 --interval 0.5 --format csv -o premise_mmap.csv
```

### Harness Summary Row (JSON or CSV)
To capture a single summary record (median/min/max `tokens_per_sec`, `VmRSS_shrink_kB`, `RssFile_shrink_kB`, `oom_score_drop`, `max_VmLck_kB`, `cgroup_pgscan_delta`):

```bash
python3 ./llm/measure_tokens.py --duration 10 --format summary-json
python3 ./llm/measure_tokens.py --duration 10 --format summary-csv
```

---

## 5. Gate 1 Premise Verification (`gate1_premise.sh`) & Protection Benchmark (`bench_protections.sh`)

Runs the Nov 9 Gate 1 check comparing `mmap` vs. `mlock` under memory pressure (`results/gate1/gate1_verdict.md`), and the Nov 17 per-protection throughput benchmark (`results/protections_latency.csv` & `results/protections_latency.md`):

```bash
sudo ./llm/gate1_premise.sh --duration 20
sudo ./llm/bench_protections.sh --duration 15
```

---

## 6. Grid Medians & Hypothesis Verdicts (`analyze_results.py`)

Aggregates repeat runs per grid cell from `results/*.csv` (counting `no_kill` in the denominator), computes 95% Wilson confidence intervals, and evaluates **H1–H5** and their falsifiers:

```bash
python3 ./llm/analyze_results.py results/ --format markdown -o results/verdicts.md
python3 ./llm/analyze_results.py results/ --format json -o results/verdicts.json
```

---

## 7. Self-Test Suite (`test_owner_b.py`)

Run the automated mock `/proc` + cgroup v2 verification suite:

```bash
python3 ./llm/test_owner_b.py
```
