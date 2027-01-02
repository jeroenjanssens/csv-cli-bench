"""Tool identity, colors and the plotnine theme, in light and dark.

The colors and the font are the site's: they are read from site/style.css and
site/vendor/, so that the two always look the same. As there, tools don't get
a hue of their own (there are only eight distinguishable ones, and many more
tools): position tells them apart, ink carries the data, sepia shades its
magnitude, and red appears only where something failed, always with a sign.
"""

from __future__ import annotations

import re
import tempfile
from functools import cache
from pathlib import Path

from fontTools.ttLib import TTFont
from matplotlib import font_manager
from matplotlib.colors import to_rgb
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

CSS = Path(__file__).resolve().parent.parent / "site" / "style.css"


def palettes() -> dict[str, dict[str, str]]:
    """The site's colors, read from its stylesheet: what dark mode doesn't set itself, it has from light mode."""
    def block(selector: str) -> dict[str, str]:
        body = re.search(re.escape(selector) + r" \{(.*?)\}", CSS.read_text(), re.S).group(1)
        return dict(re.findall(r"--([\w-]+):\s*([^;]+);", body))
    light = {k: v for k, v in block(":root").items() if "#" in v}
    return {"light": light, "dark": light | block(':root[data-theme="dark"]')}


INK = palettes()
RAMP = {mode: [c.strip() for c in ink["ramp"].split(",")] for mode, ink in INK.items()}


@cache
def fonts() -> list[str]:
    """ET Book from site/vendor/, which matplotlib can only read as TrueType; then fonts that have its missing signs."""
    out = Path(tempfile.mkdtemp(prefix="csv-cli-bench-fonts-"))
    for name in ("roman", "italic", "bold"):
        font = TTFont(CSS.parent / "vendor" / f"et-book-{name}.woff")
        font.flavor = None
        for record in font["name"].names:
            if record.nameID in (1, 16):
                record.string = "ET Book"
            elif record.nameID in (2, 17):
                record.string = {"roman": "Regular", "italic": "Italic", "bold": "Bold"}[name]
            elif record.nameID == 4:
                record.string = f"ET Book {name}"
        font["OS/2"].usWeightClass = 700 if name == "bold" else 400
        font["OS/2"].fsSelection = {"roman": 0x40, "italic": 0x01, "bold": 0x20}[name]
        font["head"].macStyle = {"roman": 0, "italic": 2, "bold": 1}[name]
        font.save(out / f"et-book-{name}.ttf")
        font_manager.fontManager.addfont(out / f"et-book-{name}.ttf")
    return ["ET Book", "DejaVu Serif", "DejaVu Sans"]


def label(tool: str) -> str:
    return TOOL_LABEL.get(tool, tool)


def ink_on(color: str) -> str:
    """Dark or light text, whichever stands out more against a color (inkOn in site/app.js)."""
    def lum(c: str) -> float:
        f = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in to_rgb(c)]
        return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]
    def contrast(c: str) -> float:
        a, b = sorted((lum(c), lum(color)))
        return (b + 0.05) / (a + 0.05)
    return max(("#fbf7ec", "#1f1b16"), key=contrast)


def bench_theme(mode: str) -> theme:
    """Like the site: paper, ET Book, no grid and no boxes."""
    ink, family = INK[mode], fonts()
    paper = element_rect(fill=ink["paper"], color=ink["paper"])
    return theme_minimal(base_size=11, base_family=family) + theme(
        figure_size=(8, 4.5),
        dpi=200,
        plot_background=paper,
        panel_background=paper,
        plot_margin=0.025,
        panel_grid_major=element_blank(),
        panel_grid_minor=element_blank(),
        axis_line_x=element_blank(),
        axis_ticks_major_x=element_line(color=ink["text-2"], size=0.5),
        axis_ticks_major_y=element_blank(),
        axis_ticks_length_major=3,
        text=element_text(color=ink["text-2"], family=family),
        axis_text=element_text(color=ink["text-2"], size=10),
        axis_text_y=element_text(color=ink["text"], size=11),
        axis_title=element_text(color=ink["text-2"], size=11, style="italic"),
        plot_title=element_text(color=ink["text"], size=17, style="italic", ha="left"),
        plot_subtitle=element_text(color=ink["text-2"], size=11, ha="left", linespacing=1.3),
        plot_caption=element_text(color=ink["text-2"], size=9, ha="left"),
        plot_title_position="plot",
        plot_caption_position="plot",
        strip_text=element_text(color=ink["text"], size=11.5, ha="left"),
        legend_position="none",
    )
