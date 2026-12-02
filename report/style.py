"""Colors, tool identity and the plotnine theme, in light and dark.

Colors follow the tool, never its rank: every tool has a fixed slot in
TOOL_ORDER, so filtering a chart never repaints the tools that remain.
Slots 1-3 are validated colorblind-safe for all pairs (lines, scatter) in
both modes. Past 8 tools the charts must facet or highlight instead of
adding hues (see PLAN.md).
"""

from __future__ import annotations

from plotnine import element_blank, element_line, element_rect, element_text, theme, theme_minimal

# Fixed identity order. New tools are appended, never inserted.
TOOL_ORDER = ["duckdb", "polars", "miller"]
TOOL_LABEL = {"duckdb": "DuckDB", "polars": "Polars CLI", "miller": "Miller"}

SERIES = {
    "light": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
    "dark": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
}
INK = {
    "light": {"surface": "#ffffff", "primary": "#191919", "secondary": "#666666", "grid": "#e7e7e7", "axis": "#c2c2c2"},
    "dark": {"surface": "#191919", "primary": "#efefef", "secondary": "#9c9c9c", "grid": "#303030", "axis": "#474747"},
}
# Sequential blue ramp (light -> dark) for magnitudes such as "times slower".
BLUE_RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

FONT = ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]


def tool_colors(mode: str, tools: list[str] | None = None) -> dict[str, str]:
    tools = tools or TOOL_ORDER
    return {TOOL_LABEL.get(t, t): SERIES[mode][TOOL_ORDER.index(t) % 8] for t in tools}


def bench_theme(mode: str) -> theme:
    ink = INK[mode]
    return theme_minimal(base_size=11, base_family=FONT) + theme(
        figure_size=(8, 4.5),
        dpi=200,
        plot_background=element_rect(fill=ink["surface"], color=ink["surface"]),
        panel_background=element_rect(fill=ink["surface"], color=ink["surface"]),
        panel_grid_major=element_line(color=ink["grid"], size=0.5),
        panel_grid_minor=element_blank(),
        axis_line_x=element_line(color=ink["axis"], size=0.5),
        axis_ticks=element_blank(),
        text=element_text(color=ink["secondary"], family=FONT),
        axis_text=element_text(color=ink["secondary"], size=9),
        axis_title=element_text(color=ink["secondary"], size=10),
        plot_title=element_text(color=ink["primary"], size=13, weight="bold", ha="left"),
        plot_subtitle=element_text(color=ink["secondary"], size=10, ha="left"),
        plot_caption=element_text(color=ink["secondary"], size=8, ha="left"),
        plot_title_position="plot",
        plot_caption_position="plot",
        strip_text=element_text(color=ink["primary"], size=10, ha="left", weight="bold"),
        legend_position="top",
        legend_justification="left",
        legend_title=element_blank(),
        legend_text=element_text(color=ink["secondary"], size=9),
        legend_background=element_rect(fill=ink["surface"], color=ink["surface"]),
        legend_key=element_rect(fill=ink["surface"], color=ink["surface"]),
    )
