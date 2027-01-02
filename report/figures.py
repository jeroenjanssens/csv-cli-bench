"""Static figures for the README and the blog post, in light and dark.

Usage: uv run --group report python -m report.figures
Writes report/figures/<name>-{light,dark}.png, from the data of the site's
default run (so run report.site first; `just report` does everything), and in
the site's colors and font. report/figures/INPUTS has a hash of everything
they are made from: tests/test_report.py uses it to tell whether they are
still current.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor

import polars as pl
from matplotlib.colors import LinearSegmentedColormap, to_hex
from plotnine import (
    aes, annotate, coord_cartesian, element_blank, element_text, facet_wrap, geom_line, geom_point, geom_segment, geom_text,
    geom_tile, ggplot, labs, scale_color_identity, scale_fill_identity, scale_x_continuous, scale_x_log10,
    scale_y_continuous, scale_y_discrete, scale_y_log10, theme,
)

from report.data import ROOT
from report.site import default_run
from report.style import INK, RAMP, TOOL_ORDER, bench_theme, ink_on, label
from report.text import BAD, QUIRKS, fmt_bytes, fmt_ratio, fmt_rows, fmt_time, sizes_of

FIG = ROOT / "report" / "figures"
INPUTS = FIG / "INPUTS"
MODES = ("light", "dark")
NAMES = ("ranking", "relative", "startup", "scaling", "threads", "memory", "messy")


def frame(data: dict) -> pl.DataFrame:
    """One row per cell, with the ratio to the lowest time for the same task, size and thread setting."""
    short = {t["id"]: t["short"] for t in data["tasks"]}
    keys = ("tool", "task", "size", "mode", "status", "median", "rss", "n", "rounds")
    return pl.DataFrame([{k: c.get(k) for k in keys} for c in data["cells"]], infer_schema_length=None).with_columns(
        (pl.col("median") / pl.col("median").min().over("task", "size", "mode")).alias("ratio"),
        pl.col("tool").map_elements(label, return_dtype=pl.String).alias("tool_label"),
        pl.col("task").replace_strict(short).alias("task_short"),
    )


def largest_size(cells: pl.DataFrame) -> int:
    """The largest size every tool has reached (a cell there, even skipped): no half-measured size while a run is in progress."""
    tools = set(cells.filter(pl.col("status") == "ok")["tool"])
    for size in sorted(set(cells.filter(pl.col("status") == "ok")["size"]), reverse=True):
        if tools <= set(cells.filter((pl.col("size") == size) & (pl.col("task") != "t00_one"))["tool"]):
            return size
    return cells.filter(pl.col("status") == "ok")["size"].min()


def at(cells: pl.DataFrame, size: int) -> pl.DataFrame:
    return cells.filter((pl.col("mode") == "multi") & (pl.col("size") == size) & (pl.col("task") != "t00_one"))


def scores(cells: pl.DataFrame, size: int) -> dict[str, float]:
    """Per tool, fastest first: the geometric mean of the ratio to the fastest, over the tasks the tool solved."""
    g = at(cells, size).filter(pl.col("status") == "ok").group_by("tool").agg(pl.col("ratio").log().mean().exp().alias("gm"))
    return dict(g.sort("gm", "tool").iter_rows())


def ranking_order(cells: pl.DataFrame, size: int) -> list[str]:
    order = list(scores(cells, size))
    return order + [t for t in TOOL_ORDER if t in set(cells["tool"]) and t not in order]


def data_tasks(data: dict) -> list[dict]:
    present = {c["task"] for c in data["cells"]}
    return [t for t in data["tasks"] if t["id"] != "t00_one" and t["id"] in present]


def caption(data: dict) -> str:
    return f"{data['machine']['label']} · medians of wall time, default threads · csv-cli-bench.jeroenjanssens.com"


def log_ticks(lo: float, hi: float) -> list[float]:
    """Of seconds, and of minutes from there: 1-2-5, 1-3-10 or powers of ten (logTicks in site/app.js)."""
    span = hi / lo
    steps = (1, 2, 5) if span < 30 else (1, 3) if span < 1000 else (1,)
    ticks = [b * 10.0**e for e in range(-7, 2) for b in steps if b * 10.0**e < 60] + [60.0 * b * e for e in (1, 10) for b in steps]
    return [t for t in ticks if lo <= t <= hi]


def tick_time(s: float) -> str:
    number, unit = fmt_time(s).split(" ")
    return f"{float(number):g} {unit}"


def tool_axis(order: list[str], top: float = 0.6, bottom: float = 0.6) -> tuple[pl.DataFrame, scale_y_continuous]:
    """Tools from top to bottom as numbers, with some air after every fifth, as in the site's tables."""
    n = len(order)
    y = {t: -(i + 0.35 * (i // 5)) for i, t in enumerate(order)}
    return (pl.DataFrame({"tool": order, "y": [y[t] for t in order]}),
            scale_y_continuous(breaks=list(y.values()), labels=[label(t) for t in order],
                               limits=(min(y.values()) - bottom, top), expand=(0, 0)))


# ---- 1. The ranking: every task of every tool, and which tasks are solved ---------------------
def ranking(data: dict, mode: str) -> ggplot:
    ink, cells = INK[mode], frame(data)
    size = data["default_size"] if data["default_size"] in sizes_of(data) else largest_size(cells)
    gm, order, tasks = scores(cells, size), ranking_order(cells, size), data_tasks(data)
    rows, scale = tool_axis(order, top=2.4)
    here = at(cells, size).join(rows, on="tool")
    ok = here.filter(pl.col("status") == "ok").with_columns(pl.col("ratio").log(10).alias("x"))
    inside, beyond = ok.filter(pl.col("x") <= 3), ok.filter(pl.col("x") > 3).unique("tool")
    left, step = 3.55, 0.062  # the marks for the tasks solved, to the right of the log scale
    status = {(r["tool"], r["task"]): r["status"] for r in here.iter_rows(named=True)}
    ys = dict(rows.iter_rows())
    marks, counts = [], []
    for tool in order:
        st = [status.get((tool, t["id"]), "unsupported") for t in tasks]
        for i, s in enumerate(st):
            color, height = (ink["text-2"], 0.24) if s == "ok" else (ink["rule"], 0.07) if s == "unsupported" else (ink["bad"], 0.32)
            marks.append({"x": left + i * step, "y0": ys[tool] - 0.24, "y1": ys[tool] - 0.24 + 2 * height, "color": color})
        end, n_bad, n_na = left + len(tasks) * step, sum(s not in ("ok", "unsupported") for s in st), st.count("unsupported")
        counts.append({"x": end + 0.08, "y": ys[tool], "text": f"{st.count('ok')}/{len(tasks)}", "color": ink["text"]})
        if n_bad:
            counts.append({"x": end + 0.5, "y": ys[tool], "text": f"✗ {n_bad}", "color": ink["bad"]})
        if n_na:
            counts.append({"x": end + 0.86, "y": ys[tool], "text": f"– {n_na}", "color": ink["text-2"]})
    means = pl.DataFrame({"tool": list(gm), "gm": list(gm.values())}).join(rows, on="tool").with_columns(
        pl.col("gm").log(10).alias("x"), pl.col("gm").map_elements(lambda r: f"{fmt_ratio(r)}×", return_dtype=pl.String).alias("text"))
    guides = pl.DataFrame({"x": [0.0, 1.0, 2.0, 3.0], "text": ["1×", "10×", "100×", "1K×"]})
    bottom = min(ys.values()) - 0.45
    head = dict(size=11, fontstyle="italic", color=ink["text-2"], va="baseline")
    return (
        ggplot()
        + geom_segment(aes(x="x", xend="x"), data=guides, y=bottom, yend=0.55, color=ink["hair"], size=0.6)
        + geom_text(aes("x", label="text"), data=guides, y=0.7, size=9, color=ink["text-2"], va="bottom")
        + annotate("text", x=-0.12, y=1.5, label="Times the fastest", ha="left", **head)
        + annotate("text", x=left, y=1.5, label="Tasks solved", ha="left", **head)
        + geom_segment(aes(x="x", xend="x", y="y - 0.3", yend="y + 0.3"), data=inside, color=ink["text"], alpha=0.4, size=0.5)
        + geom_text(aes("x", "y"), data=beyond.with_columns(pl.lit(3.13).alias("x")), label="▸", size=8, color=ink["text-2"])
        + geom_point(aes("x", "y"), data=means, color=ink["paper"], fill=ink["text"], size=3, stroke=0.7)
        + geom_text(aes(y="y", label="text"), data=means, x=-0.12, ha="right", size=10.5, color=ink["text"])
        + geom_segment(aes(x="x", xend="x", y="y0", yend="y1", color="color"), data=pl.DataFrame(marks), size=1.1)
        + geom_text(aes("x", "y", label="text", color="color"), data=pl.DataFrame(counts), ha="left", size=10)
        + scale_color_identity()
        + scale_x_continuous(breaks=[], expand=(0, 0), limits=(-0.62, left + len(tasks) * step + 1.3))
        + scale
        + labs(x="", y="", title=f"{len(order)} tools at {fmt_rows(size)} rows",
               subtitle="Left: every thin line is one task, and the dot is the geometric mean over the tasks a tool solves, on a log scale (▸ = beyond 1,000×).\n"
                        f"Right: one mark for each of the {len(tasks)} tasks. Red failed, low is not supported.",
               caption=caption(data))
        + bench_theme(mode)
        + theme(figure_size=(11, 2.2 + 0.262 * -bottom))
    )


# ---- 2. Every tool x every task ------------------------------------------------------------------
def relative(data: dict, mode: str) -> ggplot:
    ink, cells = INK[mode], frame(data)
    size = largest_size(cells)
    order, tasks = ranking_order(cells, size), data_tasks(data)
    ramp = LinearSegmentedColormap.from_list("ramp", RAMP[mode])
    found = {(r["tool"], r["task"]): r for r in at(cells, size).iter_rows(named=True)}
    rows = []
    for y, tool in enumerate(order):
        for x, t in enumerate(tasks):
            c = found.get((tool, t["id"]))
            if c and c["status"] == "ok":
                fill = to_hex(ramp(min(1.0, math.log(c["ratio"]) / math.log(100))))
                rows.append({"x": x, "y": -y, "text": fmt_ratio(c["ratio"]), "fill": fill, "color": ink_on(fill)})
            else:
                s = c["status"] if c else "unsupported"
                text, color = ("–", ink["text-2"]) if s == "unsupported" else ("·", ink["text-2"]) if s == "skipped" else ("✗", ink["bad"])
                rows.append({"x": x, "y": -y, "text": text, "fill": ink["paper"], "color": color})
    names = pl.DataFrame({"x": range(len(tasks)), "text": [t["short"] for t in tasks]})
    return (
        ggplot(pl.DataFrame(rows), aes("x", "y"))
        + geom_tile(aes(fill="fill"), color=ink["paper"], size=0.5)
        + geom_text(aes(label="text", color="color"), size=8.5)
        + geom_text(aes("x", label="text"), data=names, y=0.75, angle=90, va="bottom", ha="center", size=10, fontstyle="italic", color=ink["text-2"])
        + scale_fill_identity() + scale_color_identity()
        + scale_x_continuous(breaks=[], expand=(0, 0), limits=(-0.55, len(tasks) - 0.45))
        + scale_y_continuous(breaks=[-i for i in range(len(order))], labels=[label(t) for t in order], expand=(0, 0), limits=(-len(order) + 0.4, 6.6))
        + labs(x="", y="", title=f"Every tool, every task, at {fmt_rows(size)} rows",
               subtitle="Times the fastest tool for the task: the darker, the slower, up to 100×. – = not supported, ✗ = wrong answer, error or timeout, "
                        "· = skipped, because it failed at a smaller size." if mode == "light" else
                        "Times the fastest tool for the task: the lighter, the slower, up to 100×. – = not supported, ✗ = wrong answer, error or timeout, "
                        "· = skipped, because it failed at a smaller size.",
               caption=caption(data))
        + bench_theme(mode)
        + theme(figure_size=(13.5, 2.9 + 0.285 * len(order)))
    )


# ---- 3. Scaling: one small multiple per tool, the others faint --------------------------------------
def scaling(data: dict, mode: str, task: str = "t01_count", metric: str = "median") -> ggplot:
    ink, cells = INK[mode], frame(data)
    df = cells.filter((pl.col("mode") == "multi") & (pl.col("status") == "ok") & (pl.col("task") == task)).select("tool", "size", pl.col(metric).alias("y"))
    order = [t for t in ranking_order(cells, largest_size(cells)) if t in set(df["tool"])]
    panels = pl.Enum([label(t) for t in order])
    others = df.join(pl.DataFrame({"panel": [label(t) for t in order]}), how="cross").with_columns(pl.col("panel").cast(panels))
    own = df.with_columns(pl.col("tool").map_elements(label, return_dtype=pl.String).cast(panels).alias("panel"))
    lo, hi, sizes = df["y"].min(), df["y"].max(), sizes_of(data)
    breaks = log_ticks(lo, hi) if metric == "median" else [float(2**e) for e in range(10, 41, 4) if lo <= 2**e <= hi]
    what = "Time" if metric == "median" else "Peak memory"
    short = next(t["short"] for t in data["tasks"] if t["id"] == task)
    return (
        ggplot(mapping=aes("size", "y"))
        + geom_line(aes(group="tool"), data=others, color=ink["rule"], size=0.35)
        + geom_line(data=own, color=ink["text"], size=0.9)
        + geom_point(data=own, fill=ink["text"], color=ink["paper"], size=1.9, stroke=0.5)
        + facet_wrap("panel", ncol=5)
        + scale_x_log10(breaks=sizes[::2], labels=[fmt_rows(s) for s in sizes[::2]])
        + scale_y_log10(breaks=breaks, labels=[tick_time(b) if metric == "median" else fmt_bytes(b).replace(".00", "").replace(".0", "") for b in breaks])
        + labs(x="", y="", title=f"{short}: {what.lower()} against the number of rows",
               subtitle="One panel per tool, in the order of the ranking, with the other tools behind it. Both axes are logarithmic.",
               caption=caption(data).replace("medians of wall time", "medians of wall time" if metric == "median" else "medians of peak memory"))
        + bench_theme(mode)
        + theme(figure_size=(11, 1.5 + 1.55 * math.ceil(len(order) / 5)), axis_text=element_text(color=ink["text-2"], size=8.5),
                axis_text_y=element_text(color=ink["text-2"], size=8.5))
    )


# ---- 4. Startup ----------------------------------------------------------------------------------
def startup(data: dict, mode: str) -> ggplot:
    ink = INK[mode]
    df = frame(data).filter((pl.col("task") == "t00_one") & (pl.col("mode") == "multi") & (pl.col("status") == "ok")).sort("median")
    rows, scale = tool_axis(df["tool"].to_list(), bottom=1.9)
    lo, hi = df["median"].min(), df["median"].max()
    df = df.join(rows, on="tool").with_columns(pl.col("median").map_elements(fmt_time, return_dtype=pl.String).alias("text"),
                                               pl.lit(lo / 1.15).alias("x0"))
    bottom = rows["y"].min() - 0.8
    ticks = pl.DataFrame({"median": log_ticks(lo, hi)}).with_columns(pl.col("median").map_elements(tick_time, return_dtype=pl.String).alias("text"))
    return (
        ggplot(df, aes("median", "y"))
        + geom_segment(aes(x="x0", xend="median", yend="y"), color=ink["faint"], size=0.4, linetype="dotted")
        + annotate("segment", x=lo, xend=hi, y=bottom, yend=bottom, color=ink["text-2"], size=0.6)
        + geom_point(fill=ink["text"], color=ink["paper"], size=2.8, stroke=0.7)
        + geom_text(aes(label="text"), ha="left", nudge_x=0.06, color=ink["text-2"], size=9.5)
        + geom_segment(aes(x="median", xend="median"), data=ticks, y=bottom, yend=bottom - 0.2, color=ink["text-2"], size=0.6)
        + geom_text(aes(label="text"), data=ticks, y=bottom - 0.4, va="top", color=ink["text-2"], size=10)
        + scale_x_log10(breaks=[], minor_breaks=[], expand=(0.01, 0, 0.12, 0))
        + scale
        + labs(x="", y="", title="Startup", subtitle="The time to print the value 1, on a log scale. No data is read.", caption=caption(data))
        + bench_theme(mode)
        + theme(figure_size=(9, 1.5 + 0.235 * -bottom))
    )


# ---- 5. Threads ----------------------------------------------------------------------------------
THREAD_TASKS = ["t01_count", "t05_filter_num", "t09_sort_num", "t13_groupby_low"]


def threads(data: dict, mode: str) -> ggplot:
    ink, cells = INK[mode], frame(data)
    single = cells.filter((pl.col("mode") == "single") & (pl.col("status") == "ok"))
    size = min(largest_size(cells), single["size"].max())  # one thread is measured up to a smaller size
    df = cells.filter((pl.col("status") == "ok") & (pl.col("size") == size) & pl.col("task").is_in(THREAD_TASKS) & pl.col("tool").is_in(single["tool"].unique().to_list()))
    short = {t["id"]: t["short"] for t in data["tasks"]}
    wide = df.pivot(on="mode", index=["tool", "task"], values="median").drop_nulls().with_columns(
        pl.col("task").replace_strict(short).cast(pl.Enum([short[t] for t in THREAD_TASKS])).alias("panel"))
    rows, scale = tool_axis([t for t in ranking_order(cells, size) if t in set(wide["tool"])])
    wide = wide.join(rows, on="tool")
    breaks = log_ticks(min(wide["multi"].min(), wide["single"].min()), max(wide["multi"].max(), wide["single"].max()))
    return (
        ggplot(wide, aes(y="y"))
        + geom_segment(aes(x="multi", xend="single", yend="y"), color=ink["text-2"], size=0.5)
        + geom_point(aes(x="single"), fill=ink["paper"], color=ink["text"], size=2.4, stroke=0.6)
        + geom_point(aes(x="multi"), fill=ink["text"], color=ink["text"], size=2.4, stroke=0.6)
        + facet_wrap("panel", nrow=1)
        + scale_x_log10(breaks=breaks, labels=[tick_time(b) for b in breaks])
        + scale
        + labs(x="", y="", title=f"Default threads against one thread, at {fmt_rows(size)} rows",
               subtitle="Filled: default threads. Open: pinned to one CPU, with the tool's own thread setting. Time on a log scale, for the tools that can use more than one thread.",
               caption=caption(data).replace(", default threads", ""))
        + bench_theme(mode)
        + theme(figure_size=(11, 1.9 + 0.25 * -rows["y"].min()), axis_text_x=element_text(size=9))
    )


# ---- 6. The messy-CSV check --------------------------------------------------------------------------
def messy(data: dict, mode: str) -> ggplot:
    ink = INK[mode]
    m = pl.DataFrame(data["messy"]).group_by("tool", "quirk").agg(
        (pl.col("status") == "ok").sum().alias("ok"), pl.col("status").is_in(BAD).sum().alias("bad"))
    found = {(r["tool"], r["quirk"]): r for r in m.iter_rows(named=True)}
    quirks = [q for q in QUIRKS if q in set(m["quirk"])]
    tools = sorted(set(m["tool"]), key=lambda t: (-sum(found.get((t, q), {"bad": 0})["bad"] > 0 for q in quirks), label(t).lower()))
    rows, scale = tool_axis(tools, top=4.3)
    ys, out = dict(rows.iter_rows()), []
    for t in tools:
        for x, q in enumerate(quirks):
            r = found.get((t, q), {"ok": 0, "bad": 0})
            n = r["ok"] + r["bad"]
            out.append({"x": x, "y": ys[t], "text": f"✗ {r['ok']}/{n}" if r["bad"] else f"✓ {r['ok']}/{n}" if n else "–",
                        "color": ink["bad"] if r["bad"] else ink["text-2"]})
    names = pl.DataFrame({"x": range(len(quirks)), "text": [q.replace("_", " ") for q in quirks]})
    fails = len({t for t in tools if any(found.get((t, q), {"bad": 0})["bad"] for q in quirks)})
    return (
        ggplot(pl.DataFrame(out), aes("x", "y"))
        + geom_text(aes(label="text", color="color"), size=9.5)
        + geom_text(aes("x", label="text"), data=names, y=0.9, angle=40, va="bottom", ha="left", size=10.5, fontstyle="italic", color=ink["text-2"])
        + scale_color_identity()
        + scale_x_continuous(breaks=[], expand=(0, 0), limits=(-0.5, len(quirks) + 0.3))
        + scale
        + labs(x="", y="", title=f"Messy CSV: {len(tools) - fails} of {len(tools)} tools get everything right",
               subtitle="One quirk per file, with the number of tasks answered correctly, of those the tool supports.", caption=data["machine"]["label"] + " · csv-cli-bench.jeroenjanssens.com")
        + bench_theme(mode)
        + theme(figure_size=(9.5, 1.9 + 0.235 * -rows["y"].min()))
    )


def figures(data: dict, mode: str) -> dict[str, ggplot]:
    plots = {"ranking": ranking(data, mode), "relative": relative(data, mode), "startup": startup(data, mode), "threads": threads(data, mode)}
    if len(sizes_of(data)) > 1:  # scaling needs two sizes
        plots["scaling"] = scaling(data, mode)
        plots["memory"] = scaling(data, mode, task="t09_sort_num", metric="rss")
    if data["messy"]:
        plots["messy"] = messy(data, mode)
    return plots


def inputs(data: dict) -> str:
    """A hash of everything the figures are made from: the data, the site's colors and font, and this code."""
    digest = hashlib.sha256(json.dumps([{k: data[k] for k in ("machine", "tasks", "cells", "messy", "default_size")}, INK], sort_keys=True).encode())
    for path in [*(ROOT / "report" / f for f in ("figures.py", "style.py", "text.py")), *sorted((ROOT / "site" / "vendor").glob("*.woff"))]:
        digest.update(path.read_bytes())
    return digest.hexdigest() + "\n"


def draw(mode: str) -> None:
    for name, plot in figures(default_run(), mode).items():
        plot.save(FIG / f"{name}-{mode}.png", verbose=False)
        print(f"wrote report/figures/{name}-{mode}.png", file=sys.stderr)


def main() -> int:
    data = default_run()
    FIG.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(len(MODES)) as pool:
        list(pool.map(draw, MODES))
    INPUTS.write_text(inputs(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
