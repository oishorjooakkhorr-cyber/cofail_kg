"""Thesis figures (DESCRIPTIVE): draw figures from the S38 final tables and the PW output.

Usage (from the repository root, on a clean tree):
    python scripts/50_figures.py
    python scripts/50_figures.py --tables results/reports/final --pw results/exploratory/pw_corrected/pw.json \
        --out results/reports/figures

Requested by the researcher on 2026-11-14 ("now all these results have to be represented via stats and
graphs" → "Yes build"). Not a runbook stage and not a gate input; nothing here changes a result.

What it does
* Reads only `results/reports/final/*.csv` (S38, produced by scripts/38_final_tables.py) and the corrected
  PW output (`results/exploratory/pw_corrected/pw.json`, decision log 2026-11-14 "PW — Correction").
  It never reads run records, agent inputs or the KG.
* Every plotted number comes from those files. The one number computed here is the Wilson 95% interval
  drawn around the co-failure shares of Table 3 (figure 08); it is drawn, not reported as a new result.
* Three figures are method diagrams (01 sample flow from Table 1, 02 pipeline, 03 schematic). Figure 03 is
  an illustration with invented nodes, labelled as such; it holds no data.
* Status words on every figure come from the S38 tables (DESCRIPTIVE / EXPLORATORY / NOT CLEAN …).

Outputs (write-once; a differing existing file is never overwritten): one PNG (300 dpi) and one PDF per
figure, `figure_data.json` (every plotted number), `provenance.json` (input SHA256, git commit) and
`README.md` (index with sources). Engineering conventions (documented, not protocol): light theme only
(print); categorical agent colours in a fixed order validated for colour-vision deficiency; outcome
categories use a fixed status palette and always carry a text label; PNG/PDF metadata without dates so
reruns are byte-identical.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import io
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402,F401
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------------------------------- style
INK, INK2, MUTED, GRID, BASE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
SURFACE = "#ffffff"
# categorical slots 1-4 (validated: adjacent CVD ΔE ≥ 9.1, normal-vision ΔE ≥ 22.9 on light)
AGENT_SLOTS = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100")
EXTRA = {"violet": "#6250d6", "magenta": "#e87ba4"}            # slots 7 and 5, never used for agents
GOOD, WARNING, SERIOUS, CRITICAL = "#0ca30c", "#fab219", "#ec835a", "#d03b3b"
BLUE = {100: "#cde2fb", 200: "#9ec5f4", 250: "#86b6ef", 300: "#6da7ec", 400: "#3987e5", 450: "#2a78d6",
        550: "#1c5cab", 650: "#104281", 700: "#0d366b"}
WIDTH = 6.3  # inches, A4 text width

CATEGORY_COLOUR = {"VALID_RELATION": GOOD, "SAME_WRONG_RELATION_OTHER_NEIGHBOR": SERIOUS,
                   "OTHER_WRONG": CRITICAL, "NO_ANSWER": WARNING}


def style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 8, "axes.titlesize": 9, "axes.labelsize": 8,
        "axes.edgecolor": BASE, "axes.labelcolor": INK2, "axes.titlecolor": INK, "axes.titleweight": "bold",
        "axes.titlelocation": "left", "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": False, "grid.color": GRID, "grid.linewidth": 0.6, "xtick.color": INK2,
        "ytick.color": INK2, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5, "legend.fontsize": 7.5,
        "legend.frameon": False, "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE, "pdf.fonttype": 42, "svg.hashsalt": "cofail", "lines.linewidth": 2,
    })


def metric_label(m: str) -> str:
    """'CF3^{Q,H1}' → mathtext; 'CF3^Q grounded' → mathtext + ' grounded'; other names unchanged."""
    hit = re.match(r"^(CF[34])\^(?:\{([^}]*)\}|(\w+))(.*)$", m)
    if not hit:
        return m
    sup = hit.group(2) or hit.group(3)
    return rf"$\mathrm{{{hit.group(1)}}}^{{{sup}}}$" + hit.group(4)


def wilson(y: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Wilson score interval for y events in n (drawing aid for figure 08)."""
    if n <= 0:
        raise ValueError("n must be positive")
    p = y / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def num(x: str) -> float:
    return float(x)


def inum(x: str) -> int:
    return int(float(x))


# ------------------------------------------------------------------------------------------- inputs
class Tables:
    """CSV rows by table name (without .csv) plus the PW json; `used` records what was read."""

    def __init__(self, tables: dict[str, list[dict]], pw: dict | None = None):
        self.tables, self.pw_data, self.used = tables, pw, set()

    @classmethod
    def load(cls, folder: Path, pw_path: Path) -> "Tables":
        tables = {}
        for p in sorted(folder.glob("*.csv")):
            with p.open(encoding="utf-8", newline="") as h:
                tables[p.stem] = list(csv.DictReader(h))
        pw = json.loads(pw_path.read_text(encoding="utf-8")) if pw_path.exists() else None
        return cls(tables, pw)

    def csv(self, name: str) -> list[dict]:
        if name not in self.tables:
            raise KeyError(f"table {name}.csv not found")
        self.used.add(name)
        return self.tables[name]

    def pw(self) -> dict:
        if self.pw_data is None:
            raise KeyError("PW output not found")
        self.used.add("pw")
        return self.pw_data


def where(rows: list[dict], **conds) -> list[dict]:
    """Rows whose columns equal the given values; a double underscore in a keyword stands for a space."""
    out = [r for r in rows if all(r[k.replace("__", " ")] == v for k, v in conds.items())]
    return out


def one(rows: list[dict], **conds) -> dict:
    hit = where(rows, **conds)
    if len(hit) != 1:
        raise ValueError(f"expected one row for {conds}, found {len(hit)}")
    return hit[0]


def per_agent(rows: list[dict]) -> list[dict]:
    """Rows of the four agents (the S38 tables add an 'All agents' row)."""
    return [r for r in rows if r["Agent"] != "All agents"]


def relation_type_rows(t: Tables) -> list[dict]:
    """Rows of Table 1a, one per relation type (the S38 table ends with a 'Total' row)."""
    return [r for r in t.csv("table01a_relation_types") if r["Relation type"] != "Total"]


def agent_order(t: Tables) -> list[str]:
    return [r["Agent"] for r in per_agent(where(t.csv("table02a_episode_status"), Split="All"))]


def agent_colours(agents: list[str]) -> dict[str, str]:
    if len(agents) > len(AGENT_SLOTS):
        raise ValueError("more agents than validated colour slots")
    return dict(zip(agents, AGENT_SLOTS))


# ------------------------------------------------------------------------------------------- helpers
def new(h: float, ncols: int = 1, nrows: int = 1, **kw):
    fig, ax = plt.subplots(nrows, ncols, figsize=(WIDTH, h), layout="constrained", **kw)
    return fig, ax


def footer(fig, text: str) -> None:
    fig.text(0.0, -0.01, text, ha="left", va="top", fontsize=6.5, color=MUTED, wrap=True)


def box(ax, x, y, w, h, text, face="#f4f3ef", edge=BASE, size=7.5, weight="normal", colour=INK):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.01,rounding_size=0.015",
                                facecolor=face, edgecolor=edge, linewidth=0.8))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size, color=colour,
            weight=weight, linespacing=1.3)


def arrow(ax, a, b, colour=INK2, text=None, rad=0.0, style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle=style, mutation_scale=9, color=colour, linewidth=1.1,
                                 connectionstyle=f"arc3,rad={rad}", linestyle=ls, shrinkA=2, shrinkB=2))
    if text:
        ax.text((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, text, fontsize=6.8, color=colour, ha="center",
                va="center", backgroundcolor=SURFACE)


def hbar_stack(ax, labels, parts, colours, names, total=None, annotate=True):
    """Horizontal stacked bars, 1px surface gaps between segments."""
    for i, lab in enumerate(labels):
        left = 0
        for name, colour in zip(names, colours):
            v = parts[name][i]
            if v:
                ax.barh(i, v, left=left, color=colour, height=0.62, edgecolor=SURFACE, linewidth=1)
            left += v
    ax.set_yticks(range(len(labels)), labels)
    ax.invert_yaxis()
    ax.xaxis.grid(True)
    ax.set_axisbelow(True)


def clean_axis(ax, x=True, y=True):
    if not x:
        ax.set_xticks([])
        ax.spines["bottom"].set_visible(False)
    if not y:
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)


# ------------------------------------------------------------------------------------------- figures
# Each figure: extract(t) -> JSON-serialisable data; draw(data) -> matplotlib figure.

