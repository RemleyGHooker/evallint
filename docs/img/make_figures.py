"""Draws the picture used in README.md. Needs matplotlib only:  python3 docs/img/make_figures.py

The counts are what `evallint .` printed on github.com/RemleyGHooker/vulnscan at two commits:
26282bc (before the December 2026 fixes) and 6947098 (after), counted with evallint 0.8.6.
Rerun evallint there to check them; from 0.8.7 the after commit gives one note fewer (I204 skips a
table's Before column), as the README says.
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).parent
INK, MUTED, RULE, PAPER = "#0F1B33", "#5B6781", "#D9DFEA", "#FFFFFF"
BEFORE, AFTER = "#9AA4B8", "#2F6FB3"
KINDS = ["Errors", "Warnings", "Notes"]
COUNTS = {"Before the fixes (26282bc)": [11, 7, 6], "After the fixes (6947098)": [6, 0, 2]}

fig, ax = plt.subplots(figsize=(8, 3.9), dpi=160)
fig.patch.set_facecolor(PAPER)
h = 0.34
for j, (label, vals) in enumerate(COUNTS.items()):
    color = BEFORE if j == 0 else AFTER
    for i, v in enumerate(vals):
        y = -i + (h / 2 + 0.03) * (1 if j == 0 else -1)
        ax.barh(y, v, height=h, color=color, label=label if i == 0 else None)
        ax.text(v + 0.2, y, str(v), va="center", fontsize=10, color=INK)
ax.set_yticks([0, -1, -2])
ax.set_yticklabels(KINDS, fontsize=10.5, color=INK)
ax.set_xlim(0, 13)
ax.set_xticks([])
for s in ("top", "right", "bottom"):
    ax.spines[s].set_visible(False)
ax.spines["left"].set_color(RULE)
ax.tick_params(length=0)
ax.legend(frameon=False, fontsize=9, loc="lower right", labelcolor=INK)
ax.set_title("evallint findings on the vulnscan repository", loc="left", fontsize=12, color=INK, pad=20)
ax.text(0, 1.04, "The 6 errors that remain are one thing: the writeup names pilot result files that are not committed.",
        transform=ax.transAxes, fontsize=8.5, color=MUTED)
fig.tight_layout()
fig.savefig(OUT / "vulnscan_before_after.png", facecolor=PAPER)
print("wrote", OUT / "vulnscan_before_after.png")
