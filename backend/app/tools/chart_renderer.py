import io
from typing import Dict, Any, Optional
import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg


def render_chart_to_bytes(chart: Dict[str, Any]) -> Optional[io.BytesIO]:
    """
    Thread-safe OO Matplotlib renderer producing crisp high-DPI executive charts
    for PowerPoint and PDF reports without touching shared global pyplot state.
    """
    data = chart.get("data", [])
    if not data:
        return None

    fig = Figure(figsize=(8.2, 4.4), dpi=220, facecolor="#FFFFFF")
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.set_facecolor("#FFFFFF")

    chart_type = chart.get("type")
    title = str(chart.get("title", ""))
    x_col = chart.get("x_axis") or ""
    y_col = chart.get("y_axis") or ""

    x_vals = [d.get(x_col) for d in data]
    y_vals = [float(d.get(y_col) or 0) for d in data]

    # Subtle consulting gridlines & clean borderless top/right spines
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.grid(axis="y" if chart_type != "bar" else "x", linestyle="--", alpha=0.45, color="#CBD5E1")
    ax.set_axisbelow(True)

    if chart_type == "line":
        x_labels = [str(v) for v in x_vals]
        ax.plot(x_labels, y_vals, marker="o", linewidth=2.6, markersize=5.5, color="#4F46E5", zorder=3)
        ax.fill_between(range(len(x_labels)), y_vals, min(y_vals) if y_vals else 0, color="#6366F1", alpha=0.10, zorder=2)
        if len(x_labels) > 8:
            step = max(1, len(x_labels) // 8)
            ax.set_xticks(range(0, len(x_labels), step))
            ax.set_xticklabels([x_labels[i] for i in range(0, len(x_labels), step)], rotation=30, ha="right", fontsize=8.5, color="#475569")
        else:
            ax.tick_params(axis="x", rotation=25, labelsize=8.5, colors="#475569")

    elif chart_type == "bar":
        labels = [str(v)[:26] for v in x_vals][::-1]
        vals = y_vals[::-1]
        palette = ["#2563EB" if i < len(vals) - 1 else "#10B981" for i in range(len(vals))]
        bars = ax.barh(labels, vals, color=palette, height=0.62, edgecolor="none", zorder=3)
        max_v = max(vals) if vals else 1.0
        for bar, v in zip(bars, vals):
            lbl = f"{v:,.1f}" if abs(v) < 1000 else f"{v:,.0f}"
            ax.text(
                bar.get_width() + max_v * 0.015,
                bar.get_y() + bar.get_height() / 2,
                lbl,
                va="center",
                ha="left",
                fontsize=8,
                fontweight="bold",
                color="#1E293B",
            )
        ax.set_xlim(0, max_v * 1.18 if max_v > 0 else 1)
        ax.tick_params(axis="y", labelsize=8.5, colors="#1E293B")

    elif chart_type == "scatter":
        x_nums = [float(v or 0) for v in x_vals]
        ax.scatter(x_nums, y_vals, color="#4F46E5", alpha=0.68, edgecolors="#FFFFFF", linewidths=0.5, s=42, zorder=3)
        ax.tick_params(axis="both", labelsize=8.5, colors="#475569")

    else:
        ax.plot(range(len(y_vals)), y_vals, color="#2563EB", linewidth=2.2)

    ax.set_title(title, fontsize=12.5, fontweight="bold", color="#0F172A", loc="left", pad=12)
    ax.set_xlabel(x_col if chart_type != "bar" else y_col, fontsize=9.5, color="#475569", labelpad=8)
    ax.set_ylabel(y_col if chart_type != "bar" else x_col, fontsize=9.5, color="#475569", labelpad=8)
    ax.tick_params(axis="both", colors="#475569", labelsize=8.5)

    fig.tight_layout(pad=1.4)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=220, facecolor="#FFFFFF")
    buf.seek(0)
    return buf