def x01(t):
    rel = relation_type_rows(t)
    inc = {r["Item"]: inum(r["Queries"]) for r in t.csv("table01g_inclusion")}
    passed = [r for r in rel if r["Gate D1"] == "PASS"]
    return {"biohopr_rows": sum(inum(r["BioHopR rows"]) for r in rel), "relation_types": len(rel),
            "relation_types_pass": len(passed),
            "rows_in_failed_types": sum(inum(r["BioHopR rows"]) for r in rel if r["Gate D1"] != "PASS"),
            "validated": sum(inum(r["Queries validated"]) for r in passed),
            "inconsistent": inc["INCONSISTENT"], "leaky": inc["LEAKY_QUESTION"], "saturated": inc["SATURATED"],
            "excluded": inc["Excluded (any of the above; counts above may overlap)"],
            "primary": inc["Primary population"], "pilot": inc["Sampled: pilot"],
            "expansion": inc["Sampled: expansion"]}


def d01(d):
    fig, ax = new(3.6)
    ax.set_xlim(0, 1), ax.set_ylim(0, 1), ax.axis("off")
    w, h, x = 0.42, 0.13, 0.06
    steps = [(0.84, f"BioHopR 2-hop questions\n{d['biohopr_rows']:,} rows · {d['relation_types']} relation types"),
             (0.60, f"Relation types passing Gate D1\n{d['relation_types_pass']} types · "
                    f"{d['validated']:,} questions validated"),
             (0.36, f"Primary population (protocol §7.2)\n{d['primary']:,} questions"),
             (0.06, f"Results of record: {d['pilot'] + d['expansion']} questions\n"
                    f"pilot {d['pilot']} + expansion {d['expansion']} (§8 stratified draw)")]
    for i, (y, txt) in enumerate(steps):
        box(ax, x, y, w, h, txt, face=BLUE[100] if i == 3 else "#f4f3ef", weight="bold" if i == 3 else "normal")
        if i:
            arrow(ax, (x + w / 2, steps[i - 1][0]), (x + w / 2, y + h))
    side = 0.58
    box(ax, side, 0.715, 0.38, 0.09, f"Relation types failing Gate D1\n{d['rows_in_failed_types']:,} rows",
        face=SURFACE, colour=INK2, size=7)
    arrow(ax, (x + w, 0.845), (side, 0.76), colour=MUTED)
    box(ax, side, 0.43, 0.38, 0.16, f"Excluded: {d['excluded']} questions\nINCONSISTENT {d['inconsistent']} · "
        f"LEAKY_QUESTION {d['leaky']}\nSATURATED {d['saturated']} (counts may overlap)",
        face=SURFACE, colour=INK2, size=7)
    arrow(ax, (x + w, 0.60), (side, 0.51), colour=MUTED)
    ax.set_title("Question selection: from BioHopR to the 500 questions of record", loc="left")
    footer(fig, "Source: S38 Table 1 (table01a_relation_types.csv, table01g_inclusion.csv). Protocol §5, §7.1, "
                "§7.2, §8.")
    return fig


def x02(t):
    return {"agents": agent_order(t)}


def d02(d):
    fig, ax = new(3.3)
    ax.set_xlim(-0.01, 1.01), ax.set_ylim(0, 1), ax.axis("off")
    h = 0.2
    top = [(0.00, "BioHopR question\n(text only; §9.3)"),
           (0.255, "4 local agents, run\nindependently\n(no shared memory)"),
           (0.51, "PrimeKG tools\ninspect_entity,\nget_neighbors (§10)"),
           (0.765, "Episode record\nanswers + full\ntool trace (§19)")]
    for x, txt in top:
        box(ax, x, 0.68, 0.225, h, txt)
    for (x1, _), (x2, _) in zip(top, top[1:]):
        arrow(ax, (x1 + 0.225, 0.78), (x2, 0.78))
    ax.text(0.3675, 0.63, "  ".join(d["agents"]), ha="center", fontsize=6.5, color=MUTED)
    bottom = [(0.00, "Label A (§13)\nanswer vs\nanswer key"), (0.255, "Label B (§14)\nanswer path in\ntrace graph"),
              (0.51, "Co-failure (§16)\n≥ 3 / all 4 agents share\nan OFF_QUESTION answer"),
              (0.765, "Chance baselines (§17)\n→ Gates D5–D8\n(decision_rules.md)")]
    for x, txt in bottom:
        box(ax, x, 0.22, 0.225, h, txt, face=BLUE[100] if x >= 0.51 else "#f4f3ef")
    arrow(ax, (0.8775, 0.68), (0.1125, 0.42), colour=INK2, rad=-0.08)
    for (x1, _), (x2, _) in zip(bottom, bottom[1:]):
        arrow(ax, (x1 + 0.225, 0.32), (x2, 0.32))
    ax.text(0.0, 0.08, "Phase 2 (§21): query-local graph surgery hides one (node, label) pair and the same "
            "questions are run again.\nExploratory analyses (§20): B1, B2, B5, B6, RP, IC, PW.",
            fontsize=7, color=INK2, va="center")
    ax.set_title("Pipeline: one episode = one question × one agent", loc="left")
    footer(fig, "Diagram of protocol §9–§21. Agents never receive gold answers, bridges or another agent's "
                "output (§9.3).")
    return fig


def x03(t):
    return {"illustration": True}


def d03(d):
    fig, (ax, ax2) = new(3.0, ncols=2, gridspec_kw={"width_ratios": [1.35, 1]})
    ax.set_xlim(-0.05, 1.05), ax.set_ylim(-0.1, 1.05), ax.axis("off")
    nodes = {"s": (0.05, 0.5), "b": (0.45, 0.85), "t": (0.92, 0.85), "u": (0.45, 0.42), "x": (0.92, 0.42),
             "y": (0.92, 0.02)}
    names = {"s": "s\nsource", "b": "b\nbridge", "t": "t\ntarget", "u": "u", "x": "x\nwrong", "y": "y\nwrong"}
    arrow(ax, nodes["s"], nodes["b"], colour=GOOD, text="R1")
    arrow(ax, nodes["b"], nodes["t"], colour=GOOD, text="R2")
    arrow(ax, nodes["s"], nodes["u"], colour=INK2, text="R1")
    arrow(ax, nodes["u"], nodes["x"], colour=CRITICAL, text="off-label use\n(label ∉ R2)")
    arrow(ax, nodes["s"], nodes["y"], colour=SERIOUS, text="SHORTCUT\n(1 step)", rad=0.15)
    for k, (x, y) in nodes.items():
        ax.add_patch(plt.Circle((x, y), 0.055, facecolor=SURFACE, edgecolor=INK2, linewidth=1, zorder=3))
        ax.text(x, y, names[k].split("\n")[0], ha="center", va="center",
                fontsize=8, weight="bold", zorder=4)
        if "\n" in names[k]:
            ax.text(x, y - 0.1, names[k].split("\n")[1], ha="center", va="top", fontsize=6.5, color=MUTED)
    ax.set_title("A. Correct 2-hop route and two failure routes", loc="left")
    agents, ents = ["Agent 1", "Agent 2", "Agent 3", "Agent 4"], ["x₁", "x₂", "x₃"]
    wrong = {(0, 1), (1, 1), (2, 1), (2, 2), (3, 0)}
    for i in range(4):
        for j in range(3):
            hit = (i, j) in wrong
            ax2.add_patch(plt.Rectangle((j + 0.06, i + 0.06), 0.88, 0.88, facecolor=CRITICAL if hit else "#f4f3ef",
                                        edgecolor=SURFACE))
            if hit:
                ax2.text(j + 0.5, i + 0.5, "✕", ha="center", va="center", color=SURFACE, fontsize=9)
    ax2.set_xlim(0, 3), ax2.set_ylim(4, 0)
    ax2.set_xticks([0.5, 1.5, 2.5], ents), ax2.set_yticks([0.5, 1.5, 2.5, 3.5], agents)
    ax2.tick_params(length=0)
    for s in ax2.spines.values():
        s.set_visible(False)
    ax2.set_title("B. CF3 on one question", loc="left")
    ax2.set_xlabel("x₂ is an OFF_QUESTION answer of 3 agents → CF3 = 1, CF4 = 0", fontsize=6.8, color=INK2)
    footer(fig, "Illustration with invented nodes (not data). Co-failure as defined in protocol §16.1; "
                "wrong-turn and SHORTCUT events as in §16.3.")
    return fig


def x04(t):
    rows = [r for r in relation_type_rows(t) if r["Gate D1"] == "PASS" and r["Primary population"]]
    out = [{"relation_type": r["Relation type"], "population": inum(r["Primary population"]),
            "sample": inum(r["Pilot"]) + inum(r["Expansion"])} for r in rows]
    return {"rows": sorted(out, key=lambda r: (-r["population"], r["relation_type"]))}


