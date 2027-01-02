# csv-cli-bench

A reproducible benchmark of command-line tools that work on CSV files,
by [Jeroen Janssens](https://jeroenjanssens.com).

<!-- summary:start -->
34 tools, 31 tasks, from 100 to 100M rows, plus every tool's startup time. Every answer is validated before it is timed.
Measured on an Intel Core i9-14900K, Ubuntu 26.04.1 LTS, last updated on 31 December 2026.
<!-- summary:end -->

**See the results at <https://csv-cli-bench.jeroenjanssens.com>.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="report/figures/ranking-dark.png">
  <img alt="Ranking of the tools: times the fastest per task, with the geometric mean, and which tasks each tool solves" src="report/figures/ranking-light.png">
</picture>

To run it yourself, you need Docker or Podman, and [`just`](https://just.systems):

```sh
just quick   # up to 100K rows
just all     # everything, up to 100M rows
```

[CONTRIBUTING.md](CONTRIBUTING.md) explains the other commands, the output and how to add a tool.

The code has the [MIT license](LICENSE). The results (`results/`, `site/data.json`, `site/runs/` and
`report/figures/`) are available under [CC BY 4.0](LICENSE-DATA).
