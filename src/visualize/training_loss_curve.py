"""
Reusable training loss plotting script for entity extraction experiments.
Section: Chapter 5 Results and Discussion
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = PROJECT_ROOT / "docs"
OUTPUT_DIR = DOCS_DIR / "figures"
DEFAULT_LOG_CANDIDATES = [
    DOCS_DIR / "logs" / "Qwen8B_entity_extract_training.log",
    DOCS_DIR / "Qwen8B_entity_extract_training.log",
]

COLORS = {
    "raw": "#9FBFE4",
    "trend": "#2E5EAA",
    "marker": "#C73E1D",
    "grid": "#CBD5E1",
}


def parse_loss_points(log_path: Path) -> tuple[np.ndarray, np.ndarray]:
    pattern = re.compile(r"'loss':\s*([0-9.]+).*'epoch':\s*([0-9.]+)")
    epochs: list[float] = []
    losses: list[float] = []

    for line in log_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        match = pattern.search(line)
        if not match:
            continue
        losses.append(float(match.group(1)))
        epochs.append(float(match.group(2)))

    if not epochs:
        raise ValueError(f"No loss points found in {log_path}")

    return np.array(epochs), np.array(losses)


def exponential_moving_average(values: np.ndarray, alpha: float = 0.18) -> np.ndarray:
    smoothed = np.empty_like(values)
    smoothed[0] = values[0]
    for idx in range(1, len(values)):
        smoothed[idx] = alpha * values[idx] + (1 - alpha) * smoothed[idx - 1]
    return smoothed


def setup_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.labelsize": 10,
            "axes.titlesize": 11,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.linewidth": 0.8,
            "axes.grid": True,
            "grid.color": COLORS["grid"],
            "grid.alpha": 0.45,
            "grid.linewidth": 0.6,
            "legend.frameon": False,
            "legend.fontsize": 9,
            "xtick.direction": "out",
            "ytick.direction": "out",
            "savefig.dpi": 450,
            "savefig.bbox": "tight",
        }
    )


def add_common_formatting(ax: plt.Axes, epochs: np.ndarray) -> None:
    ax.set_xlim(float(epochs.min()), float(epochs.max()))
    ax.set_xlabel("Epoch")
    ax.set_ylabel("Training loss")
    ax.set_xticks(np.arange(0, int(np.ceil(float(epochs.max()))) + 1, 1))


def build_figure(epochs: np.ndarray, losses: np.ndarray) -> plt.Figure:
    trend = exponential_moving_average(losses)
    final_idx = len(losses) - 1
    min_idx = int(np.argmin(losses))
    max_loss = float(losses.max())
    min_loss = float(losses[min_idx])
    final_loss = float(losses[final_idx])

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.5), constrained_layout=True)

    for ax in axes:
        ax.plot(epochs, losses, color=COLORS["raw"], linewidth=1.0, alpha=0.95, label="Raw loss")
        ax.plot(epochs, trend, color=COLORS["trend"], linewidth=2.0, label="EMA trend")
        add_common_formatting(ax, epochs)

    axes[0].set_title("(a) Linear scale")
    axes[0].set_ylim(0, max_loss * 1.05)
    axes[0].scatter(epochs[0], losses[0], color=COLORS["marker"], s=18, zorder=3)
    axes[0].scatter(epochs[final_idx], losses[final_idx], color=COLORS["marker"], s=18, zorder=3)
    axes[0].annotate(
        "Start",
        xy=(epochs[0], losses[0]),
        xytext=(epochs[0] + 0.8, max_loss * 0.9),
        textcoords="data",
        arrowprops={"arrowstyle": "-", "lw": 0.8, "color": COLORS["marker"]},
        color=COLORS["marker"],
    )
    axes[0].annotate(
        "Final",
        xy=(epochs[final_idx], losses[final_idx]),
        xytext=(max(float(epochs[final_idx]) - 1.4, float(epochs[0]) + 0.5), max(max_loss * 0.12, final_loss * 8)),
        textcoords="data",
        arrowprops={"arrowstyle": "-", "lw": 0.8, "color": COLORS["marker"]},
        color=COLORS["marker"],
    )
    axes[0].legend(loc="upper right")

    axes[1].set_title("(b) Log scale")
    axes[1].set_yscale("log")
    axes[1].set_ylim(max(min_loss * 0.8, 1e-5), max_loss * 1.1)
    axes[1].scatter(epochs[min_idx], losses[min_idx], color=COLORS["marker"], s=18, zorder=3)
    axes[1].annotate(
        f"Min loss = {losses[min_idx]:.4f}",
        xy=(epochs[min_idx], losses[min_idx]),
        xytext=(max(float(epochs[min_idx]) - 2.2, float(epochs[0]) + 0.7), max(min_loss * 12, 0.002)),
        textcoords="data",
        arrowprops={"arrowstyle": "-", "lw": 0.8, "color": COLORS["marker"]},
        color=COLORS["marker"],
    )

    return fig


def build_output_stem(log_path: Path) -> str:
    model_name = log_path.stem.replace("_entity_extract_training", "").lower()
    return f"fig1_{model_name}_training_loss_curve"


def resolve_default_log_path() -> Path:
    for candidate in DEFAULT_LOG_CANDIDATES:
        if candidate.exists():
            return candidate
    return DEFAULT_LOG_CANDIDATES[0]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Plot a publication-ready training loss curve from a training log.")
    parser.add_argument(
        "log_path",
        nargs="?",
        default=str(resolve_default_log_path()),
        help="Path to the training log file.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(OUTPUT_DIR),
        help="Directory to save the generated figure files.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    setup_style()
    log_path = Path(args.log_path).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    epochs, losses = parse_loss_points(log_path)
    fig = build_figure(epochs, losses)
    fig_stem = build_output_stem(log_path)
    png_path = output_dir / f"{fig_stem}.png"
    svg_path = output_dir / f"{fig_stem}.svg"
    fig.savefig(png_path)
    fig.savefig(svg_path)
    plt.close(fig)
    print(f"Saved PNG: {png_path}")
    print(f"Saved SVG: {svg_path}")


if __name__ == "__main__":
    main()
