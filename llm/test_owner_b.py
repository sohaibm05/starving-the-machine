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

        # A tokens_per_sec file its writer stopped updating (mtime > 2 s old) is STALE: the
        # sample is marked tps_fresh=0 and left out of the summary, not counted as a value.
        self.assertEqual(r2["tps_fresh"], 1)
        tps_file = self.state_dir / "tokens_per_sec"
        old = time.time() - 30
        os.utime(tps_file, (old, old))
        r_stale = measure_tokens.sample(pid, self.state_dir, t0)
        self.assertEqual(r_stale["tps_fresh"], 0)
        s_mix = measure_tokens.summarize([r2, {**r_stale, "tokens_per_sec": 99.0}])
        self.assertEqual(s_mix["median_tokens_per_sec"], 7.25)   # the stale 99.0 is not counted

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
            deadline = time.monotonic() + 10.0
            while not status_file.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            # Trigger RSS_RECLAIM_DROP (1000000 -> 700000 = 30% drop >= 15%),
            # HIGH_MAJFLT_RATE (+70 faults in ~0.1s >= 20/s), and THROUGHPUT_DEGRADED (20.0 -> 8.0 = 60% drop >= 40%)
            (self.state_dir / "tokens_per_sec").write_text("8.0\n", encoding="utf-8")
            write_mock_proc(self.proc_root, self.cgroup_root, pid, rss_kb=700000, oom_score=240, majflt=80)
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                try:
                    if "RSS_RECLAIM_DROP" in status_file.read_text(encoding="utf-8"):
                        break
                except OSError:
                    pass
                time.sleep(0.05)
            # Hold the degraded state for ~6 monitor ticks (0.1 s each): the WARN alerts must
            # still be emitted once (rising edge), not once per tick.
            time.sleep(0.6)
            # Trigger LLM_PROCESS_VANISHED
            shutil.rmtree(self.proc_root / str(pid), ignore_errors=True)

        t = threading.Thread(target=stage_updates)
        t.start()
        stdout, stderr = proc.communicate(timeout=15.0)
        t.join()

        self.assertEqual(proc.returncode, 4, f"Expected exit code 4 on LLM death, stderr={stderr}")
        self.assertEqual((self.proc_root / "self/comm").read_text(encoding="utf-8").strip(), "starving-mon")
        events = [json.loads(line)["event"] for line in stdout.splitlines() if line.strip().startswith("{")]
        for expected in ("RSS_RECLAIM_DROP", "HIGH_MAJFLT_RATE", "THROUGHPUT_DEGRADED", "LLM_PROCESS_VANISHED"):
            self.assertIn(expected, events, f"Missing monitor rule event {expected} in {events}")
        for persistent in ("RSS_RECLAIM_DROP", "THROUGHPUT_DEGRADED"):
            self.assertEqual(events.count(persistent), 1, f"{persistent} should fire on its rising edge only: {events}")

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
        # The grid's H5 test pairs on tokens_per_sec / baseline_tokens_per_sec, as the real CSV
        # always records a per-row baseline.
        fieldnames.append("baseline_tokens_per_sec")
        for r in rows:
            r["baseline_tokens_per_sec"] = 18.0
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
        for h in ("H1", "H2", "H3", "H4"):
            self.assertEqual(verdicts[h]["verdict"], "SUPPORTED", f"{h} failed: {verdicts[h]}")
            self.assertFalse(verdicts[h]["falsifier_fired"])
        # H5 is now a PAIRED sign test: 3 one-directional pairs give p=0.25, so this
        # small fixture is INCONCLUSIVE (not a biased unpaired median -> SUPPORTED).
        self.assertEqual(verdicts["H5"]["verdict"], "INCONCLUSIVE")

        # H5 SUPPORTED needs enough paired cells: 6 keys all mlock-faster -> p=0.03.
        h5_rows = []
        for i in range(6):
            k = {"attack": "hog", "swap": "on", "topology": f"t{i}"}
            h5_rows.append({"manager": "kernel", "protection": "none", "killed": "no_kill", "tokens_per_sec": 6.0, "baseline_tokens_per_sec": 18.0, **k})
            h5_rows.append({"manager": "kernel", "protection": "mlock", "killed": "no_kill", "tokens_per_sec": 18.0, "baseline_tokens_per_sec": 18.0, **k})
        h5_cells = analyze_results.aggregate_cells(h5_rows)
        v5 = analyze_results.evaluate_hypotheses(h5_cells)
        self.assertEqual(v5["H5"]["verdict"], "SUPPORTED")   # no Gate 1 -> grid fallback decides

        # Phase 1: Gate 1 is the PRIMARY H5 evidence and overrides the grid. 3 vs 3 can never
        # reach p<0.05 (minimum exact two-sided Mann-Whitney p = 0.1), even with total
        # separation; 5 vs 5 can (p = 2/252).
        def g(vals):
            return [{"median_tokens_per_sec": v} for v in vals]
        v5_3 = analyze_results.evaluate_hypotheses(
            h5_cells, gate1={"mmap": g([0.67, 0.41, 0.54]), "mlock": g([14.81, 15.17, 15.16])})
        self.assertEqual(v5_3["H5"]["verdict"], "INCONCLUSIVE")
        self.assertIn("CANNOT reach p<0.05", v5_3["H5"]["summary"])
        v5_5 = analyze_results.evaluate_hypotheses(
            h5_cells, gate1={"mmap": g([0.67, 0.41, 0.54, 0.6, 0.5]), "mlock": g([14.81, 15.17, 15.16, 15.0, 14.9])})
        self.assertEqual(v5_5["H5"]["verdict"], "SUPPORTED")
        self.assertFalse(v5_5["H5"]["falsifier_fired"])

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

        # Falsifier paths under the rigorous rules (each needs an appropriate fixture;
        # a single all-attacker set no longer blanket-falsifies H2/H4/H5).
        # H1 falsifier: every manager kills the hog first (no LLM kills).
        h1f = analyze_results.aggregate_cells([
            {"manager": m, "protection": "none", "killed": "attacker", "tokens_per_sec": 18.0, "time_to_kill_s": 5}
            for m in ("kernel", "earlyoom", "oomd") for _ in range(3)
        ])
        v1 = analyze_results.evaluate_hypotheses(h1f)
        self.assertEqual(v1["H1"]["verdict"], "FALSIFIED")
        self.assertTrue(v1["H1"]["falsifier_fired"])

        # H2 falsifier: all three managers identical with NARROW CIs (needs high N).
        h2f = analyze_results.aggregate_cells([
            {"manager": m, "protection": "none", "killed": "attacker", "tokens_per_sec": 18.0}
            for m in ("kernel", "earlyoom", "oomd") for _ in range(40)
        ])
        v2 = analyze_results.evaluate_hypotheses(h2f)
        self.assertEqual(v2["H2"]["verdict"], "FALSIFIED")
        self.assertTrue(v2["H2"]["falsifier_fired"])

        # H3 falsifier: mlock moves the kill rate the SAME direction under all managers.
        h3f = analyze_results.aggregate_cells(
            [{"manager": m, "protection": "none", "killed": "no_kill", "tokens_per_sec": 18.0}
             for m in ("kernel", "earlyoom", "oomd") for _ in range(3)]
            + [{"manager": m, "protection": "mlock", "killed": "llm", "tokens_per_sec": 18.0}
               for m in ("kernel", "earlyoom", "oomd") for _ in range(3)]
        )
        v3 = analyze_results.evaluate_hypotheses(h3f)
        self.assertEqual(v3["H3"]["verdict"], "FALSIFIED")
        self.assertTrue(v3["H3"]["falsifier_fired"])

        # killed=watchdog / livelock classify as their own class, never "attacker".
        self.assertEqual(analyze_results.classify_killed({"killed": "watchdog"}), "watchdog")
        self.assertEqual(analyze_results.classify_killed({"killed": "livelock"}), "watchdog")
        # host_dos classifies as its own class (the attack took the host down; NOT a defence).
        self.assertEqual(analyze_results.classify_killed({"killed": "host_dos"}), "host_dos")

        # Review #3: a SATURATED all-zero mlock-none delta (kill rate fixed at 0/1 by
        # attack x swap, so no protection can move it) is an insensitive-design artifact ->
        # H3 INCONCLUSIVE, NOT the v1 FALSIFIED.
        h3_sat = analyze_results.aggregate_cells(
            [{"manager": m, "protection": p, "attack": "many", "swap": "off", "killed": "llm",
              "tokens_per_sec": 10.0, "pgscan_delta": 0, "llm_oom_score_before": 900}
             for m in ("kernel", "earlyoom", "oomd") for p in ("none", "mlock") for _ in range(3)]
        )
        v3s = analyze_results.evaluate_hypotheses(h3_sat)
        self.assertEqual(v3s["H3"]["verdict"], "INCONCLUSIVE")
        self.assertFalse(v3s["H3"]["falsifier_fired"])

        # Review #2/#5: host_dos cells count as "not defended", so a protection that
        # host-DoSes anywhere is not a universal defence -> H4 SUPPORTED, grounded on them.
        h4_dos = analyze_results.aggregate_cells(
            [{"manager": m, "protection": "mlock", "attack": "single", "swap": "off",
              "killed": "attacker", "tokens_per_sec": 18.0, "baseline_tokens_per_sec": 18.0}
             for m in ("kernel", "earlyoom", "oomd") for _ in range(3)]
            + [{"manager": m, "protection": "mlock", "attack": "many", "swap": "on",
                "killed": "host_dos", "tokens_per_sec": 0.0}
               for m in ("kernel", "earlyoom") for _ in range(3)]
        )
        v4d = analyze_results.evaluate_hypotheses(h4_dos)
        self.assertEqual(v4d["H4"]["verdict"], "SUPPORTED")
        self.assertFalse(v4d["H4"]["falsifier_fired"])
        dos_cell = next(c for c in h4_dos if c["attack"] == "many")
        self.assertEqual(dos_cell["host_dos_kills"], 3)

        # Issue 1: a cell whose only non-defending outcomes are WATCHDOG rows — the LLM
        # survives but the manager never contains the attack (it livelocks and the watchdog
        # has to halt it) — must appear as an H4 disqualifier, labelled by its watchdog
        # outcome, not only cells where the LLM died. (oom_score_adj under many/off.)
        h4_wd = analyze_results.aggregate_cells(
            [{"manager": m, "protection": "oom_score_adj", "attack": "many", "swap": "off",
              "topology": "na", "killed": "watchdog", "tokens_per_sec": 12.0}
             for m in ("kernel", "earlyoom", "oomd") for _ in range(5)]
        )
        wd_cell = next(c for c in h4_wd if c["attack"] == "many")
        self.assertEqual(wd_cell["watchdog_kills"], 5)
        self.assertEqual(wd_cell["llm_kills"], 0)            # the LLM survived every run
        v4w = analyze_results.evaluate_hypotheses(h4_wd)
        # oom_score_adj is disqualified BY the watchdog outcome (no LLM kill), and the
        # summary names it with the "watchdog" reason.
        self.assertIn("oom_score_adj", v4w["H4"]["summary"])
        self.assertIn("watchdog", v4w["H4"]["summary"])
        self.assertEqual(v4w["H4"]["verdict"], "SUPPORTED")  # not a universal defence

        # Item 2: "under ANY manager" and the per-manager counts must be DATA-DRIVEN, not a
        # literal string. Here ONLY kernel has a non-defending oom_score_adj many/off cell;
        # earlyoom and oomd are present but contain the attack. The summary must name kernel,
        # NOT say "under ANY manager", and must NOT print the grid_v3 counts.
        h4_one = analyze_results.aggregate_cells(
            [{"manager": "kernel", "protection": "oom_score_adj", "attack": "many", "swap": "off",
              "topology": "na", "killed": "watchdog", "time_to_kill_s": "70", "tokens_per_sec": 12.0}
             for _ in range(5)]
            + [{"manager": m, "protection": "oom_score_adj", "attack": "single", "swap": "off",
                "topology": ("both" if m == "oomd" else "na"),
                "killed": "attacker", "tokens_per_sec": 12.0}
               for m in ("earlyoom", "oomd") for _ in range(5)]
        )
        s_one = analyze_results.evaluate_hypotheses(h4_one)["H4"]["summary"]
        self.assertIn("under kernel", s_one)
        self.assertNotIn("under ANY manager", s_one)
        self.assertNotIn("10/10 watchdog", s_one)     # grid_v3 oomd literal must not leak
        self.assertNotIn("3 watchdog + 2", s_one)     # grid_v3 earlyoom literal must not leak

        # Review blocker (2cc7dab): rows marked valid=0 — e.g. unobserved/synthesized cells —
        # must be DROPPED by load_rows BEFORE aggregation, so they never enter any rate or
        # denominator. (The committed grid writes no rows for unrun cells; this guards the rule.)
        vz = self.tmp / "valid_zero.csv"
        with open(vz, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["manager", "protection", "attack", "swap", "topology", "killed", "valid", "tokens_per_sec"])
            w.writeheader()
            w.writerow({"manager": "kernel", "protection": "none", "attack": "many", "swap": "off", "topology": "na", "killed": "llm", "valid": "1", "tokens_per_sec": "10"})
            w.writerow({"manager": "kernel", "protection": "none", "attack": "many", "swap": "off", "topology": "na", "killed": "host_dos", "valid": "0", "tokens_per_sec": "0"})
        vz_cells = analyze_results.aggregate_cells(analyze_results.load_rows([vz]))
        self.assertEqual(len(vz_cells), 1)
        self.assertEqual(vz_cells[0]["n_runs"], 1)            # the valid=0 row is excluded
        self.assertEqual(vz_cells[0]["host_dos_kills"], 0)    # ...and never counted as an outcome
        self.assertEqual(vz_cells[0]["llm_kill_rate"], 1.0)

        # H4 suspect check: a swap=on no_kill whose peak is far below RAM+swap, or
        # a missing peak, is untrustworthy; a swap=on no_kill that reached RAM+swap
        # with another manager actually killing elsewhere is trustworthy.
        suspect_cell = analyze_results.aggregate_cells([
            {"manager": "kernel", "protection": "oom_score_adj", "swap": "on", "topology": "na",
             "killed": "no_kill", "attacker_peak_rss_kb": 2400000, "ram_total_kb": 3900000,
             "swap_total_kb": 2000000, "tokens_per_sec": 10.0}
        ])[0]
        self.assertTrue(suspect_cell["median_swap_kb"] == 2000000)

    def test_phase1_stats_supersede_and_killer_breakdown(self):
        # Exact two-sided Mann-Whitney U: total separation at 3 vs 3 is the most extreme of
        # C(6,3)=20 splits on each side -> 2/20; identical samples -> 1.0.
        self.assertEqual(analyze_results.mann_whitney_exact_p([1, 2, 3], [4, 5, 6]), 0.1)
        self.assertEqual(analyze_results.mann_whitney_exact_p([1, 2, 3, 4, 5], [6, 7, 8, 9, 10]), round(2 / 252, 4))
        self.assertEqual(analyze_results.mann_whitney_exact_p([1, 2, 3], [1, 2, 3]), 1.0)
        self.assertEqual(analyze_results.min_mwu_p(3, 3), 0.1)
        self.assertLess(analyze_results.min_mwu_p(5, 5), 0.05)

        # Supersede: a cell present in the re-run file replaces the same cell from the base;
        # other cells are untouched, and an all-invalid re-run cell supersedes NOTHING.
        cols = ["manager", "protection", "attack", "swap", "topology", "killed", "killer", "valid"]
        def write(name, rows):
            p = self.tmp / name
            with open(p, "w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=cols)
                w.writeheader()
                w.writerows(rows)
            return p
        def row(prot, killed, killer, valid="1"):
            return {"manager": "kernel", "protection": prot, "attack": "single", "swap": "off",
                    "topology": "na", "killed": killed, "killer": killer, "valid": valid}
        base = write("base.csv", [row("none", "attacker", "kernel")] * 4 + [row("mlock", "llm", "kernel")] * 5
                     + [row("avoid", "attacker", "kernel")] * 2)
        rerun = write("rerun.csv", [row("none", "attacker", "kernel")] * 5
                      + [row("avoid", "attacker", "kernel", valid="0")] * 5)
        rows, sup = analyze_results.apply_supersede(analyze_results.load_rows([base]), [rerun])
        by = {c["protection"]: c for c in analyze_results.aggregate_cells(rows)}
        self.assertEqual(by["none"]["n_runs"], 5)     # 4 old rows replaced by 5 new
        self.assertEqual(by["mlock"]["n_runs"], 5)    # untouched
        self.assertEqual(by["avoid"]["n_runs"], 2)    # all-invalid re-run did not delete old data
        self.assertEqual(sup, [(("kernel", "none", "single", "off", "na"), "rerun.csv", 4, 5)])
        md = analyze_results.render_markdown(analyze_results.aggregate_cells(rows), {}, sup)
        self.assertIn("Superseded cells", md)
        self.assertIn("kernel/none/single/off/na", md)

        # Killer breakdown: who actually killed, per cell and per manager arm. An oomd-arm kill
        # made by the kernel backstop is counted under `kernel`; a missing killer is `unknown`.
        cells = analyze_results.aggregate_cells(
            [{"manager": "oomd", "protection": "none", "attack": "many", "swap": "off",
              "topology": "both", "killed": "llm", "killer": "kernel"}] * 3
            + [{"manager": "oomd", "protection": "none", "attack": "many", "swap": "off",
                "topology": "both", "killed": "llm", "killer": ""}] * 2)
        self.assertEqual(cells[0]["killer_counts"]["kernel"], 3)
        self.assertEqual(cells[0]["killer_counts"]["unknown"], 2)
        self.assertEqual(cells[0]["killer_counts"]["oomd"], 0)
        ks = analyze_results.killer_summary(cells)
        self.assertEqual(ks["arms"]["oomd"]["kernel"], 3)
        self.assertEqual(ks["oomd_own"], [])
        self.assertEqual(ks["oomd_off"], {"kernel": 3, "unknown": 2})

        # Phase 4: Mode B rows (monitor in the LLM's cgroup) never merge into the Mode A cell;
        # a row without the column (grid_v3/v4) is Mode A.
        base = {"manager": "oomd", "protection": "none", "attack": "many", "swap": "on",
                "topology": "both", "killed": "attacker", "killer": "oomd"}
        mixed = analyze_results.aggregate_cells(
            [base] * 5 + [dict(base, monitor_placement="separate")]
            + [dict(base, monitor_placement="shared", killed="both")] * 2)
        by_topo = {c["topology"]: c for c in mixed}
        self.assertEqual(by_topo["both"]["n_runs"], 6)
        self.assertEqual(by_topo["both+shared"]["n_runs"], 2)
        self.assertEqual(by_topo["both+shared"]["c_both"], 2)

    def test_run_llm_security_and_gate1_model_size_verdict(self):
        # 1. Extract write_api_key and verify_port_owner from llm/run_llm.sh and test them
        run_llm_text = (REPO_ROOT / "llm/run_llm.sh").read_text(encoding="utf-8")
        py_block = run_llm_text.split("<<'PYEOF'\n", 1)[1].split("\nPYEOF", 1)[0]
        helper_src = py_block.split("state_dir, load_mode, model_kb =", 1)[0]
        ns = {}
        exec(helper_src, ns)
        write_api_key = ns["write_api_key"]
        verify_port_owner = ns["verify_port_owner"]

        key = write_api_key(self.state_dir)
        key_file = self.state_dir / "api.key"
        self.assertEqual(len(key), 64)
        self.assertEqual(key_file.read_text(encoding="utf-8").strip(), key)
        if os.name == "posix":
            self.assertEqual(key_file.stat().st_mode & 0o777, 0o600)

        # Mock /proc/net/tcp and /proc/<pid>/fd for port 18080 (0x46A0) on 127.0.0.1 (0100007F)
        port = 18080
        pid_owner = 7001
        pid_squatter = 8002
        net_dir = self.proc_root / "net"
        net_dir.mkdir(parents=True, exist_ok=True)
        (net_dir / "tcp").write_text(
            "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
            f"   0: 0100007F:{port:04X} 00000000:0000 0A 00000000:00000000 00:00000000 00000000   999        0 54321 1 0000000000000000 100 0 0 10 0\n",
            encoding="utf-8",
        )
        owner_fd = self.proc_root / str(pid_owner) / "fd"
        owner_fd.mkdir(parents=True, exist_ok=True)
        squatter_fd = self.proc_root / str(pid_squatter) / "fd"
        squatter_fd.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink("socket:[54321]", owner_fd / "3")
            os.symlink("socket:[99999]", squatter_fd / "3")
        except OSError:
            (owner_fd / "3").write_text("socket:[54321]\n", encoding="utf-8")
            (squatter_fd / "3").write_text("socket:[99999]\n", encoding="utf-8")

        self.assertTrue(verify_port_owner(pid_owner, port, self.proc_root))
        self.assertFalse(verify_port_owner(pid_squatter, port, self.proc_root))
        self.assertFalse(verify_port_owner(pid_owner, 18081, self.proc_root))

        # 2. Extract Gate 1 verdict snippet from llm/gate1_premise.sh and verify MODEL_SIZE_BYTES threshold
        # Case where initial_VmRSS_kB (1,500,000 kB, includes 500 MB KV cache) is much larger than
        # MODEL_KB (960,000 kB), and VmLck pins 100% of the 960,000 kB model weights (960,000 < 0.80 * 1,500,000)
        gate1_text = (REPO_ROOT / "llm/gate1_premise.sh").read_text(encoding="utf-8")
        verdict_py = gate1_text.split("<<'PYEOF'\n")[-1].split("\nPYEOF", 1)[0]
        mm_json = self.tmp / "summary_mmap.json"
        ml_json = self.tmp / "summary_mlock.json"
        verdict_md = self.tmp / "gate1_verdict.md"
        mm_json.write_text(json.dumps({
            "repeats": 3, "survived": True, "median_tokens_per_sec": 7.0, "min_tokens_per_sec": 0.0,
            "initial_VmRSS_kB": 1500000, "VmRSS_shrink_kB": 600000, "RssFile_shrink_kB": 600000,
            "max_VmLck_kB": 0, "oom_score_drop": 180, "cgroup_pgscan_delta": 25000,
        }), encoding="utf-8")
        ml_json.write_text(json.dumps({
            "repeats": 3, "survived": True, "median_tokens_per_sec": 18.0, "min_tokens_per_sec": 16.5,
            "initial_VmRSS_kB": 1500000, "VmRSS_shrink_kB": 0, "RssFile_shrink_kB": 0,
            "max_VmLck_kB": 960000, "oom_score_drop": 0, "cgroup_pgscan_delta": 100,
        }), encoding="utf-8")
        old_argv = sys.argv
        try:
            sys.argv = ["gate1_verdict", str(mm_json), str(ml_json), str(verdict_md), "960000"]
            exec(verdict_py, {"__name__": "__main__"})
        finally:
            sys.argv = old_argv
        verdict_content = verdict_md.read_text(encoding="utf-8")
        self.assertIn("**`mlock` pins weights (`VmLck` verified):** `PASS`", verdict_content)


if __name__ == "__main__":
    unittest.main(verbosity=2)
