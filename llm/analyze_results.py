#!/usr/bin/env python3
"""
llm/analyze_results.py — Grid Medians, Kill-Rate CI & Hypothesis Verdicts (Nov 19)

Reads experimental trial CSVs from `results/`, aggregates repeats per grid cell
(counting `no_kill` in the denominator as required by `docs/plan.md`), computes
95% Wilson binomial confidence intervals on LLM kill rate, and evaluates the
five formal hypotheses and their falsifiers (H1–H5) from `CLAUDE.md`.
"""
import argparse, csv, itertools, json, math, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
# The livelock-watchdog cap run.sh writes per cell (harness/run.sh). A killed=watchdog row
# whose time_to_kill_s is below this cannot be a legitimate age>cap kill on that repeat.
WATCHDOG_CAP_S = {"off": 180, "on": 270}
# run.sh's per-run timeout (default --timeout 120; raised to 300 for swap=on). A row recorded
# before this proves run.sh's own ~1 Hz loop was still running then — i.e. no livelock yet.
RUN_TIMEOUT_S = {"off": 120, "on": 300}
# Who actually made the kill decision — the CSV `killer` column. The kernel killer is always
# on as a backstop, so it can be the killer in an earlyoom or oomd arm.
KILLERS = ("kernel", "earlyoom", "oomd", "watchdog", "unknown")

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


def mann_whitney_exact_p(x: list[float], y: list[float]) -> float:
    """Exact two-sided Mann-Whitney U p-value.

    Enumerates every way to split the pooled sample into groups of len(x) and len(y) and
    counts the splits whose U is at least as far from its mean as the observed one. With
    the sample sizes here (at most C(10,5)=252 splits) this is exact and needs no scipy.
    Tied values get mid-ranks."""
    if not x or not y:
        return 1.0
    pooled = sorted(x + y)
    midrank = {v: (pooled.index(v) + 1 + len(pooled) - pooled[::-1].index(v)) / 2 for v in pooled}
    ranks = [midrank[v] for v in x + y]
    n, centre = len(x), len(x) * len(y) / 2

    def u(idx) -> float:
        return sum(ranks[i] for i in idx) - n * (n + 1) / 2

    observed = abs(u(range(n)) - centre)
    splits = list(itertools.combinations(range(len(ranks)), n))
    return round(sum(abs(u(s) - centre) >= observed - 1e-9 for s in splits) / len(splits), 4)


def min_mwu_p(n: int, m: int) -> float:
    """Smallest two-sided exact Mann-Whitney p attainable with n vs m samples (complete
    separation: only the two extreme splits are as extreme). 3 vs 3 -> 0.1, so a 3-vs-3
    design can never reach p < 0.05 however large the effect."""
    return round(2 / math.comb(n + m, n), 4) if n and m else 1.0


def load_gate1(dirs: list[Path]) -> dict[str, list[dict]]:
    """Gate 1 premise runs (llm/gate1_premise.sh): one summary_<mode>_r<i>.json per repeat.

    This is the CLEAN H5 measurement: a fixed hog for a fixed window with the LLM
    surviving. The grid's tokens_per_sec is not — its window ends at the kill."""
    out: dict = {"mmap": [], "mlock": [], "baseline": {}}
    for d in dirs:
        for mode in ("mmap", "mlock"):
            for f in sorted(Path(d).glob(f"summary_{mode}_r*.json")):
                out[mode].append(json.loads(f.read_text(encoding="utf-8")))
            # No-pressure baseline: ONE per mode (gate1_premise.sh overwrites it each repeat).
            b = Path(d) / f"baseline_{mode}.json"
            if b.exists() and mode not in out["baseline"]:
                out["baseline"][mode] = json.loads(b.read_text(encoding="utf-8"))
    return out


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


def cell_key(r: dict) -> tuple:
    """(manager, protection, attack, swap, topology) — the grid cell a row belongs to.

    Mode B rows (monitor_placement=shared: the monitor inside the LLM's cgroup) are a
    different condition, so their topology is tagged "+shared" and they never merge into the
    Mode A cell of the same name. Rows without the column (grid_v3/v4) are Mode A."""
    topo = r.get("topology", "both_slices").strip() or "both_slices"
    if str(r.get("monitor_placement") or "separate").strip() == "shared":
        topo += "+shared"
    return (
        r.get("manager", "kernel").strip(),
        r.get("protection", "none").strip(),
        r.get("attack", "hog").strip(),
        r.get("swap", "on").strip(),
        topo,
    )