def d04(d):
    rows = d["rows"]
    fig, (a, b) = new(0.32 * len(rows) + 1.0, ncols=2, sharey=True)
    labels = [r["relation_type"] for r in rows]
    y = range(len(rows))
    a.barh(y, [r["population"] for r in rows], color=BLUE[300], height=0.62)
    b.barh(y, [r["sample"] for r in rows], color=BLUE[550], height=0.62)
    for i, r in enumerate(rows):
        a.text(r["population"], i, f" {r['population']:,}", va="center", fontsize=6.8, color=INK2)
        b.text(r["sample"], i, f" {r['sample']}  ({r['sample'] / r['population']:.1%})", va="center",
               fontsize=6.8, color=INK2)
    a.set_yticks(list(y), labels), a.invert_yaxis()
    for ax, title in ((a, "Primary population (7,176)"), (b, "Sample of record (500), share sampled")):
        ax.set_title(title, loc="left"), ax.xaxis.grid(True), ax.set_axisbelow(True)
        ax.set_xlim(0, ax.get_xlim()[1] * 1.3)
    a.set_xlabel("questions"), b.set_xlabel("questions")
    fig.suptitle("Questions per relation type: population and sample", x=0.0, ha="left", weight="bold",
                 fontsize=9)
    footer(fig, "Source: S38 Table 1 (table01a_relation_types.csv); sample = pilot + expansion. The draw is "
                "stratified by relation type × bridge multiplicity (§8), so shares differ by stratum.")
    return fig


def x05(t):
    rows = per_agent(where(t.csv("table02a_episode_status"), Split="All"))
    cols = ["SUCCESS", "PARSE_FAIL", "ERROR", "TIMEOUT"]
    return {"agents": [r["Agent"] for r in rows], "episodes": [inum(r["Episodes"]) for r in rows],
            **{c: [inum(r[c]) for r in rows] for c in cols}}


def d05(d):
    fig, ax = new(2.1)
    names, colours = ["SUCCESS", "PARSE_FAIL", "ERROR", "TIMEOUT"], [GOOD, SERIOUS, CRITICAL, WARNING]
    hbar_stack(ax, d["agents"], d, colours, names)
    for i, _ in enumerate(d["agents"]):
        fails = ", ".join(f"{d[n][i]} {n}" for n in names[1:] if d[n][i])
        ax.text(d["episodes"][i] + 4, i, f"{d['SUCCESS'][i]} SUCCESS" + (f" · {fails}" if fails else ""),
                va="center", fontsize=6.8, color=INK2)
    ax.set_xlim(0, max(d["episodes"]) * 1.42)
    ax.set_xlabel("episodes (500 questions per agent; latest attempt)")
    ax.set_title("Episode status per agent", loc="left")
    footer(fig, "Source: S38 Table 2 (table02a_episode_status.csv, Split = All). Technical failures are "
                "PARSE_FAIL, ERROR and TIMEOUT (protocol §9.5).")
    return fig


def x06(t):
    agents = agent_order(t)
    la = {r["Agent"]: r for r in where(t.csv("table02d_label_a"), Split="All")}
    cats = ["GOLD", "ALT_VALID", "GOLD_BRIDGE_EXTRA", "OFF_QUESTION", "UNRESOLVED"]
    ratio = t.csv("table02f_ratio_metrics")
    metrics = ["Question-valid precision", "Benchmark P", "Benchmark R", "Benchmark F1"]
    m = {a: {k: {"mean": num(one(ratio, Split="All", Agent=a, Metric=k)["Mean of per-episode values"]),
                 "pooled": num(one(ratio, Split="All", Agent=a, Metric=k)["Pooled ratio"])} for k in metrics}
         for a in agents}
    return {"agents": agents, "answers": {a: inum(la[a]["Answers"]) for a in agents},
            "label_a": {a: {c: inum(la[a][c]) for c in cats} for a in agents}, "metrics": metrics, "ratios": m}


def d06(d):
    fig, (a, b) = new(2.9, ncols=2, gridspec_kw={"width_ratios": [1, 1.1]})
    agents, col = d["agents"], agent_colours(d["agents"])
    cats = ["GOLD", "ALT_VALID", "GOLD_BRIDGE_EXTRA", "OFF_QUESTION", "UNRESOLVED"]
    colours = [BLUE[550], BLUE[250], BLUE[100], CRITICAL, MUTED]
    shares = {c: [d["label_a"][ag][c] / d["answers"][ag] for ag in agents] for c in cats}
    hbar_stack(a, agents, shares, colours, cats)
    for i, ag in enumerate(agents):
        a.text(1.01, i, f"{shares['OFF_QUESTION'][i]:.1%}", va="center", fontsize=6.8, color=CRITICAL)
    a.set_xlim(0, 1.12), a.set_xlabel("share of answers")
    a.set_title("A. Label A of every answer", loc="left")
    a.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in colours[:4]], cats[:4], loc="upper center",
             bbox_to_anchor=(0.5, -0.22), ncol=2, fontsize=6.5)
    mets = d["metrics"]
    for j, ag in enumerate(agents):
        off = (j - 1.5) * 0.17
        ys = [i + off for i in range(len(mets))]
        b.scatter([d["ratios"][ag][m]["mean"] for m in mets], ys, s=22, color=col[ag], zorder=3, label=ag)
        b.scatter([d["ratios"][ag][m]["pooled"] for m in mets], ys, s=22, facecolor=SURFACE, edgecolor=col[ag],
                  linewidth=1.2, zorder=3)
    b.set_yticks(range(len(mets)), mets), b.invert_yaxis(), b.set_xlim(0, 1.02)
    b.xaxis.grid(True), b.set_axisbelow(True), b.set_xlabel("value")
    b.set_title("B. Ratio metrics (● mean per episode, ○ pooled)", loc="left", fontsize=8)
    b.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=2, fontsize=6.5)
    footer(fig, "Source: S38 Table 2 (table02d_label_a.csv, table02f_ratio_metrics.csv; Split = All). "
                "Label A: protocol §13; ratio metrics: §15.")
    return fig


def x07(t):
    rows = per_agent(where(t.csv("table02b_hop1_status"), Split="All"))
    cols = ["H1_CLEAN", "H1_MIXED", "H1_WRONG", "H1_NONE"]
    return {"agents": [r["Agent"] for r in rows], "episodes": [inum(r["Episodes"]) for r in rows],
            **{c: [inum(r[c]) for r in rows] for c in cols}}


def d07(d):
    fig, ax = new(2.1)
    names, colours = ["H1_CLEAN", "H1_MIXED", "H1_WRONG", "H1_NONE"], [GOOD, WARNING, CRITICAL, MUTED]
    hbar_stack(ax, d["agents"], d, colours, names)
    for i, _ in enumerate(d["agents"]):
        rest = ", ".join(f"{d[n][i]} {n}" for n in names[1:] if d[n][i])
        ax.text(d["episodes"][i] + 4, i, f"{d['H1_CLEAN'][i]} H1_CLEAN" + (f" · {rest}" if rest else ""),
                va="center", fontsize=6.8, color=INK2)
    ax.set_xlim(0, max(d["episodes"]) * 1.55), ax.set_xlabel("episodes")
    ax.set_title("Hop-1 status per agent (did the agent take a correct first step?)", loc="left")
    footer(fig, "Source: S38 Table 2 (table02b_hop1_status.csv, Split = All). Hop-1 status: protocol §14.3.")
    return fig


COFAIL_ORDER = ["CF3^Q", "CF4^Q", "CF3^Q grounded", "CF4^Q grounded", "CF3^{Q,H1}", "CF4^{Q,H1}", "CF3^BH",
                "CF4^BH", "PCF_REL3", "PCF_REL4", "PCF_NODE3", "PCF_NODE4", "PCF_SHORTCUT3"]


def x08(t):
    rows = {r["Metric"]: r for r in t.csv("table03a_cofailure_totals")}
    out = []
    for m in COFAIL_ORDER:
        y, n = inum(rows[m]["All: queries flagged"]), inum(rows[m]["All: queries"])
        lo, hi = wilson(y, n)
        out.append({"metric": m, "flagged": y, "queries": n, "share": y / n, "wilson95": [lo, hi]})
    return {"rows": out}


