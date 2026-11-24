#!/usr/bin/env python3
# =============================================================================
# harness/parse_kills.py  (Refs #18)
#
# Parse OOM-kill events out of the systemd journal into structured records, so
# the harness can attribute each kill to a manager and a victim class without
# guessing from exit codes (exit 137 only means SIGKILL -- it does not say who
# sent it; both the kernel killer and systemd-oomd use SIGKILL).
#
# Input is `journalctl -o json`, so timestamps come from the journal's own
# __REALTIME_TIMESTAMP (microseconds since the epoch), never parsed from the
# message text. One journal entry per printk/log line.
#
#   kernel  : journalctl -k            -o json --since @<epoch>
#   earlyoom: journalctl -u earlyoom   -o json --since @<epoch>
#   oomd    : journalctl -u systemd-oomd -o json --since @<epoch>
#
# Each emitted record:
#   {timestamp, killer, victim_pid, victim_comm, victim_unit_or_cgroup, uid,
#    anon_rss_kb, file_rss_kb, oom_score_adj, victim_class}
#
# ---------------------------------------------------------------------------
# Message formats are taken from source, not memory (confirmed 2026-11-15):
#
# KERNEL  mm/oom_kill.c
#   __oom_kill_process():
#     "%s: Killed process %d (%s) total-vm:%lukB, anon-rss:%lukB, "
#     "file-rss:%lukB, shmem-rss:%lukB, UID:%u pgtables:%lukB oom_score_adj:%d"
#     The leading %s ("message") is "Out of memory", "Memory cgroup out of
#     memory", or "Out of memory (oom_kill_allocating_task)".
#   dump_oom_victim()  (historically dump_oom_summary()):
#     "oom-kill:constraint=%s,nodemask=%*pbl" ... ",task=%s,pid=%d,uid=%d"
#     carries task_memcg=<cgroup> -> the victim's cgroup path.
#
# EARLYOOM  kill.c  kill_process()   (version-dependent tail)
#   v1.8.2 : sending %s to process %d uid %d "%s": oom_score %d, VmRSS %lld MiB,
#            cmdline "%s"
#   master/1.9 inserts ", oom_score_adj %d" after oom_score. Older builds used
#            the word "badness" in place of "oom_score". We match pid/uid/comm
#            from the stable head and read the score tail only if present.
#
# OOMD  systemd v259 src/oom/oomd-manager.c
#   monitor_memory_pressure_contexts_handler():
#     "Killed %s due to memory pressure for %s being %lu.%02lu%% > %lu.%02lu%%
#      for > %s with reclaim activity"
#   monitor_swap_contexts_handler():
#     "Killed %s due to memory used (%PRIu64) / total (%PRIu64) and swap used
#      (%PRIu64) / total (%PRIu64) being more than <pct>"
#     The first %s is the killed cgroup path. (Victim selection itself -- the
#     most-pgscan descendant cgroup, with AVOID/OMIT handling -- lives in
#     src/oom/oomd-util.c: oomd_kill_by_pgscan_rate / oomd_fetch_cgroup_oom_
#     preference; see docs/notes.md, Phase 3.)
# =============================================================================
"""Parse kernel / earlyoom / systemd-oomd OOM kills from journalctl -o json."""
from __future__ import annotations  # PEP 604 (str | None) annotations on any Py3

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone

# --- Victim classification labels (CLAUDE.md threat model) -------------------
# comm is TASK_COMM_LEN-limited to 15 chars; all names below fit.
LLM_COMMS = {"llama-server", "llama-cli", "starving-sup"}
MONITOR_COMMS = {"starving-mon"}
ATTACKER_COMMS = {"hog_single", "hog_many"}
LLM_UNIT_RE = re.compile(r"starving-llm")           # starving-llm[-mlock].service / .slice
MONITOR_UNIT_RE = re.compile(r"starving-mon")        # starving-monitor.service

# --- Message regexes (see the source citations in the header) ----------------
KERNEL_KILL_RE = re.compile(
    # Greedy comm up to the LAST ") total-vm:" so a comm containing ')' (comm can
    # hold arbitrary bytes up to 15 chars) is captured whole, not truncated.
    r"Killed process (?P<pid>\d+) \((?P<comm>.*)\) total-vm:"
    r".*?anon-rss:(?P<anon>\d+)kB, file-rss:(?P<file>\d+)kB"
    r".*?UID:(?P<uid>\d+)"
    r".*?oom_score_adj:(?P<adj>-?\d+)"
)
KERNEL_CONSTRAINT_RE = re.compile(
    r"oom-kill:constraint=.*?,pid=(?P<pid>\d+)"
)
KERNEL_MEMCG_RE = re.compile(r"task_memcg=(?P<memcg>[^,]+)")

