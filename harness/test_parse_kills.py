#!/usr/bin/env python3
# =============================================================================
# harness/test_parse_kills.py  (Refs #18)
#
# Plain-unittest coverage for parse_kills.py. Runs with NO VM and NO journal:
#
#     python3 -m unittest harness/test_parse_kills.py -v
#     # or:  cd harness && python3 -m unittest test_parse_kills -v
#
# Fixtures are built from the real message formats confirmed from source
# (citations in parse_kills.py's header). They are hand-written, so they are
# only as good as those formats -- capture real samples on the VM and diff:
#
#   # 1. Trigger a kill (example: kernel arm, swap off, growing hog as attacker)
#   sudo swapoff -a
#   runuser -u attacker -- ./attacker/hog_single --until-killed \
#       --progress-file /tmp/hog.mb
#
#   # 2. Dump the exact journal lines each manager wrote (last 10 min):
#   SINCE=$(date -d '10 min ago' +%s)
#   journalctl -k            -o json --since @$SINCE | grep -i 'Killed process\|oom-kill:'
#   journalctl -u earlyoom   -o json --since @$SINCE | grep -i 'sending'
#   journalctl -u systemd-oomd -o json --since @$SINCE | grep -i 'Killed'
#
#   # 3. Run the parser against the same window and eyeball the records:
#   ./harness/parse_kills.py --since-epoch $SINCE --attacker-uid "$(id -u attacker)"
#
# If a real line's wording differs (e.g. a newer earlyoom, or a kernel that
# renamed a field), update the regexes in parse_kills.py and the fixtures here
# together, keeping the source citation current.
# =============================================================================
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_kills  # noqa: E402


def entry(message, ts_us="1763200000000000", **fields):
    e = {"MESSAGE": message, "__REALTIME_TIMESTAMP": ts_us}
    e.update(fields)
    return e


# --- Fixtures: exact source wording ------------------------------------------
# kernel mm/oom_kill.c __oom_kill_process() + dump_oom_victim()
K_CONSTRAINT_HOG = (
    "oom-kill:constraint=CONSTRAINT_NONE,nodemask=(null),cpuset=session-3.scope,"
    "mems_allowed=0,global_oom,task_memcg=/user.slice/user-1001.slice/session-3.scope,"
    "task=hog_single,pid=4242,uid=1001"
)
K_KILL_HOG = (
    "Out of memory: Killed process 4242 (hog_single) total-vm:3080000kB, "
    "anon-rss:3072000kB, file-rss:0kB, shmem-rss:0kB, UID:1001 pgtables:6080kB "
    "oom_score_adj:0"
)
K_KILL_LLM = (
    "Memory cgroup out of memory: Killed process 2000 (llama-server) "
    "total-vm:2400000kB, anon-rss:50000kB, file-rss:700000kB, shmem-rss:0kB, "
    "UID:998 pgtables:5000kB oom_score_adj:0"
)
# earlyoom kill.c kill_process()
E_V182_LLM = ('sending SIGTERM to process 2000 uid 998 "llama-server": '
              'oom_score 833, VmRSS 1100 MiB, cmdline "llama-server -m model.gguf"')
E_MASTER_HOG = ('sending SIGKILL to process 4242 uid 1001 "hog_single": '
                'oom_score 1200, oom_score_adj 0, VmRSS 3000 MiB, '
                'cmdline "hog_single --until-killed"')
E_LEGACY_BADNESS = ('sending SIGTERM to process 2001 uid 998 "llama-cli": '
                    'badness 745, VmRSS 1100 MiB')
# systemd-oomd oomd-manager.c
O_PRESSURE = (
    "Killed /user.slice/user-1001.slice/user@1001.service/session.slice/hog.scope "
    "due to memory pressure for /user.slice/user-1001.slice being 62.00% > 50.00% "
    "for > 20s with reclaim activity"
)
O_SWAP_LLM = (
    "Killed /system.slice/starving-llm.service due to memory used (3500000) / "
    "total (4000000) and swap used (1900000) / total (2000000) being more than 90.00%"
)


