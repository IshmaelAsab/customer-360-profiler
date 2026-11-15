"""Chart standards: Okabe-Ito palette, one value axis, direct labels for <= 4 series, automatic checks, save to images\\."""
from __future__ import annotations

import matplotlib
import matplotlib.pyplot as plt

from .config import ALERT, GREY, IMAGES, PALETTE

matplotlib.rcParams.update({
    "font.family": "Arial", "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": GREY, "axes.labelcolor": GREY,
    "xtick.color": GREY, "ytick.color": GREY, "axes.prop_cycle": matplotlib.cycler(color=PALETTE),
    "figure.dpi": 110, "savefig.dpi": 200, "legend.frameon": False,
})


def label_lines(ax, fmt="{:.0%}", x_offset=3):
    """Direct labels at the end of each line (use for up to 4 series; otherwise use a legend)."""
    lines = [l for l in ax.get_lines() if l.get_label() and not l.get_label().startswith("_")]
    if len(lines) > 4:
        ax.legend(loc="best")
        return
    for l in lines:
        x, y = l.get_xdata()[-1], l.get_ydata()[-1]
        ax.annotate(f"{l.get_label()} {fmt.format(y)}", (x, y), xytext=(x_offset, 0), textcoords="offset points",
                    va="center", fontsize=9, color=l.get_color())


def check_figure(fig) -> list[str]:
    """Automatic QA: every axis has a title; text inside the figure; no overlapping tick labels."""
    issues = []
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fb = fig.bbox
    for ax in fig.axes:
        if not ax.get_title() and not fig._suptitle:
            issues.append("axis without title")
        for t in ax.texts + [ax.title, ax.xaxis.label, ax.yaxis.label]:
            if t.get_text() and t.get_visible():
                bb = t.get_window_extent(renderer)
                if bb.x1 > fb.x1 + 2 or bb.x0 < fb.x0 - 2 or bb.y1 > fb.y1 + 2 or bb.y0 < fb.y0 - 2:
                    issues.append(f"clipped text: {t.get_text()[:30]}")
        labels = [l for l in ax.get_xticklabels() if l.get_text()]
        boxes = [l.get_window_extent(renderer) for l in labels]
        for a, b in zip(boxes, boxes[1:]):
            if a.overlaps(b):
                issues.append("overlapping x tick labels")
                break
    return issues


def save(fig, name: str, notebook: str) -> str:
    """Save as images\\<NN>_<name>.png after the automatic checks (issues are printed, not hidden)."""
    issues = check_figure(fig)
    if issues:
        print("FIGURE CHECK:", "; ".join(sorted(set(issues))))
    path = IMAGES / f"{notebook}_{name}.png"
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    return str(path)


__all__ = ["label_lines", "check_figure", "save", "PALETTE", "ALERT", "GREY"]