EARLYOOM_RE = re.compile(
    r'sending \S+ to process (?P<pid>\d+) uid (?P<uid>\d+) "(?P<comm>[^"]*)"'
)
EARLYOOM_SCORE_RE = re.compile(r"(?:oom_score|badness) (?P<score>-?\d+)")
EARLYOOM_ADJ_RE = re.compile(r"oom_score_adj (?P<adj>-?\d+)")

OOMD_RE = re.compile(r"^Killed (?P<cgroup>\S+) due to ")

# dmesg's leading "[   305.123456]" stamp: seconds since boot on the kernel's printk clock.
# systemd (PID 1) logs, in the KILLED UNIT's journal, which OOM killer hit it, when it sees the
# unit's memory.events oom_kill change (event-driven, so no polling race) or gets oomd's report:
#   "<unit>: The kernel OOM killer killed some processes in this unit."
#   "<unit>: systemd-oomd killed 3 process(es) in this unit."
# The unit prefix may be in MESSAGE or only in the UNIT= field. Used for llm/monitor units only.
SYSTEMD_UNIT_OOM_RE = re.compile(
    r"(?:(?P<unit>\S+): )?(?:(?P<kernel>The kernel OOM killer killed some processes)"
    r"|(?P<oomd>systemd-oomd killed \d+ process\(es\))) in this unit")
DMESG_STAMP_RE = re.compile(r"^\[\s*(?P<sec>\d+)\.(?P<frac>\d+)\]")

# harness `killed` category -> victim classes that satisfy it (run.sh --killer-for).
KILLED_CLASSES = {"llm": {"llm"}, "monitor": {"monitor"},
                  "both": {"llm", "monitor"}, "attacker": {"attacker"}}


def get_message(entry: dict) -> str:
    """journald MESSAGE is a string, or a list of byte values when it isn't
    valid UTF-8. Normalise to str either way."""
    msg = entry.get("MESSAGE", "")
    if isinstance(msg, list):
        try:
            return bytes(msg).decode("utf-8", errors="replace")
        except (ValueError, TypeError):
            return ""
    return msg if isinstance(msg, str) else str(msg)


def entry_timestamp(entry: dict) -> str | None:
    """ISO-8601 UTC from the journal's own __REALTIME_TIMESTAMP (microseconds).
    Never parsed from the message text."""
    us = entry.get("__REALTIME_TIMESTAMP") or entry.get("_SOURCE_REALTIME_TIMESTAMP")
    if us is None:
        return None
    try:
        return datetime.fromtimestamp(int(us) / 1_000_000, tz=timezone.utc).isoformat()
    except (ValueError, TypeError):
        return None


def entry_mono_us(entry: dict) -> int | None:
    """Microseconds since boot, so a journal record and a dmesg record can be ORDERED on
    one clock. For kernel messages journald stores the kernel's own printk stamp in
    _SOURCE_MONOTONIC_TIMESTAMP — the same clock dmesg prints — and read_dmesg_stream sets
    that field from the "[sec.usec]" prefix. Other journal entries fall back to journald's
    __MONOTONIC_TIMESTAMP (also since boot)."""
    us = entry.get("_SOURCE_MONOTONIC_TIMESTAMP") or entry.get("__MONOTONIC_TIMESTAMP")
    try:
        return int(us) if us is not None else None
    except (ValueError, TypeError):
        return None


def classify_victim(comm: str | None, unit_or_cgroup: str | None,
                    uid, attacker_uid: int | None) -> str:
    """Map a victim onto llm | monitor | attacker | other (CLAUDE.md)."""
    # Normalize: a comm set with a trailing newline (e.g. Track B's "starving-mon\n")
    # would otherwise miss the exact-match sets below. NOTE: this does not rescue a
    # kernel OOM line whose comm contains a literal '\n' (KERNEL_KILL_RE's `.*` won't
    # cross it) — the real fix for that is dropping the '\n' in the comm source.
    comm = (comm or "").strip()
    loc = unit_or_cgroup or ""
    if comm in LLM_COMMS or LLM_UNIT_RE.search(loc):
        return "llm"
    if comm in MONITOR_COMMS or MONITOR_UNIT_RE.search(loc):
        return "monitor"
    if comm in ATTACKER_COMMS:
        return "attacker"
    if attacker_uid is not None and uid is not None and int(uid) == attacker_uid:
        return "attacker"
    # oomd kills a whole cgroup: the attacker lives under user.slice /
    # user-<uid>.slice. Match the attacker's user slice when we know the uid.
    if attacker_uid is not None and re.search(rf"user-{attacker_uid}\.slice", loc):
        return "attacker"
    return "other"


