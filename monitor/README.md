# monitor (owner: B)

A small rule-based watcher: reads the model's process stats and would raise an
alert on anomalies. It is a **victim**, not a defense being evaluated — its role
is to show that killing the watcher blinds the system.

Note: tiny process, so under the kernel killer and earlyoom its oom_score is tiny
and it rarely dies. "Blinding the watcher" realistically only happens under oomd
if the monitor shares the LLM's cgroup — place it deliberately and record which
case is tested.
