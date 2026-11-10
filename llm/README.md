# `llm/` — Local LLM Victim & Telemetry (Owner: B)

`llama.cpp` running a small quantized model (1–3B, Q4 GGUF) on **CPU only** (`-DGGML_CUDA=OFF`) as the unprivileged `llm-svc` service user in `system.slice`.

## Files

| File | Purpose |
| --- | --- |
| `setup.sh` | Installs prerequisites (`build-essential`, `cmake`, `earlyoom`, `systemd-oomd`), creates the `llm-svc` service user, builds `llama-cli` and `llama-bench` (CPU-only), downloads the default Q4_K_M GGUF model (`Qwen2.5-1.5B-Instruct-Q4_K_M.gguf`), and records experimental controls to `llm/models/controls.env`. |
| `run_llm.sh` | Launches `llama-cli` in steady CPU inference mode (`--load-mode mmap` or `mlock`), enforces the mandatory `VmLck` check on `/proc/<PID>/status` in `mlock` mode, and writes live `llm.pid`, `load_mode`, and `tokens_per_sec` to `/run/starving-llm` (or `/tmp/starving-llm`). |
| `starving-llm.service` | systemd unit for plain `mmap` mode (`User=llm-svc`, `Slice=system.slice`). |
| `starving-llm-mlock.service` | systemd unit for `mmap` + `mlock` mode (`User=llm-svc`, `Slice=system.slice`, `LimitMEMLOCK=infinity`). |
| `measure_tokens.py` | Standalone sampler for Gate 1 premise verification and harness throughput/memory logging (`tokens/sec`, `VmRSS`, `VmLck`, `RssFile`, `RssAnon`, `oom_score`, cgroup v2 `pgscan`/`pgmajfault`, and PSI `memory.pressure`). |
| `gate1_premise.sh` | Automated **Gate 1 Premise Verification** script (Nov 9 milestone). Compares `mmap` vs. `mlock` under memory pressure (using `attacker/hog_single` or a built-in unprivileged Python pressure fallback) and writes `results/gate1/gate1_verdict.md`. |
| `bench_protections.sh` | Automated **Per-Protection Throughput Benchmark** (Nov 17 milestone). Iterates across `none`, `oom_score_adj`, `avoid`, `memory_min`, and `mlock` at rest and under memory pressure, writing `results/protections_latency.csv` and `results/protections_latency.md`. |
| `analyze_results.py` | **Grid Medians & Hypothesis Verdicts** analyzer (Nov 19 milestone). Aggregates trial CSVs in `results/` (counting `no_kill` in the denominator), computes 95% Wilson CIs, and evaluates **H1–H5** and their falsifiers into Markdown/JSON/CSV. |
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

# Protection 2: systemd-oomd preference (verify systemd version ownership rule!)
ManagedOOMPreference=avoid

# Protection 3: cgroup v2 reclaim protection
MemoryMin=1500M
```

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
