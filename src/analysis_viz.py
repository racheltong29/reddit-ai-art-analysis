"""Post-approval analysis: factor frequencies, term co-occurrence graph, correlations.

Everything in this module operates on the output of the (already gated) heuristic
extraction stage — the categorized accusing comments — plus the cleaned records. It is
invoked only by `scripts/run_pipeline.py analyze`, behind the same `--i-approve-analysis`
flag as the LLM categorization itself.

Chart conventions (kept deliberately consistent):
  * magnitude (how often a factor is cited) → one sequential blue hue, not a rainbow;
  * identity (the four heuristic categories) → fixed categorical hue order, never cycled;
  * correlation (polarity around zero) → blue/red diverging ramp with a neutral midpoint;
  * direct labels on bars, recessive gridlines, no dual axes.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter
from pathlib import Path
from typing import Iterable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from src.heuristic_extraction import CATEGORIES, accusing_comments_for_record

# Validated reference palette (light surface). Sequential blue ramp for magnitude,
# blue<->red diverging pair for correlation, fixed categorical order for identity.
SURFACE = "#fcfcfb"
INK_PRIMARY = "#0b0b0b"
INK_MUTED = "#898781"
GRIDLINE = "#e1e0d9"
BASELINE = "#c3c2b7"
SEQ_BLUE = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
CATEGORICAL = ["#2a78d6", "#008300", "#e87ba4", "#eda100"]  # slots 1-4, fixed order
DIVERGING = ["#0d366b", "#3987e5", "#f0efec", "#e34948", "#7a1f1f"]

CATEGORY_LABELS = {
    "visual_artifact": "Visual artifacts",
    "style_deviation": "Style deviation",
    "account_red_flag": "Account red flags",
    "other": "Other",
}

STOPWORDS = frozenset(
    """a an the and or but if then this that these those it its is are was were be been being
    i you he she they we me him her them my your his their our of in on at to for with from by
    as not no so do does did done have has had having will would can could should just very
    really too also there here what which who whom when where why how all any both each few
    more most other some such only own same than s t don t ve ll re m isn aren wasn like get
    got im dont its it's out up about into over after before because while during""".split()
)


def _new_axes(figsize=(8, 5)):
    fig, ax = plt.subplots(figsize=figsize)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(BASELINE)
    ax.tick_params(colors=INK_MUTED, labelsize=9)
    return fig, ax


def factor_frequencies(categorized_results: Iterable[dict]) -> Counter:
    """How often each heuristic category is invoked across all accusing comments."""
    counts: Counter[str] = Counter()
    for result in categorized_results:
        for entry in result.get("categorized") or []:
            for category in entry.get("categories", []):
                if category in CATEGORIES:
                    counts[category] += 1
    return counts


def tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z']{3,}", text.lower()) if w not in STOPWORDS]


def term_frequencies(records: Iterable[dict], top_n: int = 30) -> list[tuple[str, int]]:
    """Most frequent terms in accusing comments on suspected-AI posts."""
    counts: Counter[str] = Counter()
    for record in records:
        if record.get("ai_relevance") != "suspected_ai":
            continue
        for comment in accusing_comments_for_record(record):
            counts.update(tokenize(comment.get("body", "")))
    return counts.most_common(top_n)


def cooccurrence_edges(records: Iterable[dict], top_terms: set[str]) -> Counter:
    """Counts of top-term pairs appearing in the same accusing comment."""
    edges: Counter[tuple[str, str]] = Counter()
    for record in records:
        if record.get("ai_relevance") != "suspected_ai":
            continue
        for comment in accusing_comments_for_record(record):
            present = sorted(set(tokenize(comment.get("body", ""))) & top_terms)
            edges.update(itertools.combinations(present, 2))
    return edges


def category_matrix(categorized_results: Iterable[dict]) -> np.ndarray:
    """Post x category binary matrix: does any accusing comment on the post invoke it."""
    rows = []
    for result in categorized_results:
        invoked = set()
        for entry in result.get("categorized") or []:
            invoked.update(c for c in entry.get("categories", []) if c in CATEGORIES)
        rows.append([1 if c in invoked else 0 for c in CATEGORIES])
    return np.array(rows) if rows else np.zeros((0, len(CATEGORIES)))