class TestKernel(unittest.TestCase):
    def test_hog_kill_with_cgroup_from_constraint(self):
        recs = parse_kills.parse_entries(
            [entry(K_CONSTRAINT_HOG), entry(K_KILL_HOG)], attacker_uid=1001)
        self.assertEqual(len(recs), 1)
        r = recs[0]
        self.assertEqual(r["killer"], "kernel")
        self.assertEqual(r["victim_pid"], 4242)
        self.assertEqual(r["victim_comm"], "hog_single")
        self.assertEqual(r["uid"], 1001)
        self.assertEqual(r["anon_rss_kb"], 3072000)
        self.assertEqual(r["file_rss_kb"], 0)
        self.assertEqual(r["oom_score_adj"], 0)
        self.assertEqual(r["victim_unit_or_cgroup"],
                         "/user.slice/user-1001.slice/session-3.scope")
        self.assertEqual(r["victim_class"], "attacker")

    def test_kill_without_preceding_constraint_has_no_cgroup(self):
        # The kernel always prints the constraint line BEFORE the kill; a kill
        # with no preceding constraint gets no cgroup (never a stale one).
        recs = parse_kills.parse_entries([entry(K_KILL_HOG)])
        self.assertIsNone(recs[0]["victim_unit_or_cgroup"])

    def test_pid_reuse_does_not_cross_contaminate(self):
        # Same pid (100) killed twice in the window: each kill must take the
        # cgroup from ITS OWN preceding constraint, not a global pid map.
        c1 = ("oom-kill:constraint=CONSTRAINT_NONE,nodemask=(null),global_oom,"
              "task_memcg=/user.slice/user-1001.slice/a.scope,task=hog_single,pid=100,uid=1001")
        k1 = ("Out of memory: Killed process 100 (hog_single) total-vm:1kB, anon-rss:1kB, "
              "file-rss:0kB, shmem-rss:0kB, UID:1001 pgtables:0kB oom_score_adj:0")
        c2 = ("oom-kill:constraint=CONSTRAINT_NONE,nodemask=(null),global_oom,"
              "task_memcg=/system.slice/starving-llm.service,task=llama-server,pid=100,uid=998")
        k2 = ("Memory cgroup out of memory: Killed process 100 (llama-server) total-vm:1kB, "
              "anon-rss:1kB, file-rss:0kB, shmem-rss:0kB, UID:998 pgtables:0kB oom_score_adj:0")
        recs = parse_kills.parse_entries(
            [entry(c1), entry(k1), entry(c2), entry(k2)], attacker_uid=1001)
        self.assertEqual(recs[0]["victim_unit_or_cgroup"], "/user.slice/user-1001.slice/a.scope")
        self.assertEqual(recs[0]["victim_class"], "attacker")
        self.assertEqual(recs[1]["victim_unit_or_cgroup"], "/system.slice/starving-llm.service")
        self.assertEqual(recs[1]["victim_class"], "llm")

    def test_comm_with_parenthesis(self):
        k = ("Out of memory: Killed process 55 (weird)name) total-vm:1kB, anon-rss:1kB, "
             "file-rss:0kB, shmem-rss:0kB, UID:0 pgtables:0kB oom_score_adj:0")
        recs = parse_kills.parse_entries([entry(k)])
        self.assertEqual(recs[0]["victim_comm"], "weird)name")

    def test_memcg_oom_message_prefix_classifies_llm(self):
        recs = parse_kills.parse_entries([entry(K_KILL_LLM)])
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["victim_comm"], "llama-server")
        self.assertEqual(recs[0]["file_rss_kb"], 700000)
        self.assertEqual(recs[0]["victim_class"], "llm")

    def test_message_as_byte_list(self):
        recs = parse_kills.parse_entries([entry(list(K_KILL_HOG.encode("utf-8")))])
        self.assertEqual(recs[0]["victim_pid"], 4242)


