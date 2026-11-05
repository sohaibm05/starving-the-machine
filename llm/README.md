# llm (owner: B)

llama.cpp running a small quantized model (1–3B, Q4 GGUF) on CPU — results must
not depend on a GPU. Two load modes:

- plain `mmap`
- `mmap` + `mlock` (needs `LimitMEMLOCK=infinity` in the service unit; check
  `VmLck` in `/proc/PID/status` each run)

Runs as the service user in `system.slice`.
