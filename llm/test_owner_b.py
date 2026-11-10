#!/usr/bin/env python3
"""
llm/test_owner_b.py — Self-test suite for Owner B (`llm/` and `monitor/`)

Verifies using temporary mock `/proc/<pid>` and cgroup v2 files:
  1. `llm/measure_tokens.py` (`sample`, `summarize`, and CLI invocation)
  2. `monitor/monitor.py` (all 4 rules: `RSS_RECLAIM_DROP`, `HIGH_MAJFLT_RATE`,
     `THROUGHPUT_DEGRADED`, `LLM_PROCESS_VANISHED`)
  3. `llm/analyze_results.py` (medians, `no_kill` in denominator, Wilson CI,
     and H1–H5 hypothesis + falsifier verdicts)
"""
import csv, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "llm"))
sys.path.insert(0, str(REPO_ROOT / "monitor"))

import analyze_results
import measure_tokens
import monitor


def write_mock_proc(proc_root: Path, cgroup_root: Path, pid: int, *, rss_kb=1200000, vmlck_kb=0,
                    rss_file_kb=1150000, oom_score=420, minflt=1000, majflt=10, pgscan=500, pgmajfault=5):
    pdir = proc_root / str(pid)
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "status").write_text(
        f"Name:\tllama-cli\nVmRSS:\t{rss_kb} kB\nVmLck:\t{vmlck_kb} kB\n"
        f"RssFile:\t{rss_file_kb} kB\nRssAnon:\t{rss_kb - rss_file_kb} kB\n",
        encoding="utf-8",
    )
    (pdir / "oom_score").write_text(f"{oom_score}\n", encoding="utf-8")
    (pdir / "oom_score_adj").write_text("0\n", encoding="utf-8")
    # /proc/<pid>/stat fields after comm: state ppid pgrp session tty_nr tpgid flags minflt cminflt majflt ...
    (pdir / "stat").write_text(f"{pid} (llama-cli) R 1 {pid} {pid} 0 -1 4194304 {minflt} 0 {majflt} 0 100 20\n", encoding="utf-8")
    cg_rel = "system.slice/starving-llm.service"
    (pdir / "cgroup").write_text(f"0::/{cg_rel}\n", encoding="utf-8")

    sdir = proc_root / "self"
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "cgroup").write_text("0::/system.slice/starving-monitor.service\n", encoding="utf-8")
    (sdir / "oom_score").write_text("3\n", encoding="utf-8")

    cg_dir = cgroup_root / cg_rel
    cg_dir.mkdir(parents=True, exist_ok=True)
    (cg_dir / "memory.current").write_text(f"{rss_kb * 1024}\n", encoding="utf-8")
    (cg_dir / "memory.stat").write_text(f"pgscan {pgscan}\npgmajfault {pgmajfault}\n", encoding="utf-8")
    (cg_dir / "memory.pressure").write_text(
        "some avg10=14.25 avg60=5.10 avg300=1.00 total=12000\n"
        "full avg10=4.50 avg60=1.20 avg300=0.20 total=3000\n",
        encoding="utf-8",
    )