def plot_factor_frequencies(counts: Counter, output_path: Path) -> None:
    ordered = [(c, counts.get(c, 0)) for c in CATEGORIES]
    labels = [CATEGORY_LABELS[c] for c, _ in ordered]
    values = [v for _, v in ordered]
    fig, ax = _new_axes()
    bars = ax.barh(labels, values, height=0.55, color=SEQ_BLUE[4])
    ax.invert_yaxis()
    ax.bar_label(bars, padding=4, color=INK_PRIMARY, fontsize=9)
    ax.xaxis.grid(True, color=GRIDLINE, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.set_title("How often each factor is cited in AI accusations", color=INK_PRIMARY, fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(output_path, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def plot_term_bars(term_counts: list[tuple[str, int]], output_path: Path, top_n: int = 20) -> None:
    subset = term_counts[:top_n]
    labels = [t for t, _ in subset]
    values = [v for _, v in subset]
    fig, ax = _new_axes(figsize=(8, 0.35 * max(len(subset), 6) + 1.5))
    bars = ax.barh(labels, values, height=0.6, color=SEQ_BLUE[4])
    ax.invert_yaxis()
    ax.bar_label(bars, padding=4, color=INK_PRIMARY, fontsize=8)
    ax.xaxis.grid(True, color=GRIDLINE, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.set_title("Most frequent terms in accusing comments", color=INK_PRIMARY, fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(output_path, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def plot_word_graph(records: list[dict], output_path: Path, top_n: int = 25, min_edge_weight: int = 2) -> None:
    """Term co-occurrence graph: node size ~ term frequency, edge width ~ co-mentions."""
    import networkx as nx

    terms = term_frequencies(records, top_n=top_n)
    if not terms:
        return
    freq = dict(terms)
    edges = cooccurrence_edges(records, set(freq))

    graph = nx.Graph()
    for term, count in terms:
        graph.add_node(term, weight=count)
    for (a, b), weight in edges.items():
        if weight >= min_edge_weight:
            graph.add_edge(a, b, weight=weight)
    graph.remove_nodes_from([n for n in list(graph) if graph.degree(n) == 0])
    if not graph:
        return

    fig, ax = plt.subplots(figsize=(10, 8))
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    ax.axis("off")
    pos = nx.spring_layout(graph, seed=42, k=0.6)
    max_freq = max(freq[n] for n in graph)
    max_w = max(d["weight"] for _, _, d in graph.edges(data=True))
    nx.draw_networkx_edges(
        graph, pos, ax=ax, edge_color=GRIDLINE,
        width=[0.5 + 2.5 * d["weight"] / max_w for _, _, d in graph.edges(data=True)],
    )
    nx.draw_networkx_nodes(
        graph, pos, ax=ax, node_color=SEQ_BLUE[3], edgecolors=SURFACE, linewidths=1.5,
        node_size=[200 + 1800 * freq[n] / max_freq for n in graph],
    )
    nx.draw_networkx_labels(graph, pos, ax=ax, font_size=9, font_color=INK_PRIMARY)
    ax.set_title("Term co-occurrence in accusing comments", color=INK_PRIMARY, fontsize=12, loc="left")
    fig.tight_layout()
    fig.savefig(output_path, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def plot_category_correlation(matrix: np.ndarray, output_path: Path) -> None:
    """Correlation between heuristic categories across posts (phi coefficients)."""
    if matrix.shape[0] < 2:
        return
    with np.errstate(divide="ignore", invalid="ignore"):
        corr = np.corrcoef(matrix.T)
    corr = np.nan_to_num(corr)
    labels = [CATEGORY_LABELS[c] for c in CATEGORIES]
    cmap = LinearSegmentedColormap.from_list("diverging", DIVERGING)

    fig, ax = _new_axes(figsize=(6.5, 5.5))
    image = ax.imshow(corr, cmap=cmap, vmin=-1, vmax=1)
    ax.set_xticks(range(len(labels)), labels, rotation=30, ha="right")
    ax.set_yticks(range(len(labels)), labels)
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, f"{corr[i, j]:.2f}", ha="center", va="center", fontsize=9, color=INK_PRIMARY)
    fig.colorbar(image, ax=ax, shrink=0.8).ax.tick_params(colors=INK_MUTED, labelsize=8)
    ax.set_title("Correlation between cited factors across posts", color=INK_PRIMARY, fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(output_path, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def run_visualizations(records: list[dict], categorized_results: list[dict], output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written = []

    counts = factor_frequencies(categorized_results)
    if counts:
        path = output_dir / "factor_frequencies.png"
        plot_factor_frequencies(counts, path)
        written.append(path)

    terms = term_frequencies(records)
    if terms:
        path = output_dir / "term_frequencies.png"
        plot_term_bars(terms, path)
        written.append(path)

        path = output_dir / "word_graph.png"
        plot_word_graph(records, path)
        if path.exists():
            written.append(path)

    matrix = category_matrix(categorized_results)
    if matrix.shape[0] >= 2:
        path = output_dir / "category_correlation.png"
        plot_category_correlation(matrix, path)
        written.append(path)

    return written
