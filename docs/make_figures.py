#!/usr/bin/env python3
"""Report figures for docs/report-draft.md -> docs/figures/.

Always writes each figure's DATA as a CSV (docs/figures/figN_*.csv), so every number in a
figure can be checked by hand. Draws the PNGs too when matplotlib is installed; without it,
the CSVs are still written and the script says so (nothing is installed for you).

Data: the grid as the analysis uses it (results/grid_v3.csv with results/grid_v4.csv
superseding its re-run cells, via llm/analyze_results.py), results/control/steer_sweep.csv,
and results/gate1/summary_*_r*.json.

    python docs/make_figures.py
"""
import csv
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "llm"))
from analyze_results import apply_supersede, classify_killed, load_gate1, load_rows  # noqa: E402

OUT = ROOT / "docs" / "figures"
# Reference palette (dataviz skill, light mode): fixed categorical order, text inks, surface.
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
INK, INK2, SURFACE, GRID = "#0b0b0b", "#52514e", "#fcfcfb", "#e4e3df"
BLUES = ["#f0efec", "#cde2fb", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]  # sequential ramp


def grid_rows():
    rows = load_rows([ROOT / "results" / "grid_v3.csv"])
    rows, _ = apply_supersede(rows, [ROOT / "results" / "grid_v4.csv"])
    return rows