class TestEarlyoom(unittest.TestCase):
    def test_v182_format_no_adj(self):
        recs = parse_kills.parse_entries(
            [entry(E_V182_LLM, SYSLOG_IDENTIFIER="earlyoom")])
        r = recs[0]
        self.assertEqual(r["killer"], "earlyoom")
        self.assertEqual(r["victim_pid"], 2000)
        self.assertEqual(r["uid"], 998)
        self.assertEqual(r["victim_comm"], "llama-server")
        self.assertIsNone(r["oom_score_adj"])
        self.assertEqual(r["victim_class"], "llm")

    def test_master_format_with_adj(self):
        recs = parse_kills.parse_entries(
            [entry(E_MASTER_HOG, SYSLOG_IDENTIFIER="earlyoom")], attacker_uid=1001)
        r = recs[0]
        self.assertEqual(r["oom_score_adj"], 0)
        self.assertEqual(r["victim_class"], "attacker")

    def test_legacy_badness_wording(self):
        recs = parse_kills.parse_entries(
            [entry(E_LEGACY_BADNESS, SYSLOG_IDENTIFIER="earlyoom")])
        self.assertEqual(recs[0]["victim_pid"], 2001)
        self.assertEqual(recs[0]["victim_class"], "llm")  # llama-cli


class TestOomd(unittest.TestCase):
    def test_pressure_kill_attacker_slice(self):
        recs = parse_kills.parse_entries(
            [entry(O_PRESSURE, SYSLOG_IDENTIFIER="systemd-oomd")], attacker_uid=1001)
        r = recs[0]
        self.assertEqual(r["killer"], "oomd")
        self.assertIsNone(r["victim_pid"])
        self.assertTrue(r["victim_unit_or_cgroup"].startswith("/user.slice/user-1001.slice"))
        self.assertEqual(r["victim_class"], "attacker")

    def test_swap_kill_llm_unit(self):
        recs = parse_kills.parse_entries(
            [entry(O_SWAP_LLM, SYSLOG_IDENTIFIER="systemd-oomd")])
        r = recs[0]
        self.assertEqual(r["killer"], "oomd")
        self.assertEqual(r["victim_unit_or_cgroup"], "/system.slice/starving-llm.service")
        self.assertEqual(r["victim_class"], "llm")


class TestClassificationAndMixed(unittest.TestCase):
    def test_other_victim(self):
        self.assertEqual(
            parse_kills.classify_victim("sshd", "/system.slice/ssh.service", 0, 1001),
            "other")

    def test_attacker_by_uid_only(self):
        # Unknown comm but the attacker uid -> attacker.
        self.assertEqual(
            parse_kills.classify_victim("python3", "", 1001, 1001), "attacker")

    def test_monitor_by_comm(self):
        self.assertEqual(parse_kills.classify_victim("starving-mon", "", 998, None),
                         "monitor")

    def test_mixed_stream_counts_and_timestamp(self):
        recs = parse_kills.parse_entries([
            entry(K_CONSTRAINT_HOG), entry(K_KILL_HOG),
            entry(E_V182_LLM, SYSLOG_IDENTIFIER="earlyoom"),
            entry(O_SWAP_LLM, SYSLOG_IDENTIFIER="systemd-oomd"),
        ], attacker_uid=1001)
        killers = [r["killer"] for r in recs]
        self.assertEqual(killers, ["kernel", "earlyoom", "oomd"])
        # Timestamp comes from __REALTIME_TIMESTAMP, is UTC, not parsed from text.
        self.assertTrue(recs[0]["timestamp"].endswith("+00:00"))


