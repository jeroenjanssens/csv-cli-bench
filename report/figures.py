"""Static figures for the README and the blog post, in light and dark.

Usage: uv run --group report python -m report.figures [results/<user>/<machine>/<stamp>]
Writes report/figures/<name>-{light,dark}.png and refreshes the results table
in README.md. The results site is built by report/site.py.
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import polars as pl
from plotnine import (
    aes, coord_flip, element_blank, element_text, facet_wrap, geom_col, geom_line, geom_point, geom_segment,
    geom_text, geom_tile, ggplot, labs, scale_color_manual, scale_fill_gradientn, scale_fill_manual,
    scale_shape_manual, scale_x_discrete, scale_x_log10, scale_y_discrete, scale_y_log10, theme,
)

from mizani.bounds import squish

from report.data import ROOT, hidden_tools, latest_run, load, load_messy, messy_for, run_in_repo, task_titles
from report.style import ACCENT, BLUE_RAMP, INK, STATUS, TOOL_ORDER, bench_theme, label

FIG = ROOT / "report" / "figures"
MODES = ("light", "dark")
SHORT = task_titles("short")


def fmt_rows(n: float) -> str:
    for div, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= div:
            return f"{n / div:g}{suffix}"
    return f"{n:g}"


def fmt_ms(ms: float) -> str:
    if ms >= 1000:
        return f"{ms / 1000:.3g} s"
    return f"{ms:.3g} ms"


def log_breaks(lo: float, hi: float) -> list[float]:
    """1-2-5 ticks on a narrow log axis, fewer as it widens, so labels never collide."""
    span = hi / lo if lo > 0 else 1e9
    steps = (1, 2, 5) if span < 50 else (1, 3) if span < 1000 else (1,)
    candidates = [b * 10**e for e in range(-1, 8) for b in steps]
    return [b for b in candidates if lo / 1.5 <= b <= hi * 1.5]


def caption(env: dict) -> str:
    cpu = env.get("host_cpu") if env.get("cpu_model") in (None, "", "-") else env["cpu_model"]
    return (f"{cpu or env['machine']}, {env['cpus']} CPUs · hyperfine {env['hyperfine'].split()[-1]} · "
            f"median of all runs · {env['started'][:10]} · github.com/jeroenjanssens/csv-cli-bench")


def tools_in(df: pl.DataFrame) -> list[str]:
    present = set(df["tool"].unique().to_list())
    return [t for t in TOOL_ORDER if t in present] + sorted(present - set(TOOL_ORDER))


def largest_size(cells: pl.DataFrame) -> int:
    """The largest size every tool has reached (a cell there, even skipped): no half-measured size while a run is in progress."""
    tools = set(cells.filter(pl.col("status") == "ok")["tool"])
    for size in sorted(set(cells.filter(pl.col("status") == "ok")["size"]), reverse=True):
        if tools <= set(cells.filter((pl.col("size") == size) & (pl.col("task") != "t00_one"))["tool"]):
            return size
    return cells.filter(pl.col("status") == "ok")["size"].min()


def ranking(cells: pl.DataFrame, size: int) -> list[str]:
    """Tools, fastest first: geometric mean of the ratio to the fastest, over the tasks each tool solved."""
    df = cells.filter((pl.col("mode") == "multi") & (pl.col("size") == size) & (pl.col("status") == "ok")
                      & (pl.col("task") != "t00_one"))
    g = df.group_by("tool").agg(pl.col("ratio_to_fastest").log().mean().exp().alias("gm"))
    order = g.sort("gm")["tool"].to_list()
    return order + [t for t in tools_in(cells) if t not in order]


def with_labels(df: pl.DataFrame) -> pl.DataFrame:
    return df.with_columns(
        pl.col("tool").map_elements(label, return_dtype=pl.String).alias("tool_label"),
        pl.col("task").replace_strict(SHORT, default=pl.col("task")).alias("task_short"),
    )


# ---- 1. The overview: every tool x every task -------------------------------------------
def relative(cells: pl.DataFrame, env: dict, mode: str) -> ggplot:
    ink = INK[mode]
    size = largest_size(cells)
    order = ranking(cells, size)
    tasks = [t for t in SHORT if t != "t00_one" and t in cells["task"].unique().to_list()]
    grid = pl.DataFrame({"tool": [t for t in order for _ in tasks], "task": tasks * len(order)})
    df = grid.join(cells.filter((pl.col("mode") == "multi") & (pl.col("size") == size)), on=["tool", "task"], how="left")
    df = with_labels(df).with_columns(
        pl.when(pl.col("status") == "ok").then(pl.col("ratio_to_fastest").round(1).cast(pl.String))
        .when(pl.col("status").is_null() | (pl.col("status") == "unsupported")).then(pl.lit("–"))
        .when(pl.col("status") == "wrong").then(pl.lit("✗"))
        .otherwise(pl.col("status")).alias("label"),
        pl.when(pl.col("status") == "ok").then(pl.col("ratio_to_fastest")).alias("ratio"),
    )
    # Capped at 100x: one extreme cell would otherwise wash out the rest. Higher
    # values get the darkest step and keep their number.
    hi = min(100.0, max(4.0, df["ratio"].max() or 4.0))
    df = df.with_columns(
        (((pl.col("ratio").fill_null(0) > math.sqrt(hi)) == (mode == "light")) & pl.col("ratio").is_not_null())
        .alias("white_text"))
    ramp = BLUE_RAMP[:6] if mode == "light" else BLUE_RAMP[1:][::-1]
    return (
        ggplot(df, aes("task_short", "tool_label"))
        + geom_tile(aes(fill="ratio"), color=ink["surface"], size=1.0)
        + geom_text(aes(label="label", color="white_text"), size=7.5)
        + scale_fill_gradientn(colors=ramp, trans="log10", limits=(1, hi), oob=squish, na_value=ink["empty"], guide=None)
        + scale_color_manual(values={False: "#0b0b0b" if mode == "light" else ink["primary"], True: "#ffffff"}, guide=None)
        + scale_x_discrete(limits=[SHORT[t] for t in tasks])
        + scale_y_discrete(limits=[label(t) for t in reversed(order)])
        + labs(x="", y="", title=f"Times slower than the fastest tool, per task, at {fmt_rows(size)} rows",
               subtitle="Default threads. 1 = the fastest tool for that task; the color scale stops at 100. – = not supported, "
                        "✗ = wrong answer. Ranked by the geometric mean over the tasks each tool solves.",
               caption=caption(env))
        + bench_theme(mode)
        + theme(figure_size=(13, 1.8 + 0.42 * len(order)), panel_grid_major=element_blank(),
                axis_line_x=element_blank(), axis_text_x=element_text(rotation=90, ha="center", va="top", size=8.5),
                axis_text_y=element_text(color=ink["primary"], size=10))
    )


# ---- 2. Scaling: one small multiple per tool, the others in gray --------------------------
def scaling(cells: pl.DataFrame, env: dict, mode: str, task: str = "t01_count", metric: str = "time") -> ggplot:
    ink = INK[mode]
    df = cells.filter((pl.col("mode") == "multi") & (pl.col("status") == "ok") & (pl.col("task") == task))
    key, factor = ("wall_median", 1000) if metric == "time" else ("rss_median", 1 / 2**20)
    df = df.select("tool", "size", (pl.col(key) * factor).alias("y"))
    order = [t for t in ranking(cells, largest_size(cells)) if t in df["tool"].unique().to_list()]
    labels = [label(t) for t in order]
    others = df.join(pl.DataFrame({"panel": labels}), how="cross").with_columns(pl.col("panel").cast(pl.Enum(labels)))
    own = df.with_columns(pl.col("tool").map_elements(label, return_dtype=pl.String).cast(pl.Enum(labels)).alias("panel"))
    sizes = sorted(df["size"].unique().to_list())
    breaks = log_breaks(df["y"].min(), df["y"].max())
    fmt = fmt_ms if metric == "time" else (lambda v: f"{v:g} MiB" if v < 1024 else f"{v / 1024:.3g} GiB")
    what = "time" if metric == "time" else "peak memory"
    return (
        ggplot(mapping=aes("size", "y"))
        + geom_line(aes(group="tool"), data=others, color=ink["muted"], size=0.5)
        + geom_line(data=own, color=ACCENT[mode], size=0.9)
        + geom_point(data=own, fill=ACCENT[mode], color=ink["surface"], size=2.2, stroke=0.6)
        + facet_wrap("panel", ncol=4)
        + scale_x_log10(breaks=sizes, labels=lambda bs: [fmt_rows(b) for b in bs])
        + scale_y_log10(breaks=breaks, labels=lambda bs: [fmt(b) for b in bs])
        + labs(x="Rows (log scale)", y=f"{what.capitalize()} (log scale)",
               title=f"{SHORT.get(task, task)}: how {what} grows with the number of rows",
               subtitle="One panel per tool, in blue; the other tools in gray. Default threads. Lower is better.",
               caption=caption(env))
        + bench_theme(mode)
        + theme(figure_size=(11, 1.6 + 2.0 * math.ceil(len(order) / 4)))
    )


# ---- 3. Startup overhead ----------------------------------------------------------------
def startup(cells: pl.DataFrame, env: dict, mode: str) -> ggplot:
    """A dot plot on a log axis: startup spans three orders of magnitude, and bars need a linear one."""
    ink = INK[mode]
    df = with_labels(cells.filter((pl.col("task") == "t00_one") & (pl.col("mode") == "multi") & (pl.col("status") == "ok")))
    df = df.with_columns((pl.col("wall_median") * 1000).alias("ms")).sort("ms", descending=True)
    df = df.with_columns(pl.col("ms").map_elements(fmt_ms, return_dtype=pl.String).alias("text"),
                         pl.lit(df["ms"].min() / 1.6).alias("x0"))
    breaks = log_breaks(df["ms"].min(), df["ms"].max())
    return (
        ggplot(df, aes("ms", "tool_label"))
        + geom_segment(aes(x="x0", xend="ms", yend="tool_label"), color=ink["grid"], size=0.6)
        + geom_point(fill=ACCENT[mode], color=ink["surface"], size=3, stroke=0.8)  # one series: one color
        + geom_text(aes(label="text"), ha="left", nudge_x=0.06, color=ink["primary"], size=8)
        + scale_x_log10(breaks=breaks, labels=lambda bs: [fmt_ms(b) for b in bs], expand=(0.02, 0, 0.12, 0))
        + scale_y_discrete(limits=df["tool_label"].to_list())
        + labs(x="Wall-clock time (log scale)", y="", title="Startup overhead: the time to print the value 1",
               subtitle="SELECT 1 for SQL tools, BEGIN { print 1 } for AWK, and so on. No data is read.",
               caption=caption(env))
        + bench_theme(mode)
        + theme(figure_size=(8, 1.5 + 0.26 * len(df)), panel_grid_major_y=element_blank(),
                axis_text_y=element_text(color=ink["primary"], size=9.5))
    )


# ---- 4. Threads ---------------------------------------------------------------------------
THREAD_TASKS = ["t01_count", "t05_filter_num", "t09_sort_num", "t13_groupby_low"]


def threads(cells: pl.DataFrame, env: dict, mode: str) -> ggplot:
    ink = INK[mode]
    singles = cells.filter((pl.col("mode") == "single") & (pl.col("status") == "ok"))
    size = min(largest_size(cells), singles["size"].max())  # one thread is measured up to a smaller size
    multi_tools = singles["tool"].unique().to_list()
    df = with_labels(cells.filter((pl.col("status") == "ok") & (pl.col("size") == size)
                                  & pl.col("task").is_in(THREAD_TASKS) & pl.col("tool").is_in(multi_tools)))
    df = df.with_columns((pl.col("wall_median") * 1000).alias("ms"),
                         pl.col("mode").replace_strict({"multi": "Default threads", "single": "One thread"}).alias("threads"))
    wide = df.pivot(on="mode", index=["tool_label", "task_short"], values="ms").drop_nulls()
    order = [label(t) for t in reversed(ranking(cells, size)) if t in multi_tools]
    breaks = log_breaks(df["ms"].min(), df["ms"].max())
    return (
        ggplot(df, aes("ms", "tool_label"))
        + geom_segment(aes(x="multi", xend="single", y="tool_label", yend="tool_label"), data=wide,
                       color=ink["axis"], size=0.8)
        + geom_point(aes(fill="threads"), shape="o", color=ACCENT[mode], size=2.8, stroke=1.0)
        + facet_wrap("task_short", nrow=1)
        + scale_x_log10(breaks=breaks, labels=lambda bs: [fmt_ms(b) for b in bs])
        + scale_y_discrete(limits=order)
        + scale_fill_manual(values={"Default threads": ACCENT[mode], "One thread": ink["surface"]}, name="")
        + labs(x="Wall-clock time (log scale)", y="",
               title=f"Default threads (filled) vs one thread (open), at {fmt_rows(size)} rows",
               subtitle="Tools that use more than one core. One thread: pinned to one CPU with taskset, "
                        "plus the tool's own thread setting.",
               caption=caption(env))
        + bench_theme(mode)
        + theme(figure_size=(11, 1.8 + 0.4 * len(order)), axis_text_y=element_text(color=ink["primary"], size=10),
                axis_text_x=element_text(size=7.5))
    )


# ---- 5. The messy-CSV check -----------------------------------------------------------------
QUIRKS = ["quoted_comma", "embedded_newline", "escaped_quote", "all_quoted", "crlf", "bom", "utf8", "no_final_newline"]


def messy_summary(m: pl.DataFrame) -> pl.DataFrame:
    return m.group_by("tool", "quirk").agg(
        (pl.col("status") == "ok").sum().alias("ok"),
        pl.col("status").is_in(["wrong", "error", "timeout", "oom"]).sum().alias("bad"),
    ).with_columns(
        pl.when(pl.col("bad") > 0).then(pl.lit("fail")).when(pl.col("ok") > 0).then(pl.lit("pass"))
        .otherwise(pl.lit("none")).alias("result"),
        pl.when(pl.col("bad") > 0).then(pl.format("✗ {}/{}", pl.col("ok"), pl.col("ok") + pl.col("bad")))
        .when(pl.col("ok") > 0).then(pl.format("✓ {}/{}", pl.col("ok"), pl.col("ok")))
        .otherwise(pl.lit("–")).alias("text"),
    )


def messy(m: pl.DataFrame, mode: str) -> ggplot:
    ink = INK[mode]
    df = messy_summary(m).with_columns(pl.col("tool").map_elements(label, return_dtype=pl.String).alias("tool_label"))
    score = df.group_by("tool").agg((pl.col("result") == "fail").sum().alias("fails")).sort("fails", "tool", descending=[True, False])
    order = [label(t) for t in score["tool"].to_list()]
    quirks = [q for q in QUIRKS if q in df["quirk"].unique().to_list()]
    return (
        ggplot(df, aes("quirk", "tool_label"))
        + geom_tile(aes(fill="result"), color=ink["surface"], size=1.0)
        + geom_text(aes(label="text", color="result"), size=8)
        + scale_fill_manual(values={"pass": STATUS["good"], "fail": STATUS["critical"], "none": ink["empty"]}, guide=None)
        + scale_color_manual(values={"pass": "#ffffff", "fail": "#ffffff", "none": ink["secondary"]}, guide=None)
        + scale_x_discrete(limits=quirks, labels=lambda qs: [q.replace("_", " ") for q in qs])
        + scale_y_discrete(limits=order)
        + labs(x="", y="", title="Does it give the right answer on messy CSV?",
               subtitle="One quirk per file. ✓/✗ with the number of tasks answered correctly, of those the tool "
                        "supports (count, select, two filters, group by, distinct).")
        + bench_theme(mode)
        + theme(figure_size=(11, 1.6 + 0.42 * len(order)), panel_grid_major=element_blank(), axis_line_x=element_blank(),
                axis_text_y=element_text(color=ink["primary"], size=10))
    )


# ---- README table ----------------------------------------------------------------------------
README_TASKS = ["t00_one", "t01_count", "t05_filter_num", "t09_sort_num", "t13_groupby_low", "t16_join_small"]


def results_table(cells: pl.DataFrame) -> tuple[str, int]:
    size = largest_size(cells)
    df = cells.filter(pl.col("mode") == "multi")
    head = "| Tool | " + " | ".join(SHORT[t] for t in README_TASKS) + " |\n|---|" + "---:|" * len(README_TASKS) + "\n"
    body = ""
    for tool in ranking(cells, size):
        row = []
        for task in README_TASKS:
            c = df.filter((pl.col("tool") == tool) & (pl.col("task") == task)
                          & ((pl.col("size") == size) | (pl.col("task") == "t00_one")))
            if c.is_empty() or c["status"][0] == "unsupported":
                row.append("–")
            elif c["status"][0] != "ok":
                row.append(c["status"][0])
            else:
                ms = fmt_ms(c["wall_median"][0] * 1000)
                row.append(f"**{ms}**" if c["ratio_to_fastest"][0] == 1 else ms)
        body += f"| {label(tool)} | " + " | ".join(row) + " |\n"
    return head + body, size


def update_readme(cells: pl.DataFrame, run: Path) -> None:
    table, size = results_table(cells)
    readme = ROOT / "README.md"
    src = (f"From [`{run.relative_to(ROOT)}`]({run.relative_to(ROOT)})." if run_in_repo(run)
           else f"From `{run.relative_to(ROOT)}` (in the repository once the run is complete).")
    block = (f"<!-- results:start -->\nMedian wall-clock time with default threads, at {fmt_rows(size)} rows "
             f"(Return 1 reads no data). Fastest in bold, – = not supported. Tools ranked as in the heat table. "
             f"{src}\n\n{table}<!-- results:end -->")
    readme.write_text(re.sub(r"<!-- results:start -->.*?<!-- results:end -->", block, readme.read_text(), flags=re.S))


def main(argv: list[str]) -> int:
    run = Path(argv[0]).resolve() if argv else latest_run()
    cells, _, env = load(run)
    hidden = hidden_tools()
    cells = cells.filter(~pl.col("tool").is_in(list(hidden)))
    FIG.mkdir(parents=True, exist_ok=True)
    messy_dir = messy_for(run)
    m = load_messy(messy_dir).filter(~pl.col("tool").is_in(list(hidden))) if messy_dir else None
    for mode in MODES:
        plots = {
            "relative": relative(cells, env, mode),
            "startup": startup(cells, env, mode),
            "threads": threads(cells, env, mode),
        }
        if cells.filter(pl.col("status") == "ok")["size"].n_unique() > 1:  # scaling needs two sizes
            plots["scaling"] = scaling(cells, env, mode)
            plots["memory"] = scaling(cells, env, mode, task="t09_sort_num", metric="memory")
        if m is not None:
            plots["messy"] = messy(m, mode)
        for name, plot in plots.items():
            plot.save(FIG / f"{name}-{mode}.png", verbose=False)
            print(f"wrote report/figures/{name}-{mode}.png", file=sys.stderr)
    update_readme(cells, run)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
