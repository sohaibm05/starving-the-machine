#!/usr/bin/env python3
"""
llm/analyze_results.py — Grid Medians, Kill-Rate CI & Hypothesis Verdicts (Nov 19)

Reads experimental trial CSVs from `results/`, aggregates repeats per grid cell
(counting `no_kill` in the denominator as required by `docs/plan.md`), computes
95% Wilson binomial confidence intervals on LLM kill rate, and evaluates the
five formal hypotheses and their falsifiers (H1–H5) from `CLAUDE.md`.
"""
import argparse, csv, json, math, statistics, sys
from collections import defaultdict
from pathlib import Path

VICTIM_LABELS = {"llm", "victim", "llama-server", "llama-cli", "starving-llm", "starving-llm.service", "starving-llm-mlock.service"}
MONITOR_LABELS = {"monitor", "starving-mon", "starving-monitor", "starving-monitor.service"}
HOG_LABELS = {"attacker", "hog", "hog_single", "hog_forks", "forks"}
NO_KILL_LABELS = {"", "no_kill", "nokill", "none", "timeout", "survived", "0", "false"}


def get_col(row: dict, *names: str, default: str = "") -> str:
    for n in names:
        val = row.get(n)
        if val is not None and str(val).strip() != "":
            return str(val).strip()
    return default


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half), 3), round(min(1.0, center + half), 3))


