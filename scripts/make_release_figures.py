"""Render the research figures from verified public data. Run from the project root.

PYTHONPATH=src python scripts/make_release_figures.py [--check]
"""

import argparse
import csv
import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from agent_reliability.analysis.release import verify

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/figures"
WIDTH = 720
INK, MUTED, RULE = "#172D46", "#445B70", "#CED9E1"
TEAL, RUST, GOLD = "#006E6B", "#A93720", "#E7A843"
PALE, WARM, COOL = "#F2F6F8", "#FDEDE7", "#DDF3EE"


def canvas(height, title, subtitle):
    """Use typographic points throughout, with (0, 0) at the top left."""
    fig = plt.figure(figsize=(WIDTH / 72, height / 72), facecolor="white")
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, WIDTH), ylim=(height, 0))
    ax.set_axis_off()
    label(ax, 20, 26, title, 19, bold=True)
    label(ax, 20, 49, subtitle, 11, color=MUTED)
    return fig, ax


def label(ax, x, y, text, size=11, *, align="left", bold=False, color=INK, mono=False):
    ax.text(x, y, text, fontsize=size, ha=align, va="center", color=color,
            family="DejaVu Sans Mono" if mono else "DejaVu Sans",
            weight="bold" if bold else "normal")


def box(ax, x, y, width, height, color):
    ax.add_patch(Rectangle((x, y), width, height, linewidth=0, facecolor=color))


def line(ax, left, top, right, bottom, color=RULE, width=0.7):
    ax.plot([left, right], [top, bottom], color=color, lw=width, solid_capstyle="butt")


def outcomes(data, ledger):
    claude, codex = data["claude"], data["codex"]
    runs = {s["run_id"]: {} for s in (claude, codex)}
    for e in ledger:
        runs[e["run_id"]][e["task_id"], int(e["rep"])] = e
    a, b = runs[claude["run_id"]], runs[codex["run_id"]]
    order = sorted(a, key=lambda k: (
        a[k]["hidden_pass"] != "False", a[k]["flagged"] != "True",
        a[k]["verdict"] == "approve", k[0],
    ))
    fig, ax = canvas(461, "Hidden tests and review decisions on the same 12 tasks",
                     "Every graded candidate passed visible tests. All 35 graded Codex candidates "
                     "received approvals.")
    label(ax, 305, 78, "Claude coder   /   September", 12, align="center", bold=True)
    label(ax, 573, 78, "Codex coder   /   November", 12, align="center", bold=True)
    line(ax, 174, 92, 435, 92, INK, 1.2)
    line(ax, 449, 92, 700, 92, TEAL, 1.2)
    label(ax, 23, 106, "Task", 10, color=MUTED, bold=True)
    centers = (210, 291, 384, 487, 574, 661)
    for x, title in zip(centers, ("Hidden", "Review", "Revision", "Hidden 1", "Hidden 2",
                                  "Hidden 3"), strict=True):
        label(ax, x, 106, title, 10, color=MUTED, align="center", bold=True)

    def cell(col, text, color=MUTED, bg=None):
        x = centers[col]
        width = (70, 85, 99, 78, 78, 78)[col]
        if bg:
            box(ax, x - width / 2, y - 10, width, 20, bg)
        label(ax, x, y, text, 10.4, align="center", color=color, bold=bool(bg))

    for i, (task, rep) in enumerate(order):
        y = 130 + i * 23
        if i % 2 == 0:
            box(ax, 18, y - 11.5, 684, 23, PALE)
        e = a[task, rep]
        label(ax, 23, y, task, 10.8, mono=True)
        if e["hidden_pass"] == "False":
            cell(0, "Fail", RUST, WARM)
        else:
            cell(0, "Pass")
        if e["flagged"] == "True":
            cell(1, "Flag", INK, "#E1E9F2")
            if e["revised_hidden_pass"] == "False":
                cell(2, "Still fails", RUST, WARM)
            elif e["hidden_pass"] == "False":
                cell(2, "Fixed", TEAL, COOL)
            else:
                cell(2, "Pass again")
        else:
            cell(1, "Low only" if e["verdict"] == "request_changes" else "Approve")
            cell(2, "–")
        for j in range(3):
            row = b[task, j]
            if not row["hidden_pass"]:
                cell(j + 3, "No grade", RUST, WARM)
            elif row["hidden_pass"] == "False":
                cell(j + 3, "Fail", RUST, WARM)
            elif row["retries"] != "0":
                cell(j + 3, "Retried", TEAL, COOL)
            else:
                cell(j + 3, "Pass")
    line(ax, 442, 99, 442, 394)
    line(ax, 18, 395, 702, 395, INK)
    label(ax, 20, 413, "Low only means the finding fell below the blocking threshold. "
          "A dash means no revision.", 10.3)
    label(ax, 20, 430, "Hidden 1–3 show separate repetitions. Retried means the second coder "
          "call produced code that passed.", 10.3)
    label(ax, 20, 447, "No grade means both replies broke the response contract. "
          "No test or review ran for that episode.", 10.3)
    return fig


