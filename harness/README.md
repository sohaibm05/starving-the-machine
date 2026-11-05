# harness (owner: A)

One command per grid cell. Per cell it:

1. snapshots the VM to a clean state (or drops caches + restarts services in a
   fresh cgroup, the cheaper path)
2. sets controls (overcommit, swap on/off, cgroup topology)
3. starts the LLM and monitor, measures baseline tokens/sec
4. launches the attacker
5. records who died and when (dmesg for the kernel killer; the daemon's journal
   for earlyoom / oomd)
6. writes one row to `results/`

Repeats N times, reports medians. Per-run timeout; "no kill" is a valid recorded
outcome (the kernel-killer arm can livelock).
