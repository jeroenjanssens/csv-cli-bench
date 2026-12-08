# Tool definitions

One TOML file per tool. Fields:

- `name`, `display`, `url`
- `version`: command that prints the version (recorded with every run)
- `multithreaded`: if true, the tool also runs in single-threaded mode
- `interface`: how the tool is used: `verbs` (its own commands), `AWK`,
  `SQL (DuckDB)` (SQL, and the engine that runs it), `R (dplyr)`, ... The
  site labels every cell with it.
- `sql`: for a tool that also runs SQL through a subcommand, that command
  and its engine: `sql = { command = "qsv sqlp", engine = "Polars" }`. A
  cell whose command contains it is labelled `SQL (Polars)` and marked in
  the heatmap. A tool that is mostly SQL through another engine gets an
  entry of its own (`qsv-sqlp`, `zsv-sql`).
- `env`: environment variables for every run
- `known_wrong`: task IDs where the tool itself gives a wrong answer (a
  documented bug). They are still reported as wrong; CI accepts them.
- `base`: inherit `[tasks]` and `[vars]` from `tools/_base/<base>.toml` (the AWKs share one)
- `[vars]`: default values for placeholders
- `[single]`: how to restrict the tool to one thread. `env` sets environment
  variables, and `vars` overrides placeholders. The orchestrator also pins
  the process to one CPU with `taskset`.
- `[tasks]`: one command per task ID from `tasks/tasks.toml`. A task that is
  missing counts as *unsupported*.

Placeholders: `{{data}}` (path to the CSV), `{{table}}` (its base name, for
tools that name tables after files), `{{lookup_small}}`, `{{keys}}` (join
targets) and `{{lookup_small_table}}`, `{{keys_table}}`, `{{one}}` (a
one-row file, for t00 in tools that can't print 1 without input), and any
name from `[vars]`.
Commands run without a shell: hyperfine splits them like a POSIX shell
would, but there are no pipes or redirects. A task that needs a pipeline
says so with `sh -c '…'` (or `bash -c`), and the shell's startup is part of
its time, as it is for anyone who types that pipeline.

Files a tool needs besides its TOML go in `tools/<tool>/`: VisiData's
command logs, for example, which its batch mode replays (`tools/visidata/`).
Commands run from the repository root.

Implementations should be **idiomatic**: what the tool's documentation would
suggest. Improvements by tool authors are very welcome.