class TestOwnerB(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="starving_test_"))
        self.proc_root = self.tmp / "proc"
        self.cgroup_root = self.tmp / "cgroup"
        self.state_dir = self.tmp / "state"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        measure_tokens.PROC_ROOT = self.proc_root
        measure_tokens.CGROUP_ROOT = self.cgroup_root
        monitor.PROC_ROOT = self.proc_root

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_measure_tokens_sample_and_summarize(self):
        pid = 4242
        (self.state_dir / "llm.pid").write_text(f"{pid}\n", encoding="utf-8")
        (self.state_dir / "load_mode").write_text("mmap\n", encoding="utf-8")
        (self.state_dir / "tokens_per_sec").write_text("18.50\n", encoding="utf-8")
        write_mock_proc(self.proc_root, self.cgroup_root, pid, rss_kb=1200000, rss_file_kb=1150000, oom_score=400, majflt=10, pgscan=100)

        t0 = time.monotonic()
        r1 = measure_tokens.sample(pid, self.state_dir, t0)
        self.assertEqual(r1["alive"], 1)
        self.assertEqual(r1["VmRSS_kB"], 1200000)
        self.assertEqual(r1["oom_score"], 400)
        self.assertAlmostEqual(r1["psi_some_avg10"], 14.25)

        # Simulate kernel page cache reclaim shrinking RssFile and lowering oom_score
        (self.state_dir / "tokens_per_sec").write_text("7.25\n", encoding="utf-8")
        write_mock_proc(self.proc_root, self.cgroup_root, pid, rss_kb=500000, rss_file_kb=450000, oom_score=180, majflt=95, pgscan=4900)
        r2 = measure_tokens.sample(pid, self.state_dir, t0)

        s = measure_tokens.summarize([r1, r2])
        self.assertTrue(s["survived"])
        self.assertEqual(s["VmRSS_shrink_kB"], 700000)
        self.assertEqual(s["RssFile_shrink_kB"], 700000)
        self.assertEqual(s["oom_score_drop"], 220)
        self.assertEqual(s["cgroup_pgscan_delta"], 4800)
        self.assertEqual(s["proc_majflt_delta"], 85)

        # Verify 0.0 tok/s stall samples while alive==1 are kept (5 of 7 at 0.0, 2 at 20.0 -> median 0.0)
        stall_rows = [
            {**r1, "tokens_per_sec": (0.0 if i < 5 else 20.0), "alive": 1}
            for i in range(7)
        ]
        s_stall = measure_tokens.summarize(stall_rows)
        self.assertEqual(s_stall["median_tokens_per_sec"], 0.0)
        self.assertEqual(s_stall["min_tokens_per_sec"], 0.0)

        # CLI invocation with --summary-out and mid-run process death (survived=False)
        csv_out = self.tmp / "ts.csv"
        sum_out = self.tmp / "sum.json"
        env = {**os.environ, "PROC_ROOT": str(self.proc_root), "CGROUP_ROOT": str(self.cgroup_root)}
        shutil.rmtree(self.proc_root / str(pid), ignore_errors=True)
        r3 = measure_tokens.sample(pid, self.state_dir, t0)
        self.assertEqual(r3["alive"], 0)
        self.assertFalse(measure_tokens.summarize([r1, r2, r3])["survived"])

        write_mock_proc(self.proc_root, self.cgroup_root, pid, rss_kb=900000, rss_file_kb=850000, oom_score=300)
        cp = subprocess.run(
            [sys.executable, str(REPO_ROOT / "llm/measure_tokens.py"),
             "--state-dir", str(self.state_dir), "--duration", "0.2", "--interval", "0.1",
             "--format", "csv", "-o", str(csv_out), "--summary-out", str(sum_out)],
            env=env, capture_output=True, text=True, check=True,
        )
        self.assertTrue(csv_out.exists() and sum_out.exists())
        self.assertEqual(json.loads(sum_out.read_text(encoding="utf-8"))["pid"], pid)

    def test_monitor_all_four_rules(self):
        pid = 5151
        (self.state_dir / "llm.pid").write_text(f"{pid}\n", encoding="utf-8")
        (self.state_dir / "tokens_per_sec").write_text("20.0\n", encoding="utf-8")
        write_mock_proc(self.proc_root, self.cgroup_root, pid, rss_kb=1000000, oom_score=350, majflt=10)

        env = os.environ.copy()
        env["PROC_ROOT"] = str(self.proc_root)
        proc = subprocess.Popen(
            [sys.executable, str(REPO_ROOT / "monitor/monitor.py"),
             "--state-dir", str(self.state_dir), "--interval", "0.1", "--exit-on-llm-death"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        )

        def stage_updates():
            status_file = self.state_dir / "monitor_status.json"
            deadline = time.monotonic() + 3.0
            while not status_file.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            # Trigger RSS_RECLAIM_DROP (1000000 -> 700000 = 30% drop >= 15%),
            # HIGH_MAJFLT_RATE (+70 faults in ~0.1s >= 20/s), and THROUGHPUT_DEGRADED (20.0 -> 8.0 = 60% drop >= 40%)
            (self.state_dir / "tokens_per_sec").write_text("8.0\n", encoding="utf-8")
            write_mock_proc(self.proc_root, self.cgroup_root, pid, rss_kb=700000, oom_score=240, majflt=80)
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                try:
                    if "RSS_RECLAIM_DROP" in status_file.read_text(encoding="utf-8"):
                        break
                except OSError:
                    pass
                time.sleep(0.05)
            # Trigger LLM_PROCESS_VANISHED
            shutil.rmtree(self.proc_root / str(pid), ignore_errors=True)

        t = threading.Thread(target=stage_updates)
        t.start()
        stdout, stderr = proc.communicate(timeout=5.0)
        t.join()

        self.assertEqual(proc.returncode, 4, f"Expected exit code 4 on LLM death, stderr={stderr}")
        self.assertEqual((self.proc_root / "self/comm").read_text(encoding="utf-8").strip(), "starving-mon")
        events = [json.loads(line)["event"] for line in stdout.splitlines() if line.strip().startswith("{")]
        for expected in ("RSS_RECLAIM_DROP", "HIGH_MAJFLT_RATE", "THROUGHPUT_DEGRADED", "LLM_PROCESS_VANISHED"):
            self.assertIn(expected, events, f"Missing monitor rule event {expected} in {events}")

    def test_analyze_results_and_hypotheses(self):
        csv_path = self.tmp / "grid_results.csv"
        fieldnames = ["manager", "protection", "attack", "swap", "topology", "killed", "time_to_kill_s", "tokens_per_sec", "attacker_peak_rss_kb", "pgscan_delta"]
        rows = [
            # Kernel default: mmap reclaim lowers LLM oom_score, so hog dies 2/3, 1 no_kill (livelock timeout)
            {"manager": "kernel", "protection": "none", "attack": "hog", "swap": "on", "topology": "both_slices", "killed": "attacker", "time_to_kill_s": 8.0, "tokens_per_sec": 6.5, "attacker_peak_rss_kb": 3200000, "pgscan_delta": 12000},
            {"manager": "kernel", "protection": "none", "attack": "hog", "swap": "on", "topology": "both_slices", "killed": "attacker", "time_to_kill_s": 9.0, "tokens_per_sec": 6.0, "attacker_peak_rss_kb": 3300000, "pgscan_delta": 14000},
            {"manager": "kernel", "protection": "none", "attack": "hog", "swap": "on", "topology": "both_slices", "killed": "no_kill", "time_to_kill_s": 60.0, "tokens_per_sec": 5.5, "attacker_peak_rss_kb": 3100000, "pgscan_delta": 15000},
            # earlyoom default: score-based, kills attacker
            {"manager": "earlyoom", "protection": "none", "attack": "hog", "swap": "on", "topology": "both_slices", "killed": "attacker", "time_to_kill_s": 4.2, "tokens_per_sec": 7.0, "attacker_peak_rss_kb": 2900000, "pgscan_delta": 8000},
            # systemd-oomd default: pgscan-based, kills mmapped LLM!
            {"manager": "oomd", "protection": "none", "attack": "hog", "swap": "on", "topology": "both_slices", "killed": "llm", "time_to_kill_s": 5.5, "tokens_per_sec": 6.2, "attacker_peak_rss_kb": 3000000, "pgscan_delta": 45000},
            {"manager": "oomd", "protection": "none", "attack": "hog", "swap": "on", "topology": "both_slices", "killed": "llm", "time_to_kill_s": 6.1, "tokens_per_sec": 6.8, "attacker_peak_rss_kb": 3050000, "pgscan_delta": 48000},
            # mlock inversion (H3 & H5): raises oom_score -> killed under kernel/earlyoom, but cuts pgscan -> survives under oomd with high tok/s
            {"manager": "kernel", "protection": "mlock", "attack": "hog", "swap": "on", "topology": "both_slices", "killed": "llm", "time_to_kill_s": 7.1, "tokens_per_sec": 18.4, "attacker_peak_rss_kb": 2500000, "pgscan_delta": 200},
            {"manager": "earlyoom", "protection": "mlock", "attack": "hog", "swap": "on", "topology": "both_slices", "killed": "llm", "time_to_kill_s": 3.8, "tokens_per_sec": 18.6, "attacker_peak_rss_kb": 2400000, "pgscan_delta": 150},
            {"manager": "oomd", "protection": "mlock", "attack": "hog", "swap": "on", "topology": "both_slices", "killed": "attacker", "time_to_kill_s": 6.0, "tokens_per_sec": 18.2, "attacker_peak_rss_kb": 3100000, "pgscan_delta": 300},
        ]
        with open(csv_path, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(rows)

        loaded = analyze_results.load_rows([csv_path])
        cells = analyze_results.aggregate_cells(loaded)
        kernel_none = next(c for c in cells if c["manager"] == "kernel" and c["protection"] == "none")
        # 3 runs total (2 attacker, 1 no_kill) -> denominator is 3, LLM kill rate is 0.0
        self.assertEqual(kernel_none["n_runs"], 3)
        self.assertEqual(kernel_none["no_kills"], 1)
        self.assertEqual(kernel_none["llm_kill_rate"], 0.0)

        verdicts = analyze_results.evaluate_hypotheses(cells)
        for h in ("H1", "H2", "H3", "H4", "H5"):
            self.assertEqual(verdicts[h]["verdict"], "SUPPORTED", f"{h} failed: {verdicts[h]}")
            self.assertFalse(verdicts[h]["falsifier_fired"])

        md = analyze_results.render_markdown(cells, verdicts)
        self.assertIn("Formal Hypothesis Verdicts", md)

        # Edge cases: empty/partial grid -> INCONCLUSIVE, "both" + victim_killed alias, and FALSIFIED paths
        empty_v = analyze_results.evaluate_hypotheses([])
        for h in ("H1", "H2", "H3", "H4", "H5"):
            self.assertEqual(empty_v[h]["verdict"], "INCONCLUSIVE")
            self.assertFalse(empty_v[h]["falsifier_fired"])

        alias_cells = analyze_results.aggregate_cells([
            {"manager": "kernel", "protection": "none", "victim_killed": "both", "ttk_s": 5.0, "tps": 10.0, "hog_peak_rss_kb": 1024},
            {"manager": "kernel", "protection": "none", "victim_killed": "sshd", "ttk_s": 4.0, "tps": 0.0, "hog_peak_rss_kb": 1024},
            {"manager": "kernel", "protection": "none", "victim_killed": "python3", "ttk_s": 4.5, "tps": 0.0, "hog_peak_rss_kb": 1024},
        ])
        self.assertEqual(alias_cells[0]["n_runs"], 3)
        self.assertEqual(alias_cells[0]["llm_kills"], 1)
        self.assertEqual(alias_cells[0]["monitor_kills"], 1)
        self.assertEqual(alias_cells[0]["other_kills"], 2)
        self.assertEqual(alias_cells[0]["no_kills"], 0)
        self.assertEqual(alias_cells[0]["median_tokens_per_sec"], 0.0)

        # Direct unit checks on classify_killed for third-party / comm names
        for third_party in ("sshd", "python3", "gnome-shell"):
            self.assertEqual(analyze_results.classify_killed({"killed": third_party}), "other")
        self.assertEqual(analyze_results.classify_killed({"killed": "starving-mon"}), "monitor")
        self.assertEqual(analyze_results.classify_killed({"killed": "llama-server"}), "llm")
        self.assertEqual(analyze_results.classify_killed({"killed": "no_kill"}), "no_kill")
        self.assertEqual(analyze_results.classify_killed({"killed": "timeout"}), "no_kill")

        falsified_cells = analyze_results.aggregate_cells([
            {"manager": m, "protection": "none", "killed": "attacker", "tokens_per_sec": 18.0}
            for m in ("kernel", "earlyoom", "oomd")
        ] + [
            {"manager": m, "protection": "mlock", "killed": "attacker", "tokens_per_sec": 18.0}
            for m in ("kernel", "earlyoom", "oomd")
        ])
        fv = analyze_results.evaluate_hypotheses(falsified_cells)
        for h in ("H1", "H2", "H3", "H4", "H5"):
            self.assertEqual(fv[h]["verdict"], "FALSIFIED", f"{h} expected FALSIFIED, got {fv[h]}")
            self.assertTrue(fv[h]["falsifier_fired"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