def write_csv(name, header, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"{name}.csv", "w", newline="\n", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


# ---- data for each figure -----------------------------------------------------------------
def fig1_data(rows):
    """LLM kill rate per cell: rows = manager/protection(/topology), cols = attack x swap."""
    k, n = Counter(), Counter()
    for r in rows:
        topo = r["topology"] if r["manager"] == "oomd" else ""
        key = (f"{r['manager']}/{r['protection']}" + (f"/{topo}" if topo else ""), f"{r['attack']}/swap={r['swap']}")
        n[key] += 1
        k[key] += classify_killed(r) in ("llm", "both")
    return [(row, col, k[(row, col)], n[(row, col)]) for (row, col) in sorted(n)]


def fig2_data():
    by = {}
    with open(ROOT / "results" / "control" / "steer_sweep.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            by.setdefault(int(r["child_mb"]), []).append(r)
    return [(mb, sum(r["killed"] == "llm" for r in rs), len(rs),
             statistics.median(float(r["tokens_per_sec"]) for r in rs),
             statistics.median(float(r["llm_oom_score"]) for r in rs)) for mb, rs in sorted(by.items())]


def fig3_data():
    g = load_gate1([ROOT / "results" / "gate1"])
    out = [(m, i + 1, s["median_tokens_per_sec"]) for m in ("mmap", "mlock") for i, s in enumerate(g[m])]
    base = {m: g["baseline"].get(m, {}).get("median_tokens_per_sec") for m in ("mmap", "mlock")}
    return out, base


KILLERS = ["kernel", "earlyoom", "oomd", "watchdog", "unknown"]


def fig4_data(rows):
    c = Counter((r["manager"], r["killer"] or "-") for r in rows if classify_killed(r) not in ("no_kill",))
    return [(m, *[c[(m, k)] for k in KILLERS]) for m in ("kernel", "earlyoom", "oomd")]


def fig5_data(rows):
    out = []
    for sw in ("off", "on"):
        for prot in ("none", "mlock"):
            rs = [r for r in rows if r["swap"] == sw and r["protection"] == prot]
            osc = [float(r["llm_oom_score"]) for r in rs if r.get("llm_oom_score") not in ("", "0", None)]
            pg = [float(r["pgscan_delta"]) for r in rs if r.get("pgscan_delta") not in ("", None)]
            out.append((sw, prot, len(osc), statistics.median(osc), statistics.median(pg)))
    return out


# ---- drawing (matplotlib only) --------------------------------------------------------------
def style(plt):
    plt.rcParams.update({"figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "axes.edgecolor": GRID,
                         "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
                         "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
                         "axes.spines.top": False, "axes.spines.right": False, "font.size": 9})


def draw(plt, d1, d2, d3, base, d4, d5):
    import matplotlib.colors as mcolors
    # fig1: heatmap of LLM kill rate (sequential blue), each cell labelled k/n
    rows_ = sorted({r for r, *_ in d1}); cols = ["single/swap=off", "single/swap=on", "many/swap=off", "many/swap=on"]
    col_lbl = [c.replace("/", "\n") for c in cols]
    val = {(r, c): (k, n) for r, c, k, n in d1}
    fig, ax = plt.subplots(figsize=(7.0, 0.26 * len(rows_) + 1.6))
    cmap = mcolors.LinearSegmentedColormap.from_list("seq", BLUES)
    grid = [[(val[(r, c)][0] / val[(r, c)][1]) if (r, c) in val else float("nan") for c in cols] for r in rows_]
    ax.imshow(grid, cmap=cmap, vmin=0, vmax=1, aspect="auto")
    for i, r in enumerate(rows_):
        for j, c in enumerate(cols):
            k, n = val.get((r, c), (None, None))
            txt = f"{k}/{n}" if n else "excl."
            ax.text(j, i, txt, ha="center", va="center", fontsize=7,
                    color=SURFACE if n and k / n > 0.6 else INK2)
    ax.set_xticks(range(len(cols)), col_lbl); ax.set_yticks(range(len(rows_)), rows_); ax.grid(False)
    ax.set_title("LLM killed / runs per cell", loc="left", fontsize=10)
    fig.text(0.01, 0.01, "excl. = excluded: unmeasurable host DoS (results/control/host-dos-finding.md)", fontsize=7, color=INK2)
    fig.tight_layout(); fig.savefig(OUT / "fig1_kill_rate_heatmap.png", dpi=200); plt.close(fig)

    # fig2: steering sweep, two panels sharing the x axis (no dual y-axis)
    mbs = [str(m) for m, *_ in d2]
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.2, 2.8))
    bars = a.bar(mbs, [k for _, k, *_ in d2], color=SERIES[0], width=0.6)
    a.bar_label(bars, labels=[f"{k}/{n}" for _, k, n, *_ in d2], color=INK2, fontsize=8, padding=2)
    a.set_ylim(0, 3.5); a.set_yticks([0, 1, 2, 3]); a.set_title("LLM deaths (of 3)", loc="left", fontsize=10)
    b.plot(mbs, [t for *_, t, _ in d2], color=SERIES[1], lw=2, marker="o", ms=6)
    b.set_ylim(bottom=0); b.set_title("LLM tok/s while alive (median)", loc="left", fontsize=10)
    for ax_ in (a, b): ax_.set_xlabel("attacker child size (MB)")
    fig.tight_layout(); fig.savefig(OUT / "fig2_steering_sweep.png", dpi=200); plt.close(fig)

    # fig3: Gate 1 per-repeat tok/s, dots + each mode's no-pressure baseline as a dashed line
    fig, ax = plt.subplots(figsize=(4.2, 3))
    for i, m in enumerate(("mmap", "mlock")):
        ys = [t for mm, _, t in d3 if mm == m]
        ax.scatter([i] * len(ys), ys, s=40, color=SERIES[i], zorder=3, label=f"{m} under pressure")
        if base.get(m):
            ax.hlines(base[m], i - 0.3, i + 0.3, colors=SERIES[i], linestyles="--", lw=1.5)
    ax.set_xticks([0, 1], ["mmap", "mlock"]); ax.set_xlim(-0.6, 1.6); ax.set_ylim(bottom=0)
    ax.set_ylabel("tokens/sec"); ax.set_title("Gate 1: per repeat (dashed = baseline)", loc="left", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / "fig3_gate1_tokens.png", dpi=200); plt.close(fig)

    # fig4: who made the kill, stacked horizontal bars per manager arm (fixed categorical order)
    fig, ax = plt.subplots(figsize=(6.4, 2.4))
    left = [0, 0, 0]
    for j, kname in enumerate(KILLERS):
        vals = [row[j + 1] for row in d4]
        ax.barh([row[0] for row in d4], vals, left=left, color=SERIES[j], label=kname,
                edgecolor=SURFACE, linewidth=2)
        left = [l + v for l, v in zip(left, vals)]
    ax.invert_yaxis(); ax.set_xlabel("kills attributed"); ax.legend(ncol=5, fontsize=7, frameon=False,
                                                                     loc="upper center", bbox_to_anchor=(0.5, 1.3))
    fig.tight_layout(); fig.savefig(OUT / "fig4_killer_breakdown.png", dpi=200); plt.close(fig)

    # fig5: H3 signals, two panels (oom_score, pgscan) by swap, none vs mlock
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.2, 2.8))
    for ax_, idx, title in ((a, 3, "LLM live oom_score (median)"), (b, 4, "LLM cgroup pgscan (median)")):
        for j, prot in enumerate(("none", "mlock")):
            xs = [i + (j - 0.5) * 0.36 for i in range(2)]
            vals = [r[idx] for r in d5 if r[1] == prot]
            bars = ax_.bar(xs, vals, width=0.34, color=SERIES[j], label=prot)
            ax_.bar_label(bars, labels=[f"{v:,.0f}" for v in vals], color=INK2, fontsize=7, padding=2)
        ax_.set_ylim(0, max(r[idx] for r in d5) * 1.15)
        ax_.set_xticks([0, 1], ["swap off", "swap on"]); ax_.set_title(title, loc="left", fontsize=10)
    fig.legend(*a.get_legend_handles_labels(), loc="upper center", ncol=2, frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0, 1, 0.92)); fig.savefig(OUT / "fig5_h3_signals.png", dpi=200); plt.close(fig)


def main():
    rows = grid_rows()
    d1, d2, (d3, base), d4, d5 = fig1_data(rows), fig2_data(), fig3_data(), fig4_data(rows), fig5_data(rows)
    write_csv("fig1_kill_rate_heatmap", ["row", "attack_swap", "llm_killed", "runs"], d1)
    write_csv("fig2_steering_sweep", ["child_mb", "llm_deaths", "repeats", "median_tps", "median_llm_oom_score"], d2)
    write_csv("fig3_gate1_tokens", ["mode", "repeat", "median_tps"],
              d3 + [(m, "baseline", base[m]) for m in base if base[m] is not None])
    write_csv("fig4_killer_breakdown", ["manager_arm", *KILLERS], d4)
    write_csv("fig5_h3_signals", ["swap", "protection", "n", "median_oom_score", "median_pgscan"], d5)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print(f"matplotlib not installed: wrote the figure data CSVs to {OUT}, no PNGs.")
        return 0
    style(plt)
    draw(plt, d1, d2, d3, base, d4, d5)
    print(f"wrote PNGs + CSVs to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