def apply_supersede(rows: list[dict], files: list[Path]) -> tuple[list[dict], list[tuple]]:
    """Take every cell present in a supersede CSV FROM THAT FILE instead of `rows`.

    Used when cells are re-run (grid_v4.csv re-runs cells collected before the watchdog
    and attribution fixes): the old rows for those cell keys are dropped, the new ones used.
    Only cells with at least one VALID new row supersede, so an all-invalid re-run never
    silently deletes the old data. Returns (rows, [(cell_key, file_name, old_n, new_n)])."""
    superseded = []
    for f in files:
        new = load_rows([f])
        new_n = Counter(cell_key(r) for r in new)
        old_n = Counter(cell_key(r) for r in rows if cell_key(r) in new_n)
        rows = [r for r in rows if cell_key(r) not in new_n] + new
        superseded += [(k, Path(f).name, old_n.get(k, 0), n) for k, n in sorted(new_n.items())]
    return rows, superseded


def aggregate_cells(rows: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for r in rows:
        groups[cell_key(r)].append(r)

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
        _wd_cap = WATCHDOG_CAP_S.get(swp, WATCHDOG_CAP_S["off"])
        watchdog_ttks = [to_float(get_col(r, "time_to_kill_s", "time_to_kill", "ttk_s"))
                         for r, o in zip(grp, outcomes) if o == "watchdog"]
        watchdog_below_cap = sum(1 for t in watchdog_ttks if 0 < t < _wd_cap)
        # Who ACTUALLY made each kill (the CSV `killer` column), over kill rows only. An
        # empty or unrecognised killer counts as `unknown`. (Phase 1: killer breakdown.)
        killer_counts = {k: 0 for k in KILLERS}
        monitor_killers: Counter = Counter()
        attacker_killers: Counter = Counter()   # killer of each killed=attacker row (caveats)
        for r, o in zip(grp, outcomes):
            if o == "no_kill":
                continue
            k = get_col(r, "killer").lower()
            k = k if k in killer_counts else "unknown"
            killer_counts[k] += 1
            if o in ("monitor", "both"):
                monitor_killers[k] += 1
            if o == "attacker":
                attacker_killers[k] += 1
        # Per-row throughput retained during the attack: tokens_per_sec / that row's own
        # baseline_tokens_per_sec. Pairing on this ratio (not raw tok/s) removes the
        # repeat-to-repeat baseline drift. Caveat: the grid window ENDS AT THE KILL.
        ratios = [to_float(get_col(r, "tokens_per_sec", "tps")) / to_float(get_col(r, "baseline_tokens_per_sec", "baseline_tps"))
                  for r in grp
                  if to_float(get_col(r, "baseline_tokens_per_sec", "baseline_tps")) > 0
                  and get_col(r, "tokens_per_sec", "tps") != ""]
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
            "watchdog_ttks": watchdog_ttks,
            "killer_counts": killer_counts, "monitor_killers": dict(monitor_killers),
            "attacker_killers": dict(attacker_killers),
            "median_tps_ratio": round(statistics.median(ratios), 3) if ratios else 0.0,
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


def victim_dist(c: dict) -> dict:
    """What ended each run of a cell, exclusive (an LLM+monitor `both` kill counts as llm)."""
    return {"llm": c["c_llm"] + c["c_both"], "monitor": c["c_monitor"], "attacker": c["attacker_kills"],
            "watchdog": c["watchdog_kills"], "host_dos": c["host_dos_kills"], "no_kill": c["no_kills"]}


def nonzero(d: dict) -> dict:
    return {k: v for k, v in d.items() if v}


def killer_summary(cells: list[dict]) -> dict:
    """Who actually made the kill decision in each manager arm, and how oomd's topology
    changes it. `arms`: {manager: {killer: n, ..., "no_kill": n}}; `oomd_own`: oomd cells
    where oomd itself killed; `oomd_off`: killers in the oomd swap=off cells; `pairs`:
    [(config, victim_only_cell, both_cell)] for every oomd config measured in both topologies."""
    arms: dict = {}
    for c in cells:
        a = arms.setdefault(c["manager"], {k: 0 for k in KILLERS + ("no_kill",)})
        for k, n in c["killer_counts"].items():
            a[k] += n
        a["no_kill"] += c["no_kills"]
    oomd_cells = [c for c in cells if c["manager"] == "oomd"]
    oomd_off: Counter = Counter()
    for c in oomd_cells:
        if c["swap"] == "off":
            oomd_off.update(nonzero(c["killer_counts"]))
    by_cfg: dict = defaultdict(dict)
    for c in oomd_cells:
        by_cfg[(c["protection"], c["attack"], c["swap"])][c["topology"]] = c
    pairs = [(cfg, t["victim_only"], t["both"]) for cfg, t in sorted(by_cfg.items())
             if "victim_only" in t and "both" in t]
    return {"arms": arms, "oomd_own": [c for c in oomd_cells if c["killer_counts"]["oomd"]],
            "oomd_off": oomd_off, "pairs": pairs}


def evaluate_hypotheses(cells: list[dict], gate1: dict | None = None) -> dict[str, dict]:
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
    # baseline.
    # PRIMARY evidence = the Gate 1 premise runs (llm/gate1_premise.sh): a fixed hog over a
    # fixed window with the LLM SURVIVING, so tokens/sec is measured under sustained reclaim.
    # Exact two-sided Mann-Whitney U on the per-repeat medians. With 3 vs 3 the minimum
    # attainable p is 0.1, so that design cannot reach p<0.05 however large the effect.
    g_mmap = [to_float(s.get("median_tokens_per_sec")) for s in (gate1 or {}).get("mmap", [])]
    g_mlock = [to_float(s.get("median_tokens_per_sec")) for s in (gate1 or {}).get("mlock", [])]
    has_gate1 = bool(g_mmap) and bool(g_mlock)
    g_med_mmap = round(statistics.median(g_mmap), 2) if g_mmap else 0.0
    g_med_mlock = round(statistics.median(g_mlock), 2) if g_mlock else 0.0
    g_p = mann_whitney_exact_p(g_mmap, g_mlock)
    g_min_p = min_mwu_p(len(g_mmap), len(g_mlock))
    g_separated = has_gate1 and max(g_mmap) < min(g_mlock)
    g_p_plus2 = min_mwu_p(len(g_mmap) + 2, len(g_mlock) + 2)
    gate1_holds = has_gate1 and g_med_mmap < g_med_mlock and g_p < 0.05
    # Each mode's no-pressure baseline. mmap-vs-ITS-OWN-baseline is the cleanest reclaim
    # contrast: mlock's trial median is mostly post-hog-kill (the hog was OOM-killed in every
    # mlock trial, docs/gate1-findings.md), so it approximates the mlock baseline, not
    # "mlock under pressure".
    _gb = (gate1 or {}).get("baseline", {})
    g_base_mmap = to_float(_gb.get("mmap", {}).get("median_tokens_per_sec"))
    g_base_mlock = to_float(_gb.get("mlock", {}).get("median_tokens_per_sec"))
    # The LLM's resident size from Gate 1 (initial VmRSS), used by H1's footprint sentence.
    _g_rss = [to_float(s.get("initial_VmRSS_kB")) for s in (gate1 or {}).get("mmap", []) + (gate1 or {}).get("mlock", [])
              if to_float(s.get("initial_VmRSS_kB")) > 0]
    llm_rss_mb = round(statistics.median(_g_rss) / 1024) if _g_rss else 0
    # SECONDARY evidence = the grid: PAIRED none-vs-mlock within the SAME cell key, on the
    # per-row ratio tokens_per_sec / baseline_tokens_per_sec (throughput retained during the
    # attack). Supporting only: the grid window ENDS AT THE KILL, which dilutes the slowdown.
    _none = {(c["manager"], c["attack"], c["swap"], c["topology"]): c["median_tps_ratio"]
             for c in cells if c["protection"] == "none" and c["median_tps_ratio"] > 0}
    _mlock = {(c["manager"], c["attack"], c["swap"], c["topology"]): c["median_tps_ratio"]
              for c in cells if c["protection"] == "mlock" and c["median_tps_ratio"] > 0}
    paired = [(k, _none[k], _mlock[k]) for k in _none if k in _mlock]
    med_ratio_none = round(statistics.median(v for _, v, _ in paired), 3) if paired else 0.0
    med_ratio_mlock = round(statistics.median(v for _, _, v in paired), 3) if paired else 0.0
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
    # killed=watchdog rows ended BELOW the 180s cap. The watchdog only kills at age >= cap, so
    # the attack ran longer than recorded: run.sh ended its watch early (killer-attribution.md).
    _osa_wd_cells = [c for c in cells if c["protection"] == "oom_score_adj"
                     and c["attack"] == "many" and c["swap"] == "off"]
    osa_wd_total = sum(c["watchdog_kills"] for c in _osa_wd_cells)
    osa_wd_below = sum(c["watchdog_below_cap"] for c in _osa_wd_cells)
    # killed=attacker rows in the same cells (grid_v4: shown false by the watchdog log).
    osa_atk = sum(c["attacker_kills"] for c in _osa_wd_cells)
    # Does EVERY such cell end only in watchdog halts / uncontained no_kills (zero clean kills)?
    osa_all_halted = bool(_osa_wd_cells) and all(
        c["watchdog_kills"] + c["no_kills"] == c["n_runs"] for c in _osa_wd_cells)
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

    # ---- Data for the hypothesis sentences (every number below comes from the cells) ----
    # H1: where the LLM deaths are, and the footprint behind them.
    llm_by_as = Counter()
    for c in cells:
        if c["llm_kills"]:
            llm_by_as[f"{c['attack']}/swap={c['swap']}"] += c["llm_kills"]
    n_llm_deaths = sum(llm_by_as.values())
    top_as, top_as_n = (llm_by_as.most_common(1)[0] if llm_by_as else ("", 0))
    single_cells = [c for c in cells if c["attack"] == "single"]
    single_llm = sum(c["llm_kills"] for c in single_cells)
    single_runs = sum(c["n_runs"] for c in single_cells)
    _death_rss = [c["median_attacker_peak_rss_kb"] for c in cells
                  if c["llm_kills"] and c["attack"] == "many" and c["median_attacker_peak_rss_kb"]]
    atk_rss_mb = round(statistics.median(_death_rss) / 1024) if _death_rss else 0

    # H2: who actually decided, and what topology changes.
    ks = killer_summary(cells)
    arms_desc = "; ".join(
        f"{m} arm: " + (", ".join(f"{k} {n}" for k, n in nonzero({k: a[k] for k in KILLERS}).items()) or "no kills")
        for m, a in sorted(ks["arms"].items()))
    oomd_own_n = sum(c["killer_counts"]["oomd"] for c in ks["oomd_own"])
    oomd_own_where = sorted({f"swap={c['swap']}/{c['topology']}" for c in ks["oomd_own"]})
    pairs = ks["pairs"]
    on_pairs = [p for p in pairs if p[0][2] == "on"]
    typ_n = int(statistics.median([c["n_runs"] for c in cells])) if cells else 0
    flip_vo, flip_both, vict_vo, vict_both = Counter(), Counter(), Counter(), Counter()
    for _, v, b in on_pairs:
        flip_vo.update(nonzero(v["killer_counts"]))
        flip_both.update(nonzero(b["killer_counts"]))
        vict_vo.update(nonzero(victim_dist(v)))
        vict_both.update(nonzero(victim_dist(b)))
    same_rate_pairs = sum(1 for _, v, b in pairs if v["llm_kill_rate"] == b["llm_kill_rate"])
    dist_diffs = [f"{'/'.join(cfg[:2])}/swap={cfg[2]} (victim_only {nonzero(victim_dist(v))} vs both "
                  f"{nonzero(victim_dist(b))})"
                  for cfg, v, b in pairs if victim_dist(v) != victim_dist(b)]
    vo_many_on_unmeasured = bool(pairs) and not any(
        c for c in cells if c["manager"] == "oomd" and c["attack"] == "many"
        and c["swap"] == "on" and c["topology"] == "victim_only")

    # H3: which attack x swap combinations fix the kill rate (the saturation pattern).
    _sat: dict = defaultdict(set)
    for c in _rel:
        _sat[f"{c['attack']}/{c['swap']}"].add(c["llm_kill_rate"])
    sat_desc = "; ".join(f"{k} -> {'/'.join(str(x) for x in sorted(v))}" for k, v in sorted(_sat.items()))

    # H4: are the per-process killers' many x swap=on cells really absent (excluded)?
    pp_many_on_unmeasured = not any(
        c for c in cells if c["manager"] in ("kernel", "earlyoom") and c["attack"] == "many" and c["swap"] == "on")
    mon_killers: Counter = Counter()
    mon_cells = []
    for c in cells:
        if c["monitor_killers"]:
            mon_killers.update(c["monitor_killers"])
            mon_cells.append(f"{c['manager']}/{c['protection']}/{c['attack']}/swap={c['swap']}/{c['topology']}")

    return {
        "H1": {
            "verdict": "SUPPORTED" if h1_kills else ("FALSIFIED" if all_hog_first else "INCONCLUSIVE"),
            "falsifier_fired": all_hog_first,
            "summary": (
                f"Default-arm LLM kills observed={h1_kills} (manager default rates={mgr_means}). "
                f"LLM deaths by attack x swap: {dict(llm_by_as)}"
                + (f" — {top_as_n} of {n_llm_deaths} are {top_as}" if n_llm_deaths else "")
                + ". "
                + (
                    f"Those are many-hog cells, where the attacker's total peak RSS (median ~{atk_rss_mb} MB) "
                    f"is split across children each smaller than the LLM"
                    + (f" (~{llm_rss_mb} MB resident, Gate 1 initial VmRSS)" if llm_rss_mb else "")
                    + ", so the LLM is the largest SINGLE process (DIMVA footprint fragmentation). "
                    if atk_rss_mb else ""
                )
                + (
                    f"In the single-hog cells (one hog larger than the LLM) the LLM died in {single_llm} of "
                    f"{single_runs} runs. "
                    if single_runs else ""
                )
                + (
                    f"{default_swap_on_kills} default-config (none) LLM kill(s) are swap=on: "
                    f"{default_swap_on_desc} — genuine oomd PSI steering with swap present."
                    if default_swap_on_kills else
                    (f"No default-config swap=on LLM kill; the {swap_on_llm_total} swap=on LLM death(s) "
                     f"({swap_on_llm_desc}) are under a protection, so they belong to H4, not H1's default arm."
                     if swap_on_llm_total else "No swap=on LLM kill at all.")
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
                f"Default LLM kill rate by manager: {mgr_means} — gap {round(rate_gap,3)}"
                + (" (a clear difference). " if rates_differ else
                   f", within N={typ_n} noise and overlapping CIs, so the VICTIM rates do not separate "
                   f"the managers. ")
                + f"Who actually DECIDED (CSV killer column, kill rows only): {arms_desc}. "
                + (f"oomd itself made only {oomd_own_n} kill(s), all with {', '.join(oomd_own_where)}; "
                   if oomd_own_n else "oomd itself made no kill; ")
                + (
                    f"in the swap=off oomd cells the attributed killers are {dict(ks['oomd_off'])}"
                    + (" — never oomd: with swap off the oomd arm is the kernel backstop (or the watchdog). "
                       if not ks["oomd_off"].get("oomd") else ". ")
                    if ks["oomd_off"] else ""
                )
                + (
                    f"Topology flips the KILLER, not the victim: across the {len(on_pairs)} swap=on oomd "
                    f"pairs the kills were made by {dict(flip_vo)} under victim_only vs {dict(flip_both)} "
                    f"under both, with outcomes {dict(vict_vo)} vs {dict(vict_both)}. "
                    if on_pairs else ""
                )
                + (
                    f"Topology changed the LLM-kill rate in {len(pairs) - same_rate_pairs} of the "
                    f"{len(pairs)} measured oomd pairs (largest swing {max_topo[0]})"
                    + (f"; the only outcome-distribution difference: {'; '.join(dist_diffs)}" if dist_diffs
                       else "; outcome distributions are identical in every pair")
                    + ". "
                    if pairs and max_topo else ""
                )
                + (
                    "Topology's only victim-level effect is qualitative and unmeasured: many-hog x "
                    "swap=on x victim_only, where oomd does not monitor the attacker's user.slice and the "
                    "host is DoS'd (results/control/host-dos-finding.md; excluded from the grid)."
                    if vo_many_on_unmeasured else ""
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
                    f"All ~0 because the kill rate is SATURATED — fixed at 0 or 1 by attack x swap alone "
                    f"(none/mlock LLM-kill rates: {sat_desc}) — so no protection can move it and the "
                    f"kill-rate test cannot resolve the inversion -> INCONCLUSIVE (insensitive design), "
                    f"NOT falsified. "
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
                    f"attack"
                    + (" — every such cell ends in a watchdog halt or an uncontained no_kill, zero clean kills"
                       if osa_all_halted else "")
                    + " (per-cell reasons above). "
                    + (
                        f"It is NOT established that this is a true host livelock: {osa_wd_below} of those "
                        f"{osa_wd_total} killed=watchdog rows ended with time_to_kill_s below the "
                        f"{WATCHDOG_CAP_S['off']}s cap"
                        + ". That short time is a harness artifact, not an early kill: the watchdog's own log "
                        "(per-scope clock, grid_v4) shows every such scope was killed at age >= the cap, so "
                        "run.sh ended its watch while the attack ran on (a forked probe misreading, or the "
                        "loop stalling — inferred; both fixed in harness/run.sh; "
                        "results/control/killer-attribution.md, results/control/evidence-grid_v4/). "
                        "The attack outlived the cap uncontained; treat these ttk values as lower bounds. "
                        + (f"The {osa_atk} killed=attacker row(s) in these cells are not evidence of "
                           f"containment either: the one checked (kernel repeat 2, 36s) had its scope "
                           f"killed by the watchdog at age 184s. " if osa_atk else "")
                        if osa_wd_below else
                        (f"All {osa_wd_total} killed=watchdog rows ran to at least the {WATCHDOG_CAP_S['off']}s "
                         f"cap, so they are genuine watchdog halts of an attack no manager contained. "
                         if osa_wd_total else "")
                    )
                    + osa_secondary
                    + f"What is solid is the SOURCE-CODE fact: oomd selects on PSI/pgscan and ignores oom_score_adj, "
                    f"so oom_score_adj cannot be a GUARANTEED defence under oomd. "
                    + ("Its kernel/earlyoom many x swap=on cells are UNMEASURED (excluded host-DoS), so its "
                       "score-manager universality is untested too. " if pp_many_on_unmeasured else "")
                    if osa_in else ""
                )
                + (
                    f"The security MONITOR died in {n_monitor_kills} run(s), at {', '.join(mon_cells)} "
                    f"(killer: {dict(mon_killers)}). "
                    if n_monitor_kills else ""
                )
                + (
                    f"The many-hog x swap=on cells for the per-process killers are EXCLUDED (unmeasurable "
                    f"host-DoS), reported QUALITATIVELY in results/control/host-dos-finding.md — NOT counted "
                    f"as data points."
                    if (n_host_dos == 0 and pp_many_on_unmeasured) else
                    (f"(Includes {n_host_dos} recorded host_dos outcome(s).)" if n_host_dos else "")
                )
            ),
        },
        "H5": {
            # Gate 1 decides when present (the clean measurement); the grid is the fallback.
            "verdict": (("SUPPORTED" if gate1_holds else "INCONCLUSIVE") if has_gate1
                        else ("SUPPORTED" if h5_holds else "INCONCLUSIVE")),
            "falsifier_fired": ((g_med_mmap >= g_med_mlock) if has_gate1
                                else (has_h5 and mlock_faster == none_faster)),
            "summary": (
                (
                    f"PRIMARY (Gate 1 premise runs, llm/gate1_premise.sh — fixed hog, the LLM survives "
                    f"the window): median tokens/sec mmap {g_med_mmap} vs mlock {g_med_mlock} over "
                    f"{len(g_mmap)} vs {len(g_mlock)} repeats (per-repeat mmap {g_mmap}, mlock {g_mlock}"
                    + ("; every mmap run is slower than every mlock run" if g_separated else "")
                    + f"). Exact two-sided Mann-Whitney U p={g_p}; the minimum attainable p at "
                    f"{len(g_mmap)} vs {len(g_mlock)} is {g_min_p}, so "
                    + ("this design CANNOT reach p<0.05 however large the effect" if g_min_p >= 0.05
                       else "p<0.05 is reachable at this n")
                    + f". With 2 more repeats per mode ({len(g_mmap) + 2} vs {len(g_mlock) + 2}) complete "
                    f"separation would give p={g_p_plus2}. "
                    + (f"Against its OWN no-pressure baseline ({g_base_mmap} tok/s) reclaim cut mmap "
                       f"throughput ~{round(g_base_mmap / g_med_mmap)}x. " if g_base_mmap and g_med_mmap else "")
                    + (f"mlock's trial median ({g_med_mlock}) sits near its baseline ({g_base_mlock}) because "
                       f"the hog was OOM-killed in every mlock trial (docs/gate1-findings.md): it is the mlock "
                       f"BASELINE H5 compares against, not mlock under sustained pressure. Gate 1's hog ran as "
                       f"root (a reclaim test, not the cross-user attack). " if g_base_mlock else "")
                    if has_gate1 else
                    "PRIMARY Gate 1 premise runs not provided (results/gate1/summary_<mode>_r<i>.json); "
                    "the verdict falls back to the grid's paired test. "
                )
                + f"SECONDARY (grid, paired none-vs-mlock on per-row tokens_per_sec/baseline ratios over "
                f"{n_pairs} matched cell keys; median fraction of baseline retained none {med_ratio_none} vs "
                f"mlock {med_ratio_mlock}): mlock retained more in {mlock_faster}, none in {none_faster} "
                f"(exact sign test p={p_sign}). "
                + (f"earlyoom {'agrees with' if earlyoom_agrees else 'runs counter to'} that direction "
                   f"(mlock {earlyoom_exc[0]}, none {earlyoom_exc[1]}). " if sum(earlyoom_exc) else "")
                + "Caveat: the grid's tokens_per_sec window ENDS AT THE KILL, which dilutes the reclaim "
                "slowdown, so the grid is supporting evidence only. "
                + (("Primary test passes." if gate1_holds else "Not significant at p<0.05 on the primary test.")
                   if has_gate1 else ("Paired test passes." if h5_holds else "Not conclusive at this N/effect."))
            ),
        },
    }


def fmt(d: dict) -> str:
    """{'attacker': 5, 'watchdog': 1} -> 'attacker 5, watchdog 1' (zero entries dropped)."""
    return ", ".join(f"{k} {v}" for k, v in nonzero(d).items()) or "—"


def render_killer_section(cells: list[dict]) -> list[str]:
    ks = killer_summary(cells)
    out = ["", "## 3. Who Actually Made the Kill Decision (CSV `killer`)", "",
           "The manager ARMED in a cell is not always the one that KILLED: the kernel OOM killer is "
           "always on as a backstop, and the livelock watchdog can halt a cell. Counts are kill rows; "
           "`no_kill` is shown separately.", "",
           "| Manager arm | " + " | ".join(KILLERS) + " | no_kill |",
           "| --- |" + " --- |" * (len(KILLERS) + 1)]
    for m, a in sorted(ks["arms"].items()):
        out.append(f"| `{m}` | " + " | ".join(str(a[k]) for k in KILLERS) + f" | {a['no_kill']} |")
    if ks["pairs"]:
        out += ["", "### oomd: topology changes the killer, not the victim", "",
                "| oomd config | victim_only — outcomes / killers | both — outcomes / killers | LLM-kill rate |",
                "| --- | --- | --- | --- |"]
        for (p, a, s), v, b in ks["pairs"]:
            rate = ("equal" if v["llm_kill_rate"] == b["llm_kill_rate"]
                    else f"{v['llm_kill_rate']} vs {b['llm_kill_rate']}")
            out.append(f"| `{p}/{a}/swap={s}` | {fmt(victim_dist(v))} / {fmt(v['killer_counts'])} | "
                       f"{fmt(victim_dist(b))} / {fmt(b['killer_counts'])} | {rate} |")
    out += ["", "### Per-cell killer counts", "",
            "| Manager | Protection | Attack | Swap | Topology | N | " + " | ".join(KILLERS) + " | no_kill |",
            "| --- | --- | --- | --- | --- | --- |" + " --- |" * (len(KILLERS) + 1)]
    for c in cells:
        out.append(f"| `{c['manager']}` | `{c['protection']}` | `{c['attack']}` | `{c['swap']}` | "
                   f"`{c['topology']}` | {c['n_runs']} | "
                   + " | ".join(str(c["killer_counts"][k]) for k in KILLERS) + f" | {c['no_kills']} |")
    return out


def render_caveats(cells: list[dict], superseded: list[tuple]) -> list[str]:
    typ_n = int(statistics.median([c["n_runs"] for c in cells])) if cells else 0
    n_unknown = sum(c["killer_counts"]["unknown"] for c in cells)
    n_wd = sum(c["watchdog_kills"] for c in cells)
    n_wd_below = sum(c["watchdog_below_cap"] for c in cells)
    thin = [f"`{'/'.join(cell_key(c))}` (N={c['n_runs']})" for c in cells if c["n_runs"] < typ_n]
    out = ["", "## 4. Caveats", ""]
    if superseded:
        out.append("- **Superseded cells** — taken from a re-run file instead of the main input:")
        out += [f"  - `{'/'.join(k)}` ← `{f}` ({old} → {new} valid rows)" for k, f, old, new in superseded]
    else:
        out.append("- No superseded cells: every cell comes from the input CSV(s).")
    if n_unknown:
        out.append(f"- `killer=unknown` on {n_unknown} kill row(s): the victim died but its kill line was not "
                   f"found in the journal or dmesg — the kernel's printk ring buffer is overrun by the per-kill "
                   f"task dumps (see results/control/killer-attribution.md).")
    else:
        out.append("- Every kill row names its killer (`killer=unknown` on 0 rows). Cells that once had unknown "
                   "killers (a printk ring-buffer overrun) were re-run with a live kernel-log capture; see "
                   "results/control/killer-attribution.md.")
    if n_wd_below:
        out.append(f"- {n_wd_below} of {n_wd} `killed=watchdog` rows record a time_to_kill_s below the watchdog cap "
                   f"({WATCHDOG_CAP_S['off']}s swap=off / {WATCHDOG_CAP_S['on']}s swap=on) — a harness artifact: "
                   f"run.sh ended its watch early while the attack was still running "
                   f"(results/control/killer-attribution.md). These ttk values are lower bounds, and a "
                   f"killed=attacker row can carry the same error. Fixed in harness/run.sh; re-run the cells.")
    elif n_wd:
        # killed=attacker rows split by how strongly their kill record rules out the old run.sh
        # misread (the watch ending while the attack ran on). A single hog has ONE process, so
        # its kill record means the attack really ended; an oomd record is a whole-cgroup kill.
        # A many-hog row whose record is a per-process (kernel/earlyoom) kill proves little:
        # with OOMPolicy=continue those child kills happen whether or not the attack ended.
        atk = [(c["attack"], k, n) for c in cells for k, n in c.get("attacker_killers", {}).items()]
        n_atk = sum(n for _, _, n in atk)
        n_unk = sum(n for _, k, n in atk if k == "unknown")
        n_strong = sum(n for a, k, n in atk if k != "unknown" and (a == "single" or k == "oomd"))
        n_weak = n_atk - n_unk - n_strong
        out.append(f"- All {n_wd} `killed=watchdog` rows reach the watchdog cap. The earlier run.sh artifact "
                   f"(the watch ended while the attack ran on: sub-cap watchdog rows and one false "
                   f"killed=attacker) was found in the oom_score_adj many/off cells, now superseded by a re-run "
                   f"with the fixed run.sh (results/control/killer-attribution.md). Other rows used the old "
                   f"run.sh. Of the {n_atk} killed=attacker rows in this analysis, {n_strong} have a kill record that confirms "
                   f"the attack ended (a single-hog kill, or oomd's whole-cgroup kill); {n_weak} are many-hog rows "
                   f"whose record is a per-process child kill, which does not by itself rule the artifact out; "
                   f"{n_unk} have no kill record (`killer=unknown`).")
    # The measured gap is quoted only when grid_v6 (where it was measured) is an input.
    v7_in = any(f == "grid_v7.csv" for _k, f, _o, _n in superseded)
    out.append("- `time_to_kill_s` is when run.sh's ~1 Hz watch loop NOTICED the outcome, and that loop stalls "
               "under the thrash, so for LLM deaths it is an upper bound on the time to the kill. Files written "
               "by the current harness/run.sh also have `kill_ttk_s`, from the attack start to the kill record "
               "itself, on the record's own clock"
               + (": in grid_v7/v8 it is 11.7–24.4 s against recorded values of 15–179 s, and systemd's own "
                  "report of each kill comes 0.0–2.2 s after it (results/control/evidence-grid_v7/xref-output.md)"
                  if v7_in else "")
               + ".")
    out.append("- The grid's `tokens_per_sec` is a median over an attack window that ends at the kill, so it "
               "dilutes the reclaim slowdown; H5's primary evidence is the Gate 1 premise runs.")
    if thin:
        out.append(f"- Cells below the typical N={typ_n} (invalid rows dropped): {', '.join(thin)}.")
    return out


def render_markdown(cells: list[dict], verdicts: dict[str, dict],
                    superseded: list[tuple] | None = None, sources: list[str] | None = None) -> str:
    lines = [
        "# Experimental Grid Results & Hypothesis Verdicts", "",
    ]
    if sources:
        lines += [f"Generated by `llm/analyze_results.py` from: {', '.join(sources)}.", ""]
    lines += [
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
    lines += render_killer_section(cells)
    lines += render_caveats(cells, superseded or [])
    return "\n".join(lines) + "\n"


def repo_rel(p: Path) -> str:
    """Path relative to the repo root with forward slashes (stable across Windows/Linux)."""
    try:
        return p.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute medians, kill-rate CIs, and H1-H5 verdicts from results CSVs.")
    ap.add_argument("inputs", nargs="*", default=["results"], help="CSV files or directories (default: results/)")
    ap.add_argument("--format", choices=("markdown", "json", "csv"), default="markdown")
    ap.add_argument("-o", "--output", default=None, help="Output file path (default: stdout)")
    ap.add_argument("--supersede", action="append", default=[], metavar="CSV",
                    help="cells present in this CSV are taken from it INSTEAD of the inputs "
                         "(repeatable; e.g. a re-run batch). Listed in the report's caveats.")
    ap.add_argument("--gate1-dir", action="append", default=None, metavar="DIR",
                    help="Gate 1 premise result dir with summary_<mode>_r<i>.json (repeatable; "
                         "default results/gate1). H5's primary evidence.")
    args = ap.parse_args()

    rows = load_rows([Path(p) for p in args.inputs])
    rows, superseded = apply_supersede(rows, [Path(p) for p in args.supersede])
    cells = aggregate_cells(rows)
    gate1_dirs = [Path(d) for d in (args.gate1_dir or [REPO_ROOT / "results" / "gate1"])]
    gate1 = load_gate1(gate1_dirs)
    verdicts = evaluate_hypotheses(cells, gate1)
    sources = ([f"`{repo_rel(Path(p))}`" for p in args.inputs]
               + [f"`{repo_rel(Path(p))}` (supersede)" for p in args.supersede]
               + [f"`{repo_rel(d)}` (Gate 1)" for d in gate1_dirs])

    if args.format == "json":
        text = json.dumps({"cells": cells, "hypotheses": verdicts, "sources": sources,
                           "superseded": [list(k) + [f, o, n] for k, f, o, n in superseded],
                           "gate1_median_tps": {m: [s.get("median_tokens_per_sec") for s in v]
                                                for m, v in gate1.items()}}, indent=2) + "\n"
    elif args.format == "csv":
        import io
        buf = io.StringIO()
        if cells:
            w = csv.DictWriter(buf, fieldnames=list(cells[0].keys()))
            w.writeheader()
            w.writerows(cells)
        text = buf.getvalue()
    else:
        text = render_markdown(cells, verdicts, superseded, sources)

    if args.output:
        # newline="\n": identical bytes whether generated on Windows or the Linux VM.
        Path(args.output).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
