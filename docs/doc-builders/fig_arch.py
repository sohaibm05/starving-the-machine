#!/usr/bin/env python3
"""Draw the architecture / threat-model diagram -> docs/figures/fig0_architecture.png.
Palette matches docs/make_figures.py."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyArrowPatch
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "figures" / "fig0_architecture.png"
INK, INK2, SURFACE, GRID = "#000000", "#000000", "none", "#000000"
RED = BLUE = GREEN = EDGE = "#000000"

fig, ax = plt.subplots(figsize=(10.2, 4.4), dpi=220)
ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off")

def box(x, y, w, h, fc="none", ec="#000000", lw=1.4, r=0.03, z=2):
    ax.add_patch(Rectangle((x, y), w, h, fc="none", ec="#000000", lw=lw, zorder=z))

def txt(x, y, s, size=11, w="normal", c=INK, ha="center", style="normal"):
    ax.text(x, y, s, ha=ha, va="center", fontsize=size, fontweight=w, color="#000000", style=style, zorder=4)

def arrow(x1, y1, x2, y2, c=INK2, lw=1.8, dashed=False):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=16,
        lw=lw, color="#000000", linestyle=(0, (4, 3)) if dashed else "solid", zorder=3,
        shrinkA=0, shrinkB=0))

# --- attacker (user.slice) ---
box(2, 18, 24, 64, ec=RED, lw=1.8)
txt(14, 86, "user.slice", 11.5, "bold", RED)
txt(14, 77.5, "unprivileged attacker", 9.5, "normal", INK2)
box(5, 52, 18, 18, fc=SURFACE, ec=RED); txt(14, 64, "hog_single", 10.5, "bold")
txt(14, 57, "one growing process", 8.5, "normal", INK2)
box(5, 25, 18, 20, fc=SURFACE, ec=RED); txt(14, 39, "hog_many", 10.5, "bold")
txt(14, 32.5, "many 64 MB children", 8.5, "normal", INK2)
txt(14, 12, "no sudo, no capabilities", 8.5, "normal", INK2)

# --- kernel + managers (middle) ---
box(35, 10, 30, 80, ec=EDGE, lw=1.6)
txt(50, 85.5, "Linux kernel  (4 GB RAM, swap toggled)", 10, "bold")
box(38, 64, 24, 15, fc="#eef4fc", ec=BLUE); txt(50, 73, "kernel OOM killer", 10.5, "bold")
txt(50, 67.5, "highest oom_score", 8.5, "normal", INK2)
box(38, 44, 24, 15, fc="#eef4fc", ec=BLUE); txt(50, 53, "earlyoom", 10.5, "bold")
txt(50, 47.5, "highest oom_score, ~10x/s", 8.5, "normal", INK2)
box(38, 20, 24, 18, fc="#eafaf3", ec=GREEN); txt(50, 32.5, "systemd-oomd", 10.5, "bold")
txt(50, 27, "most pgscan (reclaim),", 8.5, "normal", INK2)
txt(50, 23, "kills a whole cgroup", 8.5, "normal", INK2)

# --- victims (system.slice) ---
box(74, 18, 24, 64, ec=BLUE, lw=1.8)
txt(86, 86, "system.slice", 11.5, "bold", BLUE)
txt(86, 77.5, "service user", 9.5, "normal", INK2)
box(77, 50, 18, 20, fc=SURFACE, ec=BLUE); txt(86, 63.5, "LLM", 11, "bold")
txt(86, 57, "llama.cpp, mmap weights", 8.5, "normal", INK2)
box(77, 25, 18, 18, fc=SURFACE, ec=BLUE); txt(86, 37, "monitor", 10.5, "bold")
txt(86, 30.5, "rule-based watcher", 8.5, "normal", INK2)

# --- flows ---
arrow(26.5, 50, 34.5, 50)
txt(30.5, 56, "memory\npressure", 8.5, "bold", INK2)
arrow(65.5, 50, 73.5, 50, dashed=True)
txt(69.5, 56, "selects &\nkills victim", 8.5, "bold", INK2)

fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
fig.savefig(OUT, dpi=220, bbox_inches="tight", pad_inches=0.08, facecolor="white")
print("wrote", OUT)