class TestDmesgFallback(unittest.TestCase):
    """read_dmesg_stream lets parse_kills read the kernel ring buffer directly (dmesg),
    so an LLM OOM-kill is still attributed when journald dropped the line under a printk
    flood (the OOMPolicy=continue case that gave killer=unknown in grid_v3)."""

    def test_dmesg_format_kernel_llm_kill(self):
        # Real dmesg lines: plain text, leading "[   NNN.NNN]" monotonic timestamp, no
        # journal JSON. The kill still attributes to the kernel with the LLM victim class.
        dmesg_lines = [
            "[  305.123456] oom-kill:constraint=CONSTRAINT_NONE,nodemask=(null),"
            "global_oom,task_memcg=/system.slice/starving-llm.service,"
            "task=llama-server,pid=2000,uid=998",
            "[  305.123500] Out of memory: Killed process 2000 (llama-server) "
            "total-vm:2400000kB, anon-rss:50000kB, file-rss:700000kB, shmem-rss:0kB, "
            "UID:998 pgtables:5000kB oom_score_adj:0",
        ]
        recs = parse_kills.parse_entries(
            parse_kills.read_dmesg_stream(iter(dmesg_lines)), attacker_uid=1001)
        self.assertEqual(len(recs), 1)
        r = recs[0]
        self.assertEqual(r["killer"], "kernel")
        self.assertEqual(r["victim_pid"], 2000)
        self.assertEqual(r["victim_comm"], "llama-server")
        self.assertEqual(r["victim_class"], "llm")
        self.assertEqual(r["victim_unit_or_cgroup"], "/system.slice/starving-llm.service")

    def test_dedup_drops_kill_seen_in_both_journal_and_dmesg(self):
        # The same kernel kill captured by BOTH journald and dmesg must collapse to one.
        journal = parse_kills.parse_entries(
            [entry(K_CONSTRAINT_HOG), entry(K_KILL_HOG)], attacker_uid=1001)
        dmesg = parse_kills.parse_entries(
            parse_kills.read_dmesg_stream(iter([K_CONSTRAINT_HOG, K_KILL_HOG])),
            attacker_uid=1001)
        self.assertEqual(len(parse_kills.dedup_records(journal + dmesg)), 1)

    def test_dedup_keeps_distinct_pidless_oomd_kills(self):
        # oomd kills have victim_pid=None. Two DISTINCT oomd kills of the same victim class
        # but different cgroups must NOT collapse; a true duplicate of the same cgroup must.
        def oomd_kill(scope):
            return parse_kills.parse_entries([entry(
                f"Killed /user.slice/user-1001.slice/{scope} due to memory pressure for "
                "/user.slice/user-1001.slice being 62.00% > 50.00% for > 20s with reclaim activity",
                SYSLOG_IDENTIFIER="systemd-oomd")], attacker_uid=1001)
        a, b = oomd_kill("a.scope"), oomd_kill("b.scope")
        self.assertIsNone(a[0]["victim_pid"])
        self.assertEqual(a[0]["victim_class"], b[0]["victim_class"])   # same class
        self.assertEqual(len(parse_kills.dedup_records(a + b)), 2)     # distinct cgroups kept
        self.assertEqual(len(parse_kills.dedup_records(a + a)), 1)     # true duplicate merged


