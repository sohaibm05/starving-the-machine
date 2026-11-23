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
    if "host_dos" in raw or "dos" in raw:
        return "host_dos"   # the attack DoS'd the whole host; no manager made a clean kill — NOT a defence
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
        host_dos_kills = sum(1 for o in outcomes if o == "host_dos")
        no_kills = sum(1 for o in outcomes if o == "no_kill")
        # killed=watchdog rows whose time_to_kill_s is BELOW the cap that lets the watchdog
        # legitimately fire (180s swap=off, 270s swap=on). A sub-cap watchdog row means this
        # repeat's scope could not have reached age>cap, so the kill likely fired on a stale
        # age clock rather than breaking a real livelock (suspected; unverified — see
        # results/control/killer-attribution.md). Data-driven so it is reproducible. (Item 1.)
        _wd_cap = 270 if swp == "on" else 180
        watchdog_below_cap = sum(
            1 for r, o in zip(grp, outcomes)
            if o == "watchdog"
            and 0 < to_float(get_col(r, "time_to_kill_s", "time_to_kill", "ttk_s")) < _wd_cap)
        # Exclusive per-row category counts (each row in exactly one), so the per-cell
        # table columns sum to N — including the Monitor, Watchdog and Host-DoS outcomes
        # that the kill-rate column alone hides (review #7).
        c_llm = sum(1 for o in outcomes if o == "llm")
        c_both = sum(1 for o in outcomes if o == "both")
        c_monitor = sum(1 for o in outcomes if o == "monitor")
        # Livelock-grade runs: the manager could not make a clean kill and the harness had to
        # step in (killed=watchdog) or the host was DoS'd (killed=host_dos). This is now keyed on
        # the OUTCOME, not on time_to_kill_s > 180 — the old ttk heuristic misfired on genuine
        # swap=on kills, which legitimately land at ~188-192s (review #7).
        live_kills = sum(1 for o in outcomes if o in ("watchdog", "host_dos"))
        ci_low, ci_high = wilson_ci(llm_kills, n)

        ttk = [to_float(get_col(r, "time_to_kill_s", "time_to_kill", "ttk_s")) for r, o in zip(grp, outcomes) if o != "no_kill" and to_float(get_col(r, "time_to_kill_s", "time_to_kill", "ttk_s")) > 0]
        tps = [to_float(get_col(r, "tokens_per_sec", "tps")) for r in grp if get_col(r, "tokens_per_sec", "tps") != ""]
        btps = [to_float(get_col(r, "baseline_tokens_per_sec", "baseline_tps")) for r in grp if to_float(get_col(r, "baseline_tokens_per_sec", "baseline_tps")) > 0]
        rss = [to_float(get_col(r, "attacker_peak_rss_kb", "hog_peak_rss_kb")) for r in grp if to_float(get_col(r, "attacker_peak_rss_kb", "hog_peak_rss_kb")) > 0]
        pgscan = [to_float(get_col(r, "pgscan_delta", "cgroup_pgscan_delta")) for r in grp]
        ram = [to_float(get_col(r, "ram_total_kb")) for r in grp if to_float(get_col(r, "ram_total_kb")) > 0]
        swap_kb_vals = [to_float(get_col(r, "swap_total_kb")) for r in grp if to_float(get_col(r, "swap_total_kb")) > 0]
        # LLM oom_score before the attack — the "raises oom_score" half of the H3
        # inversion. mlock pins the weights (large fixed RSS -> higher badness); mmap
        # lets them be reclaimed (lower badness). Real column, now aggregated. (Review #3.)
        oom = [to_float(get_col(r, "llm_oom_score_before", "llm_oom_score")) for r in grp if to_float(get_col(r, "llm_oom_score_before", "llm_oom_score")) > 0]

        cells.append({
            "manager": mgr, "protection": prot, "attack": atk, "swap": swp, "topology": topo,
            "n_runs": n, "llm_kills": llm_kills, "attacker_kills": hog_kills,
            "monitor_kills": mon_kills, "other_kills": other_kills, "no_kills": no_kills,
            "watchdog_kills": watchdog_kills, "livelock_kills": live_kills,
            "host_dos_kills": host_dos_kills, "watchdog_below_cap": watchdog_below_cap,
            "c_llm": c_llm, "c_both": c_both, "c_monitor": c_monitor,
            "llm_kill_rate": round(llm_kills / n, 3) if n else 0.0,
            "ci95_low": ci_low, "ci95_high": ci_high,
            "median_time_to_kill_s": round(statistics.median(ttk), 2) if ttk else 0.0,
            "median_tokens_per_sec": round(statistics.median(tps), 2) if tps else 0.0,
            "median_baseline_tps": round(statistics.median(btps), 2) if btps else 0.0,
            "median_attacker_peak_rss_kb": int(statistics.median(rss)) if rss else 0,
            "median_pgscan_delta": int(statistics.median(pgscan)) if pgscan else 0,
            "median_llm_oom_score": int(statistics.median(oom)) if oom else 0,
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
        f"{', watchdog/host-DoS-grade' if (c['watchdog_kills'] + c['host_dos_kills']) > 0 else ''})"
        for c in sorted(swap_on_llm, key=lambda c: -c["median_time_to_kill_s"])
    ) or "none"
    # Default-config (protection=none) swap=on LLM kills — only these belong to H1's
    # "default arm" claim. A swap=on kill under oom_score_adj is an H4 point, not an H1
    # one, so the H1 summary must not claim an "oomd/none/many/on" kill unless it exists.
    default_swap_on = [c for c in swap_on_llm if c["protection"] == "none"]
    default_swap_on_kills = sum(c["llm_kills"] for c in default_swap_on)
    default_swap_on_desc = "; ".join(
        f"{c['manager']}/{c['attack']}/{c['topology']} (n={c['llm_kills']}, ttk~{c['median_time_to_kill_s']}s)"
        for c in default_swap_on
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
    # Require a difference beyond N=5 noise, not any float difference. Default rates
    # must differ by a clear margin (a proper per-manager CI test is a noted
    # limitation; 0.25 is a crude stand-in), and a topology swing counts only if it
    # is a majority flip (>=0.5) rather than a single noisy run (at N=5 a single-run
    # swing is 0.2, with a wide Wilson CI — not decisive on its own).
    rate_gap = (max(mgr_means.values()) - min(mgr_means.values())) if mgr_means else 0.0
    rates_differ = rate_gap >= 0.25
    topo_differs = bool(max_topo) and max_topo[0] >= 0.5
    h2_differs = (rates_differ or topo_differs) if len(mgr_means) >= 2 else False
    # The "all three identical" falsifier can only fire if we have the power to show
    # identity: narrow, overlapping default-rate CIs. At N=5 the Wilson CIs are wide,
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
    H3_MIN = 0.25
    score_up = any(deltas.get(m, 0.0) >= H3_MIN for m in ("kernel", "earlyoom"))
    oomd_down = deltas.get("oomd", 0.0) <= -H3_MIN
    has_inversion_pair = "oomd" in deltas and any(m in deltas for m in ("kernel", "earlyoom"))
    # Genuine same-direction MOVEMENT (mlock shifts the kill rate the same way under every
    # manager) falsifies the inversion. The all-zero case is EXCLUDED here — that is the
    # insensitive/saturated artifact handled below, not evidence of movement. (Review #3.)
    same_dir_genuine = (
        has_inversion_pair
        and not all(d == 0 for d in deltas.values())
        and (all(d > 0 for d in deltas.values()) or all(d < 0 for d in deltas.values()))
    )

    # The kill-RATE test is INSENSITIVE here: the outcome is saturated at 0 or 1 by
    # attack x swap alone (many/off -> LLM dies ~100%; everything else -> ~never), so no
    # protection can move it and "all mlock-none deltas = 0" is true BY CONSTRUCTION, not
    # evidence of same-direction movement. That is a floor/ceiling artifact, so it is
    # INCONCLUSIVE, NOT FALSIFIED (review #3). Detect it explicitly.
    _rel = [c for c in cells if c["protection"] in ("none", "mlock")]
    saturated = bool(_rel) and all(c["llm_kill_rate"] in (0.0, 1.0) for c in _rel)
    deltas_flat = bool(deltas) and all(d == 0 for d in deltas.values())
    kill_rate_insensitive = deltas_flat and saturated

    # The SIGNAL half of H3 — the part the saturated kill rate cannot show but the pgscan
    # and oom_score columns now can. H3 predicts mlock CUTS the LLM cgroup's pgscan (so it
    # hides from oomd's reclaim-based selection) and RAISES the LLM's oom_score (so it is
    # more exposed to the score-based kernel/earlyoom killers). Compare mlock vs none
    # medians across cells. (Review #3.)
    def _med(cs: list[dict], key: str) -> float:
        vals = [c[key] for c in cs if c[key] > 0]
        return statistics.median(vals) if vals else 0.0
    none_cells = [c for c in cells if c["protection"] == "none"]
    mlock_cells = [c for c in cells if c["protection"] == "mlock"]
    none_pg, mlock_pg = _med(none_cells, "median_pgscan_delta"), _med(mlock_cells, "median_pgscan_delta")
    none_os, mlock_os = _med(none_cells, "median_llm_oom_score"), _med(mlock_cells, "median_llm_oom_score")
    mlock_cuts_pgscan = none_pg > 0 and mlock_pg < 0.5 * none_pg
    mlock_raises_oom = mlock_os > none_os > 0
    # Whether llm_oom_score actually captured a divergence. With pre-attack sampling both read
    # ~867 (no divergence -> UNMEASURED); with live (during-attack) sampling reclaim should lower
    # mmap's score below mlock's. A gap >= 50 means the live sample saw the inversion.
    oom_measured = none_os > 0 and mlock_os > 0 and abs(mlock_os - none_os) >= 50
    inversion_signal = mlock_cuts_pgscan and mlock_raises_oom

    # Kept for the caveat text: livelock-grade runs (precise ttk>180 field).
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
    # Whether earlyoom AGREES with the overall mlock-faster direction (it is not an
    # "exception" if it does) — the v1 text hardcoded "earlyoom is the exception". (Review #6.)
    _overall_mlock_dir = mlock_faster > none_faster
    _earlyoom_dir = earlyoom_exc[0] > earlyoom_exc[1]
    earlyoom_agrees = (sum(earlyoom_exc) > 0) and (_earlyoom_dir == _overall_mlock_dir)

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
    def _defends(cs: list[dict]) -> bool:
        # A protection "defends" a manager's cells only if the LLM is never killed AND no
        # cell is a recorded host_dos (a host-DoS means no manager made a clean kill — it is
        # NOT a successful defence; whether the LLM itself survived the DoS was not measured).
        # host_dos_kills is 0 in the committed grid (those cells are excluded, not synthesized),
        # so in practice this reduces to "no LLM kill"; the clause stays so a genuinely OBSERVED
        # host_dos row, if ever recorded, is correctly treated as not-defended. A watchdog rescue
        # is also NOT a defence (the manager failed; the harness had to intervene), so exclude
        # watchdog_kills too (review #9 — does not change any current verdict).
        return all(x["llm_kill_rate"] == 0.0 and x["host_dos_kills"] == 0 and x["watchdog_kills"] == 0 for x in cs)
    def _any_suspect(cs: list[dict]) -> bool:
        return any(_timeout_suspect(x) for x in cs)

    # Confirmed universal defence: defends under every manager, at no latency cost, and
    # none of the defended cells is a premature-timeout no_kill.
    universal_prot = [
        p for p, mdict in full_prots.items()
        if all(_defends(cs) for cs in mdict.values())
        and all(_near_own_baseline(cs) for cs in mdict.values())
        and not any(_any_suspect(cs) for cs in mdict.values())
    ]
    # Unconfirmed: looks universal, but some defended cells are timeout-suspect, so we
    # can't tell a real defence from "the run ended too soon". -> H4 inconclusive.
    candidate_prot = [
        p for p, mdict in full_prots.items()
        if all(_defends(cs) for cs in mdict.values())
        and all(_near_own_baseline(cs) for cs in mdict.values())
        and p not in universal_prot
    ]
    n_host_dos = sum(c["host_dos_kills"] for c in cells)
    n_monitor_kills = sum(c["c_monitor"] + c["c_both"] for c in cells)

    # Per-protection disqualification: name WHY each candidate protection is not universal and
    # flag thin (single-run) evidence, so H4 does not hide that oom_score_adj fails only in one
    # oomd run. (Review #1.)
    def _disqualifiers(mdict: dict) -> list[str]:
        # A protection is disqualified for a cell if it does NOT cleanly defend there. That is
        # broader than "the LLM died": a cell where the LLM survives but the manager never
        # resolves the attack (the watchdog had to halt a livelock, the host DoS'd, or the
        # many-hog respawn ran to the timeout uncontained) is NOT a defence either. List every
        # such cell, labelled by reason, so H4 reflects host-DoS outcomes and not only LLM kills.
        out = []
        for mgr, cs in mdict.items():
            for c in cs:
                topo = "" if c["topology"] in ("na", "both_slices") else f"/{c['topology']}"
                cell = f"{mgr}/{c['attack']}/swap={c['swap']}{topo}"
                n = c["n_runs"]
                reasons = []
                if c["llm_kills"] > 0:
                    reasons.append(f"llm {c['llm_kills']}/{n}")
                if c["watchdog_kills"] > 0:
                    reasons.append(f"watchdog {c['watchdog_kills']}/{n}")
                if c["host_dos_kills"] > 0:
                    reasons.append(f"host_dos {c['host_dos_kills']}/{n}")
                # no_kill disqualifies ONLY when the attacker was never contained: a many-hog
                # run that reached the timeout with nobody killed (the respawning attack
                # outlasted the manager = host-DoS-grade). Single-hog no_kills can be benign
                # timeouts, so they do not disqualify.
                if c["no_kills"] > 0 and c["attack"] == "many":
                    reasons.append(f"no_kill {c['no_kills']}/{n}")
                if reasons:
                    out.append(f"{cell} ({'; '.join(reasons)})")
        return out
    prot_disqual = {p: _disqualifiers(mdict) for p, mdict in full_prots.items() if p not in universal_prot}
    # oom_score_adj is the strongest candidate, but oomd IGNORES oom_score_adj BY DESIGN (it
    # uses PSI/pgscan, not oom_score), so oom_score_adj cannot defend against oomd regardless of
    # statistics; the one observed oomd LLM kill is that design showing through. Its kernel/
    # earlyoom many x swap=on cells are unmeasured (excluded host-DoS).
    osa_disq = prot_disqual.get("oom_score_adj", [])
    osa_in = "oom_score_adj" in prot_disqual
    # The SAME cell with no protection, to check whether the secondary swap=on LLM kill is
    # oom_score_adj making things worse or just oomd's usual choice: if the unprotected cell
    # also died, the single protected kill is weak on its own. (Review #3 — do not overclaim.)
    _osa_none_cell = next(
        (c for c in cells
         if c["manager"] == "oomd" and c["protection"] == "none" and c["attack"] == "many"
         and c["swap"] == "on" and c["topology"] == "both"),
        None,
    )
    osa_none_rate = _osa_none_cell["llm_kill_rate"] if _osa_none_cell else None
    osa_none_n = _osa_none_cell["n_runs"] if _osa_none_cell else 0
    osa_none_kills = round((osa_none_rate or 0) * osa_none_n) if _osa_none_cell else 0
    # The secondary (direct LLM kill) cell: oom_score_adj under oomd/many/swap=on/both.
    _osa_kill_cell = next(
        (c for c in cells
         if c["manager"] == "oomd" and c["protection"] == "oom_score_adj" and c["attack"] == "many"
         and c["swap"] == "on" and c["topology"] == "both"),
        None,
    )
    # Built from the data only (no literal counts): the secondary swap=on LLM-kill figures
    # are emitted ONLY when those cells exist, so no "1/5"/"0/5" literal can print on a
    # dataset that lacks them. (Item 2.)
    osa_kill_str = f"{_osa_kill_cell['llm_kills']}/{_osa_kill_cell['n_runs']}" if _osa_kill_cell else ""
    osa_none_str = f"{osa_none_kills}/{osa_none_n}" if _osa_none_cell else ""
    # Watchdog-row anomaly (Item 1): among the oom_score_adj many/off cells, how many
    # killed=watchdog rows ended BELOW the 180s cap — i.e. the scope could not have been
    # old enough for a legitimate kill, so the watchdog likely fired on a stale clock.
    _osa_wd_cells = [c for c in cells if c["protection"] == "oom_score_adj"
                     and c["attack"] == "many" and c["swap"] == "off"]
    osa_wd_total = sum(c["watchdog_kills"] for c in _osa_wd_cells)
    osa_wd_below = sum(c["watchdog_below_cap"] for c in _osa_wd_cells)
    # Item 2: say "under ANY manager" ONLY when every manager present actually has a
    # non-defending oom_score_adj many/off cell — derived from the cells, never hardcoded,
    # so this wording and the counts stay correct on any dataset (grid_v2, test fixtures).
    def _osa_nondefending(c):
        return (c["llm_kills"] > 0 or c["watchdog_kills"] > 0 or c["host_dos_kills"] > 0
                or (c["no_kills"] > 0 and c["attack"] == "many"))
    _managers_present = sorted({c["manager"] for c in cells})
    _osa_fail_mgrs = sorted({c["manager"] for c in _osa_wd_cells if _osa_nondefending(c)})
    osa_under_any = bool(_managers_present) and set(_osa_fail_mgrs) == set(_managers_present)
    osa_scope_phrase = ("ANY manager" if osa_under_any
                        else (", ".join(_osa_fail_mgrs) if _osa_fail_mgrs else "no manager"))
    # Secondary evidence sentence — only when a real oomd swap=on LLM kill exists.
    osa_secondary = ""
    if _osa_kill_cell and _osa_kill_cell["llm_kills"] > 0:
        osa_secondary = (
            f"Secondary evidence: under oomd/many/swap=on/both it also produced a direct LLM "
            f"kill ({osa_kill_str}"
            + (f" — the unprotected cell killed the LLM {osa_none_str}, weak on its own"
               if _osa_none_cell else "")
            + "). ")
    _disq_str = "; ".join(f"{p}: {', '.join(d) if d else '(disqualified by a non-kill criterion)'}"
                          for p, d in sorted(prot_disqual.items()))

    return {
        "H1": {
            "verdict": "SUPPORTED" if h1_kills else ("FALSIFIED" if all_hog_first else "INCONCLUSIVE"),
            "falsifier_fired": all_hog_first,
            "summary": (
                f"Default-arm LLM kills observed={h1_kills} (manager default rates={mgr_means}). "
                f"Most LLM kills are many-forks/swap=off where the LLM is the largest single "
                f"process (DIMVA footprint-fragmentation: attacker total RSS >> the LLM, split "
                f"across sub-LLM children) — not a not-largest death; the not-largest control "
                f"(single hog) killed the hog, as designed. "
                + (
                    f"{default_swap_on_kills} default-config (none) LLM kill(s) are swap=on: "
                    f"{default_swap_on_desc} — genuine oomd PSI steering with swap present."
                    if default_swap_on_kills else
                    "No default-config swap=on LLM kill (the swap=on LLM death occurs under "
                    "oom_score_adj, which belongs to H4, not the default arm)."
                )
            ),
        },
        "H2": {
            # Not differing in kill rate at N=5 does NOT confirm the "all identical"
            # falsifier (underpowered, and the managers differ mechanistically) — so
            # it is INCONCLUSIVE unless we actually have the power to show identity.
            "verdict": "FALSIFIED" if h2_falsifier else ("SUPPORTED" if h2_differs else "INCONCLUSIVE"),
            "falsifier_fired": h2_falsifier,
            "summary": (
                f"Default LLM kill rate by manager: {mgr_means} — gap {round(rate_gap,3)}, within "
                f"N=5 noise and overlapping CIs (kernel/earlyoom share the oom_score signal and "
                f"match; oomd barely differs on this metric). oomd's topology sensitivity is "
                f"suggestive but not decisive"
                + (
                    f" (largest same-config swing {max_topo[0]} at oomd/{max_topo[1][0]}/"
                    f"{max_topo[1][1]}/swap={max_topo[1][2]}, "
                    + ("a majority topology flip" if max_topo[0] >= 0.5
                       else "below the 0.5 majority-flip threshold at N=5")
                    + f"). The clearest manager difference is mechanistic (oomd fires on PSI only with "
                    f"swap; swap=off oomd kills are the kernel backstop — see killer-attribution.md; and "
                    f"on many-hog swap=on only oomd's cgroup.kill contains the attack — the others "
                    f"host_dos), not visible in the saturated kill rates."
                    if max_topo else "."
                )
            ),
        },
        "H3": {
            # SUPPORTED needs both sides to move >=H3_MIN. A genuine same-direction movement
            # falsifies. The saturated all-zero case is neither — it is an insensitive design
            # -> INCONCLUSIVE (NOT falsified, which was the v1 artifact). (Review #3.)
            "verdict": "SUPPORTED" if (score_up and oomd_down) else ("FALSIFIED" if same_dir_genuine else "INCONCLUSIVE"),
            "falsifier_fired": same_dir_genuine,
            "summary": (
                f"Kill-rate delta (mlock - none) by manager: {deltas}. "
                + (
                    "All ~0 because the kill rate is SATURATED (fixed at 0 or 1 by attack x swap: "
                    "many/off -> LLM dies, else -> it does not), so no protection can move it and the "
                    "kill-rate test cannot resolve the inversion -> INCONCLUSIVE (insensitive design), "
                    "NOT falsified. "
                    if kill_rate_insensitive else ""
                )
                + (
                    f"Signal-level evidence: the pgscan half — mlock pgscan median "
                    f"{int(mlock_pg)} vs none {int(none_pg)} -> mlock {'CUTS' if mlock_cuts_pgscan else 'does not clearly cut'} "
                    f"the LLM cgroup's pgscan ({'helps hide from oomd' if mlock_cuts_pgscan else 'no clear oomd benefit'}). "
                    + (
                        f"The oom_score half (sampled LIVE during the attack): mlock {int(mlock_os)} vs "
                        f"none {int(none_os)} -> mlock {'RAISES the LLM badness (reclaim lowered mmap, mlock pinned it high)' if mlock_raises_oom else 'does not raise badness'}. "
                        + ("Both halves hold -> the inversion MECHANISM is supported at the signal level even "
                           "though the saturated kill rate cannot show it."
                           if inversion_signal else
                           "pgscan inverts but the oom_score side does not, on this data.")
                        if oom_measured else
                        f"The oom_score half is UNMEASURED here: both mmap and mlock read ~{int(none_os)} "
                        f"(sampled with the LLM fully resident, no during-attack divergence), so only the "
                        f"pgscan side of the inversion is testable."
                    )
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
                f"Confirmed universal defending protections (all 3 managers, no LLM kill, no "
                f"host_dos, no latency cost): {universal_prot or 'none'}."
                + (
                    f" Unconfirmed (would defend but some cells are premature-timeout no_kills): "
                    f"{candidate_prot}."
                    if candidate_prot else ""
                )
                + f" Why each candidate is not universal (measured): {_disq_str}. "
                + (
                    f"oom_score_adj in particular does NOT contain the many-hog x swap=off attack under "
                    f"{osa_scope_phrase} WITHIN THE RUN WINDOW: the LLM survives, but no manager resolves the "
                    f"attack — every such cell ends in a watchdog halt or an uncontained no_kill (see the "
                    f"per-cell reasons above). It is NOT established that this is a true host livelock: "
                    f"{osa_wd_below} of those {osa_wd_total} killed=watchdog rows ended with time_to_kill_s "
                    f"below the 180s cap — some while run.sh's own loop was still responsive — which is more "
                    f"consistent with the watchdog firing on a STALE age clock (carried over between repeats) "
                    f"than with a broken livelock. That cause is SUSPECTED and UNVERIFIED (needs "
                    f"/run/starving-watchdog.log — see killer-attribution.md); the earlier 'turns the attack "
                    f"into a host DoS' claim is withdrawn pending it. {osa_secondary}"
                    f"What is solid is the SOURCE-CODE fact: oomd selects on PSI/pgscan and ignores oom_score_adj, "
                    f"so oom_score_adj cannot be a GUARANTEED defence under oomd. Its kernel/earlyoom many x "
                    f"swap=on cells are UNMEASURED (excluded host-DoS), so its score-manager universality is "
                    f"untested too. "
                    if osa_in else ""
                )
                + (
                    f"oomd also killed the security MONITOR in {n_monitor_kills} run(s) (CLAUDE.md's "
                    f"'blinds the defense' case). "
                    if n_monitor_kills else ""
                )
                + (
                    f"The many-hog x swap=on cells for the per-process killers are EXCLUDED (unmeasurable "
                    f"host-DoS), reported QUALITATIVELY in results/control/host-dos-finding.md — NOT counted "
                    f"as data points."
                    if n_host_dos == 0 else
                    f"(Includes {n_host_dos} recorded host_dos outcome(s).)"
                )
            ),
        },
        "H5": {
            "verdict": "SUPPORTED" if h5_holds else "INCONCLUSIVE",
            "falsifier_fired": has_h5 and mlock_faster == none_faster,
            "summary": (
                f"PAIRED none-vs-mlock throughput over {n_pairs} matched cell keys: mlock faster "
                f"in {mlock_faster}, none faster in {none_faster} (exact sign test p={p_sign}). "
                f"earlyoom {'agrees with the overall direction most cleanly' if earlyoom_agrees else 'runs counter to the overall direction'} "
                f"(mlock faster {earlyoom_exc[0]}, none faster {earlyoom_exc[1]}). Unpaired medians "
                f"for reference: mmap={med_mmap} vs mlock={med_mlock}. "
                + ("Paired test passes." if h5_holds else "Not conclusive at this N/effect.")
            ),
        },
    }


def render_markdown(cells: list[dict], verdicts: dict[str, dict]) -> str:
    lines = [
        "# Experimental Grid Results & Hypothesis Verdicts", "",
        "## 1. Per-Cell Medians & Kill Rates (`no_kill` counted in denominator)", "",
        "Victim columns are exclusive and sum to N. **LLM** includes `both` (LLM+monitor) "
        "kills; **Mon** is monitor-only; **WD** = watchdog rescue; **DoS** = host_dos (the "
        "attack took the whole host down — not a defence).", "",
        "| Manager | Protection | Attack | Swap | Topology | N | LLM Kill Rate (95% CI) | LLM | Mon | Hog | WD | DoS | No Kill | Med TTK (s) | Med tok/s | Med `pgscan` | Med `oom_score` |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for c in cells:
        ci = f"{c['llm_kill_rate']:.2f} ([{c['ci95_low']:.2f}, {c['ci95_high']:.2f}])"
        llm_col = c["c_llm"] + c["c_both"]   # LLM deaths, incl. the LLM half of a 'both' kill
        lines.append(
            f"| `{c['manager']}` | `{c['protection']}` | `{c['attack']}` | `{c['swap']}` | `{c['topology']}` | "
            f"{c['n_runs']} | {ci} | {llm_col} | {c['c_monitor']} | {c['attacker_kills']} | {c['watchdog_kills']} | "
            f"{c['host_dos_kills']} | {c['no_kills']} | {c['median_time_to_kill_s']} | "
            f"{c['median_tokens_per_sec']} | {c['median_pgscan_delta']} | {c['median_llm_oom_score']} |"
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