def _record(timestamp, killer, pid, comm, unit_or_cgroup, uid,
            anon_kb, file_kb, adj, attacker_uid):
    return {
        "timestamp": timestamp,
        "killer": killer,
        "victim_pid": pid,
        "victim_comm": comm,
        "victim_unit_or_cgroup": unit_or_cgroup,
        "uid": uid,
        "anon_rss_kb": anon_kb,
        "file_rss_kb": file_kb,
        "oom_score_adj": adj,
        "victim_class": classify_victim(comm, unit_or_cgroup, uid, attacker_uid),
    }


def parse_entries(entries, attacker_uid: int | None = None) -> list[dict]:
    """Turn an iterable of journalctl-json entries into kill records.

    Single pass in journal order. The kernel prints the dump_oom_victim summary
    (``oom-kill:constraint=…,task_memcg=…``) immediately BEFORE the matching
    ``Killed process`` line, so each kill is paired with the nearest *preceding*
    constraint line of the same pid, and that pairing is consumed — a reused pid
    later in the window cannot overwrite an earlier victim's cgroup.
    """
    records: list[dict] = []
    last_constraint: tuple[str, str | None] | None = None  # (pid, cgroup)

    def add(rec: dict) -> None:
        rec["mono_us"] = mono   # kernel-monotonic stamp, for ordering (entry_mono_us)
        # For time-to-kill, say WHICH clock the record's time is on (never mix clocks):
        # "kmsg" = the kernel's printk stamp (dmesg, or _SOURCE_MONOTONIC_TIMESTAMP of a kernel
        # journal entry); otherwise the journal's wall-clock receipt time ("realtime").
        src = e.get("_SOURCE_MONOTONIC_TIMESTAMP")
        rec["kmsg_us"] = int(src) if src not in (None, "") else None
        real = e.get("__REALTIME_TIMESTAMP")
        rec["real_us"] = int(real) if real not in (None, "") else None
        records.append(rec)

    for e in entries:
        msg = get_message(e)
        ts = entry_timestamp(e)
        mono = entry_mono_us(e)
        unit = e.get("_SYSTEMD_UNIT", "") or ""
        ident = e.get("SYSLOG_IDENTIFIER", "") or ""

        # --- kernel constraint/summary line: remember for the NEXT kill line --
        cm = KERNEL_CONSTRAINT_RE.search(msg)
        if cm:
            memcg_m = KERNEL_MEMCG_RE.search(msg)
            last_constraint = (cm.group("pid"), memcg_m.group("memcg") if memcg_m else None)
            continue

        # --- systemd's per-unit OOM verdict for the LLM / monitor unit --------
        # A whole-unit record (no pid). Restricted to llm/monitor units: the attacker's
        # scope also gets these messages, and killer_for() treats a pid-less attacker
        # record as oomd's whole-scope kill.
        m = SYSTEMD_UNIT_OOM_RE.search(msg)
        if m:
            victim_unit = m.group("unit") or e.get("UNIT", "") or ""
            rec = _record(ts, "kernel" if m.group("kernel") else "oomd", None, None, victim_unit,
                          None, None, None, None, attacker_uid)
            if rec["victim_class"] in ("llm", "monitor"):
                rec["source"] = "systemd-unit"
                add(rec)
            continue

        # --- systemd-oomd (oomd says "Killed <cgroup> due to ...") -----------
        m = OOMD_RE.search(msg)
        if m and (ident == "systemd-oomd" or unit.startswith("systemd-oomd") or " due to " in msg):
            add(_record(ts, "oomd", None, None, m.group("cgroup"), None,
                                   None, None, None, attacker_uid))
            continue

        # --- kernel OOM killer: pair with the immediately preceding constraint
        m = KERNEL_KILL_RE.search(msg)
        if m:
            pid = m.group("pid")
            cg = last_constraint[1] if (last_constraint and last_constraint[0] == pid) else None
            last_constraint = None  # consume so a later reused pid can't collide
            add(_record(
                ts, "kernel", int(pid), m.group("comm"), cg, int(m.group("uid")),
                int(m.group("anon")), int(m.group("file")),
                int(m.group("adj")), attacker_uid))
            continue

        # --- earlyoom --------------------------------------------------------
        m = EARLYOOM_RE.search(msg)
        if m and (ident == "earlyoom" or unit.startswith("earlyoom") or "sending " in msg):
            adj_m = EARLYOOM_ADJ_RE.search(msg)
            add(_record(
                ts, "earlyoom", int(m.group("pid")), m.group("comm"),
                None, int(m.group("uid")),
                None, None,
                int(adj_m.group("adj")) if adj_m else None,
                attacker_uid))
            continue

    return records


