# Sizing and VM configuration (issue #1)

Host: i7 laptop, 16 GB RAM. The model runs on the CPU only; the GPU is not used
(GPU offload would move the weights out of the reclaimable page cache and remove
the mechanism under study, so `-ngl 0` stays).

These are **starting estimates**. Once the VM is up, measure the LLM's steady
`VmRSS` and adjust the hog and `MemoryMin` values from that measurement.

## VM

| Setting | Value | Why |
| --- | --- | --- |
| RAM | 4096 MB, fixed (dynamic memory / ballooning off) | Pressure is cheap to reach; host keeps ~12 GB |
| vCPUs | 4; LLM uses `THREADS=2` | Spare cores for hog, monitor, daemons, so slowdown comes from memory, not CPU contention |
| OS | Ubuntu Server 24.04, no desktop | A desktop adds large processes (e.g. `gnome-shell`) that can become accidental OOM victims |
| Disk | Fixed-size (preallocated), internal SSD | A growing disk adds latency noise exactly when evicted weights are re-faulted |
| Swap | 2 GB swapfile (swap-on arm); `swapoff -a` (swap-off arm) | systemd-oomd usually needs swap |
| Overcommit | Default: `vm.overcommit_memory=0`, `vm.overcommit_ratio=50` | Control: keep fixed, record it |

## Memory budget inside the VM (estimates)

| Process | Approx. resident |
| --- | --- |
| Ubuntu Server + systemd + daemons | ~0.4 GB |
| LLM (Qwen2.5-1.5B-Instruct Q4_K_M, ~1.1 GB file + buffers) | ~1.4–1.5 GB |
| Monitor | ~15 MB |
| Single hog | 2.5 GB (`HOG_SIZE_MB=2560`) |

Total ≈ 4.4 GB on a 4 GB VM, so pressure is real. The hog is clearly larger than
the LLM, which is the integrity requirement: if the kernel kills the LLM rather
than the hog, that is steering, not the OOM killer working as designed (#22).

## Other arms

- **Forks hog (DIMVA pattern):** 32–48 children × 64–96 MB (~3 GB total). Each
  child must stay well below the LLM's resident size even after reclaim has
  shrunk it (possibly ~0.6 GB).
- **`MemoryMin` (`MEMORY_MIN_MB`):** set to the measured steady `VmRSS` of the
  LLM after warm-up, rounded up (likely ~1500–1600). Do not guess; a value below
  the LLM's footprint leaves part of the model unprotected.

## Noise controls (laptop-specific)

- Plugged in, performance power profile, heavy host apps (browser) closed during runs.
- On 12th-gen+ i7s (P-cores + E-cores), VM threads may land on either core type,
  adding tokens/sec jitter. Rely on repeats and medians; record the CPU model.
- Watch for thermal throttling on long grid batches (lid open / cooling pad); it
  shows up as fake slowdown.

## Record in the controls table

CPU model, host RAM, hypervisor + version, VM RAM, vCPUs, disk type, swap size,
overcommit settings, kernel + systemd versions, model file + SHA-256, llama.cpp
commit, `HOG_SIZE_MB`, `MEMORY_MIN_MB`.