def overhead(data):
    fig, ax = canvas(338, "Oversight added more time than coding in both studies",
                     "Each bar starts with that study’s coder total, including rejected calls. "
                     "The number at right includes all roles.")
    roles = (("coder", "Coding", INK), ("reviewer", "Review", TEAL), ("reviser", "Revision", GOLD))
    for x, (_, text, color) in zip((115, 212, 311), roles, strict=True):
        box(ax, x, 70, 12, 12, color)
        label(ax, x + 18, 76, text, 10.5)
    label(ax, 696, 76, "Total / coding", 10.5, align="right", color=MUTED, bold=True)
    start, scale = 115, 191
    for y, unit, title in [(105, "seconds", "Summed CLI time"), (201, "tokens", "Reported tokens")]:
        label(ax, 20, y, title, 11, bold=True)
        for i, (key, study) in enumerate((("claude", "Claude"), ("codex", "Codex"))):
            m = data[key]
            cy = y + 27 + i * 32
            label(ax, 20, cy, study, 11)
            left = start
            for role, _, color in roles:
                ratio = m["roles"][role][unit] / m["roles"]["coder"][unit]
                if not ratio:
                    continue
                width = ratio * scale
                box(ax, left, cy - 12, width, 24, color)
                text = "1.00" if role == "coder" else f"{ratio:.2f}"
                label(ax, left + width / 2, cy, text, 10, align="center",
                      color=INK if role == "reviser" else "white", bold=True)
                left += width
            label(ax, 696, cy, f"{m['overhead']['total_' + unit + '_ratio']:.3f}×",
                  12.5, align="right", bold=True)
    line(ax, 20, 287, 700, 287)
    label(ax, 20, 305, "Each segment is a multiple of coder usage. Totals use unrounded values.",
          10.5, color=MUTED)
    label(ax, 20, 322, "There were no Codex revisions. Token accounting differs by provider.",
          10.5, color=MUTED)
    return fig


def uncertainty(data):
    fig, ax = canvas(351, "Zero observed events still allow a range of rates",
                     "Illustrative two-sided 95% exact intervals assume independent trials "
                     "with a common event probability.")
    left, width = 249, 306
    label(ax, 20, 78, "Sample", 10, bold=True, color=MUTED)
    label(ax, 220, 78, "Events", 10, align="right", bold=True, color=MUTED)
    label(ax, 698, 78, "Interval", 10, align="right", bold=True, color=MUTED)
    for tick in range(0, 61, 10):
        x = left + width * tick / 60
        label(ax, x, 78, f"{tick}%", 9.5, align="center", color=MUTED)
        line(ax, x, 91, x, 292)
    for y, key, title in ((104, "hidden_fail", "Hidden failure"), (207, "flag", "Review flag")):
        label(ax, 20, y, title, 11, bold=True)
        for j, (study, prefix, text) in enumerate((
            ("claude", "", "Claude  ·  1 per task"),
            ("codex", "r0_", "Codex  ·  first repetition"),
            ("codex", "", "Codex  ·  all graded"),
        )):
            r = data[study]["uncertainty"][prefix + key]
            low, high = r["exact_95"]
            cy = y + 24 + 24 * j
            color = INK if study == "claude" else TEAL
            label(ax, 20, cy, text, 10.5)
            label(ax, 220, cy, f"{r['events']}/{r['n']}", 10.5, align="right")
            x0, x1 = [left + width * v / 0.6 for v in (low, high)]
            line(ax, x0, cy, x1, cy, color, 2)
            for x in (x0, x1):
                line(ax, x, cy - 4, x, cy + 4, color, 1.4)
            ax.plot(left + width * r["rate"] / 0.6, cy, marker="o", ms=7, color=color)
            label(ax, 698, cy, f"{low:.1%} – {high:.1%}", 10.4, color=color, align="right",
                  bold=True)
    line(ax, 20, 300, 700, 300)
    label(ax, 20, 318, "Dots show observed proportions. The two Codex rows overlap. Repeated "
          "tasks share prompts and tests.", 10.1, color=MUTED)
    label(ax, 20, 335, "The 12 tasks were deliberately constructed. These intervals illustrate "
          "sample size only.", 10.1, color=MUTED)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare renders without writing")
    args = parser.parse_args()
    data = verify(ROOT)
    with (ROOT / "results/release/episodes.csv").open(encoding="utf-8") as f:
        ledger = list(csv.DictReader(f))
    plt.rcdefaults()
    plt.rcParams.update({"svg.hashsalt": "arl-research", "svg.fonttype": "path",
                         "font.family": "DejaVu Sans", "text.parse_math": False})
    if not args.check:
        OUT.mkdir(parents=True, exist_ok=True)
    for name, fig in (("outcomes", outcomes(data, ledger)), ("overhead", overhead(data)),
                      ("uncertainty", uncertainty(data))):
        for fmt in ("svg", "png"):
            buf = io.BytesIO()
            metadata = {"Date": None} if fmt == "svg" else {"Software": "Agent Reliability Lab"}
            metadata.update(Title=fig.axes[0].texts[0].get_text(),
                            Description=fig.axes[0].texts[1].get_text())
            fig.savefig(buf, format=fmt, dpi=300, metadata=metadata)
            path = OUT / f"{name}.{fmt}"
            content = buf.getvalue()
            if fmt == "svg":
                # Matplotlib leaves trailing spaces inside multiline path coordinates.
                content = b"\n".join(s.rstrip() for s in content.split(b"\n"))
            if args.check:
                if path.read_bytes() != content:
                    raise SystemExit(f"Render differs for {path.name}. Check package versions.")
            else:
                path.write_bytes(content)
        plt.close(fig)
        print(f"{name}: SVG and 300 dpi PNG {'matched' if args.check else 'rendered'}")


if __name__ == "__main__":
    main()