class TestEarliestKiller(unittest.TestCase):
    """run.sh attributes a kill to the EARLIEST matching record by kernel-monotonic time,
    not to whichever record comes first in the concatenated journal + dmesg captures."""

    DMESG_LLM = ["[  290.000100] oom-kill:constraint=CONSTRAINT_NONE,nodemask=(null),global_oom,"
                 "task_memcg=/system.slice/starving-llm.service,task=llama-server,pid=2000,uid=998",
                 "[  290.000200] " + K_KILL_LLM]
    # Journal keys are given as a dict: a double-underscore keyword would be name-mangled.
    JOURNAL_OOMD_LLM = entry(O_SWAP_LLM, **{"SYSLOG_IDENTIFIER": "systemd-oomd",
                                            "__MONOTONIC_TIMESTAMP": "320000000"})

    def test_dmesg_stamp_becomes_source_monotonic(self):
        e = parse_kills.read_dmesg_stream(iter(["[  305.123456] hello"]))[0]
        self.assertEqual(e["_SOURCE_MONOTONIC_TIMESTAMP"], 305123456)

    def test_earliest_wins_over_concatenation_order(self):
        # Concatenated journal-first, the oomd record (t=320s) comes BEFORE the dmesg kernel
        # kill (t=290s); a first-match pick would say oomd. The earliest kill was the kernel's.
        journal = parse_kills.parse_entries([self.JOURNAL_OOMD_LLM], attacker_uid=1001)
        dmesg = parse_kills.parse_entries(parse_kills.read_dmesg_stream(iter(self.DMESG_LLM)),
                                          attacker_uid=1001)
        recs = journal + dmesg
        self.assertEqual(recs[0]["killer"], "oomd")             # what first-match would pick
        self.assertEqual(parse_kills.earliest_killer(recs, "llm"), "kernel")
        self.assertEqual(parse_kills.earliest_killer(recs, "both"), "kernel")
        self.assertEqual(parse_kills.earliest_killer(recs, "attacker"), "")

    def test_killer_for_cli(self):
        import contextlib, io, tempfile
        with tempfile.TemporaryDirectory() as d:
            j, m = os.path.join(d, "j.json"), os.path.join(d, "d.txt")
            with open(j, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(self.JOURNAL_OOMD_LLM) + "\n")
            with open(m, "w", encoding="utf-8") as fh:
                fh.write("\n".join(self.DMESG_LLM) + "\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                parse_kills.main(["--input", j, "--dmesg", m, "--attacker-uid", "1001",
                                  "--killer-for", "llm"])
        self.assertEqual(out.getvalue().strip(), "kernel")


class TestKillerForAttacker(unittest.TestCase):
    """killed=attacker: the run ends when the scope empties, so the decisive kill is oomd's
    whole-cgroup kill if any, else the LATEST attacker kill — not the first child kill."""

    @staticmethod
    def kernel_child(pid, sec):
        return [f"[  {sec}.000100] oom-kill:constraint=CONSTRAINT_NONE,nodemask=(null),global_oom,"
                f"task_memcg=/user.slice/user-1001.slice/starving-attacker.scope,task=hog_many,pid={pid},uid=1001",
                f"[  {sec}.000200] Out of memory: Killed process {pid} (hog_many) total-vm:70000kB, "
                "anon-rss:65536kB, file-rss:0kB, shmem-rss:0kB, UID:1001 pgtables:200kB oom_score_adj:0"]

    def recs(self, with_oomd):
        lines = self.kernel_child(5001, 100) + self.kernel_child(5002, 110)
        recs = parse_kills.parse_entries(parse_kills.read_dmesg_stream(iter(lines)), attacker_uid=1001)
        if with_oomd:
            recs += parse_kills.parse_entries([entry(
                "Killed /user.slice/user-1001.slice/starving-attacker.scope due to memory pressure "
                "for /user.slice being 72.28% > 60.00% for > 20s with reclaim activity",
                **{"SYSLOG_IDENTIFIER": "systemd-oomd", "__MONOTONIC_TIMESTAMP": "130000000"})],
                attacker_uid=1001)
        return recs

    def test_oomd_scope_kill_beats_earlier_kernel_child_kills(self):
        recs = self.recs(with_oomd=True)
        self.assertEqual(parse_kills.earliest_killer(recs, "attacker"), "kernel")  # the old pick
        self.assertEqual(parse_kills.killer_for(recs, "attacker"), "oomd")

    def test_kernel_only_takes_latest(self):
        self.assertEqual(parse_kills.killer_for(self.recs(with_oomd=False), "attacker"), "kernel")

    def test_victims_still_earliest(self):
        recs = TestEarliestKiller.JOURNAL_OOMD_LLM
        journal = parse_kills.parse_entries([recs], attacker_uid=1001)
        dmesg = parse_kills.parse_entries(parse_kills.read_dmesg_stream(iter(TestEarliestKiller.DMESG_LLM)),
                                          attacker_uid=1001)
        self.assertEqual(parse_kills.killer_for(journal + dmesg, "llm"), "kernel")