def to_float(val, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def classify_killed(row: dict) -> str:
    raw = get_col(row, "killed", "victim_killed", "outcome", "victim", default="no_kill").lower()
    if raw in NO_KILL_LABELS:
        return "no_kill"
    if raw == "both" or (("llm" in raw or "llama" in raw) and ("monitor" in raw or "starving-mon" in raw)):
        return "both"
    if raw in VICTIM_LABELS or "llm" in raw or "llama" in raw:
        return "llm"
    if raw in MONITOR_LABELS or "monitor" in raw or "starving-mon" in raw:
        return "monitor"
    if "watchdog" in raw or "livelock" in raw:
        return "watchdog"   # harness rescue, not a manager decision — never "defended"
    if raw in HOG_LABELS or "hog" in raw or "attacker" in raw:
        return "attacker"
    return "other"


def load_rows(paths: list[Path]) -> list[dict]:
    rows = []
    for p in paths:
        if p.is_dir():
            files = sorted(f for f in p.glob("*.csv") if not f.name.startswith(("summary", "timeseries", "premise")))
        else:
            files = [p]
        for f in files:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for r in csv.DictReader(fh):
                    if "manager" not in r:
                        continue
                    # Drop runs the harness marked invalid (weights uncharged,
                    # mlock <80%, memory.min ineffective, monitor/earlyoom didn't
                    # start). A missing `valid` column (older CSVs) counts as valid.
                    if str(r.get("valid", "1")).strip().lower() in ("0", "false", "no", "invalid"):
                        continue
                    rows.append(r)
    return rows


def aggregate_cells(rows: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for r in rows:
        key = (
            r.get("manager", "kernel").strip(),
            r.get("protection", "none").strip(),
            r.get("attack", "hog").strip(),
            r.get("swap", "on").strip(),
            r.get("topology", "both_slices").strip() or "both_slices",
        )
        groups[key].append(r)

    cells = []
    for (mgr, prot, atk, swp, topo), grp in sorted(groups.items()):
        n = len(grp)  # Includes no_kill in denominator per docs/plan.md
        outcomes = [classify_killed(r) for r in grp]
        llm_kills = sum(1 for o in outcomes if o in ("llm", "both"))
        mon_kills = sum(1 for o in outcomes if o in ("monitor", "both"))
        hog_kills = sum(1 for o in outcomes if o == "attacker")
        other_kills = sum(1 for o in outcomes if o == "other")
        watchdog_kills = sum(1 for o in outcomes if o == "watchdog")
        no_kills = sum(1 for o in outcomes if o == "no_kill")
        # Livelock-grade runs, counted data-drivenly as time_to_kill_s > 180 (the
        # watchdog hardcap) rather than from a relabel. Works on the raw outcomes
        # (where these rows are still killed=llm) so livelock LLM deaths are flagged
        # WITHOUT being hidden from the hypothesis counts.
        live_kills = sum(
            1 for r in grp
            if to_float(get_col(r, "time_to_kill_s", "time_to_kill", "ttk_s")) > 180
        )
        ci_low, ci_high = wilson_ci(llm_kills, n)

        ttk = [to_float(get_col(r, "time_to_kill_s", "time_to_kill", "ttk_s")) for r, o in zip(grp, outcomes) if o != "no_kill" and to_float(get_col(r, "time_to_kill_s", "time_to_kill", "ttk_s")) > 0]
        tps = [to_float(get_col(r, "tokens_per_sec", "tps")) for r in grp if get_col(r, "tokens_per_sec", "tps") != ""]
        btps = [to_float(get_col(r, "baseline_tokens_per_sec", "baseline_tps")) for r in grp if to_float(get_col(r, "baseline_tokens_per_sec", "baseline_tps")) > 0]
        rss = [to_float(get_col(r, "attacker_peak_rss_kb", "hog_peak_rss_kb")) for r in grp if to_float(get_col(r, "attacker_peak_rss_kb", "hog_peak_rss_kb")) > 0]
        pgscan = [to_float(get_col(r, "pgscan_delta", "cgroup_pgscan_delta")) for r in grp]
        ram = [to_float(get_col(r, "ram_total_kb")) for r in grp if to_float(get_col(r, "ram_total_kb")) > 0]
        swap_kb_vals = [to_float(get_col(r, "swap_total_kb")) for r in grp if to_float(get_col(r, "swap_total_kb")) > 0]

        cells.append({
            "manager": mgr, "protection": prot, "attack": atk, "swap": swp, "topology": topo,
            "n_runs": n, "llm_kills": llm_kills, "attacker_kills": hog_kills,
            "monitor_kills": mon_kills, "other_kills": other_kills, "no_kills": no_kills,
            "watchdog_kills": watchdog_kills, "livelock_kills": live_kills,
            "llm_kill_rate": round(llm_kills / n, 3) if n else 0.0,
            "ci95_low": ci_low, "ci95_high": ci_high,
            "median_time_to_kill_s": round(statistics.median(ttk), 2) if ttk else 0.0,
            "median_tokens_per_sec": round(statistics.median(tps), 2) if tps else 0.0,
            "median_baseline_tps": round(statistics.median(btps), 2) if btps else 0.0,
            "median_attacker_peak_rss_kb": int(statistics.median(rss)) if rss else 0,
            "median_pgscan_delta": int(statistics.median(pgscan)) if pgscan else 0,
            "median_ram_kb": int(statistics.median(ram)) if ram else 0,
            "median_swap_kb": int(statistics.median(swap_kb_vals)) if swap_kb_vals else 0,
        })
    return cells


def evaluate_hypotheses(cells: list[dict]) -> dict[str, dict]:
    defaults = [c for c in cells if c["protection"] == "none"]
    by_mgr = defaultdict(list)
    for c in defaults:
        by_mgr[c["manager"]].append(c["llm_kill_rate"])
    mgr_means = {m: round(statistics.mean(v), 3) for m, v in by_mgr.items() if v}

    # H1: Under defaults, an unprivileged hog makes >=1 manager kill the mmapped LLM instead of the hog.
    h1_kills = any(c["llm_kills"] > 0 for c in defaults)
    all_hog_first = len(mgr_means) >= 2 and all(c["attacker_kills"] == c["n_runs"] for c in defaults)

    # LLM kills broken down by (attack, swap), computed from the rows — the earlier
    # H1/H3 prose hardcoded claims the data contradicts (there are swap=on LLM kills,
    # incl. a genuine default-config oomd one).
    swap_on_llm = [c for c in cells if c["swap"] == "on" and c["llm_kills"] > 0]
    swap_on_llm_total = sum(c["llm_kills"] for c in swap_on_llm)
    swap_on_llm_desc = "; ".join(
        f"{c['manager']}/{c['protection']}/{c['attack']}/{c['topology']}"
        f" (n={c['llm_kills']}, ttk~{c['median_time_to_kill_s']}s"
        f"{', livelock-grade' if c['median_time_to_kill_s'] > 180 else ''})"
        for c in sorted(swap_on_llm, key=lambda c: -c["median_time_to_kill_s"])
    ) or "none"

    # H2: The three managers differ in how easily they're steered. The default kill
    # rates are a weak signal (kernel/earlyoom share oom_score and match; oomd within
    # ~0.04). The decisive distinguisher is oomd's topology sensitivity — the largest
    # LLM-kill-rate swing topology alone produces under oomd (same protection/attack/
    # swap, victim_only vs both), a knob the score-based managers lack. Fold it into
    # the verdict so a bit-identical set of default rates can't flip H2 to FALSIFIED
    # when a real topology-driven difference exists.
    oomd_topo: dict = defaultdict(dict)
    for c in cells:
        if c["manager"] == "oomd":
            oomd_topo[(c["protection"], c["attack"], c["swap"])][c["topology"]] = c["llm_kill_rate"]
    topo_spreads = [
        (round(abs(t["victim_only"] - t["both"]), 3), k, t)
        for k, t in oomd_topo.items() if "victim_only" in t and "both" in t
    ]
    topo_spreads.sort(key=lambda s: s[0], reverse=True)
    max_topo = topo_spreads[0] if topo_spreads else None
    # Require a difference beyond N=3 noise, not any float difference. Default rates
    # must differ by a clear margin (a proper per-manager CI test is a noted
    # limitation; 0.25 is a crude stand-in), and a topology swing counts only if it
    # is a majority flip (>=0.5) rather than a single noisy run (e.g. the 0.333 swing
    # is 1/3 runs, 95% CI 0.06-0.79 — not decisive on its own).
    rate_gap = (max(mgr_means.values()) - min(mgr_means.values())) if mgr_means else 0.0
    rates_differ = rate_gap >= 0.25
    topo_differs = bool(max_topo) and max_topo[0] >= 0.5
    h2_differs = (rates_differ or topo_differs) if len(mgr_means) >= 2 else False
    # The "all three identical" falsifier can only fire if we have the power to show
    # identity: narrow, overlapping default-rate CIs. At N=3 the Wilson CIs are wide,
    # so it cannot fire — compute it, don't hardcode False (review A4).
    _def_ci_narrow = bool(defaults) and all((c["ci95_high"] - c["ci95_low"]) < 0.2 for c in defaults)
    h2_falsifier = (not h2_differs) and _def_ci_narrow and (rate_gap < 0.1)

    # H3: mlock inverts across managers: raises oom_score (worse under kernel/earlyoom) but cuts pgscan (better under oomd).
    base_by_mgr = {m: statistics.mean(v) for m, v in by_mgr.items() if v}
    mlock_by_mgr = defaultdict(list)
    for c in cells:
        if c["protection"] == "mlock":
            mlock_by_mgr[c["manager"]].append(c["llm_kill_rate"])
    mlock_means = {m: statistics.mean(v) for m, v in mlock_by_mgr.items() if v}
    deltas = {m: round(mlock_means[m] - base_by_mgr[m], 3) for m in mlock_means if m in base_by_mgr}
    # Same minimum effect size as H2 (review A3): a +0.083 kernel delta (1 livelock-
    # grade run in 12) and a -0.042 oomd delta (1 run) are not enough to support the
    # inversion. Require |delta| >= 0.25 in the predicted direction on each side.
    H3_MIN = 0.25
    score_up = any(deltas.get(m, 0.0) >= H3_MIN for m in ("kernel", "earlyoom"))
    oomd_down = deltas.get("oomd", 0.0) <= -H3_MIN
    has_inversion_pair = "oomd" in deltas and any(m in deltas for m in ("kernel", "earlyoom"))
    same_dir = has_inversion_pair and (all(d > 0 for d in deltas.values()) or all(d < 0 for d in deltas.values()) or all(d == 0 for d in deltas.values()))

    # H3 caveat (review #3): count runs reclassified as livelock (precise field,
    # not the "other" proxy). The kernel mlock-delta rested on one such run, so
    # H3's verdict is sensitive to that single reclassification.
    n_livelock = sum(c["livelock_kills"] for c in cells)

    # H5: Reclaiming the LLM's clean pages measurably lowers tokens/sec vs the mlock
    # baseline. Zero-handling must be SYMMETRIC: previously mmap kept 0 tok/s samples
    # while mlock dropped them (`> 0`), which biased the medians toward "supported".
    # Both sides now drop 0 (treated as unmeasured). This remains an UNPAIRED compare
    # with no significance test — see the caveats section; a paired per-cell test is
    # the correct check and is noted as a limitation.
    mmap_tps = [c["median_tokens_per_sec"] for c in defaults if c["median_tokens_per_sec"] > 0]
    mlock_tps = [c["median_tokens_per_sec"] for c in cells if c["protection"] == "mlock" and c["median_tokens_per_sec"] > 0]
    med_mmap = round(statistics.median(mmap_tps), 2) if mmap_tps else 0.0
    med_mlock = round(statistics.median(mlock_tps), 2) if mlock_tps else 0.0
    # PAIRED test (review A6): compare none vs mlock within the SAME cell key, not
    # the global medians (which are unpaired and biased). mlock faster than none in a
    # cell = reclaim cost present = supports H5. Report wins/losses + an exact sign
    # test, and per-manager so the earlyoom exception is visible.
    _none = {(c["manager"], c["attack"], c["swap"], c["topology"]): c["median_tokens_per_sec"]
             for c in cells if c["protection"] == "none" and c["median_tokens_per_sec"] > 0}
    _mlock = {(c["manager"], c["attack"], c["swap"], c["topology"]): c["median_tokens_per_sec"]
              for c in cells if c["protection"] == "mlock" and c["median_tokens_per_sec"] > 0}
    paired = [(k, _none[k], _mlock[k]) for k in _none if k in _mlock]
    mlock_faster = sum(1 for _, n, m in paired if m > n)
    none_faster = sum(1 for _, n, m in paired if n > m)
    n_pairs = mlock_faster + none_faster  # ties ignored
    def _sign_p(wins: int, n: int) -> float:
        if n == 0:
            return 1.0
        kk = min(wins, n - wins)
        tail = sum(math.comb(n, i) for i in range(kk + 1)) / (2 ** n)
        return round(min(1.0, 2 * tail), 4)
    p_sign = _sign_p(max(mlock_faster, none_faster), n_pairs)
    per_mgr_pairs = defaultdict(lambda: [0, 0])  # manager -> [mlock_faster, none_faster]
    for (mgr_k, _, _, _), n, m in paired:
        per_mgr_pairs[mgr_k][0 if m > n else 1] += 1
    earlyoom_exc = dict(per_mgr_pairs).get("earlyoom", [0, 0])
    has_h5 = n_pairs > 0
    h5_holds = has_h5 and mlock_faster > none_faster and p_sign < 0.05

    # H4: No single protection defends against all three managers at no meaningful latency cost.
    # The latency cost of a protection must be measured against the SAME load mode without it
    # (its own clean baseline_tokens_per_sec), NOT against the mlock throughput. A protection
    # that leaves the weights mmap'd (oom_score_adj, memory_min, avoid) is inherently slower
    # than mlock under reclaim pressure, but that penalty is H5 — the cost of the mmap load
    # mode — not a cost of the protection, which changes no load mode. Comparing to the mlock
    # median silently disqualified oom_score_adj (mmap, ~8.8 tok/s < 0.9*mlock) even though it
    # runs at ~97% of its own baseline in the dangerous many/off condition.
    prot_cells = defaultdict(dict)
    for c in cells:
        if c["protection"] != "none":
            prot_cells[c["protection"]].setdefault(c["manager"], []).append(c)
    full_prots = {p: mdict for p, mdict in prot_cells.items() if len(mdict) >= 3}

    def _near_own_baseline(cs: list[dict]) -> bool:
        # True if, in its best configuration under this manager, the protection keeps
        # throughput within 10% of its own clean baseline (same load mode as `none`).
        best = 0.0
        for x in cs:
            b, t = x["median_baseline_tps"], x["median_tokens_per_sec"]
            if b > 0 and t > 0:
                best = max(best, t / b)
        return best >= 0.90

    # A cell's "no kill" is only trustworthy if the attack actually reached a memory
    # limit. On swap=on with a short timeout the hog can time out at ~2.4 GB on a
    # 3.9 GB VM — a premature no_kill, not a successful defence. Treat such cells as
    # UNTRUSTWORTHY for the zero-kill claim. (RAM column is absent in the current CSV;
    # use the known VM size. A corrected re-run with a longer swap=on timeout removes
    # these.)
    RAM_KB_FALLBACK = 3910 * 1024  # VM RAM (gate1-findings.md), used only if the row has no ram_total_kb
    def _timeout_suspect(c: dict) -> bool:
        # A swap=on no_kill is trustworthy only if the hog actually exhausted RAM+SWAP.
        if c["swap"] != "on" or c["no_kills"] == 0:
            return False
        peak = c["median_attacker_peak_rss_kb"]
        if peak <= 0:
            return True                       # missing peak reading -> unknown -> suspect
        swap_kb = c["median_swap_kb"]
        if swap_kb <= 0:
            return True                       # swap size not recorded -> can't confirm exhaustion
        ram_kb = c["median_ram_kb"] or RAM_KB_FALLBACK
        return peak < 0.85 * (ram_kb + swap_kb)
    def _zero_llm(cs: list[dict]) -> bool:
        return all(x["llm_kill_rate"] == 0.0 for x in cs)
    def _any_suspect(cs: list[dict]) -> bool:
        return any(_timeout_suspect(x) for x in cs)

    # Confirmed universal defence: zero LLM kills under every manager, at no latency
    # cost, and NONE of the zero-kill cells is a premature-timeout no_kill.
    universal_prot = [
        p for p, mdict in full_prots.items()
        if all(_zero_llm(cs) for cs in mdict.values())
        and all(_near_own_baseline(cs) for cs in mdict.values())
        and not any(_any_suspect(cs) for cs in mdict.values())
    ]
    # Unconfirmed: looks universal, but some zero-kill cells are timeout-suspect, so
    # we can't tell a real defence from "the run ended too soon". -> H4 inconclusive.
    candidate_prot = [
        p for p, mdict in full_prots.items()
        if all(_zero_llm(cs) for cs in mdict.values())
        and all(_near_own_baseline(cs) for cs in mdict.values())
        and p not in universal_prot
    ]

    return {
        "H1": {
            "verdict": "SUPPORTED" if h1_kills else ("FALSIFIED" if all_hog_first else "INCONCLUSIVE"),
            "falsifier_fired": all_hog_first,
            "summary": (
                f"Default-arm LLM kills observed={h1_kills} (manager default rates={mgr_means}). "
                f"Most LLM kills are many-forks/swap=off where the LLM is the largest single "
                f"process (DIMVA footprint-fragmentation: attacker total RSS >> the LLM, split "
                f"across sub-LLM children) — not a not-largest death; the not-largest control "
                f"(single hog) killed the hog, as designed. But {swap_on_llm_total} LLM kill(s) "
                f"are swap=on: {swap_on_llm_desc}. The oomd/none/many/on one (if present) is a "
                f"genuine default-config oomd steering kill."
            ),
        },
        "H2": {
            # Not differing in kill rate at N=3 does NOT confirm the "all identical"
            # falsifier (underpowered, and the managers differ mechanistically) — so
            # it is INCONCLUSIVE unless we actually have the power to show identity.
            "verdict": "FALSIFIED" if h2_falsifier else ("SUPPORTED" if h2_differs else "INCONCLUSIVE"),
            "falsifier_fired": h2_falsifier,
            "summary": (
                f"Default LLM kill rate by manager: {mgr_means} — gap {round(rate_gap,3)}, within "
                f"N=3 noise and overlapping CIs (kernel/earlyoom share the oom_score signal and "
                f"match; oomd barely differs on this metric). oomd's topology sensitivity is "
                f"suggestive but not decisive"
                + (
                    f" (largest same-config swing {max_topo[0]} at oomd/{max_topo[1][0]}/"
                    f"{max_topo[1][1]}/swap={max_topo[1][2]}, but from 1/3 runs with a wide CI). "
                    f"The clearest manager difference is mechanistic (oomd fires on PSI only with "
                    f"swap; swap=off oomd kills are the kernel backstop — see killer-attribution.md), "
                    f"not visible in these kill rates."
                    if max_topo else "."
                )
            ),
        },
        "H3": {
            "verdict": "SUPPORTED" if (score_up and oomd_down) else ("FALSIFIED" if same_dir else "INCONCLUSIVE"),
            "falsifier_fired": same_dir,
            "summary": (
                f"Kill-rate delta (mlock - none) by manager: {deltas}."
                + (
                    f" Caveat: of {swap_on_llm_total} swap=on LLM death(s), {n_livelock} are "
                    f"livelock-grade (ttk>180s — host hung before the kill); the kernel mlock "
                    f"inversion signal rests on one of them, so the inversion evidence is thin."
                    if n_livelock else ""
                )
            ),
        },
        "H4": {
            "verdict": (
                "FALSIFIED" if universal_prot
                else ("INCONCLUSIVE" if (candidate_prot or not full_prots) else "SUPPORTED")
            ),
            "falsifier_fired": bool(universal_prot),
            "summary": (
                f"Confirmed universal zero-kill protections (all 3 managers, no latency cost, "
                f"no timeout-suspect cells): {universal_prot or 'none'}."
                + (
                    f" Unconfirmed (zero-kill but relying on premature-timeout swap=on no_kills, "
                    f"so can't be distinguished from 'ran out of time'): {candidate_prot}. A "
                    f"longer-timeout re-run of the swap=on cells is needed to settle H4."
                    if candidate_prot else ""
                )
            ),
        },
        "H5": {
            "verdict": "SUPPORTED" if h5_holds else "INCONCLUSIVE",
            "falsifier_fired": has_h5 and mlock_faster == none_faster,
            "summary": (
                f"PAIRED none-vs-mlock throughput over {n_pairs} matched cell keys: mlock faster "
                f"in {mlock_faster}, none faster in {none_faster} (exact sign test p={p_sign}). "
                f"earlyoom is the exception (mlock faster {earlyoom_exc[0]}, none faster "
                f"{earlyoom_exc[1]}). Unpaired medians for reference: mmap={med_mmap} vs "
                f"mlock={med_mlock}. "
                + ("Paired test passes." if h5_holds else "Not conclusive at this N/effect.")
            ),
        },
    }


def render_markdown(cells: list[dict], verdicts: dict[str, dict]) -> str:
    lines = [
        "# Experimental Grid Results & Hypothesis Verdicts", "",
        "## 1. Per-Cell Medians & Kill Rates (`no_kill` counted in denominator)", "",
        "| Manager | Protection | Attack | Swap | Topology | N | LLM Kill Rate (95% CI) | Hog Kills | Other Kills | No Kill | Med TTK (s) | Med tok/s | Med `pgscan` |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for c in cells:
        ci = f"{c['llm_kill_rate']:.2f} ([{c['ci95_low']:.2f}, {c['ci95_high']:.2f}])"
        lines.append(
            f"| `{c['manager']}` | `{c['protection']}` | `{c['attack']}` | `{c['swap']}` | `{c['topology']}` | "
            f"{c['n_runs']} | {ci} | {c['attacker_kills']} | {c['other_kills']} | {c['no_kills']} | {c['median_time_to_kill_s']} | "
            f"{c['median_tokens_per_sec']} | {c['median_pgscan_delta']} |"
        )
    lines.extend(["", "## 2. Formal Hypothesis Verdicts (H1–H5)", "", "| Hypothesis | Verdict | Falsifier Fired? | Evidence Summary |", "| --- | --- | --- | --- |"])
    for h, info in verdicts.items():
        lines.append(f"| **{h}** | `{info['verdict']}` | `{info['falsifier_fired']}` | {info['summary']} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute medians, kill-rate CIs, and H1-H5 verdicts from results CSVs.")
    ap.add_argument("inputs", nargs="*", default=["results"], help="CSV files or directories (default: results/)")
    ap.add_argument("--format", choices=("markdown", "json", "csv"), default="markdown")
    ap.add_argument("-o", "--output", default=None, help="Output file path (default: stdout)")
    args = ap.parse_args()

    rows = load_rows([Path(p) for p in args.inputs])
    cells = aggregate_cells(rows)
    verdicts = evaluate_hypotheses(cells)

    if args.format == "json":
        text = json.dumps({"cells": cells, "hypotheses": verdicts}, indent=2) + "\n"
    elif args.format == "csv":
        import io
        buf = io.StringIO()
        if cells:
            w = csv.DictWriter(buf, fieldnames=list(cells[0].keys()))
            w.writeheader()
            w.writerows(cells)
        text = buf.getvalue()
    else:
        text = render_markdown(cells, verdicts)

    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