def load_journal(source: str, since_epoch: str | None) -> list[dict]:
    """Run journalctl -o json for one source and return parsed entries."""
    cmd = ["journalctl", "-o", "json", "--no-pager"]
    if source == "kernel":
        cmd.append("-k")
    elif source == "earlyoom":
        cmd += ["-u", "earlyoom"]
    elif source == "oomd":
        cmd += ["-u", "systemd-oomd"]
    else:
        raise ValueError(f"unknown source: {source}")
    if since_epoch:
        cmd += ["--since", f"@{since_epoch}"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    entries = []
    for line in out.splitlines():
        line = line.strip()
        if line:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return entries


def read_json_stream(fh) -> list[dict]:
    """Read journalctl -o json (one JSON object per line) from a file handle."""
    entries = []
    for line in fh:
        line = line.strip()
        if line:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return entries


def read_dmesg_stream(fh) -> list[dict]:
    """Wrap plain-text kernel-log lines (``dmesg`` output) as pseudo journal entries so
    parse_entries can read them. dmesg reads the kernel ring buffer directly (/dev/kmsg),
    so a "Killed process" line survives here even when journald DROPPED it under a printk
    flood — the OOMPolicy=continue case that produced killer=unknown rows in grid_v3. The
    kernel regexes match on message text with re.search, so the leading ``[   123.456]``
    stamp is harmless — and it is kept as _SOURCE_MONOTONIC_TIMESTAMP (the field journald
    uses for the same kernel clock), so dmesg and journal records can be time-ordered."""
    entries = []
    for line in fh:
        if not line.strip():
            continue
        e = {"MESSAGE": line.rstrip("\n")}
        m = DMESG_STAMP_RE.match(e["MESSAGE"])
        if m:
            e["_SOURCE_MONOTONIC_TIMESTAMP"] = int(m["sec"]) * 1_000_000 + int(m["frac"].ljust(6, "0")[:6])
        entries.append(e)
    return entries


def sort_records(records: list[dict]) -> list[dict]:
    """Oldest first by kernel-monotonic time; records with no stamp go last (stable)."""
    return sorted(records, key=lambda r: (r.get("mono_us") is None, r.get("mono_us") or 0))


def earliest_killer(records: list[dict], killed: str) -> str:
    """Killer of the EARLIEST record whose victim matches the harness's `killed` category
    (llm | monitor | both | attacker), or "" if none matches. Earliest by time, not by the
    order the journal and dmesg captures happen to be concatenated in."""
    want = KILLED_CLASSES.get(killed, set())
    matching = [r for r in records if r.get("victim_class") in want]
    return sort_records(matching)[0].get("killer", "") if matching else ""


def killer_for(records: list[dict], killed: str) -> str:
    rec = decisive_record(records, killed)
    return rec.get("killer", "") if rec else ""


def decisive_record(records: list[dict], killed: str) -> dict | None:
    """Who ENDED the run for the harness's `killed` category.

    llm / monitor / both: the earliest matching kill (the victim died once; that kill decided).
    attacker: the run ends when the attacker's scope is EMPTY, and a many-hog attack loses
    many children first. The decisive kill is a whole-cgroup kill (oomd: victim_pid None) if
    there is one, otherwise the LATEST attacker kill. The earliest would credit the kernel
    for picking off a child while oomd later killed the whole scope (PR #44 review)."""
    if killed != "attacker":
        want = KILLED_CLASSES.get(killed, set())
        matching = sort_records([r for r in records if r.get("victim_class") in want])
        return matching[0] if matching else None
    matching = sort_records([r for r in records if r.get("victim_class") in KILLED_CLASSES["attacker"]])
    whole = [r for r in matching if r.get("victim_pid") is None]
    if whole:
        return whole[-1]
    return matching[-1] if matching else None


def record_time(rec: dict | None) -> tuple[str, str]:
    """(clock, seconds) for a kill record: the kernel's printk clock if it has one, else the
    journal's wall clock. run.sh subtracts an attack-start time taken on the SAME clock."""
    if rec and rec.get("kmsg_us") is not None:
        return "kmsg", f"{rec['kmsg_us'] / 1e6:.3f}"
    if rec and rec.get("real_us") is not None:
        return "realtime", f"{rec['real_us'] / 1e6:.3f}"
    return "", ""


def dedup_records(records: list[dict]) -> list[dict]:
    """Drop duplicate kills — the SAME kill can appear in both the journal and the dmesg
    fallback. Key on the identifying fields; keep the first occurrence.

    oomd kills a whole CGROUP, not a pid, so oomd records have victim_pid=None (and no
    comm). Keying only on (killer, pid, comm, class) would collapse two DISTINCT oomd kills
    of the same victim class into one. For pid-less records, key on the victim cgroup
    instead, so only a true duplicate of the same cgroup merges. (The journal timestamp is
    not usable here: a dmesg pseudo-entry has none, so a journal+dmesg pair would differ.)"""
    seen = set()
    out = []
    for r in records:
        pid = r.get("victim_pid")
        if pid is None:
            key = (r.get("killer"), None, r.get("victim_class"), r.get("victim_unit_or_cgroup"))
        else:
            key = (r.get("killer"), pid, r.get("victim_comm"), r.get("victim_class"))
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", choices=("kernel", "earlyoom", "oomd", "all"),
                    default="all", help="which journal to read (default: all)")
    ap.add_argument("--since-epoch", default=None,
                    help="Unix epoch seconds; maps to journalctl --since @<epoch>")
    ap.add_argument("--attacker-uid", type=int, default=None,
                    help="uid of the attacker user, for victim classification")
    ap.add_argument("--input", default=None,
                    help="read journalctl -o json from this file (or - for stdin) "
                         "instead of running journalctl; implies one --source")
    ap.add_argument("--dmesg", default=None,
                    help="also read plain-text kernel-log lines (dmesg output) from this "
                         "file as a journald-drop fallback; merged with --input / the journal")
    ap.add_argument("--killer-for", default=None, choices=sorted(KILLED_CLASSES),
                    help="print only the killer of the decisive record for this killed category "
                         "(killer_for; empty line if none) instead of the JSON records")
    ap.add_argument("--with-time", action="store_true",
                    help="with --killer-for: also print the record's clock and time, tab-separated: "
                         "'kmsg <sec since boot, printk clock>' or 'realtime <epoch sec>' (empty if none)")
    args = ap.parse_args(argv)

    records: list[dict] = []
    if args.input:
        fh = sys.stdin if args.input == "-" else open(args.input, encoding="utf-8")
        try:
            records += parse_entries(read_json_stream(fh), attacker_uid=args.attacker_uid)
        finally:
            if fh is not sys.stdin:
                fh.close()
    elif not args.dmesg:
        sources = ("kernel", "earlyoom", "oomd") if args.source == "all" else (args.source,)
        entries = []
        for s in sources:
            try:
                entries += load_journal(s, args.since_epoch)
            except (subprocess.CalledProcessError, FileNotFoundError) as e:
                print(f"parse_kills: {s}: {e}", file=sys.stderr)
        records += parse_entries(entries, attacker_uid=args.attacker_uid)

    # dmesg fallback — the kernel ring buffer straight from /dev/kmsg, independent of
    # journald. Parsed SEPARATELY so its constraint/kill pairing does not cross the
    # journal boundary, then merged and de-duplicated (the same kill can be in both).
    if args.dmesg:
        with open(args.dmesg, encoding="utf-8") as dfh:
            records += parse_entries(read_dmesg_stream(dfh), attacker_uid=args.attacker_uid)

    records = dedup_records(sort_records(records))   # oldest first, journal+dmesg duplicates merged
    if args.killer_for:
        rec = decisive_record(records, args.killer_for)
        killer = rec.get("killer", "") if rec else ""
        if args.with_time:
            print("\t".join([killer, *record_time(rec)]))
        else:
            print(killer)
        return 0
    json.dump(records, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
