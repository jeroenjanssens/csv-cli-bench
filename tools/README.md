# Tool definitions

One TOML file per tool. Fields:

- `name`, `display`, `url`
- `version`: command that prints the version (recorded with every run)
- `multithreaded`: if true, the tool also runs in single-threaded mode
- `[vars]`: default values for placeholders
- `[single]`: how to restrict the tool to one thread. `env` sets environment
  variables, and `vars` overrides placeholders. The orchestrator also pins
  the process to one CPU with `taskset`.
- `[tasks]`: one command per task ID from `tasks/tasks.toml`. A task that is
  missing counts as *unsupported*.

Placeholders: `{{data}}` (path to the CSV) and any name from `[vars]`.
Commands run without a shell: hyperfine splits them like a POSIX shell
would, but there are no pipes or redirects. A task that needs a pipeline
uses a script in `tools/scripts/` instead.

Implementations should be **idiomatic**: what the tool's documentation would
suggest. Improvements by tool authors are very welcome.
