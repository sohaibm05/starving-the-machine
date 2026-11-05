# attacker (owner: A)

Two unprivileged memory exhausters. Both run as the attacker user in `user.slice`.
No root, no capabilities.

- `hog_single.*` — one large allocation that touches its pages
- `hog_forks.*` — launcher that forks many small children each holding memory
  (mirrors the DIMVA design)

Written in C or Python. The attacker never touches the victim — it only raises
pressure and lets the OOM manager pick.