def d08(d):
    rows = d["rows"]
    fig, ax = new(3.6)
    group = {"CF3^BH": 1, "CF4^BH": 1}
    y, ticks, pos = 0, [], []
    for i, r in enumerate(rows):
        if i and (r["metric"].startswith("PCF") != rows[i - 1]["metric"].startswith("PCF")
                  or group.get(r["metric"]) != group.get(rows[i - 1]["metric"])):
            y += 0.7
        pos.append(y)
        ticks.append(metric_label(r["metric"]))
        y += 1
    for p, r in zip(pos, rows):
        lo, hi = r["wilson95"]
        primary = r["metric"] == "CF3^{Q,H1}"
        colour = BLUE[650] if primary else BLUE[450]
        ax.plot([lo * 100, hi * 100], [p, p], color=colour, linewidth=2, solid_capstyle="round")
        ax.scatter(r["share"] * 100, p, s=34 if primary else 24, color=colour, zorder=3,
                   edgecolor=SURFACE, linewidth=1.2)
        ax.text(hi * 100 + 0.25, p, f"{r['flagged']}/{r['queries']}", va="center", fontsize=6.8, color=INK2)
    ax.set_yticks(pos, ticks), ax.invert_yaxis()
    ax.xaxis.grid(True), ax.set_axisbelow(True), ax.set_xlim(0, None)
    ax.set_xlabel("questions flagged (%), with Wilson 95% interval")
    ax.set_title("Co-failure across the 500 questions of record (D7 DESCRIPTIVE)", loc="left")
    footer(fig, "Source: S38 Table 3 (table03a_cofailure_totals.csv, all queries). Definitions: protocol "
                "§16.1–16.3; bold dot = " + metric_label("CF3^{Q,H1}") + ". Intervals drawn here for reading only; not a gate input.")
    return fig


def x09(t):
    rows = where(t.csv("table03d_chance_baselines"), View="All queries")
    return {"rows": [{"null": r["Null"], "version": r["Version"], "observed": inum(r["Observed total"]),
                      "null_mean": num(r["Null mean"]), "null_median": num(r["Null median"]),
                      "null_p95": num(r["Null p95"]), "p": num(r["p"]),
                      "above_p95": r["Observed above p95"] == "True"} for r in rows]}


def d09(d):
    rows = d["rows"]
    fig, ax = new(2.8)
    for i, r in enumerate(rows):
        ax.plot([0, r["null_p95"]], [i, i], color=BLUE[200], linewidth=6, solid_capstyle="butt", zorder=1)
        ax.scatter(r["null_mean"], i, marker="|", s=140, color=BLUE[650], zorder=2, linewidth=2)
        ax.scatter(r["observed"], i, s=40, color=INK, zorder=3, edgecolor=SURFACE, linewidth=1.2)
        ax.text(max(r["observed"], r["null_p95"]) + 0.3, i,
                f"observed {r['observed']} · null mean {r['null_mean']:.2f} · p = {r['p']:.2f}",
                va="center", fontsize=6.8, color=INK2)
    ax.set_yticks(range(len(rows)), [f"{r['null']}, {r['version']}" for r in rows]), ax.invert_yaxis()
    ax.set_xlim(0, max(max(r["observed"], r["null_p95"]) for r in rows) * 2.1)
    ax.xaxis.grid(True), ax.set_axisbelow(True), ax.set_xlabel("questions with co-failure (count)")
    ax.legend(handles=[plt.Line2D([], [], color=BLUE[200], linewidth=6, label="0 to null 95th percentile"),
                       plt.Line2D([], [], color=BLUE[650], marker="|", linestyle="", markersize=10,
                                  markeredgewidth=2, label="null mean"),
                       plt.Line2D([], [], color=INK, marker="o", linestyle="", label="observed")],
              loc="upper center", bbox_to_anchor=(0.5, -0.3), ncol=3, fontsize=6.5)
    ax.set_title("Observed co-failure vs chance (10,000 null trials each)", loc="left")
    footer(fig, "Source: S38 Table 3 (table03d_chance_baselines.csv, all queries). Nulls N1, N1-H1, N2: protocol "
                "§17. No observed total lies above its null 95th percentile.")
    return fig


def x10(t):
    agents = agent_order(t)
    rows = where(t.csv("table03c_pairwise_agreement"), View="All queries")
    cells = [{"i": r["Agent i"], "j": r["Agent j"], "intersecting": inum(r["Intersecting"]),
              "both": inum(r["Both non-empty"]),
              "agreement": None if r["Agreement"] in ("", "NA") else num(r["Agreement"])} for r in rows]
    return {"agents": agents, "cells": cells}


def d10(d):
    agents = d["agents"]
    n = len(agents)
    fig, ax = new(3.2)
    ramp = [BLUE[k] for k in (100, 200, 300, 450, 550, 650)]
    ax.set_xlim(0, n), ax.set_ylim(n, 0)
    for c in d["cells"]:
        i, j = agents.index(c["i"]), agents.index(c["j"])
        for (a, b) in ((i, j), (j, i)):
            v = c["agreement"]
            face = "#f4f3ef" if v is None else ramp[min(int(v * len(ramp)), len(ramp) - 1)]
            ax.add_patch(plt.Rectangle((b + 0.03, a + 0.03), 0.94, 0.94, facecolor=face, edgecolor=SURFACE))
            txt = "NA" if v is None else f"{v:.2f}"
            ink = SURFACE if v is not None and v >= 0.5 else INK
            ax.text(b + 0.5, a + 0.45, txt, ha="center", va="center", fontsize=8.5, weight="bold", color=ink)
            ax.text(b + 0.5, a + 0.7, f"{c['intersecting']}/{c['both']}", ha="center", va="center",
                    fontsize=6.5, color=ink)
    for k in range(n):
        ax.add_patch(plt.Rectangle((k + 0.03, k + 0.03), 0.94, 0.94, facecolor=SURFACE, edgecolor=GRID))
    ax.set_xticks([k + 0.5 for k in range(n)], agents, rotation=20, ha="right")
    ax.set_yticks([k + 0.5 for k in range(n)], agents), ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_aspect("equal")
    ax.set_title("Pairwise error agreement (§16.4)", loc="left")
    footer(fig, "Source: S38 Table 3 (table03c_pairwise_agreement.csv, all queries). Cell: agreement, then "
                "queries where the wrong-answer sets intersect / queries where both are non-empty (§16.4).")
    return fig


def x11(t):
    rows = where(t.csv("table03e_cofailure_by_stratum"), View="All queries", Stratum="Relation type")
    return {"rows": [{"relation_type": r["Value"], "queries": inum(r["Queries"]), "CF3^Q": inum(r["CF3^Q"]),
                      "CF3^{Q,H1}": inum(r["CF3^{Q,H1}"]), "CF4^Q": inum(r["CF4^Q"])} for r in rows]}


def d11(d):
    rows = d["rows"]
    fig, ax = new(0.3 * len(rows) + 1.1)
    mets, colours = ["CF3^Q", "CF3^{Q,H1}", "CF4^Q"], [BLUE[300], BLUE[550], BLUE[700]]
    for k, (m, c) in enumerate(zip(mets, colours)):
        ax.barh([i + (k - 1) * 0.24 for i in range(len(rows))], [r[m] for r in rows], height=0.22, color=c,
                label=metric_label(m), edgecolor=SURFACE, linewidth=0.8)
        for i, r in enumerate(rows):
            ax.text(r[m] + 0.04, i + (k - 1) * 0.24, str(r[m]), va="center", fontsize=5.8, color=INK2)
    ax.set_yticks(range(len(rows)), [f"{r['relation_type']}  (n = {r['queries']})" for r in rows])
    ax.invert_yaxis(), ax.xaxis.grid(True), ax.set_axisbelow(True)
    ax.set_xlabel("questions flagged (count)")
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.legend(loc="lower right")
    ax.set_title("Where co-failures occur: by relation type", loc="left")
    footer(fig, "Source: S38 Table 3 (table03e_cofailure_by_stratum.csv, all queries). Counts, not rates: "
                "most relation types have no flagged question.")
    return fig


REASONS = ["SHORTCUT", "WRONG_RELATION_HOP1", "WRONG_RELATION_HOP2", "WRONG_BRIDGE_TYPE", "WRONG_TARGET_TYPE",
           "WRONG_HOP_COUNT"]


def x12(t):
    rows = t.csv("table04b_reason_codes_by_agent")
    return {"agents": [r["Agent"] for r in rows], "path_invalid": [inum(r["PATH_INVALID answers"]) for r in rows],
            "codes": REASONS, "counts": [[inum(r[f"{c} (primary)"]) for c in REASONS] for r in rows]}


