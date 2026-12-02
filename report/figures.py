"""Static figures for the README and the blog post, in light and dark.

Usage: uv run --group report python -m report.figures [results/<host>/<stamp>]
Writes report/figures/<name>-{light,dark}.png, exports the dashboard data,
and refreshes the results table in README.md.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import polars as pl
from plotnine import (
    aes, element_blank, element_text, facet_wrap, geom_col, geom_line, geom_point, geom_segment, geom_text, geom_tile,
    ggplot, guide_legend, labs, scale_color_manual, scale_fill_gradientn, scale_shape_manual, scale_x_log10,
    scale_y_discrete, scale_y_log10, theme,
)

from report.data import ROOT, export, latest_run, load
from report.style import BLUE_RAMP, INK, SERIES, TOOL_LABEL, TOOL_ORDER, bench_theme, tool_colors

FIG = ROOT / "report" / "figures"
MODES = ("light", "dark")


def fmt_rows(n: float) -> str:
    for div, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= div:
            return f"{n / div:g}{suffix}"
    return f"{n:g}"


def fmt_ms(ms: float) -> str:
    if ms >= 1000:
        return f"{ms / 1000:.3g} s"
    return f"{ms:.3g} ms"


def time_breaks(lo: float, hi: float) -> list[float]:
    candidates = [b * 10**e for e in range(-1, 7) for b in (1, 2, 5)]
    return [b for b in candidates if lo / 1.5 <= b <= hi * 1.5]


def label_tools(df: pl.DataFrame) -> pl.DataFrame:
    present = [t for t in TOOL_ORDER if t in df["tool"].unique().to_list()]
    labels = [TOOL_LABEL.get(t, t) for t in present]
    return df.with_columns(
        pl.col("tool").replace_strict(TOOL_LABEL, default=pl.col("tool"))
        .cast(pl.Enum(labels)).alias("tool_label")
    )


def caption(env: dict) -> str:
    cpu = env.get("host_cpu") if env.get("cpu_model") in (None, "", "-") else env["cpu_model"]
    return (f"{cpu or env['machine']}, {env['cpus']} CPUs · hyperfine {env['hyperfine'].split()[-1]} · "
            f"median of all runs · {env['started'][:10]} · github.com/jeroenjanssens/csv-cli-bench")


def scaling(cells: pl.DataFrame, env: dict, mode: str, metric: str = "time") -> ggplot:
    ink = INK[mode]
    df = label_tools(cells.filter((pl.col("mode") == "multi") & (pl.col("status") == "ok") & (pl.col("task") != "t00_one")))
    if metric == "time":
        df = df.with_columns((pl.col("wall_median") * 1000).alias("y"))
        ytitle, title = "Wall-clock time (log scale)", "How time grows with the number of rows"
        breaks = time_breaks(df["y"].min(), df["y"].max())
        yscale = scale_y_log10(breaks=breaks, labels=lambda bs: [fmt_ms(b) for b in bs])
    else:
        df = df.with_columns((pl.col("rss_median") / 2**20).alias("y"))
        ytitle, title = "Peak memory (log scale)", "How peak memory grows with the number of rows"
        breaks = [b for b in (10, 20, 30, 50, 70, 100, 200, 300, 500, 700, 1000, 2000, 5000, 10000, 20000)
                  if df["y"].min() / 1.5 <= b <= df["y"].max() * 1.5]
        yscale = scale_y_log10(breaks=breaks, labels=lambda bs: [f"{b:g} MiB" if b < 1000 else f"{b / 1024:.3g} GiB" for b in bs])
    sizes = sorted(df["size"].unique().to_list())
    return (
        ggplot(df, aes("size", "y", color="tool_label"))
        + geom_line(size=0.8)
        + geom_point(aes(fill="tool_label"), size=2.6, stroke=0.8, color=ink["surface"])
        + facet_wrap("task_title", nrow=1)
        + scale_x_log10(breaks=sizes, labels=lambda bs: [fmt_rows(b) for b in bs])
        + yscale
        + scale_color_manual(values=tool_colors(mode), name="")
        + scale_fill_manual_like(mode)
        + labs(x="Rows", y=ytitle, title=title,
               subtitle="Default threads. Lower is better. Every point is a validated result.",
               caption=caption(env))
        + bench_theme(mode)
        + theme(figure_size=(9, 4))
    )


def scale_fill_manual_like(mode: str):
    from plotnine import scale_fill_manual

    return scale_fill_manual(values=tool_colors(mode), guide=None)


def startup(cells: pl.DataFrame, env: dict, mode: str) -> ggplot:
    ink = INK[mode]
    df = label_tools(cells.filter((pl.col("task") == "t00_one") & (pl.col("mode") == "multi") & (pl.col("status") == "ok")))
    df = df.with_columns((pl.col("wall_median") * 1000).alias("ms")).sort("ms", descending=True)
    df = df.with_columns(pl.col("ms").map_elements(fmt_ms, return_dtype=pl.String).alias("label"))
    order = df["tool_label"].cast(pl.String).to_list()
    return (
        ggplot(df, aes("tool_label", "ms"))
        + geom_col(fill=SERIES[mode][0], width=0.45)  # one series: slot 1 for every bar
        + geom_text(aes(label="label"), ha="left", nudge_y=df["ms"].max() * 0.02, color=ink["primary"], size=9)
        + scale_y_discrete_like(order)
        + labs(x="", y="Wall-clock time to print the value 1 (ms)",
               title="Startup overhead", subtitle="Each tool prints 1 (SELECT 1 for SQL tools). No data is read.",
               caption=caption(env))
        + bench_theme(mode)
        + theme(figure_size=(8, 0.6 + 0.45 * len(df) + 1.2), panel_grid_major_y=element_blank())
        + coord_flip_expand(df["ms"].max())
    )


def scale_y_discrete_like(order: list[str]):
    from plotnine import scale_x_discrete

    return scale_x_discrete(limits=order)


def coord_flip_expand(maxval: float):
    from plotnine import coord_flip

    return coord_flip(ylim=(0, maxval * 1.18))


def relative(cells: pl.DataFrame, env: dict, mode: str) -> ggplot:
    ink = INK[mode]
    size = cells.filter(pl.col("status") == "ok")["size"].max()
    df = label_tools(cells.filter((pl.col("mode") == "multi") & (pl.col("status") == "ok") & (pl.col("size") == size)
                                  & (pl.col("task") != "t00_one")))
    df = df.with_columns(
        pl.format("{}×", pl.col("ratio_to_fastest").round(1)).alias("label"),
        # Label ink follows the fill's luminance: white on the deep end of the ramp.
        ((pl.col("ratio_to_fastest") > 2.2) == (mode == "light")).alias("dark_cell"),
    )
    tools = [TOOL_LABEL[t] for t in reversed(TOOL_ORDER) if TOOL_LABEL[t] in df["tool_label"].cast(pl.String).to_list()]
    return (
        ggplot(df, aes("task_title", "tool_label", fill="ratio_to_fastest"))
        + geom_tile(color=ink["surface"], size=1.2)
        + geom_text(aes(label="label", color="dark_cell"), size=10)
        + scale_fill_gradientn(colors=BLUE_RAMP[:6] if mode == "light" else BLUE_RAMP[1:][::-1], trans="log10", guide=None, limits=(1, max(4, df["ratio_to_fastest"].max())))
        + scale_color_manual(values={False: "#0b0b0b", True: "#ffffff"}, guide=None)
        + scale_y_discrete(limits=tools)
        + labs(x="", y="", title=f"Times slower than the fastest tool, at {fmt_rows(size)} rows",
               subtitle="Default threads. 1.0× is the fastest tool for that task.", caption=caption(env))
        + bench_theme(mode)
        + theme(figure_size=(8, 1.4 + 0.55 * len(tools)), panel_grid_major=element_blank(), axis_line_x=element_blank(),
                axis_text_y=element_text(color=ink["primary"], size=10))
    )


def threads(cells: pl.DataFrame, env: dict, mode: str) -> ggplot:
    ink = INK[mode]
    size = cells.filter(pl.col("status") == "ok")["size"].max()
    df = label_tools(cells.filter((pl.col("status") == "ok") & (pl.col("size") == size) & (pl.col("task") != "t00_one")))
    df = df.with_columns((pl.col("wall_median") * 1000).alias("ms"),
                         pl.col("mode").replace_strict({"multi": "Default threads", "single": "One thread"}).alias("threads"))
    wide = df.pivot(on="mode", index=["tool_label", "task_title"], values="ms").drop_nulls()
    breaks = time_breaks(df["ms"].min(), df["ms"].max())
    tools = [TOOL_LABEL[t] for t in reversed(TOOL_ORDER) if TOOL_LABEL[t] in df["tool_label"].cast(pl.String).to_list()]
    return (
        ggplot(df, aes("ms", "tool_label"))
        + geom_segment(aes(x="multi", xend="single", y="tool_label", yend="tool_label"), data=wide,
                       color=ink["axis"], size=0.8)
        + geom_point(aes(color="tool_label", shape="threads"), fill=ink["surface"], size=3, stroke=1.2)
        + facet_wrap("task_title", nrow=1)
        + scale_x_log10(breaks=breaks, labels=lambda bs: [fmt_ms(b) for b in bs])
        + scale_y_discrete(limits=tools)
        + scale_color_manual(values=tool_colors(mode), guide=None)
        + scale_shape_manual(values={"Default threads": "o", "One thread": "D"}, name="")
        + labs(x="Wall-clock time (log scale)", y="", title=f"Default threads vs one thread, at {fmt_rows(size)} rows",
               subtitle="One thread: pinned to one CPU with taskset, plus the tool's own thread setting.",
               caption=caption(env))
        + bench_theme(mode)
        + theme(figure_size=(9, 1.6 + 0.5 * len(tools)), axis_text_y=element_text(color=ink["primary"], size=10))
        + guides_shape()
    )


def guides_shape():
    from plotnine import guides

    return guides(shape=guide_legend(override_aes={"color": "#888888"}))


def results_table(cells: pl.DataFrame) -> str:
    """Markdown table for the README: median ms at the largest size, default threads."""
    size = cells.filter(pl.col("status") == "ok")["size"].max()
    df = label_tools(cells.filter((pl.col("mode") == "multi") & (pl.col("size") == size) | (pl.col("task") == "t00_one")))
    df = df.filter(pl.col("mode") == "multi")
    tasks = df.select("task", "task_title").unique().sort("task")
    tools = [TOOL_LABEL[t] for t in TOOL_ORDER if TOOL_LABEL[t] in df["tool_label"].cast(pl.String).to_list()]
    head = "| Task | " + " | ".join(tools) + " |\n|---|" + "---:|" * len(tools) + "\n"
    body = ""
    for task, title in tasks.iter_rows():
        row = []
        for tool in tools:
            cell = df.filter((pl.col("task") == task) & (pl.col("tool_label").cast(pl.String) == tool))
            if cell.is_empty():
                row.append("")
            elif cell["status"][0] != "ok":
                row.append(cell["status"][0])
            else:
                ms = fmt_ms(cell["wall_median"][0] * 1000)
                row.append(f"**{ms}**" if cell["ratio_to_fastest"][0] == 1 else ms)
        label = title + ("" if task == "t00_one" else f" ({fmt_rows(size)} rows)")
        body += f"| {label} | " + " | ".join(row) + " |\n"
    return head + body


def update_readme(table: str, run: Path) -> None:
    readme = ROOT / "README.md"
    text = readme.read_text()
    block = (f"<!-- results:start -->\nMedian wall-clock time, default threads, fastest in bold. "
             f"From [`{run.relative_to(ROOT)}`]({run.relative_to(ROOT)}).\n\n{table}<!-- results:end -->")
    text = re.sub(r"<!-- results:start -->.*?<!-- results:end -->", block, text, flags=re.S)
    readme.write_text(text)


def main(argv: list[str]) -> int:
    run = Path(argv[0]).resolve() if argv else latest_run()
    cells, _, env = load(run)
    FIG.mkdir(parents=True, exist_ok=True)
    for mode in MODES:
        for name, plot in {
            "scaling": scaling(cells, env, mode),
            "memory": scaling(cells, env, mode, metric="memory"),
            "startup": startup(cells, env, mode),
            "relative": relative(cells, env, mode),
            "threads": threads(cells, env, mode),
        }.items():
            plot.save(FIG / f"{name}-{mode}.png", verbose=False)
            print(f"wrote report/figures/{name}-{mode}.png", file=sys.stderr)
    export(run)
    update_readme(results_table(cells), run)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
