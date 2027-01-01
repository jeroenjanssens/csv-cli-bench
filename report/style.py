"""Tool identity, colors and the plotnine theme, in light and dark.

With a dozen tools (and more to come) the charts don't give each tool its
own hue: there are only eight distinguishable ones. Instead they use
position (a ranked axis or one small multiple per tool), a single accent for
the highlighted tool against gray for the rest, a sequential ramp for
magnitudes, and the reserved status colors (with an icon) for pass/fail.
"""

from __future__ import annotations

from plotnine import element_blank, element_line, element_rect, element_text, theme, theme_minimal

# Fixed order (for tables and legends) and display names. New tools are appended.
TOOL_ORDER = [
    "duckdb", "polars", "rush-sql", "csvkit",
    "miller", "xsv",
    "gawk", "mawk", "bwk-awk", "goawk",
    "rush-run-dplyr", "coreutils",
    "qsv", "xan", "clickhouse", "datafusion", "sqlite3", "zsv", "csvtk",
    "nushell", "trdsql", "q", "csvq", "frawk", "datamash",
    "sq", "visidata", "gnu-coreutils", "sqlite-utils", "powershell", "busybox-awk", "qsv-sqlp",
    "rush-run-datatable", "zsv-sql",
]
TOOL_LABEL = {
    "duckdb": "DuckDB", "polars": "Polars CLI", "rush-sql": "rush sql", "csvkit": "csvkit",
    "miller": "Miller", "xsv": "xsv",
    "gawk": "GNU Awk", "mawk": "mawk", "bwk-awk": "One True AWK", "goawk": "GoAWK",
    "rush-run-dplyr": "rush run dplyr", "coreutils": "Unix pipeline (uutils)",
    "qsv": "qsv", "xan": "xan", "clickhouse": "clickhouse-local", "datafusion": "DataFusion CLI", "quixote": "Quixote",
    "sqlite3": "SQLite CLI", "zsv": "zsv", "csvtk": "csvtk", "nushell": "Nushell", "trdsql": "trdsql",
    "q": "q", "csvq": "csvq", "frawk": "frawk", "datamash": "GNU datamash",
    "sq": "sq", "visidata": "VisiData", "gnu-coreutils": "Unix pipeline (GNU)", "sqlite-utils": "sqlite-utils",
    "powershell": "PowerShell", "busybox-awk": "BusyBox awk", "qsv-sqlp": "qsv sqlp",
    "rush-run-datatable": "rush run data.table", "zsv-sql": "zsv sql",
}

ACCENT = {"light": "#257de0", "dark": "#338ced"}
STATUS = {"good": "#0aac23", "critical": "#dc3c3d", "warning": "#fbb315"}
INK = {
    "light": {"surface": "#ffffff", "primary": "#191919", "secondary": "#666666", "grid": "#e7e7e7",
              "axis": "#c2c2c2", "muted": "#d0d0d0", "empty": "#f3f3f3"},
    "dark": {"surface": "#191919", "primary": "#efefef", "secondary": "#9c9c9c", "grid": "#303030",
             "axis": "#474747", "muted": "#4a4a4a", "empty": "#262626"},
}
# Sequential blue ramp, light -> dark. In dark mode it runs the other way, so
# "near 1x" recedes toward the surface in both.
BLUE_RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

FONT = ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]


def label(tool: str) -> str:
    return TOOL_LABEL.get(tool, tool)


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