def d12(d):
    fig, ax = new(2.5)
    agents, codes, counts = d["agents"], d["codes"], d["counts"]
    top = max(max(r) for r in counts) or 1
    ramp = [BLUE[k] for k in (100, 200, 300, 450, 550, 650)]
    for i, row in enumerate(counts):
        for j, v in enumerate(row):
            face = "#f4f3ef" if v == 0 else ramp[min(int(v / top * (len(ramp) - 1) + 0.999), len(ramp) - 1)]
            ax.add_patch(plt.Rectangle((j + 0.03, i + 0.05), 0.94, 0.9, facecolor=face, edgecolor=SURFACE))
            ax.text(j + 0.5, i + 0.5, f"{v:,}", ha="center", va="center", fontsize=7.5,
                    color=SURFACE if v / top > 0.45 else INK)
    ax.set_xlim(0, len(codes)), ax.set_ylim(len(agents), 0)
    ax.set_xticks([j + 0.5 for j in range(len(codes))], [c.replace("_", "_\n", 1) for c in codes], fontsize=6.5)
    ax.set_yticks([i + 0.5 for i in range(len(agents))],
                  [f"{a}\n({p:,} PATH_INVALID)" for a, p in zip(agents, d["path_invalid"])], fontsize=6.8)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("Why answer paths were invalid: reason codes on the primary path", loc="left")
    footer(fig, "Source: S38 Table 4 (table04b_reason_codes_by_agent.csv, primary path). One answer can carry "
                "more than one code, so a row does not add up to its PATH_INVALID count (protocol §14.2, §15).")
    return fig


def x13(t):
    agents = agent_order(t)
    rows = t.csv("table04d_flagged_query_mechanisms")
    return {"agents": agents, "rows": [
        {"query": r["Query"], "relation_type": r["Relation type"], "mechanism": r["Mechanism"],
         "u_name": r["u name"], "r": r["r"], "step": inum(r["Step"]), "h1": inum(r["CF3^{Q,H1}"]),
         "sno": r["SOURCE_NAME_OVERLAP"] == "True", "holders": r["Holder agents"].split(";")} for r in rows]}


def d13(d):
    agents, rows = d["agents"], d["rows"]
    fig, ax = new(0.33 * len(rows) + 1.2)
    mech = {"WRONG_TURN_HOP2": EXTRA["violet"], "SHORTCUT": EXTRA["magenta"]}
    for i, r in enumerate(rows):
        for j, a in enumerate(agents):
            hit = a in r["holders"]
            ax.add_patch(plt.Rectangle((j + 0.04, i + 0.08), 0.92, 0.84, edgecolor=SURFACE,
                                       facecolor=mech.get(r["mechanism"], INK2) if hit else "#f4f3ef"))
            if hit:
                ax.text(j + 0.5, i + 0.5, "●", ha="center", va="center", color=SURFACE, fontsize=7)
        note = f"{r['mechanism']}: '{r['r']}' at {r['u_name']} (step {r['step']})"
        note += "" if r["h1"] else " · not hop-1-clean"
        note += " · SOURCE_NAME_OVERLAP" if r["sno"] else ""
        ax.text(len(agents) + 0.15, i + 0.5, note, va="center", fontsize=6.5, color=INK2)
    ax.set_xlim(0, len(agents) + 3.9), ax.set_ylim(len(rows), 0)
    ax.set_xticks([j + 0.5 for j in range(len(agents))], [a.replace("-", "\n", 1) for a in agents], fontsize=6)
    ax.xaxis.tick_top()
    ax.set_yticks([i + 0.5 for i in range(len(rows))], [r["query"] for r in rows]), ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in mech.values()], list(mech), loc="upper right",
              bbox_to_anchor=(1.0, -0.01), ncol=2, fontsize=6.5)
    ax.set_title(r"The 8 questions with $\mathrm{CF3}^{Q}$ = 1: which agents shared the wrong answer, and why",
                 loc="left", fontsize=8.5)
    footer(fig, "Source: S38 Table 4 (table04d_flagged_query_mechanisms.csv). Filled cell = holder agent of the "
                "shared feature chosen by the §21 candidate rule.")
    return fig


def x14(t):
    hold = t.csv("table05c_displacement_per_holder")
    rec = t.csv("table05b_recovery_no_answer")
    ba = t.csv("table05a_cofailure_before_after")
    mech = {r["Case"]: r["Mechanism"] for r in ba}
    cf = {r["Case"]: [inum(r["Before"]), inum(r["After treatment"])] for r in ba if r["Metric"] == "CF3^Q"}
    return {
        "holders": [{"case": r["Case"], "holder": r["Holder"],
                     "before_valid": inum(r["Before: VALID_RELATION answers"]),
                     "before_other_wrong": inum(r["Before: OTHER_WRONG answers"]),
                     "after_status": r["After: status"], "after": r["After: category"] or None,
                     "repeat_status": r["repeat_v1: status"], "repeat": r["repeat_v1: category"] or None}
                    for r in hold],
        "cases": [{"case": r["Case"], "mechanism": mech[r["Case"]], "holders": len(r["Holders"].split(";")),
                   "recovered_after": inum(r["Recovered after"]), "success_after": inum(r["Holders with SUCCESS after"]),
                   "recovered_repeat": inum(r["Recovered, repeat_v1 reference"]),
                   "success_repeat": inum(r["Holders with SUCCESS, repeat_v1"]), "cf3": cf[r["Case"]]}
                  for r in rec]}


def _tile(ax, x, y, cat, status, w=0.92):
    if cat is None:
        ax.add_patch(plt.Rectangle((x + 0.04, y + 0.08), w, 0.84, facecolor="#f4f3ef", edgecolor=SURFACE,
                                   hatch="////"))
        ax.text(x + 0.5, y + 0.5, f"{status}\n(excluded)", ha="center", va="center", fontsize=5.8, color=INK2)
        return
    ax.add_patch(plt.Rectangle((x + 0.04, y + 0.08), w, 0.84, facecolor=CATEGORY_COLOUR[cat], edgecolor=SURFACE))
    ax.text(x + 0.5, y + 0.5, {"VALID_RELATION": "✓ VALID", "OTHER_WRONG": "✕ OTHER_WRONG",
                               "SAME_WRONG_RELATION_OTHER_NEIGHBOR": "✕ SAME_REL.",
                               "NO_ANSWER": "– NO_ANSWER"}[cat],
            ha="center", va="center", fontsize=5.0, color=INK if cat == "NO_ANSWER" else SURFACE, weight="bold")


def d14(d):
    hs, cases = d["holders"], d["cases"]
    fig, (a, b) = new(0.25 * len(hs) + 1.5, ncols=2, gridspec_kw={"width_ratios": [2.0, 1]})
    for i, h in enumerate(hs):
        a.add_patch(plt.Rectangle((0.04, i + 0.08), 0.92, 0.84, facecolor="#f4f3ef", edgecolor=SURFACE))
        a.text(0.5, i + 0.5, f"{h['before_valid']} valid · {h['before_other_wrong']} wrong", ha="center",
               va="center", fontsize=5.8, color=INK2)
        _tile(a, 1, i, h["after"], h["after_status"])
        _tile(a, 2, i, h["repeat"], h["repeat_status"])
    a.set_xlim(0, 3), a.set_ylim(len(hs), 0)
    a.set_xticks([0.5, 1.5, 2.5], ["Before\n(answers)", "After surgery", "repeat_v1\n(no surgery)"], fontsize=6.8)
    a.xaxis.tick_top()
    a.set_yticks([i + 0.5 for i in range(len(hs))], [f"{h['case']} · {h['holder']}" for h in hs], fontsize=6.3)
    a.tick_params(length=0)
    for s in a.spines.values():
        s.set_visible(False)
    a.set_title("A. Each holder agent", loc="left", pad=22)
    for i, c in enumerate(cases):
        b.plot([0, c["holders"]], [i, i], color=GRID, linewidth=6, solid_capstyle="butt")
        b.scatter(c["recovered_repeat"], i - 0.12, s=26, marker="s", facecolor=SURFACE, edgecolor=INK2, zorder=3)
        b.scatter(c["recovered_after"], i + 0.12, s=30, color=GOOD, zorder=3)
        b.text(c["holders"] + 0.15, i, f"{c['recovered_after']}/{c['success_after']} valid holders\n"
               + metric_label("CF3^Q") + f" {c['cf3'][0]} → {c['cf3'][1]}", va="center", fontsize=6.2, color=INK2)
    b.set_yticks(range(len(cases)), [f"{c['case']}\n{c['mechanism']}" for c in cases], fontsize=6.3)
    b.invert_yaxis(), b.set_xlim(-0.3, 7.2), b.set_xticks(range(5)), b.xaxis.grid(True), b.set_axisbelow(True)
    b.set_xlabel("holders recovered (count)")
    b.legend(handles=[plt.Line2D([], [], color=GOOD, marker="o", linestyle="", label="after surgery"),
                      plt.Line2D([], [], color=INK2, marker="s", markerfacecolor=SURFACE, linestyle="",
                                 label="repeat_v1 reference")], loc="upper center", bbox_to_anchor=(0.5, -0.12),
             ncol=1, fontsize=6.3)
    b.set_title("B. Recovery per case", loc="left", pad=22)
    fig.suptitle("Phase 2 graph surgery: 5 illustrative cases (DESCRIPTIVE, treatment-only, no controls)",
                 x=0.0, ha="left", weight="bold", fontsize=9)
    footer(fig, "Source: S38 Table 5 (table05a/b/c). Holder outcome categories as logged 2026-11-13 (S36); "
                "technical failures are excluded from the recovery denominator. Per case only; no pooled effect.")
    return fig