class TestSystemdUnitVerdict(unittest.TestCase):
    """systemd's own per-unit OOM message attributes an LLM death when the kernel's
    "Killed process" line was lost (ring-buffer overrun), and tells kernel from oomd."""

    @staticmethod
    def unit_msg(text, unit, mono_s, prefixed=True):
        return entry((f"{unit}: " if prefixed else "") + text,
                     **{"SYSLOG_IDENTIFIER": "systemd", "UNIT": unit,
                        "__MONOTONIC_TIMESTAMP": str(int(mono_s * 1e6))})

    def test_kernel_unit_message_attributes_llm(self):
        recs = parse_kills.parse_entries([self.unit_msg(
            "The kernel OOM killer killed some processes in this unit.", "starving-llm.service", 812.5)],
            attacker_uid=1001)
        self.assertEqual(len(recs), 1)
        self.assertEqual((recs[0]["killer"], recs[0]["victim_class"]), ("kernel", "llm"))
        self.assertEqual(parse_kills.killer_for(recs, "llm"), "kernel")

    def test_oomd_unit_message_and_unprefixed_form(self):
        recs = parse_kills.parse_entries([self.unit_msg(
            "systemd-oomd killed 3 process(es) in this unit.", "starving-llm.service", 900, prefixed=False)],
            attacker_uid=1001)
        self.assertEqual(parse_kills.killer_for(recs, "both"), "oomd")

    def test_attacker_scope_unit_message_is_ignored(self):
        # It would otherwise look like a whole-scope (pid-less) kill to killer_for("attacker").
        recs = parse_kills.parse_entries([self.unit_msg(
            "The kernel OOM killer killed some processes in this unit.", "starving-attacker.scope", 50)],
            attacker_uid=1001)
        self.assertEqual(recs, [])

    def test_kernel_line_still_wins_when_present(self):
        # The kernel's own line (t=290 s) is earlier than systemd's report (t=291 s).
        dmesg = parse_kills.parse_entries(parse_kills.read_dmesg_stream(iter(TestEarliestKiller.DMESG_LLM)),
                                          attacker_uid=1001)
        unit = parse_kills.parse_entries([self.unit_msg(
            "The kernel OOM killer killed some processes in this unit.", "starving-llm.service", 291)],
            attacker_uid=1001)
        rec = parse_kills.decisive_record(unit + dmesg, "llm")
        self.assertEqual((rec["killer"], rec["victim_pid"]), ("kernel", 2000))

    def test_with_time_cli(self):
        import contextlib, io, tempfile
        with tempfile.TemporaryDirectory() as d:
            j = os.path.join(d, "j.json")
            with open(j, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(self.unit_msg(
                    "The kernel OOM killer killed some processes in this unit.",
                    "starving-llm.service", 812.5)) + "\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                parse_kills.main(["--input", j, "--attacker-uid", "1001", "--killer-for", "llm", "--with-time"])
        # A systemd unit message has no kernel printk stamp: its time is the journal's wall clock.
        self.assertEqual(out.getvalue().strip().split("\t"), ["kernel", "realtime", "1763200000.000"])

    def test_record_time_uses_the_records_own_clock(self):
        dmesg = parse_kills.parse_entries(parse_kills.read_dmesg_stream(iter(TestEarliestKiller.DMESG_LLM)),
                                          attacker_uid=1001)
        self.assertEqual(parse_kills.record_time(parse_kills.decisive_record(dmesg, "llm")),
                         ("kmsg", "290.000"))
        self.assertEqual(parse_kills.record_time(None), ("", ""))


if __name__ == "__main__":
    unittest.main()