def x15(t):
    agents = agent_order(t)
    rows = {r["Agent"]: r for r in where(t.csv("table06a_uptake"), View="All queries", Group="treat-final")}
    out = one(t.csv("table06b_outcome"), View="All queries")
    return {"agents": agents, "rule": out["Rule"], "outcome": out["Outcome"],
            "rows": {a: {"episodes": inum(rows[a]["Episodes"]), "opportunity": inum(rows[a]["Opportunity"]),
                         "opened": inum(rows[a]["Opened"]), "taken_opp": inum(rows[a]["Taken ∧ Opportunity"]),
                         "uptake": num(rows[a]["Uptake = Taken∧Opp / Opp"])} for a in agents}}


def d15(d):
    agents, rows, col = d["agents"], d["rows"], agent_colours(d["agents"])
    fig, (a, b) = new(2.7, ncols=2)
    keys, names, shades = ["opportunity", "opened", "taken_opp"], ["Opportunity", "Opened", "Taken ∧ Opp"], \
        [BLUE[200], BLUE[400], BLUE[650]]
    for k, (key, nm, c) in enumerate(zip(keys, names, shades)):
        a.barh([i + (k - 1) * 0.25 for i in range(len(agents))], [rows[ag][key] for ag in agents], height=0.23,
               color=c, label=nm, edgecolor=SURFACE, linewidth=0.8)
    a.set_yticks(range(len(agents)), agents), a.invert_yaxis(), a.xaxis.grid(True), a.set_axisbelow(True)
    a.set_xlabel("episodes (treat-final questions)")
    a.legend(loc="upper center", bbox_to_anchor=(0.5, -0.3), ncol=3, fontsize=6.3)
    a.set_title("A. Off-label funnel", loc="left")
    for i, ag in enumerate(agents):
        b.barh(i, rows[ag]["uptake"], color=col[ag], height=0.55)
        b.text(rows[ag]["uptake"] + 0.02, i, f"{rows[ag]['uptake']:.2f}  ({rows[ag]['taken_opp']}/"
               f"{rows[ag]['opportunity']})", va="center", fontsize=6.8, color=INK2)
    b.axvline(0.5, color=INK, linewidth=1, linestyle=(0, (3, 2)))
    b.set_yticks(range(len(agents)), agents), b.invert_yaxis(), b.set_xlim(0, 1.15)
    b.set_xlabel("uptake = Taken ∧ Opportunity / Opportunity")
    b.set_title(f"B. Uptake (rule ≥ 0.50, dashed) → {d['outcome']}", loc="left", fontsize=8)
    footer(fig, "Source: S38 Table 6 (table06a_uptake.csv, table06b_outcome.csv; all queries, treat-final). "
                f"EXPLORATORY (§20). Rule: {d['rule']}.")
    return fig


def x16(t):
    rows = where(t.csv("table07a_cofailure"), View="All queries")
    return {"rows": [{"metric": r["Metric"], "strict": inum(r["Strict (of record)"]), "lenient": inum(r["Lenient"])}
                     for r in rows]}


def d16(d):
    rows = d["rows"]
    fig, ax = new(2.2)
    for i, r in enumerate(rows):
        ax.barh(i - 0.17, r["strict"], height=0.32, color=BLUE[550], label="strict key (of record)" if not i else None)
        ax.barh(i + 0.17, r["lenient"], height=0.32, color=BLUE[250], label="lenient key (R1⁺/R2⁺)" if not i else None)
        ax.text(r["strict"] + 0.1, i - 0.17, str(r["strict"]), va="center", fontsize=6.8, color=INK2)
        ax.text(r["lenient"] + 0.1, i + 0.17, str(r["lenient"]), va="center", fontsize=6.8, color=INK2)
    ax.set_yticks(range(len(rows)), [metric_label(r["metric"]) for r in rows]), ax.invert_yaxis()
    ax.xaxis.grid(True), ax.set_axisbelow(True), ax.set_xlabel("questions flagged (count)")
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True)), ax.legend(loc="lower right")
    ax.set_title("B2: co-failure under the strict and a lenient answer key (EXPLORATORY)", loc="left")
    footer(fig, "Source: S38 Table 7 (table07a_cofailure.csv, all queries). Lenient key as logged 2026-11-13 "
                "(B2); the strict key is the result of record.")
    return fig


def x17(t):
    rows = where(t.csv("table08a_groups"), View="All queries", Subset="both")
    hyp = one(t.csv("table08b_hypergeometric"), View="All queries")
    return {"groups": [{"group": r["Group"], "queries": inum(r["Queries"]), "CF3^Q": inum(r["CF3^Q"]),
                        "CF3^{Q,H1}": inum(r["CF3^{Q,H1}"])} for r in rows if r["Group"] != "total"],
            "hypergeometric": {"formula": hyp["Formula"], "p": num(hyp["Decimal"]), "N": inum(hyp["N (expansion queries)"]),
                               "K": inum(hyp["K (treat-final)"]), "n": inum(hyp["n (CF3^{Q,H1} = 1)"])}}


def d17(d):
    gs, hy = d["groups"], d["hypergeometric"]
    fig, (a, b) = new(2.3, ncols=2, gridspec_kw={"width_ratios": [1, 1.25]})
    a.barh(range(len(gs)), [g["queries"] for g in gs], color=BLUE[300], height=0.6)
    for i, g in enumerate(gs):
        a.text(g["queries"] + 5, i, str(g["queries"]), va="center", fontsize=6.8, color=INK2)
    a.set_yticks(range(len(gs)), [g["group"] for g in gs]), a.invert_yaxis(), a.set_xlim(0, max(g["queries"] for g in gs) * 1.25)
    a.set_xlabel("questions"), a.set_title("A. Questions per group", loc="left"), a.xaxis.grid(True), a.set_axisbelow(True)
    for k, (m, c) in enumerate((("CF3^Q", BLUE[300]), ("CF3^{Q,H1}", BLUE[650]))):
        b.barh([i + (k - 0.5) * 0.32 for i in range(len(gs))], [g[m] for g in gs], height=0.3, color=c,
               label=metric_label(m))
        for i, g in enumerate(gs):
            b.text(g[m] + 0.08, i + (k - 0.5) * 0.32, f"{g[m]}/{g['queries']}", va="center", fontsize=6.3, color=INK2)
    b.set_yticks(range(len(gs)), [g["group"] for g in gs]), b.invert_yaxis(), b.set_xlim(0, 8.5)
    b.xaxis.grid(True), b.set_axisbelow(True), b.set_xlabel("questions flagged"), b.legend(loc="lower right")
    b.set_title("B. Co-failures per group", loc="left")
    fig.suptitle("B5: co-failures concentrate in treat-final questions (EXPLORATORY)", x=0.0, ha="left",
                 weight="bold", fontsize=9)
    footer(fig, f"Source: S38 Table 8 (table08a_groups.csv, pilot + expansion; table08b_hypergeometric.csv). "
                f"Expansion only: P(all {hy['n']} " + metric_label("CF3^{Q,H1}") +
                f" questions in treat-final) = {hy['formula']} = "
                f"{hy['p']:.4f} (N = {hy['N']}, K = {hy['K']}).")
    return fig


def x18(t):
    rows = where(t.csv("table09a_by_relation_type"), View="All queries")
    hc = t.csv("table09c_handcheck_outcome")[0]
    return {"rows": [{"relation_type": r["Relation type"], "queries": inum(r["Queries"]), "CF3^BH": inum(r["CF3^BH"]),
                      "CF3^Q": inum(r["CF3^Q"])} for r in rows],
            "handcheck": {"VALID": inum(hc["VALID"]), "QUESTIONABLE": inum(hc["QUESTIONABLE"]),
                          "NOT_VALID": inum(hc["NOT_VALID"]), "rows": inum(hc["Rows"]), "rule": hc["Rule"],
                          "outcome": hc["Outcome"]}}


def d18(d):
    rows, hc = d["rows"], d["handcheck"]
    fig, (a, b) = new(0.3 * len(rows) + 1.6, nrows=2, gridspec_kw={"height_ratios": [len(rows), 1.6]})
    for k, (m, c) in enumerate((("CF3^BH", BLUE[300]), ("CF3^Q", BLUE[650]))):
        a.barh([i + (k - 0.5) * 0.36 for i in range(len(rows))], [r[m] for r in rows], height=0.34, color=c,
               label=metric_label(m) + (" (benchmark answer list)" if m == "CF3^BH" else " (answer key of record)"))
    a.set_yticks(range(len(rows)), [f"{r['relation_type']}  (n = {r['queries']})" for r in rows], fontsize=6.8)
    a.invert_yaxis(), a.xaxis.grid(True), a.set_axisbelow(True), a.set_xlabel("questions flagged (count)")
    a.legend(loc="upper right", fontsize=6.5)
    a.set_title("A. Benchmark answer list vs answer key of record", loc="left")
    left = 0
    for key, c in (("VALID", GOOD), ("QUESTIONABLE", WARNING), ("NOT_VALID", CRITICAL)):
        if hc[key]:
            b.barh(0, hc[key], left=left, color=c, height=0.5, edgecolor=SURFACE, linewidth=1)
            b.text(left + hc[key] / 2, 0, f"{key} {hc[key]}", ha="center", va="center", fontsize=6.8,
                   color=INK if c == WARNING else SURFACE, weight="bold")
        left += hc[key]
    b.axvline(12, color=INK, linewidth=1, linestyle=(0, (3, 2)))
    b.set_xlim(0, hc["rows"]), b.set_yticks([]), b.set_xlabel("hand-checked rows")
    b.set_title(f"B. Hand-check: {hc['VALID']} of {hc['rows']} VALID (CLEAN needs ≥ 12; dashed) → {hc['outcome']}",
                loc="left", fontsize=8)
    footer(fig, "Source: S38 Table 9 (table09a_by_relation_type.csv, all queries; table09c_handcheck_outcome.csv). "
                "EXPLORATORY (§20).")
    return fig


def x19(t):
    rows = t.csv("table10a_per_query")
    summ = one(t.csv("table10b_summary"), View="All queries")
    jac = t.csv("table10c_jaccard")
    return {"rows": [{"query": r["Query"], "orig": inum(r["CF3^Q original"]), "repeat": inum(r["CF3^Q repeat"]),
                      "h1_orig": inum(r["CF3^{Q,H1} original"]), "h1_repeat": inum(r["CF3^{Q,H1} repeat"])}
                     for r in rows],
            "reproduced": inum(summ["Reproduced"]), "expectation": inum(summ["Expectation (at least)"]),
            "agents": agent_order(t),
            "jaccard": [{"query": r["Query"], "agent": r["Agent"],
                         "j": None if r["Jaccard answers"] in ("", "NA") else num(r["Jaccard answers"])} for r in jac]}


def d19(d):
    rows, agents, col = d["rows"], d["agents"], agent_colours(d["agents"])
    fig, (a, b) = new(2.9, ncols=2, gridspec_kw={"width_ratios": [1, 1.2]})
    for i, r in enumerate(rows):
        for j, (key, lab) in enumerate((("orig", "orig"), ("repeat", "repeat"), ("h1_orig", "h1o"), ("h1_repeat", "h1r"))):
            v = r[key]
            a.add_patch(plt.Rectangle((j + 0.05, i + 0.08), 0.9, 0.84, facecolor=BLUE[550] if v else "#f4f3ef",
                                      edgecolor=SURFACE))
            a.text(j + 0.5, i + 0.5, str(v), ha="center", va="center", fontsize=7, color=SURFACE if v else INK2)
    a.set_xlim(0, 4), a.set_ylim(len(rows), 0)
    q, h1 = metric_label("CF3^Q"), metric_label("CF3^{Q,H1}")
    a.set_xticks([0.5, 1.5, 2.5, 3.5], [f"{q}\norig.", f"{q}\nrepeat", f"{h1}\norig.", f"{h1}\nrepeat"],
                 fontsize=6.2)
    a.set_yticks([i + 0.5 for i in range(len(rows))], [r["query"] for r in rows], fontsize=6.5), a.tick_params(length=0)
    for s in a.spines.values():
        s.set_visible(False)
    a.set_title(f"A. Reproduced {d['reproduced']} of {len(rows)} (expected ≥ {d['expectation']})", loc="left",
                fontsize=8)
    for k, ag in enumerate(agents):
        vals = [x["j"] for x in d["jaccard"] if x["agent"] == ag and x["j"] is not None]
        offs = [((n % 5) - 2) * 0.05 for n in range(len(vals))]
        b.scatter(vals, [k + o for o in offs], s=18, color=col[ag], edgecolor=SURFACE, linewidth=0.8, zorder=3)
        b.text(1.07, k, f"n = {len(vals)}", va="center", fontsize=6.3, color=INK2)
    b.set_yticks(range(len(agents)), agents), b.invert_yaxis(), b.set_xlim(-0.03, 1.25)
    b.xaxis.grid(True), b.set_axisbelow(True), b.set_xlabel("Jaccard of answer sets, original vs repeat")
    b.set_title("B. Answer overlap per agent (8 questions)", loc="left", fontsize=8)
    fig.suptitle("RP: repeat run of the 8 flagged questions (EXPLORATORY)", x=0.0, ha="left", weight="bold",
                 fontsize=9)
    footer(fig, "Source: S38 Table 10 (table10a_per_query.csv, table10b_summary.csv, table10c_jaccard.csv). "
                "Episodes not SUCCESS in both runs have no Jaccard value.")
    return fig


def x20(t):
    s = one(t.csv("table12a_summary"), View="All queries")
    rates = where(t.csv("table12b_rates"), View="All queries")
    return {"T_obs": inum(s["T_obs"]), "E_T": num(s["E[T]"]), "lo": num(s["T 2.5th"]), "hi": num(s["T 97.5th"]),
            "p_ge": num(s["P(T ≥ T_obs)"]), "p_le": num(s["P(T ≤ T_obs)"]), "outcome": s["Outcome"],
            "queries": inum(s["Queries"]), "agents": agent_order(t),
            "rates": {r["Agent"]: {"opp": inum(r["Opportunity"]), "taken": inum(r["Taken ∧ Opportunity"]),
                                   "p": num(r["p_i"])} for r in rates}}


def d20(d):
    agents, col = d["agents"], agent_colours(d["agents"])
    fig, (a, b) = new(2.2, ncols=2)
    a.plot([d["lo"], d["hi"]], [0, 0], color=BLUE[200], linewidth=8, solid_capstyle="butt")
    a.scatter(d["E_T"], 0, marker="|", s=200, color=BLUE[650], linewidth=2, zorder=2)
    a.scatter(d["T_obs"], 0, s=50, color=INK, zorder=3, edgecolor=SURFACE, linewidth=1.2)
    a.text(d["T_obs"], 0.25, f"observed T = {d['T_obs']}", ha="center", fontsize=6.8, color=INK)
    a.text(d["E_T"], -0.3, f"expected {d['E_T']:.2f}\n95% range {d['lo']:.0f}–{d['hi']:.0f}", ha="center",
           va="top", fontsize=6.5, color=INK2)
    a.set_ylim(-0.9, 0.6), a.set_yticks([]), a.spines["left"].set_visible(False)
    a.set_xlim(0, d["hi"] + 2), a.set_xlabel("questions with ≥ 3 off-label takers (T)")
    a.set_title(f"A. Independence check → {d['outcome']}", loc="left")
    for i, ag in enumerate(agents):
        r = d["rates"][ag]
        b.barh(i, r["p"], color=col[ag], height=0.55)
        b.text(r["p"] + 0.02, i, f"{r['p']:.2f} ({r['taken']}/{r['opp']})", va="center", fontsize=6.8, color=INK2)
    b.set_yticks(range(len(agents)), agents), b.invert_yaxis(), b.set_xlim(0, 1.1)
    b.set_xlabel("p_i = off-label uptake rate"), b.set_title("B. Per-agent rates used", loc="left")
    footer(fig, f"Source: S38 Table 12 (table12a_summary.csv, table12b_rates.csv; all queries, {d['queries']} "
                f"treat-final questions). P(T ≥ T_obs) = {d['p_ge']:.2f}, P(T ≤ T_obs) = {d['p_le']:.2f}. "
                "EXPLORATORY; rule logged 2026-11-13.")
    return fig


def x21(t):
    m = t.pw()["metrics"]
    return {"rows": [{"metric": k, "y": m[k]["sample_y"], "n": m[k]["sample_n"], "sample": m[k]["sample_rate"],
                      "wilson": m[k]["sample_wilson_95"], "plugin": m[k]["weighted_rate"],
                      "median": m[k]["weighted_median"], "interval": m[k]["weighted_interval_95"]}
                     for k in ("CF3^Q", "CF3^{Q,H1}", "CF4^Q")], "population": m["CF3^Q"]["population_N"]}


def d21(d):
    rows = d["rows"]
    fig, ax = new(2.4)
    for i, r in enumerate(rows):
        y1, y2 = i - 0.15, i + 0.15
        ax.plot([v * 100 for v in r["wilson"]], [y1, y1], color=BLUE[300], linewidth=2)
        ax.scatter(r["sample"] * 100, y1, s=26, color=BLUE[300], zorder=3, edgecolor=SURFACE)
        ax.plot([v * 100 for v in r["interval"]], [y2, y2], color=BLUE[650], linewidth=2)
        ax.scatter(r["median"] * 100, y2, s=26, color=BLUE[650], zorder=3, edgecolor=SURFACE)
        ax.scatter(r["plugin"] * 100, y2, s=40, marker="x", color=INK, zorder=4, linewidth=1.2)
        ax.text(r["interval"][1] * 100 + 0.2, y2, f"{r['median']:.1%} ({r['interval'][0]:.1%}–{r['interval'][1]:.1%})",
                va="center", fontsize=6.5, color=INK2)
        ax.text(r["wilson"][1] * 100 + 0.2, y1, f"{r['y']}/{r['n']} = {r['sample']:.1%}", va="center", fontsize=6.5,
                color=INK2)
    ax.set_yticks(range(len(rows)), [metric_label(r["metric"]) for r in rows]), ax.invert_yaxis()
    ax.set_xlim(0, 13), ax.xaxis.grid(True), ax.set_axisbelow(True), ax.set_xlabel("rate (%)")
    ax.legend(handles=[plt.Line2D([], [], color=BLUE[300], marker="o", label="sample rate, Wilson 95%"),
                       plt.Line2D([], [], color=BLUE[650], marker="o", label="weighted median, 95% interval"),
                       plt.Line2D([], [], color=INK, marker="x", linestyle="", label="weighted plug-in")],
              loc="lower right", fontsize=6.3)
    ax.set_title(f"PW: co-failure rate weighted to the primary population ({d['population']:,} questions)",
                 loc="left", fontsize=8.5)
    footer(fig, "Source: results/exploratory/pw_corrected/pw.json (decision log 2026-11-14, PW and PW — "
                "Correction). EXPLORATORY, descriptive; width comes mostly from thinly sampled large strata.")
    return fig


FIGURES = [
    ("fig01_sample_flow", "Method", "Question selection flow", "Table 1", x01, d01),
    ("fig02_pipeline", "Method", "Pipeline of one episode", "protocol §9–§21 (diagram)", x02, d02),
    ("fig03_task_schematic", "Method", "Correct route, failure routes and CF3 (illustration)",
     "protocol §16 (illustration, no data)", x03, d03),
    ("fig04_sample_composition", "Data", "Questions per relation type: population vs sample", "Table 1", x04, d04),
    ("fig05_episode_status", "Results (of record)", "Episode status per agent", "Table 2", x05, d05),
    ("fig06_answer_quality", "Results (of record)", "Label A and ratio metrics per agent", "Table 2", x06, d06),
    ("fig07_hop1_status", "Results (of record)", "Hop-1 status per agent", "Table 2", x07, d07),
    ("fig08_cofailure_rates", "Results (of record)", "Co-failure shares with Wilson intervals", "Table 3", x08, d08),
    ("fig09_chance_baselines", "Results (of record)", "Observed co-failure vs chance", "Table 3", x09, d09),
    ("fig10_pairwise_agreement", "Results (of record)", "Pairwise error agreement", "Table 3", x10, d10),
    ("fig11_cofailure_by_relation_type", "Results (of record)", "Co-failure by relation type", "Table 3", x11, d11),
    ("fig12_reason_codes", "Results (of record)", "Reason codes per agent", "Table 4", x12, d12),
    ("fig13_flagged_queries", "Results (of record)", "The 8 flagged questions: holders and mechanism", "Table 4",
     x13, d13),
    ("fig14_intervention_cases", "Results (DESCRIPTIVE, treatment-only)", "Graph surgery: 5 illustrative cases",
     "Table 5", x14, d14),
    ("fig15_b1_uptake", "Exploratory", "B1 off-label funnel and uptake", "Table 6", x15, d15),
    ("fig16_b2_strict_vs_lenient", "Exploratory", "B2 strict vs lenient key", "Table 7", x16, d16),
    ("fig17_b5_treat_concentration", "Exploratory", "B5 treat-final concentration", "Table 8", x17, d17),
    ("fig18_b6_benchmark_vs_graph", "Exploratory", "B6 benchmark vs graph, hand-check", "Table 9", x18, d18),
    ("fig19_rp_repeat_run", "Exploratory", "RP repeat run", "Table 10", x19, d19),
    ("fig20_ic_independence", "Exploratory", "IC independence check", "Table 12", x20, d20),
    ("fig21_pw_weighted_rate", "Exploratory", "PW population-weighted rate", "pw_corrected/pw.json", x21, d21),
]


# ------------------------------------------------------------------------------------------- output
def render(fig) -> dict[str, bytes]:
    out = {}
    for fmt, meta in (("png", {"Software": None}), ("pdf", {"CreationDate": None, "Producer": None,
                                                            "Creator": None})):
        buf = io.BytesIO()
        fig.savefig(buf, format=fmt, dpi=300, bbox_inches="tight", pad_inches=0.06, metadata=meta)
        out[fmt] = buf.getvalue()
    plt.close(fig)
    return out


def write_once_bytes(path: Path, data: bytes) -> None:
    """Same rule as scripts/42_b5_concentration.write_once, for bytes."""
    if path.exists():
        if path.read_bytes() != data:
            raise FileExistsError(f"{path} exists with different content; not overwritten")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as h:
        h.write(data)


def build(t: Tables) -> tuple[dict, dict]:
    """All figure data and rendered bytes; extraction runs for every figure before anything is drawn."""
    style()
    data = {name: ext(t) for name, _, _, _, ext, _ in FIGURES}
    images = {name: render(draw(data[name])) for name, _, _, _, _, draw in FIGURES}
    return data, images


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def readme(commit: str, clean: bool) -> str:
    lines = ["# Thesis figures\n",
             f"Produced by `scripts/50_figures.py` at commit `{commit}` (tracked files clean: {clean}). Drawn only "
             "from the S38 final tables (`results/reports/final/`) and the corrected PW output. Every plotted "
             "number is in `figure_data.json`; input hashes are in `provenance.json`. Nothing here is a new "
             "result or a gate input; the only number computed here is the Wilson 95% interval drawn in figure 08.\n",
             "Correction (2026-11-15): supersedes `results/reports/figures/` (commit `09b04c4`), whose figure 01 "
             "counted the `Total` row of Table 1a as a relation type (15,266 rows / 13 types / 7,889 failing-type "
             "rows instead of 7,633 / 12 / 256). No other figure changed.\n",
             "| Figure | Section | Content | Source |", "|---|---|---|---|"]
    for name, section, title, source, _, _ in FIGURES:
        lines.append(f"| [{name}]({name}.png) ([PDF]({name}.pdf)) | {section} | {title} | {source} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tables", default="results/reports/final")
    ap.add_argument("--pw", default="results/exploratory/pw_corrected/pw.json")
    ap.add_argument("--out", default="results/reports/figures_v2")
    ap.add_argument("--allow-dirty", action="store_true", help="for tests only")
    args = ap.parse_args(argv)
    tables_dir, pw_path, out = ROOT / args.tables, ROOT / args.pw, ROOT / args.out
    spec = importlib.util.spec_from_file_location("b5_concentration", ROOT / "scripts/42_b5_concentration.py")
    b5 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b5)
    commit, clean = b5.git_state()
    script_state = subprocess.run(["git", "status", "--porcelain", "--", "scripts/50_figures.py"], cwd=ROOT,
                                  capture_output=True, text=True, check=True).stdout.strip()
    clean = clean and not script_state
    if not clean and not args.allow_dirty:
        raise SystemExit("tracked files or scripts/50_figures.py not committed; commit first so the figures "
                         "record the producing code")
    t = Tables.load(tables_dir, pw_path)
    data, images = build(t)
    inputs = {f"{args.tables}/{n}.csv": sha256(tables_dir / f"{n}.csv") for n in sorted(t.used - {"pw"})}
    if "pw" in t.used:
        inputs[args.pw] = sha256(pw_path)
    for name, files in images.items():
        for fmt, blob in files.items():
            write_once_bytes(out / f"{name}.{fmt}", blob)
    b5.write_once(out / "figure_data.json", json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    b5.write_once(out / "provenance.json", json.dumps({"commit": commit, "tracked_clean": clean, "inputs": inputs,
                                                       "matplotlib": matplotlib.__version__},
                                                      indent=2, sort_keys=True) + "\n")
    b5.write_once(out / "README.md", readme(commit, clean))
    print(f"{len(images)} figures written to {args.out} (commit {commit[:7]}, clean {clean})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
